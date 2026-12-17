#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Generate the bootable realme GT 2 Pro (SM8450 / RMX3300) hybrid DTB
reproducibly from stock vendor_boot dtb0 and tracked repo definitions.

Why a stock-dtb0-based hybrid DTB is needed (docs/sm8450-dtb-diff.md Sec 18):
    The stock Qualcomm ABL refuses any standalone mainline-compiled DTB
    (returning to fastboot in ~5 s even with identical root properties and
    /__symbols__). Instead, it boots cleanly when stock dtb0 from
    vendor_boot_a_A12.img is modified in-place with mainline -ml subsystem
    nodes while keeping the stock skeleton intact for ABL and dtbo_ferrari.

This script codifies every verified DT delta from cont41..cont61 in version
control so no DT state lives only in out/dist/.
"""

import argparse
import os
import re
import struct
import subprocess
import tempfile

FDT_MAGIC_BYTES = b"\xd0\x0d\xfe\xed"
VENDOR_BOOT_MAGIC = b"VNDRBOOT"
HEADER_V4_STRUCT = struct.Struct("<8s5I2048sI16sIIQ4I")

DEFAULT_BOOTARGS = (
    "earlycon=tty0,115200n8 console=tty0 console=ttyMSM0,115200n8 "
    "console=ttyGS0 ignore_loglevel loglevel=8 initcall_debug printk.time=1 "
    "clk_ignore_unused pd_ignore_unused nokaslr "
    "panic_on_no_udc=1 oops=panic panic=600"
)


def align_up(size: int, page_size: int) -> int:
    return ((size + page_size - 1) // page_size) * page_size


def extract_dtb0_from_vendor_boot(vboot_path: str) -> bytes:
    raw = open(vboot_path, "rb").read()
    fields = HEADER_V4_STRUCT.unpack_from(raw, 0)
    if fields[0] != VENDOR_BOOT_MAGIC:
        raise ValueError(f"{vboot_path}: bad VNDRBOOT magic")
    page_size = fields[2]
    vramdisk_size = fields[5]
    dtb_size = fields[10]
    vramdisk_off = align_up(HEADER_V4_STRUCT.size, page_size)
    dtb_off = vramdisk_off + align_up(vramdisk_size, page_size)
    dtb_region = raw[dtb_off:dtb_off + dtb_size]
    if dtb_region[:4] != FDT_MAGIC_BYTES:
        raise ValueError(f"{vboot_path}: DTB #0 missing FDT magic")
    sz = struct.unpack(">I", dtb_region[4:8])[0]
    return dtb_region[:sz]


def find_matching_brace(text: str, open_idx: int) -> int:
    """Return index of matching '}' for '{' at open_idx, ignoring strings."""
    depth = 0
    i = open_idx
    n = len(text)
    in_str = False
    while i < n:
        ch = text[i]
        if ch == '"' and (i == 0 or text[i - 1] != "\\"):
            in_str = not in_str
        elif not in_str:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    raise ValueError(f"Unmatched '{{' at offset {open_idx}")


def find_node_span(text: str, path: str) -> tuple[int, int]:
    """Find (start_idx, end_idx_inclusive_of_semicolon) for a DTS node path."""
    if path == "/":
        m = re.search(r'(?m)^/\s*\{', text)
        if not m:
            raise KeyError("root node / not found")
        brace = text.find("{", m.start())
        close = find_matching_brace(text, brace)
        semi = text.find(";", close)
        return m.start(), (semi + 1 if semi != -1 else close + 1)

    parts = [p for p in path.split("/") if p]
    cur_start, cur_end = find_node_span(text, "/")
    for depth_idx, part in enumerate(parts, start=1):
        sub = text[cur_start:cur_end]
        # Match child node directly inside current block at exact indentation depth_idx tabs
        indent = "\t" * depth_idx
        pat = re.compile(
            rf'(?m)^{indent}(?:[A-Za-z_][A-Za-z0-9_]*:\s+)?{re.escape(part)}\s*\{{'
        )
        m = pat.search(sub)
        if not m:
            raise KeyError(f"Node '{part}' not found while resolving '{path}'")
        abs_start = cur_start + m.start()
        brace = text.find("{", abs_start)
        close = find_matching_brace(text, brace)
        semi = text.find(";", close)
        cur_start = abs_start
        cur_end = (semi + 1) if semi != -1 else (close + 1)
    return cur_start, cur_end


def replace_node(text: str, path: str, new_block: str) -> str:
    s, e = find_node_span(text, path)
    return text[:s] + new_block + text[e:]


def delete_node(text: str, path: str) -> str:
    s, e = find_node_span(text, path)
    # Eat one preceding blank line if present
    while s > 0 and text[s - 1] == "\n" and s > 1 and text[s - 2] == "\n":
        s -= 1
    return text[:s] + text[e:]


def insert_before_node(text: str, target_path: str, snippet: str) -> str:
    s, _ = find_node_span(text, target_path)
    return text[:s] + snippet + text[s:]


def insert_after_node(text: str, target_path: str, snippet: str) -> str:
    _, e = find_node_span(text, target_path)
    return text[:e] + snippet + text[e:]


def replace_node_body(text: str, path: str, transform_fn) -> str:
    s, e = find_node_span(text, path)
    block = text[s:e]
    new_block = transform_fn(block)
    return text[:s] + new_block + text[e:]


def node_prop_indent(block: str) -> str:
    m = re.match(r'^(\t*)', block)
    return (m.group(1) if m else "") + "\t"


def set_prop(block: str, prop: str, new_line_with_indent: str) -> str:
    """Replace `prop = ...;` or `prop;` at this node's own indent, else insert right after `{`."""
    indent = node_prop_indent(block)
    pat = re.compile(rf'(?m)^{indent}{re.escape(prop)}(?:\s*=.*?)?;\s*$')
    if pat.search(block):
        return pat.sub(new_line_with_indent, block, count=1)
    open_nl = block.find("\n", block.find("{"))
    if open_nl != -1:
        return block[:open_nl + 1] + new_line_with_indent + "\n" + block[open_nl + 1:]
    close = block.rfind("}")
    return block[:close] + new_line_with_indent + "\n" + block[close:]


def del_prop(block: str, prop: str) -> str:
    indent = node_prop_indent(block)
    pat = re.compile(rf'(?m)^{indent}{re.escape(prop)}(?:\s*=.*?)?;\n?')
    return pat.sub("", block)


def patch_chosen_and_reserved(dts: str, bootargs: str) -> str:
    chosen_new = f"""\tchosen {{
\t\t#address-cells = <0x02>;
\t\t#size-cells = <0x02>;
\t\tranges;
\t\tstdout-path = "framebuffer0";
\t\tbootargs = "{bootargs}";
\t\tphandle = <0x257>;

\t\tframebuffer@b8000000 {{
\t\t\tcompatible = "simple-framebuffer";
\t\t\treg = <0x00 0xb8000000 0x00 0x2b00000>;
\t\t\twidth = <0x438>;
\t\t\theight = <0x96c>;
\t\t\tstride = <0x10e0>;
\t\t\tformat = "a8r8g8b8";
\t\t\tmemory-region = <0x570>;
\t\t\tclocks = <0x25 0x01 0x23 0x1c 0x23 0x1d 0x25 0x4b 0x25 0x3c>;
\t\t\tpower-domains = <0x25 0x00>;
\t\t}};
\t}};"""
    dts = replace_node(dts, "/chosen", chosen_new)

    ramoops_new = """\t\tramoops@e8000000 {
\t\t\tcompatible = "ramoops";
\t\t\treg = <0x00 0xe8000000 0x00 0x280000>;
\t\t\trecord-size = <0x40000>;
\t\t\tconsole-size = <0x40000>;
\t\t\tpmsg-size = <0x200000>;
\t\t\tecc-size = <16>;
\t\t\tno-map;
\t\t\tphandle = <0x26d>;
\t\t};

\t\tsplash_region {
\t\t\treg = <0x00 0xb8000000 0x00 0x2b00000>;
\t\t\tlabel = "cont_splash_region";
\t\t\tno-map;
\t\t\tphandle = <0x570>;
\t\t};"""
    dts = replace_node(dts, "/reserved-memory/ramoops_region", ramoops_new)
    dts = insert_after_node(
        dts, "/reserved-memory/splash_region", "\n" + RMTFS_MEM_TEMPLATE
    )

    def _aliases(blk: str) -> str:
        blk = re.sub(
            r'(?m)^(\t\tserial0\s*=\s*.*?;\n)',
            r'\t\tserial0 = "/soc/geniqup-ml@9c0000/serial@99c000";\n'
            r'\t\tserial1 = "/soc/geniqup-ml@8c0000/serial@894000";\n'
            r'\t\tframebuffer0 = "/chosen/framebuffer@b8000000";\n',
            blk,
            count=1,
        )
        return blk

    dts = replace_node_body(dts, "/aliases", _aliases)
    return dts


def patch_cpus_and_psci(dts: str) -> str:
    def _cpus(blk: str) -> str:
        blk = re.sub(r'(?m)^\t{3}power-domains = <[^>]+>;\n', "", blk)
        blk = re.sub(r'(?m)^\t{3}power-domain-names = "psci";\n', "", blk)
        blk = re.sub(
            r'(?m)^(\t{3}qcom,freq-domain = <0x06 )(0x0[0-2]) 0x04>;\n',
            r'\1\2>;\n\t\t\tclocks = <0x06 \2>;\n',
            blk,
        )
        return blk

    dts = replace_node_body(dts, "/cpus", _cpus)

    cpufreq_new = """\t\tqcom,cpufreq-hw {
\t\t\tcompatible = "qcom,sm8450-cpufreq-epss", "qcom,cpufreq-epss";
\t\t\treg = <0x17d91000 0x1000 0x17d92000 0x1000 0x17d93000 0x1000>;
\t\t\treg-names = "freq-domain0", "freq-domain1", "freq-domain2";
\t\t\tclocks = <0x1f 0x00 0x23 0x26>;
\t\t\tclock-names = "xo", "alternate";
\t\t\tinterrupts = <0x00 0x1e 0x04 0x00 0x1f 0x04 0x00 0x13 0x04>;
\t\t\tinterrupt-names = "dcvsh-irq-0", "dcvsh-irq-1", "dcvsh-irq-2";
\t\t\t#freq-domain-cells = <1>;
\t\t\t#clock-cells = <1>;
\t\t\tphandle = <0x06>;
\t\t};"""
    dts = replace_node(dts, "/soc/qcom,cpufreq-hw", cpufreq_new)

    psci_new = """\t\tpsci {
\t\t\tcompatible = "arm,psci-1.0";
\t\t\tmethod = "smc";
\t\t};"""
    dts = replace_node(dts, "/soc/psci", psci_new)
    dts = replace_node_body(dts, "/soc/cluster-device", lambda b: del_prop(b, "power-domains"))
    return dts


def patch_clocks_and_watchdog(dts: str) -> str:
    gcc_new = """\t\tclock-controller@100000 {
\t\t\tcompatible = "qcom,gcc-sm8450";
\t\t\treg = <0x100000 0x1f4200>;
\t\t\tclocks = <0x1f 0x00 0x20 0x722 0 0x722 1 0x722 2>;
\t\t\tclock-names = "bi_tcxo", "sleep_clk", "ufs_phy_rx_symbol_0_clk", "ufs_phy_rx_symbol_1_clk", "ufs_phy_tx_symbol_0_clk";
\t\t\t#clock-cells = <0x01>;
\t\t\t#reset-cells = <0x01>;
\t\t\t#power-domain-cells = <0x01>;
\t\t\tphandle = <0x23>;
\t\t};"""
    dts = replace_node(dts, "/soc/clock-controller@100000", gcc_new)

    dispcc_new = """\t\tclock-controller@af00000 {
\t\t\tcompatible = "qcom,sm8450-dispcc";
\t\t\treg = <0xaf00000 0x20000>;
\t\t\tclocks = <0x1f 0x00 0x1f 0x01 0x23 27 0x20 0x590 0 0x590 1 0 0 0 0 0 0 0 0>;
\t\t\tpower-domains = <0x572 6>;
\t\t\trequired-opps = <0x574>;
\t\t\t#clock-cells = <1>;
\t\t\t#reset-cells = <1>;
\t\t\t#power-domain-cells = <1>;
\t\t\tstatus = "okay";
\t\t\tphandle = <0x25>;
\t\t};"""
    dts = replace_node(dts, "/soc/clock-controller@af00000", dispcc_new)

    camcc_new = """\t\tclock-controller@ade0000 {
\t\t\tcompatible = "qcom,sm8450-camcc";
\t\t\treg = <0xade0000 0x20000>;
\t\t\tclocks = <0x23 15 0x1f 0x00 0x1f 0x01 0x20>;
\t\t\tpower-domains = <0x572 6 0x572 10>;
\t\t\trequired-opps = <0x574 0x574>;
\t\t\t#clock-cells = <1>;
\t\t\t#reset-cells = <1>;
\t\t\t#power-domain-cells = <1>;
\t\t\tstatus = "okay";
\t\t\tphandle = <0x26>;
\t\t};"""
    dts = replace_node(dts, "/soc/clock-controller@ade0000", camcc_new)

    gpucc_new = (
        "\t\tclock-controller@3d90000 {\n"
        "\t\t\tcompatible = \"qcom,sm8450-gpucc\";\n"
        "\t\t\treg = <0x3d90000 0xa000>;\n"
        "\t\t\tclocks = <0x1f 0x00 0x23 43 0x23 44>;\n"
        "\t\t\t#clock-cells = <1>;\n"
        "\t\t\t#reset-cells = <1>;\n"
        "\t\t\t#power-domain-cells = <1>;\n"
        "\t\t\tstatus = \"okay\";\n"
        "\t\t\tphandle = <0x27>;\n"
        "\t\t};"
    )
    dts = replace_node(dts, "/soc/clock-controller@3d90000", gpucc_new)

    wdt_snippet = """\t\twatchdog@17410000 {
\t\t\tcompatible = "qcom,apss-wdt-sm8450", "qcom,kpss-wdt";
\t\t\tstatus = "disabled";
\t\t\treg = <0x17410000 0x1000>;
\t\t\tclocks = <0x20>;
\t\t\tinterrupts = <0x00 0x00 0x01>;
\t\t\ttimeout-sec = <0x1e>;
\t\t};

"""
    dts = insert_before_node(dts, "/soc/qcom,rimps@17400000", wdt_snippet)
    return dts


def patch_pinctrl(dts: str) -> str:
    ml_pinctrl_children = """
\t\t\tdisplay-panel-avdd-default-ml-state {
\t\t\t\tpins = "gpio64";
\t\t\t\tfunction = "gpio";
\t\t\t\tdrive-strength = <8>;
\t\t\t\tbias-disable;
\t\t\t\tphandle = <0x581>;
\t\t\t};

\t\t\tsde-dsi-active-ml-state {
\t\t\t\tpins = "gpio3";
\t\t\t\tfunction = "gpio";
\t\t\t\tdrive-strength = <8>;
\t\t\t\tbias-disable;
\t\t\t\tphandle = <0x582>;
\t\t\t};

\t\t\tsde-dsi-suspend-ml-state {
\t\t\t\tpins = "gpio3";
\t\t\t\tfunction = "gpio";
\t\t\t\tdrive-strength = <2>;
\t\t\t\tbias-pull-down;
\t\t\t\tphandle = <0x583>;
\t\t\t};

\t\t\tsde-te-active-ml-state {
\t\t\t\tpins = "gpio86";
\t\t\t\tfunction = "mdp_vsync";
\t\t\t\tdrive-strength = <2>;
\t\t\t\tbias-pull-down;
\t\t\t\tphandle = <0x584>;
\t\t\t};

\t\t\tqup-i2c4-data-clk-ml-state {
\t\t\t\tpins = "gpio16", "gpio17";
\t\t\t\tfunction = "qup4";
\t\t\t\tdrive-strength = <2>;
\t\t\t\tbias-pull-up;
\t\t\t\tphandle = <0x632>;
\t\t\t};

\t\t\tts-int-active-ml-state {
\t\t\t\tpins = "gpio21";
\t\t\t\tfunction = "gpio";
\t\t\t\tdrive-strength = <8>;
\t\t\t\tbias-disable;
\t\t\t\tinput-enable;
\t\t\t\tphandle = <0x633>;
\t\t\t};

\t\t\tts-reset-active-ml-state {
\t\t\t\tpins = "gpio20";
\t\t\t\tfunction = "gpio";
\t\t\t\tdrive-strength = <8>;
\t\t\t\toutput-low;
\t\t\t\tbias-disable;
\t\t\t\tphandle = <0x634>;
\t\t\t};

\t\t\tfp-int-default-ml-state {
\t\t\t\tpins = "gpio40";
\t\t\t\tfunction = "gpio";
\t\t\t\tdrive-strength = <2>;
\t\t\t\tbias-pull-down;
\t\t\t\tinput-enable;
\t\t\t\tphandle = <0x900>;
\t\t\t};

\t\t\twlan-en-ml-state {
\t\t\t\tpins = "gpio80";
\t\t\t\tfunction = "gpio";
\t\t\t\tdrive-strength = <16>;
\t\t\t\toutput-low;
\t\t\t\tbias-pull-down;
\t\t\t\tphandle = <0x603>;
\t\t\t};

\t\t\tbt-en-ml-state {
\t\t\t\tpins = "gpio81";
\t\t\t\tfunction = "gpio";
\t\t\t\tdrive-strength = <16>;
\t\t\t\toutput-low;
\t\t\t\tbias-pull-down;
\t\t\t\tphandle = <0x604>;
\t\t\t};

\t\t\txo-clk-ml-state {
\t\t\t\tpins = "gpio204";
\t\t\t\tfunction = "gpio";
\t\t\t\tdrive-strength = <16>;
\t\t\t\toutput-low;
\t\t\t\tbias-pull-down;
\t\t\t\tphandle = <0x605>;
\t\t\t};

\t\t\tpcie0-default-ml-state {
\t\t\t\tphandle = <0x606>;

\t\t\t\tperst-pins {
\t\t\t\t\tpins = "gpio94";
\t\t\t\t\tfunction = "gpio";
\t\t\t\t\tdrive-strength = <2>;
\t\t\t\t\tbias-pull-down;
\t\t\t\t};

\t\t\t\tclkreq-pins {
\t\t\t\t\tpins = "gpio95";
\t\t\t\t\tfunction = "pcie0_clkreqn";
\t\t\t\t\tdrive-strength = <2>;
\t\t\t\t\tbias-pull-up;
\t\t\t\t};

\t\t\t\twake-pins {
\t\t\t\t\tpins = "gpio96";
\t\t\t\t\tfunction = "gpio";
\t\t\t\t\tdrive-strength = <2>;
\t\t\t\t\tbias-pull-up;
\t\t\t\t};
\t\t\t};

\t\t\tuart20-default-ml-state {
\t\t\t\tphandle = <0x607>;

\t\t\t\tcts-pins {
\t\t\t\t\tpins = "gpio76";
\t\t\t\t\tfunction = "qup20";
\t\t\t\t\tbias-disable;
\t\t\t\t};

\t\t\t\trts-pins {
\t\t\t\t\tpins = "gpio77";
\t\t\t\t\tfunction = "qup20";
\t\t\t\t\tbias-disable;
\t\t\t\t};

\t\t\t\trx-pins {
\t\t\t\t\tpins = "gpio78";
\t\t\t\t\tfunction = "qup20";
\t\t\t\t\tbias-disable;
\t\t\t\t};

\t\t\t\ttx-pins {
\t\t\t\t\tpins = "gpio79";
\t\t\t\t\tfunction = "qup20";
\t\t\t\t\tbias-disable;
\t\t\t\t};
\t\t\t};

\t\t\tqup-i2c9-data-clk-ml-state {
\t\t\t\tpins = "gpio32", "gpio33";
\t\t\t\tfunction = "qup9";
\t\t\t\tdrive-strength = <2>;
\t\t\t\tbias-pull-up;
\t\t\t\tphandle = <0x710>;
\t\t\t};

\t\t\tnfc-int-ml-state {
\t\t\t\tpins = "gpio46";
\t\t\t\tfunction = "gpio";
\t\t\t\tdrive-strength = <2>;
\t\t\t\tbias-pull-down;
\t\t\t\tinput-enable;
\t\t\t\tphandle = <0x712>;
\t\t\t};

\t\t\tcci0-default-ml-state {
\t\t\t\tpins = "gpio110", "gpio111";
\t\t\t\tfunction = "cci_i2c";
\t\t\t\tdrive-strength = <2>;
\t\t\t\tbias-pull-up;
\t\t\t\tphandle = <0x713>;
\t\t\t};

\t\t\tcci1-default-ml-state {
\t\t\t\tpins = "gpio112", "gpio113";
\t\t\t\tfunction = "cci_i2c";
\t\t\t\tdrive-strength = <2>;
\t\t\t\tbias-pull-up;
\t\t\t\tphandle = <0x714>;
\t\t\t};

\t\t\tcci0-sleep-ml-state {
\t\t\t\tpins = "gpio110", "gpio111";
\t\t\t\tfunction = "cci_i2c";
\t\t\t\tdrive-strength = <2>;
\t\t\t\tbias-pull-down;
\t\t\t\tphandle = <0x715>;
\t\t\t};

\t\t\tcci1-sleep-ml-state {
\t\t\t\tpins = "gpio112", "gpio113";
\t\t\t\tfunction = "cci_i2c";
\t\t\t\tdrive-strength = <2>;
\t\t\t\tbias-pull-down;
\t\t\t\tphandle = <0x716>;
\t\t\t};

\t\t\tcci2-default-ml-state {
\t\t\t\tpins = "gpio114", "gpio115";
\t\t\t\tfunction = "cci_i2c";
\t\t\t\tdrive-strength = <2>;
\t\t\t\tbias-pull-up;
\t\t\t\tphandle = <0x717>;
\t\t\t};

\t\t\tcci3-default-ml-state {
\t\t\t\tpins = "gpio208", "gpio209";
\t\t\t\tfunction = "cci_i2c";
\t\t\t\tdrive-strength = <2>;
\t\t\t\tbias-pull-up;
\t\t\t\tphandle = <0x718>;
\t\t\t};

\t\t\tcci2-sleep-ml-state {
\t\t\t\tpins = "gpio114", "gpio115";
\t\t\t\tfunction = "cci_i2c";
\t\t\t\tdrive-strength = <2>;
\t\t\t\tbias-pull-down;
\t\t\t\tphandle = <0x719>;
\t\t\t};

\t\t\tcci3-sleep-ml-state {
\t\t\t\tpins = "gpio208", "gpio209";
\t\t\t\tfunction = "cci_i2c";
\t\t\t\tdrive-strength = <2>;
\t\t\t\tbias-pull-down;
\t\t\t\tphandle = <0x71a>;
\t\t\t};

\t\t\tcam-mclk1-ml-state {
\t\t\t\tpins = "gpio101";
\t\t\t\tfunction = "cam_mclk";
\t\t\t\tdrive-strength = <6>;
\t\t\t\tbias-disable;
\t\t\t\tphandle = <0x725>;
\t\t\t};

\t\t\tcam-mclk2-ml-state {
\t\t\t\tpins = "gpio102";
\t\t\t\tfunction = "cam_mclk";
\t\t\t\tdrive-strength = <6>;
\t\t\t\tbias-disable;
\t\t\t\tphandle = <0x726>;
\t\t\t};

\t\t\tcam-mclk3-ml-state {
\t\t\t\tpins = "gpio103";
\t\t\t\tfunction = "cam_mclk";
\t\t\t\tdrive-strength = <6>;
\t\t\t\tbias-disable;
\t\t\t\tphandle = <0x727>;
\t\t\t};

\t\t\tcam-mclk4-ml-state {
\t\t\t\tpins = "gpio104";
\t\t\t\tfunction = "cam_mclk";
\t\t\t\tdrive-strength = <6>;
\t\t\t\tbias-disable;
\t\t\t\tphandle = <0x728>;
\t\t\t};

\t\t\tqup-i2c13-data-clk-ml-state {
\t\t\t\tpins = "gpio48", "gpio49";
\t\t\t\tfunction = "qup13";
\t\t\t\tdrive-strength = <2>;
\t\t\t\tbias-pull-up;
\t\t\t\tphandle = <0x73b>;
\t\t\t};"""

    def _tlmm(blk: str) -> str:
        blk = blk.replace("pinctrl@f000000 {", "pinctrl@f100000 {", 1)
        blk = set_prop(blk, "compatible", '\t\t\tcompatible = "qcom,sm8450-tlmm";')
        blk = set_prop(
            blk,
            "reg",
            "\t\t\treg = <0xf100000 0x300000>;\n"
            "\t\t\tgpio-ranges = <0x9e 0x00 0x00 0xd3>;\n"
            "\t\t\tgpio-reserved-ranges = <0x1c 0x04 0x24 0x04>;",
        )
        blk = re.sub(
            r'(?m)^(\t\t\tphandle\s*=\s*<0x9e>;\n)',
            r'\1' + ml_pinctrl_children + "\n",
            blk,
            count=1,
        )
        return blk

    return replace_node_body(dts, "/soc/pinctrl@f000000", _tlmm)


def patch_interconnects(dts: str) -> str:
    nocs = [
        ("/soc/interconnect@0", "qcom,sm8450-clk-virt"),
        ("/soc/interconnect@1", "qcom,sm8450-mc-virt"),
        ("/soc/interconnect@1500000", "qcom,sm8450-config-noc"),
        ("/soc/interconnect@1680000", "qcom,sm8450-system-noc"),
        ("/soc/interconnect@16c0000", "qcom,sm8450-pcie-anoc"),
        ("/soc/interconnect@16e0000", "qcom,sm8450-aggre1-noc"),
        ("/soc/interconnect@1700000", "qcom,sm8450-aggre2-noc"),
        ("/soc/interconnect@1740000", "qcom,sm8450-mmss-noc"),
        ("/soc/interconnect@19100000", "qcom,sm8450-gem-noc"),
        ("/soc/interconnect@320C0000", "qcom,sm8450-nsp-noc"),
        ("/soc/interconnect@3c40000", "qcom,sm8450-lpass-ag-noc"),
    ]
    for path, compat in nocs:
        def _upd(blk: str, c=compat, p=path) -> str:
            blk = set_prop(blk, "compatible", f'\t\t\tcompatible = "{c}";')
            blk = set_prop(blk, "#interconnect-cells", "\t\t\t#interconnect-cells = <2>;")
            blk = del_prop(blk, "qcom,bcm-voter-names")
            blk = set_prop(blk, "qcom,bcm-voters", "\t\t\tqcom,bcm-voters = <0x5b>;")
            if p == "/soc/interconnect@1700000":
                blk = set_prop(blk, "clocks", "\t\t\tclocks = <0x23 8 0x23 9 0x23 10 0x1f 12>;")
                blk = set_prop(blk, "status", '\t\t\tstatus = "okay";')
            return blk
        dts = replace_node_body(dts, path, _upd)
    return dts


def patch_disable_stock_stubs(dts: str) -> str:
    dts = replace_node_body(
        dts,
        "/soc/ufshc@1d84000",
        lambda b: set_prop(b, "compatible", '\t\t\tcompatible = "qcom,ufshc-disabled";'),
    )
    dts = replace_node_body(
        dts,
        "/soc/qcom,qupv3_0_geni_se@9c0000",
        lambda b: set_prop(b, "status", '\t\t\tstatus = "disabled";'),
    )
    dts = replace_node_body(
        dts,
        "/soc/qcom,qupv3_1_geni_se@ac0000",
        lambda b: set_prop(b, "status", '\t\t\tstatus = "disabled";'),
    )
    dts = replace_node_body(
        dts,
        "/soc/qcom,gpi-dma@a00000",
        lambda b: set_prop(b, "status", '\t\t\tstatus = "disabled";'),
    )
    for cci_stub in ("/soc/qcom,cci0@ac15000", "/soc/qcom,cci1@ac16000"):
        dts = replace_node_body(
            dts,
            cci_stub,
            lambda b: set_prop(b, "status", '\t\t\tstatus = "disabled";'),
        )
    for aud_stub in (
        "/soc/spf_core_platform",
        "/soc/qcom,msm-dai-cdc-dma",
        "/soc/vote_lpass_core_hw",
        "/soc/vote_lpass_audio_hw",
    ):
        dts = replace_node_body(
            dts,
            aud_stub,
            lambda b: set_prop(b, "status", '\t\t\tstatus = "disabled";'),
        )
    for dup_i2c in ("/soc/i2c@990000", "/soc/i2c@a84000", "/soc/i2c@a94000"):
        node_name = dup_i2c.rsplit("/", 1)[-1]
        dts = replace_node(
            dts,
            dup_i2c,
            f'\t\t{node_name} {{\n\t\t\tstatus = "disabled";\n\t\t}};',
        )
    # Unused stock dtb0 consumer stubs replaced by -ml nodes or out of current scope;
    # keeping them disabled unblocks fw_devlink sync_state() on gcc/dispcc/camcc/qnoc.
    for unused_stub in (
        "/soc/qcom,pcie@1c00000",
        "/soc/qcom,pcie@1c08000",
        "/soc/ufshc@1d84000",
        "/soc/ufsphy_mem@1d87000",
        "/soc/qcom,ipa@3e00000",
        "/soc/cx_sdpm@634000",
        "/soc/mx_sdpm@636000",
        "/soc/qcom,msm-eud@88e0000",
        "/soc/hsphy@88e3000",
        "/soc/ssphy@88e8000",
        "/soc/qcom,qup_uart@894000",
        "/soc/qcom,qupv3_2_geni_se@8c0000",
        "/soc/i2c@990000",
        "/soc/i2c@994000",
        "/soc/qcom,qup_uart@99c000",
        "/soc/i2c@a84000",
        "/soc/i2c@a94000",
        "/soc/i2c@a98000",
        "/soc/qcom,vidc@aa00000",
        "/soc/clock-controller@aaf0000",
        "/soc/qcom,gdsc@aaf804c",
        "/soc/qcom,gdsc@aaf8074",
        "/soc/qcom,gdsc@aaf809c",
        "/soc/qcom,gdsc@aaf80c0",
        "/soc/qcom,cvp@ab00000",
        "/soc/qcom,lx7",
        "/soc/qcom,cam-cpas@ac13000",
        "/soc/qcom,cpas-cdm0@ac24000",
        "/soc/qcom,rt-cdm0@ac25000",
        "/soc/qcom,rt-cdm1@ac26000",
        "/soc/qcom,rt-cdm2@ac27000",
        "/soc/qcom,jpegenc@ac2a000",
        "/soc/qcom,jpegdma@ac2b000",
        "/soc/qcom,bps@ac2c000",
        "/soc/qcom,ipe0@ac42000",
        "/soc/qcom,ife0@ac62000",
        "/soc/qcom,ife1@ac71000",
        "/soc/qcom,ife2@ac80000",
        "/soc/qcom,sfe0@ac9e000",
        "/soc/qcom,sfe1@aca6000",
        "/soc/qcom,csid0@acb7000",
        "/soc/qcom,csid1@acb9000",
        "/soc/qcom,csid2@acbb000",
        "/soc/qcom,csid-lite0@acc6000",
        "/soc/qcom,ife-lite0@acc6000",
        "/soc/qcom,csid-lite1@acca000",
        "/soc/qcom,ife-lite1@acca000",
        "/soc/qcom,csiphy0@ace4000",
        "/soc/qcom,csiphy1@ace6000",
        "/soc/qcom,csiphy2@ace8000",
        "/soc/qcom,csiphy3@acea000",
        "/soc/qcom,csiphy4@acec000",
        "/soc/qcom,csiphy5@acee000",
        "/soc/qcom,tpg13@acf6000",
        "/soc/qcom,tpg14@acf7000",
        "/soc/qcom,tpg15@acf8000",
        "/soc/qcom,gdsc@adf0004",
        "/soc/qcom,gdsc@adf0078",
        "/soc/qcom,gdsc@adf00d0",
        "/soc/qcom,gdsc@adf1004",
        "/soc/qcom,gdsc@adf2004",
        "/soc/qcom,gdsc@adf2050",
        "/soc/qcom,gdsc@adf3050",
        "/soc/qcom,gdsc@adf3098",
        "/soc/qcom,gdsc@adf31dc",
        "/soc/qcom,mdss_mdp@ae00000",
        "/soc/qcom,dp_display@ae90000",
        "/soc/qcom,mdss_dsi_ctrl0@ae94000",
        "/soc/qcom,mdss_dsi_ctrl1@ae96000",
        "/soc/qcom,gdsc@af09000",
        "/soc/qcom,gdsc@af0b000",
        "/soc/qcom,sde_rscc@af20000",
        "/soc/qcom,spmi@c432000",
        "/soc/qcom,cnss-qca6490@b0000000",
        "/soc/clock-controller@0",
        "/soc/qcom,dcvs",
        "/soc/qcom,ddr-cdev",
    ):
        dts = replace_node_body(
            dts,
            unused_stub,
            lambda b: set_prop(b, "status", '\t\t\tstatus = "disabled";'),
        )
    dts = replace_node_body(
        dts,
        "/soc/qcom,smmu_sde_unsec_cb",
        lambda b: del_prop(b, "iommus"),
    )
    dts = replace_node_body(
        dts,
        "/soc/qcom,cam_smmu/msm_cam_smmu_ife",
        lambda b: del_prop(b, "iommus"),
    )

    def _disp_rsc(blk: str) -> str:
        blk = re.sub(r'(?m)^(\t\trsc@af20000\s*\{\n)', r'\1\t\t\tstatus = "disabled";\n', blk, count=1)
        blk = set_prop(
            blk,
            "qcom,tcs-config",
            "\t\t\tqcom,tcs-config = <0x02 0x00 0x00 0x01 0x01 0x01 0x03 0x00>;",
        )
        return blk

    dts = replace_node(
        dts,
        "/soc/qcom,msm_fastrpc",
        MSM_FASTRPC_STUB_TEMPLATE,
    )
    dts = replace_node_body(dts, "/soc/rsc@af20000", _disp_rsc)
    return dts


def patch_apps_rsc_and_smmu(dts: str) -> str:
    rpmh_extra = """\t\t\tpower-controller {
\t\t\t\tcompatible = "qcom,sm8450-rpmhpd";
\t\t\t\t#power-domain-cells = <0x01>;
\t\t\t\toperating-points-v2 = <0x573>;
\t\t\t\tphandle = <0x572>;

\t\t\t\topp-table {
\t\t\t\t\tcompatible = "operating-points-v2";
\t\t\t\t\tphandle = <0x573>;

\t\t\t\t\topp3 {
\t\t\t\t\t\topp-level = <56>;
\t\t\t\t\t\tphandle = <0x585>;
\t\t\t\t\t};

\t\t\t\t\topp4 {
\t\t\t\t\t\topp-level = <0x40>;
\t\t\t\t\t\tphandle = <0x574>;
\t\t\t\t\t};

\t\t\t\t\topp6 {
\t\t\t\t\t\topp-level = <128>;
\t\t\t\t\t\tphandle = <0x586>;
\t\t\t\t\t};

\t\t\t\t\topp8 {
\t\t\t\t\t\topp-level = <192>;
\t\t\t\t\t\tphandle = <0x587>;
\t\t\t\t\t};

\t\t\t\t\topp10 {
\t\t\t\t\t\topp-level = <256>;
\t\t\t\t\t\tphandle = <0x588>;
\t\t\t\t\t};
\t\t\t\t};
\t\t\t};

\t\t\tregulators-0 {
\t\t\t\tcompatible = "qcom,pm8350-rpmh-regulators";
\t\t\t\tqcom,pmic-id = "b";
\t\t\t\tvdd-s10-supply = <0x571>;
\t\t\t\tvdd-s11-supply = <0x571>;
\t\t\t\tvdd-s12-supply = <0x571>;
\t\t\t\tvdd-l2-l7-supply = <0x579>;
\t\t\t\tvdd-l3-l5-supply = <0x579>;
\t\t\t\tvdd-l6-l9-l10-supply = <0x576>;

\t\t\t\tsmps10 {
\t\t\t\t\tregulator-name = "pm8350_s10";
\t\t\t\t\tregulator-min-microvolt = <1800000>;
\t\t\t\t\tregulator-max-microvolt = <1800000>;
\t\t\t\t\tphandle = <0x600>;
\t\t\t\t};

\t\t\t\tsmps11 {
\t\t\t\t\tregulator-name = "pm8350_s11";
\t\t\t\t\tregulator-min-microvolt = <0xcf080>;
\t\t\t\t\tregulator-max-microvolt = <0x10d880>;
\t\t\t\t\tphandle = <0x575>;
\t\t\t\t};

\t\t\t\tsmps12 {
\t\t\t\t\tregulator-name = "pm8350_s12";
\t\t\t\t\tregulator-min-microvolt = <0x12ad40>;
\t\t\t\t\tregulator-max-microvolt = <0x155cc0>;
\t\t\t\t\tphandle = <0x576>;
\t\t\t\t};

\t\t\t\tldo2 {
\t\t\t\t\tregulator-name = "pm8350_l2";
\t\t\t\t\tregulator-min-microvolt = <0x2ee000>;
\t\t\t\t\tregulator-max-microvolt = <0x2ee000>;
\t\t\t\t\tregulator-initial-mode = <0x03>;
\t\t\t\t\tphandle = <0x578>;
\t\t\t\t};

\t\t\t\tldo5 {
\t\t\t\t\tregulator-name = "pm8350_l5";
\t\t\t\t\tregulator-min-microvolt = <0xd6d80>;
\t\t\t\t\tregulator-max-microvolt = <0xdea80>;
\t\t\t\t\tregulator-initial-mode = <0x03>;
\t\t\t\t\tphandle = <0x577>;
\t\t\t\t};

\t\t\t\tldo6 {
\t\t\t\t\tregulator-name = "pm8350_l6";
\t\t\t\t\tregulator-min-microvolt = <1200000>;
\t\t\t\t\tregulator-max-microvolt = <1200000>;
\t\t\t\t\tregulator-initial-mode = <3>;
\t\t\t\t\tphandle = <0x589>;
\t\t\t\t};

\t\t\t\tldo7 {
\t\t\t\t\tregulator-name = "pm8350_l7";
\t\t\t\t\tregulator-min-microvolt = <2504000>;
\t\t\t\t\tregulator-max-microvolt = <2504000>;
\t\t\t\t\tregulator-initial-mode = <3>;
\t\t\t\t\tphandle = <0x723>;
\t\t\t\t};

\t\t\t\tldo9 {
\t\t\t\t\tregulator-name = "pm8350_l9";
\t\t\t\t\tregulator-min-microvolt = <1200000>;
\t\t\t\t\tregulator-max-microvolt = <1200000>;
\t\t\t\t\tregulator-initial-mode = <3>;
\t\t\t\t\tphandle = <0x724>;
\t\t\t\t};
\t\t\t};

\t\t\tregulators-1 {
\t\t\t\tcompatible = "qcom,pm8350c-rpmh-regulators";
\t\t\t\tqcom,pmic-id = "c";
\t\t\t\tvdd-s1-supply = <0x571>;
\t\t\t\tvdd-bob-supply = <0x571>;
\t\t\t\tvdd-l1-l12-supply = <0x579>;
\t\t\t\tvdd-l2-l8-supply = <0x579>;
\t\t\t\tvdd-l3-l4-l5-l7-l13-supply = <0x579>;
\t\t\t\tvdd-l6-l9-l11-supply = <0x579>;
\t\t\t\tvdd-l10-supply = <0x576>;

\t\t\t\tsmps1 {
\t\t\t\t\tregulator-name = "pm8350c_s1";
\t\t\t\t\tregulator-min-microvolt = <1800000>;
\t\t\t\t\tregulator-max-microvolt = <2024000>;
\t\t\t\t\tphandle = <0x601>;
\t\t\t\t};

\t\t\t\tbob {
\t\t\t\t\tregulator-name = "vreg_bob";
\t\t\t\t\tregulator-min-microvolt = <0x2de600>;
\t\t\t\t\tregulator-max-microvolt = <0x3c6cc0>;
\t\t\t\t\tregulator-initial-mode = <0x02>;
\t\t\t\t\tphandle = <0x579>;
\t\t\t\t};

\t\t\t\tldo1 {
\t\t\t\t\tregulator-name = "pm8350c_l1";
\t\t\t\t\tregulator-min-microvolt = <0x1b7740>;
\t\t\t\t\tregulator-max-microvolt = <0x1b7740>;
\t\t\t\t\tregulator-initial-mode = <0x03>;
\t\t\t\t\tphandle = <0x57a>;
\t\t\t\t};

\t\t\t\tldo2 {
\t\t\t\t\tregulator-name = "pm8350c_l2";
\t\t\t\t\tregulator-min-microvolt = <1800000>;
\t\t\t\t\tregulator-max-microvolt = <1800000>;
\t\t\t\t\tregulator-initial-mode = <3>;
\t\t\t\t\tphandle = <0x729>;
\t\t\t\t};

\t\t\t\tldo3 {
\t\t\t\t\tregulator-name = "pm8350c_l3";
\t\t\t\t\tregulator-min-microvolt = <3008000>;
\t\t\t\t\tregulator-max-microvolt = <3304000>;
\t\t\t\t\tregulator-initial-mode = <0x03>;
\t\t\t\t\tphandle = <0x630>;
\t\t\t\t};

\t\t\t\tldo10 {
\t\t\t\t\tregulator-name = "pm8350c_l10";
\t\t\t\t\tregulator-min-microvolt = <1104000>;
\t\t\t\t\tregulator-max-microvolt = <1200000>;
\t\t\t\t\tregulator-initial-mode = <3>;
\t\t\t\t\tphandle = <0x72a>;
\t\t\t\t};

\t\t\t\tldo11 {
\t\t\t\t\tregulator-name = "pm8350c_l11";
\t\t\t\t\tregulator-min-microvolt = <3000000>;
\t\t\t\t\tregulator-max-microvolt = <3008000>;
\t\t\t\t\tregulator-initial-mode = <3>;
\t\t\t\t\tphandle = <0x339>;
\t\t\t\t};

\t\t\t\tldo12 {
\t\t\t\t\tregulator-name = "pm8350c_l12";
\t\t\t\t\tregulator-min-microvolt = <1800000>;
\t\t\t\t\tregulator-max-microvolt = <1800000>;
\t\t\t\t\tregulator-initial-mode = <3>;
\t\t\t\t\tphandle = <0x58a>;
\t\t\t\t};

\t\t\t\tldo13 {
\t\t\t\t\tregulator-name = "pm8350c_l13";
\t\t\t\t\tregulator-min-microvolt = <3000000>;
\t\t\t\t\tregulator-max-microvolt = <3000000>;
\t\t\t\t\tregulator-initial-mode = <3>;
\t\t\t\t\tphandle = <0x58b>;
\t\t\t\t};
\t\t\t};

\t\t\tregulators-3 {
\t\t\t\tcompatible = "qcom,pmr735a-rpmh-regulators";
\t\t\t\tqcom,pmic-id = "e";
\t\t\t\tvdd-s2-supply = <0x571>;

\t\t\t\tsmps2 {
\t\t\t\t\tregulator-name = "pmr735a_s2";
\t\t\t\t\tregulator-min-microvolt = <500000>;
\t\t\t\t\tregulator-max-microvolt = <1040000>;
\t\t\t\t\tphandle = <0x602>;
\t\t\t\t};
\t\t\t};

\t\t\tregulators-4 {
\t\t\t\tcompatible = "qcom,pm8450-rpmh-regulators";
\t\t\t\tqcom,pmic-id = "h";
\t\t\t\tvdd-l4-supply = <0x579>;

\t\t\t\tldo4 {
\t\t\t\t\tregulator-name = "pm8450_l4";
\t\t\t\t\tregulator-min-microvolt = <1800000>;
\t\t\t\t\tregulator-max-microvolt = <1800000>;
\t\t\t\t\tregulator-initial-mode = <0x03>;
\t\t\t\t\tphandle = <0x631>;
\t\t\t\t};
\t\t\t};

\t\t\tregulators-5 {
\t\t\t\tcompatible = "qcom,pm8010-rpmh-regulators";
\t\t\t\tqcom,pmic-id = "i";
\t\t\t\tvdd-l1-l2-supply = <0x576>;
\t\t\t\tvdd-l3-l4-supply = <0x579>;
\t\t\t\tvdd-l5-supply = <0x601>;
\t\t\t\tvdd-l6-supply = <0x579>;
\t\t\t\tvdd-l7-supply = <0x579>;

\t\t\t\tldo1 {
\t\t\t\t\tregulator-name = "pm8010i_l1";
\t\t\t\t\tregulator-min-microvolt = <1104000>;
\t\t\t\t\tregulator-max-microvolt = <1104000>;
\t\t\t\t\tregulator-initial-mode = <3>;
\t\t\t\t\tphandle = <0x72b>;
\t\t\t\t};

\t\t\t\tldo2 {
\t\t\t\t\tregulator-name = "pm8010i_l2";
\t\t\t\t\tregulator-min-microvolt = <1056000>;
\t\t\t\t\tregulator-max-microvolt = <1056000>;
\t\t\t\t\tregulator-initial-mode = <3>;
\t\t\t\t\tphandle = <0x72c>;
\t\t\t\t};

\t\t\t\tldo3 {
\t\t\t\t\tregulator-name = "pm8010i_l3";
\t\t\t\t\tregulator-min-microvolt = <2800000>;
\t\t\t\t\tregulator-max-microvolt = <2904000>;
\t\t\t\t\tregulator-initial-mode = <3>;
\t\t\t\t\tphandle = <0x72d>;
\t\t\t\t};

\t\t\t\tldo4 {
\t\t\t\t\tregulator-name = "pm8010i_l4";
\t\t\t\t\tregulator-min-microvolt = <2800000>;
\t\t\t\t\tregulator-max-microvolt = <2800000>;
\t\t\t\t\tregulator-initial-mode = <3>;
\t\t\t\t\tphandle = <0x72e>;
\t\t\t\t};

\t\t\t\tldo5 {
\t\t\t\t\tregulator-name = "pm8010i_l5";
\t\t\t\t\tregulator-min-microvolt = <1800000>;
\t\t\t\t\tregulator-max-microvolt = <1800000>;
\t\t\t\t\tregulator-initial-mode = <3>;
\t\t\t\t\tphandle = <0x72f>;
\t\t\t\t};

\t\t\t\tldo6 {
\t\t\t\t\tregulator-name = "pm8010i_l6";
\t\t\t\t\tregulator-min-microvolt = <2800000>;
\t\t\t\t\tregulator-max-microvolt = <2800000>;
\t\t\t\t\tregulator-initial-mode = <3>;
\t\t\t\t\tphandle = <0x730>;
\t\t\t\t};

\t\t\t\tldo7 {
\t\t\t\t\tregulator-name = "pm8010i_l7";
\t\t\t\t\tregulator-min-microvolt = <2800000>;
\t\t\t\t\tregulator-max-microvolt = <2960000>;
\t\t\t\t\tregulator-initial-mode = <3>;
\t\t\t\t\tphandle = <0x731>;
\t\t\t\t};
\t\t\t};
"""

    def _apps_rsc(blk: str) -> str:
        blk = set_prop(
            blk,
            "qcom,tcs-config",
            "\t\t\tqcom,tcs-config = <0x02 0x03 0x00 0x02 0x01 0x02 0x03 0x00>;",
        )
        blk = del_prop(blk, "power-domains")
        return blk

    dts = replace_node_body(dts, "/soc/rsc@17a00000", _apps_rsc)
    dts = replace_node_body(
        dts,
        "/soc/rsc@17a00000/rpmh-regulator-ldoc11/regulator-pm8350c-l11",
        lambda b: del_prop(b, "phandle"),
    )
    rpmhclk_new = """\t\t\tqcom,rpmhclk {
\t\t\t\tcompatible = "qcom,sm8450-rpmh-clk";
\t\t\t\t#clock-cells = <0x01>;
\t\t\t\tclock-names = "xo";
\t\t\t\tclocks = <0x272>;
\t\t\t\tphandle = <0x1f>;
\t\t\t};

""" + rpmh_extra
    dts = replace_node(dts, "/soc/rsc@17a00000/qcom,rpmhclk", rpmhclk_new)

    def _smmu(blk: str) -> str:
        blk = set_prop(
            blk,
            "compatible",
            '\t\t\tcompatible = "qcom,sm8450-smmu-500", "arm,mmu-500";',
        )
        blk = set_prop(blk, "reg", "\t\t\treg = <0x15000000 0x100000>;")
        blk = del_prop(blk, "reg-names")
        return blk

    dts = replace_node_body(dts, "/soc/apps-smmu@15000000", _smmu)
    return dts


VAMACRO_ML_TEMPLATE = """\t\tcodec@33f0000 {
\t\t\tcompatible = "qcom,sm8450-lpass-va-macro";
\t\t\treg = <0x033f0000 0x1000>;
\t\t\tclocks = <0x702 57 1 0x702 102 1 0x702 103 1 0x702 70 1>;
\t\t\tclock-names = "mclk", "macro", "dcodec", "npl";
\t\t\t#clock-cells = <0>;
\t\t\tclock-output-names = "fsgen";
\t\t\t#sound-dai-cells = <1>;
\t\t\tvdd-micb-supply = <0x600>;
\t\t\tstatus = "okay";
\t\t\tphandle = <0x70e>;
\t\t};"""

SWR1_ML_TEMPLATE = """\t\tsoundwire@3210000 {
\t\t\tcompatible = "qcom,soundwire-v1.7.0";
\t\t\treg = <0x03210000 0x2000>;
\t\t\tinterrupts = <0 155 4>;
\t\t\tclocks = <0x708>;
\t\t\tclock-names = "iface";
\t\t\tlabel = "RX";
\t\t\tqcom,din-ports = <1>;
\t\t\tqcom,dout-ports = <6>;
\t\t\tpinctrl-0 = <0x705>;
\t\t\tpinctrl-names = "default";
\t\t\tqcom,ports-sinterval = /bits/ 16 <0x03 0x3f 0x1f 0x07 0x00 0x18f 0xff>;
\t\t\tqcom,ports-offset1 = /bits/ 8 <0x00 0x00 0x0b 0x01 0x00 0x00 0xff>;
\t\t\tqcom,ports-offset2 = /bits/ 8 <0x00 0x00 0x0b 0x00 0x00 0x00 0xff>;
\t\t\tqcom,ports-hstart = /bits/ 8 <0xff 0x03 0xff 0xff 0xff 0x08 0xff>;
\t\t\tqcom,ports-hstop = /bits/ 8 <0xff 0x06 0xff 0xff 0xff 0x08 0xff>;
\t\t\tqcom,ports-word-length = /bits/ 8 <0x01 0x07 0x04 0xff 0xff 0x0f 0xff>;
\t\t\tqcom,ports-block-pack-mode = /bits/ 8 <0xff 0x00 0x01 0xff 0xff 0x00 0xff>;
\t\t\tqcom,ports-block-group-count = /bits/ 8 <0xff 0xff 0xff 0xff 0x00 0x00 0xff>;
\t\t\tqcom,ports-lane-control = /bits/ 8 <0x01 0x00 0x00 0x00 0x00 0x00 0xff>;
\t\t\t#address-cells = <2>;
\t\t\t#size-cells = <0>;
\t\t\t#sound-dai-cells = <1>;
\t\t\tstatus = "okay";
\t\t\tphandle = <0x709>;

\t\t\tcodec@0,4 {
\t\t\t\tcompatible = "sdw20217010d00";
\t\t\t\treg = <0 4>;
\t\t\t\tqcom,rx-port-mapping = <1 2 3 4 5>;
\t\t\t\tphandle = <0x70a>;
\t\t\t};
\t\t};"""

SOUND_ML_TEMPLATE = """\tsound {
\t\tcompatible = "qcom,sm8450-sndcard";
\t\tmodel = "SM8450-HDK";
\t\tpinctrl-names = "default";
\t\tpinctrl-0 = <0x2c7 0x2c9 0x2cb 0x2cd>;
\t\taudio-routing = "IN1_HPHL", "HPHL_OUT",
\t\t\t"IN2_HPHR", "HPHR_OUT",
\t\t\t"AMIC1", "MIC BIAS1",
\t\t\t"AMIC2", "MIC BIAS2",
\t\t\t"AMIC3", "MIC BIAS3",
\t\t\t"AMIC4", "MIC BIAS3",
\t\t\t"AMIC5", "MIC BIAS4",
\t\t\t"TX SWR_INPUT0", "ADC1_OUTPUT",
\t\t\t"TX SWR_INPUT1", "ADC2_OUTPUT",
\t\t\t"TX SWR_INPUT0", "ADC3_OUTPUT",
\t\t\t"TX SWR_INPUT1", "ADC4_OUTPUT";

\t\twcd-playback-dai-link {
\t\t\tlink-name = "WCD Playback";
\t\t\tcpu {
\t\t\t\tsound-dai = <0x701 113>;
\t\t\t};
\t\t\tcodec {
\t\t\t\tsound-dai = <0x70f 0 0x709 0 0x708 0>;
\t\t\t};
\t\t\tplatform {
\t\t\t\tsound-dai = <0x700>;
\t\t\t};
\t\t};

\t\twcd-capture-dai-link {
\t\t\tlink-name = "WCD Capture";
\t\t\tcpu {
\t\t\t\tsound-dai = <0x701 120>;
\t\t\t};
\t\t\tcodec {
\t\t\t\tsound-dai = <0x70f 1 0x70c 0 0x70b 0>;
\t\t\t};
\t\t\tplatform {
\t\t\t\tsound-dai = <0x700>;
\t\t\t};
\t\t};

\t\ttert-mi2s-dai-link {
\t\t\tlink-name = "Tertiary MI2S Playback";
\t\t\tcpu {
\t\t\t\tsound-dai = <0x701 20>;
\t\t\t};
\t\t\tcodec {
\t\t\t\tsound-dai = <0x73c>, <0x73d>;
\t\t\t};
\t\t\tplatform {
\t\t\t\tsound-dai = <0x700>;
\t\t\t};
\t\t};
\t};"""


BEDAIS_ML_TEMPLATE = """\t\t\t\t\t\tbedais {
\t\t\t\t\t\t\tcompatible = "qcom,q6apm-lpass-dais";
\t\t\t\t\t\t\t#sound-dai-cells = <1>;
\t\t\t\t\t\t\t#address-cells = <1>;
\t\t\t\t\t\t\t#size-cells = <0>;
\t\t\t\t\t\t\tphandle = <0x701>;

\t\t\t\t\t\t\tdai@20 {
\t\t\t\t\t\t\t\treg = <20>;
\t\t\t\t\t\t\t\tclocks = <0x702 5 1>;
\t\t\t\t\t\t\t\tclock-names = "bclk";
\t\t\t\t\t\t\t};
\t\t\t\t\t\t};"""


I2C13_PINCTRL_ML_TEMPLATE = """\t\t\tqup-i2c13-data-clk-ml-state {
\t\t\t\tpins = "gpio48", "gpio49";
\t\t\t\tfunction = "qup13";
\t\t\t\tdrive-strength = <2>;
\t\t\t\tbias-pull-up;
\t\t\t\tphandle = <0x73b>;
\t\t\t};"""

I2C13_ML_TEMPLATE = """\t\t\ti2c-ml@a94000 {
\t\t\t\tcompatible = "qcom,geni-i2c";
\t\t\t\treg = <0xa94000 0x4000>;
\t\t\t\tclock-names = "se";
\t\t\t\tclocks = <0x23 114>;
\t\t\t\tpinctrl-names = "default";
\t\t\t\tpinctrl-0 = <0x73b>;
\t\t\t\tinterrupts = <0x00 358 0x04>;
\t\t\t\t#address-cells = <0x01>;
\t\t\t\t#size-cells = <0x00>;
\t\t\t\tinterconnects = <0xc7 1 0x07 0xc7 4 0x07 0xc8 2 0x07 0x9c 12 0x07>;
\t\t\t\tinterconnect-names = "qup-core", "qup-config";
\t\t\t\tdmas = <0x711 0 5 3 0x711 1 5 3>;
\t\t\t\tdma-names = "tx", "rx";
\t\t\t\tclock-frequency = <400000>;
\t\t\t\tstatus = "okay";

\t\t\t\ttfa98xx@34 {
\t\t\t\t\tcompatible = "nxp,tfa98xx";
\t\t\t\t\treg = <0x34>;
\t\t\t\t\treset-gpios = <0x9e 50 0>;
\t\t\t\t\t#sound-dai-cells = <0>;
\t\t\t\t\tsound-name-prefix = "SpkrLeft";
\t\t\t\t\tphandle = <0x73c>;
\t\t\t\t};

\t\t\t\ttfa98xx@35 {
\t\t\t\t\tcompatible = "nxp,tfa98xx";
\t\t\t\t\treg = <0x35>;
\t\t\t\t\treset-gpios = <0x9e 51 0>;
\t\t\t\t\t#sound-dai-cells = <0>;
\t\t\t\t\tsound-name-prefix = "SpkrRight";
\t\t\t\t\tphandle = <0x73d>;
\t\t\t\t};
\t\t\t};"""


def sync_audio_nodes(dtb_path: str) -> None:
    """Sync VA macro, SoundWire RX, bedais, i2c-ml@a94000, and sound card nodes in an extracted hybrid DTB."""
    with tempfile.NamedTemporaryFile(suffix=".dts") as tf:
        subprocess.run(
            ["dtc", "-q", "-I", "dtb", "-O", "dts", "-o", tf.name, dtb_path],
            check=True,
        )
        dts_txt = open(tf.name, "r", encoding="utf-8").read()
        for node_path, tmpl in (
            ("/soc/codec@33f0000", VAMACRO_ML_TEMPLATE),
            ("/soc/soundwire@3210000", SWR1_ML_TEMPLATE),
            ("/soc/remoteproc-adsp@03000000/glink-edge/gpr/service@1/bedais", BEDAIS_ML_TEMPLATE),
            ("/sound", SOUND_ML_TEMPLATE),
        ):
            try:
                dts_txt = replace_node(dts_txt, node_path, tmpl)
            except KeyError:
                pass
        try:
            dts_txt = replace_node(
                dts_txt,
                "/soc/pinctrl@f100000/qup-i2c13-data-clk-ml-state",
                I2C13_PINCTRL_ML_TEMPLATE,
            )
        except KeyError:
            dts_txt = insert_after_node(
                dts_txt,
                "/soc/pinctrl@f100000/cam-mclk4-ml-state",
                "\n" + I2C13_PINCTRL_ML_TEMPLATE,
            )
        try:
            dts_txt = replace_node(
                dts_txt,
                "/soc/geniqup-ml@ac0000/i2c-ml@a94000",
                I2C13_ML_TEMPLATE,
            )
        except KeyError:
            dts_txt = insert_after_node(
                dts_txt,
                "/soc/geniqup-ml@ac0000/i2c-ml@a84000",
                "\n" + I2C13_ML_TEMPLATE,
            )
        for node_path in ("/soc/i2c@990000", "/soc/i2c@a84000", "/soc/i2c@a94000"):
            node_name = node_path.rsplit("/", 1)[-1]
            try:
                dts_txt = replace_node(
                    dts_txt,
                    node_path,
                    f'\t\t{node_name} {{\n\t\t\tstatus = "disabled";\n\t\t}};',
                )
            except KeyError:
                pass
        with open(tf.name, "w", encoding="utf-8") as f:
            f.write(dts_txt)
        subprocess.run(
            ["dtc", "-q", "-I", "dts", "-O", "dtb", "-o", dtb_path, tf.name],
            check=True,
        )


def patch_add_mainline_nodes(dts: str) -> str:
    top_nodes = """\tvph-pwr-regulator {
\t\tcompatible = "regulator-fixed";
\t\tregulator-name = "vph_pwr";
\t\tregulator-min-microvolt = <0x387520>;
\t\tregulator-max-microvolt = <0x387520>;
\t\tregulator-always-on;
\t\tregulator-boot-on;
\t\tphandle = <0x571>;
\t};

\textvdd-fixed-regulator {
\t\tcompatible = "regulator-fixed";
\t\tregulator-name = "extvdd_fixed";
\t\tregulator-min-microvolt = <1200000>;
\t\tregulator-max-microvolt = <1200000>;
\t\tregulator-always-on;
\t\tregulator-boot-on;
\t\tphandle = <0x596>;
\t};

\twcn6855-pmu {
\t\tcompatible = "qcom,wcn6855-pmu";
\t\tpinctrl-0 = <0x604 0x603 0x605>;
\t\tpinctrl-names = "default";
\t\twlan-enable-gpios = <0x9e 0x50 0x00>;
\t\tbt-enable-gpios = <0x9e 0x51 0x00>;
\t\tswctrl-gpios = <0x9e 0x52 0x00>;
\t\txo-clk-gpios = <0x9e 0xcc 0x00>;
\t\tvddio-supply = <0x600>;
\t\tvddaon-supply = <0x575>;
\t\tvddpmu-supply = <0x576>;
\t\tvddpmumx-supply = <0x602>;
\t\tvddpmucx-supply = <0x575>;
\t\tvddrfa0p95-supply = <0x575>;
\t\tvddrfa1p3-supply = <0x576>;
\t\tvddrfa1p9-supply = <0x601>;
\t\tvddpcie1p3-supply = <0x576>;
\t\tvddpcie1p9-supply = <0x601>;
\t\tphandle = <0x610>;

\t\tregulators {
\t\t\tldo0 {
\t\t\t\tregulator-name = "vreg_pmu_rfa_cmn_0p8";
\t\t\t\tphandle = <0x611>;
\t\t\t};

\t\t\tldo1 {
\t\t\t\tregulator-name = "vreg_pmu_aon_0p8";
\t\t\t\tphandle = <0x612>;
\t\t\t};

\t\t\tldo2 {
\t\t\t\tregulator-name = "vreg_pmu_wlcx_0p8";
\t\t\t\tphandle = <0x613>;
\t\t\t};

\t\t\tldo3 {
\t\t\t\tregulator-name = "vreg_pmu_wlmx_0p8";
\t\t\t\tphandle = <0x614>;
\t\t\t};

\t\t\tldo4 {
\t\t\t\tregulator-name = "vreg_pmu_btcmx_0p8";
\t\t\t\tphandle = <0x615>;
\t\t\t};

\t\t\tldo5 {
\t\t\t\tregulator-name = "vreg_pmu_pcie_1p8";
\t\t\t\tphandle = <0x616>;
\t\t\t};

\t\t\tldo6 {
\t\t\t\tregulator-name = "vreg_pmu_pcie_0p9";
\t\t\t\tphandle = <0x617>;
\t\t\t};

\t\t\tldo7 {
\t\t\t\tregulator-name = "vreg_pmu_rfa_0p8";
\t\t\t\tphandle = <0x618>;
\t\t\t};

\t\t\tldo8 {
\t\t\t\tregulator-name = "vreg_pmu_rfa_1p2";
\t\t\t\tphandle = <0x619>;
\t\t\t};

\t\t\tldo9 {
\t\t\t\tregulator-name = "vreg_pmu_rfa_1p7";
\t\t\t\tphandle = <0x61a>;
\t\t\t};
\t\t};
\t};

\tdisplay-panel-avdd-regulator {
\t\tcompatible = "regulator-fixed";
\t\tregulator-name = "display_panel_avdd";
\t\tregulator-min-microvolt = <5500000>;
\t\tregulator-max-microvolt = <5500000>;
\t\tgpio = <0x9e 64 0>;
\t\tenable-active-high;
\t\tstartup-delay-us = <4000>;
\t\tregulator-boot-on;
\t\tpinctrl-names = "default";
\t\tpinctrl-0 = <0x581>;
\t\tphandle = <0x580>;
\t};

\tfingerprint {
\t\tcompatible = "goodix,gf3626";
\t\tinterrupt-parent = <0x9e>;
\t\tinterrupts = <40 1>;
\t\treset-gpios = <0x9e 41 1>;
\t\tvdd-supply = <0x339>;
\t\tfirmware-name = "goodixfp";
\t\tpinctrl-names = "default";
\t\tpinctrl-0 = <0x900>;
\t};

\tdtbo-stubs {
\t\tstub-clock-dispcc { };
\t\tstub-qupv3-se13-i2c { };
\t\tstub-qupv3-se14-i2c { };
\t\tstub-qupv3-se4-i2c { };
\t\tstub-qupv3-se9-i2c { };
\t\tstub-ufshc-mem { };
\t\tstub-ufsphy-mem { };
\t};

"""
    dts = insert_before_node(dts, "/soc", top_nodes)

    soc_ml_nodes = """\t\tipa@3f40000 {
\t\t\tcompatible = "qcom,sm8450-ipa";
\t\t\tiommus = <0x96 0x5c0 0x0 0x96 0x5c2 0x0>;
\t\t\treg = <0x03f40000 0x10000 0x03f50000 0x5000 0x03e04000 0xfc000>;
\t\t\treg-names = "ipa-reg", "ipa-shared", "gsi";
\t\t\tinterrupts-extended = <0x01 0x00 654 0x01 0x01 0x00 432 0x04 0xc6 0x00 0x01 0xc6 0x01 0x01>;
\t\t\tinterrupt-names = "ipa", "gsi", "ipa-clock-query", "ipa-setup-ready";
\t\t\tclocks = <0x1f 12>;
\t\t\tclock-names = "core";
\t\t\tinterconnects = <0x42 5 0 0x43 1 0 0x9c 2 0 0x9d 17 0>;
\t\t\tinterconnect-names = "memory", "config";
\t\t\tqcom,qmp = <0x41>;
\t\t\tqcom,smem-states = <0xc5 0x00 0xc5 0x01>;
\t\t\tqcom,smem-state-names = "ipa-clock-enabled-valid", "ipa-clock-enabled";
\t\t\tqcom,gsi-loader = "self";
\t\t\tmemory-region = <0x264>;
\t\t\tfirmware-name = "qcom/sm8450/ipa_fws.mdt";
\t\t\tstatus = "okay";
\t\t};

\t\tphy-ml@88e3000 {
\t\t\tcompatible = "qcom,sm8450-usb-hs-phy", "qcom,usb-snps-hs-7nm-phy";
\t\t\treg = <0x88e3000 0x400>;
\t\t\tstatus = "okay";
\t\t\t#phy-cells = <0x00>;
\t\t\tclocks = <0x1f 0x00>;
\t\t\tclock-names = "ref";
\t\t\tresets = <0x23 0x15>;
\t\t\tvdda-pll-supply = <0x577>;
\t\t\tvdda18-supply = <0x57a>;
\t\t\tvdda33-supply = <0x578>;
\t\t\tqcom,squelch-detector-bp = <0xfffff7d6>;
\t\t\tqcom,hs-disconnect-bp = <0x86c>;
\t\t\tqcom,hs-amplitude-bp = <0xa6e>;
\t\t\tqcom,pre-emphasis-duration-bp = <0x4e20>;
\t\t\tqcom,pre-emphasis-amplitude-bp = <0x9c40>;
\t\t\tqcom,hs-rise-fall-time-bp = <0xffffeffc>;
\t\t\tqcom,hs-crossover-voltage-microvolt = <0xffff86e8>;
\t\t\tqcom,hs-output-impedance-micro-ohms = <0x27ac40>;
\t\t\tqcom,ls-fs-output-impedance-bp = <0x00>;
\t\t\tphandle = <0x57b>;
\t\t};

\t\tusb-ml@a600000 {
\t\t\tcompatible = "qcom,sm8450-dwc3", "qcom,snps-dwc3";
\t\t\tiommus = <0x96 0x0 0x0>;
\t\t\treg = <0xa600000 0xfc100>;
\t\t\tstatus = "okay";
\t\t\tclocks = <0x23 0x14 0x23 0xa9 0x23 0x0c 0x23 0xae 0x23 0xab 0x23 0xaf>;
\t\t\tclock-names = "cfg_noc", "core", "iface", "sleep", "mock_utmi", "xo";
\t\t\tassigned-clocks = <0x23 0xab 0x23 0xa9>;
\t\t\tassigned-clock-rates = <0x124f800 0xbebc200>;
\t\t\tinterrupts-extended = <0x01 0x00 0x85 0x04 0x01 0x00 0x82 0x04 0x01 0x00 0x83 0x04 0x3d 0x0e 0x03 0x3d 0x0f 0x03 0x3d 0x11 0x04>;
\t\t\tinterrupt-names = "dwc_usb3", "pwr_event", "hs_phy_irq", "dp_hs_phy_irq", "dm_hs_phy_irq", "ss_phy_irq";
\t\t\tpower-domains = <0x23 0x03>;
\t\t\tresets = <0x23 0x1a>;
\t\t\tsnps,dis_u2_susphy_quirk;
\t\t\tsnps,dis_u3_susphy_quirk;
\t\t\tsnps,dis_enblslpm_quirk;
\t\t\tsnps,dis-u1-entry-quirk;
\t\t\tsnps,dis-u2-entry-quirk;
\t\t\tqcom,select-utmi-as-pipe-clk;
\t\t\tdr_mode = "otg";
\t\t\tusb-role-switch;
\t\t\trole-switch-default-mode = "peripheral";
\t\t\tmaximum-speed = "high-speed";
\t\t\tphys = <0x57b>;
\t\t\tphy-names = "usb2-phy";

\t\t\tports {
\t\t\t\t#address-cells = <1>;
\t\t\t\t#size-cells = <0>;

\t\t\t\tport@0 {
\t\t\t\t\treg = <0>;

\t\t\t\t\tendpoint {
\t\t\t\t\t\tphandle = <0x901>;
\t\t\t\t\t};
\t\t\t\t};
\t\t\t};
\t\t};

\t\tgeniqup-ml@8c0000 {
\t\t\tcompatible = "qcom,geni-se-qup";
\t\t\treg = <0x8c0000 0x2000>;
\t\t\tclock-names = "m-ahb", "s-ahb";
\t\t\tclocks = <0x23 0x8a 0x23 0x8b>;
\t\t\tiommus = <0x96 0x483 0x00>;
\t\t\t#address-cells = <0x01>;
\t\t\t#size-cells = <0x01>;
\t\t\tranges;
\t\t\tstatus = "okay";

\t\t\tserial@894000 {
\t\t\t\tcompatible = "qcom,geni-uart";
\t\t\t\treg = <0x894000 0x4000>;
\t\t\t\tclock-names = "se";
\t\t\t\tclocks = <0x23 0x82>;
\t\t\t\tpinctrl-names = "default";
\t\t\t\tpinctrl-0 = <0x607>;
\t\t\t\tinterrupts = <0x00 0x24b 0x04>;
\t\t\t\tinterconnects = <0xc7 0x02 0x07 0xc7 0x05 0x07 0x9c 0x02 0x07 0x9d 0x1f 0x07>;
\t\t\t\tinterconnect-names = "qup-core", "qup-config";
\t\t\t\tstatus = "okay";

\t\t\t\tbluetooth {
\t\t\t\t\tcompatible = "qcom,wcn6855-bt";
\t\t\t\t\tvddrfacmn-supply = <0x611>;
\t\t\t\t\tvddaon-supply = <0x612>;
\t\t\t\t\tvddwlcx-supply = <0x613>;
\t\t\t\t\tvddwlmx-supply = <0x614>;
\t\t\t\t\tvddbtcmx-supply = <0x615>;
\t\t\t\t\tvddrfa0p8-supply = <0x618>;
\t\t\t\t\tvddrfa1p2-supply = <0x619>;
\t\t\t\t\tvddrfa1p7-supply = <0x61a>;
\t\t\t\t};
\t\t\t};
\t\t};

\t\tphy-ml@1c06000 {
\t\t\tcompatible = "qcom,sm8450-qmp-gen3x1-pcie-phy";
\t\t\treg = <0x1c06000 0x2000>;
\t\t\tclocks = <0x23 0x2f 0x23 0x31 0x23 0x32 0x23 0x34 0x23 0x36>;
\t\t\tclock-names = "aux", "cfg_ahb", "ref", "rchng", "pipe";
\t\t\tclock-output-names = "pcie_0_pipe_clk";
\t\t\t#clock-cells = <0x00>;
\t\t\t#phy-cells = <0x00>;
\t\t\tresets = <0x23 0x07>;
\t\t\treset-names = "phy";
\t\t\tassigned-clocks = <0x23 0x34>;
\t\t\tassigned-clock-rates = <0x5f5e100>;
\t\t\tvdda-phy-supply = <0x577>;
\t\t\tvdda-pll-supply = <0x589>;
\t\t\tstatus = "okay";
\t\t\tphandle = <0x620>;
\t\t};

\t\tpcie-ml@1c00000 {
\t\t\tcompatible = "qcom,pcie-sm8450-pcie0";
\t\t\treg = <0x1c00000 0x3000 0x60000000 0xf1d 0x60000f20 0xa8 0x60001000 0x1000 0x60100000 0x100000>;
\t\t\treg-names = "parf", "dbi", "elbi", "atu", "config";
\t\t\tdevice_type = "pci";
\t\t\tlinux,pci-domain = <0x00>;
\t\t\tbus-range = <0x00 0xff>;
\t\t\tnum-lanes = <0x01>;
\t\t\t#address-cells = <0x03>;
\t\t\t#size-cells = <0x02>;
\t\t\tranges = <0x1000000 0x00 0x00 0x60200000 0x00 0x100000 0x2000000 0x00 0x60300000 0x60300000 0x00 0x3d00000>;
\t\t\tinterrupts = <0x00 0x8d 0x04 0x00 0x8e 0x04 0x00 0x8f 0x04 0x00 0x90 0x04 0x00 0x91 0x04 0x00 0x92 0x04 0x00 0x93 0x04 0x00 0x94 0x04 0x00 0x8c 0x04>;
\t\t\tinterrupt-names = "msi0", "msi1", "msi2", "msi3", "msi4", "msi5", "msi6", "msi7", "global";
\t\t\t#interrupt-cells = <0x01>;
\t\t\tinterrupt-map-mask = <0x00 0x00 0x00 0x07>;
\t\t\tinterrupt-map = <0x00 0x00 0x00 0x01 0x01 0x00 0x95 0x04 0x00 0x00 0x00 0x02 0x01 0x00 0x96 0x04 0x00 0x00 0x00 0x03 0x01 0x00 0x97 0x04 0x00 0x00 0x00 0x04 0x01 0x00 0x98 0x04>;
\t\t\tinterconnects = <0xc3 0x01 0x07 0x43 0x01 0x07 0x9c 0x02 0x07 0x9d 0x33 0x07>;
\t\t\tinterconnect-names = "pcie-mem", "cpu-pcie";
\t\t\tclocks = <0x23 0x36 0x23 0x37 0x620 0x1f 0x00 0x23 0x2f 0x23 0x31 0x23 0x33 0x23 0x38 0x23 0x39 0x23 0x1a 0x23 0x08 0x23 0x09>;
\t\t\tclock-names = "pipe", "pipe_mux", "phy_pipe", "ref", "aux", "cfg", "bus_master", "bus_slave", "slave_q2a", "ddrss_sf_tbu", "aggre0", "aggre1";
\t\t\tiommu-map = <0x00 0x96 0x1c00 0x00 0x01 0x100 0x96 0x1c01 0x00 0x01>;
\t\t\tresets = <0x23 0x04>;
\t\t\treset-names = "pci";
\t\t\tpower-domains = <0x23 0x00>;
\t\t\tphys = <0x620>;
\t\t\tphy-names = "pciephy";
\t\t\tperst-gpios = <0x9e 0x5e 0x01>;
\t\t\twake-gpios = <0x9e 0x60 0x00>;
\t\t\tpinctrl-names = "default";
\t\t\tpinctrl-0 = <0x606>;
\t\t\toperating-points-v2 = <0x622>;
\t\t\tstatus = "okay";
\t\t\tmax-link-speed = <2>;
\t\t\tphandle = <0x621>;

\t\t\topp-table {
\t\t\t\tcompatible = "operating-points-v2";
\t\t\t\tphandle = <0x622>;

\t\t\t\topp-2500000 {
\t\t\t\t\topp-hz = <0x00 0x2625a0>;
\t\t\t\t\trequired-opps = <0x585>;
\t\t\t\t\topp-peak-kBps = <0x3d090 0x01>;
\t\t\t\t\topp-level = <0x01>;
\t\t\t\t};

\t\t\t\topp-5000000 {
\t\t\t\t\topp-hz = <0x00 0x4c4b40>;
\t\t\t\t\trequired-opps = <0x585>;
\t\t\t\t\topp-peak-kBps = <0x7a120 0x01>;
\t\t\t\t\topp-level = <0x02>;
\t\t\t\t};

\t\t\t\topp-8000000 {
\t\t\t\t\topp-hz = <0x00 0x7a1200>;
\t\t\t\t\trequired-opps = <0x588>;
\t\t\t\t\topp-peak-kBps = <0xf05b4 0x01>;
\t\t\t\t\topp-level = <0x03>;
\t\t\t\t};
\t\t\t};

\t\t\tpcie@0 {
\t\t\t\tdevice_type = "pci";
\t\t\t\treg = <0x00 0x00 0x00 0x00 0x00>;
\t\t\t\tbus-range = <0x01 0xff>;
\t\t\t\t#address-cells = <0x03>;
\t\t\t\t#size-cells = <0x02>;
\t\t\t\tranges;
\t\t\t\tphandle = <0x623>;

\t\t\t\twifi@0 {
\t\t\t\t\tcompatible = "pci17cb,1103";
\t\t\t\t\treg = <0x10000 0x00 0x00 0x00 0x00>;
\t\t\t\t\tvddrfacmn-supply = <0x611>;
\t\t\t\t\tvddaon-supply = <0x612>;
\t\t\t\t\tvddwlcx-supply = <0x613>;
\t\t\t\t\tvddwlmx-supply = <0x614>;
\t\t\t\t\tvddpcie1p8-supply = <0x616>;
\t\t\t\t\tvddpcie0p9-supply = <0x617>;
\t\t\t\t\tvddrfa0p8-supply = <0x618>;
\t\t\t\t\tvddrfa1p2-supply = <0x619>;
\t\t\t\t\tvddrfa1p8-supply = <0x61a>;
\t\t\t\t};
\t\t\t};
\t\t};

\t\tdma-controller-ml@900000 {
\t\t\tcompatible = "qcom,sm8450-gpi-dma", "qcom,sm6350-gpi-dma";
\t\t\t#dma-cells = <3>;
\t\t\treg = <0x900000 0x60000>;
\t\t\tinterrupts = <0x00 244 0x04 0x00 245 0x04 0x00 246 0x04 0x00 247 0x04 0x00 248 0x04 0x00 249 0x04 0x00 250 0x04 0x00 251 0x04 0x00 252 0x04 0x00 253 0x04 0x00 254 0x04 0x00 255 0x04>;
\t\t\tdma-channels = <12>;
\t\t\tdma-channel-mask = <0x7e>;
\t\t\tiommus = <0x96 0x5b6 0x00>;
\t\t\tdma-coherent;
\t\t\tstatus = "okay";
\t\t\tphandle = <0x635>;
\t\t};

\t\tgeniqup-ml@9c0000 {
\t\t\tcompatible = "qcom,geni-se-qup";
\t\t\treg = <0x9c0000 0x2000>;
\t\t\tclock-names = "m-ahb", "s-ahb";
\t\t\tclocks = <0x23 0x86 0x23 0x87>;
\t\t\tiommus = <0x96 0x5a3 0x00>;
\t\t\tdma-coherent;
\t\t\t#address-cells = <0x01>;
\t\t\t#size-cells = <0x01>;
\t\t\tranges;
\t\t\tstatus = "okay";

\t\t\ti2c-ml@990000 {
\t\t\t\tcompatible = "qcom,geni-i2c";
\t\t\t\treg = <0x990000 0x4000>;
\t\t\t\tclock-names = "se";
\t\t\t\tclocks = <0x23 0x5e>;
\t\t\t\tpinctrl-names = "default";
\t\t\t\tpinctrl-0 = <0x632>;
\t\t\t\tinterrupts = <0x00 0x25d 0x04>;
\t\t\t\t#address-cells = <0x01>;
\t\t\t\t#size-cells = <0x00>;
\t\t\t\tinterconnects = <0xc7 0x00 0x07 0xc7 0x03 0x07 0xc8 0x02 0x07 0x9c 0x0c 0x07>;
\t\t\t\tinterconnect-names = "qup-core", "qup-config";
\t\t\t\tdmas = <0x635 0 4 3 0x635 1 4 3>;
\t\t\t\tdma-names = "tx", "rx";
\t\t\t\tclock-frequency = <400000>;
\t\t\t\tstatus = "okay";

\t\t\t\ttouchscreen@4b {
\t\t\t\t\tcompatible = "syna,s3908";
\t\t\t\t\treg = <0x4b>;
\t\t\t\t\tinterrupt-parent = <0x9e>;
\t\t\t\t\tinterrupts = <21 0x08>;
\t\t\t\t\treset-gpios = <0x9e 20 0x01>;
\t\t\t\t\tvdd-supply = <0x630>;
\t\t\t\t\tvcc-supply = <0x631>;
\t\t\t\t\tpinctrl-names = "default";
\t\t\t\t\tpinctrl-0 = <0x633 0x634>;
\t\t\t\t};
\t\t\t};

\t\t\tserial@99c000 {
\t\t\t\tcompatible = "qcom,geni-debug-uart";
\t\t\t\treg = <0x99c000 0x4000>;
\t\t\t\tclock-names = "se";
\t\t\t\tclocks = <0x23 0x64>;
\t\t\t\tinterrupts = <0x00 0x260 0x04>;
\t\t\t\tstatus = "okay";
\t\t\t};
\t\t};

\t\tdma-controller-ml@a00000 {
\t\t\tcompatible = "qcom,sm8450-gpi-dma", "qcom,sm6350-gpi-dma";
\t\t\t#dma-cells = <3>;
\t\t\treg = <0xa00000 0x60000>;
\t\t\tinterrupts = <0x00 279 0x04 0x00 280 0x04 0x00 281 0x04 0x00 282 0x04 0x00 283 0x04 0x00 284 0x04 0x00 293 0x04 0x00 294 0x04 0x00 295 0x04 0x00 296 0x04 0x00 297 0x04 0x00 298 0x04>;
\t\t\tdma-channels = <12>;
\t\t\tdma-channel-mask = <0x7e>;
\t\t\tiommus = <0x96 0x56 0x00>;
\t\t\tdma-coherent;
\t\t\tstatus = "okay";
\t\t\tphandle = <0x711>;
\t\t};

\t\tgeniqup-ml@ac0000 {
\t\t\tcompatible = "qcom,geni-se-qup";
\t\t\treg = <0xac0000 0x6000>;
\t\t\tclock-names = "m-ahb", "s-ahb";
\t\t\tclocks = <0x23 136 0x23 137>;
\t\t\tiommus = <0x96 0x43 0x00>;
\t\t\tdma-coherent;
\t\t\tinterconnects = <0xc7 1 0x07 0xc7 4 0x07>;
\t\t\tinterconnect-names = "qup-core";
\t\t\t#address-cells = <0x01>;
\t\t\t#size-cells = <0x01>;
\t\t\tranges;
\t\t\tstatus = "okay";

\t\t\ti2c-ml@a84000 {
\t\t\t\tcompatible = "qcom,geni-i2c";
\t\t\t\treg = <0xa84000 0x4000>;
\t\t\t\tclock-names = "se";
\t\t\t\tclocks = <0x23 106>;
\t\t\t\tpinctrl-names = "default";
\t\t\t\tpinctrl-0 = <0x710>;
\t\t\t\tinterrupts = <0x00 354 0x04>;
\t\t\t\t#address-cells = <0x01>;
\t\t\t\t#size-cells = <0x00>;
\t\t\t\tinterconnects = <0xc7 1 0x07 0xc7 4 0x07 0xc8 2 0x07 0x9c 12 0x07>;
\t\t\t\tinterconnect-names = "qup-core", "qup-config";
\t\t\t\tdmas = <0x711 0 1 3 0x711 1 1 3>;
\t\t\t\tdma-names = "tx", "rx";
\t\t\t\tclock-frequency = <400000>;
\t\t\t\tstatus = "okay";

\t\t\t\tnfc@28 {
\t\t\t\t\tcompatible = "nxp,nxp-nci-i2c";
\t\t\t\t\treg = <0x28>;
\t\t\t\t\tinterrupt-parent = <0x9e>;
\t\t\t\t\tinterrupts = <46 1>;
\t\t\t\t\tenable-gpios = <0x9e 34 0>;
\t\t\t\t\tfirmware-gpios = <0x9e 45 0>;
\t\t\t\t\tpinctrl-names = "default";
\t\t\t\t\tpinctrl-0 = <0x712>;
\t\t\t\t};
\t\t\t};

\t\t\ti2c-ml@a94000 {
\t\t\t\tcompatible = "qcom,geni-i2c";
\t\t\t\treg = <0xa94000 0x4000>;
\t\t\t\tclock-names = "se";
\t\t\t\tclocks = <0x23 114>;
\t\t\t\tpinctrl-names = "default";
\t\t\t\tpinctrl-0 = <0x73b>;
\t\t\t\tinterrupts = <0x00 358 0x04>;
\t\t\t\t#address-cells = <0x01>;
\t\t\t\t#size-cells = <0x00>;
\t\t\t\tinterconnects = <0xc7 1 0x07 0xc7 4 0x07 0xc8 2 0x07 0x9c 12 0x07>;
\t\t\t\tinterconnect-names = "qup-core", "qup-config";
\t\t\t\tdmas = <0x711 0 5 3 0x711 1 5 3>;
\t\t\t\tdma-names = "tx", "rx";
\t\t\t\tclock-frequency = <400000>;
\t\t\t\tstatus = "okay";

\t\t\t\ttfa98xx@34 {
\t\t\t\t\tcompatible = "nxp,tfa98xx";
\t\t\t\t\treg = <0x34>;
\t\t\t\t\treset-gpios = <0x9e 50 0>;
\t\t\t\t\t#sound-dai-cells = <0>;
\t\t\t\t\tsound-name-prefix = "SpkrLeft";
\t\t\t\t\tphandle = <0x73c>;
\t\t\t\t};

\t\t\t\ttfa98xx@35 {
\t\t\t\t\tcompatible = "nxp,tfa98xx";
\t\t\t\t\treg = <0x35>;
\t\t\t\t\treset-gpios = <0x9e 51 0>;
\t\t\t\t\t#sound-dai-cells = <0>;
\t\t\t\t\tsound-name-prefix = "SpkrRight";
\t\t\t\t\tphandle = <0x73d>;
\t\t\t\t};
\t\t\t};
\t\t};

\t\tcci-ml@ac15000 {
\t\t\tcompatible = "qcom,sm8450-cci", "qcom,msm8996-cci";
\t\t\treg = <0xac15000 0x1000>;
\t\t\tinterrupts = <0x00 460 0x01>;
\t\t\tpower-domains = <0x26 8>;
\t\t\tclocks = <0x26 4 0x26 123 0x26 12 0x26 7 0x26 8>;
\t\t\tclock-names = "camnoc_axi", "slow_ahb_src", "cpas_ahb", "cci", "cci_src";
\t\t\tpinctrl-0 = <0x713 0x714>;
\t\t\tpinctrl-1 = <0x715 0x716>;
\t\t\tpinctrl-names = "default", "sleep";
\t\t\tstatus = "okay";
\t\t\t#address-cells = <1>;
\t\t\t#size-cells = <0>;

\t\t\ti2c-bus@0 {
\t\t\t\treg = <0>;
\t\t\t\tclock-frequency = <400000>;
\t\t\t\t#address-cells = <1>;
\t\t\t\t#size-cells = <0>;

\t\t\t\tcamera@10 {
\t\t\t\t\tcompatible = "sony,imx766";
\t\t\t\t\treg = <0x10>;
\t\t\t\t\tclocks = <0x26 78>;
\t\t\t\t\tassigned-clocks = <0x26 78>;
\t\t\t\t\tassigned-clock-rates = <19200000>;
\t\t\t\t\tpinctrl-names = "default";
\t\t\t\t\tpinctrl-0 = <0x725>;
\t\t\t\t\tvio-supply = <0x729>;
\t\t\t\t\tvana-supply = <0x72d>;
\t\t\t\t\tvana1-supply = <0x72f>;
\t\t\t\t\tvdig-supply = <0x72b>;
\t\t\t\t\treset-gpios = <0x9e 120 1>;
\t\t\t\t\tlens-focus = <0x73a>;
\t\t\t\t\trotation = <90>;
\t\t\t\t\torientation = <1>;

\t\t\t\t\tport {
\t\t\t\t\t\tendpoint {
\t\t\t\t\t\t\tbus-type = <1>;
\t\t\t\t\t\t\tdata-lanes = <0 1 2>;
\t\t\t\t\t\t\tlink-frequencies = /bits/ 64 <537600000>;
\t\t\t\t\t\t\tremote-endpoint = <0x732>;
\t\t\t\t\t\t\tphandle = <0x736>;
\t\t\t\t\t\t};
\t\t\t\t\t};
\t\t\t\t};

\t\t\t\teeprom@50 {
\t\t\t\t\tcompatible = "atmel,24c128";
\t\t\t\t\treg = <0x50>;
\t\t\t\t\tvcc-supply = <0x729>;
\t\t\t\t\tread-only;
\t\t\t\t};

\t\t\t\tcamera-lens@c {
\t\t\t\t\tcompatible = "asahi-kasei,ak7377";
\t\t\t\t\treg = <0x0c>;
\t\t\t\t\tvdd-supply = <0x730>;
\t\t\t\t\tvio-supply = <0x729>;
\t\t\t\t\tphandle = <0x73a>;
\t\t\t\t};
\t\t\t};

\t\t\ti2c-bus@1 {
\t\t\t\treg = <1>;
\t\t\t\tclock-frequency = <400000>;
\t\t\t\t#address-cells = <1>;
\t\t\t\t#size-cells = <0>;

\t\t\t\tcamera@10 {
\t\t\t\t\tcompatible = "samsung,s5kjn1";
\t\t\t\t\treg = <0x10>;
\t\t\t\t\tclocks = <0x26 80>;
\t\t\t\t\tassigned-clocks = <0x26 80>;
\t\t\t\t\tassigned-clock-rates = <19200000>;
\t\t\t\t\tpinctrl-names = "default";
\t\t\t\t\tpinctrl-0 = <0x726>;
\t\t\t\t\tvdda-supply = <0x72e>;
\t\t\t\t\tvddd-supply = <0x72a>;
\t\t\t\t\tvddio-supply = <0x729>;
\t\t\t\t\treset-gpios = <0x9e 24 1>;
\t\t\t\t\trotation = <90>;
\t\t\t\t\torientation = <1>;

\t\t\t\t\tport {
\t\t\t\t\t\tendpoint {
\t\t\t\t\t\t\tdata-lanes = <0 1 2 3>;
\t\t\t\t\t\t\tlink-frequencies = /bits/ 64 <700000000>;
\t\t\t\t\t\t\tremote-endpoint = <0x733>;
\t\t\t\t\t\t\tphandle = <0x737>;
\t\t\t\t\t\t};
\t\t\t\t\t};
\t\t\t\t};

\t\t\t\teeprom@50 {
\t\t\t\t\tcompatible = "atmel,24c256";
\t\t\t\t\treg = <0x50>;
\t\t\t\t\tvcc-supply = <0x729>;
\t\t\t\t\tread-only;
\t\t\t\t};
\t\t\t};
\t\t};

\t\tcci-ml@ac16000 {
\t\t\tcompatible = "qcom,sm8450-cci", "qcom,msm8996-cci";
\t\t\treg = <0xac16000 0x1000>;
\t\t\tinterrupts = <0x00 271 0x01>;
\t\t\tpower-domains = <0x26 8>;
\t\t\tclocks = <0x26 4 0x26 123 0x26 12 0x26 9 0x26 10>;
\t\t\tclock-names = "camnoc_axi", "slow_ahb_src", "cpas_ahb", "cci", "cci_src";
\t\t\tpinctrl-0 = <0x717 0x718>;
\t\t\tpinctrl-1 = <0x719 0x71a>;
\t\t\tpinctrl-names = "default", "sleep";
\t\t\tstatus = "okay";
\t\t\t#address-cells = <1>;
\t\t\t#size-cells = <0>;

\t\t\ti2c-bus@0 {
\t\t\t\treg = <0>;
\t\t\t\tclock-frequency = <400000>;
\t\t\t\t#address-cells = <1>;
\t\t\t\t#size-cells = <0>;

\t\t\t\tcamera@37 {
\t\t\t\t\tcompatible = "galaxycore,gc02m1";
\t\t\t\t\treg = <0x37>;
\t\t\t\t\tclocks = <0x26 82>;
\t\t\t\t\tassigned-clocks = <0x26 82>;
\t\t\t\t\tassigned-clock-rates = <19200000>;
\t\t\t\t\tpinctrl-names = "default";
\t\t\t\t\tpinctrl-0 = <0x727>;
\t\t\t\t\tdovdd-supply = <0x729>;
\t\t\t\t\tavdd-supply = <0x72e>;
\t\t\t\t\treset-gpios = <0x9e 118 1>;
\t\t\t\t\trotation = <270>;
\t\t\t\t\torientation = <1>;

\t\t\t\t\tport {
\t\t\t\t\t\tendpoint {
\t\t\t\t\t\t\tdata-lanes = <0>;
\t\t\t\t\t\t\tlink-frequencies = /bits/ 64 <336000000>;
\t\t\t\t\t\t\tremote-endpoint = <0x735>;
\t\t\t\t\t\t\tphandle = <0x738>;
\t\t\t\t\t\t};
\t\t\t\t\t};
\t\t\t\t};

\t\t\t\teeprom@52 {
\t\t\t\t\tcompatible = "atmel,24c64";
\t\t\t\t\treg = <0x52>;
\t\t\t\t\tvcc-supply = <0x729>;
\t\t\t\t\tread-only;
\t\t\t\t};
\t\t\t};

\t\t\ti2c-bus@1 {
\t\t\t\treg = <1>;
\t\t\t\tclock-frequency = <400000>;
\t\t\t\t#address-cells = <1>;
\t\t\t\t#size-cells = <0>;

\t\t\t\tcamera@10 {
\t\t\t\t\tcompatible = "sony,imx615";
\t\t\t\t\treg = <0x10>;
\t\t\t\t\tclocks = <0x26 84>;
\t\t\t\t\tassigned-clocks = <0x26 84>;
\t\t\t\t\tassigned-clock-rates = <19200000>;
\t\t\t\t\tpinctrl-names = "default";
\t\t\t\t\tpinctrl-0 = <0x728>;
\t\t\t\t\tvio-supply = <0x729>;
\t\t\t\t\tvana-supply = <0x731>;
\t\t\t\t\tvdig-supply = <0x72c>;
\t\t\t\t\treset-gpios = <0x9e 108 1>;
\t\t\t\t\trotation = <270>;
\t\t\t\t\torientation = <0>;

\t\t\t\t\tport {
\t\t\t\t\t\tendpoint {
\t\t\t\t\t\t\tdata-lanes = <0 1 2 3>;
\t\t\t\t\t\t\tlink-frequencies = /bits/ 64 <334400000 643200000 444800000>;
\t\t\t\t\t\t\tremote-endpoint = <0x734>;
\t\t\t\t\t\t\tphandle = <0x739>;
\t\t\t\t\t\t};
\t\t\t\t\t};
\t\t\t\t};

\t\t\t\teeprom@54 {
\t\t\t\t\tcompatible = "atmel,24c64";
\t\t\t\t\treg = <0x54>;
\t\t\t\t\tvcc-supply = <0x729>;
\t\t\t\t\tread-only;
\t\t\t\t};
\t\t\t};
\t\t};

\t\tisp-ml@acb7000 {
\t\t\tcompatible = "qcom,sm8450-camss";
\t\t\treg = <0xacb7000 0xd00 0xacb9000 0xd00 0xacbb000 0xd00 0xacc6000 0xa00 0xacca000 0xa00 0xacb6000 0x1000 0xace4000 0x2000 0xace6000 0x2000 0xace8000 0x2000 0xacea000 0x2000 0xacec000 0x2000 0xacee000 0x2000 0xac62000 0xf000 0xac71000 0xf000 0xac80000 0xf000 0xacc7000 0x1800 0xaccb000 0x1800>;
\t\t\treg-names = "csid0", "csid1", "csid2", "csid_lite0", "csid_lite1", "csid_wrapper", "csiphy0", "csiphy1", "csiphy2", "csiphy3", "csiphy4", "csiphy5", "vfe0", "vfe1", "vfe2", "vfe_lite0", "vfe_lite1";
\t\t\tclocks = <0x26 4 0x26 12 0x26 14 0x26 18 0x26 15 0x26 16 0x26 17 0x26 36 0x26 39 0x26 24 0x26 40 0x26 26 0x26 41 0x26 28 0x26 42 0x26 30 0x26 43 0x26 32 0x26 44 0x26 34 0x26 38 0x23 16 0x26 50 0x26 53 0x26 54 0x26 57 0x26 58 0x26 61 0x26 63 0x26 62 0x26 65 0x26 66>;
\t\t\tclock-names = "camnoc_axi", "cpas_ahb", "cpas_fast_ahb_clk", "cpas_ife_lite", "cpas_vfe0", "cpas_vfe1", "cpas_vfe2", "csid", "csiphy0", "csiphy0_timer", "csiphy1", "csiphy1_timer", "csiphy2", "csiphy2_timer", "csiphy3", "csiphy3_timer", "csiphy4", "csiphy4_timer", "csiphy5", "csiphy5_timer", "csiphy_rx", "gcc_axi_hf", "vfe0", "vfe0_fast_ahb", "vfe1", "vfe1_fast_ahb", "vfe2", "vfe2_fast_ahb", "vfe_lite", "vfe_lite_ahb", "vfe_lite_cphy_rx", "vfe_lite_csid";
\t\t\tinterrupts = <0 464 4 0 466 4 0 640 4 0 468 4 0 359 4 0 477 4 0 478 4 0 479 4 0 448 4 0 122 4 0 89 4 0 465 4 0 467 4 0 641 4 0 469 4 0 360 4>;
\t\t\tinterrupt-names = "csid0", "csid1", "csid2", "csid_lite0", "csid_lite1", "csiphy0", "csiphy1", "csiphy2", "csiphy3", "csiphy4", "csiphy5", "vfe0", "vfe1", "vfe2", "vfe_lite0", "vfe_lite1";
\t\t\tinterconnects = <0x9c 2 3 0x9d 5 3 0x31b 0 7 0x43 1 7>;
\t\t\tinterconnect-names = "ahb", "hf_0_mnoc";
\t\t\tiommus = <0x96 0x800 0x460>;
\t\t\tpower-domains = <0x26 3 0x26 4 0x26 5 0x26 8>;
\t\t\tpower-domain-names = "ife0", "ife1", "ife2", "top";
\t\t\tvdda-phy-supply = <0x577>;
\t\t\tvdda-pll-supply = <0x589>;
\t\t\tstatus = "okay";

\t\t\tports {
\t\t\t\t#address-cells = <1>;
\t\t\t\t#size-cells = <0>;

\t\t\t\tport@0 {
\t\t\t\t\treg = <0>;
\t\t\t\t};

\t\t\t\tport@1 {
\t\t\t\t\treg = <1>;

\t\t\t\t\tendpoint {
\t\t\t\t\t\tbus-type = <1>;
\t\t\t\t\t\tdata-lanes = <0 1 2>;
\t\t\t\t\t\tremote-endpoint = <0x736>;
\t\t\t\t\t\tphandle = <0x732>;
\t\t\t\t\t};
\t\t\t\t};

\t\t\t\tport@2 {
\t\t\t\t\treg = <2>;
\t\t\t\t};

\t\t\t\tport@3 {
\t\t\t\t\treg = <3>;

\t\t\t\t\tendpoint {
\t\t\t\t\t\tclock-lanes = <4>;
\t\t\t\t\t\tdata-lanes = <0 1 2 3>;
\t\t\t\t\t\tremote-endpoint = <0x737>;
\t\t\t\t\t\tphandle = <0x733>;
\t\t\t\t\t};
\t\t\t\t};

\t\t\t\tport@4 {
\t\t\t\t\treg = <4>;

\t\t\t\t\tendpoint {
\t\t\t\t\t\tclock-lanes = <4>;
\t\t\t\t\t\tdata-lanes = <0 1 2 3>;
\t\t\t\t\t\tremote-endpoint = <0x739>;
\t\t\t\t\t\tphandle = <0x734>;
\t\t\t\t\t};
\t\t\t\t};

\t\t\t\tport@5 {
\t\t\t\t\treg = <5>;

\t\t\t\t\tendpoint {
\t\t\t\t\t\tclock-lanes = <4>;
\t\t\t\t\t\tdata-lanes = <0>;
\t\t\t\t\t\tremote-endpoint = <0x738>;
\t\t\t\t\t\tphandle = <0x735>;
\t\t\t\t\t};
\t\t\t\t};
\t\t\t};
\t\t};

"""
    dts = insert_before_node(dts, "/soc/ssusb@a600000", soc_ml_nodes)

    def _ssusb(blk: str) -> str:
        return re.sub(
            r'(?m)^(\t\t\tcompatible = "qcom,dwc-usb3-msm";\n)',
            r'\1\t\t\tstatus = "disabled";\n',
            blk,
            count=1,
        )

    dts = replace_node_body(dts, "/soc/ssusb@a600000", _ssusb)

    mdss_ml = """
\t\tdisplay-subsystem-ml@ae00000 {
\t\t\tcompatible = "qcom,sm8450-mdss";
\t\t\treg = <0xae00000 0x1000>;
\t\t\treg-names = "mdss";
\t\t\tinterconnects = <0x31b 14 0 0x43 3 0>,
\t\t\t\t\t<0x31b 14 0 0x43 3 0>,
\t\t\t\t\t<0x9c 2 3 0x9d 14 3>;
\t\t\tinterconnect-names = "mdp0-mem", "mdp1-mem", "cpu-cfg";
\t\t\tresets = <0x25 0>;
\t\t\tpower-domains = <0x25 0>;
\t\t\tclocks = <0x25 1 0x23 28 0x23 29 0x25 60>;
\t\t\tinterrupts = <0 83 4>;
\t\t\tinterrupt-controller;
\t\t\t#interrupt-cells = <1>;
\t\t\tiommus = <0x96 0x2800 0x402>;
\t\t\t#address-cells = <1>;
\t\t\t#size-cells = <1>;
\t\t\tranges;
\t\t\tstatus = "okay";
\t\t\tphandle = <0x58d>;

\t\t\tdisplay-controller@ae01000 {
\t\t\t\tcompatible = "qcom,sm8450-dpu";
\t\t\t\treg = <0xae01000 0x8f000 0xaeb0000 0x3000>;
\t\t\t\treg-names = "mdp", "vbif";
\t\t\t\tclocks = <0x23 28 0x23 29 0x25 1 0x25 63 0x25 60 0x25 75>;
\t\t\t\tclock-names = "bus", "nrt_bus", "iface", "lut", "core", "vsync";
\t\t\t\tassigned-clocks = <0x25 75>;
\t\t\t\tassigned-clock-rates = <19200000>;
\t\t\t\toperating-points-v2 = <0x594>;
\t\t\t\tpower-domains = <0x572 6>;
\t\t\t\tinterrupt-parent = <0x58d>;
\t\t\t\tinterrupts = <0>;
\t\t\t\tstatus = "okay";

\t\t\t\tports {
\t\t\t\t\t#address-cells = <1>;
\t\t\t\t\t#size-cells = <0>;

\t\t\t\t\tport@0 {
\t\t\t\t\t\treg = <0>;

\t\t\t\t\t\tendpoint {
\t\t\t\t\t\t\tremote-endpoint = <0x58f>;
\t\t\t\t\t\t\tphandle = <0x591>;
\t\t\t\t\t\t};
\t\t\t\t\t};
\t\t\t\t};

\t\t\t\topp-table {
\t\t\t\t\tcompatible = "operating-points-v2";
\t\t\t\t\tphandle = <0x594>;

\t\t\t\t\topp-172000000 {
\t\t\t\t\t\topp-hz = /bits/ 64 <172000000>;
\t\t\t\t\t\trequired-opps = <0x585>;
\t\t\t\t\t};

\t\t\t\t\topp-200000000 {
\t\t\t\t\t\topp-hz = /bits/ 64 <200000000>;
\t\t\t\t\t\trequired-opps = <0x574>;
\t\t\t\t\t};

\t\t\t\t\topp-325000000 {
\t\t\t\t\t\topp-hz = /bits/ 64 <325000000>;
\t\t\t\t\t\trequired-opps = <0x586>;
\t\t\t\t\t};

\t\t\t\t\topp-375000000 {
\t\t\t\t\t\topp-hz = /bits/ 64 <375000000>;
\t\t\t\t\t\trequired-opps = <0x587>;
\t\t\t\t\t};

\t\t\t\t\topp-500000000 {
\t\t\t\t\t\topp-hz = /bits/ 64 <500000000>;
\t\t\t\t\t\trequired-opps = <0x588>;
\t\t\t\t\t};
\t\t\t\t};
\t\t\t};

\t\t\tdsi@ae94000 {
\t\t\t\tcompatible = "qcom,sm8450-dsi-ctrl", "qcom,mdss-dsi-ctrl";
\t\t\t\treg = <0xae94000 0x400>;
\t\t\t\treg-names = "dsi_ctrl";
\t\t\t\tinterrupt-parent = <0x58d>;
\t\t\t\tinterrupts = <4>;
\t\t\t\tclocks = <0x25 3 0x25 6 0x25 65 0x25 55 0x25 1 0x23 28>;
\t\t\t\tclock-names = "byte", "byte_intf", "pixel", "core", "iface", "bus";
\t\t\t\tassigned-clocks = <0x25 4 0x25 66>;
\t\t\t\tassigned-clock-parents = <0x590 0 0x590 1>;
\t\t\t\toperating-points-v2 = <0x595>;
\t\t\t\tpower-domains = <0x572 6>;
\t\t\t\tphys = <0x590>;
\t\t\t\tphy-names = "dsi";
\t\t\t\tvdda-supply = <0x589>;
\t\t\t\t#address-cells = <1>;
\t\t\t\t#size-cells = <0>;
\t\t\t\tstatus = "okay";
\t\t\t\tphandle = <0x58e>;

\t\t\t\tports {
\t\t\t\t\t#address-cells = <1>;
\t\t\t\t\t#size-cells = <0>;

\t\t\t\t\tport@0 {
\t\t\t\t\t\treg = <0>;

\t\t\t\t\t\tendpoint {
\t\t\t\t\t\t\tremote-endpoint = <0x591>;
\t\t\t\t\t\t\tphandle = <0x58f>;
\t\t\t\t\t\t};
\t\t\t\t\t};

\t\t\t\t\tport@1 {
\t\t\t\t\t\treg = <1>;

\t\t\t\t\t\tendpoint {
\t\t\t\t\t\t\tremote-endpoint = <0x593>;
\t\t\t\t\t\t\tdata-lanes = <0 1 2 3>;
\t\t\t\t\t\t\tphandle = <0x592>;
\t\t\t\t\t\t};
\t\t\t\t\t};
\t\t\t\t};

\t\t\t\topp-table {
\t\t\t\t\tcompatible = "operating-points-v2";
\t\t\t\t\tphandle = <0x595>;

\t\t\t\t\topp-187500000 {
\t\t\t\t\t\topp-hz = /bits/ 64 <187500000>;
\t\t\t\t\t\trequired-opps = <0x574>;
\t\t\t\t\t};

\t\t\t\t\topp-300000000 {
\t\t\t\t\t\topp-hz = /bits/ 64 <300000000>;
\t\t\t\t\t\trequired-opps = <0x586>;
\t\t\t\t\t};

\t\t\t\t\topp-358000000 {
\t\t\t\t\t\topp-hz = /bits/ 64 <358000000>;
\t\t\t\t\t\trequired-opps = <0x587>;
\t\t\t\t\t};
\t\t\t\t};

\t\t\t\tpanel@0 {
\t\t\t\t\tcompatible = "samsung,s6e3hc3-amb670yf07";
\t\t\t\t\treg = <0>;
\t\t\t\t\tvddio-supply = <0x58a>;
\t\t\t\t\tvci-supply = <0x58b>;
\t\t\t\t\textvdd-supply = <0x596>;
\t\t\t\t\tavdd-supply = <0x580>;
\t\t\t\t\treset-gpios = <0x9e 3 1>;
\t\t\t\t\tpinctrl-names = "default", "sleep";
\t\t\t\t\tpinctrl-0 = <0x582 0x584>;
\t\t\t\t\tpinctrl-1 = <0x583 0x584>;

\t\t\t\t\tport {

\t\t\t\t\t\tendpoint {
\t\t\t\t\t\t\tremote-endpoint = <0x592>;
\t\t\t\t\t\t\tphandle = <0x593>;
\t\t\t\t\t\t};
\t\t\t\t\t};
\t\t\t\t};
\t\t\t};

\t\t\tphy@ae94400 {
\t\t\t\tcompatible = "qcom,sm8450-dsi-phy-5nm";
\t\t\t\treg = <0xae94400 0x200 0xae94600 0x280 0xae94900 0x260>;
\t\t\t\treg-names = "dsi_phy", "dsi_phy_lane", "dsi_pll";
\t\t\t\t#clock-cells = <1>;
\t\t\t\t#phy-cells = <0>;
\t\t\t\tclocks = <0x25 1 0x1f 0>;
\t\t\t\tclock-names = "iface", "ref";
\t\t\t\tvdds-supply = <0x577>;
\t\t\t\tstatus = "okay";
\t\t\t\tphandle = <0x590>;
\t\t\t};
\t\t};
"""
    dts = insert_after_node(dts, "/soc/qmi-ts-sensors", "\n" + mdss_ml)

    audio_soc_ml = """\t\tlpass_tlmm: pinctrl@3440000 {
\t\t\tcompatible = "qcom,sm8450-lpass-lpi-pinctrl";
\t\t\treg = <0x03440000 0x20000 0x034d0000 0x10000>;
\t\t\tgpio-controller;
\t\t\t#gpio-cells = <2>;
\t\t\tgpio-ranges = <0x703 0 0 23>;
\t\t\tclocks = <0x702 102 1 0x702 103 1>;
\t\t\tclock-names = "core", "audio";
\t\t\tphandle = <0x703>;

\t\t\ttx_swr_active {
\t\t\t\tphandle = <0x704>;
\t\t\t\tclk-pins {
\t\t\t\t\tpins = "gpio0";
\t\t\t\t\tfunction = "swr_tx_clk";
\t\t\t\t\tdrive-strength = <2>;
\t\t\t\t\tslew-rate = <1>;
\t\t\t\t\tbias-disable;
\t\t\t\t};
\t\t\t\tdata-pins {
\t\t\t\t\tpins = "gpio1", "gpio2", "gpio14";
\t\t\t\t\tfunction = "swr_tx_data";
\t\t\t\t\tdrive-strength = <2>;
\t\t\t\t\tslew-rate = <1>;
\t\t\t\t\tbias-bus-hold;
\t\t\t\t};
\t\t\t};

\t\t\trx_swr_active {
\t\t\t\tphandle = <0x705>;
\t\t\t\tclk-pins {
\t\t\t\t\tpins = "gpio3";
\t\t\t\t\tfunction = "swr_rx_clk";
\t\t\t\t\tdrive-strength = <2>;
\t\t\t\t\tslew-rate = <1>;
\t\t\t\t\tbias-disable;
\t\t\t\t};
\t\t\t\tdata-pins {
\t\t\t\t\tpins = "gpio4", "gpio5";
\t\t\t\t\tfunction = "swr_rx_data";
\t\t\t\t\tdrive-strength = <2>;
\t\t\t\t\tslew-rate = <1>;
\t\t\t\t\tbias-bus-hold;
\t\t\t\t};
\t\t\t};

\t\t\tdmic01_default {
\t\t\t\tphandle = <0x706>;
\t\t\t\tclk-pins {
\t\t\t\t\tpins = "gpio6";
\t\t\t\t\tfunction = "dmic1_clk";
\t\t\t\t\tdrive-strength = <8>;
\t\t\t\t\toutput-high;
\t\t\t\t};
\t\t\t\tdata-pins {
\t\t\t\t\tpins = "gpio7";
\t\t\t\t\tfunction = "dmic1_data";
\t\t\t\t\tdrive-strength = <8>;
\t\t\t\t};
\t\t\t};

\t\t\tdmic23_default {
\t\t\t\tphandle = <0x707>;
\t\t\t\tclk-pins {
\t\t\t\t\tpins = "gpio8";
\t\t\t\t\tfunction = "dmic2_clk";
\t\t\t\t\tdrive-strength = <8>;
\t\t\t\t\toutput-high;
\t\t\t\t};
\t\t\t\tdata-pins {
\t\t\t\t\tpins = "gpio9";
\t\t\t\t\tfunction = "dmic2_data";
\t\t\t\t\tdrive-strength = <8>;
\t\t\t\t};
\t\t\t};
\t\t};

""" + VAMACRO_ML_TEMPLATE + """

\t\tcodec@3200000 {
\t\t\tcompatible = "qcom,sm8450-lpass-rx-macro";
\t\t\treg = <0x03200000 0x1000>;
\t\t\tclocks = <0x702 64 1 0x702 70 1 0x702 102 1 0x702 103 1 0x70e>;
\t\t\tclock-names = "mclk", "npl", "macro", "dcodec", "fsgen";
\t\t\t#clock-cells = <0>;
\t\t\tclock-output-names = "mclk";
\t\t\t#sound-dai-cells = <1>;
\t\t\tphandle = <0x708>;
\t\t};

""" + SWR1_ML_TEMPLATE + """

\t\tcodec@3220000 {
\t\t\tcompatible = "qcom,sm8450-lpass-tx-macro";
\t\t\treg = <0x03220000 0x1000>;
\t\t\tclocks = <0x702 64 1 0x702 70 1 0x702 102 1 0x702 103 1 0x70e>;
\t\t\tclock-names = "mclk", "npl", "macro", "dcodec", "fsgen";
\t\t\t#clock-cells = <0>;
\t\t\tclock-output-names = "mclk";
\t\t\t#sound-dai-cells = <1>;
\t\t\tphandle = <0x70b>;
\t\t};

\t\tsoundwire@33b0000 {
\t\t\tcompatible = "qcom,soundwire-v1.7.0";
\t\t\treg = <0x033b0000 0x2000>;
\t\t\tinterrupts = <0 496 4 0 520 4>;
\t\t\tinterrupt-names = "core", "wakeup";
\t\t\tclocks = <0x70b>;
\t\t\tclock-names = "iface";
\t\t\tlabel = "TX";
\t\t\tpinctrl-0 = <0x704>;
\t\t\tpinctrl-names = "default";
\t\t\tqcom,din-ports = <4>;
\t\t\tqcom,dout-ports = <0>;
\t\t\tqcom,ports-sinterval-low = /bits/ 8 <0x01 0x01 0x03 0x03>;
\t\t\tqcom,ports-offset1 = /bits/ 8 <0x00 0x00 0x01 0x01>;
\t\t\tqcom,ports-offset2 = /bits/ 8 <0x00 0x00 0x00 0x00>;
\t\t\tqcom,ports-hstart = /bits/ 8 <0xff 0xff 0xff 0xff>;
\t\t\tqcom,ports-hstop = /bits/ 8 <0xff 0xff 0xff 0xff>;
\t\t\tqcom,ports-word-length = /bits/ 8 <0xff 0xff 0xff 0xff>;
\t\t\tqcom,ports-block-pack-mode = /bits/ 8 <0xff 0xff 0xff 0xff>;
\t\t\tqcom,ports-block-group-count = /bits/ 8 <0xff 0xff 0xff 0xff>;
\t\t\tqcom,ports-lane-control = /bits/ 8 <0x01 0x02 0x00 0x00>;
\t\t\t#address-cells = <2>;
\t\t\t#size-cells = <0>;
\t\t\t#sound-dai-cells = <1>;
\t\t\tstatus = "okay";
\t\t\tphandle = <0x70c>;

\t\t\tcodec@0,3 {
\t\t\t\tcompatible = "sdw20217010d00";
\t\t\t\treg = <0 3>;
\t\t\t\tqcom,tx-port-mapping = <1 1 2 3>;
\t\t\t\tphandle = <0x70d>;
\t\t\t};
\t\t};"""
    dts = insert_after_node(dts, "/soc/display-subsystem-ml@ae00000", "\n" + audio_soc_ml)

    audio_root_ml = """\taudio-codec {
\t\tcompatible = "qcom,wcd9385-codec";
\t\tpinctrl-names = "default";
\t\tpinctrl-0 = <0x2fc>;
\t\tqcom,micbias1-microvolt = <1800000>;
\t\tqcom,micbias2-microvolt = <2700000>;
\t\tqcom,micbias3-microvolt = <1800000>;
\t\tqcom,micbias4-microvolt = <1800000>;
\t\tqcom,mbhc-buttons-vthreshold-microvolt = <75000 150000 237000 500000 500000 500000 500000 500000>;
\t\tqcom,mbhc-headset-vthreshold-microvolt = <1700000>;
\t\tqcom,mbhc-headphone-vthreshold-microvolt = <50000>;
\t\tqcom,rx-device = <0x70a>;
\t\tqcom,tx-device = <0x70d>;
\t\treset-gpios = <0x9e 43 1>;
\t\tvdd-buck-supply = <0x600>;
\t\tvdd-rxtx-supply = <0x600>;
\t\tvdd-io-supply = <0x600>;
\t\tvdd-mic-bias-supply = <0x579>;
\t\t#sound-dai-cells = <1>;
\t\tphandle = <0x70f>;
\t};

""" + SOUND_ML_TEMPLATE + """"""
    dts = insert_after_node(dts, "/soc", "\n" + audio_root_ml)
    return dts


REMOTEPROC_STATUSES = {
    "/soc/remoteproc-adsp@03000000": "okay",
    "/soc/remoteproc-cdsp@32300000": "okay",
    "/soc/remoteproc-mss@04080000": "okay",
    "/soc/remoteproc-slpi@02400000": "okay",
}

ADSP_ML_TEMPLATE = """\t\tremoteproc-adsp@03000000 {
\t\t\tcompatible = "qcom,sm8450-adsp-pas";
\t\t\treg = <0x3000000 0x10000>;
\t\t\tinterrupts-extended = <0x3d 0x06 0x01 0x45 0x00 0x00 0x45 0x01 0x00 0x45 0x02 0x00 0x45 0x03 0x00>;
\t\t\tinterrupt-names = "wdog", "fatal", "ready", "handover", "stop-ack";
\t\t\tclocks = <0x1f 0x00>;
\t\t\tclock-names = "xo";
\t\t\tpower-domains = <0x572 4 0x572 5>;
\t\t\tpower-domain-names = "lcx", "lmx";
\t\t\tmemory-region = <0x44>;
\t\t\tqcom,qmp = <0x41>;
\t\t\tqcom,smem-states = <0x46 0x00>;
\t\t\tqcom,smem-state-names = "stop";
\t\t\tfirmware-name = "qcom/sm8450/adsp.mdt";
\t\t\tstatus = "__ADSP_STATUS__";
\t\t\tphandle = <0xa9>;

\t\t\tglink-edge {
\t\t\t\tinterrupts-extended = <0x47 0x03 0x00 0x01>;
\t\t\t\tmboxes = <0x47 0x03 0x00>;
\t\t\t\tlabel = "lpass";
\t\t\t\tqcom,remote-pid = <0x02>;
\t\t\t\tphandle = <0x312>;

\t\t\t\tqcom,gpr {
\t\t\t\t\tstatus = "disabled";
\t\t\t\t\tphandle = <0x56b>;

\t\t\t\t\tq6prm {
\t\t\t\t\t\tphandle = <0x56c>;
\t\t\t\t\t};
\t\t\t\t};

\t\t\t\tgpr {
\t\t\t\t\tcompatible = "qcom,gpr";
\t\t\t\t\tqcom,glink-channels = "adsp_apps";
\t\t\t\t\tqcom,domain = <2>;
\t\t\t\t\tqcom,intents = <512 20>;
\t\t\t\t\t#address-cells = <1>;
\t\t\t\t\t#size-cells = <0>;

\t\t\t\t\tq6apm: service@1 {
\t\t\t\t\t\tcompatible = "qcom,q6apm";
\t\t\t\t\t\treg = <1>;
\t\t\t\t\t\t#sound-dai-cells = <0>;
\t\t\t\t\t\tqcom,protection-domain = "avs/audio", "msm/adsp/audio_pd";
\t\t\t\t\t\tphandle = <0x700>;

\t\t\t\t\t\tdais {
\t\t\t\t\t\t\tcompatible = "qcom,q6apm-dais";
\t\t\t\t\t\t\tiommus = <0x96 0x1801 0x0>;
\t\t\t\t\t\t};

\t\t\t\t\t\tbedais {
\t\t\t\t\t\t\tcompatible = "qcom,q6apm-lpass-dais";
\t\t\t\t\t\t\t#sound-dai-cells = <1>;
\t\t\t\t\t\t\t#address-cells = <1>;
\t\t\t\t\t\t\t#size-cells = <0>;
\t\t\t\t\t\t\tphandle = <0x701>;

\t\t\t\t\t\t\tdai@20 {
\t\t\t\t\t\t\t\treg = <20>;
\t\t\t\t\t\t\t\tclocks = <0x702 5 1>;
\t\t\t\t\t\t\t\tclock-names = "bclk";
\t\t\t\t\t\t\t};
\t\t\t\t\t\t};
\t\t\t\t\t};

\t\t\t\t\tq6prm: service@2 {
\t\t\t\t\t\tcompatible = "qcom,q6prm";
\t\t\t\t\t\treg = <2>;
\t\t\t\t\t\tqcom,protection-domain = "avs/audio", "msm/adsp/audio_pd";

\t\t\t\t\t\tclock-controller {
\t\t\t\t\t\t\tcompatible = "qcom,q6prm-lpass-clocks";
\t\t\t\t\t\t\t#clock-cells = <2>;
\t\t\t\t\t\t\tphandle = <0x702>;
\t\t\t\t\t\t};
\t\t\t\t\t};
\t\t\t\t};

\t\t\t\tfastrpc {
\t\t\t\t\tcompatible = "qcom,fastrpc";
\t\t\t\t\tqcom,glink-channels = "fastrpcglink-apps-dsp";
\t\t\t\t\tlabel = "adsp";
\t\t\t\t\tqcom,non-secure-domain;
\t\t\t\t\t#address-cells = <1>;
\t\t\t\t\t#size-cells = <0>;

\t\t\t\t\tcompute-cb@3 {
\t\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\t\treg = <3>;
\t\t\t\t\t\tiommus = <0x96 0x1803 0x0>;
\t\t\t\t\t};

\t\t\t\t\tcompute-cb@4 {
\t\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\t\treg = <4>;
\t\t\t\t\t\tiommus = <0x96 0x1804 0x0>;
\t\t\t\t\t};

\t\t\t\t\tcompute-cb@5 {
\t\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\t\treg = <5>;
\t\t\t\t\t\tiommus = <0x96 0x1805 0x0>;
\t\t\t\t\t};
\t\t\t\t};
\t\t\t};
\t\t};"""

CDSP_ML_TEMPLATE = """\t\tremoteproc-cdsp@32300000 {
\t\t\tcompatible = "qcom,sm8450-cdsp-pas";
\t\t\treg = <0x32300000 0x10000>;
\t\t\tinterrupts-extended = <0x01 0x00 0x242 0x01 0x4a 0x00 0x00 0x4a 0x01 0x00 0x4a 0x02 0x00 0x4a 0x03 0x00>;
\t\t\tinterrupt-names = "wdog", "fatal", "ready", "handover", "stop-ack";
\t\t\tclocks = <0x1f 0x00>;
\t\t\tclock-names = "xo";
\t\t\tpower-domains = <0x572 0 0x572 10>;
\t\t\tpower-domain-names = "cx", "mxc";
\t\t\tinterconnects = <0x49 0x01 0x00 0x43 0x01 0x00>;
\t\t\tmemory-region = <0x48>;
\t\t\tqcom,qmp = <0x41>;
\t\t\tqcom,smem-states = <0x4b 0x00>;
\t\t\tqcom,smem-state-names = "stop";
\t\t\tfirmware-name = "qcom/sm8450/cdsp.mdt";
\t\t\tstatus = "__CDSP_STATUS__";
\t\t\tphandle = <0xa5>;

\t\t\tglink-edge {
\t\t\t\tinterrupts-extended = <0x47 0x06 0x00 0x01>;
\t\t\t\tmboxes = <0x47 0x06 0x00>;
\t\t\t\tlabel = "cdsp";
\t\t\t\tqcom,remote-pid = <0x05>;

\t\t\t\tqcom,msm_cdsprm_rpmsg {
\t\t\t\t\tstatus = "disabled";

\t\t\t\t\tqcom,msm_cdsp_rm {
\t\t\t\t\t\tphandle = <0x313>;
\t\t\t\t\t};
\t\t\t\t};

\t\t\t\tfastrpc {
\t\t\t\t\tcompatible = "qcom,fastrpc";
\t\t\t\t\tqcom,glink-channels = "fastrpcglink-apps-dsp";
\t\t\t\t\tlabel = "cdsp";
\t\t\t\t\tqcom,non-secure-domain;
\t\t\t\t\t#address-cells = <1>;
\t\t\t\t\t#size-cells = <0>;

\t\t\t\t\tcompute-cb@1 {
\t\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\t\treg = <1>;
\t\t\t\t\t\tiommus = <0x96 0x2161 0x0400>,
\t\t\t\t\t\t\t <0x96 0x1021 0x1420>;
\t\t\t\t\t};

\t\t\t\t\tcompute-cb@2 {
\t\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\t\treg = <2>;
\t\t\t\t\t\tiommus = <0x96 0x2162 0x0400>,
\t\t\t\t\t\t\t <0x96 0x1022 0x1420>;
\t\t\t\t\t};

\t\t\t\t\tcompute-cb@3 {
\t\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\t\treg = <3>;
\t\t\t\t\t\tiommus = <0x96 0x2163 0x0400>,
\t\t\t\t\t\t\t <0x96 0x1023 0x1420>;
\t\t\t\t\t};

\t\t\t\t\tcompute-cb@4 {
\t\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\t\treg = <4>;
\t\t\t\t\t\tiommus = <0x96 0x2164 0x0400>,
\t\t\t\t\t\t\t <0x96 0x1024 0x1420>;
\t\t\t\t\t};

\t\t\t\t\tcompute-cb@5 {
\t\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\t\treg = <5>;
\t\t\t\t\t\tiommus = <0x96 0x2165 0x0400>,
\t\t\t\t\t\t\t <0x96 0x1025 0x1420>;
\t\t\t\t\t};

\t\t\t\t\tcompute-cb@6 {
\t\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\t\treg = <6>;
\t\t\t\t\t\tiommus = <0x96 0x2166 0x0400>,
\t\t\t\t\t\t\t <0x96 0x1026 0x1420>;
\t\t\t\t\t};

\t\t\t\t\tcompute-cb@7 {
\t\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\t\treg = <7>;
\t\t\t\t\t\tiommus = <0x96 0x2167 0x0400>,
\t\t\t\t\t\t\t <0x96 0x1027 0x1420>;
\t\t\t\t\t};

\t\t\t\t\tcompute-cb@8 {
\t\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\t\treg = <8>;
\t\t\t\t\t\tiommus = <0x96 0x2168 0x0400>,
\t\t\t\t\t\t\t <0x96 0x1028 0x1420>;
\t\t\t\t\t};
\t\t\t\t};
\t\t\t};
\t\t};"""

MPSS_ML_TEMPLATE = """\t\tremoteproc-mss@04080000 {
\t\t\tcompatible = "qcom,sm8450-mpss-pas";
\t\t\treg = <0x4080000 0x10000>;
\t\t\tinterrupts-extended = <0x01 0x00 0x108 0x01 0x54 0x00 0x01 0x54 0x01 0x01 0x54 0x02 0x01 0x54 0x03 0x01 0x54 0x07 0x01>;
\t\t\tinterrupt-names = "wdog", "fatal", "ready", "handover", "stop-ack", "shutdown-ack";
\t\t\tclocks = <0x1f 0x00>;
\t\t\tclock-names = "xo";
\t\t\tpower-domains = <0x572 0x00 0x572 0x0c>;
\t\t\tpower-domain-names = "cx", "mss";
\t\t\tmemory-region = <0x53>;
\t\t\tqcom,qmp = <0x41>;
\t\t\tqcom,smem-states = <0x55 0x00>;
\t\t\tqcom,smem-state-names = "stop";
\t\t\tfirmware-name = "qcom/sm8450/modem.mdt";
\t\t\tstatus = "__MPSS_STATUS__";
\t\t\tphandle = <0x315>;

\t\t\tglink-edge {
\t\t\t\tinterrupts-extended = <0x47 0x02 0x00 0x01>;
\t\t\t\tmboxes = <0x47 0x02 0x00>;
\t\t\t\tlabel = "modem";
\t\t\t\tqcom,remote-pid = <0x01>;
\t\t\t};
\t\t};"""


MSM_FASTRPC_STUB_TEMPLATE = """\t\tqcom,msm_fastrpc {
\t\t\tstatus = "disabled";
\t\t\tphandle = <0x350>;
\t\t};"""


RMTFS_MEM_PATH = "/reserved-memory/memory@a0400000"
# QCOM_SCM_VMID_MSS_MSA = 0x0f (include/dt-bindings/firmware/qcom,scm.h)
RMTFS_MEM_TEMPLATE = """\t\tmemory@a0400000 {
\t\t\tcompatible = "qcom,rmtfs-mem";
\t\t\treg = <0x00 0xa0400000 0x00 0x280000>;
\t\t\tno-map;
\t\t\tqcom,client-id = <0x01>;
\t\t\tqcom,vmid = <0x0f>;
\t\t};"""


def sync_rmtfs_mem(dtb_path: str) -> None:
    """Ensure the relocated qcom,rmtfs-mem node exists in an extracted hybrid DTB."""
    with tempfile.NamedTemporaryFile(suffix=".dts") as tf:
        subprocess.run(
            ["dtc", "-q", "-I", "dtb", "-O", "dts", "-o", tf.name, dtb_path],
            check=True,
        )
        dts_txt = open(tf.name, "r", encoding="utf-8").read()
        try:
            dts_txt = replace_node(dts_txt, RMTFS_MEM_PATH, RMTFS_MEM_TEMPLATE)
        except KeyError:
            dts_txt = insert_after_node(
                dts_txt, "/reserved-memory/splash_region", "\n" + RMTFS_MEM_TEMPLATE
            )
        with open(tf.name, "w", encoding="utf-8") as f:
            f.write(dts_txt)
        subprocess.run(
            ["dtc", "-q", "-I", "dts", "-O", "dtb", "-o", dtb_path, tf.name],
            check=True,
        )


def render_adsp_ml(status: str) -> str:
    return ADSP_ML_TEMPLATE.replace("__ADSP_STATUS__", status)


def render_cdsp_ml(status: str) -> str:
    return CDSP_ML_TEMPLATE.replace("__CDSP_STATUS__", status)


def render_mpss_ml(status: str) -> str:
    return MPSS_ML_TEMPLATE.replace("__MPSS_STATUS__", status)


def sync_remoteproc_statuses(dtb_path: str) -> None:
    """Sync remoteproc node definitions and statuses in an extracted hybrid DTB."""
    adsp_path = "/soc/remoteproc-adsp@03000000"
    cdsp_path = "/soc/remoteproc-cdsp@32300000"
    mpss_path = "/soc/remoteproc-mss@04080000"

    def _has_node(node_path: str) -> bool:
        return (
            subprocess.run(
                ["fdtget", dtb_path, node_path, "compatible"],
                capture_output=True,
                text=True,
                check=False,
            ).returncode
            == 0
        )

    compat = subprocess.run(
        ["fdtget", dtb_path, mpss_path, "compatible"],
        capture_output=True,
        text=True,
        check=False,
    )
    need_mpss = compat.returncode == 0 and compat.stdout.strip() != "qcom,sm8450-mpss-pas"
    need_adsp_fastrpc = not _has_node(f"{adsp_path}/glink-edge/fastrpc")
    need_cdsp_fastrpc = not _has_node(f"{cdsp_path}/glink-edge/fastrpc")
    need_msm_fastrpc_stub = _has_node("/soc/qcom,msm_fastrpc/qcom,msm_fastrpc_compute_cb1")

    if need_mpss or need_adsp_fastrpc or need_cdsp_fastrpc or need_msm_fastrpc_stub:
        with tempfile.NamedTemporaryFile(suffix=".dts") as tf:
            subprocess.run(
                ["dtc", "-q", "-I", "dtb", "-O", "dts", "-o", tf.name, dtb_path],
                check=True,
            )
            dts_txt = open(tf.name, "r", encoding="utf-8").read()
            if need_mpss:
                dts_txt = replace_node(
                    dts_txt, mpss_path, render_mpss_ml(REMOTEPROC_STATUSES[mpss_path])
                )
            if need_adsp_fastrpc:
                dts_txt = replace_node(
                    dts_txt, adsp_path, render_adsp_ml(REMOTEPROC_STATUSES[adsp_path])
                )
            if need_cdsp_fastrpc:
                dts_txt = replace_node(
                    dts_txt, cdsp_path, render_cdsp_ml(REMOTEPROC_STATUSES[cdsp_path])
                )
            if need_msm_fastrpc_stub:
                try:
                    dts_txt = replace_node(
                        dts_txt, "/soc/qcom,msm_fastrpc", MSM_FASTRPC_STUB_TEMPLATE
                    )
                except KeyError:
                    pass
            with open(tf.name, "w", encoding="utf-8") as f:
                f.write(dts_txt)
            subprocess.run(
                ["dtc", "-q", "-I", "dts", "-O", "dtb", "-o", dtb_path, tf.name],
                check=True,
            )

    for node_path, target in REMOTEPROC_STATUSES.items():
        cur = subprocess.run(
            ["fdtget", dtb_path, node_path, "status"],
            capture_output=True,
            text=True,
            check=False,
        )
        if cur.returncode == 0 and cur.stdout.strip() == target:
            continue
        subprocess.run(
            ["fdtput", "-t", "s", dtb_path, node_path, "status", target],
            check=True,
        )


def patch_remoteprocs(dts: str) -> str:
    def _aoss(blk: str) -> str:
        return set_prop(
            blk,
            "compatible",
            '\t\t\tcompatible = "qcom,sm8450-aoss-qmp", "qcom,aoss-qmp";',
        )

    dts = replace_node_body(dts, "/soc/power-controller@c300000", _aoss)

    dts = replace_node(
        dts,
        "/soc/remoteproc-adsp@03000000",
        render_adsp_ml(REMOTEPROC_STATUSES["/soc/remoteproc-adsp@03000000"]),
    )
    dts = replace_node(
        dts,
        "/soc/remoteproc-cdsp@32300000",
        render_cdsp_ml(REMOTEPROC_STATUSES["/soc/remoteproc-cdsp@32300000"]),
    )

    slpi_ml = """\t\tremoteproc-slpi@02400000 {
\t\t\tcompatible = "qcom,sm8450-slpi-pas";
\t\t\treg = <0x2400000 0x4000>;
\t\t\tinterrupts-extended = <0x3d 0x09 0x01 0x4d 0x00 0x01 0x4d 0x01 0x01 0x4d 0x02 0x01 0x4d 0x03 0x01>;
\t\t\tinterrupt-names = "wdog", "fatal", "ready", "handover", "stop-ack";
\t\t\tclocks = <0x1f 0x00>;
\t\t\tclock-names = "xo";
\t\t\tpower-domains = <0x572 4 0x572 5>;
\t\t\tpower-domain-names = "lcx", "lmx";
\t\t\tmemory-region = <0x4c>;
\t\t\tqcom,qmp = <0x41>;
\t\t\tqcom,smem-states = <0x4e 0x00>;
\t\t\tqcom,smem-state-names = "stop";
\t\t\tfirmware-name = "qcom/sm8450/slpi.mdt";
\t\t\tstatus = "okay";
\t\t\tphandle = <0x51>;

\t\t\tglink-edge {
\t\t\t\tinterrupts-extended = <0x47 0x04 0x00 0x01>;
\t\t\t\tmboxes = <0x47 0x04 0x00>;
\t\t\t\tlabel = "slpi";
\t\t\t\tqcom,remote-pid = <0x03>;

\t\t\t\tfastrpc {
\t\t\t\t\tcompatible = "qcom,fastrpc";
\t\t\t\t\tqcom,glink-channels = "fastrpcglink-apps-dsp";
\t\t\t\t\tlabel = "sdsp";
\t\t\t\t\tqcom,non-secure-domain;
\t\t\t\t\t#address-cells = <1>;
\t\t\t\t\t#size-cells = <0>;

\t\t\t\t\tcompute-cb@1 {
\t\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\t\treg = <1>;
\t\t\t\t\t\tiommus = <0x96 0x0541 0x0>;
\t\t\t\t\t};

\t\t\t\t\tcompute-cb@2 {
\t\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\t\treg = <2>;
\t\t\t\t\t\tiommus = <0x96 0x0542 0x0>;
\t\t\t\t\t};

\t\t\t\t\tcompute-cb@3 {
\t\t\t\t\t\tcompatible = "qcom,fastrpc-compute-cb";
\t\t\t\t\t\treg = <3>;
\t\t\t\t\t\tiommus = <0x96 0x0543 0x0>;
\t\t\t\t\t};
\t\t\t\t};
\t\t\t};
\t\t};"""
    dts = replace_node(dts, "/soc/remoteproc-slpi@02400000", slpi_ml)

    dts = replace_node(
        dts,
        "/soc/remoteproc-mss@04080000",
        render_mpss_ml(REMOTEPROC_STATUSES["/soc/remoteproc-mss@04080000"]),
    )

    pmic_glink_ml = """\t\tqcom,pmic_glink {
\t\t\tcompatible = "qcom,sm8450-pmic-glink", "qcom,pmic-glink";
\t\t\t#address-cells = <1>;
\t\t\t#size-cells = <0>;

\t\t\tconnector@0 {
\t\t\t\tcompatible = "usb-c-connector";
\t\t\t\treg = <0>;
\t\t\t\tpower-role = "dual";
\t\t\t\tdata-role = "dual";

\t\t\t\tports {
\t\t\t\t\t#address-cells = <1>;
\t\t\t\t\t#size-cells = <0>;

\t\t\t\t\tport@0 {
\t\t\t\t\t\treg = <0>;

\t\t\t\t\t\tendpoint {
\t\t\t\t\t\t\tremote-endpoint = <0x901>;
\t\t\t\t\t\t};
\t\t\t\t\t};
\t\t\t\t};
\t\t\t};
\t\t};

\t\tqcom,pmic_glink_legacy_stubs {
\t\t\tstatus = "disabled";

\t\t\tqcom,battery_charger {
\t\t\t\tstatus = "disabled";
\t\t\t\tphandle = <0x317>;
\t\t\t};

\t\t\tqcom,ucsi {
\t\t\t\tstatus = "disabled";
\t\t\t\tphandle = <0x318>;
\t\t\t};

\t\t\tqcom,altmode {
\t\t\t\tstatus = "disabled";
\t\t\t\t#altmode-cells = <0x01>;
\t\t\t\tphandle = <0x319>;
\t\t\t};
\t\t};"""
    dts = replace_node(dts, "/soc/qcom,pmic_glink", pmic_glink_ml)

    def _disable(blk: str) -> str:
        return set_prop(blk, "status", '\t\t\tstatus = "disabled";')

    dts = replace_node_body(dts, "/soc/qcom,pmic_glink_log", _disable)
    return dts


def patch_pmic_leds(dts: str) -> str:
    pm8350c_ml = """
\t\t\tqcom,pm8350c@2 {
\t\t\t\tcompatible = "qcom,spmi-pmic";
\t\t\t\treg = <0x02 0x00>;
\t\t\t\t#address-cells = <0x01>;
\t\t\t\t#size-cells = <0x00>;

\t\t\t\tled-controller@ee00 {
\t\t\t\t\tcompatible = "qcom,pm8350c-flash-led", "qcom,spmi-flash-led";
\t\t\t\t\treg = <0xee00>;
\t\t\t\t\tstatus = "okay";

\t\t\t\t\tled-0 {
\t\t\t\t\t\tfunction = "flash";
\t\t\t\t\t\tcolor = <0>;
\t\t\t\t\t\tled-sources = <1>, <4>;
\t\t\t\t\t\tled-max-microamp = <500000>;
\t\t\t\t\t\tflash-max-microamp = <1500000>;
\t\t\t\t\t\tflash-max-timeout-us = <1280000>;
\t\t\t\t\t};

\t\t\t\t\tled-1 {
\t\t\t\t\t\tfunction = "flash";
\t\t\t\t\t\tcolor = <4>;
\t\t\t\t\t\tled-sources = <2>, <3>;
\t\t\t\t\t\tled-max-microamp = <500000>;
\t\t\t\t\t\tflash-max-microamp = <1500000>;
\t\t\t\t\t\tflash-max-timeout-us = <1280000>;
\t\t\t\t\t};
\t\t\t\t};

\t\t\t\tpwm {
\t\t\t\t\tcompatible = "qcom,pm8350c-pwm";
\t\t\t\t\t#pwm-cells = <2>;
\t\t\t\t\tstatus = "okay";
\t\t\t\t};
\t\t\t};

\t\t\tqcom,pmr735b@5 {
\t\t\t\treg = <0x05 0x00>;
\t\t\t\tstatus = "disabled";
\t\t\t};

\t\t\tqcom,pm8010j@9 {
\t\t\t\treg = <0x09 0x00>;
\t\t\t\tstatus = "disabled";
\t\t\t};
"""

    def _add_pm8350c(blk: str) -> str:
        idx = blk.rfind("\t\t};")
        assert idx != -1
        return blk[:idx] + pm8350c_ml + blk[idx:]

    return replace_node_body(dts, "/soc/qcom,spmi@c42d000", _add_pm8350c)


def patch_gpu(dts: str) -> str:
    adreno_smmu_ml = (
        "\t\tiommu@3da0000 {\n"
        "\t\t\tcompatible = \"qcom,sm8450-smmu-500\", \"qcom,adreno-smmu\", \"qcom,smmu-500\", \"arm,mmu-500\";\n"
        "\t\t\treg = <0x3da0000 0x40000>;\n"
        "\t\t\t#iommu-cells = <2>;\n"
        "\t\t\t#global-interrupts = <1>;\n"
        "\t\t\tinterrupts = <0x00 673 0x04 0x00 678 0x04 0x00 679 0x04 0x00 680 0x04 0x00 681 0x04 0x00 682 0x04 0x00 683 0x04 0x00 684 0x04 0x00 685 0x04 0x00 686 0x04 0x00 687 0x04 0x00 422 0x04 0x00 476 0x04 0x00 574 0x04 0x00 575 0x04 0x00 576 0x04 0x00 577 0x04 0x00 659 0x04 0x00 661 0x04 0x00 664 0x04 0x00 665 0x04 0x00 666 0x04 0x00 668 0x04 0x00 669 0x04 0x00 699 0x04 0x00 700 0x04>;\n"
        "\t\t\tclocks = <0x27 4 0x27 22 0x27 18 0x23 45 0x23 46 0x27 0>;\n"
        "\t\t\tclock-names = \"gmu\", \"hub\", \"hlos\", \"bus\", \"iface\", \"ahb\";\n"
        "\t\t\tpower-domains = <0x27 1>;\n"
        "\t\t\tdma-coherent;\n"
        "\t\t\tphandle = <0x132>;\n"
        "\t\t};"
    )
    dts = replace_node(dts, "/soc/kgsl-smmu@3da0000", adreno_smmu_ml)

    gpu_ml = (
        "\t\tgmu@3d6a000 {\n"
        "\t\t\tcompatible = \"qcom,adreno-gmu-730.1\", \"qcom,adreno-gmu\";\n"
        "\t\t\treg = <0x3d6a000 0x35000 0x3d50000 0x10000 0xb290000 0x10000>;\n"
        "\t\t\treg-names = \"gmu\", \"rscc\", \"gmu_pdc\";\n"
        "\t\t\tinterrupts = <0x00 304 0x04 0x00 305 0x04>;\n"
        "\t\t\tinterrupt-names = \"hfi\", \"gmu\";\n"
        "\t\t\tclocks = <0x27 0 0x27 4 0x27 7 0x23 25 0x23 45 0x27 22 0x27 8>;\n"
        "\t\t\tclock-names = \"ahb\", \"gmu\", \"cxo\", \"axi\", \"memnoc\", \"hub\", \"demet\";\n"
        "\t\t\tpower-domains = <0x27 1 0x27 0>;\n"
        "\t\t\tpower-domain-names = \"cx\", \"gx\";\n"
        "\t\t\tiommus = <0x132 5 0x400>;\n"
        "\t\t\tqcom,qmp = <0x41>;\n"
        "\t\t\toperating-points-v2 = <0x71c>;\n"
        "\t\t\tstatus = \"okay\";\n"
        "\t\t\tphandle = <0x71b>;\n\n"
        "\t\t\topp-table {\n"
        "\t\t\t\tcompatible = \"operating-points-v2\";\n"
        "\t\t\t\tphandle = <0x71c>;\n\n"
        "\t\t\t\topp-500000000 {\n"
        "\t\t\t\t\topp-hz = /bits/ 64 <500000000>;\n"
        "\t\t\t\t\topp-level = <128>;\n"
        "\t\t\t\t};\n\n"
        "\t\t\t\topp-200000000 {\n"
        "\t\t\t\t\topp-hz = /bits/ 64 <200000000>;\n"
        "\t\t\t\t\topp-level = <64>;\n"
        "\t\t\t\t};\n"
        "\t\t\t};\n"
        "\t\t};\n\n"
        "\t\tgpu@3d00000 {\n"
        "\t\t\tcompatible = \"qcom,adreno-730.1\", \"qcom,adreno\";\n"
        "\t\t\treg = <0x3d00000 0x40000 0x3d9e000 0x1000 0x3d61000 0x800>;\n"
        "\t\t\treg-names = \"kgsl_3d0_reg_memory\", \"cx_mem\", \"cx_dbgc\";\n"
        "\t\t\tinterrupts = <0x00 300 0x04>;\n"
        "\t\t\tiommus = <0x132 0 0x400 0x132 1 0x400>;\n"
        "\t\t\toperating-points-v2 = <0x71d>;\n"
        "\t\t\tqcom,gmu = <0x71b>;\n"
        "\t\t\t#cooling-cells = <2>;\n"
        "\t\t\tstatus = \"okay\";\n"
        "\t\t\tphandle = <0x6a>;\n\n"
        "\t\t\tzap-shader {\n"
        "\t\t\t\tmemory-region = <0x252>;\n"
        "\t\t\t\tfirmware-name = \"qcom/sm8450/a730_zap.mdt\";\n"
        "\t\t\t};\n\n"
        "\t\t\topp-table {\n"
        "\t\t\t\tcompatible = \"operating-points-v2\";\n"
        "\t\t\t\tphandle = <0x71d>;\n\n"
        "\t\t\t\topp-818000000 { opp-hz = /bits/ 64 <818000000>; opp-level = <384>; };\n"
        "\t\t\t\topp-791000000 { opp-hz = /bits/ 64 <791000000>; opp-level = <320>; };\n"
        "\t\t\t\topp-734000000 { opp-hz = /bits/ 64 <734000000>; opp-level = <256>; };\n"
        "\t\t\t\topp-640000000 { opp-hz = /bits/ 64 <640000000>; opp-level = <224>; };\n"
        "\t\t\t\topp-599000000 { opp-hz = /bits/ 64 <599000000>; opp-level = <192>; };\n"
        "\t\t\t\topp-545000000 { opp-hz = /bits/ 64 <545000000>; opp-level = <144>; };\n"
        "\t\t\t\topp-492000000 { opp-hz = /bits/ 64 <492000000>; opp-level = <128>; };\n"
        "\t\t\t\topp-421000000 { opp-hz = /bits/ 64 <421000000>; opp-level = <80>; };\n"
        "\t\t\t\topp-350000000 { opp-hz = /bits/ 64 <350000000>; opp-level = <64>; };\n"
        "\t\t\t\topp-317000000 { opp-hz = /bits/ 64 <317000000>; opp-level = <64>; };\n"
        "\t\t\t\topp-285000000 { opp-hz = /bits/ 64 <285000000>; opp-level = <56>; };\n"
        "\t\t\t\topp-220000000 { opp-hz = /bits/ 64 <220000000>; opp-level = <56>; };\n"
        "\t\t\t};\n"
        "\t\t};"
    )
    dts = replace_node(dts, "/soc/qcom,kgsl-3d0@3d00000", gpu_ml)
    for old_kgsl_stub in ("/soc/qcom,kgsl-iommu@3da0000", "/soc/qcom,gmu@3d69000"):
        dts = replace_node_body(
            dts,
            old_kgsl_stub,
            lambda b: set_prop(b, "status", '\t\t\tstatus = "disabled";'),
        )
    return dts


def patch_ufs(dts: str) -> str:
    ufs_ml = (
        "\t\tcrypto@1d88000 {\n"
        "\t\t\tcompatible = \"qcom,sm8450-inline-crypto-engine\", \"qcom,inline-crypto-engine\";\n"
        "\t\t\treg = <0x1d88000 0x18000>;\n"
        "\t\t\tclocks = <0x23 154 0x23 150>;\n"
        "\t\t\tclock-names = \"core\", \"iface\";\n"
        "\t\t\tpower-domains = <0x23 2>;\n"
        "\t\t\tphandle = <0x721>;\n"
        "\t\t};\n\n"
        "\t\tphy-ml@1d87000 {\n"
        "\t\t\tcompatible = \"qcom,sm8450-qmp-ufs-phy\";\n"
        "\t\t\treg = <0x1d87000 0x1000>;\n"
        "\t\t\tclock-names = \"ref\", \"ref_aux\", \"qref\";\n"
        "\t\t\tclocks = <0x1f 0 0x23 157 0x23 149>;\n"
        "\t\t\tpower-domains = <0x23 2>;\n"
        "\t\t\tresets = <0x720 0>;\n"
        "\t\t\treset-names = \"ufsphy\";\n"
        "\t\t\tvdda-phy-supply = <0x577>;\n"
        "\t\t\tvdda-pll-supply = <0x589>;\n"
        "\t\t\t#clock-cells = <1>;\n"
        "\t\t\t#phy-cells = <0>;\n"
        "\t\t\tstatus = \"okay\";\n"
        "\t\t\tphandle = <0x722>;\n"
        "\t\t};\n\n"
        "\t\tufshc-ml@1d84000 {\n"
        "\t\t\tcompatible = \"qcom,sm8450-ufshc\", \"qcom,ufshc\", \"jedec,ufs-2.0\";\n"
        "\t\t\treg = <0x1d84000 0x3000>;\n"
        "\t\t\tinterrupts = <0x00 265 0x04>;\n"
        "\t\t\tphys = <0x722>;\n"
        "\t\t\tphy-names = \"ufsphy\";\n"
        "\t\t\tlanes-per-direction = <2>;\n"
        "\t\t\t#reset-cells = <1>;\n"
        "\t\t\tresets = <0x23 25>;\n"
        "\t\t\treset-names = \"rst\";\n"
        "\t\t\tpower-domains = <0x23 2>;\n"
        "\t\t\tiommus = <0x96 0xe0 0x0>;\n"
        "\t\t\tdma-coherent;\n"
        "\t\t\tinterconnects = <0x9b 4 0 0x43 1 0 0x9c 2 0 0x9d 38 0>;\n"
        "\t\t\tinterconnect-names = \"ufs-ddr\", \"cpu-ufs\";\n"
        "\t\t\tclock-names = \"core_clk\", \"bus_aggr_clk\", \"iface_clk\", \"core_clk_unipro\", \"ref_clk\", \"tx_lane0_sync_clk\", \"rx_lane0_sync_clk\", \"rx_lane1_sync_clk\";\n"
        "\t\t\tclocks = <0x23 151 0x23 10 0x23 150 0x23 166 0x1f 0 0x23 164 0x23 160 0x23 162>;\n"
        "\t\t\tfreq-table-hz = <75000000 300000000 0 0 0 0 75000000 300000000 75000000 300000000 0 0 0 0 0 0>;\n"
        "\t\t\tqcom,ice = <0x721>;\n"
        "\t\t\treset-gpios = <0x9e 210 1>;\n"
        "\t\t\tvcc-supply = <0x723>;\n"
        "\t\t\tvcc-max-microamp = <1100000>;\n"
        "\t\t\tvccq-supply = <0x724>;\n"
        "\t\t\tvccq-max-microamp = <1200000>;\n"
        "\t\t\tvdd-hba-supply = <0x724>;\n"
        "\t\t\tstatus = \"okay\";\n"
        "\t\t\tphandle = <0x720>;\n"
        "\t\t};\n"
    )
    return insert_after_node(dts, "/soc/ufshc@1d84000", "\n" + ufs_ml)


def patch_symbols(dts: str) -> str:
    # Prune unused Coresight debug/trace symbols so the modified DTB stays well
    # within stock dtb0's 493,518-byte slot while retaining all symbols needed
    # by ABL and dtbo_ferrari.dtb.
    coresight_prefixes = (
        "/soc/tpda@", "/soc/tpdm@", "/soc/funnel", "/soc/replicator",
        "/soc/tmc@", "/soc/cti@", "/soc/ete", "/soc/ssc_etm", "/soc/audio_etm",
        "/soc/tpdm_", "/soc/lpass_stm", "/soc/sensor_stm", "/soc/tgu@",
        "/soc/qcom,cam-cpas@ac13000/camera-bus-nodes",
    )

    def _syms(blk: str) -> str:
        blk = blk.replace('"/soc/pinctrl@f000000', '"/soc/pinctrl@f100000')
        blk = blk.replace('"/soc/qcom,kgsl-3d0@3d00000', '"/soc/gpu@3d00000')
        out_lines = []
        for line in blk.splitlines(keepends=True):
            if re.match(r'^\t\t(?:CPU_PD[0-7]|CLUSTER_PD)\s*=', line):
                continue
            if any(p in line for p in coresight_prefixes):
                continue
            out_lines.append(line)
        blk = "".join(out_lines)
        if 'framebuffer0 =' not in blk:
            blk = re.sub(
                r'(?m)^(\t__symbols__\s*\{\n)',
                r'\1\t\tframebuffer0 = "/chosen/framebuffer@b8000000";\n',
                blk,
                count=1,
            )
        blk = blk.replace(
            '"/soc/qcom,pmic_glink/qcom,battery_charger"',
            '"/soc/qcom,pmic_glink_legacy_stubs/qcom,battery_charger"',
        ).replace(
            '"/soc/qcom,pmic_glink/qcom,ucsi"',
            '"/soc/qcom,pmic_glink_legacy_stubs/qcom,ucsi"',
        ).replace(
            '"/soc/qcom,pmic_glink/qcom,altmode"',
            '"/soc/qcom,pmic_glink_legacy_stubs/qcom,altmode"',
        ).replace(
            '"/soc/rsc@17a00000/rpmh-regulator-ldoc11/regulator-pm8350c-l11"',
            '"/soc/rsc@17a00000/regulators-1/ldo11"',
        ).replace(
            '"/soc/clock-controller@af00000"',
            '"/dtbo-stubs/stub-clock-dispcc"',
        ).replace(
            '"/soc/ufshc@1d84000"',
            '"/dtbo-stubs/stub-ufshc-mem"',
        ).replace(
            '"/soc/ufsphy_mem@1d87000"',
            '"/dtbo-stubs/stub-ufsphy-mem"',
        ).replace(
            '"/soc/i2c@990000"',
            '"/dtbo-stubs/stub-qupv3-se4-i2c"',
        ).replace(
            '"/soc/i2c@a84000"',
            '"/dtbo-stubs/stub-qupv3-se9-i2c"',
        ).replace(
            '"/soc/i2c@a94000"',
            '"/dtbo-stubs/stub-qupv3-se13-i2c"',
        ).replace(
            '"/soc/i2c@a98000"',
            '"/dtbo-stubs/stub-qupv3-se14-i2c"',
        )
        return blk

    return replace_node_body(dts, "/__symbols__", _syms)


def build_hybrid_dts(stock_dtb0: bytes, bootargs: str) -> str:
    with tempfile.TemporaryDirectory() as td:
        dtb_in = os.path.join(td, "stock.dtb")
        dts_raw = os.path.join(td, "stock.dts")
        with open(dtb_in, "wb") as f:
            f.write(stock_dtb0)
        subprocess.run(
            ["dtc", "-q", "-I", "dtb", "-O", "dts", "-o", dts_raw, dtb_in],
            check=True,
        )
        dts = open(dts_raw, "r", encoding="utf-8").read()

    dts = patch_chosen_and_reserved(dts, bootargs)
    dts = patch_cpus_and_psci(dts)
    dts = patch_clocks_and_watchdog(dts)
    dts = patch_pinctrl(dts)
    dts = patch_interconnects(dts)
    dts = patch_disable_stock_stubs(dts)
    dts = patch_apps_rsc_and_smmu(dts)
    dts = patch_add_mainline_nodes(dts)
    dts = patch_remoteprocs(dts)
    dts = patch_pmic_leds(dts)
    dts = patch_gpu(dts)
    dts = patch_ufs(dts)
    dts = patch_symbols(dts)
    return dts


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--stock-vendor-boot", help="Path to stock vendor_boot_a_A12.img")
    src.add_argument("--stock-dtb", help="Path to raw extracted dtb0 blob")
    p.add_argument("--out-dtb", required=True, help="Output compiled hybrid DTB")
    p.add_argument("--out-dts", help="Optional output generated hybrid DTS")
    p.add_argument("--bootargs", default=DEFAULT_BOOTARGS, help="/chosen/bootargs string")
    args = p.parse_args()

    if args.stock_vendor_boot:
        stock_dtb0 = extract_dtb0_from_vendor_boot(args.stock_vendor_boot)
    else:
        stock_dtb0 = open(args.stock_dtb, "rb").read()

    dts = build_hybrid_dts(stock_dtb0, args.bootargs)

    with tempfile.TemporaryDirectory() as td:
        dts_path = args.out_dts or os.path.join(td, "hybrid.dts")
        with open(dts_path, "w", encoding="utf-8") as f:
            f.write(dts)
        subprocess.run(
            ["dtc", "-q", "-@", "-I", "dts", "-O", "dtb", "-o", args.out_dtb, dts_path],
            check=True,
        )


if __name__ == "__main__":
    main()

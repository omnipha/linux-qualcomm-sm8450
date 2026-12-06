#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Convert a mainline-layout device tree into Qualcomm vendor layout.

Why (Issue #10):
    The stock Android 12 kernel of the realme GT 2 Pro is a Qualcomm vendor
    kernel (5.10.66-android12). It expects the *vendor* device tree layout
    that the stock DTB uses:

        /soc                       #address-cells = <1>; #size-cells = <1>;
                                  ranges = <0x0 0x0 0x0 0xffffffff>;
        /soc/qcom,qup_uart@99c000  reg = <0x99c000 0x4000>;        (2 cells)

    Our mainline DTB uses the mainline layout:

        /soc@0                     #address-cells = <2>; #size-cells = <2>;
        /soc@0/geniqup@9c0000/serial@99c000
                                  reg = <0x0 0x99c000 0x0 0x4000>; (4 cells)

    A vendor driver that reads "reg" with of_property_read_u32() therefore
    reads the wrong address/size and the kernel dies early (no console).

    This tool rewrites a decompiled DTS:
      * renames /soc@0 -> /soc
      * sets /soc to #address-cells = <1>, #size-cells = <1> and adds
        ranges = <0x0 0x0 0x0 0xffffffff>
      * converts every inherited 4-cell reg (2 addr + 2 size) below /soc
        into the vendor 2-cell form (addr, size); nodes that carry their own
        #address-cells/#size-cells (e.g. MMC, PCIe ports) keep their layout
      * applies a set of named "vendor compatibility" patches

    Usage:
        dtc -I dtb -O dts ours.dtb -o ours.dts
        python3 tools/dtb_to_vendor_layout.py ours.dts -o ours-vendor.dts
        dtc -I dts -O dtb ours-vendor.dts -o ours-vendor.dtb
"""

import argparse
import re
import sys

CELLS_RE = re.compile(r"<(.*?)>")


def parse_cells(text: str):
    inner = CELLS_RE.search(text)
    if not inner:
        return []
    body = inner.group(1).strip()
    if not body:
        return []
    out = []
    for tok in body.split():
        tok = tok.strip().rstrip(",")
        if tok.startswith("0x") or tok.startswith("0X"):
            out.append(int(tok, 16))
        else:
            try:
                out.append(int(tok))
            except ValueError:
                return None  # symbolic phandle -> not convertible
    return out


def fmt_cells(values) -> str:
    return "<" + " ".join("0x%02x" % v for v in values) + ">"


class Node:
    __slots__ = ("name", "props", "children", "parent")

    def __init__(self, name, parent=None):
        self.name = name
        self.props = []  # list of (key, value_or_None, raw_lines)
        self.children = []
        self.parent = parent

    def get(self, key):
        for k, v, _ in self.props:
            if k == key:
                return v
        return None

    def set(self, key, value):
        for i, (k, _, _) in enumerate(self.props):
            if k == key:
                self.props[i] = (k, value, None)
                return
        self.props.append((key, value, None))


def parse_dts(text: str) -> Node:
    root = Node("/")
    stack = [root]
    lines = text.split("\n")
    i = 0
    pending_key = None
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if pending_key is not None:
            # multi-line property value
            if stripped.endswith(";"):
                pending_key[2].append(stripped)
                stack[-1].props.append((pending_key[0], pending_key[1], pending_key[2]))
                pending_key = None
            else:
                pending_key[2].append(stripped)
            i += 1
            continue
        m = re.match(r"^(/)?([a-zA-Z][\w,\.\-+@]*)\s*\{\s*$", stripped)
        if m:
            name = m.group(1) + m.group(2) if m.group(1) else m.group(2)
            node = Node(name, stack[-1])
            if not (m.group(1) and len(stack) == 1):
                stack[-1].children.append(node)
            stack.append(node)
            i += 1
            continue
        if stripped in ("};", "}"):
            if len(stack) > 1:
                stack.pop()
            i += 1
            continue
        m = re.match(r"^([a-zA-Z][\w,\.\-+@]*)\s*=\s*(.*)$", stripped)
        if m:
            key, val = m.group(1), m.group(2)
            if not val.endswith(";") and "<" in val:
                pending_key = (key, val, [stripped])
            else:
                stack[-1].props.append((key, val.rstrip(";"), [stripped]))
            i += 1
            continue
        i += 1
    return root


def emit(node: Node, out, indent=0):
    pad = "\t" * indent
    out.append(f"{pad}{node.name} {{")
    if node.name == "/":
        pass
    for key, val, raw in node.props:
        if raw and len(raw) > 1:
            for r in raw:
                out.append(f"{pad}\t{r}")
        else:
            out.append(f"{pad}\t{key} = {val};")
    for child in node.children:
        emit(child, out, indent + 1)
    out.append(f"{pad}}};")


def find(node: Node, name):
    for c in node.children:
        if c.name == name:
            return c
    return None


def walk(node: Node):
    yield node
    for c in node.children:
        yield from walk(c)


def convert_regs(node: Node, addr_cells: int, size_cells: int):
    """Convert inherited mainline 4-cell regs into the vendor 2-cell form."""
    changed = 0
    for k, v, raw in list(node.props):
        if k != "reg" or v is None:
            continue
        cells = parse_cells(v)
        if cells is None:
            continue
        expect = addr_cells + size_cells
        if addr_cells == 2 and size_cells == 2 and len(cells) == 4:
            addr = (cells[0] << 32) | cells[1]
            size = (cells[2] << 32) | cells[3]
            if addr > 0xFFFFFFFF or size > 0xFFFFFFFF:
                continue
            node.set("reg", fmt_cells([addr, size]))
            changed += 1
        elif len(cells) != expect:
            # unexpected width; leave untouched but report
            print(f"note: unexpected reg width in {node.name}: {v}", file=sys.stderr)
    for c in node.children:
        c_addr, c_size = addr_cells, size_cells
        own_a = c.get("#address-cells")
        own_s = c.get("#size-cells")
        if own_a is not None:
            ca = parse_cells(own_a)
            if ca:
                c_addr = ca[0]
        if own_s is not None:
            cs = parse_cells(own_s)
            if cs:
                c_size = cs[0]
        changed += convert_regs(c, c_addr, c_size)
    return changed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", help="decompiled DTS (mainline layout)")
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--patch", action="append", default=[],
                    help="named vendor-compat patch to apply")
    args = ap.parse_args()

    text = open(args.input).read()
    root = parse_dts(text)

    soc = find(root, "soc@0")
    if soc is None:
        print("ERROR: no /soc@0 node found - is this a mainline-layout DTB?",
              file=sys.stderr)
        return 1

    # 1. /soc@0 -> /soc
    soc.name = "soc"

    # 2. vendor address/size cells + ranges
    soc.set("#address-cells", "<0x01>")
    soc.set("#size-cells", "<0x01>")
    if soc.get("ranges") is None:
        soc.props.append(("ranges", "<0x00 0x00 0x00 0xffffffff>", None))

    # 3. convert inherited regs
    changed = convert_regs(soc, 2, 2)
    print(f"converted {changed} reg properties to vendor layout", file=sys.stderr)

    # 4. root-level vendor compatibility patches
    for name in args.patch:
        if name == "waipio-compat":
            # stock root:
            #   model = "Qualcomm Technologies, Inc. Waipio v2 SoC";
            #   compatible = "qcom,waipio";
            root.set("model", '"Qualcomm Technologies, Inc. Waipio v2 SoC"')
            root.set("compatible", '"qcom,waipio", "realme,gt2pro"')
        elif name == "interrupt-parent":
            # stock has interrupt-parent = <0x01> at the root
            if root.get("interrupt-parent") is None:
                root.props.append(("interrupt-parent", "<0x01>", None))
        elif name == "vendor-aliases":
            alias = find(root, "aliases")
            if alias is None:
                alias = Node("aliases", root)
                root.children.insert(0, alias)
            alias.set("hsuart0", '"/soc/geniqup@8c0000/serial@894000"')
            alias.set("i2c4", '"/soc/geniqup@8c0000/i2c@890000"')
            alias.set("pci-domain0", '"/soc/pci@1c00000"')
            alias.set("pci-domain1", '"/soc/pcie@1c08000"')
            alias.set("sdhc2", '"/soc/mmc@8804000"')
            alias.set("swr0", '"/soc/soundwire@31f0000"')
            alias.set("swr1", '"/soc/soundwire@3210000"')
            alias.set("swr2", '"/soc/soundwire@3250000"')
            alias.set("swr3", '"/soc/soundwire@33b0000"')
            alias.set("ufshc1", '"/soc/ufshc@1d84000"')
        elif name == "no-splash-overlap":
            # the simple-framebuffer at 0xb8000000 overlaps our own
            # reserved-memory window; the stock tree has no such node
            chosen = find(root, "chosen")
            if chosen is not None:
                chosen.children = [c for c in chosen.children
                                   if not c.name.startswith("framebuffer")]
            rm = find(root, "reserved-memory")
            if rm is not None:
                rm.children = [c for c in rm.children
                               if c.name != "memory@bb000000"]
        elif name == "stock-reserved-memory":
            apply_stock_reserved_memory(root)
        else:
            print(f"ERROR: unknown patch '{name}'", file=sys.stderr)
            return 2

    out = []
    emit(root, out, 0)
    with open(args.output, "w") as f:
        f.write("\n".join(out) + "\n")
    print(f"wrote {args.output}", file=sys.stderr)
    return 0


# Stock reserved-memory regions (name, reg, extra props) taken from the
# A12 stock DTB of RMX3300 (dtb0, msm-id 0x1c9 0x20000).
STOCK_RM = [
    ("hyp_region@80000000", "<0x00 0x80000000 0x00 0x600000>", []),
    ("xbl_dt_log@80600000", "<0x00 0x80600000 0x00 0x40000>", []),
    ("xbl_ramdump_region@80640000", "<0x00 0x80640000 0x00 0x1c0000>", []),
    ("aop_image_region@80800000", "<0x00 0x80800000 0x00 0x60000>", []),
    ("aop_cmd_db_region@80860000", "<0x00 0x80860000 0x00 0x20000>",
     [('compatible', '"qcom,cmd-db"')]),
    ("aop_config_region@80880000", "<0x00 0x80880000 0x00 0x20000>", []),
    ("tme_crash_dump_region@808a0000", "<0x00 0x808a0000 0x00 0x40000>", []),
    ("tme_log_region@808e0000", "<0x00 0x808e0000 0x00 0x4000>", []),
    ("uefi_log_region@808e4000", "<0x00 0x808e4000 0x00 0x10000>", []),
    ("smem_region@80900000", "<0x00 0x80900000 0x00 0x200000>", []),
    ("cpucp_fw_region@80b00000", "<0x00 0x80b00000 0x00 0x100000>", []),
    ("cdsp_secure_heap_region@80c00000", "<0x00 0x80c00000 0x00 0x4600000>", []),
    ("video_region@85700000", "<0x00 0x85700000 0x00 0x700000>", []),
    ("adsp_region@85e00000", "<0x00 0x85e00000 0x00 0x2100000>", []),
    ("slpi_region@88000000", "<0x00 0x88000000 0x00 0x1900000>", []),
    ("cdsp_region@89900000", "<0x00 0x89900000 0x00 0x2000000>", []),
    ("ipa_fw_region@8b900000", "<0x00 0x8b900000 0x00 0x10000>", []),
    ("ipa_gsi_region@8b910000", "<0x00 0x8b910000 0x00 0xa000>", []),
    ("gpu_micro_code_region@8b91a000", "<0x00 0x8b91a000 0x00 0x2000>", []),
    ("spss_region_region@8ba00000", "<0x00 0x8ba00000 0x00 0x180000>", []),
    ("spu_tz_shared_mem@8bb80000", "<0x00 0x8bb80000 0x00 0x60000>", []),
    ("spu_modem_shared_mem@8bbe0000", "<0x00 0x8bbe0000 0x00 0x20000>", []),
    ("mpss_region@8bc00000", "<0x00 0x8bc00000 0x00 0x13200000>", []),
    ("cvp_region@9ee00000", "<0x00 0x9ee00000 0x00 0x700000>", []),
    ("camera_region@9f500000", "<0x00 0x9f500000 0x00 0x800000>", []),
    ("xbl_sc_region@a6e00000", "<0x00 0xa6e00000 0x00 0x40000>", []),
    ("global_sync_region@a6f00000", "<0x00 0xa6f00000 0x00 0x100000>", []),
    ("qheebsp_reserved_region@e0000000", "<0x00 0xe0000000 0x00 0x00>", []),
    ("cpusys_vm_region@e0600000", "<0x00 0xe0600000 0x00 0x400000>", []),
    ("hyp_reserved_region@e0a00000", "<0x00 0xe0a00000 0x00 0x100000>", []),
    ("trust_ui_vm_region@e0b00000", "<0x00 0xe0b00000 0x00 0x00>", []),
    ("trust_ui_vm_qrtr@e55f3000", "<0x00 0xe55f3000 0x00 0x9000>", []),
    ("trust_ui_vm_vblk0_ring@e55fc000", "<0x00 0xe55fc000 0x00 0x4000>", []),
    ("trust_ui_vm_swiotlb@e5600000", "<0x00 0xe5600000 0x00 0x100000>", []),
    ("tz_stat_region@e8800000", "<0x00 0xe8800000 0x00 0x100000>", []),
    ("tags_region@e8900000", "<0x00 0xe8900000 0x00 0x1200000>", []),
    ("qtee_region@e9b00000", "<0x00 0xe9b00000 0x00 0x500000>", []),
]

STOCK_RM_POOLS = [
    ("non_secure_display_region",
     '"shared-dma-pool"',
     [("alloc-ranges", "<0x00 0x00 0x00 0xffffffff>"),
      ("alignment", "<0x00 0x400000>")]),
    ("demura_heap_region", '"shared-dma-pool"',
     [("alloc-ranges", "<0x01 0x00 0xfffffffe 0xffffffff>"),
      ("alignment", "<0x00 0x400000>")]),
    ("va_md_mem_region", '"shared-dma-pool"',
     [("alloc-ranges", "<0x01 0x00 0xfffffffe 0xffffffff>")]),
    ("sp_region", '"shared-dma-pool"',
     [("alloc-ranges", "<0x00 0x00 0x00 0xffffffff>"),
      ("alignment", "<0x00 0x400000>")]),
    ("user_contig_region", '"shared-dma-pool"',
     [("alloc-ranges", "<0x00 0x00 0x00 0xffffffff>"),
      ("alignment", "<0x00 0x400000>")]),
    ("qseecom_region", '"shared-dma-pool"',
     [("alloc-ranges", "<0x00 0x00 0x00 0xffffffff>"),
      ("alignment", "<0x00 0x400000>")]),
    ("qseecom_ta_region", '"shared-dma-pool"',
     [("alloc-ranges", "<0x00 0x00 0x00 0xffffffff>"),
      ("alignment", "<0x00 0x400000>")]),
    ("cnss_wlan_region", '"shared-dma-pool"',
     [("alloc-ranges", "<0x00 0x00 0x00 0xffffffff>"),
      ("alignment", "<0x00 0x400000>")]),
    ("audio_cma_region", '"shared-dma-pool"',
     [("alloc-ranges", "<0x00 0x00 0x00 0xffffffff>"),
      ("alignment", "<0x00 0x400000>")]),
    ("cdsp_eva_region", '"shared-dma-pool"',
     [("alloc-ranges", "<0x00 0x00 0x00 0xffffffff>"),
      ("alignment", "<0x00 0x400000>")]),
    ("adsp_heap_region", '"shared-dma-pool"',
     [("alloc-ranges", "<0x00 0x00 0x00 0xffffffff>"),
      ("alignment", "<0x00 0x400000>")]),
    ("sdsp_region", '"shared-dma-pool"',
     [("alloc-ranges", "<0x00 0x00 0x00 0xffffffff>"),
      ("alignment", "<0x00 0x400000>")]),
    ("ramoops_region", '"ramoops"',
     [("alloc-ranges", "<0x00 0x00 0xffffffff 0xffffffff>"),
      ("pmsg-size", "<0x200000>"),
      ("console-size", "<0x40000>"),
      ("mem-type", "<0x02>")]),
    ("linux,cma", '"shared-dma-pool"',
     [("alloc-ranges", "<0x00 0x00 0x00 0xffffffff>"),
      ("alignment", "<0x00 0x400000>")]),
    ("mem_dump_region", '"shared-dma-pool"',
     [("alloc-ranges", "<0x01 0x00 0xfffffffe 0xffffffff>"),
      ("alignment", "<0x00 0x400000>")]),
]


def apply_stock_reserved_memory(root: Node):
    rm = find(root, "reserved-memory")
    if rm is None:
        rm = Node("reserved-memory", root)
        root.children.append(rm)
    rm.children = []
    rm.set("#address-cells", "<0x02>")
    rm.set("#size-cells", "<0x02>")
    rm.set("ranges", "<>")
    for name, reg, extra in STOCK_RM:
        n = Node(name, rm)
        n.props.append(("reg", reg, None))
        for k, v in extra:
            n.props.append((k, v, None))
        rm.children.append(n)
    for name, compat, extra in STOCK_RM_POOLS:
        n = Node(name, rm)
        n.props.append(("compatible", compat, None))
        for k, v in extra:
            n.props.append((k, v, None))
        rm.children.append(n)


if __name__ == "__main__":
    sys.exit(main())

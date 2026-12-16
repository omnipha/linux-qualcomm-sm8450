#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Regression tests for macro gc02m1 Bayer phase, DT overlay guard, and mono preservation."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[3]
OUT_DIR = Path(os.environ.get("OUT_DIR", REPO_ROOT / "out"))
GC02M1_OBJ = OUT_DIR / "drivers/media/i2c/gc02m1.o"
GT2PRO_DTB = OUT_DIR / "arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dtb"
OVERLAY_DTBO = OUT_DIR / "drivers/soc/qcom/gt2pro_gc02m1_overlay.dtbo"
FIXUP_SRC = REPO_ROOT / "drivers/soc/qcom/gt2pro_gc02m1.c"
MEGAPIXELS_CONF = REPO_ROOT / "Documentation/realme-gt2pro/realme,gt2pro.conf"
BRIDGE_PATCH = (
    REPO_ROOT
    / "Documentation/realme-gt2pro/patches/libmegapixels/0005-pipeline-use-final-mode-format-for-v4l2-capture.patch"
)

MEDIA_BUS_FMT_Y10_1X10 = 0x200A
MEDIA_BUS_FMT_SRGGB10_1X10 = 0x300F


def _read_c_str(blob: bytes, offset: int) -> str:
    end = blob.find(b"\x00", offset)
    if end == -1:
        end = len(blob)
    return blob[offset:end].decode("ascii", errors="replace")


def _parse_elf64_gc02m1(obj_path: Path) -> dict[str, object]:
    data = obj_path.read_bytes()
    if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        raise AssertionError(f"{obj_path}: expected 64-bit little-endian ELF")

    e_shoff, = struct.unpack_from("<Q", data, 40)
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", data, 58)
    sections = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        sh = struct.unpack_from("<IIQQQQIIQQ", data, off)
        sections.append(
            {
                "name_off": sh[0],
                "type": sh[1],
                "offset": sh[4],
                "size": sh[5],
                "link": sh[6],
                "info": sh[7],
                "entsize": sh[9],
            }
        )
    shstr_sec = sections[e_shstrndx]
    shstr_blob = data[shstr_sec["offset"] : shstr_sec["offset"] + shstr_sec["size"]]
    by_name = {}
    for idx, sec in enumerate(sections):
        sec["idx"] = idx
        sec["name"] = _read_c_str(shstr_blob, sec["name_off"])
        by_name[sec["name"]] = sec

    rodata = by_name[".rodata"]
    rodata_blob = data[rodata["offset"] : rodata["offset"] + rodata["size"]]
    symtab = by_name[".symtab"]
    strtab = sections[symtab["link"]]
    strtab_blob = data[strtab["offset"] : strtab["offset"] + strtab["size"]]

    symbols = {}
    for off in range(symtab["offset"], symtab["offset"] + symtab["size"], symtab["entsize"]):
        st_name, _info, _other, st_shndx, st_value, st_size = struct.unpack_from(
            "<IBBHQQ", data, off
        )
        name = _read_c_str(strtab_blob, st_name)
        if name:
            symbols[name] = (st_shndx, st_value, st_size)

    rela_rodata = by_name[".rela.rodata"]
    rela_by_off = {}
    for off in range(
        rela_rodata["offset"], rela_rodata["offset"] + rela_rodata["size"], rela_rodata["entsize"]
    ):
        r_offset, r_info, r_addend = struct.unpack_from("<QQq", data, off)
        r_sym = r_info >> 32
        sym_off = symtab["offset"] + r_sym * symtab["entsize"]
        st_name, _info, _other, st_shndx, _st_val, _st_sz = struct.unpack_from(
            "<IBBHQQ", data, sym_off
        )
        rela_by_off[r_offset] = (sections[st_shndx]["name"], r_addend, _read_c_str(strtab_blob, st_name))

    return {
        "rodata_idx": rodata["idx"],
        "rodata": rodata_blob,
        "symbols": symbols,
        "rela_rodata": rela_by_off,
    }


class Gc02m1BayerPhaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="gt2pro-gc02m1-test."))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def test_compiled_gc02m1_bayer_and_mono_variants(self) -> None:
        self.assertTrue(GC02M1_OBJ.is_file(), f"missing built object {GC02M1_OBJ}")
        elf = _parse_elf64_gc02m1(GC02M1_OBJ)
        rodata = elf["rodata"]
        symbols = elf["symbols"]
        rela = elf["rela_rodata"]

        bayer_shndx, bayer_off, bayer_sz = symbols["gc02m1_bayer"]
        mono_shndx, mono_off, mono_sz = symbols["gc02m1_mono"]
        match_shndx, match_off, match_sz = symbols["__mod_device_table__kmod_gc02m1__of__gc02m1_of_match"]
        self.assertEqual(bayer_shndx, elf["rodata_idx"])
        self.assertEqual(mono_shndx, elf["rodata_idx"])
        self.assertEqual(match_shndx, elf["rodata_idx"])
        self.assertEqual(bayer_sz, 4)
        self.assertEqual(mono_sz, 4)

        bayer_code, = struct.unpack_from("<I", rodata, bayer_off)
        mono_code, = struct.unpack_from("<I", rodata, mono_off)
        self.assertEqual(bayer_code, MEDIA_BUS_FMT_SRGGB10_1X10)
        self.assertEqual(mono_code, MEDIA_BUS_FMT_Y10_1X10)

        # struct of_device_id on arm64: char name[32], char type[32], char compatible[128], const void *data (offset 192, size 200).
        entry_size = 200
        self.assertEqual(match_sz, 3 * entry_size)

        compat0 = _read_c_str(rodata, match_off + 64)
        compat1 = _read_c_str(rodata, match_off + entry_size + 64)
        compat2 = _read_c_str(rodata, match_off + 2 * entry_size + 64)
        self.assertEqual(compat0, "galaxycore,gc02m1")
        self.assertEqual(compat1, "galaxycore,gc02m1b")
        self.assertEqual(compat2, "")

        data_rel0 = rela[match_off + 192]
        data_rel1 = rela[match_off + entry_size + 192]
        self.assertEqual(data_rel0[:2], (".rodata", bayer_off))
        self.assertEqual(data_rel1[:2], (".rodata", mono_off))

    def test_dts_and_hybrid_dtb_bind_bayer_gc02m1(self) -> None:
        self.assertTrue(GT2PRO_DTB.is_file(), f"missing built DTB {GT2PRO_DTB}")
        dts_out = subprocess.check_output(
            ["dtc", "-q", "-I", "dtb", "-O", "dts", str(GT2PRO_DTB)],
            text=True,
        )
        m = re.search(
            r'camera@37\s*\{(?P<body>.*?)\n\t\t\t\t\t\};',
            dts_out,
            re.DOTALL,
        )
        self.assertIsNotNone(m, "camera@37 node missing in sm8450-realme-gt2pro.dtb")
        cam_body = m.group("body")
        self.assertIn('compatible = "galaxycore,gc02m1";', cam_body)
        self.assertNotIn("galaxycore,gc02m1b", cam_body)
        self.assertIn('compatible = "sony,imx766";', dts_out)
        self.assertIn('compatible = "samsung,s5kjn1";', dts_out)
        self.assertIn('compatible = "sony,imx615";', dts_out)

        sys.path.insert(0, str(REPO_ROOT / "tools"))
        try:
            import gt2pro_hybrid_dtb
        finally:
            sys.path.pop(0)
        src = Path(gt2pro_hybrid_dtb.__file__).read_text(encoding="utf-8")
        self.assertIn('compatible = "galaxycore,gc02m1";', src)
        self.assertNotIn('compatible = "galaxycore,gc02m1b";', src)

    def test_overlay_applies_to_legacy_hybrid_dtb_and_preserves_other_cameras(self) -> None:
        self.assertTrue(OVERLAY_DTBO.is_file(), f"missing built overlay {OVERLAY_DTBO}")
        live_dtb = Path("/boot/sm8450-realme-gt2pro.dtb")
        if live_dtb.is_file() and os.access(live_dtb, os.R_OK):
            base_dtb = self.tmp / "base.dtb"
            shutil.copyfile(live_dtb, base_dtb)
            base_dts = subprocess.check_output(
                ["dtc", "-q", "-I", "dtb", "-O", "dts", str(base_dtb)],
                text=True,
            )
            self.assertIn('compatible = "galaxycore,gc02m1b";', base_dts)
        else:
            base_dts_path = self.tmp / "base.dts"
            base_dtb = self.tmp / "base.dtb"
            base_dts_path.write_text(
                """/dts-v1/;
/ {
	model = "Qualcomm Technologies, Inc. Waipio MTP with PM8010,ferrari";
	compatible = "qcom,waipio-mtp", "qcom,waipio", "qcom,mtp";
	soc {
		oplus_sensor {
		};
		cci-ml@ac16000 {
			i2c-bus@0 {
				camera@37 {
					compatible = "galaxycore,gc02m1b";
					reg = <0x37>;
					rotation = <270>;
					orientation = <1>;
				};
				eeprom@52 {
					compatible = "atmel,24c64";
					reg = <0x52>;
				};
			};
		};
	};
};
""",
                encoding="utf-8",
            )
            subprocess.run(
                ["dtc", "-q", "-I", "dts", "-O", "dtb", "-o", str(base_dtb), str(base_dts_path)],
                check=True,
            )

        merged_dtb = self.tmp / "merged.dtb"
        subprocess.run(
            ["fdtoverlay", "-i", str(base_dtb), "-o", str(merged_dtb), str(OVERLAY_DTBO)],
            check=True,
        )
        merged_dts = subprocess.check_output(
            ["dtc", "-q", "-I", "dtb", "-O", "dts", str(merged_dtb)],
            text=True,
        )
        m = re.search(
            r'camera@37\s*\{(?P<body>.*?)\n\t\t\t\t\t\};',
            merged_dts,
            re.DOTALL,
        )
        if not m:
            m = re.search(r'camera@37\s*\{(?P<body>.*?)\};', merged_dts, re.DOTALL)
        self.assertIsNotNone(m)
        cam_body = m.group("body")
        self.assertIn('compatible = "galaxycore,gc02m1";', cam_body)
        self.assertNotIn("galaxycore,gc02m1b", cam_body)
        self.assertIn("reg = <0x37>;", cam_body)
        self.assertIn("rotation = <0x10e>;", cam_body)
        self.assertIn("orientation = <0x01>;", cam_body)
        self.assertIn('compatible = "atmel,24c64";', merged_dts)
        if live_dtb.is_file() and os.access(live_dtb, os.R_OK):
            self.assertIn('compatible = "sony,imx766";', merged_dts)
            self.assertIn('compatible = "samsung,s5kjn1";', merged_dts)
            self.assertIn('compatible = "sony,imx615";', merged_dts)

    def test_board_guard_and_mono_preservation_c_harness(self) -> None:
        harness_c = self.tmp / "test_guard.c"
        harness_bin = self.tmp / "test_guard"
        src_text = FIXUP_SRC.read_text(encoding="utf-8")
        # Strip kernel includes and __init*/__setup/arch_initcall macros so the exact
        # board-guard functions from gt2pro_gc02m1.c compile and run in userspace.
        filtered_lines = []
        for line in src_text.splitlines():
            if line.startswith("#include <") or line.startswith("extern uint8_t __dtbo_"):
                continue
            if line.startswith("__setup(") or line.startswith("arch_initcall("):
                continue
            filtered_lines.append(line)
        filtered_src = "\n".join(filtered_lines)
        filtered_src = filtered_src.replace(" __init ", " ").replace("__init ", "")
        filtered_src = re.sub(r"__free\(device_node\)\s*", "", filtered_src)
        filtered_src = filtered_src.replace(
            "of_overlay_fdt_apply(__dtbo_gt2pro_gc02m1_overlay_begin, size,\n\t\t\t\t   &ovcs_id, NULL)",
            "mock_overlay_apply(&ovcs_id)",
        )

        harness_c.write_text(
            f"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint32_t u32;
struct device_node {{
    const char *path;
    const char *model;
    const char *compat;
    bool available;
    bool has_reg;
    u32 reg;
    bool has_rot;
    u32 rot;
    bool has_ori;
    u32 ori;
}};

static const char *g_machine_compat[4];
static struct device_node g_nodes[8];
static size_t g_node_count;
static int g_overlay_applied;
static uint8_t __dtbo_gt2pro_gc02m1_overlay_begin[16] = {{1}};
static uint8_t *__dtbo_gt2pro_gc02m1_overlay_end = __dtbo_gt2pro_gc02m1_overlay_begin + 16;

#define pr_info(...) ((void)0)
#define pr_warn(...) ((void)0)

static bool kstrtobool(const char *s, bool *res) {{
    if (!strcmp(s, "0") || !strcmp(s, "n") || !strcmp(s, "false")) {{ *res = false; return 0; }}
    if (!strcmp(s, "1") || !strcmp(s, "y") || !strcmp(s, "true")) {{ *res = true; return 0; }}
    return -1;
}}

static bool of_machine_is_compatible(const char *compat) {{
    for (size_t i = 0; i < 4 && g_machine_compat[i]; i++) {{
        if (!strcmp(g_machine_compat[i], compat))
            return true;
    }}
    return false;
}}

static struct device_node *of_find_node_by_path(const char *path) {{
    for (size_t i = 0; i < g_node_count; i++) {{
        if (!strcmp(g_nodes[i].path, path))
            return &g_nodes[i];
    }}
    return NULL;
}}

static bool of_device_is_available(const struct device_node *np) {{
    return np && np->available;
}}

static bool of_device_is_compatible(const struct device_node *np, const char *compat) {{
    return np && np->compat && !strcmp(np->compat, compat);
}}

static int of_property_read_string(const struct device_node *np, const char *name, const char **out) {{
    if (np && !strcmp(name, "model") && np->model) {{
        *out = np->model;
        return 0;
    }}
    return -1;
}}

static int of_property_read_u32(const struct device_node *np, const char *name, u32 *out) {{
    if (!np) return -1;
    if (!strcmp(name, "reg") && np->has_reg) {{ *out = np->reg; return 0; }}
    if (!strcmp(name, "rotation") && np->has_rot) {{ *out = np->rot; return 0; }}
    if (!strcmp(name, "orientation") && np->has_ori) {{ *out = np->ori; return 0; }}
    return -1;
}}

static int mock_overlay_apply(int *ovcs_id) {{
    *ovcs_id = ++g_overlay_applied;
    return 0;
}}

{filtered_src}

static void reset_case(const char *m0, const char *m1, const char *model, bool has_oplus,
                       const char *cam_compat, u32 rot, const char *eep_compat) {{
    memset(g_machine_compat, 0, sizeof(g_machine_compat));
    memset(g_nodes, 0, sizeof(g_nodes));
    g_machine_compat[0] = m0;
    g_machine_compat[1] = m1;
    g_node_count = 0;
    g_overlay_applied = 0;
    gt2pro_gc02m1_enabled = true;

    g_nodes[g_node_count++] = (struct device_node){{ .path = "/", .model = model, .available = true }};
    if (has_oplus)
        g_nodes[g_node_count++] = (struct device_node){{ .path = "/soc/oplus_sensor", .available = true }};
    if (cam_compat)
        g_nodes[g_node_count++] = (struct device_node){{
            .path = "/soc/cci-ml@ac16000/i2c-bus@0/camera@37",
            .compat = cam_compat,
            .available = true,
            .has_reg = true, .reg = 0x37,
            .has_rot = true, .rot = rot,
            .has_ori = true, .ori = 1,
        }};
    if (eep_compat)
        g_nodes[g_node_count++] = (struct device_node){{
            .path = "/soc/cci-ml@ac16000/i2c-bus@0/eeprom@52",
            .compat = eep_compat,
            .available = true,
            .has_reg = true, .reg = 0x52,
        }};
}}

int main(void) {{
    /* 1. Legacy GT 2 Pro hybrid DTB -> applies overlay */
    reset_case("qcom,waipio-mtp", "qcom,waipio",
               "Qualcomm Technologies, Inc. Waipio MTP with PM8010,ferrari",
               true, "galaxycore,gc02m1b", 270, "atmel,24c64");
    assert(gt2pro_gc02m1_needs_fixup() == true);
    assert(gt2pro_gc02m1_init() == 0 && g_overlay_applied == 1);

    /* 2. Already updated GT 2 Pro hybrid DTB -> no-op */
    reset_case("qcom,waipio-mtp", "qcom,waipio",
               "Qualcomm Technologies, Inc. Waipio MTP with PM8010,ferrari",
               true, "galaxycore,gc02m1", 270, "atmel,24c64");
    assert(gt2pro_gc02m1_needs_fixup() == false);
    assert(gt2pro_gc02m1_init() == 0 && g_overlay_applied == 0);

    /* 3. Standalone realme,gt2pro DT -> no-op */
    reset_case("realme,gt2pro", "qcom,sm8450",
               "realme GT 2 Pro (RE547F, RMX3300/RMX3301)",
               false, NULL, 270, NULL);
    assert(gt2pro_gc02m1_needs_fixup() == false);

    /* 4. Generic qcom,waipio-mtp with genuine mono gc02m1b -> MUST NOT apply */
    reset_case("qcom,waipio-mtp", "qcom,waipio",
               "Qualcomm Technologies, Inc. Waipio MTP",
               false, "galaxycore,gc02m1b", 270, "atmel,24c64");
    assert(gt2pro_gc02m1_needs_fixup() == false);
    assert(gt2pro_gc02m1_init() == 0 && g_overlay_applied == 0);

    /* 5. Missing oplus_sensor or mismatched rotation/eeprom -> MUST NOT apply */
    reset_case("qcom,waipio-mtp", "qcom,waipio",
               "Qualcomm Technologies, Inc. Waipio MTP with PM8010,ferrari",
               false, "galaxycore,gc02m1b", 270, "atmel,24c64");
    assert(gt2pro_gc02m1_needs_fixup() == false);

    reset_case("qcom,waipio-mtp", "qcom,waipio",
               "Qualcomm Technologies, Inc. Waipio MTP with PM8010,ferrari",
               true, "galaxycore,gc02m1b", 90, "atmel,24c64");
    assert(gt2pro_gc02m1_needs_fixup() == false);

    reset_case("qcom,waipio-mtp", "qcom,waipio",
               "Qualcomm Technologies, Inc. Waipio MTP with PM8010,ferrari",
               true, "galaxycore,gc02m1b", 270, NULL);
    assert(gt2pro_gc02m1_needs_fixup() == false);

    /* 6. gt2pro_gc02m1=0 disables overlay */
    reset_case("qcom,waipio-mtp", "qcom,waipio",
               "Qualcomm Technologies, Inc. Waipio MTP with PM8010,ferrari",
               true, "galaxycore,gc02m1b", 270, "atmel,24c64");
    assert(gt2pro_gc02m1_setup("0") == 1);
    assert(gt2pro_gc02m1_init() == 0 && g_overlay_applied == 0);

    return 0;
}}
""",
            encoding="utf-8",
        )
        cc = shutil.which("clang") or shutil.which("gcc") or shutil.which("cc")
        self.assertIsNotNone(cc, "no C compiler available for guard harness")
        subprocess.run([cc, "-Wall", "-Wextra", "-Werror", str(harness_c), "-o", str(harness_bin)], check=True)
        subprocess.run([str(harness_bin)], check=True)

    def test_megapixels_config_and_bridge_preserved(self) -> None:
        conf_text = MEGAPIXELS_CONF.read_text(encoding="utf-8")
        m = re.search(r'Macro:\s*\{(?P<body>.*?\n\};)', conf_text, re.DOTALL)
        self.assertIsNotNone(m)
        macro_body = m.group("body")
        self.assertIn('Format: "RGGB10P";', macro_body)
        self.assertIn('{Type: "Mode", Entity: "gc02m1"},', macro_body)
        self.assertNotIn('Format: "Y10P"', macro_body)
        self.assertTrue(BRIDGE_PATCH.is_file())
        self.assertIn("select_bridge_pixfmt", BRIDGE_PATCH.read_text(encoding="utf-8"))

        configlint = shutil.which("megapixels-configlint") or "/home/user/sm8450-116-env/prefix/bin/megapixels-configlint"
        if os.path.isfile(configlint) and os.access(configlint, os.X_OK):
            subprocess.run([configlint, str(MEGAPIXELS_CONF)], check=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)

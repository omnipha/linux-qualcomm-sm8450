#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Rebuild a v4 vendor_boot.img byte-exactly from a stock image, swapping only the DTB.

Reads the Android Vendor Boot Image v4 header, vendor_ramdisk00..N payload,
vendor_ramdisk_table, and vendor bootconfig verbatim from a reference stock
vendor_boot.img, validates the replacement DTB with `dtc`, writes the new
vendor_boot image with updated `dtb_size` (and optional `dtb_addr`) and DTB
payload, and performs a field-by-field and byte-level verification report.
"""

import argparse
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile

VENDOR_BOOT_MAGIC = b"VNDRBOOT"
VENDOR_BOOT_HEADER_V4_SIZE = 2128
VENDOR_RAMDISK_TABLE_ENTRY_V4_SIZE = 108
VENDOR_RAMDISK_NAME_SIZE = 32
VENDOR_RAMDISK_BOARD_ID_WORDS = 16
FDT_MAGIC = 0xD00DFEED

# Vendor Boot Image v4 header layout (little-endian):
#   8s   magic ("VNDRBOOT")
#   I    header_version (4)
#   I    page_size
#   I    kernel_addr
#   I    ramdisk_addr
#   I    vendor_ramdisk_size
#   2048s cmdline
#   I    tags_addr
#   16s  name
#   I    header_size (2128)
#   I    dtb_size
#   Q    dtb_addr
#   I    vendor_ramdisk_table_size
#   I    vendor_ramdisk_table_entry_num
#   I    vendor_ramdisk_table_entry_size (108)
#   I    vendor_bootconfig_size
HEADER_V4_STRUCT = struct.Struct("<8s5I2048sI16sIIQ4I")
assert HEADER_V4_STRUCT.size == VENDOR_BOOT_HEADER_V4_SIZE

TABLE_ENTRY_STRUCT = struct.Struct("<3I32s16I")
assert TABLE_ENTRY_STRUCT.size == VENDOR_RAMDISK_TABLE_ENTRY_V4_SIZE


def align_up(size: int, page_size: int) -> int:
    return ((size + page_size - 1) // page_size) * page_size


def pad_bytes(data: bytes, page_size: int) -> bytes:
    rem = len(data) % page_size
    if rem == 0:
        return data
    return data + b"\x00" * (page_size - rem)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def cstr(raw: bytes) -> str:
    return raw.split(b"\x00", 1)[0].decode("utf-8", errors="replace")


def verify_dtb(dtb_path: str, dtc_bin: str) -> bytes:
    with open(dtb_path, "rb") as f:
        dtb_data = f.read()

    if len(dtb_data) < 40:
        raise ValueError(f"DTB too small ({len(dtb_data)} bytes): {dtb_path}")

    magic, totalsize = struct.unpack(">II", dtb_data[:8])
    if magic != FDT_MAGIC:
        raise ValueError(
            f"Invalid FDT magic {magic:#010x} (expected {FDT_MAGIC:#010x}) in {dtb_path}"
        )
    if totalsize != len(dtb_data):
        raise ValueError(
            f"FDT totalsize ({totalsize}) != file size ({len(dtb_data)}) in {dtb_path}"
        )

    proc = subprocess.run(
        [dtc_bin, "-I", "dtb", "-O", "dts", "-o", os.devnull, dtb_path],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"dtc verification failed for {dtb_path} (rc={proc.returncode}):\n{proc.stderr}"
        )
    return dtb_data


def parse_vendor_boot_v4(img_bytes: bytes) -> dict:
    if len(img_bytes) < VENDOR_BOOT_HEADER_V4_SIZE:
        raise ValueError(f"Image too small ({len(img_bytes)} bytes)")

    fields = HEADER_V4_STRUCT.unpack_from(img_bytes, 0)
    (
        magic,
        header_version,
        page_size,
        kernel_addr,
        ramdisk_addr,
        vendor_ramdisk_size,
        cmdline_raw,
        tags_addr,
        name_raw,
        header_size,
        dtb_size,
        dtb_addr,
        vtab_size,
        vtab_entry_num,
        vtab_entry_size,
        bootconfig_size,
    ) = fields

    if magic != VENDOR_BOOT_MAGIC:
        raise ValueError(f"Invalid magic {magic!r}, expected {VENDOR_BOOT_MAGIC!r}")
    if header_version != 4:
        raise ValueError(f"Expected header_version=4, got {header_version}")
    if header_size != VENDOR_BOOT_HEADER_V4_SIZE:
        raise ValueError(
            f"Expected header_size={VENDOR_BOOT_HEADER_V4_SIZE}, got {header_size}"
        )
    if page_size == 0 or (page_size & (page_size - 1)) != 0:
        raise ValueError(f"Invalid page_size={page_size}")
    if vtab_entry_size != VENDOR_RAMDISK_TABLE_ENTRY_V4_SIZE:
        raise ValueError(
            f"Expected table_entry_size={VENDOR_RAMDISK_TABLE_ENTRY_V4_SIZE}, got {vtab_entry_size}"
        )
    if vtab_size != vtab_entry_num * vtab_entry_size:
        raise ValueError(
            f"vtab_size ({vtab_size}) != entry_num ({vtab_entry_num}) * entry_size ({vtab_entry_size})"
        )

    hdr_span = align_up(header_size, page_size)
    ramdisk_off = hdr_span
    ramdisk_span = align_up(vendor_ramdisk_size, page_size)
    dtb_off = ramdisk_off + ramdisk_span
    dtb_span = align_up(dtb_size, page_size)
    vtab_off = dtb_off + dtb_span
    vtab_span = align_up(vtab_size, page_size)
    bc_off = vtab_off + vtab_span
    bc_span = align_up(bootconfig_size, page_size)
    payload_end = bc_off + bc_span

    if len(img_bytes) < payload_end:
        raise ValueError(
            f"Truncated image: size={len(img_bytes)}, expected >= {payload_end}"
        )

    vtab_raw = img_bytes[vtab_off : vtab_off + vtab_size]
    vtab_entries = []
    for idx in range(vtab_entry_num):
        off = idx * vtab_entry_size
        r_size, r_off, r_type, r_name_raw, *board_id = TABLE_ENTRY_STRUCT.unpack_from(
            vtab_raw, off
        )
        vtab_entries.append(
            {
                "index": idx,
                "size": r_size,
                "offset": r_off,
                "type": r_type,
                "name_raw": r_name_raw,
                "name": cstr(r_name_raw),
                "board_id": list(board_id),
            }
        )

    return {
        "raw_header": img_bytes[:header_size],
        "magic": magic,
        "header_version": header_version,
        "page_size": page_size,
        "kernel_addr": kernel_addr,
        "ramdisk_addr": ramdisk_addr,
        "vendor_ramdisk_size": vendor_ramdisk_size,
        "cmdline_raw": cmdline_raw,
        "cmdline": cstr(cmdline_raw),
        "tags_addr": tags_addr,
        "name_raw": name_raw,
        "name": cstr(name_raw),
        "header_size": header_size,
        "dtb_size": dtb_size,
        "dtb_addr": dtb_addr,
        "vtab_size": vtab_size,
        "vtab_entry_num": vtab_entry_num,
        "vtab_entry_size": vtab_entry_size,
        "bootconfig_size": bootconfig_size,
        "ramdisk_bytes": img_bytes[ramdisk_off : ramdisk_off + vendor_ramdisk_size],
        "dtb_bytes": img_bytes[dtb_off : dtb_off + dtb_size],
        "vtab_bytes": vtab_raw,
        "vtab_entries": vtab_entries,
        "bootconfig_bytes": img_bytes[bc_off : bc_off + bootconfig_size],
        "payload_end": payload_end,
        "total_file_size": len(img_bytes),
    }


def build_swapped_vendor_boot(
    stock: dict, new_dtb: bytes, dtb_addr: int | None
) -> bytes:
    page_size = stock["page_size"]
    target_dtb_addr = stock["dtb_addr"] if dtb_addr is None else dtb_addr

    new_header = HEADER_V4_STRUCT.pack(
        stock["magic"],
        stock["header_version"],
        page_size,
        stock["kernel_addr"],
        stock["ramdisk_addr"],
        stock["vendor_ramdisk_size"],
        stock["cmdline_raw"],
        stock["tags_addr"],
        stock["name_raw"],
        stock["header_size"],
        len(new_dtb),
        target_dtb_addr,
        stock["vtab_size"],
        stock["vtab_entry_num"],
        stock["vtab_entry_size"],
        stock["bootconfig_size"],
    )

    parts = [
        pad_bytes(new_header, page_size),
        pad_bytes(stock["ramdisk_bytes"], page_size),
        pad_bytes(new_dtb, page_size),
        pad_bytes(stock["vtab_bytes"], page_size),
        pad_bytes(stock["bootconfig_bytes"], page_size),
    ]
    return b"".join(parts)


def compare_images(stock: dict, rebuilt: dict, expected_dtb_addr: int) -> tuple[bool, list[str]]:
    lines = []
    ok = True

    def check_eq(label: str, s_val, r_val, fmt=str):
        nonlocal ok
        match = s_val == r_val
        if not match:
            ok = False
        status = "MATCH" if match else "MISMATCH"
        lines.append(f"[{status}] {label}: stock={fmt(s_val)} rebuilt={fmt(r_val)}")

    lines.append("=== Vendor Boot v4 Field-by-Field Comparison (Stock vs Rebuilt E2) ===")
    check_eq("magic", stock["magic"], rebuilt["magic"], lambda v: v.decode("ascii", errors="replace"))
    check_eq("header_version", stock["header_version"], rebuilt["header_version"])
    check_eq("page_size", stock["page_size"], rebuilt["page_size"], lambda v: f"{v} ({v:#010x})")
    check_eq("kernel_addr", stock["kernel_addr"], rebuilt["kernel_addr"], lambda v: f"{v:#010x}")
    check_eq("ramdisk_addr", stock["ramdisk_addr"], rebuilt["ramdisk_addr"], lambda v: f"{v:#010x}")
    check_eq("vendor_ramdisk_size", stock["vendor_ramdisk_size"], rebuilt["vendor_ramdisk_size"])
    check_eq("cmdline (text)", stock["cmdline"], rebuilt["cmdline"], repr)
    check_eq("cmdline_raw (2048B sha256)", sha256_hex(stock["cmdline_raw"]), sha256_hex(rebuilt["cmdline_raw"]))
    check_eq("tags_addr", stock["tags_addr"], rebuilt["tags_addr"], lambda v: f"{v:#010x}")
    check_eq("product_name (text)", stock["name"], rebuilt["name"], repr)
    check_eq("name_raw (16B sha256)", sha256_hex(stock["name_raw"]), sha256_hex(rebuilt["name_raw"]))
    check_eq("header_size", stock["header_size"], rebuilt["header_size"])

    # dtb_size is expected to change (unless stock DTB itself was passed)
    lines.append(
        f"[SWAPPED] dtb_size: stock={stock['dtb_size']} rebuilt={rebuilt['dtb_size']}"
    )
    dtb_addr_match = rebuilt["dtb_addr"] == expected_dtb_addr
    if not dtb_addr_match:
        ok = False
    lines.append(
        f"[{'MATCH' if dtb_addr_match else 'MISMATCH'}] dtb_addr: "
        f"stock={stock['dtb_addr']:#018x} rebuilt={rebuilt['dtb_addr']:#018x} "
        f"(expected={expected_dtb_addr:#018x})"
    )

    check_eq("vendor_ramdisk_table_size", stock["vtab_size"], rebuilt["vtab_size"])
    check_eq("vendor_ramdisk_table_entry_num", stock["vtab_entry_num"], rebuilt["vtab_entry_num"])
    check_eq("vendor_ramdisk_table_entry_size", stock["vtab_entry_size"], rebuilt["vtab_entry_size"])
    check_eq("vendor_bootconfig_size", stock["bootconfig_size"], rebuilt["bootconfig_size"])

    lines.append("")
    lines.append("=== Payload Section Byte-Exact Checks ===")
    check_eq(
        f"vendor_ramdisk00 ({stock['vendor_ramdisk_size']}B sha256)",
        sha256_hex(stock["ramdisk_bytes"]),
        sha256_hex(rebuilt["ramdisk_bytes"]),
    )
    check_eq(
        "vendor_ramdisk_bytes_identical",
        stock["ramdisk_bytes"] == rebuilt["ramdisk_bytes"],
        True,
    )
    check_eq(
        f"vendor_ramdisk_table ({stock['vtab_size']}B sha256)",
        sha256_hex(stock["vtab_bytes"]),
        sha256_hex(rebuilt["vtab_bytes"]),
    )
    check_eq(
        "vendor_ramdisk_table_bytes_identical",
        stock["vtab_bytes"] == rebuilt["vtab_bytes"],
        True,
    )
    for s_ent, r_ent in zip(stock["vtab_entries"], rebuilt["vtab_entries"]):
        check_eq(
            f"vtab[{s_ent['index']}].(size,offset,type,name)",
            (s_ent["size"], s_ent["offset"], s_ent["type"], s_ent["name"]),
            (r_ent["size"], r_ent["offset"], r_ent["type"], r_ent["name"]),
        )
        check_eq(
            f"vtab[{s_ent['index']}].board_id[0..15]",
            [f"{x:#010x}" for x in s_ent["board_id"]],
            [f"{x:#010x}" for x in r_ent["board_id"]],
        )

    check_eq(
        f"vendor_bootconfig ({stock['bootconfig_size']}B sha256)",
        sha256_hex(stock["bootconfig_bytes"]),
        sha256_hex(rebuilt["bootconfig_bytes"]),
    )
    check_eq(
        "vendor_bootconfig_bytes_identical",
        stock["bootconfig_bytes"] == rebuilt["bootconfig_bytes"],
        True,
    )
    lines.append("vendor_bootconfig content:")
    for bc_line in rebuilt["bootconfig_bytes"].decode("utf-8", errors="replace").splitlines():
        lines.append(f"  {bc_line}")

    lines.append(
        f"[SWAPPED] dtb_payload: stock={stock['dtb_size']}B (sha256={sha256_hex(stock['dtb_bytes'])}) "
        f"-> rebuilt={rebuilt['dtb_size']}B (sha256={sha256_hex(rebuilt['dtb_bytes'])})"
    )
    lines.append(
        f"[INFO] stock_file_size={stock['total_file_size']} (v4_payload_end={stock['payload_end']}) "
        f"rebuilt_file_size={rebuilt['total_file_size']}"
    )
    return ok, lines


def verify_with_unpack_bootimg(
    stock_path: str, rebuilt_path: str, dtb_bytes: bytes, unpack_bin: str
) -> tuple[bool, list[str]]:
    lines = ["", "=== unpack_bootimg Cross-Check ==="]
    with tempfile.TemporaryDirectory(prefix="vboot_xcheck_") as tmp:
        s_dir = os.path.join(tmp, "stock")
        r_dir = os.path.join(tmp, "rebuilt")
        s_proc = subprocess.run(
            [unpack_bin, "--boot_img", stock_path, "--out", s_dir],
            capture_output=True,
            text=True,
            check=False,
        )
        r_proc = subprocess.run(
            [unpack_bin, "--boot_img", rebuilt_path, "--out", r_dir],
            capture_output=True,
            text=True,
            check=False,
        )
        if s_proc.returncode != 0 or r_proc.returncode != 0:
            lines.append(
                f"[MISMATCH] unpack_bootimg failed: stock_rc={s_proc.returncode} rebuilt_rc={r_proc.returncode}"
            )
            return False, lines

        s_lines = s_proc.stdout.splitlines()
        r_lines = r_proc.stdout.splitlines()
        if len(s_lines) != len(r_lines):
            lines.append(
                f"[MISMATCH] unpack_bootimg line count differs: stock={len(s_lines)} rebuilt={len(r_lines)}"
            )
            return False, lines

        ok = True
        diffs = []
        for sl, rl in zip(s_lines, r_lines):
            if sl != rl:
                diffs.append((sl, rl))
        if len(diffs) == 1 and diffs[0][0].startswith("dtb size:") and diffs[0][1].startswith("dtb size:"):
            lines.append(
                f"[MATCH] unpack_bootimg output identical except dtb size: "
                f"'{diffs[0][0]}' -> '{diffs[0][1]}'"
            )
        elif not diffs:
            lines.append("[MATCH] unpack_bootimg output completely identical")
        else:
            ok = False
            lines.append(f"[MISMATCH] unexpected unpack_bootimg diffs: {diffs}")

        for fname in ("vendor_ramdisk00", "bootconfig"):
            with open(os.path.join(s_dir, fname), "rb") as fs, open(
                os.path.join(r_dir, fname), "rb"
            ) as fr:
                same = fs.read() == fr.read()
            if not same:
                ok = False
            lines.append(f"[{'MATCH' if same else 'MISMATCH'}] unpacked {fname} identical: {same}")

        with open(os.path.join(r_dir, "dtb"), "rb") as fd:
            dtb_same = fd.read() == dtb_bytes
        if not dtb_same:
            ok = False
        lines.append(f"[{'MATCH' if dtb_same else 'MISMATCH'}] unpacked dtb matches input DTB: {dtb_same}")
        return ok, lines


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Rebuild v4 vendor_boot.img from stock preserving everything except DTB."
    )
    parser.add_argument("--stock", required=True, help="Path to stock vendor_boot.img")
    parser.add_argument("--dtb", required=True, help="Path to replacement DTB")
    parser.add_argument("--output", required=True, help="Output vendor_boot image path")
    parser.add_argument(
        "--report",
        help="Optional path to write field-by-field verification report",
    )
    parser.add_argument(
        "--dtb-addr",
        type=lambda x: int(x, 0),
        default=0x1F00000,
        help="DTB physical load address (default: 0x1f00000)",
    )
    parser.add_argument(
        "--dtc",
        default="dtc",
        help="Path to dtc binary for DTB validation (default: dtc)",
    )
    args = parser.parse_args()

    dtc_bin = shutil.which(args.dtc)
    if dtc_bin is None:
        print(f"ERROR: dtc binary not found: {args.dtc}", file=sys.stderr)
        return 1

    new_dtb = verify_dtb(args.dtb, dtc_bin)
    with open(args.stock, "rb") as f:
        stock_bytes = f.read()

    stock = parse_vendor_boot_v4(stock_bytes)
    rebuilt_bytes = build_swapped_vendor_boot(stock, new_dtb, args.dtb_addr)
    rebuilt = parse_vendor_boot_v4(rebuilt_bytes)

    if rebuilt["dtb_bytes"] != new_dtb:
        print("ERROR: Rebuilt DTB payload mismatch!", file=sys.stderr)
        return 1

    ok, report_lines = compare_images(stock, rebuilt, args.dtb_addr)

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    with open(args.output, "wb") as f:
        f.write(rebuilt_bytes)

    unpack_bin = shutil.which("unpack_bootimg")
    if unpack_bin is not None:
        u_ok, u_lines = verify_with_unpack_bootimg(
            args.stock, args.output, new_dtb, unpack_bin
        )
        ok = ok and u_ok
        report_lines.extend(u_lines)

    report_lines.append(f"OVERALL_VERIFICATION: {'PASS' if ok else 'FAIL'}")
    report_text = "\n".join(report_lines) + "\n"

    if args.report:
        os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(report_text)

    print(report_text, end="")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

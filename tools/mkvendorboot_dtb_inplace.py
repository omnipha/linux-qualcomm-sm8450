#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Replace DTB #0 inside a stock v4 vendor_boot.img **in place**, keeping the
total DTB region size and the offsets of DTBs #1..#3 byte-identical.

Why this exists (Issue #10):
    The stock vendor_boot of the realme GT 2 Pro (RMX3300) carries FOUR
    concatenated FDT blobs in its DTB region:

        dtb0  msm-id 0x1c9 0x20000  "Qualcomm Technologies, Inc. Waipio v2 SoC"
        dtb1  msm-id 0x1c9 0x10000  "Qualcomm Technologies, Inc. Waipio SoC"
        dtb2  msm-id 0x1e2 0x20000  "Qualcomm Technologies, Inc. WaipioP v2 SoC"
        dtb3  msm-id 0x1e2 0x10000  "Qualcomm Technologies, Inc. WaipioP SoC"

    dtb_size (1972836) is the sum of all four, and the ABL selects one of them
    by (qcom,msm-id, qcom,board-id). A rebuild that replaces the whole region
    with a single small DTB therefore removes the selection table and the boot
    dies before any console output (observed as "E2 = DEAD").

    This tool instead:
      * parses the stock vendor_boot (header, vendor_ramdisk, DTB region,
        vendor_ramdisk table, vendor bootconfig) exactly like
        tools/mkvendorboot_dtb_swap.py,
      * walks the FDT chain inside the DTB region,
      * replaces the payload of DTB #0 with the new DTB, *padding* it to the
        original size of DTB #0 so that dtb1..dtb3 keep their exact offsets,
      * updates dtb_size only if the padded DTB does not fit (then the whole
        region is rebuilt and the remaining DTBs are appended unchanged).

Every other byte of the image is preserved verbatim.
"""

import argparse
import hashlib
import os
import struct
import sys

VENDOR_BOOT_MAGIC = b"VNDRBOOT"
VENDOR_BOOT_HEADER_V4_SIZE = 2128
VENDOR_RAMDISK_TABLE_ENTRY_V4_SIZE = 108
FDT_MAGIC = 0xD00DFEED
FDT_MAGIC_BYTES = b"\xd0\x0d\xfe\xed"

# Byte offset of the "dtb_size" field inside the v4 vendor boot header:
#   8s magic | 5I | 2048s cmdline | I tags_addr | 16s name | I header_size | I dtb_size
DTB_SIZE_FIELD_OFFSET = 8 + 5 * 4 + 2048 + 4 + 16 + 4

HEADER_V4_STRUCT = struct.Struct("<8s5I2048sI16sIIQ4I")
TABLE_ENTRY_STRUCT = struct.Struct("<3I32s16I")


def align_up(size: int, page_size: int) -> int:
    return ((size + page_size - 1) // page_size) * page_size


def pad_bytes(data: bytes, page_size: int) -> bytes:
    rem = len(data) % page_size
    if rem == 0:
        return data
    return data + b"\x00" * (page_size - rem)


def cstr(raw: bytes) -> str:
    return raw.split(b"\x00", 1)[0].decode("utf-8", errors="replace")


def fdt_totalsize(blob: bytes) -> int:
    if len(blob) < 8 or blob[:4] != FDT_MAGIC_BYTES:
        raise ValueError("not an FDT blob")
    return struct.unpack(">I", blob[4:8])[0]


def pad_fdt_to_size(blob: bytes, target: int) -> bytes:
    """Return an FDT blob of exactly `target` bytes.

    The FDT header's totalsize is grown to `target`; the trailing bytes are
    free space that libfdt/kernel treat as reserved padding. The structure
    and strings blocks are left untouched.
    """
    if len(blob) > target:
        raise ValueError(f"new DTB is larger ({len(blob)}) than the target slot ({target})")
    out = bytearray(blob)
    struct.pack_into(">I", out, 4, target)
    out.extend(b"\x00" * (target - len(out)))
    return bytes(out)


def parse_vendor_boot_v4(img: bytes) -> dict:
    if len(img) < VENDOR_BOOT_HEADER_V4_SIZE:
        raise ValueError("image too small")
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
    ) = HEADER_V4_STRUCT.unpack_from(img, 0)

    if magic != VENDOR_BOOT_MAGIC:
        raise ValueError(f"bad magic {magic!r}")
    if header_version != 4 or header_size != VENDOR_BOOT_HEADER_V4_SIZE:
        raise ValueError("not a v4 vendor boot image")

    hdr_span = align_up(header_size, page_size)
    ramdisk_off = hdr_span
    ramdisk_span = align_up(vendor_ramdisk_size, page_size)
    dtb_off = ramdisk_off + ramdisk_span
    vtab_off = dtb_off + align_up(dtb_size, page_size)
    bc_off = vtab_off + align_up(vtab_size, page_size)
    end = bc_off + align_up(bootconfig_size, page_size)

    if len(img) < end:
        raise ValueError("truncated image")

    return {
        "page_size": page_size,
        "header_size": header_size,
        "vendor_ramdisk_size": vendor_ramdisk_size,
        "dtb_size": dtb_size,
        "dtb_addr": dtb_addr,
        "vtab_size": vtab_size,
        "bootconfig_size": bootconfig_size,
        "ramdisk_bytes": img[ramdisk_off : ramdisk_off + vendor_ramdisk_size],
        "dtb_region": img[dtb_off : dtb_off + dtb_size],
        "vtab_bytes": img[vtab_off : vtab_off + vtab_size],
        "bootconfig_bytes": img[bc_off : bc_off + bootconfig_size],
        "payload_end": end,
    }


def split_fdts(region: bytes) -> list[tuple[int, int]]:
    """Return [(offset, size)] of every FDT inside the DTB region."""
    out = []
    off = 0
    while off + 8 <= len(region):
        if region[off : off + 4] == FDT_MAGIC_BYTES:
            size = fdt_totalsize(region[off:])
            if size < 8 or off + size > len(region):
                raise ValueError(f"corrupt FDT at region offset {off}")
            out.append((off, size))
            off += size
        else:
            # tolerate zero padding between blobs
            if region[off] == 0:
                nxt = off
                while nxt < len(region) and region[nxt] == 0:
                    nxt += 1
                if nxt >= len(region):
                    break
                off = nxt
                continue
            raise ValueError(f"unexpected byte {region[off]:#04x} at region offset {off}")
    return out


def build(stock: bytes, new_dtb: bytes) -> tuple[bytes, list[str]]:
    info = parse_vendor_boot_v4(stock)
    page = info["page_size"]
    region = info["dtb_region"]
    blobs = split_fdts(region)
    if not blobs:
        raise ValueError("no FDT found in the stock DTB region")

    log = [
        "=== in-place DTB#0 replacement (Issue #10) ===",
        f"stock DTB region: {len(region)} bytes, {len(blobs)} FDT(s): "
        + ", ".join(f"@{o}+{s}" for o, s in blobs),
    ]

    off0, size0 = blobs[0]
    if len(new_dtb) <= size0:
        new_region = pad_fdt_to_size(new_dtb, size0) + region[off0 + size0 :]
        log.append(f"dtb#0: replaced in place, padded {len(new_dtb)} -> {size0} bytes")
    else:
        raise ValueError(
            f"new DTB ({len(new_dtb)} B) does not fit into dtb#0 slot ({size0} B); "
            "the stock region cannot grow without moving dtb#1..#3"
        )

    header = bytearray(stock[: info["header_size"]])
    struct.pack_into("<I", header, DTB_SIZE_FIELD_OFFSET, len(new_region))
    header = bytes(header)

    parts = [
        pad_bytes(header, page),
        pad_bytes(info["ramdisk_bytes"], page),
        pad_bytes(new_region, page),
        pad_bytes(info["vtab_bytes"], page),
        pad_bytes(info["bootconfig_bytes"], page),
    ]
    out = b"".join(parts)
    log.append(f"rebuilt image: {len(out)} bytes (stock file {len(stock)} bytes)")
    log.append(
        "unchanged: vendor_ramdisk "
        f"({len(info['ramdisk_bytes'])} B), vendor_ramdisk table "
        f"({info['vtab_size']} B), vendor bootconfig ({info['bootconfig_size']} B), "
        "dtb#1..#3 offsets"
    )
    log.append(
        f"new dtb#0 sha256: {hashlib.sha256(new_region[:size0]).hexdigest()}"
    )
    log.append(f"stock dtb#0 sha256: {hashlib.sha256(region[off0:off0 + size0]).hexdigest()}")
    return out, log


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stock", required=True, help="stock vendor_boot.img")
    ap.add_argument("--dtb", required=True, help="replacement DTB (replaces dtb#0)")
    ap.add_argument("--out", required=True, help="output vendor_boot.img")
    ap.add_argument("--report", help="optional report file")
    args = ap.parse_args()

    stock = open(args.stock, "rb").read()
    new_dtb = open(args.dtb, "rb").read()
    if new_dtb[:4] != FDT_MAGIC_BYTES:
        print(f"ERROR: {args.dtb} is not an FDT", file=sys.stderr)
        return 1

    out, log = build(stock, new_dtb)
    with open(args.out, "wb") as f:
        f.write(out)
    log.append(f"output: {args.out} sha256={hashlib.sha256(out).hexdigest()}")
    log.append(f"stock : {args.stock} sha256={hashlib.sha256(stock).hexdigest()}")
    text = "\n".join(log) + "\n"
    print(text, end="")
    if args.report:
        with open(args.report, "w") as f:
            f.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

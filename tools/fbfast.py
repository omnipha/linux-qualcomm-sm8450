#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Minimal raw fastboot client (libusb) for the realme GT 2 Pro bootloader.

The distro `fastboot` binary intermittently fails to open the device on this
host ("Cannot send after transport endpoint shutdown", bulk transfers hang).
This client talks to the fastboot bulk interface directly via libusb, so a
stale kernel USB endpoint can be reset with a fresh handle.

Protocol (fastboot over USB bulk):
    OUT  ep=1 : ASCII command, e.g. "getvar:current-slot"
    IN   ep=2 : response, 4-byte little endian length prefix + payload
    payload either "OKAY<msg>" / "FAIL<msg>" or, for getvar,
    "<len><name>" followed by the value.

usage:
    fbfast.py getvar current-slot
    fbfast.py set-active a
    fbfboot.py flash vendor_boot_b /path/to.img
"""

import sys
import time

import usb.core
import usb.util

VENDOR = 0x18D1
PRODUCT_FASTBOOT = 0xD00D
PRODUCT_FASTBOOT_FB = 0x4EE0

FASTBOOT_MSG = 8
FASTBOOT_MSG_ANY = 0xFFFFFFFF


def find_device():
    for dev in usb.core.find(find_all=True):
        if dev.idVendor == VENDOR and dev.idProduct in (PRODUCT_FASTBOOT, PRODUCT_FASTBOOT_FB):
            return dev
    return None


def bulk_out(dev, ep, data, timeout=15000):
    return dev.write(ep, data, timeout)


def bulk_in(dev, ep, length, timeout=15000):
    return dev.read(ep, length, timeout)


def read_response(dev, ep_in, timeout=15000):
    """Read one fastboot response (length-prefixed)."""
    deadline = time.time() + timeout / 1000.0
    while time.time() < deadline:
        try:
            raw = bulk_in(dev, ep_in, 4096, timeout)
        except Exception:
            continue
        if not raw:
            continue
        if len(raw) >= 4:
            n = int.from_bytes(raw[:4], "little")
            body = raw[4:]
            if n <= len(body):
                return body[:n].decode("utf-8", errors="replace")
            # read the remainder
            try:
                rest = bulk_in(dev, ep_in, n - len(body), timeout)
                body += rest
            except Exception:
                pass
            return body.decode("utf-8", errors="replace")
        return raw.decode("utf-8", errors="replace")
    return None


def open_fastboot(retries=8):
    last = None
    for attempt in range(retries):
        try:
            dev = find_device()
            if dev is None:
                time.sleep(2)
                continue
            # reset the device so a stale endpoint is re-enumerated
            try:
                dev.reset()
            except Exception:
                pass
            time.sleep(1.0)
            cfg = dev.get_active_configuration()
            intf = cfg[(0, 0)]
            ep_out = ep_in = None
            for ep in intf:
                if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_OUT:
                    ep_out = ep.bEndpointAddress
                else:
                    ep_in = ep.bEndpointAddress
            if ep_out is None or ep_in is None:
                # fastboot sometimes exposes a raw interface without alt settings
                for ep in dev:
                    if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_OUT:
                        ep_out = ep.bEndpointAddress
                    else:
                        ep_in = ep.bEndpointAddress
            if ep_out is None or ep_in is None:
                raise RuntimeError("no bulk endpoints found")
            return dev, ep_out, ep_in
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(2)
    raise RuntimeError(f"cannot open fastboot device: {last}")


def command(dev, ep_out, ep_in, cmd, timeout=15000):
    bulk_out(dev, ep_out, cmd.encode() + b"\x00", timeout)
    resp = read_response(dev, ep_in, timeout)
    return resp or ""


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2

    dev, ep_out, ep_in = open_fastboot()

    if sys.argv[1] == "getvar":
        name = sys.argv[2]
        resp = command(dev, ep_out, ep_in, f"getvar:{name}")
        print(f"{name}: {resp}")
        return 0 if resp and not resp.startswith("FAIL") else 1

    if sys.argv[1] == "set-active":
        slot = sys.argv[2]
        resp = command(dev, ep_out, ep_in, f"set_active:{slot}")
        print(f"set_active:{slot}: {resp}")
        return 0 if resp.startswith("OKAY") else 1

    if sys.argv[1] == "flash":
        part = sys.argv[2]
        path = sys.argv[3]
        with open(path, "rb") as f:
            data = f.read()
        resp = command(dev, ep_out, ep_in, f"flash:{part}:{len(data)}")
        print(f"flash:{part}: {resp}")
        if not resp.startswith("OKAY"):
            return 1
        chunk = 1024 * 1024
        off = 0
        while off < len(data):
            piece = data[off : off + chunk]
            bulk_out(dev, ep_out, piece, 30000)
            off += len(piece)
            sys.stdout.write(f"\r{off}/{len(data)}")
            sys.stdout.flush()
        print()
        resp = read_response(dev, ep_in, 60000)
        print(f"flash result: {resp}")
        return 0 if resp and resp.startswith("OKAY") else 1

    if sys.argv[1] == "reboot":
        resp = command(dev, ep_out, ep_in, "reboot")
        print(f"reboot: {resp}")
        return 0 if resp.startswith("OKAY") else 1

    if sys.argv[1] == "continue":
        resp = command(dev, ep_out, ep_in, "continue")
        print(f"continue: {resp}")
        return 0 if resp.startswith("OKAY") else 1

    print(f"unknown command {sys.argv[1]}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

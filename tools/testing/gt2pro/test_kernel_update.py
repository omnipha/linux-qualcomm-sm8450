#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Isolated synthetic Boot v4 header tests for Documentation/realme-gt2pro/gt2pro-kernel-update."""

from __future__ import annotations

import contextlib
import hashlib
import importlib.machinery
import importlib.util
import io
import os
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "Documentation" / "realme-gt2pro" / "gt2pro-kernel-update"


def load_updater_module():
    loader = importlib.machinery.SourceFileLoader("gt2pro_kernel_update", str(SCRIPT))
    spec = importlib.util.spec_from_loader("gt2pro_kernel_update", loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def build_synthetic_boot_v4(
    cmdline: str | bytes,
    *,
    magic: bytes = b"ANDROID!",
    kernel_size: int = 16,
    ramdisk_size: int = 0,
    header_version: int = 4,
    truncate: bool = False,
) -> bytes:
    """Build a minimal synthetic Android Boot Image v4 payload in memory."""
    cmdline_bytes = cmdline.encode("utf-8") if isinstance(cmdline, str) else cmdline
    if len(cmdline_bytes) > 1536:
        raise ValueError(f"cmdline too long ({len(cmdline_bytes)} > 1536)")
    header_fields = struct.pack(
        "<9I",
        kernel_size,
        ramdisk_size,
        0,     # os_version
        1584,  # header_size
        0, 0, 0, 0,
        header_version,
    )
    hdr = bytearray(4096)
    hdr[0:8] = magic
    hdr[8:44] = header_fields
    hdr[44 : 44 + len(cmdline_bytes)] = cmdline_bytes
    # boot_signature_size = 0 at hdr[1580:1584]
    if truncate:
        return bytes(hdr)
    k_aligned = ((kernel_size + 4095) // 4096) * 4096
    r_aligned = ((ramdisk_size + 4095) // 4096) * 4096
    return bytes(hdr) + (b"\x00" * (k_aligned + r_aligned))


class KernelUpdatePanicGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_updater_module()

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="gt2pro-kernel-update-test."))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def _write_boot(self, name: str, cmdline: str | bytes, **kwargs) -> Path:
        p = self.tmp / name
        p.write_bytes(build_synthetic_boot_v4(cmdline, **kwargs))
        return p

    def test_single_valid_panic_values(self) -> None:
        cases = [
            "panic=1",
            "panic=5",
            "panic=120",
            "panic=600",
            "panic=120 console=tty0",
            "console=tty0 panic=120 root=PARTLABEL=linux",
            "earlycon=tty0,115200n8 console=ttyGS0 oops=panic panic_on_no_udc=1 panic=120 reboot=cold",
            "console=tty0\tpanic=120\npanic_on_warn=0",
        ]
        for idx, cmdline in enumerate(cases):
            with self.subTest(cmdline=cmdline):
                img = self._write_boot(f"valid_{idx}.img", cmdline)
                size, parsed_cmdline = self.mod.validate_boot_v4(str(img), False)
                self.assertEqual(size, 8192)
                self.assertEqual(parsed_cmdline, cmdline)

    def test_missing_panic_rejected(self) -> None:
        cases = [
            "",
            "earlycon=tty0 console=tty0 oops=panic panic_on_no_udc=1",
            "console=tty0 -- panic=120",
            "console=tty0\u00a0panic=120",
            "panic_on_no_udc=120 oops=panic my_panic=120",
        ]
        for idx, cmdline in enumerate(cases):
            with self.subTest(cmdline=cmdline):
                img = self._write_boot(f"missing_{idx}.img", cmdline)
                with self.assertRaises(ValueError):
                    self.mod.validate_boot_v4(str(img), False)

    def test_zero_panic_rejected(self) -> None:
        cases = [
            "panic=0",
            "console=tty0 panic=0 reboot=cold",
            "panic=00",
            "panic=000",
        ]
        for idx, cmdline in enumerate(cases):
            with self.subTest(cmdline=cmdline):
                img = self._write_boot(f"zero_{idx}.img", cmdline)
                with self.assertRaises(ValueError):
                    self.mod.validate_boot_v4(str(img), False)

    def test_out_of_range_panic_rejected(self) -> None:
        cases = [
            "panic=601",
            "console=tty0 panic=900",
            "panic=999999",
            "panic=-1",
            "panic=-120",
        ]
        for idx, cmdline in enumerate(cases):
            with self.subTest(cmdline=cmdline):
                img = self._write_boot(f"oor_{idx}.img", cmdline)
                with self.assertRaises(ValueError):
                    self.mod.validate_boot_v4(str(img), False)

    def test_malformed_panic_rejected(self) -> None:
        cases: list[str | bytes] = [
            "console=tty0 panic=garbage",
            "console=tty0 panic=",
            "console=tty0 panic",
            "console=tty0 panic=+120",
            "console=tty0 panic=0120",
            "console=tty0 panic=0x78",
            "console=tty0 panic=120s",
            'console=tty0 panic="120"',
            'console=tty0 "panic=120"',
            'console=tty0 foo="bar panic=120',
            b"console=tty0 panic=120\xff",
        ]
        for idx, cmdline in enumerate(cases):
            with self.subTest(cmdline=cmdline):
                img = self._write_boot(f"malformed_{idx}.img", cmdline)
                with self.assertRaises(ValueError):
                    self.mod.validate_boot_v4(str(img), False)

    def test_multiple_and_conflicting_panic_rejected(self) -> None:
        cases = [
            "panic=120 panic=0",
            "panic=0 panic=120",
            "panic=120 panic=900",
            "panic=900 panic=120",
            "panic=120 panic=garbage",
            "panic=garbage panic=120",
            "panic=120 panic=300",
            "panic=120 panic=120",
            '"panic=0" panic=120',
            'panic=120 "panic=0"',
            "console=tty0 panic=600 panic=120 reboot=cold",
        ]
        for idx, cmdline in enumerate(cases):
            with self.subTest(cmdline=cmdline):
                img = self._write_boot(f"multi_{idx}.img", cmdline)
                with self.assertRaises(ValueError):
                    self.mod.validate_boot_v4(str(img), False)

    def test_explicit_override_allows_panic_cases_but_keeps_structural_checks(self) -> None:
        override_cases = [
            "",
            "panic=0",
            "panic=900",
            "panic=garbage",
            "panic=120 panic=0",
            "panic=0 panic=120",
            'foo="bar panic=120',
        ]
        for idx, cmdline in enumerate(override_cases):
            with self.subTest(cmdline=cmdline):
                img = self._write_boot(f"override_{idx}.img", cmdline)
                size, _ = self.mod.validate_boot_v4(str(img), True)
                self.assertEqual(size, 8192)

        bad_magic = self._write_boot("bad_magic.img", "panic=120", magic=b"NOTBOOT!")
        bad_ver = self._write_boot("bad_ver.img", "panic=120", header_version=3)
        zero_k = self._write_boot("zero_k.img", "panic=120", kernel_size=0)
        truncated = self._write_boot("truncated.img", "panic=120", truncate=True)
        for bad in (bad_magic, bad_ver, zero_k, truncated):
            with self.subTest(bad=bad.name):
                with self.assertRaises(ValueError):
                    self.mod.validate_boot_v4(str(bad), True)

    def test_cli_dry_run_enforces_guard_and_honors_explicit_override(self) -> None:
        img = self._write_boot("cli_conflict.img", "console=tty0 panic=120 panic=0")
        sha = hashlib.sha256(img.read_bytes()).hexdigest()
        work_dir = self.tmp / "work"

        base_argv = [
            "gt2pro-kernel-update",
            "--dry-run",
            "--slot", "a",
            "--boot", str(img),
            "--boot-sha256", sha,
            "--no-modules",
            "--no-rootfs-sync",
            "--work-dir", str(work_dir),
            "--boot-dir", str(self.tmp / "boot"),
            "--modules-dir", str(self.tmp / "modules"),
        ]

        with mock.patch.object(
            self.mod, "resolve_partition", return_value=("/dev/null", 100 * 1024 * 1024)
        ), mock.patch.object(sys, "argv", base_argv):
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = self.mod.main()
            self.assertEqual(rc, 1)
            self.assertIn("multiple/ambiguous panic= arguments", err.getvalue())

        with mock.patch.object(
            self.mod, "resolve_partition", return_value=("/dev/null", 100 * 1024 * 1024)
        ), mock.patch.object(sys, "argv", [*base_argv, "--allow-no-panic-timeout"]):
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = self.mod.main()
            self.assertEqual(rc, 0, err.getvalue())
            self.assertIn("OTA_DRY_RUN_OK", out.getvalue())


if __name__ == "__main__":
    unittest.main()

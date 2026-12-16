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
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "Documentation" / "realme-gt2pro" / "gt2pro-kernel-update"
ROOTFS_SYNC = REPO_ROOT / "Documentation" / "realme-gt2pro" / "gt2pro-rootfs-sync"
BUILD_SET_SCRIPT = REPO_ROOT / "scripts" / "build-gt2pro-set.sh"
CURRENT_UPDATER_VERSION = 9
CURRENT_ROOTFS_SYNC_VERSION = 2
OLD_V6_COMMIT = "b58473e325e206380808e4bc5299cdb99bf45fca"
OLD_V6_SHA256 = "4ddfc34c1120a3dcd4b769d18bfaf718d6aff5f3eacbbb8e9eac9b367d8f0d84"
OLD_V7_COMMIT = "331037a8bc86d91ded6a0b54c2315ca3186f9a9b"
OLD_V7_SHA256 = "ccab8f48bbb4e2cfccf27c20de26a0450ab8fd6eff84fee5c7bea0659184254c"
HARDENED_SYNC_V1_COMMIT = "00034618dd09b14a59fa12252cd87ec0ee852b1e"
HARDENED_SYNC_V1_SHA256 = "9a78de5274152eea5cc7280e006abfb3072ac0f69b5d5e9640a7b80fcf76fdc0"
PRE87_SYNC_COMMIT = "ec8cd5b17d7e0731e7cb2fd0f5db5624e877e3bc"
PRE87_SYNC_SHA256 = "a83a97ff8449c703b973c84b78a0dea091bdd62b8e638d239efe9469f45838da"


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


def build_synthetic_vendor_boot_v4(vramdisk_size: int = 16, dtb_size: int = 16) -> bytes:
    """Build a minimal synthetic Android Vendor Boot Image v4 payload in memory."""
    v4 = struct.Struct("<8s5I2048sI16sIIQ4I")
    hdr = bytearray(4096)
    v4.pack_into(
        hdr,
        0,
        b"VNDRBOOT",
        4,             # header_version
        4096,          # page_size
        0, 0,          # kernel_addr, ramdisk_addr
        vramdisk_size,
        b"",           # cmdline
        0,             # tags_addr
        b"",           # name
        v4.size,       # header_size
        dtb_size,
        0,             # dtb_addr
        0, 0, 0, 0,    # vendor_ramdisk_table_size, entry_num, entry_size, bootconfig_size
    )
    vr_aligned = ((vramdisk_size + 4095) // 4096) * 4096
    dtb_aligned = ((dtb_size + 4095) // 4096) * 4096
    return bytes(hdr) + (b"\x00" * (vr_aligned + dtb_aligned))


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


class RuntimePanicGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_updater_module()

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="gt2pro-runtime-panic-test."))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def _write_runtime(
        self,
        name: str,
        cmdline: str | bytes,
        sysctl: str | bytes = "120\n",
    ) -> tuple[Path, Path]:
        cmd_p = self.tmp / f"{name}.cmdline"
        sys_p = self.tmp / f"{name}.panic"
        cmd_p.write_bytes(cmdline.encode("utf-8") if isinstance(cmdline, str) else cmdline)
        sys_p.write_bytes(sysctl.encode("utf-8") if isinstance(sysctl, str) else sysctl)
        return cmd_p, sys_p

    def test_single_valid_runtime_panic_values(self) -> None:
        cases = [
            ("panic=1\n", "1\n", 1),
            ("panic=5\n", "5\n", 5),
            ("earlycon=tty0,115200n8 console=ttyGS0 panic_on_no_udc=1 oops=panic panic=120 reboot=cold\n", "120\n", 120),
            ("console=tty0\tpanic=600\n", "600\n", 600),
            ("console=tty0 panic=120 reboot=cold -- panic=0\n", "120\n", 120),
        ]
        for idx, (cmdline, sysctl, expected) in enumerate(cases):
            with self.subTest(cmdline=cmdline, sysctl=sysctl):
                cmd_p, sys_p = self._write_runtime(f"valid_{idx}", cmdline, sysctl)
                cmd_t, sys_t, raw_tokens, status = self.mod.validate_runtime_panic_state(
                    str(cmd_p), str(sys_p), False
                )
                self.assertEqual(cmd_t, expected)
                self.assertEqual(sys_t, expected)
                self.assertEqual(raw_tokens, [f"panic={expected}"])
                self.assertEqual(status, "ok")

    def test_compatible_multi_bounded_runtime_panic_values(self) -> None:
        cases = [
            (
                "earlycon=tty0 panic=600 bootconfig earlycon=tty0 panic=120 reboot=cold\n",
                "120\n",
                120,
                ["panic=600", "panic=120"],
            ),
            (
                "earlycon=tty0 panic=120 bootconfig earlycon=tty0 panic=600 reboot=cold\n",
                "600\n",
                600,
                ["panic=120", "panic=600"],
            ),
            (
                "console=tty0 panic=120 panic=120 reboot=cold\n",
                "120\n",
                120,
                ["panic=120", "panic=120"],
            ),
        ]
        for idx, (cmdline, sysctl, expected, expected_tokens) in enumerate(cases):
            with self.subTest(cmdline=cmdline, sysctl=sysctl):
                cmd_p, sys_p = self._write_runtime(f"compat_{idx}", cmdline, sysctl)
                cmd_t, sys_t, raw_tokens, status = self.mod.validate_runtime_panic_state(
                    str(cmd_p), str(sys_p), False
                )
                self.assertEqual(cmd_t, expected)
                self.assertEqual(sys_t, expected)
                self.assertEqual(raw_tokens, expected_tokens)
                self.assertEqual(status, "compat_multi_bounded")

    def test_missing_runtime_panic_rejected(self) -> None:
        cases = [
            "",
            "\n",
            "earlycon=tty0 console=tty0 oops=panic panic_on_no_udc=1 reboot=cold\n",
            "console=tty0 -- panic=120\n",
            "console=tty0\u00a0panic=120\n",
            "panic_on_no_udc=120 oops=panic my_panic=120\n",
        ]
        for idx, cmdline in enumerate(cases):
            with self.subTest(cmdline=cmdline):
                cmd_p, sys_p = self._write_runtime(f"missing_{idx}", cmdline, "120\n")
                with self.assertRaises(ValueError):
                    self.mod.validate_runtime_panic_state(str(cmd_p), str(sys_p), False)

    def test_zero_runtime_panic_rejected(self) -> None:
        cases = [
            ("panic=0\n", "0\n"),
            ("console=tty0 panic=0 reboot=cold\n", "0\n"),
            ("panic=00\n", "0\n"),
            ("panic=000\n", "0\n"),
            ("console=tty0 panic=120 reboot=cold\n", "0\n"),
        ]
        for idx, (cmdline, sysctl) in enumerate(cases):
            with self.subTest(cmdline=cmdline, sysctl=sysctl):
                cmd_p, sys_p = self._write_runtime(f"zero_{idx}", cmdline, sysctl)
                with self.assertRaises(ValueError):
                    self.mod.validate_runtime_panic_state(str(cmd_p), str(sys_p), False)

    def test_out_of_range_runtime_panic_rejected(self) -> None:
        cases = [
            ("panic=601\n", "601\n"),
            ("console=tty0 panic=900\n", "900\n"),
            ("panic=999999\n", "999999\n"),
            ("panic=-1\n", "-1\n"),
            ("panic=-120\n", "-120\n"),
            ("console=tty0 panic=120\n", "601\n"),
            ("console=tty0 panic=120\n", "-1\n"),
        ]
        for idx, (cmdline, sysctl) in enumerate(cases):
            with self.subTest(cmdline=cmdline, sysctl=sysctl):
                cmd_p, sys_p = self._write_runtime(f"oor_{idx}", cmdline, sysctl)
                with self.assertRaises(ValueError):
                    self.mod.validate_runtime_panic_state(str(cmd_p), str(sys_p), False)

    def test_malformed_runtime_panic_and_sysctl_rejected(self) -> None:
        cmd_cases: list[str | bytes] = [
            "console=tty0 panic=garbage\n",
            "console=tty0 panic=\n",
            "console=tty0 panic\n",
            "console=tty0 panic=+120\n",
            "console=tty0 panic=0120\n",
            "console=tty0 panic=0x78\n",
            "console=tty0 panic=120s\n",
            'console=tty0 panic="120"\n',
            'console=tty0 "panic=120"\n',
            'console=tty0 foo="bar panic=120\n',
            b"console=tty0 panic=120\xff\n",
        ]
        for idx, cmdline in enumerate(cmd_cases):
            with self.subTest(cmdline=cmdline):
                cmd_p, sys_p = self._write_runtime(f"malformed_cmd_{idx}", cmdline, "120\n")
                with self.assertRaises(ValueError):
                    self.mod.validate_runtime_panic_state(str(cmd_p), str(sys_p), False)

        sys_cases: list[str | bytes] = [
            "",
            "\n",
            "garbage\n",
            "+120\n",
            "0120\n",
            "120s\n",
            "120 240\n",
            b"\xff\n",
        ]
        for idx, sysctl in enumerate(sys_cases):
            with self.subTest(sysctl=sysctl):
                cmd_p, sys_p = self._write_runtime(f"malformed_sys_{idx}", "panic=120\n", sysctl)
                with self.assertRaises(ValueError):
                    self.mod.validate_runtime_panic_state(str(cmd_p), str(sys_p), False)

    def test_mismatched_and_unbounded_shadowed_runtime_panic_rejected(self) -> None:
        cases = [
            ("earlycon=tty0 panic=600 bootconfig earlycon=tty0 panic=120 reboot=cold\n", "600\n"),
            ("earlycon=tty0 panic=120 bootconfig earlycon=tty0 panic=600 reboot=cold\n", "120\n"),
            ("panic=120 panic=0\n", "0\n"),
            ("panic=0 panic=120\n", "120\n"),
            ("panic=120 panic=900\n", "900\n"),
            ("panic=900 panic=120\n", "120\n"),
            ("panic=120 panic=garbage\n", "120\n"),
            ("panic=garbage panic=120\n", "120\n"),
            ('"panic=0" panic=120\n', "120\n"),
            ('panic=120 "panic=0"\n', "120\n"),
            ("console=tty0 panic=120 reboot=cold\n", "600\n"),
            ("console=tty0 panic=600 reboot=cold\n", "120\n"),
        ]
        for idx, (cmdline, sysctl) in enumerate(cases):
            with self.subTest(cmdline=cmdline, sysctl=sysctl):
                cmd_p, sys_p = self._write_runtime(f"multi_{idx}", cmdline, sysctl)
                with self.assertRaises(ValueError):
                    self.mod.validate_runtime_panic_state(str(cmd_p), str(sys_p), False)

    def test_runtime_override_allows_panic_cases_but_keeps_structural_checks(self) -> None:
        override_cases = [
            ("", "0\n", 0),
            ("panic=0\n", "0\n", 0),
            ("panic=900\n", "900\n", 900),
            ("panic=garbage\n", "120\n", 120),
            ("panic=0 bootconfig panic=120 reboot=cold\n", "120\n", 120),
            ("panic=120 bootconfig panic=600 reboot=cold\n", "120\n", 120),
            ('foo="bar panic=120\n', "120\n", 120),
        ]
        for idx, (cmdline, sysctl, expected_sys) in enumerate(override_cases):
            with self.subTest(cmdline=cmdline, sysctl=sysctl):
                cmd_p, sys_p = self._write_runtime(f"override_{idx}", cmdline, sysctl)
                cmd_t, sys_t, raw_tokens, status = self.mod.validate_runtime_panic_state(
                    str(cmd_p), str(sys_p), True
                )
                self.assertIsNone(cmd_t)
                self.assertEqual(sys_t, expected_sys)
                self.assertEqual(raw_tokens, [])
                self.assertEqual(status, "overridden")

        missing_cmd = self.tmp / "nonexistent.cmdline"
        missing_sys = self.tmp / "nonexistent.panic"
        valid_cmd, valid_sys = self._write_runtime("struct_ok", "panic=120\n", "120\n")
        bad_sys_cmd, bad_sys = self._write_runtime("struct_bad_sys", "panic=120\n", "not_an_int\n")

        with self.assertRaises(OSError):
            self.mod.validate_runtime_panic_state(str(missing_cmd), str(valid_sys), True)
        with self.assertRaises(OSError):
            self.mod.validate_runtime_panic_state(str(valid_cmd), str(missing_sys), True)
        with self.assertRaises(ValueError):
            self.mod.validate_runtime_panic_state(str(bad_sys_cmd), str(bad_sys), True)

    def test_cli_check_runtime_panic_and_override(self) -> None:
        ok_cmd, ok_sys = self._write_runtime(
            "cli_ok",
            "earlycon=tty0 panic_on_no_udc=1 oops=panic panic=120 reboot=cold\n",
            "120\n",
        )
        compat_cmd, compat_sys = self._write_runtime(
            "cli_compat",
            "earlycon=tty0 panic=600 bootconfig earlycon=tty0 panic=120 reboot=cold\n",
            "120\n",
        )
        unbounded_cmd, unbounded_sys = self._write_runtime(
            "cli_unbounded",
            "earlycon=tty0 panic=0 bootconfig earlycon=tty0 panic=120 reboot=cold\n",
            "120\n",
        )
        mismatch_cmd, mismatch_sys = self._write_runtime(
            "cli_mismatch",
            "earlycon=tty0 panic=600 bootconfig earlycon=tty0 panic=120 reboot=cold\n",
            "600\n",
        )

        # Non-root standalone check passes on single bounded panic=120 matching sysctl.
        with mock.patch.object(self.mod.os, "geteuid", return_value=1000), \
             mock.patch.object(sys, "argv", [
                 "gt2pro-kernel-update",
                 "--check-runtime-panic",
                 "--proc-cmdline", str(ok_cmd),
                 "--proc-sys-panic", str(ok_sys),
             ]):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = self.mod.main()
            self.assertEqual(rc, 0, err.getvalue())
            self.assertIn("OTA_RUNTIME_PANIC_OK", out.getvalue())

        # Compatible multi-source bounded state (panic=600 then panic=120, sysctl 120) passes with diagnostic.
        with mock.patch.object(self.mod.os, "geteuid", return_value=1000), \
             mock.patch.object(sys, "argv", [
                 "gt2pro-kernel-update",
                 "--check-runtime-panic",
                 "--proc-cmdline", str(compat_cmd),
                 "--proc-sys-panic", str(compat_sys),
             ]):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = self.mod.main()
            self.assertEqual(rc, 0, err.getvalue())
            self.assertIn("OTA_RUNTIME_PANIC_COMPAT_OK", out.getvalue())
            self.assertIn("future bootloader/DT ordering unproven", out.getvalue())

        # Unbounded shadowed panic=0 fails safe unless overridden.
        with mock.patch.object(sys, "argv", [
            "gt2pro-kernel-update",
            "--check-runtime-panic",
            "--proc-cmdline", str(unbounded_cmd),
            "--proc-sys-panic", str(unbounded_sys),
        ]):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = self.mod.main()
            self.assertEqual(rc, 1)
            self.assertIn("unsafe panic=0", err.getvalue())

        with mock.patch.object(sys, "argv", [
            "gt2pro-kernel-update",
            "--check-runtime-panic",
            "--proc-cmdline", str(unbounded_cmd),
            "--proc-sys-panic", str(unbounded_sys),
            "--allow-no-panic-timeout",
        ]):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = self.mod.main()
            self.assertEqual(rc, 0, err.getvalue())
            self.assertIn("OTA_RUNTIME_PANIC_OVERRIDDEN", out.getvalue())

        # Mismatched /proc/sys/kernel/panic fails safe.
        with mock.patch.object(sys, "argv", [
            "gt2pro-kernel-update",
            "--check-runtime-panic",
            "--proc-cmdline", str(mismatch_cmd),
            "--proc-sys-panic", str(mismatch_sys),
        ]):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = self.mod.main()
            self.assertEqual(rc, 1)
            self.assertIn("mismatches", err.getvalue())

        # Combined with --dry-run --boot: fails on mismatched runtime state even when boot header is valid,
        # and passes on both single and compat multi-bounded runtime cmdlines.
        boot_img = self.tmp / "valid_boot.img"
        boot_img.write_bytes(build_synthetic_boot_v4("console=tty0 panic=120 reboot=cold"))
        boot_sha = sha256_file(boot_img)
        base_combo = [
            "gt2pro-kernel-update",
            "--dry-run",
            "--slot", "a",
            "--boot", str(boot_img),
            "--boot-sha256", boot_sha,
            "--no-modules",
            "--no-rootfs-sync",
            "--work-dir", str(self.tmp / "work"),
            "--boot-dir", str(self.tmp / "boot"),
            "--modules-dir", str(self.tmp / "modules"),
            "--check-runtime-panic",
        ]
        with mock.patch.object(
            self.mod, "resolve_partition", return_value=("/dev/null", 100 * 1024 * 1024)
        ), mock.patch.object(sys, "argv", [*base_combo, "--proc-cmdline", str(mismatch_cmd), "--proc-sys-panic", str(mismatch_sys)]):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = self.mod.main()
            self.assertEqual(rc, 1)
            self.assertIn("mismatches", err.getvalue())

        for label, cmd_p, sys_p in (
            ("single", ok_cmd, ok_sys),
            ("compat", compat_cmd, compat_sys),
        ):
            with self.subTest(combo=label):
                with mock.patch.object(
                    self.mod, "resolve_partition", return_value=("/dev/null", 100 * 1024 * 1024)
                ), mock.patch.object(sys, "argv", [*base_combo, "--proc-cmdline", str(cmd_p), "--proc-sys-panic", str(sys_p)]):
                    out, err = io.StringIO(), io.StringIO()
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        rc = self.mod.main()
                    self.assertEqual(rc, 0, err.getvalue())
                    self.assertIn("OTA_DRY_RUN_OK", out.getvalue())


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def make_rootfs_sync_tar_gz(out_tar: Path, files: dict[str, tuple[bytes, int]]) -> str:
    """Create a deterministic rootfs-sync.tar.gz fixture and return its SHA-256."""
    with tarfile.open(out_tar, "w:gz") as tf:
        for rel, (payload, mode) in sorted(files.items()):
            info = tarfile.TarInfo(name=f"./{rel}")
            info.size = len(payload)
            info.mode = mode
            info.uid = 0
            info.gid = 0
            info.mtime = 0
            tf.addfile(info, io.BytesIO(payload))
    return sha256_file(out_tar)


class RootfsSyncKernelUpdateRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_updater_module()
        cls.current_bytes = SCRIPT.read_bytes()
        cls.current_sha256 = sha256_bytes(cls.current_bytes)
        expected_hdr = f"# gt2pro-kernel-update-version: {CURRENT_UPDATER_VERSION}".encode("utf-8")
        if expected_hdr not in cls.current_bytes.splitlines()[:5]:
            raise AssertionError(f"gt2pro-kernel-update missing expected version header {expected_hdr!r}")

        cls.historical_v6_bytes: bytes | None = None
        res_v6 = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "show", f"{OLD_V6_COMMIT}:Documentation/realme-gt2pro/gt2pro-kernel-update"],
            capture_output=True,
            check=False,
        )
        if res_v6.returncode == 0 and sha256_bytes(res_v6.stdout) == OLD_V6_SHA256:
            cls.historical_v6_bytes = res_v6.stdout

        cls.historical_v7_bytes: bytes | None = None
        res_v7 = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "show", f"{OLD_V7_COMMIT}:Documentation/realme-gt2pro/gt2pro-kernel-update"],
            capture_output=True,
            check=False,
        )
        if res_v7.returncode == 0 and sha256_bytes(res_v7.stdout) == OLD_V7_SHA256:
            cls.historical_v7_bytes = res_v7.stdout

        cls.hardened_sync_v1_bytes: bytes | None = None
        res_sync_v1 = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "show", f"{HARDENED_SYNC_V1_COMMIT}:Documentation/realme-gt2pro/gt2pro-rootfs-sync"],
            capture_output=True,
            check=False,
        )
        if res_sync_v1.returncode == 0 and sha256_bytes(res_sync_v1.stdout) == HARDENED_SYNC_V1_SHA256:
            cls.hardened_sync_v1_bytes = res_sync_v1.stdout

        cls.pre87_sync_bytes: bytes | None = None
        res_sync_pre87 = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "show", f"{PRE87_SYNC_COMMIT}:Documentation/realme-gt2pro/gt2pro-rootfs-sync"],
            capture_output=True,
            check=False,
        )
        if res_sync_pre87.returncode == 0 and sha256_bytes(res_sync_pre87.stdout) == PRE87_SYNC_SHA256:
            cls.pre87_sync_bytes = res_sync_pre87.stdout

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="gt2pro-rootfs-sync-ota-test."))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def _prepare_root(self, name: str) -> Path:
        root = self.tmp / name
        (root / "usr/local/sbin").mkdir(parents=True, exist_ok=True)
        (root / "etc/systemd/system").mkdir(parents=True, exist_ok=True)
        return root

    def _run_sync(self, root: Path, src_dir: Path, sync_script: Path = ROOTFS_SYNC) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(sync_script), "--root", str(root), "--src", str(src_dir)],
            capture_output=True,
            text=True,
            check=False,
        )

    def _synthetic_updater(self, version: int | None, note: str = "") -> bytes:
        header = "#!/usr/bin/env python3\n"
        if version is not None:
            header += f"# gt2pro-kernel-update-version: {version}\n"
        return (header + f"# synthetic fixture {note}\n").encode("utf-8")

    def _run_ota_against_synthetic_root(
        self,
        *,
        dist_dir: Path,
        boot_img: Path,
        root: Path,
        extra_args: list[str] | None = None,
        expect_no_flash: bool = False,
        include_modules: bool = False,
    ) -> tuple[int, str, str]:
        work_dir = self.tmp / f"ota-work-{len(list(self.tmp.iterdir()))}"
        boot_dir = self.tmp / f"ota-boot-{len(list(self.tmp.iterdir()))}"
        backup_dir = self.tmp / f"ota-bkp-{len(list(self.tmp.iterdir()))}"
        modules_dir = self.tmp / f"ota-mod-{len(list(self.tmp.iterdir()))}"
        boot_dir.mkdir(parents=True, exist_ok=True)
        if include_modules:
            modules_dir.mkdir(parents=True, exist_ok=True)

        argv = [
            "gt2pro-kernel-update",
            "--no-reboot",
            "--slot", "a",
            "--boot", str(boot_img),
            "--sha256sums", str(dist_dir / "SHA256SUMS"),
            *([] if include_modules else ["--no-modules"]),
            "--work-dir", str(work_dir),
            "--boot-dir", str(boot_dir),
            "--backup-dir", str(backup_dir),
            "--modules-dir", str(modules_dir),
            *(extra_args or []),
        ]

        real_run = subprocess.run
        real_access = os.access
        subproc_calls: list[list[str]] = []

        def wrapped_access(path: str | bytes | os.PathLike[str], mode: int, *args, **kwargs) -> bool:
            if os.fspath(path) == "/etc/systemd/system":
                return True
            return real_access(path, mode, *args, **kwargs)

        def wrapped_run(cmd, *args, **kwargs):
            subproc_calls.append(list(cmd) if isinstance(cmd, list) else [str(cmd)])
            if isinstance(cmd, list) and len(cmd) >= 3 and cmd[1:3] == ["--root", "/"]:
                if not str(cmd[0]).startswith(str(work_dir)):
                    raise AssertionError(f"unexpected sync binary outside work_dir: {cmd[0]}")
                cmd = [cmd[0], "--root", str(root), *cmd[3:]]
            return real_run(cmd, *args, **kwargs)

        with mock.patch.object(self.mod, "resolve_partition", return_value=("/dev/null", 100 * 1024 * 1024)), \
             mock.patch.object(self.mod, "backup_partition", return_value="0" * 64) as backup_mock, \
             mock.patch.object(self.mod, "flash_partition_verified", return_value=None) as flash_mock, \
             mock.patch.object(self.mod, "install_modules", wraps=self.mod.install_modules) as modules_mock, \
             mock.patch.object(self.mod, "extract_boot_v4_parts", wraps=self.mod.extract_boot_v4_parts) as ext_boot_mock, \
             mock.patch.object(self.mod, "extract_vendor_boot_v4_dtb", wraps=self.mod.extract_vendor_boot_v4_dtb) as ext_vboot_mock, \
             mock.patch.object(self.mod.os, "geteuid", return_value=0), \
             mock.patch.object(self.mod.os, "sync", return_value=None) as sync_mock, \
             mock.patch.object(self.mod.os, "access", side_effect=wrapped_access), \
             mock.patch.object(self.mod.subprocess, "run", side_effect=wrapped_run), \
             mock.patch.object(self.mod.subprocess, "Popen", wraps=subprocess.Popen) as popen_mock, \
             mock.patch.object(sys, "argv", argv):
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = self.mod.main()
        if expect_no_flash:
            backup_mock.assert_not_called()
            flash_mock.assert_not_called()
            modules_mock.assert_not_called()
            ext_boot_mock.assert_not_called()
            ext_vboot_mock.assert_not_called()
            sync_mock.assert_not_called()
            popen_mock.assert_not_called()
            self.assertEqual(subproc_calls, [])
            self.assertEqual(list(boot_dir.iterdir()), [])
            self.assertFalse(backup_dir.exists())
            if include_modules:
                self.assertEqual(list(modules_dir.iterdir()), [])
            else:
                self.assertFalse(modules_dir.exists())
        return rc, out.getvalue(), err.getvalue()

    def test_version_ordered_install_keeps_newer_and_upgrades_older(self) -> None:
        v6_synth = self._synthetic_updater(6, "old-v6")
        v7_synth = self._synthetic_updater(7, "old-v7")
        future_ver = CURRENT_UPDATER_VERSION + 1
        v_future_synth = self._synthetic_updater(future_ver, f"future-v{future_ver}")
        v_future_alt = self._synthetic_updater(future_ver, f"future-v{future_ver}-alt")
        custom_bytes = b"#!/usr/bin/env python3\n# custom local updater\n"
        malformed_bytes = b"#!/usr/bin/env python3\n# gt2pro-kernel-update-version: 0\n"
        dup_ver_bytes = b"#!/usr/bin/env python3\n# gt2pro-kernel-update-version: 9\n# gt2pro-kernel-update-version: 10\n"

        # 1. Absent destination -> installs current version with 0755.
        root_absent = self._prepare_root("root-absent")
        src_cur = self.tmp / "src-cur"
        src_cur.mkdir()
        (src_cur / "gt2pro-kernel-update").write_bytes(self.current_bytes)
        res = self._run_sync(root_absent, src_cur)
        self.assertEqual(res.returncode, 0, res.stderr)
        dst = root_absent / "usr/local/sbin/gt2pro-kernel-update"
        self.assertEqual(sha256_file(dst), self.current_sha256)
        self.assertEqual(dst.stat().st_mode & 0o777, 0o755)

        # 2. Older installed updaters (synthetic/historical v6 and v7) -> upgraded to current.
        old_cases: list[tuple[str, int, bytes]] = [
            ("synthetic-v6", 6, v6_synth),
            ("synthetic-v7", 7, v7_synth),
        ]
        if self.historical_v6_bytes is not None:
            old_cases.append(("historical-v6", 6, self.historical_v6_bytes))
        if self.historical_v7_bytes is not None:
            old_cases.append(("historical-v7", 7, self.historical_v7_bytes))
        for label, old_ver, old_bytes in old_cases:
            with self.subTest(upgrade_from=label):
                root = self._prepare_root(f"root-upgrade-{label}")
                dst_p = root / "usr/local/sbin/gt2pro-kernel-update"
                dst_p.write_bytes(old_bytes)
                dst_p.chmod(0o755)
                res = self._run_sync(root, src_cur)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(sha256_file(dst_p), self.current_sha256)
                self.assertIn(f"(v{old_ver} -> v{CURRENT_UPDATER_VERSION})", res.stdout)

        # 3. Current installed, older source (v6 or v7) -> current preserved.
        for label, _old_ver, old_bytes in old_cases:
            with self.subTest(keep_current_against=label):
                root = self._prepare_root(f"root-keep-cur-{label}")
                dst_p = root / "usr/local/sbin/gt2pro-kernel-update"
                dst_p.write_bytes(self.current_bytes)
                dst_p.chmod(0o755)
                src_old = self.tmp / f"src-old-{label}"
                src_old.mkdir()
                (src_old / "gt2pro-kernel-update").write_bytes(old_bytes)
                res = self._run_sync(root, src_old)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(sha256_file(dst_p), self.current_sha256)
                self.assertIn("keeping newer installed", res.stdout)

        # 4. Future version installed, current source -> future preserved; current installed, future source -> upgraded.
        root_future = self._prepare_root(f"root-keep-v{future_ver}")
        dst_future = root_future / "usr/local/sbin/gt2pro-kernel-update"
        dst_future.write_bytes(v_future_synth)
        res = self._run_sync(root_future, src_cur)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(dst_future.read_bytes(), v_future_synth)
        self.assertIn(f"(v{future_ver} > source v{CURRENT_UPDATER_VERSION})", res.stdout)

        src_future = self.tmp / f"src-v{future_ver}"
        src_future.mkdir()
        (src_future / "gt2pro-kernel-update").write_bytes(v_future_synth)
        root_upg_future = self._prepare_root(f"root-upg-v{future_ver}")
        dst_upg_future = root_upg_future / "usr/local/sbin/gt2pro-kernel-update"
        dst_upg_future.write_bytes(self.current_bytes)
        res = self._run_sync(root_upg_future, src_future)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(dst_upg_future.read_bytes(), v_future_synth)
        self.assertIn(f"(v{CURRENT_UPDATER_VERSION} -> v{future_ver})", res.stdout)

        # 5. Equal-version differing bytes keeps installed; unknown/malformed source never clobbers current;
        #    custom installed file and symlink are preserved.
        src_future_alt = self.tmp / f"src-v{future_ver}-alt"
        src_future_alt.mkdir()
        (src_future_alt / "gt2pro-kernel-update").write_bytes(v_future_alt)
        res = self._run_sync(root_future, src_future_alt)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(dst_future.read_bytes(), v_future_synth)
        self.assertIn(f"(v{future_ver} == source v{future_ver})", res.stdout)

        for label, bad_src_bytes in (
            ("unversioned", custom_bytes),
            ("malformed-zero", malformed_bytes),
            ("duplicate-header", dup_ver_bytes),
        ):
            with self.subTest(bad_source=label):
                root = self._prepare_root(f"root-bad-src-{label}")
                dst_p = root / "usr/local/sbin/gt2pro-kernel-update"
                dst_p.write_bytes(self.current_bytes)
                src_bad = self.tmp / f"src-bad-{label}"
                src_bad.mkdir()
                (src_bad / "gt2pro-kernel-update").write_bytes(bad_src_bytes)
                res = self._run_sync(root, src_bad)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(sha256_file(dst_p), self.current_sha256)
                self.assertIn("source version unknown", res.stdout)

        root_custom = self._prepare_root("root-custom")
        dst_custom = root_custom / "usr/local/sbin/gt2pro-kernel-update"
        dst_custom.write_bytes(custom_bytes)
        res = self._run_sync(root_custom, src_cur)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(dst_custom.read_bytes(), custom_bytes)
        self.assertIn("preserving non-managed", res.stdout)

        root_sym = self._prepare_root("root-symlink")
        dst_sym = root_sym / "usr/local/sbin/gt2pro-kernel-update"
        dst_sym.symlink_to("custom-updater")
        res = self._run_sync(root_sym, src_cur)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(dst_sym.is_symlink())
        self.assertEqual(os.readlink(dst_sym), "custom-updater")
        self.assertIn("preserving non-managed symlink", res.stdout)

    def test_old_and_unversioned_bundle_refused_unless_overridden_or_skipped(self) -> None:
        """gt2pro-kernel-update validates bundled gt2pro-rootfs-sync before flashing and
        before executing: unversioned/old bundles fail closed unless --no-rootfs-sync or
        the explicit --allow-old-rootfs-sync recovery override is passed."""
        old_updater = self.historical_v7_bytes or self.historical_v6_bytes or self._synthetic_updater(7, "stale-v7")
        old_sync_script = (
            "#!/bin/sh\n"
            "set -eu\n"
            "ROOT=\"/\"\n"
            "SRC=\"\"\n"
            "while [ \"$#\" -gt 0 ]; do\n"
            "  case \"$1\" in\n"
            "    --root) ROOT=\"${2%/}\"; shift 2 ;;\n"
            "    --src) SRC=\"$2\"; shift 2 ;;\n"
            "    *) shift ;;\n"
            "  esac\n"
            "done\n"
            "install -d -m 0755 \"${ROOT}/usr/local/sbin\"\n"
            "install -m 0755 \"${SRC}/gt2pro-kernel-update\" \"${ROOT}/usr/local/sbin/gt2pro-kernel-update\"\n"
        ).encode("utf-8")

        sync_cases: list[tuple[str, bytes]] = [("synthetic-unversioned", old_sync_script)]
        if self.pre87_sync_bytes is not None:
            sync_cases.append(("historical-pre87", self.pre87_sync_bytes))

        for label, sync_payload in sync_cases:
            with self.subTest(bundle=label):
                dist = self.tmp / f"old-dist-{label}"
                dist.mkdir()
                boot_img = dist / "boot.img"
                boot_img.write_bytes(build_synthetic_boot_v4("console=tty0 panic=120 reboot=cold"))
                boot_sha = sha256_file(boot_img)
                tar_sha = make_rootfs_sync_tar_gz(
                    dist / "rootfs-sync.tar.gz",
                    {
                        "gt2pro-kernel-update": (old_updater, 0o755),
                        "gt2pro-rootfs-sync": (sync_payload, 0o755),
                    },
                )
                (dist / "SHA256SUMS").write_text(
                    f"{boot_sha}  boot.img\n{tar_sha}  rootfs-sync.tar.gz\n",
                    encoding="utf-8",
                )

                # 1. Dry-run refuses stale/unversioned bundled gt2pro-rootfs-sync.
                with mock.patch.object(
                    self.mod, "resolve_partition", return_value=("/dev/null", 100 * 1024 * 1024)
                ), mock.patch.object(sys, "argv", [
                    "gt2pro-kernel-update",
                    "--dry-run",
                    "--slot", "a",
                    "--boot", str(boot_img),
                    "--sha256sums", str(dist / "SHA256SUMS"),
                    "--no-modules",
                    "--work-dir", str(self.tmp / f"dry-old-{label}"),
                ]):
                    out, err = io.StringIO(), io.StringIO()
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        rc = self.mod.main()
                    self.assertEqual(rc, 1)
                    self.assertIn("--allow-old-rootfs-sync", err.getvalue())
                    self.assertIn("--no-rootfs-sync", err.getvalue())

                # 2. Default OTA fails closed BEFORE flashing and preserves installed current updater.
                root_refuse = self._prepare_root(f"root-old-refuse-{label}")
                dst_refuse = root_refuse / "usr/local/sbin/gt2pro-kernel-update"
                dst_refuse.write_bytes(self.current_bytes)
                rc, out, err = self._run_ota_against_synthetic_root(
                    dist_dir=dist,
                    boot_img=boot_img,
                    root=root_refuse,
                    expect_no_flash=True,
                )
                self.assertEqual(rc, 1)
                self.assertIn("lacks '# gt2pro-rootfs-sync-version: <N>'", err)
                self.assertEqual(sha256_file(dst_refuse), self.current_sha256)

                # 3. --no-rootfs-sync preserves skip semantics (both via SHA256SUMS and explicit --rootfs-sync).
                for flag_label, extra in (
                    ("auto", ["--no-rootfs-sync"]),
                    ("explicit", ["--rootfs-sync", str(dist / "rootfs-sync.tar.gz"), "--no-rootfs-sync"]),
                ):
                    with self.subTest(skip=flag_label):
                        root_skip = self._prepare_root(f"root-old-skip-{label}-{flag_label}")
                        dst_skip = root_skip / "usr/local/sbin/gt2pro-kernel-update"
                        dst_skip.write_bytes(self.current_bytes)
                        rc, out, err = self._run_ota_against_synthetic_root(
                            dist_dir=dist,
                            boot_img=boot_img,
                            root=root_skip,
                            extra_args=extra,
                        )
                        self.assertEqual(rc, 0, err)
                        self.assertIn("OTA_FLASH_VERIFIED_NO_REBOOT", out)
                        self.assertEqual(sha256_file(dst_skip), self.current_sha256)

        # 4. Explicit recovery override (--allow-old-rootfs-sync) passes dry-run and executes synthetic old bundle.
        dist_synth = self.tmp / "old-dist-synthetic-unversioned"
        boot_synth = dist_synth / "boot.img"
        with mock.patch.object(
            self.mod, "resolve_partition", return_value=("/dev/null", 100 * 1024 * 1024)
        ), mock.patch.object(sys, "argv", [
            "gt2pro-kernel-update",
            "--dry-run",
            "--slot", "a",
            "--boot", str(boot_synth),
            "--sha256sums", str(dist_synth / "SHA256SUMS"),
            "--no-modules",
            "--allow-old-rootfs-sync",
            "--work-dir", str(self.tmp / "dry-override"),
        ]):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = self.mod.main()
            self.assertEqual(rc, 0, err.getvalue())
            self.assertIn("[OVERRIDE]", out.getvalue())
            self.assertIn("OTA_DRY_RUN_OK", out.getvalue())

        root_override = self._prepare_root("root-old-override")
        dst_over = root_override / "usr/local/sbin/gt2pro-kernel-update"
        dst_over.write_bytes(self.current_bytes)
        rc, out, err = self._run_ota_against_synthetic_root(
            dist_dir=dist_synth,
            boot_img=boot_synth,
            root=root_override,
            extra_args=["--allow-old-rootfs-sync"],
        )
        self.assertEqual(rc, 0, err)
        self.assertIn("[OVERRIDE]", out)
        self.assertIn("OTA_FLASH_VERIFIED_NO_REBOOT", out)
        self.assertEqual(dst_over.read_bytes(), old_updater)

    def test_rootfs_sync_freshness_variants_and_extracted_guard(self) -> None:
        """Test valid (current v2, known-good #87 SHA v1, future v3), invalid/malformed,
        missing, symlinked, and post-extraction validation cases."""
        boot_img = self.tmp / "variants-boot.img"
        boot_img.write_bytes(build_synthetic_boot_v4("console=tty0 panic=120 reboot=cold"))
        boot_sha = sha256_file(boot_img)

        # A. Valid bundles: current repo script (v2), future synthetic v3, and known-good #87 SHA (v1).
        valid_cases: list[tuple[str, bytes, int]] = [
            ("current-repo-v2", ROOTFS_SYNC.read_bytes(), CURRENT_ROOTFS_SYNC_VERSION),
            (
                "future-v3",
                b"#!/bin/sh\n# gt2pro-rootfs-sync-version: 3\nexit 0\n",
                3,
            ),
        ]
        if self.hardened_sync_v1_bytes is not None:
            valid_cases.append(("known-sha-v1", self.hardened_sync_v1_bytes, 1))

        for label, sync_payload, expected_ver in valid_cases:
            with self.subTest(valid_bundle=label):
                dist = self.tmp / f"valid-{label}"
                dist.mkdir()
                tar_sha = make_rootfs_sync_tar_gz(
                    dist / "rootfs-sync.tar.gz",
                    {
                        "gt2pro-kernel-update": (self._synthetic_updater(7, "stale-v7"), 0o755),
                        "gt2pro-rootfs-sync": (sync_payload, 0o755),
                    },
                )
                (dist / "SHA256SUMS").write_text(
                    f"{boot_sha}  boot.img\n{tar_sha}  rootfs-sync.tar.gz\n",
                    encoding="utf-8",
                )
                root = self._prepare_root(f"root-valid-{label}")
                dst = root / "usr/local/sbin/gt2pro-kernel-update"
                dst.write_bytes(self.current_bytes)
                rc, out, err = self._run_ota_against_synthetic_root(
                    dist_dir=dist,
                    boot_img=boot_img,
                    root=root,
                )
                self.assertEqual(rc, 0, err)
                self.assertIn(f"(gt2pro-rootfs-sync v{expected_ver})", out)
                self.assertIn("OTA_FLASH_VERIFIED_NO_REBOOT", out)
                self.assertEqual(sha256_file(dst), self.current_sha256)

        # B. Missing rootfs-sync.tar.gz from SHA256SUMS passes cleanly; explicit missing --rootfs-sync fails.
        dist_no_tar = self.tmp / "dist-no-tar"
        dist_no_tar.mkdir()
        (dist_no_tar / "SHA256SUMS").write_text(f"{boot_sha}  boot.img\n", encoding="utf-8")
        with mock.patch.object(
            self.mod, "resolve_partition", return_value=("/dev/null", 100 * 1024 * 1024)
        ), mock.patch.object(sys, "argv", [
            "gt2pro-kernel-update",
            "--dry-run",
            "--slot", "a",
            "--boot", str(boot_img),
            "--sha256sums", str(dist_no_tar / "SHA256SUMS"),
            "--no-modules",
            "--work-dir", str(self.tmp / "dry-no-tar"),
        ]):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = self.mod.main()
            self.assertEqual(rc, 0, err.getvalue())
            self.assertIn("OTA_DRY_RUN_OK", out.getvalue())

        with mock.patch.object(
            self.mod, "resolve_partition", return_value=("/dev/null", 100 * 1024 * 1024)
        ), mock.patch.object(sys, "argv", [
            "gt2pro-kernel-update",
            "--dry-run",
            "--slot", "a",
            "--boot", str(boot_img),
            "--sha256sums", str(dist_no_tar / "SHA256SUMS"),
            "--rootfs-sync", str(dist_no_tar / "missing-rootfs-sync.tar.gz"),
            "--no-modules",
            "--work-dir", str(self.tmp / "dry-missing-explicit"),
        ]):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = self.mod.main()
            self.assertEqual(rc, 1)

        # C. Malformed/duplicate/non-UTF-8 headers and missing/symlink archive members fail before flashing.
        bad_payloads: list[tuple[str, bytes, str]] = [
            ("zero", b"#!/bin/sh\n# gt2pro-rootfs-sync-version: 0\n", "malformed version header"),
            ("negative", b"#!/bin/sh\n# gt2pro-rootfs-sync-version: -2\n", "malformed version header"),
            ("alpha", b"#!/bin/sh\n# gt2pro-rootfs-sync-version: abc\n", "malformed version header"),
            (
                "duplicate",
                b"#!/bin/sh\n# gt2pro-rootfs-sync-version: 2\n# gt2pro-rootfs-sync-version: 3\n",
                "multiple version headers",
            ),
            ("binary", b"\xff\xfe\x00\x01", "not valid UTF-8 text"),
        ]
        for label, bad_bytes, err_substr in bad_payloads:
            with self.subTest(bad_sync=label):
                dist_bad = self.tmp / f"bad-{label}"
                dist_bad.mkdir()
                tar_sha = make_rootfs_sync_tar_gz(
                    dist_bad / "rootfs-sync.tar.gz",
                    {"gt2pro-rootfs-sync": (bad_bytes, 0o755)},
                )
                (dist_bad / "SHA256SUMS").write_text(
                    f"{boot_sha}  boot.img\n{tar_sha}  rootfs-sync.tar.gz\n",
                    encoding="utf-8",
                )
                root = self._prepare_root(f"root-bad-{label}")
                rc, _out, err = self._run_ota_against_synthetic_root(
                    dist_dir=dist_bad,
                    boot_img=boot_img,
                    root=root,
                    expect_no_flash=True,
                )
                self.assertEqual(rc, 1)
                self.assertIn(err_substr, err)

        # Archive missing gt2pro-rootfs-sync and archive with symlink gt2pro-rootfs-sync.
        dist_missing_entry = self.tmp / "bad-missing-entry"
        dist_missing_entry.mkdir()
        tar_sha = make_rootfs_sync_tar_gz(
            dist_missing_entry / "rootfs-sync.tar.gz",
            {"other-file": (b"hello\n", 0o644)},
        )
        (dist_missing_entry / "SHA256SUMS").write_text(
            f"{boot_sha}  boot.img\n{tar_sha}  rootfs-sync.tar.gz\n",
            encoding="utf-8",
        )
        rc, _out, err = self._run_ota_against_synthetic_root(
            dist_dir=dist_missing_entry,
            boot_img=boot_img,
            root=self._prepare_root("root-missing-entry"),
            expect_no_flash=True,
        )
        self.assertEqual(rc, 1)
        self.assertIn("missing required entry 'gt2pro-rootfs-sync'", err)

        dist_symlink = self.tmp / "bad-symlink-entry"
        dist_symlink.mkdir()
        sym_tar = dist_symlink / "rootfs-sync.tar.gz"
        with tarfile.open(sym_tar, "w:gz") as tf:
            info = tarfile.TarInfo(name="./gt2pro-rootfs-sync")
            info.type = tarfile.SYMTYPE
            info.linkname = "/bin/true"
            tf.addfile(info)
        sym_sha = sha256_file(sym_tar)
        (dist_symlink / "SHA256SUMS").write_text(
            f"{boot_sha}  boot.img\n{sym_sha}  rootfs-sync.tar.gz\n",
            encoding="utf-8",
        )
        rc, _out, err = self._run_ota_against_synthetic_root(
            dist_dir=dist_symlink,
            boot_img=boot_img,
            root=self._prepare_root("root-symlink-entry"),
            expect_no_flash=True,
        )
        self.assertEqual(rc, 1)
        self.assertIn("must be a regular file", err)

        # D. Below-minimum version check.
        with mock.patch.object(self.mod, "MIN_ROOTFS_SYNC_VERSION", 2):
            with self.assertRaisesRegex(ValueError, "below minimum supported v2"):
                self.mod.parse_rootfs_sync_version(
                    b"#!/bin/sh\n# gt2pro-rootfs-sync-version: 1\n",
                    "<synthetic>",
                )

        # E. Post-extraction guard refuses tampered/unversioned/symlinked extracted script before execution.
        ext_dir = self.tmp / "extracted-check"
        ext_dir.mkdir()
        ext_script = ext_dir / "gt2pro-rootfs-sync"
        ext_script.write_bytes(b"#!/bin/sh\n# gt2pro-rootfs-sync-version: 2\nexit 0\n")
        expected_sha = sha256_file(ext_script)
        self.assertEqual(self.mod.validate_extracted_rootfs_sync(str(ext_script), expected_sha), 2)

        ext_script.write_bytes(b"#!/bin/sh\n# tampered unversioned\n")
        with self.assertRaisesRegex(RuntimeError, "SHA-256 mismatch"):
            self.mod.validate_extracted_rootfs_sync(str(ext_script), expected_sha)
        with self.assertRaisesRegex(ValueError, "lacks '# gt2pro-rootfs-sync-version: <N>'"):
            self.mod.validate_extracted_rootfs_sync(str(ext_script), None)

        ext_sym = ext_dir / "gt2pro-rootfs-sync-sym"
        ext_sym.symlink_to("gt2pro-rootfs-sync")
        with self.assertRaisesRegex(ValueError, "missing or not a regular file"):
            self.mod.validate_extracted_rootfs_sync(str(ext_sym), None)

        # F. Full multi-artifact OTA (boot + vendor_boot + modules + stale rootfs-sync):
        #    prove zero backup/flash/boot-dir/module/sync writes happen before refusal.
        dist_full = self.tmp / "full-stale-dist"
        dist_full.mkdir()
        full_boot = dist_full / "boot.img"
        full_boot.write_bytes(build_synthetic_boot_v4("console=tty0 panic=120 reboot=cold"))
        full_vboot = dist_full / "vendor_boot.img"
        full_vboot.write_bytes(build_synthetic_vendor_boot_v4())
        full_mod_sha = make_rootfs_sync_tar_gz(
            dist_full / "modules.tar.gz",
            {"7.3.0-test/modules.dep": (b"", 0o644)},
        )
        full_sync_sha = make_rootfs_sync_tar_gz(
            dist_full / "rootfs-sync.tar.gz",
            {
                "gt2pro-kernel-update": (self._synthetic_updater(7, "stale"), 0o755),
                "gt2pro-rootfs-sync": (b"#!/bin/sh\nexit 0\n", 0o755),
            },
        )
        (dist_full / "SHA256SUMS").write_text(
            f"{sha256_file(full_boot)}  boot.img\n"
            f"{sha256_file(full_vboot)}  vendor_boot.img\n"
            f"{full_mod_sha}  modules.tar.gz\n"
            f"{full_sync_sha}  rootfs-sync.tar.gz\n",
            encoding="utf-8",
        )
        root_full_refuse = self._prepare_root("root-full-stale-refuse")
        (root_full_refuse / "usr/local/sbin/gt2pro-kernel-update").write_bytes(self.current_bytes)
        rc, _out, err = self._run_ota_against_synthetic_root(
            dist_dir=dist_full,
            boot_img=full_boot,
            root=root_full_refuse,
            extra_args=["--vendor-boot", str(full_vboot)],
            expect_no_flash=True,
            include_modules=True,
        )
        self.assertEqual(rc, 1)
        self.assertIn("lacks '# gt2pro-rootfs-sync-version: <N>'", err)

        # G. Real CLI subprocess execution of SCRIPT (--dry-run refusal, --no-rootfs-sync, --allow-old-rootfs-sync).
        cli_runner = (
            "import importlib.machinery, importlib.util, sys\n"
            "from unittest import mock\n"
            "loader = importlib.machinery.SourceFileLoader('gt2pro_kernel_update', sys.argv[1])\n"
            "spec = importlib.util.spec_from_loader('gt2pro_kernel_update', loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "sys.argv = [sys.argv[1], *sys.argv[2:]]\n"
            "with mock.patch.object(mod, 'resolve_partition', return_value=('/dev/null', 100 * 1024 * 1024)):\n"
            "    raise SystemExit(mod.main())\n"
        )
        for cli_extra, exp_rc, exp_out_sub, exp_err_sub in (
            ([], 1, "", "--allow-old-rootfs-sync"),
            (["--no-rootfs-sync"], 0, "OTA_DRY_RUN_OK", ""),
            (["--allow-old-rootfs-sync"], 0, "OTA_DRY_RUN_OK", ""),
        ):
            with self.subTest(cli_dry_run=cli_extra or ["default"]):
                cli_res = subprocess.run(
                    [
                        sys.executable, "-c", cli_runner, str(SCRIPT),
                        "--dry-run", "--slot", "a",
                        "--boot", str(full_boot),
                        "--vendor-boot", str(full_vboot),
                        "--sha256sums", str(dist_full / "SHA256SUMS"),
                        "--work-dir", str(self.tmp / f"cli-work-{len(cli_extra)}"),
                        *cli_extra,
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(cli_res.returncode, exp_rc, cli_res.stderr)
                if exp_out_sub:
                    self.assertIn(exp_out_sub, cli_res.stdout)
                if exp_err_sub:
                    self.assertIn(exp_err_sub, cli_res.stderr)

        if Path("/dev/disk/by-partlabel/boot_a").exists() and Path("/dev/disk/by-partlabel/vendor_boot_a").exists():
            direct_res = subprocess.run(
                [
                    str(SCRIPT),
                    "--dry-run", "--slot", "a",
                    "--boot", str(full_boot),
                    "--vendor-boot", str(full_vboot),
                    "--sha256sums", str(dist_full / "SHA256SUMS"),
                    "--work-dir", str(self.tmp / "cli-direct-refuse"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(direct_res.returncode, 1)
            self.assertIn("--allow-old-rootfs-sync", direct_res.stderr)

    def test_update_rootfs_sync_refreshes_bundle_and_checksums(self) -> None:
        out_dir = self.tmp / "out"
        dist_dir = self.tmp / "dist"
        out_dir.mkdir()
        dist_dir.mkdir()

        boot_img = dist_dir / "boot.img"
        boot_img.write_bytes(build_synthetic_boot_v4("console=tty0 panic=120 reboot=cold"))
        boot_sha = sha256_file(boot_img)

        stale_sha = make_rootfs_sync_tar_gz(
            dist_dir / "rootfs-sync.tar.gz",
            {
                "gt2pro-kernel-update": (self._synthetic_updater(7, "stale"), 0o755),
                "gt2pro-rootfs-sync": (b"#!/bin/sh\nexit 0\n", 0o755),
            },
        )
        (dist_dir / "SHA256SUMS").write_text(
            f"{boot_sha}  boot.img\n{stale_sha}  rootfs-sync.tar.gz\n",
            encoding="utf-8",
        )

        res = subprocess.run(
            [
                str(BUILD_SET_SCRIPT),
                "--out-dir", str(out_dir),
                "--dist-dir", str(dist_dir),
                "--update-rootfs-sync",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)

        chk = subprocess.run(
            ["sha256sum", "-c", "SHA256SUMS"],
            cwd=dist_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(chk.returncode, 0, chk.stderr)

        sums_lines = (dist_dir / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
        self.assertIn(f"{boot_sha}  boot.img", sums_lines)
        new_tar_sha = sha256_file(dist_dir / "rootfs-sync.tar.gz")
        self.assertNotEqual(new_tar_sha, stale_sha)
        self.assertIn(f"{new_tar_sha}  rootfs-sync.tar.gz", sums_lines)

        with tarfile.open(dist_dir / "rootfs-sync.tar.gz", "r:gz") as tf:
            members = {os.path.normpath(m.name): tf.extractfile(m).read() for m in tf.getmembers() if m.isfile()}
        self.assertEqual(sha256_bytes(members["gt2pro-kernel-update"]), self.current_sha256)
        self.assertEqual(members["gt2pro-rootfs-sync"], ROOTFS_SYNC.read_bytes())

        # Dry-run verifies refreshed bundle cleanly against SHA256SUMS.
        with mock.patch.object(
            self.mod, "resolve_partition", return_value=("/dev/null", 100 * 1024 * 1024)
        ), mock.patch.object(sys, "argv", [
            "gt2pro-kernel-update",
            "--dry-run",
            "--slot", "a",
            "--boot", str(boot_img),
            "--sha256sums", str(dist_dir / "SHA256SUMS"),
            "--no-modules",
            "--work-dir", str(self.tmp / "dry-work"),
            "--boot-dir", str(self.tmp / "dry-boot"),
            "--modules-dir", str(self.tmp / "dry-mod"),
        ]):
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = self.mod.main()
            self.assertEqual(rc, 0, err.getvalue())
            self.assertIn("OTA_DRY_RUN_OK", out.getvalue())

        # Executing refreshed bundle upgrades an older installed updater and preserves a newer one.
        root_old = self._prepare_root("root-refreshed-upgrades-old")
        (root_old / "usr/local/sbin/gt2pro-kernel-update").write_bytes(
            self.historical_v7_bytes or self._synthetic_updater(7, "old-v7")
        )
        rc, _, err = self._run_ota_against_synthetic_root(dist_dir=dist_dir, boot_img=boot_img, root=root_old)
        self.assertEqual(rc, 0, err)
        self.assertEqual(sha256_file(root_old / "usr/local/sbin/gt2pro-kernel-update"), self.current_sha256)

        future_ver = CURRENT_UPDATER_VERSION + 1
        v_future_bytes = self._synthetic_updater(future_ver, f"newer-v{future_ver}")
        root_future = self._prepare_root(f"root-refreshed-keeps-v{future_ver}")
        (root_future / "usr/local/sbin/gt2pro-kernel-update").write_bytes(v_future_bytes)
        rc, out, err = self._run_ota_against_synthetic_root(dist_dir=dist_dir, boot_img=boot_img, root=root_future)
        self.assertEqual(rc, 0, err)
        self.assertEqual((root_future / "usr/local/sbin/gt2pro-kernel-update").read_bytes(), v_future_bytes)

        # Checksum tampering is rejected before flash/sync.
        (dist_dir / "rootfs-sync.tar.gz").write_bytes(b"tampered")
        with mock.patch.object(
            self.mod, "resolve_partition", return_value=("/dev/null", 100 * 1024 * 1024)
        ), mock.patch.object(sys, "argv", [
            "gt2pro-kernel-update",
            "--dry-run",
            "--slot", "a",
            "--boot", str(boot_img),
            "--sha256sums", str(dist_dir / "SHA256SUMS"),
            "--no-modules",
            "--work-dir", str(self.tmp / "tamper-work"),
            "--boot-dir", str(self.tmp / "tamper-boot"),
            "--modules-dir", str(self.tmp / "tamper-mod"),
        ]):
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = self.mod.main()
            self.assertEqual(rc, 1)
            self.assertIn("rootfs-sync.tar.gz SHA-256 mismatch", err.getvalue())


if __name__ == "__main__":
    unittest.main()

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
HARDENED_UPDATER_SHA256 = "ccab8f48bbb4e2cfccf27c20de26a0450ab8fd6eff84fee5c7bea0659184254c"
OLD_V6_COMMIT = "b58473e325e206380808e4bc5299cdb99bf45fca"
OLD_V6_SHA256 = "4ddfc34c1120a3dcd4b769d18bfaf718d6aff5f3eacbbb8e9eac9b367d8f0d84"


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
        cls.hardened_bytes = SCRIPT.read_bytes()
        if sha256_bytes(cls.hardened_bytes) != HARDENED_UPDATER_SHA256:
            raise AssertionError("gt2pro-kernel-update SHA-256 drifted from expected hardened baseline")

        cls.historical_v6_bytes: bytes | None = None
        res = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "show", f"{OLD_V6_COMMIT}:Documentation/realme-gt2pro/gt2pro-kernel-update"],
            capture_output=True,
            check=False,
        )
        if res.returncode == 0 and sha256_bytes(res.stdout) == OLD_V6_SHA256:
            cls.historical_v6_bytes = res.stdout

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
    ) -> tuple[int, str, str]:
        work_dir = self.tmp / f"ota-work-{len(list(self.tmp.iterdir()))}"
        boot_dir = self.tmp / f"ota-boot-{len(list(self.tmp.iterdir()))}"
        backup_dir = self.tmp / f"ota-bkp-{len(list(self.tmp.iterdir()))}"
        boot_dir.mkdir(parents=True, exist_ok=True)

        argv = [
            "gt2pro-kernel-update",
            "--no-reboot",
            "--slot", "a",
            "--boot", str(boot_img),
            "--sha256sums", str(dist_dir / "SHA256SUMS"),
            "--no-modules",
            "--work-dir", str(work_dir),
            "--boot-dir", str(boot_dir),
            "--backup-dir", str(backup_dir),
            "--modules-dir", str(self.tmp / "unused-modules"),
            *(extra_args or []),
        ]

        real_run = subprocess.run
        real_access = os.access

        def wrapped_access(path: str | bytes | os.PathLike[str], mode: int, *args, **kwargs) -> bool:
            if os.fspath(path) == "/etc/systemd/system":
                return True
            return real_access(path, mode, *args, **kwargs)

        def wrapped_run(cmd, *args, **kwargs):
            if isinstance(cmd, list) and len(cmd) >= 3 and cmd[1:3] == ["--root", "/"]:
                if not str(cmd[0]).startswith(str(work_dir)):
                    raise AssertionError(f"unexpected sync binary outside work_dir: {cmd[0]}")
                cmd = [cmd[0], "--root", str(root), *cmd[3:]]
            return real_run(cmd, *args, **kwargs)

        with mock.patch.object(self.mod, "resolve_partition", return_value=("/dev/null", 100 * 1024 * 1024)), \
             mock.patch.object(self.mod, "backup_partition", return_value="0" * 64), \
             mock.patch.object(self.mod, "flash_partition_verified", return_value=None), \
             mock.patch.object(self.mod.os, "geteuid", return_value=0), \
             mock.patch.object(self.mod.os, "sync", return_value=None), \
             mock.patch.object(self.mod.os, "access", side_effect=wrapped_access), \
             mock.patch.object(self.mod.subprocess, "run", side_effect=wrapped_run), \
             mock.patch.object(sys, "argv", argv):
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = self.mod.main()
        return rc, out.getvalue(), err.getvalue()

    def test_version_ordered_install_keeps_newer_and_upgrades_older(self) -> None:
        v6_synth = self._synthetic_updater(6, "old-v6")
        v8_synth = self._synthetic_updater(8, "future-v8")
        v8_alt = self._synthetic_updater(8, "future-v8-alt")
        custom_bytes = b"#!/usr/bin/env python3\n# custom local updater\n"
        malformed_bytes = b"#!/usr/bin/env python3\n# gt2pro-kernel-update-version: 0\n"
        dup_ver_bytes = b"#!/usr/bin/env python3\n# gt2pro-kernel-update-version: 8\n# gt2pro-kernel-update-version: 9\n"

        # 1. Absent destination -> installs hardened v7 with 0755.
        root_absent = self._prepare_root("root-absent")
        src_v7 = self.tmp / "src-v7"
        src_v7.mkdir()
        (src_v7 / "gt2pro-kernel-update").write_bytes(self.hardened_bytes)
        res = self._run_sync(root_absent, src_v7)
        self.assertEqual(res.returncode, 0, res.stderr)
        dst = root_absent / "usr/local/sbin/gt2pro-kernel-update"
        self.assertEqual(sha256_file(dst), HARDENED_UPDATER_SHA256)
        self.assertEqual(dst.stat().st_mode & 0o777, 0o755)

        # 2. Older installed updater (synthetic v6, plus real historical v6 if .git available) -> upgraded to v7.
        old_cases: list[tuple[str, bytes]] = [("synthetic-v6", v6_synth)]
        if self.historical_v6_bytes is not None:
            old_cases.append(("historical-v6", self.historical_v6_bytes))
        for label, old_bytes in old_cases:
            with self.subTest(upgrade_from=label):
                root = self._prepare_root(f"root-upgrade-{label}")
                dst_p = root / "usr/local/sbin/gt2pro-kernel-update"
                dst_p.write_bytes(old_bytes)
                dst_p.chmod(0o755)
                res = self._run_sync(root, src_v7)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(sha256_file(dst_p), HARDENED_UPDATER_SHA256)
                self.assertIn("(v6 -> v7)", res.stdout)

        # 3. Hardened v7 installed, older source (synthetic v6 or historical v6) -> hardened v7 preserved.
        for label, old_bytes in old_cases:
            with self.subTest(keep_v7_against=label):
                root = self._prepare_root(f"root-keep-v7-{label}")
                dst_p = root / "usr/local/sbin/gt2pro-kernel-update"
                dst_p.write_bytes(self.hardened_bytes)
                dst_p.chmod(0o755)
                src_old = self.tmp / f"src-old-{label}"
                src_old.mkdir()
                (src_old / "gt2pro-kernel-update").write_bytes(old_bytes)
                res = self._run_sync(root, src_old)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(sha256_file(dst_p), HARDENED_UPDATER_SHA256)
                self.assertIn("keeping newer installed", res.stdout)

        # 4. Future v8 installed, v7 source -> v8 preserved; v7 installed, v8 source -> upgraded to v8.
        root_v8 = self._prepare_root("root-keep-v8")
        dst_v8 = root_v8 / "usr/local/sbin/gt2pro-kernel-update"
        dst_v8.write_bytes(v8_synth)
        res = self._run_sync(root_v8, src_v7)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(dst_v8.read_bytes(), v8_synth)
        self.assertIn("(v8 > source v7)", res.stdout)

        src_v8 = self.tmp / "src-v8"
        src_v8.mkdir()
        (src_v8 / "gt2pro-kernel-update").write_bytes(v8_synth)
        root_upg_v8 = self._prepare_root("root-upg-v8")
        dst_upg_v8 = root_upg_v8 / "usr/local/sbin/gt2pro-kernel-update"
        dst_upg_v8.write_bytes(self.hardened_bytes)
        res = self._run_sync(root_upg_v8, src_v8)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(dst_upg_v8.read_bytes(), v8_synth)
        self.assertIn("(v7 -> v8)", res.stdout)

        # 5. Equal-version differing bytes keeps installed; unknown/malformed source never clobbers v7;
        #    custom installed file and symlink are preserved.
        src_v8_alt = self.tmp / "src-v8-alt"
        src_v8_alt.mkdir()
        (src_v8_alt / "gt2pro-kernel-update").write_bytes(v8_alt)
        res = self._run_sync(root_v8, src_v8_alt)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(dst_v8.read_bytes(), v8_synth)
        self.assertIn("(v8 == source v8)", res.stdout)

        for label, bad_src_bytes in (
            ("unversioned", custom_bytes),
            ("malformed-zero", malformed_bytes),
            ("duplicate-header", dup_ver_bytes),
        ):
            with self.subTest(bad_source=label):
                root = self._prepare_root(f"root-bad-src-{label}")
                dst_p = root / "usr/local/sbin/gt2pro-kernel-update"
                dst_p.write_bytes(self.hardened_bytes)
                src_bad = self.tmp / f"src-bad-{label}"
                src_bad.mkdir()
                (src_bad / "gt2pro-kernel-update").write_bytes(bad_src_bytes)
                res = self._run_sync(root, src_bad)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(sha256_file(dst_p), HARDENED_UPDATER_SHA256)
                self.assertIn("source version unknown", res.stdout)

        root_custom = self._prepare_root("root-custom")
        dst_custom = root_custom / "usr/local/sbin/gt2pro-kernel-update"
        dst_custom.write_bytes(custom_bytes)
        res = self._run_sync(root_custom, src_v7)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(dst_custom.read_bytes(), custom_bytes)
        self.assertIn("preserving non-managed", res.stdout)

        root_sym = self._prepare_root("root-symlink")
        dst_sym = root_sym / "usr/local/sbin/gt2pro-kernel-update"
        dst_sym.symlink_to("custom-updater")
        res = self._run_sync(root_sym, src_v7)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(dst_sym.is_symlink())
        self.assertEqual(os.readlink(dst_sym), "custom-updater")
        self.assertIn("preserving non-managed symlink", res.stdout)

    def test_old_bundle_old_sync_script_downgrades_unless_skipped(self) -> None:
        """Demonstrate the residual old-script case: an old archive's bundled sync script
        executes its own unconditional install loop and can downgrade the hardened updater
        unless --no-rootfs-sync is passed or the archive is refreshed."""
        old_updater = self.historical_v6_bytes or self._synthetic_updater(6, "stale-v6")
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

        dist = self.tmp / "old-dist"
        dist.mkdir()
        boot_img = dist / "boot.img"
        boot_img.write_bytes(build_synthetic_boot_v4("console=tty0 panic=120 reboot=cold"))
        boot_sha = sha256_file(boot_img)
        tar_sha = make_rootfs_sync_tar_gz(
            dist / "rootfs-sync.tar.gz",
            {
                "gt2pro-kernel-update": (old_updater, 0o755),
                "gt2pro-rootfs-sync": (old_sync_script, 0o755),
            },
        )
        (dist / "SHA256SUMS").write_text(
            f"{boot_sha}  boot.img\n{tar_sha}  rootfs-sync.tar.gz\n",
            encoding="utf-8",
        )

        # Passing --no-rootfs-sync avoids executing the stale archive's sync script.
        root_skip = self._prepare_root("root-old-skip")
        dst_skip = root_skip / "usr/local/sbin/gt2pro-kernel-update"
        dst_skip.write_bytes(self.hardened_bytes)
        rc, out, err = self._run_ota_against_synthetic_root(
            dist_dir=dist,
            boot_img=boot_img,
            root=root_skip,
            extra_args=["--no-rootfs-sync"],
        )
        self.assertEqual(rc, 0, err)
        self.assertIn("OTA_FLASH_VERIFIED_NO_REBOOT", out)
        self.assertEqual(sha256_file(dst_skip), HARDENED_UPDATER_SHA256)

        # Without --no-rootfs-sync, executing the old archive's bundled sync script downgrades dst.
        root_downgrade = self._prepare_root("root-old-downgrade")
        dst_down = root_downgrade / "usr/local/sbin/gt2pro-kernel-update"
        dst_down.write_bytes(self.hardened_bytes)
        rc, out, err = self._run_ota_against_synthetic_root(
            dist_dir=dist,
            boot_img=boot_img,
            root=root_downgrade,
        )
        self.assertEqual(rc, 0, err)
        self.assertIn("OTA_FLASH_VERIFIED_NO_REBOOT", out)
        self.assertEqual(dst_down.read_bytes(), old_updater)
        self.assertNotEqual(sha256_file(dst_down), HARDENED_UPDATER_SHA256)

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
                "gt2pro-kernel-update": (self._synthetic_updater(6, "stale"), 0o755),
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
        self.assertEqual(sha256_bytes(members["gt2pro-kernel-update"]), HARDENED_UPDATER_SHA256)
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

        # Executing refreshed bundle upgrades an older installed updater and preserves a newer v8 one.
        root_old = self._prepare_root("root-refreshed-upgrades-old")
        (root_old / "usr/local/sbin/gt2pro-kernel-update").write_bytes(
            self.historical_v6_bytes or self._synthetic_updater(6, "old-v6")
        )
        rc, _, err = self._run_ota_against_synthetic_root(dist_dir=dist_dir, boot_img=boot_img, root=root_old)
        self.assertEqual(rc, 0, err)
        self.assertEqual(sha256_file(root_old / "usr/local/sbin/gt2pro-kernel-update"), HARDENED_UPDATER_SHA256)

        v8_bytes = self._synthetic_updater(8, "newer-v8")
        root_v8 = self._prepare_root("root-refreshed-keeps-v8")
        (root_v8 / "usr/local/sbin/gt2pro-kernel-update").write_bytes(v8_bytes)
        rc, out, err = self._run_ota_against_synthetic_root(dist_dir=dist_dir, boot_img=boot_img, root=root_v8)
        self.assertEqual(rc, 0, err)
        self.assertEqual((root_v8 / "usr/local/sbin/gt2pro-kernel-update").read_bytes(), v8_bytes)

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

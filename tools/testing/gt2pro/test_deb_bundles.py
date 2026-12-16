#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Isolated tests for gt2pro-deb-bundle, gt2pro-rootfs-sync, and #119 bundles.

Runs purely inside temporary directories and unprivileged user/mount
namespaces (unshare -Ur -m) with synthetic configs/identities, leaving
live / completely untouched.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import textwrap
import unittest

REPO_ROOT = Path(__file__).resolve().parents[3]
HELPER = REPO_ROOT / "Documentation/realme-gt2pro/gt2pro-deb-bundle"
ROOTFS_SYNC = REPO_ROOT / "Documentation/realme-gt2pro/gt2pro-rootfs-sync"
BUNDLES_DIR = REPO_ROOT / "Documentation/realme-gt2pro/bundles"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def chmod_tree_0755(root: Path, base: Path) -> None:
    cur = root
    while True:
        cur.chmod(0o755)
        if cur == base or cur.parent == cur:
            break
        cur = cur.parent


def build_synth_deb(
    out_dir: Path,
    pkg: str,
    ver: str = "1.0-1",
    arch: str = "arm64",
    depends: str = "",
    files: dict[str, str] | None = None,
    conffiles: list[str] | None = None,
    postinst: str | None = None,
) -> Path:
    """Build a synthetic .deb archive with dpkg-deb --build."""
    stage = out_dir / f"_build_{pkg}_{ver}"
    if stage.exists():
        shutil.rmtree(stage)
    debian_dir = stage / "DEBIAN"
    debian_dir.mkdir(parents=True)
    stage.chmod(0o755)
    debian_dir.chmod(0o755)

    ctrl = [
        f"Package: {pkg}",
        f"Version: {ver}",
        f"Architecture: {arch}",
        "Maintainer: Synthetic Test <test@example.invalid>",
        "Description: Synthetic test package for gt2pro-deb-bundle",
    ]
    if depends:
        ctrl.append(f"Depends: {depends}")
    ctrl_path = debian_dir / "control"
    ctrl_path.write_text("\n".join(ctrl) + "\n", encoding="utf-8")
    ctrl_path.chmod(0o644)

    for rel, content in (files or {}).items():
        target = stage / rel.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        chmod_tree_0755(target.parent, stage)
        target.write_text(content, encoding="utf-8")
        target.chmod(0o644)

    if conffiles:
        cf_path = debian_dir / "conffiles"
        cf_path.write_text("\n".join(conffiles) + "\n", encoding="utf-8")
        cf_path.chmod(0o644)

    if postinst is not None:
        pi = debian_dir / "postinst"
        pi.write_text(postinst, encoding="utf-8")
        pi.chmod(0o755)

    deb_name = f"{pkg}_{ver}_{arch}.deb"
    deb_path = out_dir / deb_name
    subprocess.run(
        ["dpkg-deb", "--build", "--root-owner-group", str(stage), str(deb_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    shutil.rmtree(stage)
    return deb_path


def write_sha256sums(bdir: Path, files: list[Path]) -> Path:
    lines = [f"{sha256_file(p)}  {p.name}" for p in sorted(files, key=lambda x: x.name)]
    sums = bdir / "SHA256SUMS"
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return sums


def write_unmanifested_versions(
    bdir: Path, debs: list[tuple[str, str, str, Path]], with_sums: bool = True
) -> tuple[Path, Path | None]:
    vers = bdir / "VERSIONS"
    write_manifest(vers, debs)
    sums = None
    if with_sums:
        sums = write_sha256sums(bdir, [vers, *[d for _p, _v, _a, d in debs]])
    return vers, sums


def write_manifest(path: Path, debs: list[tuple[str, str, str, Path]]) -> None:
    lines = ["# Synthetic test manifest"]
    for pkg, ver, arch, deb_path in debs:
        lines.append(f"{pkg}\t{ver}\t{arch}\t{sha256_file(deb_path)}\t{deb_path.name}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def read_bundle_versions(bdir: Path) -> dict[str, tuple[str, str]]:
    """Return {package: (version, filename)} from bundle-local VERSIONS."""
    entries: dict[str, tuple[str, str]] = {}
    for raw in (bdir / "VERSIONS").read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        pkg, ver, _arch, _sha, fname = line.split("\t", 4)
        entries[pkg] = (ver, fname)
    return entries


def init_synth_dpkg_root(root: Path, status_text: str = "") -> None:
    """Create minimal synthetic dpkg admindir & filesystem skeleton."""
    root.mkdir(parents=True, exist_ok=True)
    root.chmod(0o755)
    for sub in (
        "etc/default",
        "etc/alternatives",
        "opt",
        "run",
        "tmp",
        "var/lib/dpkg/info",
        "var/lib/dpkg/updates",
        "var/lib/dpkg/triggers",
        "var/lib/dpkg/alternatives",
        "var/log",
    ):
        d = root / sub
        d.mkdir(parents=True, exist_ok=True)
        chmod_tree_0755(d, root)
    (root / "var/lib/dpkg/status").write_text(status_text, encoding="utf-8")


def seed_dpkg_install(root: Path, *debs: Path) -> None:
    env = os.environ.copy()
    env["PATH"] = f"/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:{env.get('PATH', '')}"
    subprocess.run(
        ["unshare", "-Ur", "dpkg", f"--root={root}", f"--admindir={root / 'var/lib/dpkg'}", "-i", *(str(d) for d in debs)],
        check=True, capture_output=True, text=True, env=env,
    )


def unshare_available() -> bool:
    return subprocess.run(["unshare", "-Ur", "true"], capture_output=True).returncode == 0


def unshare_overlay_available() -> bool:
    script = (
        "set -e; "
        'd=$(mktemp -d /tmp/gt2pro-cap.XXXXXX); '
        'mkdir -p "$d/u" "$d/w" "$d/m"; '
        'if mount -t overlay overlay -o lowerdir=/usr,upperdir="$d/u",workdir="$d/w" "$d/m" 2>/dev/null; then '
        'umount "$d/m"; rm -rf "$d"; exit 0; fi; '
        'rm -rf "$d" 2>/dev/null || true; exit 1'
    )
    res = subprocess.run(["unshare", "-Ur", "-m", "sh", "-c", script], capture_output=True)
    return res.returncode == 0


class DebBundleUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="gt2pro-test-"))
        self.tmp.chmod(0o755)
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.root = self.tmp / "root"
        init_synth_dpkg_root(self.root)
        self.arch = subprocess.check_output(
            ["dpkg", "--print-architecture"], text=True
        ).strip()

    def run_helper(self, *args: str, userns: bool = False) -> subprocess.CompletedProcess[str]:
        cmd = [str(HELPER), *args]
        if userns:
            cmd = ["unshare", "-Ur", *cmd]
        return subprocess.run(cmd, capture_output=True, text=True)

    def test_missing_bundle_skips_cleanly(self) -> None:
        absent = self.tmp / "does-not-exist"
        empty = self.tmp / "empty-dir"
        empty.mkdir()

        for src in (absent, empty):
            for cmd in ("verify", "stage"):
                res = self.run_helper(
                    cmd,
                    "--name", "modem-debs",
                    "--src", str(src),
                    "--root", str(self.root),
                    "--mode", "root",
                    "--manifest", str(BUNDLES_DIR / "modem-debs.manifest"),
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertIn("SKIP: modem-debs: bundle absent", res.stdout)

        res = self.run_helper(
            "install",
            "--name", "gps-debs",
            "--root", str(self.root),
            "--mode", "root",
            "--manifest", str(BUNDLES_DIR / "gps-debs.manifest"),
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("SKIP: gps-debs: bundle absent", res.stdout)
        self.assertFalse((self.root / "opt/modem-debs").exists())

    def test_partial_and_corrupt_bundle_rejected(self) -> None:
        src = self.tmp / "partial-src"
        src.mkdir()
        deb1 = build_synth_deb(src, "synth-a", "1.0-1", self.arch, files={"/etc/synth-a.conf": "ok\n"})
        deb2 = build_synth_deb(src, "synth-b", "1.0-1", self.arch, files={"/etc/synth-b.conf": "ok\n"})
        manifest = self.tmp / "partial.manifest"
        write_manifest(manifest, [("synth-a", "1.0-1", self.arch, deb1), ("synth-b", "1.0-1", self.arch, deb2)])

        # Remove second deb -> partial bundle must fail without staging anything.
        deb2.unlink()
        res = self.run_helper(
            "stage", "--name", "test-debs", "--src", str(src),
            "--root", str(self.root), "--mode", "root", "--manifest", str(manifest),
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("partial bundle: missing", res.stderr)
        self.assertFalse((self.root / "opt/test-debs").exists())

        # Recreate deb2 with tampered content -> sha256 mismatch must fail.
        deb2.write_bytes(b"corrupted-data")
        res = self.run_helper(
            "verify", "--name", "test-debs", "--src", str(src), "--manifest", str(manifest),
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("sha256 mismatch", res.stderr)

        # Valid deb with wrong version relative to manifest -> metadata mismatch.
        deb2_wrong = build_synth_deb(src, "synth-b", "2.0-1", self.arch)
        deb2_wrong.rename(deb2)
        manifest_bad = self.tmp / "badmeta.manifest"
        write_manifest(manifest_bad, [("synth-a", "1.0-1", self.arch, deb1), ("synth-b", "1.0-1", self.arch, deb2)])
        res = self.run_helper(
            "verify", "--name", "test-debs", "--src", str(src), "--manifest", str(manifest_bad),
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("metadata mismatch", res.stderr)

        # Unmanifested partial bundle missing --check package must fail.
        unman = self.tmp / "unman"
        unman.mkdir()
        build_synth_deb(unman, "synth-only", "1.0-1", self.arch)
        res = self.run_helper(
            "verify", "--name", "unman-debs", "--src", str(unman),
            "--check", "synth-only", "--check", "synth-missing",
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("missing .deb for required package 'synth-missing'", res.stderr)

    def test_populated_install_confold_and_idempotence(self) -> None:
        if not unshare_available():
            self.skipTest("unshare -Ur unavailable")

        src = self.tmp / "ok-src"
        src.mkdir()
        user_cfg = self.root / "etc/default/synth-gps"
        user_cfg.write_text("# user-customized config\nDEVICES=\"/dev/pts/9\"\n", encoding="utf-8")

        deb_lib = build_synth_deb(
            src, "synth-lib", "1.2-1", self.arch,
            files={"/usr/share/doc/synth-lib/readme": "lib\n"},
        )
        deb_app = build_synth_deb(
            src, "synth-app", "1.2-1", self.arch,
            depends="synth-lib (= 1.2-1)",
            files={
                "/etc/default/synth-gps": "# default upstream config\nDEVICES=\"\"\n",
                "/usr/share/synth-app/marker": "present\n",
            },
            conffiles=["/etc/default/synth-gps"],
        )
        manifest = self.tmp / "ok.manifest"
        write_manifest(
            manifest,
            [("synth-lib", "1.2-1", self.arch, deb_lib), ("synth-app", "1.2-1", self.arch, deb_app)],
        )
        log_file = self.tmp / "stage.log"

        res = self.run_helper(
            "stage", "--name", "synth-debs", "--src", str(src),
            "--root", str(self.root), "--mode", "root",
            "--manifest", str(manifest),
            "--check", "synth-app",
            "--check", "file:/usr/share/synth-app/marker",
            "--log", str(log_file),
            userns=True,
        )
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        self.assertIn("OK: synth-debs: installed and verified (2 debs)", res.stdout)

        # User conffile preserved (--force-confold)
        self.assertEqual(
            user_cfg.read_text(encoding="utf-8"),
            "# user-customized config\nDEVICES=\"/dev/pts/9\"\n",
        )
        self.assertTrue((self.root / "etc/default/synth-gps.dpkg-dist").is_file())
        self.assertTrue((self.root / "opt/synth-debs/MANIFEST").is_file())

        # dpkg -V clean on installed root
        verify = subprocess.run(
            ["dpkg", f"--root={self.root}", f"--admindir={self.root / 'var/lib/dpkg'}", "-V", "synth-lib", "synth-app"],
            capture_output=True, text=True,
        )
        self.assertEqual(verify.returncode, 0, verify.stdout + verify.stderr)

        # Second run must be idempotent and skip dpkg -i (even if .dpkg-dist removed).
        (self.root / "etc/default/synth-gps.dpkg-dist").unlink()
        log2 = self.tmp / "stage2.log"
        res2 = self.run_helper(
            "stage", "--name", "synth-debs", "--src", str(src),
            "--root", str(self.root), "--mode", "root",
            "--manifest", str(manifest),
            "--check", "synth-app",
            "--check", "file:/usr/share/synth-app/marker",
            "--log", str(log2),
            userns=True,
        )
        self.assertEqual(res2.returncode, 0, res2.stderr)
        self.assertIn("SKIP: synth-debs: already installed (idempotent)", res2.stdout)
        self.assertFalse((self.root / "etc/default/synth-gps.dpkg-dist").exists())

        # Also test install subcommand idempotence directly from staged /opt/synth-debs
        res3 = self.run_helper(
            "install", "--name", "synth-debs",
            "--root", str(self.root), "--mode", "root",
            "--check", "synth-app",
            "--check", "file:/usr/share/synth-app/marker",
            userns=True,
        )
        self.assertEqual(res3.returncode, 0, res3.stderr)
        self.assertIn("SKIP: synth-debs: already installed (idempotent)", res3.stdout)

    def test_failing_install_reports_error(self) -> None:
        if not unshare_available():
            self.skipTest("unshare -Ur unavailable")

        # Case A: unsatisfied dependency causes dpkg -i failure (nonzero exit)
        src = self.tmp / "fail-src"
        src.mkdir()
        deb_bad = build_synth_deb(
            src, "synth-broken", "1.0-1", self.arch,
            depends="nonexistent-dep-pkg (>= 9.9)",
        )
        manifest = self.tmp / "fail.manifest"
        write_manifest(manifest, [("synth-broken", "1.0-1", self.arch, deb_bad)])
        log_file = self.tmp / "fail.log"
        res = self.run_helper(
            "stage", "--name", "fail-debs", "--src", str(src),
            "--root", str(self.root), "--mode", "root",
            "--manifest", str(manifest), "--log", str(log_file),
            userns=True,
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("dpkg -i failed", res.stderr)
        self.assertIn("nonexistent-dep-pkg", log_file.read_text(encoding="utf-8"))

        # Case B: post-install verification failure when --check file: is absent
        src2 = self.tmp / "missfile-src"
        src2.mkdir()
        deb_ok = build_synth_deb(src2, "synth-ok", "1.0-1", self.arch)
        manifest2 = self.tmp / "missfile.manifest"
        write_manifest(manifest2, [("synth-ok", "1.0-1", self.arch, deb_ok)])
        res2 = self.run_helper(
            "stage", "--name", "missfile-debs", "--src", str(src2),
            "--root", str(self.root), "--mode", "root",
            "--manifest", str(manifest2),
            "--check", "file:/usr/share/never-created",
            userns=True,
        )
        self.assertNotEqual(res2.returncode, 0)
        self.assertIn("post-install verification failed: file:/usr/share/never-created", res2.stderr)

    def test_rootfs_sync_generates_valid_early_setup(self) -> None:
        sync_root = self.tmp / "sync-root"
        (sync_root / "etc/systemd/system").mkdir(parents=True)
        (sync_root / "etc/udev/rules.d").mkdir(parents=True)
        (sync_root / "etc/group").write_text("root:x:0:\n", encoding="utf-8")
        (sync_root / "etc/passwd").write_text("root:x:0:0:root:/root:/bin/sh\n", encoding="utf-8")

        cmd = [
            str(ROOTFS_SYNC), "--root", str(sync_root),
            "--src", str(REPO_ROOT / "Documentation/realme-gt2pro"),
        ]
        if unshare_available():
            cmd = ["unshare", "-Ur", *cmd]

        res = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((sync_root / "usr/local/sbin/gt2pro-deb-bundle").is_file())
        self.assertTrue((sync_root / "usr/local/sbin/gt2pro-early-setup").is_file())
        for bname in ("ui-debs", "modem-debs", "gps-debs"):
            self.assertTrue(
                (sync_root / "usr/local/share/gt2pro/bundles" / f"{bname}.manifest").is_file()
            )
        sh_check = subprocess.run(
            ["sh", "-n", str(sync_root / "usr/local/sbin/gt2pro-early-setup")],
            capture_output=True, text=True,
        )
        self.assertEqual(sh_check.returncode, 0, sh_check.stderr)
        early_text = (sync_root / "usr/local/sbin/gt2pro-early-setup").read_text(encoding="utf-8")
        self.assertIn("run_early_bundle modem-debs --check rmtfs --check libqmi-utils", early_text)
        self.assertIn("run_early_bundle gps-debs --check gpsd --check gpsd-tools", early_text)
        self.assertIn(
            "run_early_bundle ssc-debs --require-versions --check hexagonrpcd --check libhexagonrpc0.4 --check iio-sensor-proxy",
            early_text,
        )
        self.assertIn(
            "run_early_bundle camera-debs --require-versions --check megapixels --check imagemagick --check libimage-exiftool-perl",
            early_text,
        )
        self.assertIn("gnome-console --check gnome-system-monitor", early_text)
        self.assertFalse((BUNDLES_DIR / "camera-debs.manifest").exists())
        self.assertFalse((sync_root / "usr/local/share/gt2pro/bundles/camera-debs.manifest").exists())

    def test_unmanifested_version_aware_stock_missing_patched_newer_and_no_downgrade(self) -> None:
        if not unshare_available():
            self.skipTest("unshare -Ur unavailable")

        # Build stock debs and patched bundle debs
        stock_src = self.tmp / "stock-src"
        stock_src.mkdir()
        s_lib_stock = build_synth_deb(stock_src, "synth-camlib", "0.2.2-1", self.arch, files={"/usr/share/synth-camlib/v": "stock\n"})
        s_app_stock = build_synth_deb(stock_src, "synth-camapp", "2.1.0-1", self.arch, depends="synth-camlib (>= 0.2.2-1)", files={"/usr/share/synth-camapp/v": "stock\n"})
        s_extra_stock = build_synth_deb(stock_src, "synth-camextra", "3.0-1", self.arch, files={"/usr/share/synth-camextra/v": "stock\n"})

        bundle_src = self.tmp / "cam-bundle"
        bundle_src.mkdir()
        b_lib = build_synth_deb(bundle_src, "synth-camlib", "0.2.2-1+sm8450.2", self.arch, files={"/usr/share/synth-camlib/v": "patched\n"})
        b_app = build_synth_deb(bundle_src, "synth-camapp", "2.1.0-1+sm8450.3", self.arch, depends="synth-camlib (>= 0.2.2-1+sm8450.2)", files={"/usr/share/synth-camapp/v": "patched\n"})
        b_extra = build_synth_deb(bundle_src, "synth-camextra", "3.0-1", self.arch, files={"/usr/share/synth-camextra/v": "stock\n"})
        write_unmanifested_versions(
            bundle_src,
            [
                ("synth-camlib", "0.2.2-1+sm8450.2", self.arch, b_lib),
                ("synth-camapp", "2.1.0-1+sm8450.3", self.arch, b_app),
                ("synth-camextra", "3.0-1", self.arch, b_extra),
            ],
        )

        # Case 1: Stock-installed versions must trigger install required -> upgrade -> idempotent skip
        root_stock = self.tmp / "root-stock"
        init_synth_dpkg_root(root_stock)
        seed_dpkg_install(root_stock, s_lib_stock, s_app_stock, s_extra_stock)
        dry1 = self.run_helper(
            "stage", "--name", "camera-debs", "--src", str(bundle_src),
            "--root", str(root_stock), "--mode", "root", "--dry-run", "--require-versions",
            "--check", "synth-camapp", "--check", "synth-camextra",
        )
        self.assertEqual(dry1.returncode, 0, dry1.stderr)
        self.assertIn("DRY-RUN: camera-debs: install required", dry1.stdout)
        self.assertNotIn("SKIP:", dry1.stdout)

        st1 = self.run_helper(
            "stage", "--name", "camera-debs", "--src", str(bundle_src),
            "--root", str(root_stock), "--mode", "root", "--require-versions",
            "--check", "synth-camapp", "--check", "synth-camextra",
            userns=True,
        )
        self.assertEqual(st1.returncode, 0, st1.stderr + st1.stdout)
        self.assertIn("OK: camera-debs: installed and verified (3 debs)", st1.stdout)
        self.assertTrue((root_stock / "opt/camera-debs/VERSIONS").is_file())
        self.assertTrue((root_stock / "opt/camera-debs/SHA256SUMS").is_file())
        q1 = subprocess.check_output(
            ["dpkg-query", f"--admindir={root_stock / 'var/lib/dpkg'}", "-W", "-f=${Package}\t${Version}\n", "synth-camlib", "synth-camapp"],
            text=True,
        )
        self.assertIn("synth-camlib\t0.2.2-1+sm8450.2", q1)
        self.assertIn("synth-camapp\t2.1.0-1+sm8450.3", q1)

        # Both stage and first-boot install now skip idempotently
        st2 = self.run_helper(
            "stage", "--name", "camera-debs", "--src", str(bundle_src),
            "--root", str(root_stock), "--mode", "root", "--require-versions",
            "--check", "synth-camapp", "--check", "synth-camextra",
            userns=True,
        )
        self.assertEqual(st2.returncode, 0, st2.stderr)
        self.assertIn("SKIP: camera-debs: already installed (idempotent)", st2.stdout)
        inst2 = self.run_helper(
            "install", "--name", "camera-debs",
            "--root", str(root_stock), "--mode", "root", "--require-versions",
            "--check", "synth-camapp", "--check", "synth-camextra",
            userns=True,
        )
        self.assertEqual(inst2.returncode, 0, inst2.stderr)
        self.assertIn("SKIP: camera-debs: already installed (idempotent)", inst2.stdout)

        # Case 2: Missing package (synth-camlib patched present, synth-camapp absent) -> install required -> install
        root_missing = self.tmp / "root-missing"
        init_synth_dpkg_root(root_missing)
        seed_dpkg_install(root_missing, b_lib, b_extra)
        dry_miss = self.run_helper(
            "stage", "--name", "camera-debs", "--src", str(bundle_src),
            "--root", str(root_missing), "--mode", "root", "--dry-run", "--require-versions",
            "--check", "synth-camapp", "--check", "synth-camextra",
        )
        self.assertEqual(dry_miss.returncode, 0, dry_miss.stderr)
        self.assertIn("DRY-RUN: camera-debs: install required", dry_miss.stdout)
        st_miss = self.run_helper(
            "stage", "--name", "camera-debs", "--src", str(bundle_src),
            "--root", str(root_missing), "--mode", "root", "--require-versions",
            "--check", "synth-camapp", "--check", "synth-camextra",
            userns=True,
        )
        self.assertEqual(st_miss.returncode, 0, st_miss.stderr + st_miss.stdout)
        self.assertIn("OK: camera-debs: installed and verified (3 debs)", st_miss.stdout)

        # Case 3: Newer versions installed (must not downgrade and must skip or upgrade only older)
        newer_src = self.tmp / "newer-src"
        newer_src.mkdir()
        n_lib = build_synth_deb(newer_src, "synth-camlib", "0.2.2-1+sm8450.5", self.arch, files={"/usr/share/synth-camlib/v": "newer\n"})
        n_app = build_synth_deb(newer_src, "synth-camapp", "2.1.0-1+sm8450.9", self.arch, depends="synth-camlib (>= 0.2.2-1+sm8450.2)", files={"/usr/share/synth-camapp/v": "newer\n"})
        n_extra = build_synth_deb(newer_src, "synth-camextra", "3.1-1", self.arch, files={"/usr/share/synth-camextra/v": "newer\n"})

        # All newer -> skip idempotently
        root_newer = self.tmp / "root-newer"
        init_synth_dpkg_root(root_newer)
        seed_dpkg_install(root_newer, n_lib, n_app, n_extra)
        skip_newer = self.run_helper(
            "stage", "--name", "camera-debs", "--src", str(bundle_src),
            "--root", str(root_newer), "--mode", "root", "--require-versions",
            "--check", "synth-camapp>=2.1.0-1+sm8450.3", "--check", "synth-camextra",
            userns=True,
        )
        self.assertEqual(skip_newer.returncode, 0, skip_newer.stderr)
        self.assertIn("SKIP: camera-debs: already installed (idempotent)", skip_newer.stdout)

        # Mixed: synth-camlib and synth-camextra newer, synth-camapp stock -> upgrades app ONLY, keeps newer lib & extra!
        root_mixed = self.tmp / "root-mixed"
        init_synth_dpkg_root(root_mixed)
        seed_dpkg_install(root_mixed, n_lib, s_app_stock, n_extra)
        st_mixed = self.run_helper(
            "stage", "--name", "camera-debs", "--src", str(bundle_src),
            "--root", str(root_mixed), "--mode", "root", "--require-versions",
            "--check", "synth-camapp", "--check", "synth-camextra",
            userns=True,
        )
        self.assertEqual(st_mixed.returncode, 0, st_mixed.stderr + st_mixed.stdout)
        q_mixed = subprocess.check_output(
            ["dpkg-query", f"--admindir={root_mixed / 'var/lib/dpkg'}", "-W", "-f=${Package}\t${Version}\n",
             "synth-camlib", "synth-camapp", "synth-camextra"],
            text=True,
        )
        self.assertIn("synth-camlib\t0.2.2-1+sm8450.5", q_mixed)
        self.assertIn("synth-camapp\t2.1.0-1+sm8450.3", q_mixed)
        self.assertIn("synth-camextra\t3.1-1", q_mixed)

        # Case 4: Unmanifested bundle WITHOUT VERSIONS (e.g. ssc-debs/audio-debs) still checks .deb versions
        unman_novers = self.tmp / "unman-novers"
        unman_novers.mkdir()
        build_synth_deb(unman_novers, "synth-camlib", "0.2.2-1+sm8450.2", self.arch)
        root_stock_lib = self.tmp / "root-stock-lib"
        init_synth_dpkg_root(root_stock_lib)
        seed_dpkg_install(root_stock_lib, s_lib_stock)
        dry_novers = self.run_helper(
            "stage", "--name", "ssc-debs", "--src", str(unman_novers),
            "--root", str(root_stock_lib), "--mode", "root", "--dry-run", "--check", "synth-camlib",
        )
        self.assertEqual(dry_novers.returncode, 0, dry_novers.stderr)
        self.assertIn("DRY-RUN: ssc-debs: install required", dry_novers.stdout)

        # Case 5: Explicit --check pkg=ver fails when installed version is newer
        exact_fail = self.run_helper(
            "stage", "--name", "camera-debs", "--src", str(bundle_src),
            "--root", str(root_newer), "--mode", "root", "--dry-run", "--require-versions",
            "--check", "synth-camapp=2.1.0-1+sm8450.3", "--check", "synth-camextra",
        )
        self.assertEqual(exact_fail.returncode, 0, exact_fail.stderr)
        self.assertIn("DRY-RUN: camera-debs: install required", exact_fail.stdout)

    def test_unmanifested_wifi_debs_newer_dep_partial_and_corrupt(self) -> None:
        if not unshare_available():
            self.skipTest("unshare -Ur unavailable")

        wifi_src = self.tmp / "wifi-src"
        wifi_src.mkdir()
        deb_dep_old = build_synth_deb(wifi_src, "synth-libdw", "0.197-1", self.arch, files={"/usr/share/synth-libdw/v": "old\n"})
        deb_iw = build_synth_deb(wifi_src, "synth-iw", "6.17-1+b1", self.arch, files={"/usr/sbin/synth-iw": "iw\n"})
        deb_rfkill = build_synth_deb(wifi_src, "synth-rfkill", "2.42.4-1", self.arch, files={"/usr/sbin/synth-rfkill": "rfkill\n"})

        newer_src = self.tmp / "wifi-newer"
        newer_src.mkdir()
        deb_dep_new = build_synth_deb(newer_src, "synth-libdw", "0.197-2", self.arch, files={"/usr/share/synth-libdw/v": "new\n"})

        # 1. All installed with newer dependency -> idempotent skip
        root_ok = self.tmp / "wifi-root-ok"
        init_synth_dpkg_root(root_ok)
        seed_dpkg_install(root_ok, deb_dep_new, deb_iw, deb_rfkill)
        copy_tree_writable(wifi_src, root_ok / "opt/wifi-debs")
        res_skip = self.run_helper(
            "install", "--name", "wifi-debs", "--root", str(root_ok), "--mode", "root",
            "--check", "synth-iw", "--check", "synth-rfkill",
            userns=True,
        )
        self.assertEqual(res_skip.returncode, 0, res_skip.stderr)
        self.assertIn("SKIP: wifi-debs: already installed (idempotent)", res_skip.stdout)

        # 2. Missing synth-iw while synth-libdw is newer -> installs synth-iw without downgrading synth-libdw
        root_miss = self.tmp / "wifi-root-miss"
        init_synth_dpkg_root(root_miss)
        seed_dpkg_install(root_miss, deb_dep_new, deb_rfkill)
        copy_tree_writable(wifi_src, root_miss / "opt/wifi-debs")
        res_inst = self.run_helper(
            "install", "--name", "wifi-debs", "--root", str(root_miss), "--mode", "root",
            "--check", "synth-iw", "--check", "synth-rfkill",
            userns=True,
        )
        self.assertEqual(res_inst.returncode, 0, res_inst.stderr + res_inst.stdout)
        self.assertIn("OK: wifi-debs: installed and verified (3 debs)", res_inst.stdout)
        q_wifi = subprocess.check_output(
            ["dpkg-query", f"--admindir={root_miss / 'var/lib/dpkg'}", "-W", "-f=${Package}\t${Version}\n",
             "synth-libdw", "synth-iw", "synth-rfkill"],
            text=True,
        )
        self.assertIn("synth-libdw\t0.197-2", q_wifi)
        self.assertIn("synth-iw\t6.17-1+b1", q_wifi)

        # 3. Partial wifi-debs (missing rfkill) -> explicit failure
        (root_ok / "opt/wifi-debs" / deb_rfkill.name).unlink()
        res_part = self.run_helper(
            "install", "--name", "wifi-debs", "--root", str(root_ok), "--mode", "root",
            "--check", "synth-iw", "--check", "synth-rfkill",
        )
        self.assertNotEqual(res_part.returncode, 0)
        self.assertIn("missing .deb for required package 'synth-rfkill'", res_part.stderr)

        # 4. Corrupt deb in wifi-debs -> explicit failure
        (root_ok / "opt/wifi-debs" / deb_rfkill.name).write_bytes(b"corrupt-deb")
        res_bad = self.run_helper(
            "install", "--name", "wifi-debs", "--root", str(root_ok), "--mode", "root",
            "--check", "synth-iw", "--check", "synth-rfkill",
        )
        self.assertNotEqual(res_bad.returncode, 0)
        self.assertIn("corrupt deb archive", res_bad.stderr)

        # 5. If real /opt/wifi-debs and /var/lib/dpkg/status exist (on mb009), verify actual bundle skips cleanly
        live_wifi = Path("/opt/wifi-debs")
        live_status = Path("/var/lib/dpkg/status")
        if live_wifi.is_dir() and list(live_wifi.glob("*.deb")) and live_status.is_file():
            root_live = self.tmp / "wifi-root-live"
            init_synth_dpkg_root(root_live, live_status.read_text(encoding="utf-8", errors="ignore"))
            copy_tree_writable(live_wifi, root_live / "opt/wifi-debs")
            res_live = self.run_helper(
                "install", "--name", "wifi-debs", "--root", str(root_live), "--mode", "root",
                "--check", "iw", "--check", "rfkill",
            )
            self.assertEqual(res_live.returncode, 0, res_live.stderr)
            self.assertIn("SKIP: wifi-debs: already installed (idempotent)", res_live.stdout)

    def test_corrupted_missing_version_data_and_bypass_rejected(self) -> None:
        src = self.tmp / "ver-err-src"
        src.mkdir()
        b_lib = build_synth_deb(src, "synth-vlib", "1.0-1+sm8450.1", self.arch)
        b_app = build_synth_deb(src, "synth-vapp", "2.0-1+sm8450.1", self.arch, depends="synth-vlib (>= 1.0-1+sm8450.1)")
        vers, sums = write_unmanifested_versions(
            src,
            [("synth-vlib", "1.0-1+sm8450.1", self.arch, b_lib), ("synth-vapp", "2.0-1+sm8450.1", self.arch, b_app)],
        )
        assert sums is not None

        # Baseline valid verify passes
        ok = self.run_helper("verify", "--name", "camera-debs", "--src", str(src), "--require-versions", "--check", "synth-vapp")
        self.assertEqual(ok.returncode, 0, ok.stderr)

        # 1. Corrupted VERSIONS content fails SHA256SUMS
        orig_vers = vers.read_text(encoding="utf-8")
        vers.write_text("# corrupted\n", encoding="utf-8")
        bad1 = self.run_helper("verify", "--name", "camera-debs", "--src", str(src), "--require-versions", "--check", "synth-vapp")
        self.assertNotEqual(bad1.returncode, 0)
        self.assertIn("SHA256SUMS check failed", bad1.stderr)
        vers.write_text(orig_vers, encoding="utf-8")

        # 2. VERSIONS deleted while SHA256SUMS expects it -> fails SHA256SUMS even without --require-versions
        vers.unlink()
        bad2 = self.run_helper("verify", "--name", "camera-debs", "--src", str(src), "--check", "synth-vapp")
        self.assertNotEqual(bad2.returncode, 0)
        self.assertIn("SHA256SUMS check failed", bad2.stderr)

        # 3. Both VERSIONS and SHA256SUMS deleted -> --require-versions rejects missing version record
        sums.unlink()
        bad3 = self.run_helper("verify", "--name", "camera-debs", "--src", str(src), "--require-versions", "--check", "synth-vapp")
        self.assertNotEqual(bad3.returncode, 0)
        self.assertIn("missing bundle version record", bad3.stderr)

        # 4. Empty SHA256SUMS rejected
        vers.write_text(orig_vers, encoding="utf-8")
        sums.write_text("", encoding="utf-8")
        bad4 = self.run_helper("verify", "--name", "camera-debs", "--src", str(src), "--require-versions")
        self.assertNotEqual(bad4.returncode, 0)
        self.assertIn("empty or malformed SHA256SUMS", bad4.stderr)

        # 5. SHA256SUMS omits VERSIONS -> rejected
        write_sha256sums(src, [b_lib, b_app])
        bad5 = self.run_helper("verify", "--name", "camera-debs", "--src", str(src), "--require-versions")
        self.assertNotEqual(bad5.returncode, 0)
        self.assertIn("VERSIONS missing from SHA256SUMS", bad5.stderr)

        # 6. Extra untracked .deb alongside VERSIONS (version bypass) -> rejected
        extra_deb = build_synth_deb(src, "synth-extra", "1.0-1", self.arch)
        write_sha256sums(src, [vers, b_lib, b_app, extra_deb])
        bad6 = self.run_helper("verify", "--name", "camera-debs", "--src", str(src), "--require-versions")
        self.assertNotEqual(bad6.returncode, 0)
        self.assertIn("untracked .deb", bad6.stderr)
        extra_deb.unlink()
        write_sha256sums(src, [vers, b_lib, b_app])

        # 7. Duplicate package .deb in unmanifested bundle without VERSIONS -> rejected
        dup_dir = self.tmp / "dup-dir"
        dup_dir.mkdir()
        build_synth_deb(dup_dir, "synth-dup", "1.0-1", self.arch)
        build_synth_deb(dup_dir, "synth-dup", "2.0-1", self.arch)
        bad_dup = self.run_helper("verify", "--name", "dup-debs", "--src", str(dup_dir))
        self.assertNotEqual(bad_dup.returncode, 0)
        self.assertIn("duplicate package 'synth-dup'", bad_dup.stderr)

        # 8. Intra-bundle dependency mismatch (older lib deb than app Depends) -> rejected
        dep_bad = self.tmp / "dep-bad"
        dep_bad.mkdir()
        old_lib = build_synth_deb(dep_bad, "synth-vlib", "1.0-1", self.arch)
        new_app = build_synth_deb(dep_bad, "synth-vapp", "2.0-1+sm8450.1", self.arch, depends="synth-vlib (>= 1.0-1+sm8450.1)")
        write_unmanifested_versions(
            dep_bad,
            [("synth-vlib", "1.0-1", self.arch, old_lib), ("synth-vapp", "2.0-1+sm8450.1", self.arch, new_app)],
        )
        bad7 = self.run_helper("verify", "--name", "camera-debs", "--src", str(dep_bad), "--require-versions")
        self.assertNotEqual(bad7.returncode, 0)
        self.assertIn("dependency mismatch", bad7.stderr)

        # 9. --check pkg>=ver rejects older bundle
        bad8 = self.run_helper(
            "verify", "--name", "camera-debs", "--src", str(src),
            "--versions", str(vers), "--check", "synth-vapp>=9.9-1",
        )
        self.assertNotEqual(bad8.returncode, 0)
        self.assertIn("does not satisfy", bad8.stderr)

        # 10. Verify build-gt2pro-set.sh stage_deb_bundle enforces --require-versions for camera-debs
        build_set_text = (REPO_ROOT / "scripts/build-gt2pro-set.sh").read_text(encoding="utf-8")
        self.assertIn('--require-versions', build_set_text)
        self.assertIn('stage_deb_bundle "${mnt}" "camera-debs" megapixels imagemagick libimage-exiftool-perl', build_set_text)


def copy_into_chroot(src_path: Path, root: Path, copied_libs: set[str]) -> None:
    """Copy a host binary/script and its ELF shared library dependencies into root."""
    if not src_path.exists():
        return
    real = src_path.resolve()
    rel = real.relative_to("/")
    # Ensure everything lives under usr/ so /bin -> usr/bin, /lib -> usr/lib symlinks work.
    if rel.parts[0] in ("bin", "sbin", "lib"):
        rel = Path("usr") / rel
    dst = root / rel
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        chmod_tree_0755(dst.parent, root)
        shutil.copy2(real, dst)
        dst.chmod(0o755)
    # Also preserve original symlink path if src_path was a symlink (e.g. /usr/bin/sh -> dash)
    link_rel = src_path.relative_to("/")
    if link_rel.parts[0] in ("bin", "sbin", "lib"):
        link_rel = Path("usr") / link_rel
    link_dst = root / link_rel
    if link_dst != dst and not link_dst.exists():
        link_dst.parent.mkdir(parents=True, exist_ok=True)
        chmod_tree_0755(link_dst.parent, root)
        shutil.copy2(real, link_dst)
        link_dst.chmod(0o755)

    ldd = subprocess.run(["ldd", str(real)], capture_output=True, text=True)
    if ldd.returncode == 0:
        for tok in ldd.stdout.split():
            if tok.startswith("/") and tok not in copied_libs:
                copied_libs.add(tok)
                lib_p = Path(tok)
                if lib_p.exists():
                    lib_real = lib_p.resolve()
                    lib_rel = lib_p.relative_to("/")
                    if lib_rel.parts[0] in ("bin", "sbin", "lib"):
                        lib_rel = Path("usr") / lib_rel
                    lib_dst = root / lib_rel
                    lib_dst.parent.mkdir(parents=True, exist_ok=True)
                    chmod_tree_0755(lib_dst.parent, root)
                    if not lib_dst.exists():
                        shutil.copy2(lib_real, lib_dst)
                        lib_dst.chmod(0o755)


def copy_tree_writable(src: Path, dst: Path) -> None:
    if not src.exists():
        return
    for p in src.rglob("*"):
        rel = p.relative_to(src)
        target = dst / rel
        if p.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            target.chmod(0o755)
        elif p.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.parent.chmod(0o755)
            shutil.copy2(p, target)
            target.chmod(0o755 if (p.stat().st_mode & 0o111) else 0o644)


class RealBundleIsolatedChrootTests(unittest.TestCase):
    """End-to-end isolated chroot tests against populated out/*-debs."""

    def _collect_reconstructed_base_stanzas(
        self, include_live_pkgs: tuple[str, ...] = ()
    ) -> list[str]:
        dpkg_log = Path("/var/log/dpkg.log")
        status_path = Path("/var/lib/dpkg/status")
        if not dpkg_log.is_file() or not status_path.is_file():
            self.skipTest("dpkg.log / status unavailable")

        post_base = set()
        for line in dpkg_log.read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = line.split()
            if len(parts) >= 4 and parts[2] == "install":
                post_base.add(parts[3].split(":")[0])

        want_live = set(include_live_pkgs)
        base_stanzas = []
        for stanza in status_path.read_text(encoding="utf-8", errors="ignore").strip().split("\n\n"):
            pkg = st = None
            for l in stanza.splitlines():
                if l.startswith("Package: "):
                    pkg = l.split(": ", 1)[1].strip()
                elif l.startswith("Status: "):
                    st = l.split(": ", 1)[1].strip()
            if pkg and st == "install ok installed" and (pkg not in post_base or pkg in want_live):
                base_stanzas.append(stanza)
        return base_stanzas

    def _prepare_chroot_skeleton(self, td_path: Path, base_stanzas: list[str]) -> Path:
        root = td_path / "root"
        for sub in (
            "usr/bin",
            "usr/sbin",
            "usr/lib",
            "usr/local/bin",
            "usr/local/sbin",
            "usr/local/lib",
            "usr/local/share",
            "etc/default",
            "etc/alternatives",
            "etc/systemd/system/multi-user.target.wants",
            "etc/systemd/system/sockets.target.wants",
            "etc/udev/rules.d",
            "etc/ssh/sshd_config.d",
            "var/lib/dpkg/info",
            "var/lib/dpkg/updates",
            "var/lib/dpkg/triggers",
            "var/lib/dpkg/alternatives",
            "var/lib/systemd/deb-systemd-helper-enabled",
            "var/log",
            "run",
            "tmp",
            "dev",
            "opt",
            "root",
            "home/user",
        ):
            d = root / sub
            d.mkdir(parents=True, exist_ok=True)
            chmod_tree_0755(d, td_path)

        copied_libs: set[str] = set()
        runtime_bins = [
            "/bin/sh", "/bin/dash", "/bin/bash",
            "/usr/bin/env", "/usr/bin/dpkg", "/usr/bin/dpkg-deb",
            "/usr/bin/dpkg-query", "/usr/bin/dpkg-divert", "/usr/bin/dpkg-split",
            "/usr/bin/dpkg-statoverride", "/usr/bin/dpkg-realpath",
            "/usr/bin/dpkg-maintscript-helper", "/usr/bin/update-alternatives",
            "/usr/bin/deb-systemd-helper", "/usr/bin/deb-systemd-invoke",
            "/usr/bin/perl", "/usr/bin/awk", "/usr/bin/mawk",
            "/usr/bin/sed", "/usr/bin/grep", "/usr/bin/install",
            "/usr/bin/mkdir", "/usr/bin/rmdir", "/usr/bin/rm", "/usr/bin/mv", "/usr/bin/cp",
            "/usr/bin/ln", "/usr/bin/chmod", "/usr/bin/chown",
            "/usr/bin/cat", "/usr/bin/printf", "/usr/bin/date", "/usr/bin/tar",
            "/usr/bin/gzip", "/usr/bin/xz", "/usr/bin/zstd",
            "/usr/bin/sha256sum", "/usr/bin/mktemp", "/usr/bin/find",
            "/usr/bin/basename", "/usr/bin/dirname", "/usr/bin/realpath",
            "/usr/bin/tr", "/usr/bin/sort", "/usr/bin/touch",
            "/usr/bin/sleep", "/usr/bin/getent", "/usr/bin/id",
            "/usr/bin/stat", "/usr/bin/readlink", "/usr/bin/true",
            "/usr/bin/false", "/usr/bin/cut", "/usr/bin/head",
            "/usr/bin/tail", "/usr/bin/wc", "/usr/bin/test",
            "/usr/bin/diff", "/usr/bin/cmp", "/usr/bin/xargs",
            "/usr/bin/expr", "/usr/bin/uname", "/usr/bin/which",
            "/usr/bin/dpkg-trigger", "/usr/bin/run-parts",
            "/usr/sbin/ldconfig", "/usr/sbin/start-stop-daemon",
            "/usr/sbin/useradd", "/usr/sbin/groupadd", "/usr/sbin/usermod",
            "/usr/sbin/update-rc.d", "/usr/sbin/aa-enabled",
        ]
        for bp in runtime_bins:
            copy_into_chroot(Path(bp), root, copied_libs)

        for tree in (
            "/usr/lib/aarch64-linux-gnu/perl-base",
            "/usr/share/perl5",
            "/usr/share/dpkg",
            "/usr/share/adduser",
        ):
            p = Path(tree)
            copy_tree_writable(p, root / p.relative_to("/"))

        (root / "etc/passwd").write_text(
            "root:x:0:0:root:/root:/bin/sh\n"
            "daemon:x:1:1:daemon:/usr/sbin:/usr/sbin/nologin\n"
            "gpsd:*:100:20:GPSD system user:/run/gpsd:/bin/false\n"
            "nobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin\n",
            encoding="utf-8",
        )
        (root / "etc/shadow").write_text(
            "root:*:19000:0:99999:7:::\n"
            "daemon:*:19000:0:99999:7:::\n"
            "gpsd:!:19000::::::\n"
            "nobody:*:19000:0:99999:7:::\n",
            encoding="utf-8",
        )
        (root / "etc/group").write_text(
            "root:x:0:\n"
            "daemon:x:1:\n"
            "dialout:x:20:\n"
            "nogroup:x:65534:\n",
            encoding="utf-8",
        )
        (root / "var/lib/dpkg/status").write_text(
            "\n\n".join(base_stanzas) + "\n", encoding="utf-8"
        )
        return root

    def test_real_bundles_in_unshare_chroot(self) -> None:
        for bname in ("ui-debs", "modem-debs", "gps-debs"):
            bdir = REPO_ROOT / "out" / bname
            if not bdir.is_dir() or not list(bdir.glob("*.deb")):
                self.skipTest(f"{bdir} not populated")
        if not unshare_available():
            self.skipTest("unshare -Ur unavailable")

        base_stanzas = self._collect_reconstructed_base_stanzas()

        with tempfile.TemporaryDirectory(prefix="gt2pro-chroot-", dir="/tmp") as td:
            td_path = Path(td)
            td_path.chmod(0o755)
            root = self._prepare_chroot_skeleton(td_path, base_stanzas)
            # Custom synthetic /etc/default/gpsd must be preserved by --force-confold
            (root / "etc/default/gpsd").write_text(
                '# Synthetic custom gpsd config\nDEVICES="/dev/pts/42"\nGPSD_OPTIONS=""\nUSBAUTO="false"\n',
                encoding="utf-8",
            )

            inner = textwrap.dedent(f"""\
                set -eu
                export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${{PATH:-}}"
                TD="{td_path}"
                ln -s usr/bin "$TD/root/bin"
                ln -s usr/sbin "$TD/root/sbin"
                ln -s usr/lib "$TD/root/lib"
                touch "$TD/root/dev/null" "$TD/root/dev/urandom"
                mount --bind /dev/null "$TD/root/dev/null"
                mount --bind /dev/urandom "$TD/root/dev/urandom"
                cleanup() {{
                    umount "$TD/root/dev/null" 2>/dev/null || true
                    umount "$TD/root/dev/urandom" 2>/dev/null || true
                }}
                trap cleanup EXIT
                chroot "$TD/root" /sbin/ldconfig

                "{ROOTFS_SYNC}" --root "$TD/root" --src "{REPO_ROOT / 'Documentation/realme-gt2pro'}"

                "{HELPER}" stage --mode chroot --root "$TD/root" --name ui-debs \
                    --src "{REPO_ROOT / 'out/ui-debs'}" \
                    --manifest "{BUNDLES_DIR / 'ui-debs.manifest'}" \
                    --check upower --check file:/usr/share/backgrounds/gnome/blobs-d.svg \
                    --check gnome-console --check gnome-system-monitor \
                    --log "$TD/ui.log"
                "{HELPER}" stage --mode chroot --root "$TD/root" --name modem-debs \
                    --src "{REPO_ROOT / 'out/modem-debs'}" \
                    --manifest "{BUNDLES_DIR / 'modem-debs.manifest'}" \
                    --check rmtfs --check libqmi-utils \
                    --log "$TD/modem.log"
                "{HELPER}" stage --mode chroot --root "$TD/root" --name gps-debs \
                    --src "{REPO_ROOT / 'out/gps-debs'}" \
                    --manifest "{BUNDLES_DIR / 'gps-debs.manifest'}" \
                    --check gpsd --check gpsd-tools \
                    --log "$TD/gps.log"

                chroot "$TD/root" dpkg -V gnome-console gnome-system-monitor rmtfs libqmi-utils gpsd gpsd-tools
                chroot "$TD/root" dpkg-query -W -f='${{Package}}\\t${{Version}}\\t${{Status}}\\n' \
                    gnome-console gnome-system-monitor rmtfs libqmi-utils gpsd gpsd-tools

                grep -Fxq 'ExecStart=/usr/bin/rmtfs -r -P -s' "$TD/root/usr/lib/systemd/system/rmtfs.service"
                [ ! -e "$TD/root/etc/systemd/system/multi-user.target.wants/rmtfs-dir.service" ]
                grep -Fq 'DEVICES="/dev/pts/42"' "$TD/root/etc/default/gpsd"

                "{HELPER}" stage --mode chroot --root "$TD/root" --name modem-debs \
                    --src "{REPO_ROOT / 'out/modem-debs'}" \
                    --manifest "{BUNDLES_DIR / 'modem-debs.manifest'}" \
                    --check rmtfs --check libqmi-utils
                chroot "$TD/root" env TMPDIR=/tmp /usr/local/sbin/gt2pro-early-setup
                grep -Fq 'SKIP: modem-debs: already installed (idempotent)' "$TD/root/run/modem-debs-dpkg.log"
                grep -Fq 'SKIP: gps-debs: already installed (idempotent)' "$TD/root/run/gps-debs-dpkg.log"
            """)

            res = subprocess.run(
                ["unshare", "-Ur", "-m", "sh", "-c", inner],
                capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
            for pkg in ("gnome-console", "gnome-system-monitor", "rmtfs", "libqmi-utils", "gpsd", "gpsd-tools"):
                self.assertIn(f"{pkg}\t", res.stdout)
                self.assertIn("install ok installed", res.stdout)
            self.assertIn("SKIP: modem-debs: already installed (idempotent)", res.stdout)

    def test_camera_debs_stock_installed_in_unshare_chroot(self) -> None:
        cam_dir = REPO_ROOT / "out/camera-debs"
        if not cam_dir.is_dir() or not list(cam_dir.glob("*.deb")) or not (cam_dir / "VERSIONS").is_file():
            self.skipTest(f"{cam_dir} or VERSIONS not populated")
        if not unshare_available():
            self.skipTest("unshare -Ur unavailable")

        cam_versions = read_bundle_versions(cam_dir)
        for pkg in ("libdng1", "libmegapixels1", "megapixels"):
            self.assertIn(pkg, cam_versions)
            self.assertIn("+sm8450.", cam_versions[pkg][0])

        stock_cam_pkgs = (
            "megapixels", "libdng1", "libmegapixels1", "imagemagick", "libimage-exiftool-perl"
        )
        base_stanzas = self._collect_reconstructed_base_stanzas(include_live_pkgs=stock_cam_pkgs)

        with tempfile.TemporaryDirectory(prefix="gt2pro-cam-chroot-", dir="/tmp") as td:
            td_path = Path(td)
            td_path.chmod(0o755)
            root = self._prepare_chroot_skeleton(td_path, base_stanzas)

            inner = textwrap.dedent(f"""\
                set -eu
                export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${{PATH:-}}"
                TD="{td_path}"
                ln -s usr/bin "$TD/root/bin"
                ln -s usr/sbin "$TD/root/sbin"
                ln -s usr/lib "$TD/root/lib"
                touch "$TD/root/dev/null" "$TD/root/dev/urandom"
                mount --bind /dev/null "$TD/root/dev/null"
                mount --bind /dev/urandom "$TD/root/dev/urandom"
                cleanup() {{
                    umount "$TD/root/dev/null" 2>/dev/null || true
                    umount "$TD/root/dev/urandom" 2>/dev/null || true
                }}
                trap cleanup EXIT
                chroot "$TD/root" /sbin/ldconfig

                "{ROOTFS_SYNC}" --root "$TD/root" --src "{REPO_ROOT / 'Documentation/realme-gt2pro'}"

                # Pre-install check against stock-installed camera stanzas must require install (stage + early-setup)
                "{HELPER}" stage --mode chroot --root "$TD/root" --name camera-debs \
                    --src "{cam_dir}" --dry-run --require-versions \
                    --check megapixels --check imagemagick --check libimage-exiftool-perl

                # Stage and install in isolated chroot
                "{HELPER}" stage --mode chroot --root "$TD/root" --name camera-debs \
                    --src "{cam_dir}" --require-versions \
                    --check megapixels --check imagemagick --check libimage-exiftool-perl \
                    --log "$TD/camera.log"

                [ -f "$TD/root/opt/camera-debs/VERSIONS" ]
                [ -f "$TD/root/opt/camera-debs/SHA256SUMS" ]

                # Verify exact patched versions and clean dpkg -V
                chroot "$TD/root" dpkg -V megapixels libdng1 libmegapixels1 imagemagick libimage-exiftool-perl
                chroot "$TD/root" dpkg-query -W -f='${{Package}}\\t${{Version}}\\t${{Status}}\\n' \
                    libdng1 libmegapixels1 megapixels imagemagick libimage-exiftool-perl

                # Only AFTER install do stage and first-boot gt2pro-early-setup skip idempotently
                "{HELPER}" stage --mode chroot --root "$TD/root" --name camera-debs \
                    --src "{cam_dir}" --require-versions \
                    --check megapixels --check imagemagick --check libimage-exiftool-perl
                chroot "$TD/root" env TMPDIR=/tmp /usr/local/sbin/gt2pro-early-setup
                grep -Fq 'SKIP: camera-debs: already installed (idempotent)' "$TD/root/run/camera-debs-dpkg.log"
            """)

            res = subprocess.run(
                ["unshare", "-Ur", "-m", "sh", "-c", inner],
                capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
            self.assertIn("DRY-RUN: camera-debs: install required", res.stdout)
            self.assertIn("OK: camera-debs: installed and verified (31 debs)", res.stdout)
            for pkg in ("libdng1", "libmegapixels1", "megapixels"):
                self.assertIn(f"{pkg}\t{cam_versions[pkg][0]}\tinstall ok installed", res.stdout)
            self.assertIn("SKIP: camera-debs: already installed (idempotent)", res.stdout)

    def test_real_ssc_debs_stock_upgrade_and_migration_in_unshare_chroot(self) -> None:
        ssc_dir = REPO_ROOT / "out/ssc-debs"
        if not ssc_dir.is_dir() or not list(ssc_dir.glob("*.deb")) or not (ssc_dir / "VERSIONS").is_file():
            self.skipTest(f"{ssc_dir} or VERSIONS not populated")
        if not unshare_available():
            self.skipTest("unshare -Ur unavailable")

        # Exclude live patched sensor packages from base stanzas and seed genuine stock 0.4.0-2 / 3.9-1 stanzas.
        exclude_pkgs = {
            "hexagonrpcd", "libhexagonrpc0.4", "iio-sensor-proxy",
            "libssc2", "libssc-bin",
        }
        base_stanzas = [
            s for s in self._collect_reconstructed_base_stanzas()
            if not any(l == f"Package: {p}" for p in exclude_pkgs for l in s.splitlines())
        ]
        stock_status = "\n\n".join(base_stanzas) + "\n\n" + textwrap.dedent("""\
            Package: libhexagonrpc0.4
            Status: install ok installed
            Priority: optional
            Section: libs
            Architecture: arm64
            Source: hexagonrpc
            Version: 0.4.0-2
            Depends: libc6 (>= 2.38)

            Package: hexagonrpcd
            Status: install ok installed
            Priority: optional
            Section: otherosfs
            Architecture: arm64
            Source: hexagonrpc
            Version: 0.4.0-2
            Depends: udev, systemd | systemd-standalone-sysusers | systemd-sysusers, libc6 (>= 2.34), libhexagonrpc0.4 (>= 0.4.0)

            Package: libssc2
            Status: install ok installed
            Priority: optional
            Section: libs
            Architecture: arm64
            Source: libssc
            Version: 0.4.4-2.1

            Package: iio-sensor-proxy
            Status: install ok installed
            Priority: optional
            Section: utils
            Architecture: arm64
            Version: 3.9-1
            Depends: libc6 (>= 2.38), libglib2.0-0t64 (>= 2.76.0), libgudev-1.0-0 (>= 234), libpolkit-gobject-1-0 (>= 0.99), libssc2 (>= 0.4.2)
        """)

        with tempfile.TemporaryDirectory(prefix="gt2pro-ssc-chroot-", dir="/tmp") as td:
            td_path = Path(td)
            td_path.chmod(0o755)
            root = self._prepare_chroot_skeleton(td_path, [])
            (root / "var/lib/dpkg/status").write_text(stock_status, encoding="utf-8")
            # Stub udevadm and systemd-sysusers inside isolated chroot so postinst runs cleanly without touching host udev.
            for stub_name in ("udevadm", "systemd-sysusers"):
                stub_p = root / "usr/bin" / stub_name
                stub_p.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
                stub_p.chmod(0o755)

            inner = textwrap.dedent(f"""\
                set -eu
                export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${{PATH:-}}"
                TD="{td_path}"
                ln -s usr/bin "$TD/root/bin"
                ln -s usr/sbin "$TD/root/sbin"
                ln -s usr/lib "$TD/root/lib"
                touch "$TD/root/dev/null" "$TD/root/dev/urandom"
                mount --bind /dev/null "$TD/root/dev/null"
                mount --bind /dev/urandom "$TD/root/dev/urandom"
                cleanup() {{
                    umount "$TD/root/dev/null" 2>/dev/null || true
                    umount "$TD/root/dev/urandom" 2>/dev/null || true
                }}
                trap cleanup EXIT
                chroot "$TD/root" /sbin/ldconfig

                # 1. Sync on stock rootfs -> fallback drop-ins and sensor preload MUST be staged
                "{ROOTFS_SYNC}" --root "$TD/root" --src "{REPO_ROOT / 'Documentation/realme-gt2pro'}"
                [ -f "$TD/root/etc/systemd/system/hexagonrpcd.service.d/override.conf" ]
                [ -f "$TD/root/etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf" ]
                [ -f "$TD/root/etc/udev/rules.d/81-gt2pro-iio-sensor-proxy.rules" ]
                [ -f "$TD/root/usr/local/src/gt2pro-sensor-proxy-fix.c" ]
                [ -f "$TD/root/usr/local/lib/gt2pro-sensor-proxy-fix.so" ]
                [ -f "$TD/root/usr/local/lib/gt2pro-megapixels-quit-fix.so" ]

                # Add unrelated custom drop-in that must survive migration
                printf '[Service]\\nNice=-5\\n' > "$TD/root/etc/systemd/system/hexagonrpcd.service.d/99-custom.conf"

                # 2. Stage ssc-debs without installing yet -> early-setup upgrades stock -> retires managed drop-ins with backup
                "{HELPER}" stage --mode chroot --root "$TD/root" --name ssc-debs \
                    --src "{ssc_dir}" --dry-run --require-versions \
                    --check hexagonrpcd --check libhexagonrpc0.4 --check iio-sensor-proxy
                mkdir -p "$TD/root/opt/ssc-debs"
                cp -a "{ssc_dir}"/. "$TD/root/opt/ssc-debs/"

                chroot "$TD/root" env TMPDIR=/tmp /usr/local/sbin/gt2pro-early-setup
                grep -Fq 'OK: ssc-debs: installed and verified (15 debs)' "$TD/root/run/ssc-debs-dpkg.log"

                chroot "$TD/root" dpkg -V hexagonrpcd libhexagonrpc0.4 iio-sensor-proxy libssc2 libssc-bin
                chroot "$TD/root" dpkg-query -W -f='${{Package}}\\t${{Version}}\\t${{Status}}\\n' \
                    hexagonrpcd libhexagonrpc0.4 iio-sensor-proxy

                # Managed sensor drop-ins and preload retired; custom 99-custom.conf, sensors-init, and camera preloads preserved
                [ ! -e "$TD/root/etc/systemd/system/hexagonrpcd.service.d/override.conf" ]
                [ ! -e "$TD/root/etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf" ]
                [ ! -e "$TD/root/etc/udev/rules.d/81-gt2pro-iio-sensor-proxy.rules" ]
                [ ! -e "$TD/root/usr/local/src/gt2pro-sensor-proxy-fix.c" ]
                [ ! -e "$TD/root/usr/local/lib/gt2pro-sensor-proxy-fix.so" ]
                [ -f "$TD/root/etc/systemd/system/hexagonrpcd.service.d/99-custom.conf" ]
                [ -f "$TD/root/etc/systemd/system/gt2pro-sensors-init.service" ]
                [ -f "$TD/root/usr/local/lib/gt2pro-megapixels-quit-fix.so" ]
                [ -x "$TD/root/usr/local/bin/megapixels" ]

                bkp_count=$(find "$TD/root/var/backups/gt2pro-sensor-migration" -mindepth 1 -maxdepth 1 -type d | wc -l)
                [ "$bkp_count" -eq 1 ]
                bkp_dir=$(find "$TD/root/var/backups/gt2pro-sensor-migration" -mindepth 1 -maxdepth 1 -type d)
                (cd "$bkp_dir" && sha256sum -c SHA256SUMS >/dev/null)

                # 3. Repeated rootfs-sync + early-setup must be idempotent and not recreate drop-ins or new backups
                "{ROOTFS_SYNC}" --root "$TD/root" --src "{REPO_ROOT / 'Documentation/realme-gt2pro'}"
                chroot "$TD/root" env TMPDIR=/tmp /usr/local/sbin/gt2pro-early-setup
                grep -Fq 'SKIP: ssc-debs: already installed (idempotent)' "$TD/root/run/ssc-debs-dpkg.log"
                [ ! -e "$TD/root/etc/systemd/system/hexagonrpcd.service.d/override.conf" ]
                [ ! -e "$TD/root/usr/local/lib/gt2pro-sensor-proxy-fix.so" ]
                bkp_count2=$(find "$TD/root/var/backups/gt2pro-sensor-migration" -mindepth 1 -maxdepth 1 -type d | wc -l)
                [ "$bkp_count2" -eq 1 ]
            """)

            res = subprocess.run(
                ["unshare", "-Ur", "-m", "sh", "-c", inner],
                capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
            self.assertIn("DRY-RUN: ssc-debs: install required", res.stdout)
            self.assertIn("hexagonrpcd\t0.4.0-2+sm8450.6\tinstall ok installed", res.stdout)
            self.assertIn("libhexagonrpc0.4\t0.4.0-2+sm8450.6\tinstall ok installed", res.stdout)
            self.assertIn("iio-sensor-proxy\t3.9-1+sm8450.2\tinstall ok installed", res.stdout)


class SensorMigrationTests(unittest.TestCase):
    """Isolated temp-root and overlay-chroot tests for #73 sensor migration."""

    CAMERA_PRELOADS = (
        "gt2pro-megapixels-quit-fix",
        "gt2pro-megapixels-stride-fix",
        "gt2pro-megapixels-mono-fix",
        "gt2pro-megapixels-flash-fix",
        "gt2pro-megapixels-dcp-fix",
    )

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="gt2pro-sensor-mig-"))
        self.tmp.chmod(0o755)
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.src = REPO_ROOT / "Documentation/realme-gt2pro"
        self.arch = subprocess.check_output(
            ["dpkg", "--print-architecture"], text=True
        ).strip()

    def _init_root(self, name: str, with_dpkg_status: bool = True) -> Path:
        root = self.tmp / name
        for sub in (
            "dev",
            "etc/systemd/system",
            "etc/udev/rules.d",
            "opt",
            "run",
            "tmp",
            "usr/bin",
            "usr/local/bin",
            "usr/local/sbin",
            "usr/local/src",
            "usr/local/lib",
            "usr/share/glib-2.0/schemas",
        ):
            d = root / sub
            d.mkdir(parents=True, exist_ok=True)
            chmod_tree_0755(d, root)
        (root / "etc/group").write_text("root:x:0:\n", encoding="utf-8")
        (root / "etc/passwd").write_text("root:x:0:0:root:/root:/bin/sh\n", encoding="utf-8")
        if with_dpkg_status:
            init_synth_dpkg_root(root)
        return root

    def _write_dpkg_status(self, root: Path, pkgs: dict[str, str]) -> None:
        stanzas = []
        for pkg, ver in pkgs.items():
            stanzas.append(
                f"Package: {pkg}\n"
                f"Status: install ok installed\n"
                f"Priority: optional\n"
                f"Section: misc\n"
                f"Maintainer: Synthetic Test <test@example.invalid>\n"
                f"Architecture: {self.arch}\n"
                f"Version: {ver}\n"
                f"Description: Synthetic test package\n"
            )
        (root / "var/lib/dpkg/status").write_text("\n".join(stanzas), encoding="utf-8")

    def _run_sync(self, root: Path) -> subprocess.CompletedProcess[str]:
        cmd = [str(ROOTFS_SYNC), "--root", str(root), "--src", str(self.src)]
        if unshare_available():
            cmd = ["unshare", "-Ur", *cmd]
        return subprocess.run(cmd, capture_output=True, text=True)

    def _assert_camera_preloads_intact(self, root: Path) -> None:
        for name in self.CAMERA_PRELOADS:
            self.assertTrue((root / "usr/local/src" / f"{name}.c").is_file(), f"missing {name}.c")
            if shutil.which("gcc") or shutil.which("clang") or shutil.which("aarch64-linux-gnu-gcc"):
                self.assertTrue((root / "usr/local/lib" / f"{name}.so").is_file(), f"missing {name}.so")
        self.assertTrue((root / "usr/local/bin/megapixels").is_file())
        self.assertTrue((root / "etc/udev/rules.d/82-gt2pro-camera-flash.rules").is_file())

    def test_missing_metadata_and_binary_existence_not_trusted(self) -> None:
        root = self._init_root("no-dpkg", with_dpkg_status=False)
        # Plant fake patched-looking binaries without any dpkg metadata: must NOT disable fallback.
        for bin_rel in (
            "usr/bin/hexagonrpcd",
            "usr/libexec/hexagonrpc/hexagonrpcd",
            "usr/libexec/iio-sensor-proxy",
        ):
            p = root / bin_rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            p.chmod(0o755)

        res = self._run_sync(root)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((root / "etc/systemd/system/hexagonrpcd.service.d/override.conf").is_file())
        self.assertTrue((root / "etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf").is_file())
        self.assertTrue((root / "etc/udev/rules.d/81-gt2pro-iio-sensor-proxy.rules").is_file())
        self.assertTrue((root / "usr/local/src/gt2pro-sensor-proxy-fix.c").is_file())
        if shutil.which("gcc") or shutil.which("clang") or shutil.which("aarch64-linux-gnu-gcc"):
            self.assertTrue((root / "usr/local/lib/gt2pro-sensor-proxy-fix.so").is_file())
        self.assertFalse((root / "var/backups/gt2pro-sensor-migration").exists())
        self._assert_camera_preloads_intact(root)

    def test_stock_and_partial_mixed_versions_keep_fallback(self) -> None:
        cases = {
            "stock": {
                "hexagonrpcd": "0.4.0-2",
                "libhexagonrpc0.4": "0.4.0-2",
                "iio-sensor-proxy": "3.9-1",
            },
            "mixed-old-lib": {
                "hexagonrpcd": "0.4.0-2+sm8450.6",
                "libhexagonrpc0.4": "0.4.0-2",
                "iio-sensor-proxy": "3.9-1+sm8450.2",
            },
            "mixed-old-iio": {
                "hexagonrpcd": "0.4.0-2+sm8450.6",
                "libhexagonrpc0.4": "0.4.0-2+sm8450.6",
                "iio-sensor-proxy": "3.9-1+sm8450.1",
            },
            "mixed-missing-iio": {
                "hexagonrpcd": "0.4.0-2+sm8450.6",
                "libhexagonrpc0.4": "0.4.0-2+sm8450.6",
            },
        }
        for label, pkgs in cases.items():
            with self.subTest(case=label):
                root = self._init_root(f"case-{label}")
                self._write_dpkg_status(root, pkgs)
                res = self._run_sync(root)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertTrue((root / "etc/systemd/system/hexagonrpcd.service.d/override.conf").is_file())
                self.assertTrue((root / "etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf").is_file())
                self.assertTrue((root / "etc/udev/rules.d/81-gt2pro-iio-sensor-proxy.rules").is_file())
                self.assertTrue((root / "usr/local/src/gt2pro-sensor-proxy-fix.c").is_file())
                if shutil.which("gcc") or shutil.which("clang") or shutil.which("aarch64-linux-gnu-gcc"):
                    self.assertTrue((root / "usr/local/lib/gt2pro-sensor-proxy-fix.so").is_file())
                self.assertFalse((root / "var/backups/gt2pro-sensor-migration").exists())
                self._assert_camera_preloads_intact(root)

    def test_patched_retires_managed_with_backup_and_is_idempotent(self) -> None:
        root = self._init_root("patched-managed")
        # 1. Start on stock so gt2pro-rootfs-sync generates real managed files + compiled .so
        self._write_dpkg_status(root, {
            "hexagonrpcd": "0.4.0-2",
            "libhexagonrpc0.4": "0.4.0-2",
            "iio-sensor-proxy": "3.9-1",
        })
        res1 = self._run_sync(root)
        self.assertEqual(res1.returncode, 0, res1.stderr)
        # Remove stamp file to simulate legacy pre-migration compiled .so from older gt2pro-early-setup
        stamp_file = root / "usr/local/share/gt2pro/sensor-proxy-fix.so.sha256"
        if stamp_file.exists():
            stamp_file.unlink()
        expected_hashes = {
            "etc/systemd/system/hexagonrpcd.service.d/override.conf": sha256_file(
                root / "etc/systemd/system/hexagonrpcd.service.d/override.conf"
            ),
            "etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf": sha256_file(
                root / "etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf"
            ),
            "etc/udev/rules.d/81-gt2pro-iio-sensor-proxy.rules": sha256_file(
                root / "etc/udev/rules.d/81-gt2pro-iio-sensor-proxy.rules"
            ),
            "usr/local/src/gt2pro-sensor-proxy-fix.c": sha256_file(
                root / "usr/local/src/gt2pro-sensor-proxy-fix.c"
            ),
        }
        so_path = root / "usr/local/lib/gt2pro-sensor-proxy-fix.so"
        if so_path.is_file():
            expected_hashes["usr/local/lib/gt2pro-sensor-proxy-fix.so"] = sha256_file(so_path)

        # 2. Upgrade to patched versions and sync -> must back up and retire all managed artifacts
        self._write_dpkg_status(root, {
            "hexagonrpcd": "0.4.0-2+sm8450.6",
            "libhexagonrpc0.4": "0.4.0-2+sm8450.6",
            "iio-sensor-proxy": "3.9-1+sm8450.2",
        })
        res2 = self._run_sync(root)
        self.assertEqual(res2.returncode, 0, res2.stderr)

        for rel in expected_hashes:
            self.assertFalse((root / rel).exists(), f"managed file still present: {rel}")
        self.assertFalse((root / "etc/systemd/system/hexagonrpcd.service.d").exists())
        self.assertFalse((root / "etc/systemd/system/iio-sensor-proxy.service.d").exists())
        self.assertTrue((root / "etc/systemd/system/gt2pro-sensors-init.service").is_file())
        self._assert_camera_preloads_intact(root)

        bkp_base = root / "var/backups/gt2pro-sensor-migration"
        snaps = [p for p in bkp_base.iterdir() if p.is_dir()]
        self.assertEqual(len(snaps), 1)
        snap = snaps[0]
        for rel, exp_sha in expected_hashes.items():
            bkp_f = snap / rel
            self.assertTrue(bkp_f.is_file(), f"missing backup: {rel}")
            self.assertEqual(sha256_file(bkp_f), exp_sha)
        chk = subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=snap, capture_output=True, text=True)
        self.assertEqual(chk.returncode, 0, chk.stderr)

        # 3. Repeated sync must be idempotent: nothing recreated, no extra backup snapshot
        res3 = self._run_sync(root)
        self.assertEqual(res3.returncode, 0, res3.stderr)
        for rel in expected_hashes:
            self.assertFalse((root / rel).exists(), f"recreated on repeat sync: {rel}")
        self.assertEqual([p for p in bkp_base.iterdir() if p.is_dir()], [snap])
        self._assert_camera_preloads_intact(root)

    def test_patched_preserves_unknown_custom_files(self) -> None:
        root = self._init_root("patched-custom")
        self._write_dpkg_status(root, {
            "hexagonrpcd": "0.4.0-2+sm8450.6",
            "libhexagonrpc0.4": "0.4.0-2+sm8450.6",
            "iio-sensor-proxy": "3.9-1+sm8450.2",
        })
        (root / "etc/systemd/system/hexagonrpcd.service.d").mkdir(parents=True)
        (root / "etc/systemd/system/iio-sensor-proxy.service.d").mkdir(parents=True)
        custom_files = {
            "etc/systemd/system/hexagonrpcd.service.d/override.conf": "[Service]\nNice=-1\n",
            "etc/systemd/system/hexagonrpcd.service.d/99-custom.conf": "[Service]\nTimeoutStartSec=10\n",
            "etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf": "[Service]\nEnvironment=CUSTOM=1\n",
            "etc/systemd/system/iio-sensor-proxy.service.d/99-custom.conf": "[Unit]\nDescription=custom\n",
            "etc/udev/rules.d/99-local.rules": "# local rule\n",
            "usr/local/src/gt2pro-sensor-proxy-fix.c": "/* custom user preload */\nint custom_sym(void) { return 42; }\n",
            "usr/local/lib/gt2pro-sensor-proxy-fix.so": "\x7fELF-custom-not-managed\n",
        }
        for rel, text in custom_files.items():
            (root / rel).write_text(text, encoding="utf-8")
        udev_link = root / "etc/udev/rules.d/81-gt2pro-iio-sensor-proxy.rules"
        udev_link.symlink_to("99-local.rules")

        res = self._run_sync(root)
        self.assertEqual(res.returncode, 0, res.stderr)
        for rel, text in custom_files.items():
            self.assertEqual((root / rel).read_text(encoding="utf-8"), text)
        self.assertTrue(udev_link.is_symlink())
        self.assertEqual(os.readlink(udev_link), "99-local.rules")
        self.assertFalse((root / "var/backups/gt2pro-sensor-migration").exists())
        self._assert_camera_preloads_intact(root)

    def _run_overlay_chroot(self, root: Path, work: Path, inner_body: str) -> subprocess.CompletedProcess[str]:
        ovl_script = textwrap.dedent(f"""\
            set -eu
            export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${{PATH:-}}"
            WORK="{work}"
            ROOT="{root}"
            mkdir -p "$WORK/usr-u" "$WORK/usr-w" "$WORK/mnt" "$WORK/mnt/opt" "$WORK/mnt/run" "$WORK/mnt/tmp" "$WORK/mnt/dev"
            mkdir -p "$WORK/mnt/usr" "$WORK/mnt/etc" "$WORK/mnt/var" "$WORK/mnt/usr/local"
            mount --bind "$ROOT" "$WORK/mnt"
            ln -sfn usr/bin "$WORK/mnt/bin"
            ln -sfn usr/sbin "$WORK/mnt/sbin"
            ln -sfn usr/lib "$WORK/mnt/lib"
            mount -t overlay overlay -o lowerdir=/usr,upperdir="$WORK/usr-u",workdir="$WORK/usr-w" "$WORK/mnt/usr"
            mount --bind "$ROOT/usr/local" "$WORK/mnt/usr/local"
            touch "$WORK/mnt/dev/null" "$WORK/mnt/dev/urandom"
            mount --bind /dev/null "$WORK/mnt/dev/null"
            mount --bind /dev/urandom "$WORK/mnt/dev/urandom"
            mkdir -p "$WORK/mnt/etc/alternatives"
            mount --bind /etc/alternatives "$WORK/mnt/etc/alternatives"
            cleanup() {{
                umount "$WORK/mnt/etc/alternatives" 2>/dev/null || true
                umount "$WORK/mnt/dev/null" 2>/dev/null || true
                umount "$WORK/mnt/dev/urandom" 2>/dev/null || true
                umount "$WORK/mnt/usr/local" 2>/dev/null || true
                umount "$WORK/mnt/usr" 2>/dev/null || true
                umount "$WORK/mnt" 2>/dev/null || true
            }}
            trap cleanup EXIT
            chroot "$WORK/mnt" /sbin/ldconfig
        """) + textwrap.dedent(inner_body)
        return subprocess.run(
            ["unshare", "-Ur", "-m", "sh", "-c", ovl_script],
            capture_output=True, text=True,
        )

    def test_overlay_chroot_early_setup_absent_corrupt_and_upgrade_flows(self) -> None:
        if not unshare_overlay_available():
            self.skipTest("unshare overlayfs unavailable")

        # 1. Absent bundle on stock root: early-setup skips cleanly, keeps fallback, and compiles missing .so
        # 2. Corrupt bundle (missing VERSIONS / bad sha256): early-setup fails clearly and keeps fallback
        # 3. Valid patched bundle: early-setup upgrades stock, retires managed artifacts with backup, skips repeat
        work = self.tmp / "overlay-test"
        work.mkdir()
        bundle_src = self.tmp / "synth-ssc-bundle"
        bundle_src.mkdir()
        deb_lib = build_synth_deb(
            bundle_src, "libhexagonrpc0.4", "0.4.0-2+sm8450.6", self.arch,
            files={"/etc/gt2pro-synth-ssc/libhexagonrpc0.4": "patched\n"},
        )
        deb_hex = build_synth_deb(
            bundle_src, "hexagonrpcd", "0.4.0-2+sm8450.6", self.arch,
            depends="libhexagonrpc0.4 (>= 0.4.0)",
            files={"/etc/gt2pro-synth-ssc/hexagonrpcd": "patched\n"},
        )
        deb_iio = build_synth_deb(
            bundle_src, "iio-sensor-proxy", "3.9-1+sm8450.2", self.arch,
            files={"/etc/gt2pro-synth-ssc/iio-sensor-proxy": "patched\n"},
        )
        write_unmanifested_versions(
            bundle_src,
            [
                ("libhexagonrpc0.4", "0.4.0-2+sm8450.6", self.arch, deb_lib),
                ("hexagonrpcd", "0.4.0-2+sm8450.6", self.arch, deb_hex),
                ("iio-sensor-proxy", "3.9-1+sm8450.2", self.arch, deb_iio),
            ],
        )

        root = self._init_root("ovl-root")
        self._write_dpkg_status(root, {
            "hexagonrpcd": "0.4.0-2",
            "libhexagonrpc0.4": "0.4.0-2",
            "iio-sensor-proxy": "3.9-1",
        })
        sync_res = self._run_sync(root)
        self.assertEqual(sync_res.returncode, 0, sync_res.stderr)

        # Delete precompiled .so so early-setup must regenerate it when stock + absent bundle
        so_path = root / "usr/local/lib/gt2pro-sensor-proxy-fix.so"
        if so_path.exists():
            so_path.unlink()
        stamp_path = root / "usr/local/share/gt2pro/sensor-proxy-fix.so.sha256"
        if stamp_path.exists():
            stamp_path.unlink()

        ovl_res = self._run_overlay_chroot(root, work, f"""\
            # Case 1: Absent /opt/ssc-debs on stock root -> exit 0, fallback intact, .so rebuilt
            chroot "$WORK/mnt" /usr/local/sbin/gt2pro-early-setup
            grep -Fq 'SKIP: ssc-debs: bundle absent' "$ROOT/run/ssc-debs-dpkg.log"
            [ -f "$ROOT/etc/systemd/system/hexagonrpcd.service.d/override.conf" ]
            [ -f "$ROOT/etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf" ]
            [ -f "$ROOT/etc/udev/rules.d/81-gt2pro-iio-sensor-proxy.rules" ]
            [ -f "$ROOT/usr/local/lib/gt2pro-sensor-proxy-fix.so" ]
            [ -f "$ROOT/usr/local/lib/gt2pro-megapixels-quit-fix.so" ]

            # Case 2a: Corrupt /opt/ssc-debs (missing VERSIONS/SHA256SUMS) -> nonzero exit, fallback preserved
            mkdir -p "$ROOT/opt/ssc-debs"
            cp -a "{deb_hex}" "$ROOT/opt/ssc-debs/"
            set +e
            chroot "$WORK/mnt" /usr/local/sbin/gt2pro-early-setup 2>"$WORK/corrupt.err"
            rc_corrupt=$?
            set -e
            [ "$rc_corrupt" -ne 0 ]
            grep -Fq 'missing bundle version record' "$WORK/corrupt.err"
            [ -f "$ROOT/etc/systemd/system/hexagonrpcd.service.d/override.conf" ]
            [ -f "$ROOT/usr/local/lib/gt2pro-sensor-proxy-fix.so" ]

            # Case 2b: Corrupt /opt/ssc-debs (tampered .deb vs SHA256SUMS) -> nonzero exit, fallback preserved
            rm -rf "$ROOT/opt/ssc-debs"
            mkdir -p "$ROOT/opt/ssc-debs"
            cp -a "{bundle_src}"/. "$ROOT/opt/ssc-debs/"
            printf 'tampered' >> "$ROOT/opt/ssc-debs/{deb_iio.name}"
            set +e
            chroot "$WORK/mnt" /usr/local/sbin/gt2pro-early-setup 2>"$WORK/corrupt2.err"
            rc_corrupt2=$?
            set -e
            [ "$rc_corrupt2" -ne 0 ]
            grep -Fq 'SHA256SUMS check failed' "$WORK/corrupt2.err"
            [ -f "$ROOT/etc/systemd/system/hexagonrpcd.service.d/override.conf" ]
            [ -f "$ROOT/usr/local/lib/gt2pro-sensor-proxy-fix.so" ]

            # Case 3: Valid verified patched ssc-debs -> installs, retires managed fallback with backup
            rm -rf "$ROOT/opt/ssc-debs"
            mkdir -p "$ROOT/opt/ssc-debs"
            cp -a "{bundle_src}"/. "$ROOT/opt/ssc-debs/"
            chroot "$WORK/mnt" /usr/local/sbin/gt2pro-early-setup
            grep -Fq 'OK: ssc-debs: installed and verified (3 debs)' "$ROOT/run/ssc-debs-dpkg.log"
            [ ! -e "$ROOT/etc/systemd/system/hexagonrpcd.service.d/override.conf" ]
            [ ! -e "$ROOT/etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf" ]
            [ ! -e "$ROOT/etc/udev/rules.d/81-gt2pro-iio-sensor-proxy.rules" ]
            [ ! -e "$ROOT/usr/local/src/gt2pro-sensor-proxy-fix.c" ]
            [ ! -e "$ROOT/usr/local/lib/gt2pro-sensor-proxy-fix.so" ]
            [ -f "$ROOT/usr/local/lib/gt2pro-megapixels-quit-fix.so" ]

            # Case 4: Repeated boot setup -> skips idempotently, does not recreate sensor preload or extra backups
            chroot "$WORK/mnt" /usr/local/sbin/gt2pro-early-setup
            grep -Fq 'SKIP: ssc-debs: already installed (idempotent)' "$ROOT/run/ssc-debs-dpkg.log"
            [ ! -e "$ROOT/usr/local/lib/gt2pro-sensor-proxy-fix.so" ]
            bkp_n=$(find "$ROOT/var/backups/gt2pro-sensor-migration" -mindepth 1 -maxdepth 1 -type d | wc -l)
            [ "$bkp_n" -eq 1 ]
        """)
        self.assertEqual(ovl_res.returncode, 0, f"STDOUT:\n{ovl_res.stdout}\nSTDERR:\n{ovl_res.stderr}")

    def test_live_like_deploy_and_wifi_debs_early_setup_in_overlay_chroot(self) -> None:
        if not unshare_overlay_available():
            self.skipTest("unshare overlayfs unavailable")

        work = self.tmp / "live-like-ovl"
        work.mkdir()
        root = self._init_root("live-like-root")

        # Seed dpkg status: use live /var/lib/dpkg/status when /opt/wifi-debs exists and sensor pkgs are patched,
        # otherwise synthesize patched sensor + wifi packages.
        live_wifi = Path("/opt/wifi-debs")
        live_status = Path("/var/lib/dpkg/status")
        use_real_wifi = live_wifi.is_dir() and bool(list(live_wifi.glob("*.deb"))) and live_status.is_file()
        if use_real_wifi:
            (root / "var/lib/dpkg/status").write_text(
                live_status.read_text(encoding="utf-8", errors="ignore"),
                encoding="utf-8",
            )
            copy_tree_writable(live_wifi, root / "opt/wifi-debs")
            # Ensure patched sensor versions exist in status even if run on an older rootfs
            st_check = subprocess.run(
                ["dpkg-query", f"--admindir={root / 'var/lib/dpkg'}", "-W", "-f=${Version}", "hexagonrpcd"],
                capture_output=True, text=True,
            )
            if st_check.returncode != 0 or "+sm8450.6" not in st_check.stdout:
                use_real_wifi = False
        if not use_real_wifi:
            wifi_dir = root / "opt/wifi-debs"
            wifi_dir.mkdir(parents=True, exist_ok=True)
            build_synth_deb(wifi_dir, "iw", "6.17-1+b1", self.arch)
            build_synth_deb(wifi_dir, "rfkill", "2.42.4-1", self.arch)
            build_synth_deb(wifi_dir, "libdw1t64", "0.197-1", self.arch)
            self._write_dpkg_status(root, {
                "hexagonrpcd": "0.4.0-2+sm8450.6",
                "libhexagonrpc0.4": "0.4.0-2+sm8450.6",
                "iio-sensor-proxy": "3.9-1+sm8450.2",
                "iw": "6.17-1+b1",
                "rfkill": "2.42.4-1",
                "libdw1t64": "0.197-2",
            })

        # Seed pre-deploy live-like files: old rootfs-sync/early-setup, managed sensor preload, camera preloads, custom files
        (root / "usr/local/sbin/gt2pro-rootfs-sync").write_text("#!/bin/sh\n# old rootfs-sync\n", encoding="utf-8")
        (root / "usr/local/sbin/gt2pro-rootfs-sync").chmod(0o755)
        (root / "usr/local/sbin/gt2pro-early-setup").write_text("#!/bin/sh\n# old early-setup\n", encoding="utf-8")
        (root / "usr/local/sbin/gt2pro-early-setup").chmod(0o755)
        (root / "etc/systemd/system/hexagonrpcd.service.d").mkdir(parents=True, exist_ok=True)
        (root / "etc/systemd/system/iio-sensor-proxy.service.d").mkdir(parents=True, exist_ok=True)
        (root / "etc/systemd/system/hexagonrpcd.service.d/99-custom.conf").write_text("[Service]\nNice=-5\n", encoding="utf-8")
        (root / "etc/udev/rules.d/99-local.rules").write_text("# local rule\n", encoding="utf-8")
        shutil.copy2(self.src / "gt2pro-sensor-proxy-fix.c", root / "usr/local/src/gt2pro-sensor-proxy-fix.c")
        cc = shutil.which("gcc") or shutil.which("clang")
        if cc:
            subprocess.run(
                [cc, "-shared", "-fPIC", "-O2", str(root / "usr/local/src/gt2pro-sensor-proxy-fix.c"),
                 "-o", str(root / "usr/local/lib/gt2pro-sensor-proxy-fix.so"), "-ldl", "-lpthread"],
                check=True,
            )
            (root / "usr/local/lib/gt2pro-sensor-proxy-fix.so").chmod(0o755)
        for cam_name in self.CAMERA_PRELOADS:
            shutil.copy2(self.src / f"{cam_name}.c", root / "usr/local/src" / f"{cam_name}.c")
            (root / "usr/local/lib" / f"{cam_name}.so").write_bytes(b"\x7fELF-cam-preload")
        (root / "usr/local/bin/megapixels").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        (root / "usr/local/bin/megapixels").chmod(0o755)

        # Stage generated gt2pro-early-setup from committed gt2pro-rootfs-sync in an isolated staging root
        stage_root = self.tmp / "stage-gen"
        (stage_root / "etc/systemd/system").mkdir(parents=True)
        (stage_root / "etc/udev/rules.d").mkdir(parents=True)
        (stage_root / "etc/group").write_text("root:x:0:\n", encoding="utf-8")
        (stage_root / "etc/passwd").write_text("root:x:0:0:root:/root:/bin/sh\n", encoding="utf-8")
        gen_cmd = [str(ROOTFS_SYNC), "--root", str(stage_root), "--src", str(self.src)]
        if unshare_available():
            gen_cmd = ["unshare", "-Ur", *gen_cmd]
        subprocess.run(gen_cmd, check=True, capture_output=True, text=True)

        # Perform reversible deploy of targeted files only (without running live rootfs-sync or retiring sensor artifacts)
        deploy_bkp = root / "var/backups/gt2pro-rootfs-deploy/20261215T000000Z"
        deploy_bkp.mkdir(parents=True)
        for rel in ("usr/local/sbin/gt2pro-rootfs-sync", "usr/local/sbin/gt2pro-early-setup"):
            dst = root / rel
            bkp = deploy_bkp / rel
            bkp.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dst, bkp)
        bkp_sums = subprocess.check_output(
            ["sha256sum", "usr/local/sbin/gt2pro-rootfs-sync", "usr/local/sbin/gt2pro-early-setup"],
            cwd=deploy_bkp, text=True,
        )
        (deploy_bkp / "SHA256SUMS").write_text(bkp_sums, encoding="utf-8")
        subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=deploy_bkp, check=True, capture_output=True)

        shutil.copy2(self.src / "gt2pro-rootfs-sync", root / "usr/local/sbin/gt2pro-rootfs-sync")
        (root / "usr/local/sbin/gt2pro-rootfs-sync").chmod(0o755)
        shutil.copy2(HELPER, root / "usr/local/sbin/gt2pro-deb-bundle")
        (root / "usr/local/sbin/gt2pro-deb-bundle").chmod(0o755)
        shutil.copy2(stage_root / "usr/local/sbin/gt2pro-early-setup", root / "usr/local/sbin/gt2pro-early-setup")
        (root / "usr/local/sbin/gt2pro-early-setup").chmod(0o755)
        (root / "usr/local/share/gt2pro/bundles").mkdir(parents=True, exist_ok=True)
        for m in BUNDLES_DIR.glob("*.manifest"):
            shutil.copy2(m, root / "usr/local/share/gt2pro/bundles" / m.name)
            (root / "usr/local/share/gt2pro/bundles" / m.name).chmod(0o644)

        # Verify deployed hashes match repo source & generated early-setup, and sensor artifact is NOT retired during deploy
        self.assertEqual(sha256_file(root / "usr/local/sbin/gt2pro-rootfs-sync"), sha256_file(self.src / "gt2pro-rootfs-sync"))
        self.assertEqual(sha256_file(root / "usr/local/sbin/gt2pro-deb-bundle"), sha256_file(HELPER))
        self.assertEqual(
            sha256_file(root / "usr/local/sbin/gt2pro-early-setup"),
            sha256_file(stage_root / "usr/local/sbin/gt2pro-early-setup"),
        )
        self.assertTrue((root / "usr/local/src/gt2pro-sensor-proxy-fix.c").is_file())
        if cc:
            self.assertTrue((root / "usr/local/lib/gt2pro-sensor-proxy-fix.so").is_file())

        # Corrupt wifi-debs probe first -> explicit failure without touching sensor fallback or custom files
        first_deb = next((root / "opt/wifi-debs").glob("*.deb"))
        saved_deb_bytes = first_deb.read_bytes()
        first_deb.write_bytes(b"corrupt")
        ovl_bad = self._run_overlay_chroot(root, work / "bad", """\
            set +e
            chroot "$WORK/mnt" /usr/local/sbin/gt2pro-early-setup 2>"$WORK/wifi-bad.err"
            rc=$?
            set -e
            [ "$rc" -ne 0 ]
            grep -Fq 'bundle wifi-debs failed' "$WORK/wifi-bad.err"
        """)
        self.assertEqual(ovl_bad.returncode, 0, f"STDOUT:\n{ovl_bad.stdout}\nSTDERR:\n{ovl_bad.stderr}")
        first_deb.write_bytes(saved_deb_bytes)

        # Normal live-like early-setup + repeated sync/early-setup idempotence
        ovl_ok = self._run_overlay_chroot(root, work / "ok", f"""\
            chroot "$WORK/mnt" /usr/local/sbin/gt2pro-early-setup
            grep -Fq 'SKIP: wifi-debs: already installed (idempotent)' "$ROOT/run/wifi-debs-dpkg.log"
            grep -Fq 'SKIP: ssc-debs: bundle absent' "$ROOT/run/ssc-debs-dpkg.log"
            [ ! -e "$ROOT/usr/local/src/gt2pro-sensor-proxy-fix.c" ]
            [ ! -e "$ROOT/usr/local/lib/gt2pro-sensor-proxy-fix.so" ]
            [ -f "$ROOT/etc/systemd/system/hexagonrpcd.service.d/99-custom.conf" ]
            [ -f "$ROOT/etc/udev/rules.d/99-local.rules" ]
            [ -f "$ROOT/usr/local/lib/gt2pro-megapixels-quit-fix.so" ]
            [ -x "$ROOT/usr/local/bin/megapixels" ]
            bkp_dir=$(find "$ROOT/var/backups/gt2pro-sensor-migration" -mindepth 1 -maxdepth 1 -type d)
            [ "$(printf '%s\n' "$bkp_dir" | wc -l)" -eq 1 ]
            (cd "$bkp_dir" && sha256sum -c SHA256SUMS >/dev/null)

            "{ROOTFS_SYNC}" --root "$ROOT" --src "{self.src}"
            chroot "$WORK/mnt" /usr/local/sbin/gt2pro-early-setup
            grep -Fq 'SKIP: wifi-debs: already installed (idempotent)' "$ROOT/run/wifi-debs-dpkg.log"
            [ ! -e "$ROOT/usr/local/lib/gt2pro-sensor-proxy-fix.so" ]
            [ ! -e "$ROOT/etc/systemd/system/hexagonrpcd.service.d/override.conf" ]
            bkp_n=$(find "$ROOT/var/backups/gt2pro-sensor-migration" -mindepth 1 -maxdepth 1 -type d | wc -l)
            [ "$bkp_n" -eq 1 ]
        """)
        self.assertEqual(ovl_ok.returncode, 0, f"STDOUT:\n{ovl_ok.stdout}\nSTDERR:\n{ovl_ok.stderr}")


class CameraMigrationTests(unittest.TestCase):
    """Isolated tests for #116 version-gated camera wrapper, fallback preservation, and rollback."""

    CAMERA_PRELOADS = (
        "gt2pro-megapixels-quit-fix",
        "gt2pro-megapixels-stride-fix",
        "gt2pro-megapixels-mono-fix",
        "gt2pro-megapixels-flash-fix",
        "gt2pro-megapixels-dcp-fix",
    )

    LEGACY_WRAPPER_TEXT = textwrap.dedent("""\
        #!/bin/sh
        set -eu
        for fix in \\
        \t/usr/local/lib/gt2pro-megapixels-dcp-fix.so \\
        \t/usr/local/lib/gt2pro-megapixels-mono-fix.so \\
        \t/usr/local/lib/gt2pro-megapixels-stride-fix.so \\
        \t/usr/local/lib/gt2pro-megapixels-quit-fix.so \\
        \t/usr/local/lib/gt2pro-megapixels-flash-fix.so; do
        \tif [ -r "${fix}" ]; then
        \t\texport LD_PRELOAD="${fix}${LD_PRELOAD:+:${LD_PRELOAD}}"
        \tfi
        done

        mp_pid=""

        reset_led() {
        \tfor led_dir in /sys/class/leds/white:flash /sys/class/leds/amber:flash; do
        \t\tif [ -r "${led_dir}/brightness" ] && [ -w "${led_dir}/brightness" ]; then
        \t\t\tread -r bval < "${led_dir}/brightness" 2>/dev/null || bval="0"
        \t\t\tif [ "${bval}" != "0" ]; then
        \t\t\t\tprintf '0\\n' > "${led_dir}/brightness" 2>/dev/null || true
        \t\t\tfi
        \t\tfi
        \t\tif [ -r "${led_dir}/flash_strobe" ] && [ -w "${led_dir}/flash_strobe" ]; then
        \t\t\tread -r sval < "${led_dir}/flash_strobe" 2>/dev/null || sval="0"
        \t\t\tif [ "${sval}" = "1" ]; then
        \t\t\t\tprintf '0\\n' > "${led_dir}/flash_strobe" 2>/dev/null || true
        \t\t\tfi
        \t\tfi
        \tdone
        }

        on_sig() {
        \tif [ -n "${mp_pid}" ]; then
        \t\tkill -TERM "${mp_pid}" 2>/dev/null || true
        \tfi
        }

        trap on_sig INT TERM
        trap reset_led EXIT

        /usr/bin/megapixels "$@" &
        mp_pid=$!
        rc=0
        wait "${mp_pid}" || rc=$?
        exit "${rc}"
    """)

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="gt2pro-cam-mig-"))
        self.tmp.chmod(0o755)
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.src = REPO_ROOT / "Documentation/realme-gt2pro"
        self.arch = subprocess.check_output(
            ["dpkg", "--print-architecture"], text=True
        ).strip()

    def _prepare_wrapper_chroot(self, name: str) -> Path:
        root = self.tmp / name
        for sub in (
            "dev",
            "etc/megapixels/config",
            "etc/systemd/system",
            "etc/udev/rules.d",
            "opt",
            "run",
            "tmp",
            "usr/bin",
            "usr/lib",
            "usr/local/bin",
            "usr/local/lib",
            "usr/local/sbin",
            "usr/local/src",
            "usr/share/glib-2.0/schemas",
        ):
            d = root / sub
            d.mkdir(parents=True, exist_ok=True)
            chmod_tree_0755(d, root)
        init_synth_dpkg_root(root)
        (root / "etc/group").write_text("root:x:0:\n", encoding="utf-8")
        (root / "etc/passwd").write_text("root:x:0:0:root:/root:/bin/sh\n", encoding="utf-8")
        for link_name, target in (("bin", "usr/bin"), ("sbin", "usr/sbin"), ("lib", "usr/lib")):
            lp = root / link_name
            if not lp.exists():
                lp.symlink_to(target)

        copied_libs: set[str] = set()
        for bp in (
            "/bin/sh", "/usr/bin/awk", "/usr/bin/mawk", "/usr/bin/dpkg",
            "/usr/bin/dpkg-query", "/usr/bin/env", "/usr/bin/printf",
        ):
            copy_into_chroot(Path(bp), root, copied_libs)

        # Stub /usr/bin/megapixels to print LD_PRELOAD and arguments cleanly.
        stub = root / "usr/bin/megapixels"
        stub.write_text("#!/bin/sh\nprintf 'PRELOAD=%s\\nARGS=%s\\n' \"${LD_PRELOAD:-}\" \"$*\"\n", encoding="utf-8")
        stub.chmod(0o755)
        return root

    def _write_cam_status(self, root: Path, pkgs: list[tuple[str, str, str]]) -> None:
        stanzas = []
        for pkg, ver, status in pkgs:
            stanzas.append(
                f"Package: {pkg}\n"
                f"Status: {status}\n"
                f"Priority: optional\n"
                f"Section: misc\n"
                f"Maintainer: Synthetic Test <test@example.invalid>\n"
                f"Architecture: {self.arch}\n"
                f"Version: {ver}\n"
                f"Description: Synthetic camera test package\n"
            )
        (root / "var/lib/dpkg/status").write_text("\n".join(stanzas), encoding="utf-8")

    def _run_sync(self, root: Path) -> subprocess.CompletedProcess[str]:
        cmd = [str(ROOTFS_SYNC), "--root", str(root), "--src", str(self.src)]
        if unshare_available():
            cmd = ["unshare", "-Ur", *cmd]
        return subprocess.run(cmd, capture_output=True, text=True)

    def _run_wrapper(self, root: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                "unshare", "-Ur", "/usr/sbin/chroot", str(root),
                "/usr/bin/env", "-i",
                "PATH=/usr/local/bin:/usr/bin:/bin",
                "/usr/local/bin/megapixels", *args,
            ],
            capture_output=True, text=True,
        )

    def test_wrapper_version_gating_all_package_states(self) -> None:
        if not unshare_available():
            self.skipTest("unshare -Ur unavailable")

        root = self._prepare_wrapper_chroot("cam-wrapper-states")
        sync_res = self._run_sync(root)
        self.assertEqual(sync_res.returncode, 0, sync_res.stderr)

        # Ensure gt2pro-rootfs-sync generated the wrapper and compiled/staged fallback preloads.
        self.assertTrue((root / "usr/local/bin/megapixels").is_file())
        for name in self.CAMERA_PRELOADS:
            self.assertTrue((root / "usr/local/src" / f"{name}.c").is_file())
            if shutil.which("gcc") or shutil.which("clang") or shutil.which("aarch64-linux-gnu-gcc"):
                self.assertTrue((root / "usr/local/lib" / f"{name}.so").is_file())
            else:
                (root / "usr/local/lib" / f"{name}.so").write_bytes(b"\x7fELF-test")

        expected_preloads = ":".join([
            "/usr/local/lib/gt2pro-megapixels-flash-fix.so",
            "/usr/local/lib/gt2pro-megapixels-quit-fix.so",
            "/usr/local/lib/gt2pro-megapixels-stride-fix.so",
            "/usr/local/lib/gt2pro-megapixels-mono-fix.so",
            "/usr/local/lib/gt2pro-megapixels-dcp-fix.so",
        ])

        preload_cases = {
            "stock": [
                ("megapixels", "2.1.0-1", "install ok installed"),
                ("libmegapixels1", "0.2.3-1+b1", "install ok installed"),
                ("libdng1", "0.2.2-1", "install ok installed"),
            ],
            "mixed-stock-libmegapixels": [
                ("megapixels", "2.1.0-1+sm8450.3", "install ok installed"),
                ("libmegapixels1", "0.2.3-1+b1", "install ok installed"),
                ("libdng1", "0.2.2-1+sm8450.2", "install ok installed"),
            ],
            "mixed-older-sm8450-megapixels": [
                ("megapixels", "2.1.0-1+sm8450.2", "install ok installed"),
                ("libmegapixels1", "0.2.3-1+sm8450.1", "install ok installed"),
                ("libdng1", "0.2.2-1+sm8450.2", "install ok installed"),
            ],
            "mixed-older-sm8450-libdng": [
                ("megapixels", "2.1.0-1+sm8450.3", "install ok installed"),
                ("libmegapixels1", "0.2.3-1+sm8450.1", "install ok installed"),
                ("libdng1", "0.2.2-1+sm8450.1", "install ok installed"),
            ],
            "missing-libdng": [
                ("megapixels", "2.1.0-1+sm8450.3", "install ok installed"),
                ("libmegapixels1", "0.2.3-1+sm8450.1", "install ok installed"),
            ],
            "half-configured-megapixels": [
                ("megapixels", "2.1.0-1+sm8450.3", "install ok half-configured"),
                ("libmegapixels1", "0.2.3-1+sm8450.1", "install ok installed"),
                ("libdng1", "0.2.2-1+sm8450.2", "install ok installed"),
            ],
            "unknown-non-sm8450-plus": [
                ("megapixels", "2.1.0-1+unknown", "install ok installed"),
                ("libmegapixels1", "0.2.3-1+sm8450.1", "install ok installed"),
                ("libdng1", "0.2.2-1+sm8450.2", "install ok installed"),
            ],
            "unknown-distro-2.1.0-2": [
                ("megapixels", "2.1.0-2", "install ok installed"),
                ("libmegapixels1", "0.2.3-1+sm8450.1", "install ok installed"),
                ("libdng1", "0.2.2-1+sm8450.2", "install ok installed"),
            ],
            "empty-status": [],
        }

        for label, pkgs in preload_cases.items():
            with self.subTest(preload_case=label):
                self._write_cam_status(root, pkgs)
                res = self._run_wrapper(root, "--test-arg")
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertIn(f"PRELOAD={expected_preloads}\n", res.stdout)
                self.assertIn("ARGS=--test-arg\n", res.stdout)

        # Missing dpkg status file altogether -> must still retain preloads.
        (root / "var/lib/dpkg/status").unlink()
        res_nostat = self._run_wrapper(root, "--no-stat")
        self.assertEqual(res_nostat.returncode, 0, res_nostat.stderr)
        self.assertIn(f"PRELOAD={expected_preloads}\n", res_nostat.stdout)

        unpreloaded_cases = {
            "exact-patched": [
                ("megapixels", "2.1.0-1+sm8450.3", "install ok installed"),
                ("libmegapixels1", "0.2.3-1+sm8450.1", "install ok installed"),
                ("libdng1", "0.2.2-1+sm8450.2", "install ok installed"),
            ],
            "hold-patched": [
                ("megapixels", "2.1.0-1+sm8450.3", "hold ok installed"),
                ("libmegapixels1", "0.2.3-1+sm8450.1", "hold ok installed"),
                ("libdng1", "0.2.2-1+sm8450.2", "hold ok installed"),
            ],
            "newer-sm8450": [
                ("megapixels", "2.1.0-1+sm8450.4", "install ok installed"),
                ("libmegapixels1", "0.2.3-1+sm8450.2", "install ok installed"),
                ("libdng1", "0.2.2-1+sm8450.3", "install ok installed"),
            ],
        }

        for label, pkgs in unpreloaded_cases.items():
            with self.subTest(unpreloaded_case=label):
                self._write_cam_status(root, pkgs)
                res = self._run_wrapper(root, "--patched")
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertIn("PRELOAD=\n", res.stdout)
                self.assertIn("ARGS=--patched\n", res.stdout)

        # Repeated rootfs-sync on fully patched root preserves fallback .so and keeps wrapper unpreloaded.
        res_repeat = self._run_sync(root)
        self.assertEqual(res_repeat.returncode, 0, res_repeat.stderr)
        for name in self.CAMERA_PRELOADS:
            self.assertTrue((root / "usr/local/lib" / f"{name}.so").is_file())
        res_after_sync = self._run_wrapper(root, "--after-sync")
        self.assertEqual(res_after_sync.returncode, 0, res_after_sync.stderr)
        self.assertIn("PRELOAD=\n", res_after_sync.stdout)

    def test_rootfs_sync_upgrades_legacy_wrapper_and_preserves_custom_files(self) -> None:
        self.assertFalse((BUNDLES_DIR / "camera-debs.manifest").exists())

        # Case A: legacy unconditional wrapper (mb009 pre-migration sha256 3a00f614...) is upgraded cleanly.
        root_legacy = self._prepare_wrapper_chroot("legacy-upgrade")
        legacy_p = root_legacy / "usr/local/bin/megapixels"
        legacy_p.write_text(self.LEGACY_WRAPPER_TEXT, encoding="utf-8")
        legacy_p.chmod(0o755)
        self.assertEqual(
            sha256_file(legacy_p),
            "3a00f6143bf594eacd385fdd3f3996cdb8ec219eb7634a518fb94ced15cf6961",
        )
        self._write_cam_status(root_legacy, [
            ("megapixels", "2.1.0-1+sm8450.3", "install ok installed"),
            ("libmegapixels1", "0.2.3-1+sm8450.1", "install ok installed"),
            ("libdng1", "0.2.2-1+sm8450.2", "install ok installed"),
        ])
        res_upg = self._run_sync(root_legacy)
        self.assertEqual(res_upg.returncode, 0, res_upg.stderr)
        self.assertIn("# gt2pro-managed-camera-wrapper", legacy_p.read_text(encoding="utf-8"))
        self.assertTrue((root_legacy / "etc/megapixels/config/realme,gt2pro.conf").is_file())
        self.assertTrue((root_legacy / "etc/udev/rules.d/82-gt2pro-camera-flash.rules").is_file())

        # Case B: unknown custom wrapper, preload .c/.so, .dcp calibration, and custom rules are preserved.
        root_custom = self._prepare_wrapper_chroot("custom-preserve")
        self._write_cam_status(root_custom, [
            ("megapixels", "2.1.0-1+sm8450.3", "install ok installed"),
            ("libmegapixels1", "0.2.3-1+sm8450.1", "install ok installed"),
            ("libdng1", "0.2.2-1+sm8450.2", "install ok installed"),
        ])
        custom_files = {
            "usr/local/bin/megapixels": "#!/bin/sh\n# custom user wrapper\nexec /usr/bin/megapixels \"$@\"\n",
            "usr/local/src/gt2pro-megapixels-quit-fix.c": "/* custom quit fix */\nint custom_q(void) { return 1; }\n",
            "usr/local/lib/gt2pro-megapixels-flash-fix.so": "\x7fELF-custom-flash\n",
            "etc/megapixels/config/qcom,waipio-mtp,Rear.dcp": "CUSTOM-DCP\n",
            "etc/udev/rules.d/99-local.rules": "# custom udev\n",
        }
        for rel, content in custom_files.items():
            p = root_custom / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
        (root_custom / "usr/local/bin/megapixels").chmod(0o755)
        custom_link = root_custom / "usr/local/lib/gt2pro-megapixels-dcp-fix.so"
        custom_link.symlink_to("custom-dcp.so")

        res_cust = self._run_sync(root_custom)
        self.assertEqual(res_cust.returncode, 0, res_cust.stderr)
        for rel, content in custom_files.items():
            self.assertEqual((root_custom / rel).read_text(encoding="utf-8"), content)
        self.assertTrue(custom_link.is_symlink())
        self.assertEqual(os.readlink(custom_link), "custom-dcp.so")
        self.assertIn("preserving non-managed usr/local/bin/megapixels", res_cust.stdout)
        self.assertIn("preserving non-managed usr/local/src/gt2pro-megapixels-quit-fix.c", res_cust.stdout)
        self.assertIn("preserving non-managed usr/local/lib/gt2pro-megapixels-flash-fix.so", res_cust.stdout)

    def test_live_like_camera_upgrade_repeat_and_rollback_in_chroot(self) -> None:
        cam_dir = REPO_ROOT / "out/camera-debs"
        stock_debs = [
            Path("/var/cache/apt/archives/libdng1_0.2.2-1_arm64.deb"),
            Path("/var/cache/apt/archives/libmegapixels1_0.2.3-1+b1_arm64.deb"),
            Path("/var/cache/apt/archives/megapixels_2.1.0-1_arm64.deb"),
        ]
        if not cam_dir.is_dir() or not (cam_dir / "VERSIONS").is_file():
            self.skipTest(f"{cam_dir} or VERSIONS not populated")
        if not all(p.is_file() for p in stock_debs):
            self.skipTest("stock camera .debs absent in /var/cache/apt/archives")
        if not unshare_available():
            self.skipTest("unshare -Ur unavailable")

        # Seed isolated root with full live-like dpkg status (with camera packages reset to stock versions).
        status_path = Path("/var/lib/dpkg/status")
        if not status_path.is_file():
            self.skipTest("/var/lib/dpkg/status unavailable")
        stock_override = {
            "libdng1": "0.2.2-1",
            "libmegapixels1": "0.2.3-1+b1",
            "megapixels": "2.1.0-1",
        }
        stanzas_fixed = []
        for stanza in status_path.read_text(encoding="utf-8", errors="ignore").strip().split("\n\n"):
            lines = stanza.splitlines()
            pkg = st = None
            for l in lines:
                if l.startswith("Package: "):
                    pkg = l.split(": ", 1)[1].strip()
                elif l.startswith("Status: "):
                    st = l.split(": ", 1)[1].strip()
            if not pkg or st != "install ok installed":
                continue
            if pkg in stock_override:
                lines = [
                    f"Version: {stock_override[pkg]}" if l.startswith("Version: ") else l
                    for l in lines
                ]
            stanzas_fixed.append("\n".join(lines))

        helper_suite = RealBundleIsolatedChrootTests()
        with tempfile.TemporaryDirectory(prefix="gt2pro-cam-live-", dir="/tmp") as td:
            td_path = Path(td)
            td_path.chmod(0o755)
            root = helper_suite._prepare_chroot_skeleton(td_path, stanzas_fixed)
            for sub in (
                "etc/megapixels/config", "etc/systemd/system", "etc/udev/rules.d",
                "usr/local/src", "usr/share/glib-2.0/schemas", "var/backups",
            ):
                d = root / sub
                d.mkdir(parents=True, exist_ok=True)
                chmod_tree_0755(d, root)
            (root / "etc/group").write_text("root:x:0:\ndaemon:x:1:\ndialout:x:20:\nvideo:x:44:\nnogroup:x:65534:\n", encoding="utf-8")

            # Seed custom calibration, udev rule, legacy wrapper, and fallback .so files.
            (root / "etc/megapixels/config/qcom,waipio-mtp,Rear.dcp").write_text("CUSTOM-DCP\n", encoding="utf-8")
            (root / "etc/udev/rules.d/99-local.rules").write_text("# custom rule\n", encoding="utf-8")
            (root / "usr/local/bin/megapixels").write_text(self.LEGACY_WRAPPER_TEXT, encoding="utf-8")
            (root / "usr/local/bin/megapixels").chmod(0o755)
            for name in self.CAMERA_PRELOADS:
                shutil.copy2(self.src / f"{name}.c", root / "usr/local/src" / f"{name}.c")
                src_so = Path("/usr/local/lib") / f"{name}.so"
                if src_so.is_file():
                    shutil.copy2(src_so, root / "usr/local/lib" / f"{name}.so")
                else:
                    (root / "usr/local/lib" / f"{name}.so").write_bytes(b"\x7fELF-fallback")

            # Pre-seed placeholder /usr/bin/megapixels so stock-state bind mount succeeds.
            (root / "usr/bin/megapixels").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            (root / "usr/bin/megapixels").chmod(0o755)

            # Generate the updated wrapper from committed gt2pro-rootfs-sync in an isolated stage dir.
            stage_gen = td_path / "stage-cam-wrapper"
            (stage_gen / "etc/systemd/system").mkdir(parents=True)
            (stage_gen / "etc/udev/rules.d").mkdir(parents=True)
            (stage_gen / "etc/group").write_text("root:x:0:\n", encoding="utf-8")
            (stage_gen / "etc/passwd").write_text("root:x:0:0:root:/root:/bin/sh\n", encoding="utf-8")
            gen_res = self._run_sync(stage_gen)
            self.assertEqual(gen_res.returncode, 0, gen_res.stderr)

            # Stage backup of stock debs + pre-deploy wrapper.
            stub_file = td_path / "megapixels.stub"
            stub_file.write_text("#!/bin/sh\nprintf 'EXEC_PRELOAD=%s\\n' \"${LD_PRELOAD:-}\"\n", encoding="utf-8")
            stub_file.chmod(0o755)

            cam_versions = read_bundle_versions(cam_dir)
            patched_debs = [
                cam_dir / cam_versions["libdng1"][1],
                cam_dir / cam_versions["libmegapixels1"][1],
                cam_dir / cam_versions["megapixels"][1],
            ]
            (root / "run/stage").mkdir(parents=True, exist_ok=True)
            (root / "run/bkp").mkdir(parents=True, exist_ok=True)
            for pdeb in patched_debs:
                shutil.copy2(pdeb, root / "run/stage" / pdeb.name)
            for sdeb in stock_debs:
                shutil.copy2(sdeb, root / "run/bkp" / sdeb.name)
            shutil.copy2(root / "usr/local/bin/megapixels", root / "run/bkp/megapixels.wrapper.orig")

            inner = textwrap.dedent(f"""\
                set -eu
                export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${{PATH:-}}"
                TD="{td_path}"
                ln -s usr/bin "$TD/root/bin"
                ln -s usr/sbin "$TD/root/sbin"
                ln -s usr/lib "$TD/root/lib"
                touch "$TD/root/dev/null" "$TD/root/dev/urandom"
                mount --bind /dev/null "$TD/root/dev/null"
                mount --bind /dev/urandom "$TD/root/dev/urandom"
                cleanup() {{
                    umount "$TD/root/usr/bin/megapixels" 2>/dev/null || true
                    umount "$TD/root/dev/null" 2>/dev/null || true
                    umount "$TD/root/dev/urandom" 2>/dev/null || true
                }}
                trap cleanup EXIT
                chroot "$TD/root" /sbin/ldconfig

                # 1. Deploy new version-gated wrapper on stock packages -> must still load all 5 preloads.
                cp "{stage_gen / 'usr/local/bin/megapixels'}" "$TD/root/usr/local/bin/megapixels"
                chmod 0755 "$TD/root/usr/local/bin/megapixels"
                mount --bind "{stub_file}" "$TD/root/usr/bin/megapixels"
                out_stock=$(chroot "$TD/root" /usr/bin/env -i PATH=/usr/local/bin:/usr/bin:/bin /usr/local/bin/megapixels)
                umount "$TD/root/usr/bin/megapixels"
                echo "$out_stock" | grep -Fq "gt2pro-megapixels-flash-fix.so"
                echo "$out_stock" | grep -Fq "gt2pro-megapixels-dcp-fix.so"

                # 2. Install ONLY the three patched camera packages cleanly.
                DEBIAN_FRONTEND=noninteractive chroot "$TD/root" dpkg -i -G --force-confold \
                    "/run/stage/{patched_debs[0].name}" "/run/stage/{patched_debs[1].name}" "/run/stage/{patched_debs[2].name}"
                chroot "$TD/root" dpkg -V megapixels libmegapixels1 libdng1
                chroot "$TD/root" dpkg-query -W -f='${{Package}}\\t${{Version}}\\t${{Status}}\\n' \
                    libdng1 libmegapixels1 megapixels

                # Verify wrapper drops LD_PRELOAD when patched (via bind-mounted stub without altering installed files).
                mount --bind "{stub_file}" "$TD/root/usr/bin/megapixels"
                out_patched=$(chroot "$TD/root" /usr/bin/env -i PATH=/usr/local/bin:/usr/bin:/bin /usr/local/bin/megapixels)
                umount "$TD/root/usr/bin/megapixels"
                [ "$out_patched" = "EXEC_PRELOAD=" ]

                # 3. Downgrade guard: dpkg -i -G with stock debs must refuse downgrade and keep patched versions.
                chroot "$TD/root" dpkg -i -G --force-confold \
                    "/run/bkp/{stock_debs[0].name}" "/run/bkp/{stock_debs[1].name}" "/run/bkp/{stock_debs[2].name}"
                chroot "$TD/root" dpkg-query -W -f='${{Package}}\\t${{Version}}\\n' megapixels | grep -Fxq 'megapixels	{cam_versions["megapixels"][0]}'

                # 4. Fallback .so and custom files must still exist, and camera-debs verify passes.
                [ -f "$TD/root/usr/local/lib/gt2pro-megapixels-quit-fix.so" ]
                [ -f "$TD/root/usr/local/lib/gt2pro-megapixels-flash-fix.so" ]
                grep -Fxq "CUSTOM-DCP" "$TD/root/etc/megapixels/config/qcom,waipio-mtp,Rear.dcp"
                grep -Fxq "# custom rule" "$TD/root/etc/udev/rules.d/99-local.rules"
                "{HELPER}" verify --name camera-debs --src "{cam_dir}" --require-versions \
                    --check megapixels --check imagemagick --check libimage-exiftool-perl

                # 5. Rollback to stock debs (explicit downgrade) -> wrapper automatically re-enables all 5 preloads!
                DEBIAN_FRONTEND=noninteractive chroot "$TD/root" dpkg -i --force-confold \
                    "/run/bkp/{stock_debs[0].name}" "/run/bkp/{stock_debs[1].name}" "/run/bkp/{stock_debs[2].name}"
                chroot "$TD/root" dpkg -V megapixels libmegapixels1 libdng1
                chroot "$TD/root" dpkg-query -W -f='${{Package}}\\t${{Version}}\\t${{Status}}\\n' \
                    libdng1 libmegapixels1 megapixels
                mount --bind "{stub_file}" "$TD/root/usr/bin/megapixels"
                out_rollback=$(chroot "$TD/root" /usr/bin/env -i PATH=/usr/local/bin:/usr/bin:/bin /usr/local/bin/megapixels)
                umount "$TD/root/usr/bin/megapixels"
                echo "$out_rollback" | grep -Fq "gt2pro-megapixels-flash-fix.so"
                echo "$out_rollback" | grep -Fq "gt2pro-megapixels-dcp-fix.so"

                # 6. Original legacy wrapper restore also works cleanly.
                cp "$TD/root/run/bkp/megapixels.wrapper.orig" "$TD/root/usr/local/bin/megapixels"
                chmod 0755 "$TD/root/usr/local/bin/megapixels"
                mount --bind "{stub_file}" "$TD/root/usr/bin/megapixels"
                out_orig=$(chroot "$TD/root" /usr/bin/env -i PATH=/usr/local/bin:/usr/bin:/bin /usr/local/bin/megapixels)
                umount "$TD/root/usr/bin/megapixels"
                echo "$out_orig" | grep -Fq "gt2pro-megapixels-quit-fix.so"
            """)
            res = subprocess.run(["unshare", "-Ur", "-m", "sh", "-c", inner], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
            for pkg in ("libdng1", "libmegapixels1", "megapixels"):
                self.assertIn(f"{pkg}\t{cam_versions[pkg][0]}\tinstall ok installed", res.stdout)
            self.assertIn("libdng1\t0.2.2-1\tinstall ok installed", res.stdout)
            self.assertIn("libmegapixels1\t0.2.3-1+b1\tinstall ok installed", res.stdout)
            self.assertIn("megapixels\t2.1.0-1\tinstall ok installed", res.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)

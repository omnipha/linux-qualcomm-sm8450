#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Regression tests for Documentation/realme-gt2pro/gt2pro-sensors-init."""

import json
import os
import pwd
import grp
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "Documentation" / "realme-gt2pro" / "gt2pro-sensors-init"


class SensorsInitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gt2pro-sensors-init-test."))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def _run_init(self, sensors_dir: Path, extra_env=None):
        env = os.environ.copy()
        env["SENSORS_DIR"] = str(sensors_dir)
        if extra_env:
            env.update(extra_env)
        res = subprocess.run([str(SCRIPT)], env=env, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"stderr={res.stderr}\nstdout={res.stdout}")
        return res

    def test_nested_registry_depth_placement_and_permissions(self):
        sensors_dir = self.tmp / "sensors"
        reg_root = sensors_dir / "sensors" / "registry"
        reg_dir = reg_root / "registry"
        cfg_dir = sensors_dir / "sensors" / "config"
        reg_dir.mkdir(parents=True)
        cfg_dir.mkdir(parents=True)

        (reg_root / "sns_reg_version").write_text("version=1\n", encoding="utf-8")
        (reg_dir / "bmi26x_0_platform.config").write_text("{}\n", encoding="utf-8")
        (sensors_dir / "sensors" / "sns_reg.conf").write_text("file=output=/mnt/vendor/persist/sensors/registry/registry\n", encoding="utf-8")
        (cfg_dir / "waipio_qrd_bmi26x.json").write_text(
            '{\n  "bmi26x_0_platform": {\n    ".placement": {\n      "0": { "type": "flt", "ver": "0", "data": "0.0" },\n      "4": { "type": "flt", "ver": "0", "data": "0.0" },\n      "8": { "type": "flt", "ver": "0", "data": "0.0" }\n    }\n  }\n}\n',
            encoding="utf-8",
        )

        cur_user = pwd.getpwuid(os.getuid()).pw_name
        cur_group = grp.getgrgid(os.getgid()).gr_name
        # Non-root cannot chown to root:fastrpc; test ownership block in userns if available,
        # and always verify non-root mode/layout/placement behavior.
        if os.getuid() == 0:
            self._run_init(sensors_dir)
        elif shutil.which("unshare") and subprocess.run(
            ["unshare", "-U", "-r", "true"], capture_output=True
        ).returncode == 0:
            env = os.environ.copy()
            env["SENSORS_DIR"] = str(sensors_dir)
            env["FASTRPC_USER"] = "root"
            env["FASTRPC_GROUP"] = "root"
            res = subprocess.run(
                ["unshare", "-U", "-r", str(SCRIPT)],
                env=env, capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
        else:
            self._run_init(sensors_dir, {"FASTRPC_USER": cur_user, "FASTRPC_GROUP": cur_group})

        self.assertTrue((reg_root / "sns_reg_version").is_file())
        self.assertTrue((reg_dir / "sns_reg_version").is_symlink())
        self.assertEqual(os.readlink(reg_dir / "sns_reg_version"), "../sns_reg_version")

        placement = json.loads((reg_dir / "bmi26x_0_platform.placement").read_text(encoding="utf-8"))
        self.assertEqual(placement["bmi26x_0_platform.placement"]["0"]["data"], "1")
        self.assertEqual(placement["bmi26x_0_platform.placement"]["4"]["data"], "1")
        self.assertEqual(placement["bmi26x_0_platform.placement"]["8"]["data"], "1")

        cfg_text = (cfg_dir / "waipio_qrd_bmi26x.json").read_text(encoding="utf-8")
        self.assertIn('"1.0"', cfg_text)

        self.assertEqual(stat.S_IMODE(reg_root.stat().st_mode), 0o755)
        self.assertEqual(stat.S_IMODE(reg_dir.stat().st_mode), 0o755)
        self.assertEqual(stat.S_IMODE((reg_root / "sns_reg_version").stat().st_mode), 0o644)

    def test_nonroot_and_fallback_group_modes(self):
        sensors_dir = self.tmp / "sensors_nonroot"
        reg_root = sensors_dir / "sensors" / "registry"
        reg_dir = reg_root / "registry"
        reg_dir.mkdir(parents=True)
        (reg_dir / "bmi26x_0_platform.config").write_text("{}\n", encoding="utf-8")
        self._run_init(sensors_dir, {"FASTRPC_USER": "nonexistent_fastrpc_test_user", "FASTRPC_GROUP": "nonexistent_fastrpc_test_group"})
        self.assertTrue((sensors_dir / "socinfo" / "hw_platform").is_file())
        self.assertEqual(stat.S_IMODE(reg_root.stat().st_mode), 0o755)
        self.assertEqual(stat.S_IMODE(reg_dir.stat().st_mode), 0o755)

        if shutil.which("unshare") and subprocess.run(
            ["unshare", "-U", "-r", "true"], capture_output=True
        ).returncode == 0:
            env = os.environ.copy()
            env["SENSORS_DIR"] = str(sensors_dir)
            env["FASTRPC_USER"] = "nonexistent_fastrpc_test_user"
            env["FASTRPC_GROUP"] = "root"
            res = subprocess.run(
                ["unshare", "-U", "-r", str(SCRIPT)],
                env=env, capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(stat.S_IMODE(reg_root.stat().st_mode), 0o775)
            self.assertEqual(stat.S_IMODE((reg_dir / "bmi26x_0_platform.config").stat().st_mode), 0o664)
            self.assertEqual(stat.S_IMODE((sensors_dir / "socinfo" / "hw_platform").stat().st_mode), 0o644)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Minimal userspace biometric HAL skeleton for Goodix optical G7 via QSEECOM.

Wires together the verified Linux/SM8450 primitives for the ``goodixfp`` QSEE TA
(Oplus ``G_OPTICAL_G7`` / ``delmar_oppo_standard``):
  - ``/dev/goodix_fp`` power, reset, IRQ, and netlink protocol 25 events
  - QSEECOM TA load (``/dev/teepriv0``) and client session (``/dev/tee0``)
  - ``tools/qseecom_fs_listener.py`` FS (``0xa``) + GPFS (``0x7000``) storage daemon
  - ``1002`` (``GF_TARGET_SENSOR``) pre_detect/detect/init/wakeup/capture/irq/read/sleep
  - ``1001`` (``GF_TARGET_ALGO``) init/update_sensor_ids/authenticate/destroy_auth_cmd
  - ``1000`` (``GF_TARGET_BIO``) set_active_group/enumerate/screen_state/authenticate/cancel
  - ``tools/s6e3hc3_hbm.py`` S6E3HC3 HBM illumination pulse during optical capture

Enrollment and template creation/persistence are intentionally unimplemented and
exposed as honest stubs raising ``NotImplementedError``.
"""

from __future__ import annotations

import argparse
import ctypes
from dataclasses import dataclass
import fcntl
import mmap
import os
import select
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from goodix_g7_identify import (  # noqa: E402
    CMD_FPCORE_GEN_CHALLENGE,
    CMD_SENSOR_DETECT,
    CMD_SENSOR_GET_IRQ_TYPE,
    CMD_SENSOR_INIT,
    CMD_SENSOR_PRE_DETECT,
    CMD_SENSOR_SLEEP,
    CMD_SENSOR_WAKEUP,
    GF_IOC_DISABLE_IRQ,
    GF_IOC_DISABLE_POWER,
    GF_IOC_ENABLE_IRQ,
    GF_IOC_ENABLE_POWER,
    GF_IOC_INIT,
    GF_IOC_RESET,
    GF_NETLINK_PROTO,
    TARGET_FPCORE,
    TARGET_SENSOR,
    TEE_ATTR_MEMREF_INOUT,
    TEE_ATTR_MEMREF_INPUT,
    TEE_ATTR_MEMREF_OUTPUT,
    TEE_ATTR_VALUE_INPUT,
    TEE_IOC_CLOSE_SESSION,
    TEE_IOC_INVOKE,
    read_firmware_name,
    tee_open_session,
    tee_shm_alloc,
)
from s6e3hc3_hbm import HbmController  # noqa: E402

# Module target IDs (gf_modules_cmd_entry_point.target)
TARGET_ALGO = 1001
TARGET_PT = 1003

# Sensor commands (TARGET_SENSOR = 1002) beyond identify defaults
CMD_SENSOR_CAPTURE_IMG = 3
CMD_SENSOR_READ_IMAGE = 101

# Bio/FPCore commands (TARGET_FPCORE = 1000, gf_fpcore_cmd_entry: 0..18)
CMD_FPCORE_SET_ACTIVE_GROUP = 0
CMD_FPCORE_AUTHENTICATE = 1
CMD_FPCORE_PRE_ENROLL = 2
CMD_FPCORE_ENROLL = 3
CMD_FPCORE_POST_ENROLL = 4
CMD_FPCORE_GET_AUTHENTICATOR_ID = 5
CMD_FPCORE_REMOVE = 6
CMD_FPCORE_ENUMERATE = 7
CMD_FPCORE_CANCEL = 8
CMD_FPCORE_SAVE_TEMPLATES = 9
CMD_FPCORE_SET_HMAC_KEY = 10
CMD_FPCORE_SCREEN_STATE = 11
CMD_FPCORE_POST_AUTHENTICATE = 12
CMD_FPCORE_INIT_FINISHED = 13
# 14 is CMD_FPCORE_GEN_CHALLENGE imported from goodix_g7_identify
CMD_FPCORE_REVOKE_CHALLENGE = 15
CMD_FPCORE_INVALIDATE_AUTH_ID = 16
CMD_FPCORE_AUTHENTICATE_END = 17
CMD_FPCORE_RESET_LOCKOUT = 18

# Algorithm commands (TARGET_ALGO = 1001, gf_algo_cmd_entry)
CMD_ALGO_INIT = 0
CMD_ALGO_ENROLL = 1
CMD_ALGO_AUTHENTICATE = 2
CMD_ALGO_UPDATE_SENSOR_IDS = 101
CMD_ALGO_DESTROY_AUTH_CMD = 105
CMD_ALGO_GET_VERSION_OPPO = 203

# Verified buffer sizes from goodixfp.elf / libgf_hal_G7.so
PAY_HEADER_SIZE = 48
MAX_FINGERS = 10
GF_SHM_POOL_SIZE = 512 * 1024

# Subset of TA gf_strerror() codes relevant to bio/sensor/algo paths
GF_ERRORS: dict[int, str] = {
    0: "GF_SUCCESS",
    1000: "GF_ERROR_BASE",
    1001: "GF_ERROR_OUT_OF_MEMORY",
    1002: "GF_ERROR_OPEN_TA_FAILED",
    1003: "GF_ERROR_MODULE_NOT_INITED",
    1004: "GF_ERROR_BAD_PARAMS",
    1005: "GF_ERROR_NO_SPACE",
    1006: "GF_ERROR_MEMORY_COPY_FAILED",
    1007: "GF_ERROR_REACH_FINGERS_UPLIMIT",
    1008: "GF_ERROR_NOT_MATCH",
    1009: "GF_ERROR_CANCELED",
    1010: "GF_ERROR_TIMEOUT",
    1011: "GF_ERROR_PREPROCESS_FAILED",
    1012: "GF_ERROR_GENERIC",
    1013: "GF_ERROR_ACQUIRED_PARTIAL",
    1020: "GF_ERROR_HAL_TIMER_FUNC",
    1024: "GF_ERROR_INVALID_DATA",
    1041: "GF_ERROR_TEST_SENSOR_FAILED",
    1044: "GF_ERROR_MAX_NUM",
    1049: "GF_ERROR_FINGER_NOT_EXIST",
    1054: "GF_ERROR_INVALID_FINGER_PRESS",
    1072: "GF_ERROR_UNKNOWN_CMD",
    1073: "GF_ERROR_TEST_SPI_TRANSFER_TIMEOUT",
    1084: "GF_ERROR_FILE_DELETE_FAILED",
    1090: "GF_ERROR_NO_GROUP_ID",
    1091: "GF_ERROR_UNKNOWN_TEST_TOKEN",
    1096: "GF_ERROR_TOO_FAST",
    1143: "GF_ERROR_UI_READY_TIMEOUT",
    1171: "GF_ERROR_TEMPORARY_LOCKOUT",
    1172: "GF_ERROR_PERMANENT_LOCKOUT",
    0xDEADBEEF: "UNTOUCHED_SENTINEL",
}


def gf_strerror(err: int) -> str:
    """Return symbolic Goodix TA errno name if known."""
    return GF_ERRORS.get(err, f"GF_ERROR_{err}")


@dataclass
class TaResult:
    """Decoded response from one QSEECOM gf_modules_cmd_entry_point call."""

    target: int
    cmd_id: int
    tee_ret: int
    tee_orig: int
    reset_flag: int
    out_target: int
    out_cmd: int
    errno: int
    raw: bytes

    @property
    def ok(self) -> bool:
        return self.tee_ret == 0 and self.errno == 0

    @property
    def err_name(self) -> str:
        return gf_strerror(self.errno)

    def format(self, label: str) -> str:
        return (
            f"{label} ({self.target},{self.cmd_id} len={len(self.raw)}): "
            f"ret={self.tee_ret:#x} orig={self.tee_orig:#x} reset={self.reset_flag} "
            f"out=({self.out_target},{self.out_cmd}) errno={self.errno} ({self.err_name})"
        )


@dataclass
class CaptureResult:
    """Outcome of a single sensor capture sequence."""

    capture_res: TaResult
    irq_res: TaResult
    read_res: TaResult
    update_ids_res: TaResult | None
    netlink_rx: list[str]
    irq_type: int
    hbm_rc: int | None


@dataclass
class AuthResult:
    """Outcome of a single read-only authenticate probe."""

    screen_res: TaResult
    auth_start_res: TaResult
    capture: CaptureResult | None
    algo_auth_res: TaResult | None
    finger_id: int | None
    hat_bytes: bytes | None
    destroy_res: TaResult | None
    cancel_res: TaResult | None
    auth_end_res: TaResult | None


class GoodixG7Hal:
    """Minimal userspace HAL skeleton driving goodixfp via /dev/goodix_fp and TEE."""

    def __init__(
        self,
        listener_root: str = "/var/lib/goodixfp",
        verbose_listener: bool = False,
        start_listener: bool = True,
    ) -> None:
        self.listener_root = listener_root
        self.verbose_listener = verbose_listener
        self.start_listener = start_listener

        self._tmp_dir: tempfile.TemporaryDirectory[str] | None = None
        self._listener_proc: subprocess.Popen[str] | None = None
        self._listener_log_fh = None
        self._listener_log_path: str | None = None

        self._nl: socket.socket | None = None
        self._fp_fd: int | None = None
        self._priv_fd: int | None = None
        self._tee_fd: int | None = None
        self._p_sess: int | None = None
        self._c_sess: int | None = None
        self._shm_handles: list[tuple[int, mmap.mmap]] = []
        self._req_id = 0
        self._rsp_id = 0
        self._pay_id = 0
        self._req_mm: mmap.mmap | None = None
        self._rsp_mm: mmap.mmap | None = None
        self._pay_mm: mmap.mmap | None = None
        self._hbm_ctrl: HbmController | None = None
        self.hw_proto: int | None = None
        self.init_netlink_rx: list[str] = []

    def __enter__(self) -> "GoodixG7Hal":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def open(self) -> None:
        """Start listener, power/reset sensor hardware, and open TEE TA sessions."""
        self._tmp_dir = tempfile.TemporaryDirectory(prefix="goodix_g7_hal_")
        try:
            if self.start_listener:
                self._start_listener()
            self._open_sensor_hw()
            self._open_ta_session()
            self._hbm_ctrl = HbmController()
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        """Tear down TEE sessions, sensor power/IRQ, SHM maps, and listener."""
        if self._tee_fd is not None and self._c_sess is not None:
            try:
                fcntl.ioctl(self._tee_fd, TEE_IOC_CLOSE_SESSION, struct.pack("<I", self._c_sess))
            except OSError:
                pass
            self._c_sess = None

        if self._priv_fd is not None and self._p_sess is not None:
            try:
                fcntl.ioctl(self._priv_fd, TEE_IOC_CLOSE_SESSION, struct.pack("<I", self._p_sess))
            except OSError:
                pass
            self._p_sess = None

        for shm_fd, mm in reversed(self._shm_handles):
            try:
                mm.close()
            except Exception:
                pass
            try:
                os.close(shm_fd)
            except OSError:
                pass
        self._shm_handles.clear()

        for attr in ("_tee_fd", "_priv_fd"):
            fd = getattr(self, attr)
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
                setattr(self, attr, None)

        if self._fp_fd is not None:
            for cmd in (GF_IOC_DISABLE_IRQ, GF_IOC_DISABLE_POWER):
                try:
                    fcntl.ioctl(self._fp_fd, cmd)
                except OSError:
                    pass
            try:
                os.close(self._fp_fd)
            except OSError:
                pass
            self._fp_fd = None

        if self._nl is not None:
            try:
                self._nl.close()
            except OSError:
                pass
            self._nl = None

        self._stop_listener()
        if self._tmp_dir is not None:
            self._tmp_dir.cleanup()
            self._tmp_dir = None

    def read_listener_log(self) -> str:
        """Return captured qseecom_fs_listener output if available."""
        if not self._listener_log_path or not os.path.exists(self._listener_log_path):
            return ""
        if self._listener_log_fh is not None:
            self._listener_log_fh.flush()
        with open(self._listener_log_path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()

    def _start_listener(self) -> None:
        assert self._tmp_dir is not None
        ready_file = os.path.join(self._tmp_dir.name, "listener.ready")
        log_path = os.path.join(self._tmp_dir.name, "listener.log")
        self._listener_log_path = log_path
        listener_script = os.path.join(SCRIPT_DIR, "qseecom_fs_listener.py")
        cmd = [
            sys.executable,
            listener_script,
            "--root",
            self.listener_root,
            "--ready-file",
            ready_file,
        ]
        if self.verbose_listener:
            cmd.append("-v")
        self._listener_log_fh = open(log_path, "w", encoding="utf-8")
        self._listener_proc = subprocess.Popen(
            cmd,
            stdout=self._listener_log_fh,
            stderr=subprocess.STDOUT,
            text=True,
        )
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if os.path.exists(ready_file):
                return
            if self._listener_proc.poll() is not None:
                log_txt = self.read_listener_log().strip()
                raise RuntimeError(
                    f"qseecom_fs_listener exited rc={self._listener_proc.returncode}: {log_txt}"
                )
            time.sleep(0.05)
        raise TimeoutError("qseecom_fs_listener ready_file timeout")

    def _stop_listener(self) -> None:
        proc = self._listener_proc
        if proc is not None:
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
                try:
                    proc.wait(timeout=5.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2.0)
            self._listener_proc = None
        if self._listener_log_fh is not None:
            self._listener_log_fh.close()
            self._listener_log_fh = None

    def _open_sensor_hw(self) -> None:
        nl = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, GF_NETLINK_PROTO)
        nl.bind((os.getpid(), 0))
        nl.sendto(struct.pack("<IHHII", 16, 0, 0, 0, os.getpid()), (0, 0))
        self._nl = nl

        fp_fd = os.open("/dev/goodix_fp", os.O_RDWR)
        self._fp_fd = fp_fd
        fcntl.ioctl(fp_fd, GF_IOC_ENABLE_POWER)
        proto_buf = bytearray(1)
        fcntl.ioctl(fp_fd, GF_IOC_INIT, proto_buf)
        fcntl.ioctl(fp_fd, GF_IOC_ENABLE_IRQ)
        fcntl.ioctl(fp_fd, GF_IOC_RESET)
        self.hw_proto = proto_buf[0]
        self.init_netlink_rx = self.drain_netlink(wait_s=0.3)

    def _open_ta_session(self) -> None:
        fw_name = read_firmware_name()
        app_bytes = fw_name.encode("ascii") + b"\x00"

        priv_fd = os.open("/dev/teepriv0", os.O_RDWR)
        self._priv_fd = priv_fd
        p_fd, p_id, p_mm = tee_shm_alloc(priv_fd, 4096)
        self._shm_handles.append((p_fd, p_mm))
        p_mm[: len(app_bytes)] = app_bytes
        p_sess, p_ret, p_orig = tee_open_session(priv_fd, p_id, app_bytes)
        if p_ret != 0:
            raise RuntimeError(f"TA load '{fw_name}' failed: ret={p_ret:#x} orig={p_orig:#x}")
        self._p_sess = p_sess

        tee_fd = os.open("/dev/tee0", os.O_RDWR)
        self._tee_fd = tee_fd
        c_fd, c_id, c_mm = tee_shm_alloc(tee_fd, 4096)
        self._shm_handles.append((c_fd, c_mm))
        c_mm[: len(app_bytes)] = app_bytes
        c_sess, c_ret, c_orig = tee_open_session(tee_fd, c_id, app_bytes)
        if c_ret != 0:
            raise RuntimeError(f"TA open '{fw_name}' failed: ret={c_ret:#x} orig={c_orig:#x}")
        self._c_sess = c_sess

        req_fd, self._req_id, self._req_mm = tee_shm_alloc(tee_fd, 4096)
        rsp_fd, self._rsp_id, self._rsp_mm = tee_shm_alloc(tee_fd, 4096)
        pay_fd, self._pay_id, self._pay_mm = tee_shm_alloc(tee_fd, GF_SHM_POOL_SIZE)
        self._shm_handles.extend([(req_fd, self._req_mm), (rsp_fd, self._rsp_mm), (pay_fd, self._pay_mm)])

    def drain_netlink(self, wait_s: float = 0.05) -> list[str]:
        """Collect pending Netlink protocol-25 events within wait_s."""
        if self._nl is None:
            return []
        msgs: list[str] = []
        deadline = time.monotonic() + wait_s
        while True:
            rem = max(0.0, deadline - time.monotonic())
            r, _, _ = select.select([self._nl], [], [], rem)
            if not r:
                break
            raw = self._nl.recv(256)
            msgs.append(raw[16:20].hex())
            deadline = time.monotonic() + 0.01
        return msgs

    def invoke(
        self,
        target: int,
        cmd_id: int,
        pay_len: int,
        fields: dict[int, bytes] | None = None,
        token: int = 1,
    ) -> TaResult:
        """Send a gf_modules_cmd_entry_point command to the open goodixfp session."""
        if (
            self._tee_fd is None
            or self._c_sess is None
            or self._req_mm is None
            or self._rsp_mm is None
            or self._pay_mm is None
        ):
            raise RuntimeError("GoodixG7Hal is not open")
        if pay_len < PAY_HEADER_SIZE or pay_len > GF_SHM_POOL_SIZE:
            raise ValueError(f"invalid pay_len={pay_len}")

        req_len = 40
        rsp_len = 64
        self._req_mm[:req_len] = b"\x00" * req_len
        self._rsp_mm[:rsp_len] = b"\x00" * rsp_len
        self._pay_mm[:pay_len] = b"\x00" * pay_len

        struct.pack_into("<IIIQIIII", self._req_mm, 0, 0, pay_len, token, 0, 0, 0, 0, 0)
        struct.pack_into("<IIII", self._pay_mm, 0, 0, target, cmd_id, 0xDEADBEEF)
        if fields:
            for offset, data in fields.items():
                end = offset + len(data)
                if offset < PAY_HEADER_SIZE or end > pay_len:
                    raise ValueError(f"field range [{offset}:{end}] out of [48:{pay_len}]")
                self._pay_mm[offset:end] = data

        arg = bytearray(24 + 4 * 32)
        struct.pack_into("<IIIIII", arg, 0, 0, self._c_sess, 0, 0, 0, 4)
        struct.pack_into("<QQQQ", arg, 24 + 0 * 32, TEE_ATTR_MEMREF_INPUT, 0, req_len, self._req_id)
        struct.pack_into("<QQQQ", arg, 24 + 1 * 32, TEE_ATTR_MEMREF_OUTPUT, 0, rsp_len, self._rsp_id)
        struct.pack_into("<QQQQ", arg, 24 + 2 * 32, TEE_ATTR_VALUE_INPUT, 0, 4, 0)
        struct.pack_into("<QQQQ", arg, 24 + 3 * 32, TEE_ATTR_MEMREF_INOUT, 0, pay_len, self._pay_id)

        arg_buf = (ctypes.c_char * len(arg)).from_buffer(arg)
        buf_data = bytearray(struct.pack("<QQ", ctypes.addressof(arg_buf), len(arg)))
        fcntl.ioctl(self._tee_fd, TEE_IOC_INVOKE, buf_data)
        _fn, _s, _cid, ret, orig, _np = struct.unpack_from("<IIIIII", arg, 0)
        reset_flag, out_target, out_cmd, out_errno = struct.unpack_from("<IIII", self._pay_mm, 0)
        return TaResult(
            target=target,
            cmd_id=cmd_id,
            tee_ret=ret,
            tee_orig=orig,
            reset_flag=reset_flag,
            out_target=out_target,
            out_cmd=out_cmd,
            errno=out_errno,
            raw=bytes(self._pay_mm[:pay_len]),
        )

    # --- TARGET_SENSOR (1002) wrappers ---

    def sensor_pre_detect(self) -> TaResult:
        return self.invoke(TARGET_SENSOR, CMD_SENSOR_PRE_DETECT, 64)

    def sensor_detect(self) -> tuple[TaResult, tuple[int, int, int, int]]:
        res = self.invoke(TARGET_SENSOR, CMD_SENSOR_DETECT, 256)
        geom = struct.unpack_from("<4I", res.raw, 48)
        return res, geom

    def sensor_init(self) -> TaResult:
        return self.invoke(TARGET_SENSOR, CMD_SENSOR_INIT, 2048)

    def sensor_wakeup(self) -> TaResult:
        return self.invoke(TARGET_SENSOR, CMD_SENSOR_WAKEUP, 256)

    def sensor_sleep(self) -> TaResult:
        return self.invoke(TARGET_SENSOR, CMD_SENSOR_SLEEP, 64)

    def sensor_capture_image(self, flag: int = 0, mode: int = 1, sensor_ids: int = 1) -> TaResult:
        fields = {
            48: struct.pack("<II", flag, mode),
            192: struct.pack("<Q", sensor_ids),
        }
        return self.invoke(TARGET_SENSOR, CMD_SENSOR_CAPTURE_IMG, 360, fields=fields)

    def sensor_get_irq_type(self) -> tuple[TaResult, int]:
        res = self.invoke(TARGET_SENSOR, CMD_SENSOR_GET_IRQ_TYPE, 256)
        irq_type = struct.unpack_from("<I", res.raw, 48)[0]
        return res, irq_type

    def sensor_read_image(self, sensor_id: int = 1) -> TaResult:
        return self.invoke(
            TARGET_SENSOR,
            CMD_SENSOR_READ_IMAGE,
            512,
            fields={48: struct.pack("<Q", sensor_id)},
        )

    # --- TARGET_ALGO (1001) wrappers ---

    def algo_init(self) -> tuple[TaResult, int]:
        res = self.invoke(TARGET_ALGO, CMD_ALGO_INIT, 192)
        cali_flags = struct.unpack_from("<I", res.raw, 56)[0]
        return res, cali_flags

    def algo_update_sensor_ids(self, sensor_ids: int = 1, aux: int = 0) -> TaResult:
        return self.invoke(
            TARGET_ALGO,
            CMD_ALGO_UPDATE_SENSOR_IDS,
            200,
            fields={56: struct.pack("<QQ", sensor_ids, aux)},
        )

    def algo_authenticate(
        self,
        retry_cnt: int = 0,
        auth_type: int = 0,
        sensor_ids: int = 1,
        check_finger_up: int = 1,
        screen_state: int = 1,
    ) -> tuple[TaResult, int | None, bytes | None]:
        fields = {
            48: struct.pack("<I", retry_cnt),
            56: struct.pack("<I", auth_type),
            105: struct.pack("<I", 0x02000000),
            288: struct.pack("<Q", sensor_ids),
            296: struct.pack("<B", check_finger_up & 0xFF),
            300: struct.pack("<I", screen_state),
        }
        res = self.invoke(TARGET_ALGO, CMD_ALGO_AUTHENTICATE, 576, fields=fields)
        if res.ok:
            fid = struct.unpack_from("<I", res.raw, 64)[0]
            hat = res.raw[80:149]
            return res, fid, hat
        return res, None, None

    def algo_destroy_auth_cmd(self) -> TaResult:
        return self.invoke(TARGET_ALGO, CMD_ALGO_DESTROY_AUTH_CMD, 48)

    def algo_get_version(self) -> tuple[TaResult, str]:
        res = self.invoke(TARGET_ALGO, CMD_ALGO_GET_VERSION_OPPO, 128)
        raw_str = res.raw[48:].split(b"\x00", 1)[0]
        return res, raw_str.decode("ascii", errors="replace")

    # --- TARGET_FPCORE (1000) wrappers & honest stubs ---

    def fpcore_set_active_group(self, group_id: int = 0, store_path: str = "/data/vendor/fp/0/") -> TaResult:
        encoded = store_path.encode("utf-8")[:255]
        padded = encoded + b"\x00" * (256 - len(encoded))
        fields = {
            48: struct.pack("<I", group_id),
            52: padded,
        }
        return self.invoke(TARGET_FPCORE, CMD_FPCORE_SET_ACTIVE_GROUP, 440, fields=fields)

    def fpcore_authenticate(self, group_id: int = 0, operation_id: int = 0) -> TaResult:
        fields = {
            48: struct.pack("<I", group_id),
            56: struct.pack("<Q", operation_id),
        }
        return self.invoke(TARGET_FPCORE, CMD_FPCORE_AUTHENTICATE, 200, fields=fields)

    def fpcore_pre_enroll(self) -> tuple[TaResult, int]:
        res = self.invoke(TARGET_FPCORE, CMD_FPCORE_PRE_ENROLL, 184)
        challenge = struct.unpack_from("<Q", res.raw, 48)[0]
        return res, challenge

    def fpcore_enroll(self, group_id: int = 0, hat_bytes: bytes = b"") -> TaResult:
        raise NotImplementedError(
            "CMD_FPCORE_ENROLL (1000,3 len=256, +48 group_id, +53 hw_auth_token_t[69]) "
            "is disabled: no enrollment or template creation/persistence"
        )

    def fpcore_post_enroll(self) -> TaResult:
        return self.invoke(TARGET_FPCORE, CMD_FPCORE_POST_ENROLL, 48)

    def fpcore_get_authenticator_id(self) -> tuple[TaResult, int]:
        res = self.invoke(TARGET_FPCORE, CMD_FPCORE_GET_AUTHENTICATOR_ID, 184)
        auth_id = struct.unpack_from("<Q", res.raw, 48)[0]
        return res, auth_id

    def fpcore_remove(self, group_id: int = 0, finger_id: int = 0) -> TaResult:
        raise NotImplementedError(
            "CMD_FPCORE_REMOVE (1000,6 len=272) is disabled: template mutation is disabled"
        )

    def fpcore_enumerate(self) -> tuple[TaResult, list[tuple[int, int]]]:
        res = self.invoke(TARGET_FPCORE, CMD_FPCORE_ENUMERATE, 264)
        if not res.ok:
            return res, []
        count = min(struct.unpack_from("<I", res.raw, 48)[0], MAX_FINGERS)
        gids = struct.unpack_from(f"<{MAX_FINGERS}I", res.raw, 52)
        fids = struct.unpack_from(f"<{MAX_FINGERS}I", res.raw, 92)
        return res, [(gids[i], fids[i]) for i in range(count)]

    def fpcore_cancel(self) -> TaResult:
        return self.invoke(TARGET_FPCORE, CMD_FPCORE_CANCEL, 48)

    def fpcore_save_templates(self, group_id: int = 0, finger_id: int = 0) -> TaResult:
        raise NotImplementedError(
            "CMD_FPCORE_SAVE_TEMPLATES (1000,9 len=184) is disabled: template persistence is disabled"
        )

    def fpcore_set_hmac_key(self, hmac_key: bytes) -> TaResult:
        raise NotImplementedError(
            "CMD_FPCORE_SET_HMAC_KEY (1000,10 len=432, +48 key[256]) requires keymaster HAL provisioning"
        )

    def fpcore_screen_state(self, state: int = 1, notify_flag: int = 0) -> TaResult:
        return self.invoke(
            TARGET_FPCORE,
            CMD_FPCORE_SCREEN_STATE,
            184,
            fields={48: struct.pack("<II", state, notify_flag)},
        )

    def fpcore_post_authenticate(self, finger_id: int, study_flag: int = 0) -> TaResult:
        raise NotImplementedError(
            "CMD_FPCORE_POST_AUTHENTICATE (1000,12 len=200/336) requires a matched enrolled template"
        )

    def fpcore_init_finished(self) -> TaResult:
        return self.invoke(TARGET_FPCORE, CMD_FPCORE_INIT_FINISHED, 48)

    def fpcore_generate_challenge(self) -> tuple[TaResult, int]:
        res = self.invoke(TARGET_FPCORE, CMD_FPCORE_GEN_CHALLENGE, 184)
        challenge = struct.unpack_from("<Q", res.raw, 48)[0]
        return res, challenge

    def fpcore_revoke_challenge(self, challenge: int) -> TaResult:
        return self.invoke(
            TARGET_FPCORE,
            CMD_FPCORE_REVOKE_CHALLENGE,
            184,
            fields={48: struct.pack("<Q", challenge)},
        )

    def fpcore_invalidate_authenticator_id(self) -> tuple[TaResult, int]:
        res = self.invoke(TARGET_FPCORE, CMD_FPCORE_INVALIDATE_AUTH_ID, 184)
        auth_id = struct.unpack_from("<Q", res.raw, 48)[0]
        return res, auth_id

    def fpcore_authenticate_end(
        self, auth_err: int, finger_id: int = 0, retry_cnt: int = 0
    ) -> tuple[TaResult, int]:
        res = self.invoke(
            TARGET_FPCORE,
            CMD_FPCORE_AUTHENTICATE_END,
            200,
            fields={48: struct.pack("<III", auth_err, finger_id, retry_cnt)},
        )
        lockout_ms = struct.unpack_from("<Q", res.raw, 64)[0]
        return res, lockout_ms

    def fpcore_reset_lockout(self, hat_bytes: bytes = b"") -> TaResult:
        raise NotImplementedError(
            "CMD_FPCORE_RESET_LOCKOUT (1000,18 len=248, +48 hw_auth_token_t[69]) "
            "requires a keymaster-signed HAT token"
        )

    # --- High-level HAL entry points ---

    def init(self, group_id: int = 0, store_path: str = "/data/vendor/fp/0/") -> dict[str, object]:
        """Run full sensor/algo/fpcore startup sequence and enumerate active templates."""
        pre_res = self.sensor_pre_detect()
        det_res, geom = self.sensor_detect()
        wake_res = self.sensor_wakeup()
        s_init_res = self.sensor_init()
        a_init_res, cali_flags = self.algo_init()
        fin_res = self.fpcore_init_finished()
        sleep_res = self.sensor_sleep()
        ver_res, algo_ver = self.algo_get_version()
        chal_res, challenge = self.fpcore_generate_challenge()
        grp_res = self.fpcore_set_active_group(group_id=group_id, store_path=store_path)
        enum_res, fingers = self.fpcore_enumerate()
        return {
            "pre_detect": pre_res,
            "detect": det_res,
            "geom": geom,
            "wakeup": wake_res,
            "sensor_init": s_init_res,
            "algo_init": a_init_res,
            "cali_flags": cali_flags,
            "init_finished": fin_res,
            "sleep": sleep_res,
            "algo_ver_res": ver_res,
            "algo_version": algo_ver,
            "gen_challenge": chal_res,
            "challenge": challenge,
            "set_active_group": grp_res,
            "enumerate": enum_res,
            "fingers": fingers,
        }

    def capture(
        self,
        use_hbm: bool = True,
        mode: int = 1,
        flag: int = 0,
        sensor_ids: int = 1,
        irq_wait_s: float = 0.35,
    ) -> CaptureResult:
        """Wake optical sensor, pulse HBM if enabled, capture frame to TZ, and sleep."""
        self.sensor_wakeup()
        self.drain_netlink(wait_s=0.05)

        holder: dict[str, object] = {}

        def _capture_step() -> int:
            if use_hbm:
                time.sleep(0.05)
            upd_res = self.algo_update_sensor_ids(sensor_ids=sensor_ids, aux=0)
            cap_res = self.sensor_capture_image(flag=flag, mode=mode, sensor_ids=sensor_ids)
            nl_rx = self.drain_netlink(wait_s=irq_wait_s)
            irq_res, irq_type = self.sensor_get_irq_type()
            read_res = self.sensor_read_image(sensor_id=sensor_ids)
            holder["update_ids_res"] = upd_res
            holder["capture_res"] = cap_res
            holder["nl_rx"] = nl_rx
            holder["irq_res"] = irq_res
            holder["irq_type"] = irq_type
            holder["read_res"] = read_res
            return 0 if cap_res.ok and read_res.ok else 1

        hbm_rc: int | None = None
        try:
            if use_hbm:
                assert self._hbm_ctrl is not None
                self._hbm_ctrl.wake_display()
                hbm_rc = self._hbm_ctrl.pulse(callback=_capture_step)
            else:
                hbm_rc = _capture_step()
        finally:
            self.sensor_sleep()

        return CaptureResult(
            capture_res=holder["capture_res"],  # type: ignore[arg-type]
            irq_res=holder["irq_res"],  # type: ignore[arg-type]
            read_res=holder["read_res"],  # type: ignore[arg-type]
            update_ids_res=holder["update_ids_res"],  # type: ignore[arg-type]
            netlink_rx=holder["nl_rx"],  # type: ignore[arg-type]
            irq_type=holder["irq_type"],  # type: ignore[arg-type]
            hbm_rc=hbm_rc,
        )

    def authenticate(
        self,
        group_id: int = 0,
        operation_id: int = 0,
        retry_cnt: int = 0,
        use_hbm: bool = True,
        check_finger_up: int = 1,
        screen_state: int = 1,
        update_lockout: bool = False,
    ) -> AuthResult:
        """Run the read-only TZ-internal authenticate path without template mutation."""
        screen_res = self.fpcore_screen_state(state=screen_state, notify_flag=0)
        auth_start_res = self.fpcore_authenticate(group_id=group_id, operation_id=operation_id)
        if not auth_start_res.ok:
            return AuthResult(
                screen_res=screen_res,
                auth_start_res=auth_start_res,
                capture=None,
                algo_auth_res=None,
                finger_id=None,
                hat_bytes=None,
                destroy_res=None,
                cancel_res=self.fpcore_cancel(),
                auth_end_res=None,
            )

        cap: CaptureResult | None = None
        algo_res: TaResult | None = None
        fid: int | None = None
        hat: bytes | None = None
        destroy_res: TaResult | None = None
        cancel_res: TaResult | None = None
        auth_end_res: TaResult | None = None
        try:
            cap = self.capture(use_hbm=use_hbm, mode=1, flag=0, sensor_ids=1)
            algo_res, fid, hat = self.algo_authenticate(
                retry_cnt=retry_cnt,
                auth_type=0,
                sensor_ids=1,
                check_finger_up=check_finger_up,
                screen_state=screen_state,
            )
            if algo_res.ok:
                # Never fabricate or persist study data; explicit honest stub boundary.
                self.fpcore_post_authenticate(finger_id=fid or 0, study_flag=0)
        finally:
            destroy_res = self.algo_destroy_auth_cmd()
            if update_lockout and algo_res is not None:
                auth_end_res, _ = self.fpcore_authenticate_end(
                    auth_err=algo_res.errno,
                    finger_id=fid or 0,
                    retry_cnt=retry_cnt,
                )
            else:
                cancel_res = self.fpcore_cancel()

        return AuthResult(
            screen_res=screen_res,
            auth_start_res=auth_start_res,
            capture=cap,
            algo_auth_res=algo_res,
            finger_id=fid,
            hat_bytes=hat,
            destroy_res=destroy_res,
            cancel_res=cancel_res,
            auth_end_res=auth_end_res,
        )

    def enroll(self, *args, **kwargs) -> None:
        """Honest stub: enrollment and template creation/persistence are forbidden."""
        raise NotImplementedError(
            "enrollment is intentionally unimplemented (no template creation or persistence)"
        )


def _print_init(init_info: dict[str, object], hal: GoodixG7Hal) -> None:
    print(f"HW_INIT: proto={hal.hw_proto} netlink_rx={hal.init_netlink_rx}")
    for key in (
        "pre_detect",
        "detect",
        "wakeup",
        "sensor_init",
        "algo_init",
        "init_finished",
        "sleep",
        "algo_ver_res",
        "gen_challenge",
        "set_active_group",
        "enumerate",
    ):
        print(init_info[key].format(key))  # type: ignore[attr-defined]
    s_type, c_type, width, height = init_info["geom"]  # type: ignore[misc]
    print(
        f"  sensor_geom: sensor_type={s_type} chip_type={c_type:#x} geom={width}x{height}"
    )
    print(f"  cali_flags={init_info['cali_flags']:#x}")
    print(f"  algo_version={init_info['algo_version']!r}")
    print(f"  challenge={init_info['challenge']:#018x}")
    print(f"  enrolled_fingers={init_info['fingers']}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Goodix optical G7 userspace HAL skeleton and read-only probes"
    )
    parser.add_argument(
        "--listener-root",
        default="/var/lib/goodixfp",
        help="Root directory for qseecom_fs_listener.py (default: /var/lib/goodixfp)",
    )
    parser.add_argument(
        "--group-id",
        type=int,
        default=0,
        help="Active group/user ID (default: 0)",
    )
    parser.add_argument(
        "--store-path",
        default="/data/vendor/fp/0/",
        help="Group storage path passed to CMD_FPCORE_SET_ACTIVE_GROUP",
    )
    parser.add_argument(
        "--no-hbm",
        action="store_true",
        help="Skip S6E3HC3 HBM pulse during capture/authenticate",
    )
    parser.add_argument(
        "--verbose-listener",
        action="store_true",
        help="Run qseecom_fs_listener.py with -v and print listener log",
    )

    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="Run sensor/algo/fpcore init and enumerate templates")
    sub.add_parser("capture", help="Run init + one optical capture probe")
    p_auth = sub.add_parser("authenticate", help="Run init + read-only authenticate probe")
    p_auth.add_argument(
        "--operation-id",
        type=lambda x: int(x, 0),
        default=0,
        help="Challenge/operation ID (default: 0 -> use generated challenge if negative? explicit int)",
    )
    p_auth.add_argument(
        "--update-lockout",
        action="store_true",
        help="Call CMD_FPCORE_AUTHENTICATE_END (updates auth_att.so lockout state)",
    )
    sub.add_parser("enroll", help="Honest stub (refuses enrollment/template creation)")

    args = parser.parse_args()
    if args.cmd == "enroll":
        print("enroll: NotImplementedError: no enrollment, no template creation or persistence")
        return 2

    with GoodixG7Hal(
        listener_root=args.listener_root,
        verbose_listener=args.verbose_listener,
    ) as hal:
        init_info = hal.init(group_id=args.group_id, store_path=args.store_path)
        _print_init(init_info, hal)

        if args.cmd == "capture":
            cap = hal.capture(use_hbm=not args.no_hbm)
            assert cap.update_ids_res is not None
            print(cap.update_ids_res.format("algo_update_sensor_ids"))
            print(cap.capture_res.format("sensor_capture_img"))
            print(
                f"  capture_irq: netlink_rx={cap.netlink_rx} irq_type={cap.irq_type:#x} "
                f"errno={cap.irq_res.errno} ({cap.irq_res.err_name})"
            )
            print(cap.read_res.format("sensor_read_image"))
            print(f"  hbm_rc={cap.hbm_rc}")

        elif args.cmd == "authenticate":
            op_id = args.operation_id or int(init_info["challenge"])  # type: ignore[arg-type]
            auth = hal.authenticate(
                group_id=args.group_id,
                operation_id=op_id,
                use_hbm=not args.no_hbm,
                update_lockout=args.update_lockout,
            )
            print(auth.screen_res.format("fpcore_screen_state"))
            print(auth.auth_start_res.format("fpcore_authenticate"))
            if auth.capture is not None:
                c = auth.capture
                if c.update_ids_res is not None:
                    print(c.update_ids_res.format("algo_update_sensor_ids"))
                print(c.capture_res.format("sensor_capture_img"))
                print(
                    f"  capture_irq: netlink_rx={c.netlink_rx} irq_type={c.irq_type:#x} "
                    f"errno={c.irq_res.errno} ({c.irq_res.err_name})"
                )
                print(c.read_res.format("sensor_read_image"))
                print(f"  hbm_rc={c.hbm_rc}")
            if auth.algo_auth_res is not None:
                print(auth.algo_auth_res.format("algo_authenticate"))
                print(f"  auth_match_fid={auth.finger_id} hat_len={len(auth.hat_bytes) if auth.hat_bytes else 0}")
            if auth.destroy_res is not None:
                print(auth.destroy_res.format("algo_destroy_auth_cmd"))
            if auth.cancel_res is not None:
                print(auth.cancel_res.format("fpcore_cancel"))
            if auth.auth_end_res is not None:
                print(auth.auth_end_res.format("fpcore_authenticate_end"))

        if args.verbose_listener:
            print("--- listener log ---")
            print(hal.read_listener_log().rstrip())
            print("--- end listener log ---")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

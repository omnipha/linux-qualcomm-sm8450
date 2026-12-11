#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Bounded optical capture-path probe for Goodix G7 via QSEECOM + S6E3HC3 HBM.

Drives the stock HAL capture sequence without enrolling or modifying templates:
  1. Start ``tools/qseecom_fs_listener.py`` (FS 0xa + GPFS 0x7000)
  2. Power/init/IRQ/reset sensor via ``/dev/goodix_fp``
  3. Load ``goodixfp`` TA via ``/dev/teepriv0`` and open ``/dev/tee0`` session
  4. ``sensor_pre_detect`` (1002,0), ``sensor_detect`` (1002,1), ``sensor_init`` (1002,2)
  5. ``sensor_wakeup`` (1002,9)
  6. Arm HBM via ``tools/s6e3hc3_hbm.py pulse --wake --exec`` callback and run
     ``sensor_capture_img`` (1002,3), netlink IRQ check + ``sensor_get_irq_type``
     (1002,5), ``delmar_sensor_read_image`` (1002,101), plus optional PT/dump probes
  7. Dump returned payloads outside the repo and report size/non-zero/SHA-256
  8. ``sensor_sleep`` (1002,8), clean TA unload, IRQ/power off, listener SIGTERM
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import os
import select
import signal
import socket
import struct
import subprocess
import sys
import time

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from goodix_g7_identify import (  # noqa: E402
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
    TARGET_SENSOR,
    TEE_IOC_CLOSE_SESSION,
    read_firmware_name,
    tee_invoke_g7,
    tee_open_session,
    tee_shm_alloc,
)

TARGET_PT = 1003
TARGET_DUMP = 1004

CMD_SENSOR_CAPTURE_IMG = 3       # min 192B, HAL uses 360B
CMD_SENSOR_READ_IMAGE = 101      # HAL uses 512B
CMD_PT_GET_SENSOR_INFO = 6       # min 184B
CMD_PT_CAPTURE_IMAGE = 12        # min 48B (internal capture + read)
CMD_DUMP_DATA = 0                # HAL HalDump::getDumpData uses 0x64148B

DUMP_PAY_LEN = 0x64148


def _nonzero_spans(data: bytes) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    start = None
    for i, b in enumerate(data):
        if b != 0 and start is None:
            start = i
        elif b == 0 and start is not None:
            spans.append((start, i))
            start = None
    if start is not None:
        spans.append((start, len(data)))
    return spans


def _dump_payload(out_dir: str, label: str, buf: bytes) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{label}.bin")
    with open(path, "wb") as fh:
        fh.write(buf)
    sha = hashlib.sha256(buf).hexdigest()
    body = buf[48:] if len(buf) > 48 else b""
    nz = sum(1 for b in body if b != 0)
    spans = _nonzero_spans(body)[:8]
    return {
        "path": path,
        "total_bytes": len(buf),
        "body_bytes": len(body),
        "body_nonzero": nz,
        "body_spans": [(s + 48, e + 48) for s, e in spans],
        "sha256": sha,
    }


def _drain_netlink(nl: socket.socket, wait_s: float = 0.05) -> list[str]:
    msgs: list[str] = []
    deadline = time.monotonic() + wait_s
    while True:
        rem = max(0.0, deadline - time.monotonic())
        r, _, _ = select.select([nl], [], [], rem)
        if not r:
            break
        raw = nl.recv(256)
        msgs.append(raw[16:20].hex())
        deadline = time.monotonic() + 0.01
    return msgs


def _start_listener(root_dir: str, ready_file: str, log_path: str) -> subprocess.Popen:
    listener_script = os.path.join(SCRIPT_DIR, "qseecom_fs_listener.py")
    if os.path.exists(ready_file):
        os.unlink(ready_file)
    log_fh = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        [
            sys.executable,
            listener_script,
            "--root",
            root_dir,
            "--ready-file",
            ready_file,
        ],
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        text=True,
    )
    proc._log_fh = log_fh  # type: ignore[attr-defined]
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if os.path.exists(ready_file):
            return proc
        if proc.poll() is not None:
            raise RuntimeError(f"listener exited prematurely rc={proc.returncode}")
        time.sleep(0.05)
    raise TimeoutError("qseecom_fs_listener ready_file timeout")


def _stop_listener(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2.0)
    log_fh = getattr(proc, "_log_fh", None)
    if log_fh is not None:
        log_fh.close()


def _hbm_sync_child(sock_path: str) -> int:
    """Callback executed by tools/s6e3hc3_hbm.py while HBM is active."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as cli:
        cli.connect(sock_path)
        cli.sendall(b"R")
        ack = cli.recv(1)
    return 0 if ack == b"G" else 1


def run_capture_probe(args: argparse.Namespace) -> int:
    fw_name = read_firmware_name()
    app_bytes = fw_name.encode("ascii") + b"\x00"
    out_dir = args.out_dir
    os.makedirs(out_dir, exist_ok=True)
    listener_log = os.path.join(out_dir, "listener.log")
    ready_file = os.path.join(out_dir, "listener.ready")

    listener = _start_listener(args.listener_root, ready_file, listener_log)
    nl = None
    fp_fd = None
    priv_fd = None
    tee_fd = None
    p_sess = None
    c_sess = None
    fds_to_close: list[int] = []

    try:
        nl = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, GF_NETLINK_PROTO)
        nl.bind((os.getpid(), 0))
        nl.sendto(struct.pack("<IHHII", 16, 0, 0, 0, os.getpid()), (0, 0))

        fp_fd = os.open("/dev/goodix_fp", os.O_RDWR)
        fcntl.ioctl(fp_fd, GF_IOC_ENABLE_POWER)
        proto_buf = bytearray(1)
        fcntl.ioctl(fp_fd, GF_IOC_INIT, proto_buf)
        fcntl.ioctl(fp_fd, GF_IOC_ENABLE_IRQ)
        fcntl.ioctl(fp_fd, GF_IOC_RESET)
        nl_init = _drain_netlink(nl, wait_s=0.3)
        print(f"HW_INIT: proto={proto_buf[0]} netlink_rx={nl_init}", flush=True)

        priv_fd = os.open("/dev/teepriv0", os.O_RDWR)
        p_fd, p_id, p_mm = tee_shm_alloc(priv_fd, 4096)
        fds_to_close.append(p_fd)
        p_mm[: len(app_bytes)] = app_bytes
        p_sess, p_ret, p_orig = tee_open_session(priv_fd, p_id, app_bytes)
        print(f"TA_LOAD '{fw_name}': sess={p_sess} ret={p_ret:#x} orig={p_orig:#x}", flush=True)

        tee_fd = os.open("/dev/tee0", os.O_RDWR)
        c_fd, c_id, c_mm = tee_shm_alloc(tee_fd, 4096)
        fds_to_close.append(c_fd)
        c_mm[: len(app_bytes)] = app_bytes
        c_sess, c_ret, c_orig = tee_open_session(tee_fd, c_id, app_bytes)
        print(f"TA_OPEN: sess={c_sess} ret={c_ret:#x} orig={c_orig:#x}", flush=True)

        req_fd, req_id, req_mm = tee_shm_alloc(tee_fd, 4096)
        rsp_fd, rsp_id, rsp_mm = tee_shm_alloc(tee_fd, 4096)
        pay_fd, pay_id, pay_mm = tee_shm_alloc(tee_fd, 512 * 1024)
        fds_to_close.extend([req_fd, rsp_fd, pay_fd])

        def invoke(label: str, target: int, cmd_id: int, pay_len: int, prep=None):
            req_len = 40
            rsp_len = 64
            req_mm[:req_len] = b"\x00" * req_len
            rsp_mm[:rsp_len] = b"\x00" * rsp_len
            pay_mm[:pay_len] = b"\x00" * pay_len
            struct.pack_into("<IIIQIIII", req_mm, 0, 0, pay_len, 1, 0, 0, 0, 0, 0)
            struct.pack_into("<IIII", pay_mm, 0, 0, target, cmd_id, 0xDEADBEEF)
            if prep is not None:
                prep(pay_mm)

            import ctypes
            from goodix_g7_identify import (
                TEE_ATTR_MEMREF_INOUT,
                TEE_ATTR_MEMREF_INPUT,
                TEE_ATTR_MEMREF_OUTPUT,
                TEE_ATTR_VALUE_INPUT,
                TEE_IOC_INVOKE,
            )

            arg = bytearray(24 + 4 * 32)
            struct.pack_into("<IIIIII", arg, 0, 0, c_sess, 0, 0, 0, 4)
            struct.pack_into("<QQQQ", arg, 24 + 0 * 32, TEE_ATTR_MEMREF_INPUT, 0, req_len, req_id)
            struct.pack_into("<QQQQ", arg, 24 + 1 * 32, TEE_ATTR_MEMREF_OUTPUT, 0, rsp_len, rsp_id)
            struct.pack_into("<QQQQ", arg, 24 + 2 * 32, TEE_ATTR_VALUE_INPUT, 0, 4, 0)
            struct.pack_into("<QQQQ", arg, 24 + 3 * 32, TEE_ATTR_MEMREF_INOUT, 0, pay_len, pay_id)
            arg_buf = (ctypes.c_char * len(arg)).from_buffer(arg)
            buf_data = bytearray(struct.pack("<QQ", ctypes.addressof(arg_buf), len(arg)))
            fcntl.ioctl(tee_fd, TEE_IOC_INVOKE, buf_data)
            _fn, _s, _cid, ret, orig, _np = struct.unpack_from("<IIIIII", arg, 0)
            reset_flag, out_t, out_c, out_err = struct.unpack_from("<IIII", pay_mm, 0)
            print(
                f"{label} ({target},{cmd_id} len={pay_len}): "
                f"ret={ret:#x} orig={orig:#x} reset={reset_flag} target={out_t} cmd={out_c} errno={out_err}",
                flush=True,
            )
            return ret, orig, reset_flag, out_err, bytes(pay_mm[:pay_len])

        invoke("sensor_pre_detect", TARGET_SENSOR, CMD_SENSOR_PRE_DETECT, 64)
        _, _, _, _, det_buf = invoke("sensor_detect", TARGET_SENSOR, CMD_SENSOR_DETECT, 256)
        s_type, c_type, width, height = struct.unpack_from("<4I", det_buf, 48)
        print(f"  detect_geom: sensor_type={s_type} chip_type={c_type:#x} geom={width}x{height}", flush=True)
        invoke("sensor_init", TARGET_SENSOR, CMD_SENSOR_INIT, 2048)
        invoke("sensor_wakeup", TARGET_SENSOR, CMD_SENSOR_WAKEUP, 256)
        _drain_netlink(nl, wait_s=0.05)

        # Arm HBM around capture/fetch via tools/s6e3hc3_hbm.py --exec callback
        sync_sock_path = os.path.join(out_dir, "hbm_sync.sock")
        if os.path.exists(sync_sock_path):
            os.unlink(sync_sock_path)
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(sync_sock_path)
        srv.listen(1)
        srv.settimeout(5.0)
        hbm_script = os.path.join(SCRIPT_DIR, "s6e3hc3_hbm.py")
        hbm_proc = subprocess.Popen(
            [
                sys.executable,
                hbm_script,
                "pulse",
                "--wake",
                "--exec",
                sys.executable,
                os.path.abspath(__file__),
                "--hbm-sync-sock",
                sync_sock_path,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        conn = None
        try:
            conn, _ = srv.accept()
            conn.settimeout(5.0)
            if conn.recv(1) != b"R":
                raise RuntimeError("HBM --exec callback did not signal ready")
            time.sleep(0.05)

            def prep_capture(mm):
                struct.pack_into("<II", mm, 48, args.flag, args.mode)
                struct.pack_into("<Q", mm, 192, 1)  # sensor_ids = 1

            _, _, _, cap_err, cap_buf = invoke(
                "sensor_capture_img", TARGET_SENSOR, CMD_SENSOR_CAPTURE_IMG, 360, prep_capture
            )
            cap_info = _dump_payload(out_dir, "sensor_capture_img", cap_buf)
            print(f"  capture_dump: {cap_info}", flush=True)

            nl_cap = _drain_netlink(nl, wait_s=0.35)
            _, _, _, irq_err, irq_buf = invoke(
                "sensor_get_irq_type", TARGET_SENSOR, CMD_SENSOR_GET_IRQ_TYPE, 256
            )
            irq_type = struct.unpack_from("<I", irq_buf, 48)[0]
            print(f"  capture_irq: netlink_rx={nl_cap} irq_type={irq_type:#x} errno={irq_err}", flush=True)

            def prep_read(mm):
                struct.pack_into("<Q", mm, 48, 1)  # sensor_id = 1

            _, _, _, rd_err, rd_buf = invoke(
                "delmar_sensor_read_image", TARGET_SENSOR, CMD_SENSOR_READ_IMAGE, 512, prep_read
            )
            rd_info = _dump_payload(out_dir, "delmar_sensor_read_image", rd_buf)
            print(f"  read_image_dump: {rd_info}", flush=True)

            if args.probe_pt:
                _, _, _, _, pt_info_buf = invoke(
                    "pt_get_sensor_info", TARGET_PT, CMD_PT_GET_SENSOR_INFO, 256
                )
                print(f"  pt_sensor_info: {_dump_payload(out_dir, 'pt_get_sensor_info', pt_info_buf)}", flush=True)
                _, _, _, _, pt_cap_buf = invoke(
                    "pt_capture_image", TARGET_PT, CMD_PT_CAPTURE_IMAGE, 256
                )
                print(f"  pt_capture_image: {_dump_payload(out_dir, 'pt_capture_image', pt_cap_buf)}", flush=True)

            if args.probe_dump:
                def prep_dump(mm):
                    struct.pack_into("<I", mm, 48, 1)
                    mm[56] = 0x5A

                _, _, _, _, dump_buf = invoke(
                    "dump_data_probe", TARGET_DUMP, CMD_DUMP_DATA, DUMP_PAY_LEN, prep_dump
                )
                print(f"  dump_data_probe: {_dump_payload(out_dir, 'dump_data_probe', dump_buf)}", flush=True)
        finally:
            if conn is not None:
                try:
                    conn.sendall(b"G")
                except OSError:
                    pass
                conn.close()
            srv.close()
            if os.path.exists(sync_sock_path):
                os.unlink(sync_sock_path)
            hbm_out, _ = hbm_proc.communicate(timeout=10.0)
            print("--- HBM callback output ---", flush=True)
            print(hbm_out.rstrip(), flush=True)
            print("--- end HBM output ---", flush=True)

        invoke("sensor_sleep", TARGET_SENSOR, CMD_SENSOR_SLEEP, 64)
        return 0
    finally:
        if tee_fd is not None and c_sess is not None:
            try:
                fcntl.ioctl(tee_fd, TEE_IOC_CLOSE_SESSION, struct.pack("<I", c_sess))
            except OSError:
                pass
        if priv_fd is not None and p_sess is not None:
            try:
                fcntl.ioctl(priv_fd, TEE_IOC_CLOSE_SESSION, struct.pack("<I", p_sess))
            except OSError:
                pass
        if fp_fd is not None:
            for cmd in (GF_IOC_DISABLE_IRQ, GF_IOC_DISABLE_POWER):
                try:
                    fcntl.ioctl(fp_fd, cmd)
                except OSError:
                    pass
            os.close(fp_fd)
        for fd in fds_to_close:
            try:
                os.close(fd)
            except OSError:
                pass
        for fd in (tee_fd, priv_fd):
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
        if nl is not None:
            nl.close()
        _stop_listener(listener)
        if os.path.exists(listener_log):
            with open(listener_log, "r", encoding="utf-8", errors="replace") as lf:
                lines = lf.read().strip().splitlines()
            print(f"LISTENER_LOG ({len(lines)} lines):", flush=True)
            for line in lines[:25]:
                print(f"  {line}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Goodix G7 optical capture probe")
    parser.add_argument("--mode", type=int, default=4, help="captureImage mode (4=PT, 1=auth, 2=enroll)")
    parser.add_argument("--flag", type=int, default=0, help="captureImage flag")
    parser.add_argument("--out-dir", default="/tmp/goodix_capture", help="Non-repo directory for dumped buffers")
    parser.add_argument("--listener-root", default="/var/lib/goodixfp", help="Confined root for QSEE FS/GPFS listener")
    parser.add_argument("--probe-pt", action="store_true", help="Also probe target=1003 PT sensor_info & capture")
    parser.add_argument("--probe-dump", action="store_true", help="Also probe target=1004 dump_data")
    parser.add_argument("--hbm-sync-sock", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.hbm_sync_sock:
        return _hbm_sync_child(args.hbm_sync_sock)
    return run_capture_probe(args)


if __name__ == "__main__":
    raise SystemExit(main())

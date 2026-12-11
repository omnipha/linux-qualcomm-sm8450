#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read-only identification and input-event probe for Goodix optical G7 via QSEECOM.

Power/reset ordering (via /dev/goodix_fp) must complete before loading the
``goodixfp`` QSEE TA via /dev/teepriv0 because ``tz_app_init`` probes the
sensor over TrustZone-owned SPI once at TA load time.

Protocol derived from the Oplus ``G_OPTICAL_G7`` (``delmar_oppo_standard``) TA:
  1. 40-byte ``tz_app_cmd_handler`` request envelope (``rsp`` memref is unused):
       u32 buf_paddr   (+0x00, patched by qcom_qseecom_tee VALUE_INPUT off=0,w=4)
       u32 buf_len     (+0x04, shared buffer size >= 48)
       u32 token       (+0x08)
       u32 reserved    (+0x0c)
       u64 timestamp   (+0x10)
       u32 debug_flag  (+0x18, 0)
       u32 status      (+0x1c, TA-internal)
       u32 dsp_ptr     (+0x20, 0)
       u32 dsp_size    (+0x24, 0)
  2. 48-byte ``gf_modules_cmd_entry_point`` header inside the MEMREF_INOUT buffer:
       u32 reset_flag  (+0x00, out: 1 on sensor error)
       u32 target      (+0x04, 1000=fpcore, 1001=algo, 1002=sensor, 1003=pt, 1013=hb)
       u32 cmd_id      (+0x08, under target=1002: 0=pre_detect, 1=detect, 2=init,
                               5=get_irq_type, 8=sleep, 9=wakeup)
       u32 errno       (+0x0c, out: 0=GF_SUCCESS)
"""

import ctypes
import fcntl
import glob
import mmap
import os
import select
import socket
import struct
import time

# /dev/goodix_fp ioctl and netlink ABI (drivers/input/misc/goodix_fp_spi.c)
GF_IOC_INIT = 0x80016700
GF_IOC_RESET = 0x6702
GF_IOC_ENABLE_IRQ = 0x6703
GF_IOC_DISABLE_IRQ = 0x6704
GF_IOC_ENABLE_POWER = 0x6707
GF_IOC_DISABLE_POWER = 0x6708
GF_IOC_INPUT_KEY_EVENT = 0x40086709
GF_NETLINK_PROTO = 25
GF_KEY_CAMERA = 5

# /dev/tee* ioctl ABI (include/uapi/linux/tee.h)
TEE_IOC_SHM_ALLOC = 0xC010A401
TEE_IOC_OPEN_SESSION = 0x8010A402
TEE_IOC_INVOKE = 0x8010A403
TEE_IOC_CLOSE_SESSION = 0x8004A405

TEE_ATTR_VALUE_INPUT = 1
TEE_ATTR_MEMREF_INPUT = 5
TEE_ATTR_MEMREF_OUTPUT = 6
TEE_ATTR_MEMREF_INOUT = 7

# Oplus G_OPTICAL_G7 TA targets and read-only sensor command IDs
TARGET_FPCORE = 1000
TARGET_SENSOR = 1002

CMD_SENSOR_PRE_DETECT = 0   # min buf_len: 48
CMD_SENSOR_DETECT = 1       # min buf_len: 192
CMD_SENSOR_INIT = 2         # min buf_len: 400
CMD_SENSOR_GET_IRQ_TYPE = 5 # min buf_len: 184
CMD_SENSOR_SLEEP = 8        # min buf_len: 48
CMD_SENSOR_WAKEUP = 9       # min buf_len: 184
CMD_FPCORE_GEN_CHALLENGE = 14


def read_firmware_name() -> str:
    """Return firmware-name from sysfs or fall back to 'goodixfp'."""
    path = "/sys/devices/platform/fingerprint/firmware_name"
    try:
        with open(path, "r", encoding="utf-8") as fh:
            name = fh.read().strip()
            if name:
                return name
    except OSError:
        pass
    return "goodixfp"


def find_uinput_event_dev() -> str | None:
    """Find the /dev/input/eventN node backing 'uinput-goodix'."""
    for name_path in sorted(glob.glob("/sys/class/input/event*/device/name")):
        try:
            with open(name_path, "r", encoding="utf-8") as fh:
                if fh.read().strip() == "uinput-goodix":
                    ev = name_path.split("/")[4]
                    return f"/dev/input/{ev}"
        except OSError:
            continue
    return None


def tee_shm_alloc(fd: int, size: int):
    """Allocate and mmap a TEE shared-memory buffer."""
    buf = bytearray(struct.pack("<Qii", size, 0, 0))
    shm_fd = fcntl.ioctl(fd, TEE_IOC_SHM_ALLOC, buf)
    sz, _flags, shm_id = struct.unpack("<Qii", buf)
    mm = mmap.mmap(shm_fd, sz, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)
    return shm_fd, shm_id, mm


def tee_open_session(fd: int, shm_id: int, app_name: bytes):
    """Open a QSEECOM loader (/dev/teepriv0) or client (/dev/tee0) session."""
    arg = bytearray(56 + 32)
    struct.pack_into("<16s16sIIIIII", arg, 0, b"\x00" * 16, b"\x00" * 16, 0, 0, 0, 0, 0, 1)
    struct.pack_into("<QQQQ", arg, 56, TEE_ATTR_MEMREF_INPUT, 0, len(app_name), shm_id)
    arg_buf = (ctypes.c_char * len(arg)).from_buffer(arg)
    buf_data = bytearray(struct.pack("<QQ", ctypes.addressof(arg_buf), len(arg)))
    fcntl.ioctl(fd, TEE_IOC_OPEN_SESSION, buf_data)
    _u1, _u2, _l, _cid, sess, ret, orig, _np = struct.unpack_from("<16s16sIIIIII", arg, 0)
    return sess, ret, orig


def tee_invoke_g7(
    fd: int,
    sess: int,
    req_id: int,
    req_mm: mmap.mmap,
    rsp_id: int,
    rsp_mm: mmap.mmap,
    pay_id: int,
    pay_mm: mmap.mmap,
    target: int,
    cmd_id: int,
    pay_len: int,
    token: int = 1,
):
    """Invoke a Goodix G_OPTICAL_G7 TA module command via QSEECOM."""
    req_len = 40
    rsp_len = 64
    req_mm[:req_len] = b"\x00" * req_len
    rsp_mm[:rsp_len] = b"\x00" * rsp_len
    pay_mm[:pay_len] = b"\x00" * pay_len

    struct.pack_into("<IIIQIIII", req_mm, 0, 0, pay_len, token, 0, 0, 0, 0, 0)
    struct.pack_into("<IIII", pay_mm, 0, 0, target, cmd_id, 0xDEADBEEF)

    arg = bytearray(24 + 4 * 32)
    struct.pack_into("<IIIIII", arg, 0, 0, sess, 0, 0, 0, 4)
    struct.pack_into("<QQQQ", arg, 24 + 0 * 32, TEE_ATTR_MEMREF_INPUT, 0, req_len, req_id)
    struct.pack_into("<QQQQ", arg, 24 + 1 * 32, TEE_ATTR_MEMREF_OUTPUT, 0, rsp_len, rsp_id)
    struct.pack_into("<QQQQ", arg, 24 + 2 * 32, TEE_ATTR_VALUE_INPUT, 0, 4, 0)
    struct.pack_into("<QQQQ", arg, 24 + 3 * 32, TEE_ATTR_MEMREF_INOUT, 0, pay_len, pay_id)

    arg_buf = (ctypes.c_char * len(arg)).from_buffer(arg)
    buf_data = bytearray(struct.pack("<QQ", ctypes.addressof(arg_buf), len(arg)))
    fcntl.ioctl(fd, TEE_IOC_INVOKE, buf_data)
    _fn, _s, _cid, ret, orig, _np = struct.unpack_from("<IIIIII", arg, 0)
    reset_flag, out_target, out_cmd, out_errno = struct.unpack_from("<IIII", pay_mm, 0)
    return ret, orig, reset_flag, out_target, out_cmd, out_errno


def main() -> int:
    fw_name = read_firmware_name()
    app_bytes = fw_name.encode("ascii") + b"\x00"

    nl = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, GF_NETLINK_PROTO)
    nl.bind((os.getpid(), 0))
    nl.sendto(struct.pack("<IHHII", 16, 0, 0, 0, os.getpid()), (0, 0))

    fp_fd = os.open("/dev/goodix_fp", os.O_RDWR)
    fcntl.ioctl(fp_fd, GF_IOC_ENABLE_POWER)
    proto_buf = bytearray(1)
    fcntl.ioctl(fp_fd, GF_IOC_INIT, proto_buf)
    fcntl.ioctl(fp_fd, GF_IOC_ENABLE_IRQ)
    fcntl.ioctl(fp_fd, GF_IOC_RESET)
    time.sleep(0.05)

    r, _, _ = select.select([nl], [], [], 0.5)
    nl_rx = nl.recv(256)[16:20].hex() if r else None
    print(f"GF_IOC_INIT proto={proto_buf[0]} NETLINK_RX={nl_rx}")

    priv_fd = os.open("/dev/teepriv0", os.O_RDWR)
    p_fd, p_id, p_mm = tee_shm_alloc(priv_fd, 4096)
    p_mm[: len(app_bytes)] = app_bytes
    p_sess, p_ret, p_orig = tee_open_session(priv_fd, p_id, app_bytes)
    print(f"TA LOAD '{fw_name}': sess={p_sess} ret={p_ret:#x} orig={p_orig:#x}")

    tee_fd = os.open("/dev/tee0", os.O_RDWR)
    c_fd, c_id, c_mm = tee_shm_alloc(tee_fd, 4096)
    c_mm[: len(app_bytes)] = app_bytes
    c_sess, c_ret, c_orig = tee_open_session(tee_fd, c_id, app_bytes)
    print(f"TA CLIENT_OPEN: sess={c_sess} ret={c_ret:#x} orig={c_orig:#x}")

    req_fd, req_id, req_mm = tee_shm_alloc(tee_fd, 4096)
    rsp_fd, rsp_id, rsp_mm = tee_shm_alloc(tee_fd, 4096)
    pay_fd, pay_id, pay_mm = tee_shm_alloc(tee_fd, 4096)

    cmds = [
        ("sensor_pre_detect", TARGET_SENSOR, CMD_SENSOR_PRE_DETECT, 64),
        ("sensor_detect", TARGET_SENSOR, CMD_SENSOR_DETECT, 256),
        ("sensor_init", TARGET_SENSOR, CMD_SENSOR_INIT, 2048),
        ("sensor_get_irq_type", TARGET_SENSOR, CMD_SENSOR_GET_IRQ_TYPE, 256),
        ("sensor_wakeup", TARGET_SENSOR, CMD_SENSOR_WAKEUP, 256),
        ("sensor_sleep", TARGET_SENSOR, CMD_SENSOR_SLEEP, 64),
        ("fpcore_gen_challenge", TARGET_FPCORE, CMD_FPCORE_GEN_CHALLENGE, 256),
    ]
    for label, target, cmd_id, pay_len in cmds:
        ret, orig, reset_flag, out_t, out_c, out_err = tee_invoke_g7(
            tee_fd, c_sess, req_id, req_mm, rsp_id, rsp_mm, pay_id, pay_mm, target, cmd_id, pay_len
        )
        print(f"{label}: ret={ret:#x} orig={orig:#x} reset={reset_flag} target={out_t} cmd={out_c} errno={out_err}")
        if cmd_id == CMD_SENSOR_DETECT and target == TARGET_SENSOR:
            s_type, c_type, width, height = struct.unpack_from("<4I", pay_mm, 48)
            print(f"  detect_raw[48:64]={pay_mm[48:64].hex()} sensor_type={s_type} chip_type={c_type:#x} geom={width}x{height}")
        elif cmd_id == CMD_SENSOR_INIT and target == TARGET_SENSOR:
            print(f"  init_raw[1080:1128]={pay_mm[1080:1128].hex()}")
            print(f"  init_raw[1192:1228]={pay_mm[1192:1228].hex()}")
        elif cmd_id == CMD_SENSOR_GET_IRQ_TYPE and target == TARGET_SENSOR:
            print(f"  irq_raw[48:56]={pay_mm[48:56].hex()}")
        elif cmd_id == CMD_FPCORE_GEN_CHALLENGE and target == TARGET_FPCORE:
            print(f"  chal_raw[48:56]={pay_mm[48:56].hex()}")

    ev_path = find_uinput_event_dev()
    if ev_path:
        ev_fd = os.open(ev_path, os.O_RDONLY | os.O_NONBLOCK)
        fcntl.ioctl(fp_fd, GF_IOC_INPUT_KEY_EVENT, struct.pack("<II", GF_KEY_CAMERA, 1))
        events = []
        r, _, _ = select.select([ev_fd], [], [], 0.2)
        while r:
            raw = os.read(ev_fd, 24)
            _sec, _usec, etype, ecode, eval_ = struct.unpack("<qqHHi", raw)
            events.append((etype, ecode, eval_))
            r, _, _ = select.select([ev_fd], [], [], 0.02)
        os.close(ev_fd)
        print(f"INPUT_EVENTS ({ev_path}): {events}")

    fcntl.ioctl(tee_fd, TEE_IOC_CLOSE_SESSION, struct.pack("<I", c_sess))
    fcntl.ioctl(priv_fd, TEE_IOC_CLOSE_SESSION, struct.pack("<I", p_sess))
    fcntl.ioctl(fp_fd, GF_IOC_DISABLE_IRQ)
    fcntl.ioctl(fp_fd, GF_IOC_DISABLE_POWER)
    for fd in (req_fd, rsp_fd, pay_fd, c_fd, p_fd, tee_fd, priv_fd, fp_fd):
        os.close(fd)
    nl.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

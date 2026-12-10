#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Self-recording evdev + Deck/Keel tap capture daemon for realme GT 2 Pro.

Reads /dev/input/event* (Synaptics TCM Oncell Touchscreen) WITHOUT EVIOCGRAB so
keel/libinput continues to receive all events undisturbed. Logs every raw evdev
event to human-readable (.log) and JSON-lines (.jsonl) transcripts, maps
subpixel ABS_MT coordinates onto the 1080x2412 panel, captures grim
screenshots before/after touch bursts, reads Deck/Keel D-Bus state and log
deltas, and records IRQ 140 (synaptics_tcm_report) increments.
"""

from __future__ import annotations

import ctypes
from datetime import datetime, timezone
import errno
import fcntl
import glob
import hashlib
import json
import os
import select
import shutil
import signal
import struct
import subprocess
import sys
import threading
import time
from typing import Any

DEVICE_MATCH = "Synaptics TCM Oncell Touchscreen"
FALLBACK_EVENT_DEV = "/dev/input/event2"
PANEL_WIDTH = 1080
PANEL_HEIGHT = 2412

LOG_PATH = os.environ.get("GT2PRO_TAP_LOG", "/root/cont63-tap-capture.log")
JSONL_PATH = os.environ.get("GT2PRO_TAP_JSONL", "/root/cont63-tap-capture.jsonl")
BASELINE_PNG = os.environ.get("GT2PRO_BASELINE_PNG", "/root/cont63-baseline.png")
AFTER_PNG = os.environ.get("GT2PRO_AFTER_PNG", "/root/cont63-after-tap.png")
PID_FILE = os.environ.get("GT2PRO_TAP_PID", "/run/gt2pro-tap-capture.pid")

KEEL_LOG = "/run/keel.log"
DECK_LOG = "/run/deck.log"

INPUT_EVENT = struct.Struct("<qqHHi")

EV_SYN = 0x00
EV_KEY = 0x01
EV_ABS = 0x03

EV_TYPE_NAMES = {
    EV_SYN: "EV_SYN",
    EV_KEY: "EV_KEY",
    EV_ABS: "EV_ABS",
}

SYN_CODE_NAMES = {
    0x00: "SYN_REPORT",
    0x01: "SYN_CONFIG",
    0x02: "SYN_MT_REPORT",
    0x03: "SYN_DROPPED",
}

KEY_CODE_NAMES = {
    0x145: "BTN_TOOL_FINGER",
    0x14A: "BTN_TOUCH",
}

ABS_CODE_NAMES = {
    0x00: "ABS_X",
    0x01: "ABS_Y",
    0x18: "ABS_PRESSURE",
    0x2F: "ABS_MT_SLOT",
    0x30: "ABS_MT_TOUCH_MAJOR",
    0x31: "ABS_MT_TOUCH_MINOR",
    0x32: "ABS_MT_WIDTH_MAJOR",
    0x33: "ABS_MT_WIDTH_MINOR",
    0x34: "ABS_MT_ORIENTATION",
    0x35: "ABS_MT_POSITION_X",
    0x36: "ABS_MT_POSITION_Y",
    0x37: "ABS_MT_TOOL_TYPE",
    0x38: "ABS_MT_BLOB_ID",
    0x39: "ABS_MT_TRACKING_ID",
    0x3A: "ABS_MT_PRESSURE",
}

ABS_MT_POSITION_X = 0x35
ABS_MT_POSITION_Y = 0x36
ABS_MT_TRACKING_ID = 0x39
BTN_TOUCH = 0x14A

KEEL_DEBUG_DOMAINS = [
    "phoc-seat",
    "phoc-input",
    "phoc-gesture",
    "phoc-gesture-single",
    "phoc-gesture-drag",
    "phoc-gesture-swipe",
]
DECK_DEBUG_DOMAINS = [
    "phosh-lockscreen",
    "phosh-lockscreen-manager",
    "phosh-lockscreen-unlocker",
    "phosh-screen-saver-manager",
    "phosh-home",
    "phosh-overview",
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def eviocgname(length: int) -> int:
    return (2 << 30) | (length << 16) | (ord("E") << 8) | 0x06


def eviocgabs(axis: int) -> int:
    return (2 << 30) | (24 << 16) | (ord("E") << 8) | (0x40 + axis)


def read_evdev_name(fd: int) -> str:
    buf = ctypes.create_string_buffer(256)
    fcntl.ioctl(fd, eviocgname(256), buf)
    return buf.value.decode("utf-8", errors="replace")


def read_evdev_abs(fd: int, axis: int) -> dict[str, int] | None:
    try:
        raw = fcntl.ioctl(fd, eviocgabs(axis), bytes(24))
    except OSError:
        return None
    val, mn, mx, fuzz, flat, res = struct.unpack("6i", raw)
    return {
        "value": val,
        "min": mn,
        "max": mx,
        "fuzz": fuzz,
        "flat": flat,
        "resolution": res,
    }


def find_touch_device() -> str | None:
    candidates = sorted(glob.glob("/dev/input/event*"))
    for path in candidates:
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        except OSError:
            continue
        try:
            name = read_evdev_name(fd)
            if DEVICE_MATCH in name:
                return path
        except OSError:
            pass
        finally:
            os.close(fd)
    if os.path.exists(FALLBACK_EVENT_DEV):
        return FALLBACK_EVENT_DEV
    return None


def read_touch_irq() -> dict[str, Any]:
    try:
        with open("/proc/interrupts", "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if "synaptics_tcm_report" not in line:
                    continue
                left, right = line.split(":", 1)
                tokens = right.split()
                counts: list[int] = []
                for tok in tokens:
                    if tok.isdigit():
                        counts.append(int(tok))
                    else:
                        break
                return {
                    "irq": left.strip(),
                    "total": sum(counts),
                    "per_cpu": counts,
                    "raw": line.strip(),
                }
    except OSError:
        pass
    return {"irq": None, "total": None, "per_cpu": [], "raw": None}


def find_deck_dbus_addr() -> tuple[int | None, str | None]:
    for entry in sorted(os.listdir("/proc")):
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/comm", "r", encoding="utf-8", errors="replace") as f:
                comm = f.read().strip()
            if comm != "deck":
                continue
            with open(f"/proc/{entry}/environ", "rb") as f:
                env_bytes = f.read()
            for item in env_bytes.split(b"\x00"):
                if item.startswith(b"DBUS_SESSION_BUS_ADDRESS="):
                    return int(entry), item.split(b"=", 1)[1].decode("utf-8", errors="replace")
        except OSError:
            continue
    return None, None


def run_cmd(cmd: list[str], env: dict[str, str] | None = None, timeout: float = 3.0) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return -1, "", str(exc)


def sha256_file(path: str) -> str | None:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def capture_grim(out_path: str) -> dict[str, Any]:
    env = os.environ.copy()
    env.setdefault("WAYLAND_DISPLAY", "wayland-0")
    if "XDG_RUNTIME_DIR" not in env:
        for candidate in ("/run/user/1000", "/run/user/0"):
            if os.path.exists(os.path.join(candidate, env["WAYLAND_DISPLAY"])):
                env["XDG_RUNTIME_DIR"] = candidate
                break
        else:
            env["XDG_RUNTIME_DIR"] = "/run/user/0"
    sock = os.path.join(env["XDG_RUNTIME_DIR"], env["WAYLAND_DISPLAY"])
    if not os.path.exists(sock):
        return {"ok": False, "path": out_path, "error": f"wayland socket missing: {sock}"}
    tmp_path = f"{out_path}.tmp"
    rc, _, err = run_cmd(["grim", tmp_path], env=env, timeout=5.0)
    if rc != 0 or not os.path.exists(tmp_path):
        return {"ok": False, "path": out_path, "error": err or f"grim rc={rc}"}
    os.replace(tmp_path, out_path)
    return {
        "ok": True,
        "path": out_path,
        "bytes": os.path.getsize(out_path),
        "sha256": sha256_file(out_path),
    }


def query_deck_dbus(dbus_addr: str | None) -> dict[str, Any]:
    if not dbus_addr:
        return {"available": False}
    env = os.environ.copy()
    env["DBUS_SESSION_BUS_ADDRESS"] = dbus_addr

    state: dict[str, Any] = {"available": True, "dbus_addr": dbus_addr}
    rc, out, err = run_cmd(
        [
            "gdbus", "call", "--session",
            "--dest", "org.gnome.ScreenSaver",
            "--object-path", "/org/gnome/ScreenSaver",
            "--method", "org.gnome.ScreenSaver.GetActive",
        ],
        env=env,
    )
    state["screensaver_active"] = out if rc == 0 else f"err:{err}"

    rc, out, err = run_cmd(
        [
            "gdbus", "call", "--session",
            "--dest", "org.gnome.ScreenSaver",
            "--object-path", "/org/gnome/ScreenSaver",
            "--method", "org.gnome.ScreenSaver.GetActiveTime",
        ],
        env=env,
    )
    state["screensaver_active_time"] = out if rc == 0 else f"err:{err}"

    rc, out, err = run_cmd(
        [
            "gdbus", "call", "--session",
            "--dest", "org.gnome.Shell",
            "--object-path", "/org/gnome/Shell",
            "--method", "org.freedesktop.DBus.Properties.Get",
            "org.gnome.Shell", "OverviewActive",
        ],
        env=env,
    )
    state["overview_active"] = out if rc == 0 else f"err:{err}"
    return state


def enable_debug_domains(dbus_addr: str | None) -> dict[str, Any]:
    if not dbus_addr:
        return {"ok": False, "reason": "no dbus_addr"}
    env = os.environ.copy()
    env["DBUS_SESSION_BUS_ADDRESS"] = dbus_addr
    keel_arg = "<[" + ", ".join(f"'{d}'" for d in KEEL_DEBUG_DOMAINS) + "]>"
    deck_arg = "<[" + ", ".join(f"'{d}'" for d in DECK_DEBUG_DOMAINS) + "]>"
    rc1, _, err1 = run_cmd(
        [
            "gdbus", "call", "--session",
            "--dest", "mobi.phosh.Phoc.DebugControl",
            "--object-path", "/mobi/phosh/Phoc/DebugControl",
            "--method", "org.freedesktop.DBus.Properties.Set",
            "mobi.phosh.Phoc.DebugControl", "LogDomains", keel_arg,
        ],
        env=env,
    )
    rc2, _, err2 = run_cmd(
        [
            "gdbus", "call", "--session",
            "--dest", "mobi.phosh.Shell.DebugControl",
            "--object-path", "/mobi/phosh/Shell/DebugControl",
            "--method", "org.freedesktop.DBus.Properties.Set",
            "mobi.phosh.Shell.DebugControl", "LogDomains", deck_arg,
        ],
        env=env,
    )
    return {
        "ok": rc1 == 0 and rc2 == 0,
        "keel_rc": rc1,
        "keel_err": err1,
        "deck_rc": rc2,
        "deck_err": err2,
    }


class LogTailer:
    def __init__(self, path: str) -> None:
        self.path = path
        self.offset = 0
        try:
            self.offset = os.path.getsize(path)
        except OSError:
            self.offset = 0

    def read_new_lines(self) -> list[str]:
        try:
            size = os.path.getsize(self.path)
        except OSError:
            return []
        if size < self.offset:
            self.offset = 0
        if size == self.offset:
            return []
        try:
            with open(self.path, "rb") as f:
                f.seek(self.offset)
                chunk = f.read(size - self.offset)
            self.offset += len(chunk)
            text = chunk.decode("utf-8", errors="replace")
            return [line for line in text.splitlines() if line.strip()]
        except OSError:
            return []


class TapCaptureDaemon:
    def __init__(self) -> None:
        self.stop_event = threading.Event()
        self.write_lock = threading.Lock()
        self.burst_lock = threading.Lock()
        self.log_f = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
        self.jsonl_f = open(JSONL_PATH, "a", encoding="utf-8", buffering=1)

        self.x_scale = PANEL_WIDTH / 5760.0
        self.y_scale = PANEL_HEIGHT / 12864.0
        self.baseline_irq_total: int | None = None
        self.last_irq_total: int | None = None
        self.baseline_png_sha256: str | None = None

        self.keel_tail = LogTailer(KEEL_LOG)
        self.deck_tail = LogTailer(DECK_LOG)

        self.dbus_proc: subprocess.Popen[str] | None = None
        self.dbus_addr: str | None = None
        self.deck_pid: int | None = None

        self.burst_seq = 0
        self.active_burst: dict[str, Any] | None = None
        self.burst_timer: threading.Timer | None = None

    def write_record(self, text_line: str | None, json_obj: dict[str, Any] | None) -> None:
        with self.write_lock:
            if text_line is not None:
                self.log_f.write(text_line + "\n")
                self.log_f.flush()
            if json_obj is not None:
                self.jsonl_f.write(json.dumps(json_obj, separators=(",", ":")) + "\n")
                self.jsonl_f.flush()

    def map_x(self, raw_x: int) -> float:
        return round(raw_x * self.x_scale, 2)

    def map_y(self, raw_y: int) -> float:
        return round(raw_y * self.y_scale, 2)

    def refresh_compositor_hooks(self, take_baseline: bool = False) -> None:
        pid, addr = find_deck_dbus_addr()
        if addr and (addr != self.dbus_addr or pid != self.deck_pid):
            self.deck_pid = pid
            self.dbus_addr = addr
            dbg = enable_debug_domains(addr)
            self.write_record(
                f"[{utc_now_iso()}] COMPOSITOR deck_pid={pid} dbus={addr} debug_domains={dbg}",
                {
                    "kind": "compositor_attach",
                    "ts_iso": utc_now_iso(),
                    "deck_pid": pid,
                    "dbus_addr": addr,
                    "debug_domains": dbg,
                },
            )
            self._start_dbus_monitor(addr)

        if take_baseline and self.baseline_png_sha256 is None:
            shot = capture_grim(BASELINE_PNG)
            if shot.get("ok"):
                self.baseline_png_sha256 = shot.get("sha256")
            dbus_state = query_deck_dbus(self.dbus_addr)
            irq = read_touch_irq()
            self.baseline_irq_total = irq["total"]
            self.last_irq_total = irq["total"]
            self.write_record(
                f"[{utc_now_iso()}] BASELINE irq140={irq['total']} grim={shot} dbus={dbus_state}",
                {
                    "kind": "baseline",
                    "ts_iso": utc_now_iso(),
                    "irq": irq,
                    "grim": shot,
                    "dbus": dbus_state,
                },
            )

    def _start_dbus_monitor(self, addr: str) -> None:
        if self.dbus_proc is not None:
            try:
                self.dbus_proc.terminate()
                self.dbus_proc.wait(timeout=1.0)
            except (OSError, subprocess.SubprocessError):
                pass
            self.dbus_proc = None

        env = os.environ.copy()
        env["DBUS_SESSION_BUS_ADDRESS"] = addr
        try:
            proc = subprocess.Popen(
                [
                    "dbus-monitor",
                    "--session",
                    "interface='org.gnome.ScreenSaver'",
                    "interface='org.freedesktop.DBus.Properties',member='PropertiesChanged'",
                ],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
        except OSError:
            return
        self.dbus_proc = proc

        def reader() -> None:
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                if self.stop_event.is_set():
                    break
                line = raw_line.rstrip("\n")
                if any(
                    kw in line
                    for kw in (
                        "ActiveChanged",
                        "WakeUpScreen",
                        "OverviewActive",
                        "ScreenSaver",
                        "org.gnome.Shell",
                    )
                ):
                    ts = utc_now_iso()
                    self.write_record(
                        f"[{ts}] DBUS_SIG {line.strip()}",
                        {"kind": "dbus_signal", "ts_iso": ts, "line": line.strip()},
                    )

        t = threading.Thread(target=reader, daemon=True)
        t.start()

    def _schedule_finalize(self, seq: int, delay: float) -> None:
        if self.burst_timer is not None:
            self.burst_timer.cancel()
        timer = threading.Timer(delay, self._finalize_burst, args=(seq,))
        timer.daemon = True
        timer.start()
        self.burst_timer = timer

    def _finalize_burst(self, seq: int) -> None:
        with self.burst_lock:
            burst = self.active_burst
            if burst is None or burst["seq"] != seq:
                return
            self.active_burst = None
            self.burst_timer = None

        self.refresh_compositor_hooks(take_baseline=False)
        irq = read_touch_irq()
        irq_delta_prev = (
            None
            if irq["total"] is None or self.last_irq_total is None
            else irq["total"] - self.last_irq_total
        )
        irq_delta_base = (
            None
            if irq["total"] is None or self.baseline_irq_total is None
            else irq["total"] - self.baseline_irq_total
        )
        self.last_irq_total = irq["total"]

        after_seq_path = AFTER_PNG.replace(".png", f"-{seq}.png")
        shot = capture_grim(after_seq_path)
        if shot.get("ok"):
            shutil.copyfile(after_seq_path, AFTER_PNG)
        screen_changed = (
            bool(shot.get("ok"))
            and self.baseline_png_sha256 is not None
            and shot.get("sha256") != self.baseline_png_sha256
        )

        dbus_state = query_deck_dbus(self.dbus_addr)
        keel_lines = self.keel_tail.read_new_lines()
        deck_lines = self.deck_tail.read_new_lines()

        xs = burst["xs"]
        ys = burst["ys"]
        mapped_xs = [self.map_x(x) for x in xs]
        mapped_ys = [self.map_y(y) for y in ys]

        summary = {
            "kind": "tap_summary",
            "ts_iso": utc_now_iso(),
            "seq": seq,
            "started_ts_iso": burst["started_ts_iso"],
            "event_count": burst["event_count"],
            "syn_report_count": burst["syn_report_count"],
            "raw_x": xs,
            "raw_y": ys,
            "panel_x": mapped_xs,
            "panel_y": mapped_ys,
            "x_range_raw": [min(xs), max(xs)] if xs else None,
            "y_range_raw": [min(ys), max(ys)] if ys else None,
            "x_range_panel": [min(mapped_xs), max(mapped_xs)] if mapped_xs else None,
            "y_range_panel": [min(mapped_ys), max(mapped_ys)] if mapped_ys else None,
            "irq": irq,
            "irq_delta_prev": irq_delta_prev,
            "irq_delta_baseline": irq_delta_base,
            "baseline_png_sha256": self.baseline_png_sha256,
            "after_grim": shot,
            "screen_changed": screen_changed,
            "dbus": dbus_state,
            "keel_log_new": keel_lines[-30:],
            "deck_log_new": deck_lines[-30:],
        }

        coord_str = (
            f"raw_x={summary['x_range_raw']} raw_y={summary['y_range_raw']} "
            f"panel_x={summary['x_range_panel']} panel_y={summary['y_range_panel']}"
        )
        self.write_record(
            (
                f"[{summary['ts_iso']}] TAP_SUMMARY seq={seq} events={burst['event_count']} "
                f"syn={burst['syn_report_count']} {coord_str} "
                f"irq_total={irq['total']} (delta_prev={irq_delta_prev}, delta_base={irq_delta_base}) "
                f"screen_changed={screen_changed} after_sha={shot.get('sha256')} "
                f"dbus={dbus_state} keel_new={len(keel_lines)} deck_new={len(deck_lines)}"
            ),
            summary,
        )
        for line in keel_lines[-15:]:
            self.write_record(f"  [keel.log] {line}", None)
        for line in deck_lines[-15:]:
            self.write_record(f"  [deck.log] {line}", None)

    def handle_event(self, ev_sec: int, ev_usec: int, ev_type: int, ev_code: int, ev_value: int) -> None:
        ts_iso = utc_now_iso()
        type_name = EV_TYPE_NAMES.get(ev_type, f"EV_0x{ev_type:02x}")
        if ev_type == EV_SYN:
            code_name = SYN_CODE_NAMES.get(ev_code, f"SYN_0x{ev_code:02x}")
        elif ev_type == EV_KEY:
            code_name = KEY_CODE_NAMES.get(ev_code, f"KEY_0x{ev_code:03x}")
        elif ev_type == EV_ABS:
            code_name = ABS_CODE_NAMES.get(ev_code, f"ABS_0x{ev_code:02x}")
        else:
            code_name = f"CODE_0x{ev_code:02x}"

        extra = ""
        record: dict[str, Any] = {
            "kind": "evdev",
            "ts_iso": ts_iso,
            "ev_sec": ev_sec,
            "ev_usec": ev_usec,
            "type": ev_type,
            "type_name": type_name,
            "code": ev_code,
            "code_name": code_name,
            "value": ev_value,
        }

        if ev_type == EV_ABS and ev_code == ABS_MT_POSITION_X:
            px = self.map_x(ev_value)
            record["panel_x"] = px
            extra = f" (panel_x={px:.2f}/{PANEL_WIDTH})"
        elif ev_type == EV_ABS and ev_code == ABS_MT_POSITION_Y:
            py = self.map_y(ev_value)
            record["panel_y"] = py
            extra = f" (panel_y={py:.2f}/{PANEL_HEIGHT})"

        self.write_record(
            f"[{ts_iso}] {ev_sec}.{ev_usec:06d} {type_name} {code_name} value={ev_value}{extra}",
            record,
        )

        with self.burst_lock:
            if self.active_burst is None:
                self.burst_seq += 1
                self.active_burst = {
                    "seq": self.burst_seq,
                    "started_ts_iso": ts_iso,
                    "event_count": 0,
                    "syn_report_count": 0,
                    "xs": [],
                    "ys": [],
                    "release_seen": False,
                }
            burst = self.active_burst
            burst["event_count"] += 1
            if ev_type == EV_ABS and ev_code == ABS_MT_POSITION_X:
                burst["xs"].append(ev_value)
            elif ev_type == EV_ABS and ev_code == ABS_MT_POSITION_Y:
                burst["ys"].append(ev_value)
            elif (ev_type == EV_KEY and ev_code == BTN_TOUCH and ev_value == 0) or (
                ev_type == EV_ABS and ev_code == ABS_MT_TRACKING_ID and ev_value == -1
            ):
                burst["release_seen"] = True

            if ev_type == EV_SYN and ev_code == 0:
                burst["syn_report_count"] += 1
                delay = 0.8 if burst["release_seen"] else 1.2
                self._schedule_finalize(burst["seq"], delay)
            else:
                self._schedule_finalize(burst["seq"], 1.5)

    def run(self) -> int:
        os.makedirs(os.path.dirname(PID_FILE), exist_ok=True)
        with open(PID_FILE, "w", encoding="utf-8") as f:
            f.write(f"{os.getpid()}\n")

        dev_path: str | None = None
        while not self.stop_event.is_set():
            dev_path = find_touch_device()
            if dev_path:
                break
            time.sleep(0.5)

        if not dev_path:
            return 1

        fd = os.open(dev_path, os.O_RDONLY | os.O_NONBLOCK)
        try:
            name = read_evdev_name(fd)
            abs_x = read_evdev_abs(fd, ABS_MT_POSITION_X)
            abs_y = read_evdev_abs(fd, ABS_MT_POSITION_Y)
            if abs_x and abs_x["max"] > 0:
                self.x_scale = PANEL_WIDTH / float(abs_x["max"] + 1)
            if abs_y and abs_y["max"] > 0:
                self.y_scale = PANEL_HEIGHT / float(abs_y["max"] + 1)

            self.write_record(
                (
                    f"[{utc_now_iso()}] ARMED pid={os.getpid()} dev={dev_path} name={name!r} "
                    f"abs_x={abs_x} abs_y={abs_y} scale=({self.x_scale:.6f},{self.y_scale:.6f})"
                ),
                {
                    "kind": "armed",
                    "ts_iso": utc_now_iso(),
                    "pid": os.getpid(),
                    "device": dev_path,
                    "name": name,
                    "abs_x": abs_x,
                    "abs_y": abs_y,
                    "x_scale": self.x_scale,
                    "y_scale": self.y_scale,
                },
            )

            last_hook_attempt = 0.0
            while not self.stop_event.is_set():
                now = time.monotonic()
                if (self.baseline_png_sha256 is None or self.dbus_addr is None) and (now - last_hook_attempt >= 2.0):
                    last_hook_attempt = now
                    self.refresh_compositor_hooks(take_baseline=True)

                rlist, _, _ = select.select([fd], [], [], 0.5)
                if not rlist:
                    continue
                while True:
                    try:
                        buf = os.read(fd, INPUT_EVENT.size * 64)
                    except OSError as exc:
                        if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                            break
                        raise
                    if not buf:
                        break
                    for offset in range(0, len(buf) - (len(buf) % INPUT_EVENT.size), INPUT_EVENT.size):
                        ev_sec, ev_usec, ev_type, ev_code, ev_value = INPUT_EVENT.unpack_from(buf, offset)
                        self.handle_event(ev_sec, ev_usec, ev_type, ev_code, ev_value)
        finally:
            os.close(fd)
            if self.burst_timer is not None:
                self.burst_timer.cancel()
            if self.dbus_proc is not None:
                try:
                    self.dbus_proc.terminate()
                except OSError:
                    pass
            try:
                os.unlink(PID_FILE)
            except OSError:
                pass
            self.log_f.close()
            self.jsonl_f.close()
        return 0


def main() -> int:
    daemon = TapCaptureDaemon()

    def handle_sig(_signum: int, _frame: Any) -> None:
        daemon.stop_event.set()

    signal.signal(signal.SIGTERM, handle_sig)
    signal.signal(signal.SIGINT, handle_sig)
    return daemon.run()


if __name__ == "__main__":
    sys.exit(main())

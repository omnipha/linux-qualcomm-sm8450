#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Route 2 user-space gyro-based EIS prototype for realme GT 2 Pro (SM8450).

Captures or consumes a concurrent main-camera V4L2 stream (imx766 4096x3072 pRAA
with ts-monotonic, ts-src-eof) and SLPI BMI26X gyroscope stream (ssccli -v
Qmi-DEBUG msg_id=1025 19.2 MHz QTimer ticks), aligns both onto CLOCK_MONOTONIC,
integrates gyro angular rates up to each frame timestamp, removes a zero-phase
low-pass reference trajectory, warps frames around the frame center within the
crop margin, encodes stabilization-off vs stabilization-on comparison videos via
GStreamer (or ffmpeg when installed), and measures inter-frame optical shift.
"""

from __future__ import annotations

import argparse
import csv
import ctypes
import json
import math
import os
import re
import shutil
import signal
import struct
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

QTIMER_HZ = 19_200_000.0
DEFAULT_SRC_W = 4096
DEFAULT_SRC_H = 3072
DEFAULT_STRIDE_PRAA = 5120
DEFAULT_SIZEIMAGE_PRAA = 15_728_640

REPO_TOOLS_DIR = Path(__file__).resolve().parent
WARP_C_PATH = REPO_TOOLS_DIR / "gt2pro_eis_warp.c"

_HEX_RE = re.compile(r"value\s*=\s*([0-9A-Fa-f:]+)")
_V4L2_DQBUF_RE = re.compile(
    r"cap dqbuf:\s*\d+\s+seq:\s*(\d+)\s+bytesused:\s*(\d+)\s+ts:\s*([0-9]+\.[0-9]+)"
)
_CLOCK_LINE_RE = re.compile(
    r"sample=(\d+)\s+cntfrq=(\d+)\s+cntvct_before=(\d+)\s+cntvct_after=(\d+)\s+"
    r"mono=([0-9]+\.[0-9]+)\s+boot=([0-9]+\.[0-9]+)\s+raw=([0-9]+\.[0-9]+)\s+real=([0-9]+\.[0-9]+)"
)


class ClockSnapshotStruct(ctypes.Structure):
    _fields_ = [
        ("cntfrq", ctypes.c_uint64),
        ("cntvct_before", ctypes.c_uint64),
        ("cntvct_after", ctypes.c_uint64),
        ("mono_ns", ctypes.c_int64),
        ("mono_raw_ns", ctypes.c_int64),
        ("boottime_ns", ctypes.c_int64),
        ("realtime_ns", ctypes.c_int64),
    ]


@dataclass
class ClockSample:
    phase: str
    sample: int
    cntfrq: int
    cntvct_before: int
    cntvct_after: int
    mono_s: float
    boot_s: float
    raw_s: float
    real_s: float

    @property
    def cntvct_mid_s(self) -> float:
        return 0.5 * (self.cntvct_before + self.cntvct_after) / float(self.cntfrq)

    @property
    def qtimer_minus_mono_s(self) -> float:
        return self.cntvct_mid_s - self.mono_s


@dataclass
class GyroSample:
    idx: int
    ticks: int
    t_qtimer_s: float
    t_mono_s: float
    gx: float
    gy: float
    gz: float


@dataclass
class FrameSample:
    seq: int
    bytesused: int
    t_eof_mono_s: float


def load_warp_lib() -> ctypes.CDLL:
    """Compile (if needed) and load the C image/clock helper shared library."""
    cache_dir = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "gt2pro_eis"
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        so_path = cache_dir / "libgt2pro_eis_warp.so"
    except OSError:
        so_path = Path(f"/tmp/libgt2pro_eis_warp_{os.getuid()}.so")

    need_build = (not so_path.exists()) or (
        WARP_C_PATH.stat().st_mtime > so_path.stat().st_mtime
    )
    if need_build:
        cc = shutil.which("gcc") or shutil.which("clang") or shutil.which("cc")
        if not cc:
            raise RuntimeError("No C compiler (gcc/clang/cc) found to build gt2pro_eis_warp.c")
        tmp_so = so_path.with_suffix(".so.tmp")
        subprocess.run(
            [cc, "-O3", "-Wall", "-Wextra", "-shared", "-fPIC", str(WARP_C_PATH), "-lm", "-o", str(tmp_so)],
            check=True,
        )
        os.replace(tmp_so, so_path)

    lib = ctypes.CDLL(str(so_path))
    lib.eis_read_clock_snapshot.argtypes = [ctypes.POINTER(ClockSnapshotStruct)]
    lib.eis_read_clock_snapshot.restype = ctypes.c_int

    lib.eis_unpack_praa_to_rgb24_2x2.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_float,
    ]
    lib.eis_unpack_praa_to_rgb24_2x2.restype = ctypes.c_int

    lib.eis_warp_rgb24_affine.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_double,
        ctypes.c_double,
        ctypes.c_double,
        ctypes.c_double,
    ]
    lib.eis_warp_rgb24_affine.restype = ctypes.c_int

    lib.eis_estimate_interframe_shift.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
    ]
    lib.eis_estimate_interframe_shift.restype = ctypes.c_int
    return lib


def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    val = 0
    shift = 0
    while pos < len(buf):
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7
    raise ValueError("Truncated protobuf varint")


def _iter_pb_fields(buf: bytes) -> Iterable[tuple[int, int, bytes | int]]:
    pos = 0
    while pos < len(buf):
        tag, pos = _read_varint(buf, pos)
        field_num = tag >> 3
        wire = tag & 0x7
        if wire == 0:
            v, pos = _read_varint(buf, pos)
            yield field_num, wire, v
        elif wire == 1:
            v = int.from_bytes(buf[pos : pos + 8], "little")
            pos += 8
            yield field_num, wire, v
        elif wire == 2:
            ln, pos = _read_varint(buf, pos)
            v = buf[pos : pos + ln]
            pos += ln
            yield field_num, wire, v
        elif wire == 5:
            v = int.from_bytes(buf[pos : pos + 4], "little")
            pos += 4
            yield field_num, wire, v
        else:
            raise ValueError(f"Unsupported protobuf wire type {wire}")


def parse_clocks_log(path: Path) -> list[ClockSample]:
    samples: list[ClockSample] = []
    phase = "PRE"
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if s.startswith("# PRE"):
            phase = "PRE"
            continue
        if s.startswith("# POST"):
            phase = "POST"
            continue
        m = _CLOCK_LINE_RE.search(s)
        if not m:
            continue
        samples.append(
            ClockSample(
                phase=phase,
                sample=int(m.group(1)),
                cntfrq=int(m.group(2)),
                cntvct_before=int(m.group(3)),
                cntvct_after=int(m.group(4)),
                mono_s=float(m.group(5)),
                boot_s=float(m.group(6)),
                raw_s=float(m.group(7)),
                real_s=float(m.group(8)),
            )
        )
    if not samples:
        raise ValueError(f"No clock snapshot samples parsed from {path}")
    return samples


def make_qtimer_to_mono_mapper(clock_samples: list[ClockSample]):
    pre = [c for c in clock_samples if c.phase == "PRE" and c.sample >= 1] or [
        c for c in clock_samples if c.phase == "PRE"
    ]
    post = [c for c in clock_samples if c.phase == "POST" and c.sample >= 1] or [
        c for c in clock_samples if c.phase == "POST"
    ]
    t0 = sum(c.cntvct_mid_s for c in pre) / len(pre)
    off0 = sum(c.qtimer_minus_mono_s for c in pre) / len(pre)
    if post:
        t1 = sum(c.cntvct_mid_s for c in post) / len(post)
        off1 = sum(c.qtimer_minus_mono_s for c in post) / len(post)
    else:
        t1, off1 = t0, off0

    def map_fn(t_qtimer_s: float) -> float:
        if abs(t1 - t0) < 1e-6:
            off = off0
        else:
            alpha = (t_qtimer_s - t0) / (t1 - t0)
            alpha = max(0.0, min(1.0, alpha))
            off = off0 + alpha * (off1 - off0)
        return t_qtimer_s - off

    return map_fn


def parse_ssccli_gyro_log(path: Path, qtimer_to_mono) -> list[GyroSample]:
    """Decode msg_id=1025 protobuf gyro samples from ssccli -v Qmi-DEBUG log."""
    samples: list[GyroSample] = []
    idx = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = _HEX_RE.search(line)
        if not m:
            continue
        raw = bytes(int(tok, 16) for tok in m.group(1).split(":"))
        if len(raw) < 4:
            continue
        pb_len = int.from_bytes(raw[:2], "little")
        if pb_len + 2 != len(raw):
            continue
        pb = raw[2:]
        try:
            for fnum, wire, val in _iter_pb_fields(pb):
                if fnum != 2 or wire != 2:
                    continue
                msg_id = None
                ts_ticks = None
                payload = None
                for ef, ew, ev in _iter_pb_fields(val):
                    if ef == 1 and ew == 5:
                        msg_id = int(ev)
                    elif ef == 2 and ew == 1:
                        ts_ticks = int(ev)
                    elif ef == 3 and ew == 2:
                        payload = ev
                if msg_id == 1025 and ts_ticks is not None and isinstance(payload, (bytes, bytearray)):
                    xyz = None
                    for pf, pw, pv in _iter_pb_fields(payload):
                        if pf == 1 and pw == 2 and len(pv) >= 12:
                            xyz = struct.unpack("<3f", pv[:12])
                            break
                    if xyz is not None:
                        t_qt = float(ts_ticks) / QTIMER_HZ
                        samples.append(
                            GyroSample(
                                idx=idx,
                                ticks=ts_ticks,
                                t_qtimer_s=t_qt,
                                t_mono_s=qtimer_to_mono(t_qt),
                                gx=xyz[0],
                                gy=xyz[1],
                                gz=xyz[2],
                            )
                        )
                        idx += 1
        except ValueError:
            continue
    if len(samples) < 2:
        raise ValueError(f"Expected >=2 msg_id=1025 gyro samples in {path}, got {len(samples)}")
    samples.sort(key=lambda s: s.ticks)
    return samples


def parse_v4l2_log(path: Path) -> list[FrameSample]:
    frames: list[FrameSample] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = _V4L2_DQBUF_RE.search(line)
        if not m:
            continue
        frames.append(
            FrameSample(
                seq=int(m.group(1)),
                bytesused=int(m.group(2)),
                t_eof_mono_s=float(m.group(3)),
            )
        )
    if not frames:
        raise ValueError(f"No dqbuf frame entries parsed from {path}")
    return frames


def integrate_gyro_to_frames(
    gyro: list[GyroSample],
    frame_times_s: list[float],
    bias_mode: str = "mean",
) -> list[tuple[float, float, float]]:
    """Trapezoidally integrate gyro (gx, gy, gz) up to each frame timestamp."""
    if len(gyro) < 2:
        raise ValueError("Need at least 2 gyro samples for integration")

    if bias_mode == "mean":
        bx = sum(s.gx for s in gyro) / len(gyro)
        by = sum(s.gy for s in gyro) / len(gyro)
        bz = sum(s.gz for s in gyro) / len(gyro)
    elif bias_mode == "none":
        bx = by = bz = 0.0
    else:
        raise ValueError(f"Unknown bias_mode: {bias_mode}")

    # Build cumulative integrated angle array at each gyro timestamp
    n_g = len(gyro)
    cum_x = [0.0] * n_g
    cum_y = [0.0] * n_g
    cum_z = [0.0] * n_g
    for i in range(1, n_g):
        dt = gyro[i].t_mono_s - gyro[i - 1].t_mono_s
        if dt < 0.0:
            dt = 0.0
        cum_x[i] = cum_x[i - 1] + 0.5 * ((gyro[i - 1].gx - bx) + (gyro[i].gx - bx)) * dt
        cum_y[i] = cum_y[i - 1] + 0.5 * ((gyro[i - 1].gy - by) + (gyro[i].gy - by)) * dt
        cum_z[i] = cum_z[i - 1] + 0.5 * ((gyro[i - 1].gz - bz) + (gyro[i].gz - bz)) * dt

    # Evaluate integrated angle at each frame timestamp by quadratic/linear interpolation
    # using the piecewise-linear gyro rate inside the bracketing interval.
    out: list[tuple[float, float, float]] = []
    gi = 0
    for tf in frame_times_s:
        if tf <= gyro[0].t_mono_s:
            out.append((cum_x[0], cum_y[0], cum_z[0]))
            continue
        if tf >= gyro[-1].t_mono_s:
            out.append((cum_x[-1], cum_y[-1], cum_z[-1]))
            continue
        while gi + 1 < n_g and gyro[gi + 1].t_mono_s < tf:
            gi += 1
        t0 = gyro[gi].t_mono_s
        t1 = gyro[gi + 1].t_mono_s
        span = t1 - t0
        if span <= 1e-12:
            out.append((cum_x[gi], cum_y[gi], cum_z[gi]))
            continue
        u = (tf - t0) / span
        dt_part = tf - t0
        # Rate at tf = r0 + u * (r1 - r0)
        rx0, ry0, rz0 = gyro[gi].gx - bx, gyro[gi].gy - by, gyro[gi].gz - bz
        rx1, ry1, rz1 = gyro[gi + 1].gx - bx, gyro[gi + 1].gy - by, gyro[gi + 1].gz - bz
        rxf = rx0 + u * (rx1 - rx0)
        ryf = ry0 + u * (ry1 - ry0)
        rzf = rz0 + u * (rz1 - rz0)
        out.append(
            (
                cum_x[gi] + 0.5 * (rx0 + rxf) * dt_part,
                cum_y[gi] + 0.5 * (ry0 + ryf) * dt_part,
                cum_z[gi] + 0.5 * (rz0 + rzf) * dt_part,
            )
        )
    return out


def gaussian_smooth_1d(vals: list[float], sigma_samples: float) -> list[float]:
    """Zero-phase symmetric Gaussian low-pass filter with reflected boundaries."""
    n = len(vals)
    if n <= 1 or sigma_samples <= 0.0:
        return list(vals)
    radius = max(1, int(math.ceil(3.0 * sigma_samples)))
    weights = [math.exp(-0.5 * (k / sigma_samples) ** 2) for k in range(-radius, radius + 1)]
    wsum = sum(weights)
    weights = [w / wsum for w in weights]

    def get_reflected(idx: int) -> float:
        while idx < 0 or idx >= n:
            if idx < 0:
                idx = -idx
            if idx >= n:
                idx = 2 * n - 2 - idx
        return vals[idx]

    out = [0.0] * n
    for i in range(n):
        acc = 0.0
        for k, w in enumerate(weights, start=-radius):
            acc += w * get_reflected(i + k)
        out[i] = acc
    return out


def parse_gyro_map(spec: str):
    """Parse axis mapping spec like 'dx=-y:1.0,dy=-x:1.0,rot=-z:1.0'."""
    axes = {"x": 0, "y": 1, "z": 2}
    result = {}
    for part in spec.split(","):
        k, v = part.strip().split("=")
        v = v.strip()
        sign = 1.0
        if v[0] in "+-":
            if v[0] == "-":
                sign = -1.0
            v = v[1:]
        if ":" in v:
            ax_name, gain_s = v.split(":", 1)
            gain = float(gain_s)
        else:
            ax_name, gain = v, 1.0
        if ax_name not in axes:
            raise ValueError(f"Invalid gyro axis '{ax_name}' in '{spec}'")
        result[k.strip()] = (axes[ax_name], sign * gain)
    for req in ("dx", "dy", "rot"):
        if req not in result:
            raise ValueError(f"Missing '{req}' in gyro-map '{spec}'")
    return result


class VideoWriter:
    """Encode RGB24 frames into a video file via GStreamer or ffmpeg."""

    def __init__(self, path: Path, width: int, height: int, fps: float, backend: str = "auto"):
        self.path = path
        self.width = width
        self.height = height
        self.fps = fps
        self.backend = self._pick_backend(backend)
        self._proc = None
        self._pipeline = None
        self._appsrc = None
        self._frame_idx = 0
        self._fps_num = max(1, int(round(fps * 1000)))
        self._fps_den = 1000
        self._frame_dur_ns = int(round(1e9 / fps))

        if self.backend == "ffmpeg":
            self._open_ffmpeg()
        else:
            self._open_gstreamer()

    @staticmethod
    def _pick_backend(backend: str) -> str:
        if backend == "auto":
            if shutil.which("ffmpeg"):
                return "ffmpeg"
            return "gstreamer"
        return backend

    def _open_ffmpeg(self) -> None:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError("ffmpeg binary not found in PATH")
        cmd = [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{self.width}x{self.height}",
            "-r",
            f"{self.fps:.6f}",
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            str(self.path),
        ]
        self._proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    def _open_gstreamer(self) -> None:
        import gi

        gi.require_version("Gst", "1.0")
        from gi.repository import Gst

        Gst.init(None)
        ext = self.path.suffix.lower()
        if ext in (".webm", ".mkv"):
            enc = (
                "vp8enc target-bitrate=6000000 deadline=1 cpu-used=4 "
                "! webmmux"
            )
            if ext == ".mkv":
                enc = "vp8enc target-bitrate=6000000 deadline=1 cpu-used=4 ! matroskamux"
        elif ext == ".avi":
            enc = "jpegenc quality=92 ! avimux"
        else:
            raise ValueError(
                f"GStreamer backend supports .webm/.mkv/.avi (got '{ext}'); install ffmpeg for .mp4"
            )

        pipe_str = (
            f"appsrc name=src is-live=false format=time "
            f"caps=video/x-raw,format=RGB,width={self.width},height={self.height},"
            f"framerate={self._fps_num}/{self._fps_den} "
            f"! videoconvert ! video/x-raw,format=I420 "
            f"! {enc} ! filesink location={str(self.path)}"
        )
        self._Gst = Gst
        self._pipeline = Gst.parse_launch(pipe_str)
        self._appsrc = self._pipeline.get_by_name("src")
        ret = self._pipeline.set_state(Gst.State.PLAYING)
        if ret == Gst.StateChangeReturn.FAILURE:
            raise RuntimeError(f"Failed to start GStreamer pipeline for {self.path}")

    def write_frame(self, rgb_bytes: bytes | ctypes.Array) -> None:
        raw = bytes(rgb_bytes)
        if self.backend == "ffmpeg":
            assert self._proc is not None and self._proc.stdin is not None
            self._proc.stdin.write(raw)
        else:
            buf = self._Gst.Buffer.new_wrapped(raw)
            buf.pts = self._frame_idx * self._frame_dur_ns
            buf.duration = self._frame_dur_ns
            flow = self._appsrc.emit("push-buffer", buf)
            if flow != self._Gst.FlowReturn.OK:
                raise RuntimeError(f"GStreamer push-buffer failed: {flow}")
        self._frame_idx += 1

    def close(self) -> None:
        if self.backend == "ffmpeg":
            assert self._proc is not None
            if self._proc.stdin:
                self._proc.stdin.close()
            rc = self._proc.wait()
            if rc != 0:
                raise RuntimeError(f"ffmpeg exited with code {rc}")
        else:
            self._appsrc.emit("end-of-stream")
            bus = self._pipeline.get_bus()
            msg = bus.timed_pop_filtered(
                30 * self._Gst.SECOND,
                self._Gst.MessageType.EOS | self._Gst.MessageType.ERROR,
            )
            if msg and msg.type == self._Gst.MessageType.ERROR:
                err, dbg = msg.parse_error()
                self._pipeline.set_state(self._Gst.State.NULL)
                raise RuntimeError(f"GStreamer error: {err} ({dbg})")
            self._pipeline.set_state(self._Gst.State.NULL)


def run_stabilize(
    frames_path: Path,
    v4l2_log: Path,
    gyro_log: Path,
    clocks_log: Path,
    out_dir: Path,
    pixfmt: str = "praa",
    src_w: int = DEFAULT_SRC_W,
    src_h: int = DEFAULT_SRC_H,
    src_stride: int = DEFAULT_STRIDE_PRAA,
    out_w: int = 1920,
    out_h: int = 1080,
    zoom: float = 1.15,
    focal_px: float = 1384.0,
    smooth_sigma_s: float = 0.5,
    exposure_offset_ms: float = -16.6,
    bias_mode: str = "mean",
    gyro_map_spec: str = "dx=-y:1.0,dy=-x:1.0,rot=-z:1.0",
    black_level: int = 16,
    gain: float = 1.0,
    video_ext: str = ".webm",
    encoder: str = "auto",
    max_frames: int = 0,
) -> dict:
    lib = load_warp_lib()
    out_dir.mkdir(parents=True, exist_ok=True)

    clocks = parse_clocks_log(clocks_log)
    qtimer_to_mono = make_qtimer_to_mono_mapper(clocks)
    gyro = parse_ssccli_gyro_log(gyro_log, qtimer_to_mono)
    frames = parse_v4l2_log(v4l2_log)
    if max_frames > 0:
        frames = frames[:max_frames]

    n_frames = len(frames)
    duration_s = frames[-1].t_eof_mono_s - frames[0].t_eof_mono_s
    fps = (n_frames - 1) / duration_s if duration_s > 0 and n_frames > 1 else 30.0

    # Target exposure midpoint relative to ts-src-eof
    frame_target_times = [f.t_eof_mono_s + exposure_offset_ms * 1e-3 for f in frames]
    angles = integrate_gyro_to_frames(gyro, frame_target_times, bias_mode=bias_mode)

    sigma_frames = smooth_sigma_s * fps
    ref_x = gaussian_smooth_1d([a[0] for a in angles], sigma_frames)
    ref_y = gaussian_smooth_1d([a[1] for a in angles], sigma_frames)
    ref_z = gaussian_smooth_1d([a[2] for a in angles], sigma_frames)

    gmap = parse_gyro_map(gyro_map_spec)

    if pixfmt == "praa":
        work_w = src_w // 2
        work_h = src_h // 2
        raw_frame_bytes = src_stride * src_h
    elif pixfmt == "rgb24":
        work_w = src_w
        work_h = src_h
        raw_frame_bytes = src_w * src_h * 3
    else:
        raise ValueError(f"Unsupported pixfmt: {pixfmt}")

    inv_scale = 1.0 / zoom
    half_foot_w = 0.5 * (out_w - 1) * inv_scale
    half_foot_h = 0.5 * (out_h - 1) * inv_scale
    work_cx = 0.5 * (work_w - 1)
    work_cy = 0.5 * (work_h - 1)

    off_video = out_dir / f"stabilization-off{video_ext}"
    on_video = out_dir / f"stabilization-on{video_ext}"
    writer_off = VideoWriter(off_video, out_w, out_h, fps, backend=encoder)
    writer_on = VideoWriter(on_video, out_w, out_h, fps, backend=encoder)

    work_buf = (ctypes.c_uint8 * (work_w * work_h * 3))()
    off_buf = (ctypes.c_uint8 * (out_w * out_h * 3))()
    on_buf = (ctypes.c_uint8 * (out_w * out_h * 3))()
    prev_off_buf = (ctypes.c_uint8 * (out_w * out_h * 3))()
    prev_on_buf = (ctypes.c_uint8 * (out_w * out_h * 3))()

    c_dx = ctypes.c_double()
    c_dy = ctypes.c_double()
    c_m0 = ctypes.c_double()
    c_mb = ctypes.c_double()

    shifts_off: list[float] = []
    shifts_on: list[float] = []
    mad_off: list[float] = []
    mad_on: list[float] = []
    clamped_frames = 0
    aligned_rows = []

    raw_file_size = frames_path.stat().st_size
    expected_bytes = raw_frame_bytes * n_frames
    if raw_file_size < expected_bytes:
        raise ValueError(
            f"{frames_path} size {raw_file_size} B < expected {expected_bytes} B for {n_frames} frames"
        )

    with frames_path.open("rb") as fh:
        for i, fr in enumerate(frames):
            raw_bytes = fh.read(raw_frame_bytes)
            if len(raw_bytes) != raw_frame_bytes:
                raise EOFError(f"Short read at frame {i}")
            raw_arr = (ctypes.c_uint8 * raw_frame_bytes).from_buffer_copy(raw_bytes)

            if pixfmt == "praa":
                rc = lib.eis_unpack_praa_to_rgb24_2x2(
                    raw_arr, src_w, src_h, src_stride, work_buf, black_level, ctypes.c_float(gain)
                )
                if rc != 0:
                    raise RuntimeError(f"eis_unpack_praa_to_rgb24_2x2 failed at frame {i}")
            else:
                ctypes.memmove(work_buf, raw_arr, raw_frame_bytes)

            d_ang = (
                angles[i][0] - ref_x[i],
                angles[i][1] - ref_y[i],
                angles[i][2] - ref_z[i],
            )
            ax_dx, g_dx = gmap["dx"]
            ax_dy, g_dy = gmap["dy"]
            ax_rot, g_rot = gmap["rot"]

            dx_req = d_ang[ax_dx] * g_dx * focal_px
            dy_req = d_ang[ax_dy] * g_dy * focal_px
            rot_rad = d_ang[ax_rot] * g_rot

            # Compute safe translation bounds for rotated output footprint
            ca = abs(math.cos(rot_rad))
            sa = abs(math.sin(rot_rad))
            bound_hw = ca * half_foot_w + sa * half_foot_h
            bound_hh = sa * half_foot_w + ca * half_foot_h
            max_dx = max(0.0, work_cx - bound_hw)
            max_dy = max(0.0, work_cy - bound_hh)

            dx = max(-max_dx, min(max_dx, dx_req))
            dy = max(-max_dy, min(max_dy, dy_req))
            if dx != dx_req or dy != dy_req:
                clamped_frames += 1

            # Stabilization OFF: identical crop/zoom, zero compensation
            lib.eis_warp_rgb24_affine(
                work_buf, work_w, work_h, off_buf, out_w, out_h, 0.0, 0.0, 0.0, inv_scale
            )
            # Stabilization ON: identical crop/zoom + gyro compensation
            lib.eis_warp_rgb24_affine(
                work_buf, work_w, work_h, on_buf, out_w, out_h, dx, dy, rot_rad, inv_scale
            )

            writer_off.write_frame(off_buf)
            writer_on.write_frame(on_buf)

            opt_off_dx = opt_off_dy = opt_off_mag = 0.0
            opt_on_dx = opt_on_dy = opt_on_mag = 0.0
            if i > 0:
                lib.eis_estimate_interframe_shift(
                    prev_off_buf, off_buf, out_w, out_h, 48,
                    ctypes.byref(c_dx), ctypes.byref(c_dy), ctypes.byref(c_m0), ctypes.byref(c_mb),
                )
                opt_off_dx, opt_off_dy = c_dx.value, c_dy.value
                opt_off_mag = math.hypot(opt_off_dx, opt_off_dy)
                shifts_off.append(opt_off_mag)
                mad_off.append(c_m0.value)

                lib.eis_estimate_interframe_shift(
                    prev_on_buf, on_buf, out_w, out_h, 48,
                    ctypes.byref(c_dx), ctypes.byref(c_dy), ctypes.byref(c_m0), ctypes.byref(c_mb),
                )
                opt_on_dx, opt_on_dy = c_dx.value, c_dy.value
                opt_on_mag = math.hypot(opt_on_dx, opt_on_dy)
                shifts_on.append(opt_on_mag)
                mad_on.append(c_m0.value)

            ctypes.memmove(prev_off_buf, off_buf, out_w * out_h * 3)
            ctypes.memmove(prev_on_buf, on_buf, out_w * out_h * 3)

            aligned_rows.append(
                {
                    "seq": fr.seq,
                    "t_eof_mono_s": f"{fr.t_eof_mono_s:.6f}",
                    "t_target_mono_s": f"{frame_target_times[i]:.6f}",
                    "ang_x_rad": f"{angles[i][0]:.6f}",
                    "ang_y_rad": f"{angles[i][1]:.6f}",
                    "ang_z_rad": f"{angles[i][2]:.6f}",
                    "comp_dx_px": f"{dx:.3f}",
                    "comp_dy_px": f"{dy:.3f}",
                    "comp_rot_deg": f"{math.degrees(rot_rad):.4f}",
                    "off_opt_dx_px": f"{opt_off_dx:.3f}",
                    "off_opt_dy_px": f"{opt_off_dy:.3f}",
                    "off_opt_mag_px": f"{opt_off_mag:.3f}",
                    "on_opt_dx_px": f"{opt_on_dx:.3f}",
                    "on_opt_dy_px": f"{opt_on_dy:.3f}",
                    "on_opt_mag_px": f"{opt_on_mag:.3f}",
                }
            )

    writer_off.close()
    writer_on.close()

    csv_path = out_dir / "aligned-frames.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as cf:
        w = csv.DictWriter(cf, fieldnames=list(aligned_rows[0].keys()))
        w.writeheader()
        w.writerows(aligned_rows)

    def summarize(xs: list[float]) -> dict:
        if not xs:
            return {"mean": 0.0, "p95": 0.0, "max": 0.0}
        s = sorted(xs)
        p95 = s[min(len(s) - 1, int(0.95 * (len(s) - 1)))]
        return {
            "mean": sum(xs) / len(xs),
            "p95": p95,
            "max": max(xs),
        }

    crop_margin_x = work_cx - half_foot_w
    crop_margin_y = work_cy - half_foot_h
    metrics = {
        "frames": n_frames,
        "gyro_samples": len(gyro),
        "fps": fps,
        "duration_s": duration_s,
        "work_size": [work_w, work_h],
        "out_size": [out_w, out_h],
        "zoom": zoom,
        "focal_px": focal_px,
        "crop_margin_px": [crop_margin_x, crop_margin_y],
        "clamped_frames": clamped_frames,
        "gyro_coverage_before_s": frames[0].t_eof_mono_s - gyro[0].t_mono_s,
        "gyro_coverage_after_s": gyro[-1].t_mono_s - frames[-1].t_eof_mono_s,
        "interframe_shift_off_px": summarize(shifts_off),
        "interframe_shift_on_px": summarize(shifts_on),
        "interframe_mad_off": summarize(mad_off),
        "interframe_mad_on": summarize(mad_on),
        "videos": {"off": str(off_video), "on": str(on_video)},
        "encoder": writer_off.backend,
    }
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    return metrics


def _write_clock_snapshots(lib: ctypes.CDLL, fh, label: str, n: int = 5) -> None:
    fh.write(f"# {label}\n")
    snap = ClockSnapshotStruct()
    for i in range(n):
        lib.eis_read_clock_snapshot(ctypes.byref(snap))
        fh.write(
            f"sample={i} cntfrq={snap.cntfrq} cntvct_before={snap.cntvct_before} "
            f"cntvct_after={snap.cntvct_after} "
            f"mono={snap.mono_ns / 1e9:.9f} boot={snap.boottime_ns / 1e9:.9f} "
            f"raw={snap.mono_raw_ns / 1e9:.9f} real={snap.realtime_ns / 1e9:.9f}\n"
        )


def run_capture(
    out_dir: Path,
    device: str = "/dev/video0",
    count: int = 300,
    warmup_s: float = 1.2,
) -> None:
    """Capture concurrent V4L2 frames + ssccli -v gyro stream + clock snapshots."""
    lib = load_warp_lib()
    out_dir.mkdir(parents=True, exist_ok=True)
    clocks_log = out_dir / "clocks.log"
    gyro_log = out_dir / "gyro-ssccli.log"
    v4l2_log = out_dir / "v4l2-ctl.log"
    frames_raw = out_dir / "frames.raw"

    est_cam_s = count / 30.0
    gyro_timeout = max(3, int(math.ceil(est_cam_s + warmup_s + 2.0)))

    env = os.environ.copy()
    env["TZ"] = "UTC"

    with clocks_log.open("w", encoding="utf-8") as cf:
        _write_clock_snapshots(lib, cf, "PRE")

    with gyro_log.open("w", encoding="utf-8") as gf:
        gyro_proc = subprocess.Popen(
            ["ssccli", "-v", "--sensor", "gyroscope", f"--timeout={gyro_timeout}"],
            stdout=gf,
            stderr=subprocess.STDOUT,
            env=env,
        )
        time.sleep(warmup_s)
        with v4l2_log.open("w", encoding="utf-8") as vf:
            v4l2_proc = subprocess.run(
                [
                    "v4l2-ctl",
                    f"--device={device}",
                    "--stream-mmap",
                    f"--stream-count={count}",
                    f"--stream-to={frames_raw}",
                    "--verbose",
                ],
                stdout=vf,
                stderr=subprocess.STDOUT,
                env=env,
                check=False,
            )
        gyro_rc = gyro_proc.wait()

    with clocks_log.open("a", encoding="utf-8") as cf:
        _write_clock_snapshots(lib, cf, "POST")
        cf.write(f"# v4l2_rc={v4l2_proc.returncode} gyro_rc={gyro_rc}\n")

    if v4l2_proc.returncode != 0 or gyro_rc != 0:
        raise RuntimeError(
            f"Capture failed: v4l2_rc={v4l2_proc.returncode}, gyro_rc={gyro_rc}"
        )


def _encode_pb_varint(v: int) -> bytes:
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _build_synthetic_ssccli_line(ticks: int, gx: float, gy: float, gz: float) -> str:
    sensor_event = b"\x0a\x0c" + struct.pack("<3f", gx, gy, gz) + b"\x10\x03"
    event = (
        b"\x0d" + struct.pack("<I", 1025)
        + b"\x11" + struct.pack("<Q", ticks)
        + b"\x1a" + _encode_pb_varint(len(sensor_event)) + sensor_event
    )
    msg = b"\x0a\x12" + (b"\x00" * 18) + b"\x12" + _encode_pb_varint(len(event)) + event
    framed = struct.pack("<H", len(msg)) + msg
    return "<<<<<<   value      = " + ":".join(f"{b:02X}" for b in framed)


def run_selftest(out_dir: Path) -> dict:
    """Deterministic synthetic shake verification of the full EIS pipeline."""
    lib = load_warp_lib()
    out_dir.mkdir(parents=True, exist_ok=True)
    w, h = 2048, 1536
    n_frames = 90
    fps = 30.0
    focal_px = 1384.0

    # Generate static high-contrast textured canvas (grid + bars + diagonal rings)
    canvas = (ctypes.c_uint8 * (w * h * 3))()
    for y in range(h):
        row = y * w * 3
        by = (y // 48) & 1
        for x in range(w):
            bx = (x // 48) & 1
            checker = 200 if (bx ^ by) else 50
            ring = 220 if (((x - w // 2) ** 2 + (y - h // 2) ** 2) // 1600) % 2 == 0 else 40
            canvas[row + x * 3 + 0] = (checker * 2 + ring) // 3
            canvas[row + x * 3 + 1] = (checker + ring * 2) // 3
            canvas[row + x * 3 + 2] = 230 if (x % 96 < 6 or y % 96 < 6) else checker

    t0_mono = 1000.0
    t0_qtimer_ticks = int((t0_mono + 4.0) * QTIMER_HZ)
    clocks_log = out_dir / "clocks.log"
    clocks_log.write_text(
        "# PRE\n"
        f"sample=1 cntfrq=19200000 cntvct_before={t0_qtimer_ticks} cntvct_after={t0_qtimer_ticks} "
        f"mono={t0_mono:.9f} boot={t0_mono:.9f} raw={t0_mono:.9f} real={1797200000.0:.9f}\n"
        "# POST\n"
        f"sample=1 cntfrq=19200000 cntvct_before={t0_qtimer_ticks + int(6.0 * QTIMER_HZ)} "
        f"cntvct_after={t0_qtimer_ticks + int(6.0 * QTIMER_HZ)} "
        f"mono={t0_mono + 6.0:.9f} boot={t0_mono + 6.0:.9f} raw={t0_mono + 6.0:.9f} real={1797200006.0:.9f}\n",
        encoding="utf-8",
    )

    def shake_angles(t_rel: float) -> tuple[float, float, float]:
        # Hand-shake frequencies (1.9 Hz + 3.1 Hz) superposed on slow drift
        ax = 0.024 * math.sin(2.0 * math.pi * 1.9 * t_rel)
        ay = 0.030 * math.sin(2.0 * math.pi * 2.4 * t_rel + 0.5)
        az = 0.015 * math.sin(2.0 * math.pi * 1.5 * t_rel)
        return ax, ay, az

    def shake_rates(t_rel: float) -> tuple[float, float, float]:
        wx = 0.024 * 2.0 * math.pi * 1.9 * math.cos(2.0 * math.pi * 1.9 * t_rel)
        wy = 0.030 * 2.0 * math.pi * 2.4 * math.cos(2.0 * math.pi * 2.4 * t_rel + 0.5)
        wz = 0.015 * 2.0 * math.pi * 1.5 * math.cos(2.0 * math.pi * 1.5 * t_rel)
        return wx, wy, wz

    # Synthetic gyro at 25.09 Hz covering [-0.5 s, 3.5 s]
    gyro_lines = []
    t_rel = -0.5
    dt_g = 1.0 / 25.09
    while t_rel <= 3.6:
        ticks = t0_qtimer_ticks + int(round(t_rel * QTIMER_HZ))
        wx, wy, wz = shake_rates(t_rel)
        gyro_lines.append(_build_synthetic_ssccli_line(ticks, wx, wy, wz))
        t_rel += dt_g
    gyro_log = out_dir / "gyro-ssccli.log"
    gyro_log.write_text("\n".join(gyro_lines) + "\n", encoding="utf-8")

    # Render shaken 2048x1536 RGB24 frames and v4l2 log
    frames_raw = out_dir / "frames.raw"
    frame_buf = (ctypes.c_uint8 * (w * h * 3))()
    v4l2_lines = []
    with frames_raw.open("wb") as fh:
        for i in range(n_frames):
            tf_rel = i / fps
            ax, ay, az = shake_angles(tf_rel)
            # Apply forward camera shake (+ay*f, +ax*f, +az) so EIS (-ay*f, -ax*f, -az) cancels it
            dx = ay * focal_px
            dy = ax * focal_px
            rot = az
            lib.eis_warp_rgb24_affine(canvas, w, h, frame_buf, w, h, dx, dy, rot, 1.0)
            fh.write(bytes(frame_buf))
            v4l2_lines.append(
                f"cap dqbuf: {i % 4} seq: {i:6d} bytesused: {w * h * 3} "
                f"ts: {t0_mono + tf_rel:.6f} field: None (ts-monotonic, ts-src-eof)"
            )
    v4l2_log = out_dir / "v4l2-ctl.log"
    v4l2_log.write_text("\n".join(v4l2_lines) + "\n", encoding="utf-8")

    return run_stabilize(
        frames_path=frames_raw,
        v4l2_log=v4l2_log,
        gyro_log=gyro_log,
        clocks_log=clocks_log,
        out_dir=out_dir,
        pixfmt="rgb24",
        src_w=w,
        src_h=h,
        out_w=1920,
        out_h=1080,
        zoom=1.15,
        focal_px=focal_px,
        smooth_sigma_s=0.5,
        exposure_offset_ms=0.0,
        bias_mode="none",
        gyro_map_spec="dx=-y:1.0,dy=-x:1.0,rot=-z:1.0",
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="Route 2 user-space gyro EIS tool")
    sub = ap.add_subparsers(dest="cmd", required=True)

    cap = sub.add_parser("capture", help="Capture concurrent V4L2 frames + ssccli -v gyro")
    cap.add_argument("--out-dir", type=Path, required=True)
    cap.add_argument("--device", default="/dev/video0")
    cap.add_argument("--count", type=int, default=300)
    cap.add_argument("--warmup", type=float, default=1.2)

    stab = sub.add_parser("stabilize", help="Stabilize a captured take (off vs on)")
    stab.add_argument("--frames", type=Path, required=True)
    stab.add_argument("--v4l2-log", type=Path, required=True)
    stab.add_argument("--gyro-log", type=Path, required=True)
    stab.add_argument("--clocks-log", type=Path, required=True)
    stab.add_argument("--out-dir", type=Path, required=True)
    stab.add_argument("--pixfmt", choices=["praa", "rgb24"], default="praa")
    stab.add_argument("--width", type=int, default=DEFAULT_SRC_W)
    stab.add_argument("--height", type=int, default=DEFAULT_SRC_H)
    stab.add_argument("--stride", type=int, default=DEFAULT_STRIDE_PRAA)
    stab.add_argument("--out-width", type=int, default=1920)
    stab.add_argument("--out-height", type=int, default=1080)
    stab.add_argument("--zoom", type=float, default=1.15)
    stab.add_argument("--focal-px", type=float, default=1384.0)
    stab.add_argument("--smooth-sigma-s", type=float, default=0.5)
    stab.add_argument("--exposure-offset-ms", type=float, default=-16.6)
    stab.add_argument("--bias-mode", choices=["mean", "none"], default="mean")
    stab.add_argument("--gyro-map", default="dx=-y:1.0,dy=-x:1.0,rot=-z:1.0")
    stab.add_argument("--black-level", type=int, default=16)
    stab.add_argument("--gain", type=float, default=1.0)
    stab.add_argument("--video-ext", default=".webm")
    stab.add_argument("--encoder", choices=["auto", "gstreamer", "ffmpeg"], default="auto")
    stab.add_argument("--max-frames", type=int, default=0)

    st = sub.add_parser("selftest", help="Run synthetic moving-camera EIS self-test")
    st.add_argument("--out-dir", type=Path, required=True)

    args = ap.parse_args()
    if args.cmd == "capture":
        run_capture(args.out_dir, device=args.device, count=args.count, warmup_s=args.warmup)
        print(f"Captured {args.count} frames + gyro into {args.out_dir}")
        return 0
    if args.cmd == "stabilize":
        m = run_stabilize(
            frames_path=args.frames,
            v4l2_log=args.v4l2_log,
            gyro_log=args.gyro_log,
            clocks_log=args.clocks_log,
            out_dir=args.out_dir,
            pixfmt=args.pixfmt,
            src_w=args.width,
            src_h=args.height,
            src_stride=args.stride,
            out_w=args.out_width,
            out_h=args.out_height,
            zoom=args.zoom,
            focal_px=args.focal_px,
            smooth_sigma_s=args.smooth_sigma_s,
            exposure_offset_ms=args.exposure_offset_ms,
            bias_mode=args.bias_mode,
            gyro_map_spec=args.gyro_map,
            black_level=args.black_level,
            gain=args.gain,
            video_ext=args.video_ext,
            encoder=args.encoder,
            max_frames=args.max_frames,
        )
        print(json.dumps(m, indent=2))
        return 0
    if args.cmd == "selftest":
        m = run_selftest(args.out_dir)
        print(json.dumps(m, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())

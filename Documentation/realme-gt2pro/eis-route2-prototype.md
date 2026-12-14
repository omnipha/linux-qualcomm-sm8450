# Route 2 user-space gyro EIS prototype (`#109`)

Prototype capture, timestamp alignment, stabilization, and optical evaluation tooling for [issue `#109`](https://github.com/omnipha/linux-qualcomm-sm8450/issues/109) Step 3 (`Route 2` user-space gyro EIS).

- **Implementation:** [tools/gt2pro_eis.py](../../tools/gt2pro_eis.py) + [tools/gt2pro_eis_warp.c](../../tools/gt2pro_eis_warp.c)
- **Prerequisite clock alignment:** [eis-timestamp-alignment.md](eis-timestamp-alignment.md)

## Method

1. **Concurrent capture (`capture` subcommand):**
   - Reads pre/post `CNTVCT_EL0`, `CNTFRQ_EL0`, `CLOCK_MONOTONIC`, `CLOCK_MONOTONIC_RAW`, `CLOCK_BOOTTIME`, and `CLOCK_REALTIME` snapshots via inline aarch64 `mrs cntvct_el0` + `clock_gettime()` (`clocks.log`).
   - Streams `TZ=UTC ssccli -v --sensor gyroscope` (`bmi26x_0.gyro`, `libssc2 0.4.4-2.1`) and decodes `Qmi-DEBUG` `msg_id=1025` protobuf `sns_client_event_msg` events (`64`-bit `19.2 MHz` SLPI QTimer tick timestamp + IEEE-754 `float32` `(gx, gy, gz)` in `rad/s`).
   - Streams `TZ=UTC v4l2-ctl --device=/dev/video0 --stream-mmap --stream-count=N --stream-to=frames.raw --verbose` (`imx766` `4096x3072` `pRAA` / `SRGGB10_1X10`, `bytesperline=5120`, `sizeimage=15728640`, `ts-monotonic, ts-src-eof`).
2. **Timestamp alignment & gyro integration:**
   - Maps SLPI QTimer ticks to `CLOCK_MONOTONIC` by linearly interpolating the pre/post `CNTVCT_EL0 / 19.2e6 - CLOCK_MONOTONIC` offset across the recording.
   - Optionally removes mean gyro rate (`--bias-mode mean`), trapezoidally integrates `(gx, gy, gz)` up to each frame's target timestamp `t_eof + exposure_offset_ms * 1e-3` (default `-16.6 ms`, tunable once moving optical lag is measured), smooths the integrated angle trajectory with a zero-phase symmetric Gaussian low-pass filter (`--smooth-sigma-s 0.5`, reflected boundary padding), and computes high-pass shake compensation `delta_angle = theta - ref`.
3. **2x2 Bayer binning, center-referenced warp, and crop margin:**
   - Unpacks `4096x3072` `pRAA` (`8` MSBs per pixel, `black_level` subtraction, uniform `gain`, `1/2.2` gamma LUT) into `2048x1536` 2x2-binned RGB24 (`eis_unpack_praa_to_rgb24_2x2`).
   - Warps both `stabilization-off` (`dx=0, dy=0, rot=0`) and `stabilization-on` (`dx, dy, rot` clamped to safe bounds) into `1920x1080` RGB24 using the **exact same** `zoom=1.15` (`inv_scale = 1/1.15`) center-referenced bilinear similarity warp (`eis_warp_rgb24_affine`).
   - At `2048x1536 -> 1920x1080` with `zoom=1.15`, the sampled footprint is `1669.6 x 939.3 px`, leaving **`189.2 px` (`9.2%`) horizontal** and **`298.4 px` (`19.4%`) vertical** crop margin (`~7.8°` horizontal / `~12.2°` vertical at `focal_px=1384.0`).
4. **Encoding & inter-frame optical shift metric:**
   - Encodes both videos with identical settings via GStreamer (`python3-gi`: `appsrc ! videoconvert ! video/x-raw,format=I420 ! vp8enc target-bitrate=6000000 deadline=1 cpu-used=4 ! webmmux ! filesink`), which is the standard on-device video encoding path ([`#110`](https://github.com/omnipha/linux-qualcomm-sm8450/issues/110)).
   - Measures inter-frame optical translation `|(dx, dy)|` (px) and luminance MAD over a centered ROI (`eis_estimate_interframe_shift`, coarse-to-fine block search over `±48 px` with parabolic subpixel refinement).

## Gyro Axes-to-Camera-Frame Mapping Used

- `imx766` DT (`arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts`) sets `rotation = <90>` (`V4L2_CID_CAMERA_SENSOR_ROTATION = 90`, `Back`).
- `bmi26x` SLPI stream (measured upright in `#104`) has `+X` right, `+Y` top, `+Z` out of display (`-Z` along rear camera optical axis).
- Default `--gyro-map dx=-y:1.0,dy=-x:1.0,rot=-z:1.0` with `--focal-px 1384.0` (at `2048x1536` 2x2-binned width, `~73°` horizontal FOV assumption) — **provisional from geometry and not yet verified on real hand-moved optical flow**.

## Measured Results (`mb009`, `RMX3300`)

### 1. Stationary 10 s live off-vs-on comparison & gyro-predicted frame change (`7.3.0-g152c42579f3e`, `2026-12-14 22:45 UTC`)

Because `out/eis-109-capture-test/frames.raw` from the earlier `02:44 UTC` capture was no longer on disk (incomplete saved raw capture for re-rendering), a fresh 10 s stationary capture (`out/eis-109-stationary/`) was recorded with `tools/gt2pro_eis.py capture --count 300`, rendered twice (`stabilization off` vs `on`) with `tools/gt2pro_eis.py stabilize`, and the camera stream was stopped cleanly afterwards (`0` new `dmesg` lines, `ak7377` untouched, no SLPI writes):

- **Synchronized capture (`count=300`):** `300/300` consecutive `4096x3072 pRAA` frames (`seq 0..299`, `4,718,592,000` B, `0` dropped frames) over `9.9626 s` (`30.0123 fps`) concurrently with `362` SLPI `bmi26x_0.gyro` samples (`25.089 Hz`, `dt` `39.461..40.213 ms`, mean `39.858 ms`, covering `1.298 s` before frame `0` and `3.128 s` after frame `299`).
- **Measured stationary gyro & predicted compensation (`--bias-mode mean --smooth-sigma-s 0.5 --focal-px 1384.0 --zoom 1.15`):**
  - Gyro rates (`rad/s`): `gx -0.00599..+0.00146` (mean `+0.00022`, std `0.00075`), `gy -0.00280..+0.00359` (mean `-0.00061`, std `0.00056`), `gz -0.00386..-0.00067` (mean `-0.00163`, std `0.00048`).
  - Predicted warp offsets (`0` clamped frames): `comp_dx_px -0.117..+0.129 px` (abs mean `0.037 px`), `comp_dy_px -0.294..+0.219 px` (abs mean `0.061 px`), `comp_rot_deg -0.0036..+0.0051 deg` (abs mean `0.0014 deg`).
- **Rendered comparison outputs (`1920x1080`, `300` frames each via GStreamer `vp8enc`):**
  - `stabilization-off.webm` (`1,369,328` B) and `stabilization-on.webm` (`1,366,645` B).
- **Residual frame-to-frame motion (`off` vs `on`):**
  - **Zero-shift inter-frame MAD (pre-encode RGB24):** `off` mean `0.01776` (p95 `0.01875`, max `0.01925`), `on` mean `0.01779` (p95 `0.01875`, max `0.01941`).
  - **Zero-shift inter-frame MAD (decoded WebM, 1/251 byte stride):** `off` mean `0.00529` (max `0.00892`), `on` mean `0.00480` (max `0.00871`).
  - **Coarse-to-fine SAD block-matcher (`±48 px` search):** `off` mean `53.91 px` (p95 `65.77 px`, max `67.88 px`), `on` mean `53.78 px` (p95 `65.77 px`, max `67.88 px`). Because the stationary room was near-dark (`pRAA` 8-bit MSB `min=15..max=17`, `mean=15.72`, `std=0.45`), default `--black-level 16 --gain 1.0` clips `99.98%` of pixels to `0` (`mean=0.005`), leaving no trackable spatial texture so block matching is noise/tie-dominated at the `±48 px` search boundary. (For reference, the earlier `02:45 UTC` dark run in `out/eis-109-capture-test/eis_out/` had `interframe_shift_off_px` mean `38.13 px` / `on` `38.25 px` with `interframe_mad` `13.027` vs `13.036`.)
- **Gyro-predicted frame change verification:**
  - On the near-dark captured frames (`black_level=16`): pre-encode `off` vs `on` differs by `mean 0.00102` LSB (max `8`, `0.073%` of sampled bytes changed), and decoded WebM same-frame `off` vs `on` MAD is `0.00135` (max `0.00452`). With `--black-level 0` (preserving the `15..17` pedestal at `mean=71.55`), at peak compensation (`seq 217`, `dx=+0.098 px, dy=-0.294 px, rot=-0.0025 deg`), `off` vs `on` differs by `mean 0.1756` LSB (`max=1`, `17.56%` changed), matching sub-pixel bilinear resampling of a `~0.3 px` shift.
  - Applying the exact `aligned-frames.csv` gyro compensations (`21` sampled frames including `seq 217`) via `eis_warp_rgb24_affine` on a textured `2048x1536` canvas shifts the output by `(-comp_dx_px * 1.15, -comp_dy_px * 1.15)` as predicted, with SAD-measured vs predicted error `mean 0.025 px` (X) / `0.031 px` (Y) and `max 0.054 / 0.086 px`.

### 2. Prior sustained 10 s live hardware capture (`7.3.0-g758bbfec14b3`, `2026-12-14 02:44 UTC`)

- **Capture (`count=300`):** `300/300` consecutive `4096x3072 pRAA` frames (`seq 0..299`, `4,718,592,000` B, `0` dropped frames, `0` new `dmesg` lines) over `9.9617 s` (`30.0149 fps`, `dt` `32.777..33.933 ms`, mean `33.317 ms`) concurrently with `358` SLPI gyro samples (`25.0871 Hz`, `dt` `39.822..39.901 ms`, mean `39.861 ms`, covering `1.300 s` pre and `2.969 s` post).
- **End-to-end `stabilize` execution (`40 s` wall time on `mb009`):** encoded `stabilization-off.webm` (`7.5 MB`) and `stabilization-on.webm` (`7.5 MB`) via GStreamer (`vp8enc`). Stationary gyro compensation noise floor: `max |dx|=0.160 px`, `max |dy|=0.146 px`, `max |rot|=0.0068 deg`, `0` clamped frames; `interframe_shift_off_px` mean `38.13 px` / `on` `38.25 px` (`interframe_mad` `13.027` vs `13.036`, noise-dominated on near-dark sensor read noise at `gain=4.0`, 8-bit MSB `min=9..max=21, mean=15.69`).

### 3. Deterministic synthetic moving-camera self-test (`selftest`)

- **Input:** `90` synthetic `2048x1536` RGB24 frames (`30.00 fps`, `2.967 s`) shaken with multi-frequency hand-motion (`1.5..2.4 Hz`, `zoom=1.15`, `focal_px=1384.0`, crop margin `189.2 x 298.4 px`, `0` clamped frames) plus `103` synthetic `25.09 Hz` QTimer gyro samples (`0.500 s` pre / `0.599 s` post margin).
- **Measured result (`off` vs `on`):**
  - Inter-frame optical shift `off`: mean **`18.97 px`**, p95 `26.61 px`, max `28.07 px` (`MAD` mean `47.88`).
  - Inter-frame optical shift `on`: mean **`0.57 px`**, p95 `0.90 px`, max `1.01 px` (`MAD` mean `10.59`) — **`97.0%`** mean inter-frame shift reduction.

### 4. On-device encoding path decision (`#110`)

- `ffmpeg` (`7:9.1-3`) is intentionally not installed on `mb009` (`apt-get -s install ffmpeg` pulls `67` packages / `117.83 MiB` installed, or `61` packages / `113.13 MiB` with `--no-install-recommends`), and GStreamer (`python3-gi` + `gstreamer1.0-plugins-{base,good}` `1.28.9-1`, already installed) is documented in [BUILD.md](BUILD.md) as the standard on-device video encoding path ([`#110`](https://github.com/omnipha/linux-qualcomm-sm8450/issues/110)).

## Validity of Approximation & What Remains Not Known

- **Blocked moving-camera take:** A real 10 s moving-camera comparison take with hand movement could not be recorded in this unattended remote session (`mb009` sits stationary on the desk: `accel X=0.81..0.83, Y=9.62..9.64, Z=2.68..2.70 m/s²`, near-dark room, no operator present to hold/tilt it, `ak7377` untouched).
- **Not known until a lit moving-camera take is captured:**
  1. Actual physical gyro-to-camera axis signs/scale (`--gyro-map`, `--focal-px`) and fixed phase lag (`--exposure-offset-ms`, `ts-src-eof` vs exposure midpoint + SLPI filter group delay) verified against optical inter-frame motion.
  2. Whether `libssc`'s `25.09 Hz` gyro ODR suffices under real hand tremor or requires a `100–400 Hz` direct QMI/protobuf client.
  3. Residual distortion from `imx766` rolling-shutter readout skew (`~33 ms` max frame readout) vs the prototype's global center-referenced similarity transform approximation.

## Single Next Step

Have an operator at the desk record one lit `~10 s` hand-moved take via `python3 tools/gt2pro_eis.py capture --out-dir out/eis-109-hand --count 300`, run `stabilize` on it to cross-correlate gyro vs optical motion (pinning down `--gyro-map`, `--focal-px`, and `--exposure-offset-ms`), and commit the resulting `off`/`on` comparison videos plus gyro and frame timestamp logs.

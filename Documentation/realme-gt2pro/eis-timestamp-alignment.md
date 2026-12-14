# Gyro-to-frame timestamp alignment for Route 2 EIS (`#109`)

Measurement for [issue `#109`](https://github.com/omnipha/linux-qualcomm-sm8450/issues/109) Step 3 (Route 2 user-space gyro-based EIS).

- **Unit & kernel:** `mb009` (`RMX3300`), kernel `7.3.0-g758bbfec14b3`, commit `499428039` (`2026-12-14 02:27 UTC`), stationary on desk.
- **Services & pipeline:** `rmtfs.service` and `hexagonrpcd.service` active; `imx766 8-0010` (`4096x3072`, `SRGGB10_1X10`, `exposure=3404`, `vertical_blanking=380`, `analogue_gain=960`, `digital_gain=4095`) -> `msm_csiphy1` -> `msm_csid0` -> `msm_vfe0_rdi0` -> `/dev/video0` (`pRAA`, `bytesperline=5120`, `sizeimage=15728640`).
- **Safety:** `0` new `dmesg` lines; `ak7377` (`8-000c`) was not probed, and no QMI/protobuf writes were sent to the SLPI.

## Concurrent Capture Method

1. Sampled `CNTVCT_EL0`, `CNTFRQ_EL0`, `CLOCK_MONOTONIC`, `CLOCK_BOOTTIME`, `CLOCK_MONOTONIC_RAW`, and `CLOCK_REALTIME` back-to-back (`5` iterations) immediately before and after the run (`eis-109-clocks.log`).
2. Started `TZ=UTC ssccli -v --sensor gyroscope --timeout=9` (`bmi26x_0.gyro`, `libssc2 0.4.4-2.1`, `libssc-bin 0.4.4-2.1`), stamping every output line with host `CLOCK_MONOTONIC` (`eis-109-gyro-ssccli.log`).
3. After `~1.5 s` warm-up, captured `150` main-camera frames via `TZ=UTC v4l2-ctl --device=/dev/video0 --stream-mmap --stream-count=150 --verbose`, recording per-frame V4L2 timestamps and host `CLOCK_MONOTONIC` line receipt times (`eis-109-v4l2-ctl.log`).
4. Parsed all `msg_id=1025` protobuf `sns_client_event_msg` events from `Qmi-DEBUG` `Report Large` (`0x0022`) TLV `0x02` payloads, mapped SLPI QTimer ticks onto `CLOCK_MONOTONIC`, and matched each frame against bracketing gyro samples (`eis-109-aligned-samples.csv`).

## Clock Sources, Units, and Wall-Clock Relation

| Clock / Stream | Source | Units | Measured Relation (`samples 1..4` pre/post) |
|---|---|---|---|
| SoC hardware counter | `arch_sys_counter` (`CNTVCT_EL0`) | `19,200,000 Hz` ticks (`52.0833 ns`) | Common physical oscillator shared by AP and SLPI |
| SLPI gyro (`bmi26x_0.gyro`) | Protobuf `sns_client_event_msg.events[0].timestamp` (`Qmi-DEBUG`) | `64`-bit QTimer ticks (`19.2 MHz`) | `CNTVCT/19.2MHz - CLOCK_MONOTONIC_RAW = +4.214640649 s` (`0.010 us` drift over `9.13 s`) |
| Linux `CLOCK_MONOTONIC_RAW` | `clock_gettime(CLOCK_MONOTONIC_RAW)` | `s.ns` | Pure un-slewed `CNTVCT` offset by `-4.214640649 s` |
| Linux `CLOCK_MONOTONIC` | `clock_gettime(CLOCK_MONOTONIC)` / kernel `ktime_get_ns()` | `s.ns` | `CNTVCT/19.2MHz - CLOCK_MONOTONIC = +3.956019228 s` (pre) to `+3.955993330 s` (post), `-25.898 us` NTP slew over `9.13 s` (`+0.2586 s` cumulative over `6.6 h` uptime) |
| Linux `CLOCK_BOOTTIME` | `clock_gettime(CLOCK_BOOTTIME)` | `s.ns` | `CLOCK_BOOTTIME - CLOCK_MONOTONIC = -0.00000014 s` (`0` suspend time on this boot; after suspend `CLOCK_BOOTTIME` continues advancing with `CNTVCT` while `CLOCK_MONOTONIC` pauses) |
| V4L2 `/dev/video0` (`qcom-camss`) | `ktime_get_ns()` in `camss-vfe*.c` (`ts-monotonic`, `ts-src-eof`) | `s.us` (`CLOCK_MONOTONIC`) | Same `CLOCK_MONOTONIC` domain as AP kernel timekeeping |
| Wall clock (`CLOCK_REALTIME` UTC) | `clock_gettime(CLOCK_REALTIME)` / GLib `Qmi-DEBUG` `HH:MM:SS.mmm` | Unix `s.ns` / `HH:MM:SS.mmm` UTC | `CLOCK_REALTIME - CLOCK_MONOTONIC = +1797191381.821335 s` (`2026-12-14 02:27:17..26 UTC`) |

## Measured Stream Metrics

### Gyroscope stream (`ssccli -v --sensor gyroscope`)

- **Tooling behavior (`libssc2 0.4.4-2.1` / `ssccli`):**
  - Plain `ssccli --sensor gyroscope` prints `Gyroscope sensor measurement: X=%f Y=%f Z=%f m/s` (hardcoded `"m/s"` typo for `rad/s`) and emits **no timestamp** because `SSCSensorGyroscope`'s GLib `"measurement"` signal (`libssc.so.2` `0xe844`) passes only `(double x, double y, double z)`.
  - `libssc` opens `bmi26x` gyro (`SNS_STD_SENSOR_CONFIG` msg `513`) at **`25.0 Hz`** (`0x41c80000`), the minimum of the sensor's advertised `SNS_STD_SENSOR_ATTRID_RATES` (`[25, 50, 100, 200, 400] Hz`).
  - Only `-v` (`Qmi-DEBUG`) exposes the raw protobuf `sns_client_event_msg` (`msg_id=1025`) containing the `64`-bit SLPI QTimer tick timestamp.
- **Samples & integrity:** `224` `msg_id=1025` samples (`QMI tx 7..230`, `0` missing indications, `224` stdout measurement lines).
- **SLPI hardware window:** ticks `458106027488..458276674285` (`23859.688932..23868.576786 s` QTimer), mapped to `CLOCK_MONOTONIC`: **`23855.732913..23864.620792 s`** (`8.887854 s` duration).
- **Sample rate & hardware interval jitter:** **`25.0904 Hz`**, `dt` mean **`39.8558 ms`**, std **`0.0203 ms`** (`20.3 us`), min `39.8170 ms`, max `39.8951 ms`, p50 `39.8560 ms`; jitter around mean `dt`: abs mean **`0.0108 ms`**, p95 **`0.0390 ms`**, abs max **`0.0392 ms`**.
- **Userspace receipt timing (`ssccli` stdout/stderr):** receipt `dt` mean `39.8580 ms`, std **`0.7778 ms`** (`35.6037..42.0142 ms`); SLPI-to-userspace QRTR/QMI delivery latency (`t_host_rx_mono - t_slpi_on_mono`): mean **`4.467 ms`**, std **`0.592 ms`**, min `2.984 ms`, max `7.998 ms`, p95 `5.214 ms`.

### Main-camera V4L2 stream (`/dev/video0`, `4096x3072` `pRAA`)

- **Frames & integrity:** `150` frames (`seq 0..149`), all `bytesused=15728640`, flags `ts-monotonic, ts-src-eof`.
- **Window (`CLOCK_MONOTONIC`):** **`23857.297570..23862.262044 s`** (`4.964474 s` duration).
- **Frame rate & jitter:** **`30.0133 fps`**, `dt` mean **`33.3186 ms`**, std **`0.2513 ms`**, min `32.6810 ms`, max `33.9990 ms`, p50 `33.3150 ms`.
- **EOF-to-userspace `dqbuf` print latency:** mean **`2.294 ms`** (`1.196..3.011 ms`).

### Common-clock alignment (`CLOCK_MONOTONIC`)

- **Coverage margins:** gyro stream starts **`1.5647 s`** before frame `0` and ends **`2.3587 s`** after frame `149`.
- **Nearest gyro-to-frame offset (`|t_gyro_mono - t_frame_mono|`):** mean **`9.861 ms`**, std `5.774 ms`, min `0.187 ms`, max **`19.856 ms`** (uniformly bounded by half of the `39.86 ms` gyro period because the `25.09 Hz` gyro and `30.01 fps` camera streams are asynchronous).
- **Signed nearest offset (`t_gyro_mono - t_frame_mono`):** `-19.800..+19.856 ms` (mean `-0.181 ms`).
- **Bracketing samples around EOF:** `prev_gyro - frame` spans `-39.655..-0.187 ms`; `next_gyro - frame` spans `+0.201..+39.669 ms`.
  - Frame `0` (`23857.297570 s`): `tx=46` (`-10.315 ms`), `tx=47` (`+29.580 ms`).
  - Frame `75` (`23859.796696 s`): `tx=108` (`-38.368 ms`), `tx=109` (`+1.489 ms`).
  - Frame `149` (`23862.262044 s`): `tx=170` (`-32.631 ms`), `tx=171` (`+7.264 ms`).

## What Is Measured vs Not Known

- **Measured:** Both streams lock onto the same physical `19.2 MHz` `arch_sys_counter` (`CNTVCT_EL0`) timebase within `<1 us` (modulo NTP slew on `CLOCK_MONOTONIC` and any suspend gap between `CLOCK_BOOTTIME` and `CLOCK_MONOTONIC`). Decoding the QMI protobuf `timestamp` removes `~4.5 ms` (`3.0..8.0 ms`) of QRTR/userspace delivery latency and jitter (`0.78 ms` vs `0.02 ms` hardware jitter).
- **Not known:**
  1. **Physical gyro-to-optical motion phase lag (`t_mid_exposure` vs `ts-src-eof` + sensor/SLPI filter group delay):** `v4l2-ctl` records `ts-src-eof` (VFE RDI frame-done IRQ), whereas optical motion integration happens around exposure midpoint (`t_eof - readout_time - exposure_time / 2`), and the stationary desk capture cannot measure physical phase lag between `bmi26x` angular velocity and image blur/shift.
  2. **Whether `25.09 Hz` ODR suffices under real hand motion:** `libssc` caps `bmi26x` at `25 Hz` (`< 30 fps`), whereas `bmi26x` advertises up to `400 Hz`.
- **Smallest next measurement (Step 3 deliverable):** Record a moving-camera capture (`stabilization-off` vs `stabilization-on` comparison videos) with concurrent gyro timestamps (preferring `100`–`200 Hz` ODR via direct QMI/protobuf `SNS_STD_SENSOR_CONFIG` or `ssccli -v` interpolation if `25 Hz` proves sufficient), and cross-correlate integrated gyro angle against optical inter-frame motion to pin down the fixed `t_eof -> t_mid_exposure` phase offset.

## Raw Logs

- [eis-109-clocks.log](eis-109-clocks.log) — Pre/post `CNTVCT_EL0`, `CLOCK_MONOTONIC`, `CLOCK_BOOTTIME`, `CLOCK_MONOTONIC_RAW`, `CLOCK_REALTIME` snapshots and `dmesg` check
- [eis-109-gyro-ssccli.log](eis-109-gyro-ssccli.log) — Concurrent `ssccli -v --sensor gyroscope --timeout=9` log with host `CLOCK_MONOTONIC` line timestamps
- [eis-109-v4l2-ctl.log](eis-109-v4l2-ctl.log) — Concurrent `v4l2-ctl --device=/dev/video0 --stream-mmap --stream-count=150 --verbose` log
- [eis-109-aligned-samples.csv](eis-109-aligned-samples.csv) — Per-frame (`0..149`) V4L2 timestamps aligned to bracketing SLPI gyro samples on `CLOCK_MONOTONIC`

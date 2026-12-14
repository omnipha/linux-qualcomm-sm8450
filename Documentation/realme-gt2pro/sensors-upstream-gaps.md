# SLPI SSC Debian & Upstream Integration Gaps (`#73`) — realme GT 2 Pro (`mb009`)

Upstream tracking document and reference patches for [issue #73](https://github.com/omnipha/linux-qualcomm-sm8450/issues/73) on `mb009` (`RMX3300`, SM8450).

## Measured Package Baseline (`mb009`, `2026-12-14`)

- **Kernel:** `7.3.0-g152c42579f3e`
- **Debian `forky/main arm64` packages:**
  - `hexagonrpcd` `0.4.0-2` (source `hexagonrpc 0.4.0-2`, upstream `https://github.com/linux-msm/hexagonrpc`)
  - `libssc2` `0.4.4-2.1` and `libssc-bin` `0.4.4-2.1` (source `libssc 0.4.4-2.1`)
  - `iio-sensor-proxy` `3.9-1` (upstream `https://gitlab.freedesktop.org/hadess/iio-sensor-proxy`)
- **Kernel DT & FastRPC nodes:**
  - [`sm8450.dtsi`](../../arch/arm64/boot/dts/qcom/sm8450.dtsi) defines `remoteproc_slpi: remoteproc@2400000` (`compatible = "qcom,sm8450-slpi-pas"`) with `fastrpc` (`label = "sdsp"`, `qcom,non-secure-domain`).
  - [`sm8450-realme-gt2pro.dts`](../../arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts) enables `&remoteproc_slpi` with `qcom/sm8450/slpi.mdt` and sets root `compatible = "realme,gt2pro", "qcom,sm8450";`.
  - Live `mb009` exposes `/dev/fastrpc-sdsp` (`10:262`, no `/dev/fastrpc-sdsp-secure` node) alongside `/dev/fastrpc-adsp`, `/dev/fastrpc-cdsp`, and `/dev/fastrpc-cdsp-secure`.

## Confirmed Upstream Gaps

### 1. `/usr/bin/hexagonrpcd` lacks a `qcom,sm8450` `sdsp` default (`hexagonrpcd 0.4.0-2`)

- **Installed state:** `/usr/bin/hexagonrpcd` only matches `"qcom,sdm670"` (`/dev/fastrpc-adsp-secure`) and `"qcom,sdm845"` (`/dev/fastrpc-sdsp`, `-d sdsp`). Unrecognized compatibles fall back to `hexagonrpcd_device=/dev/fastrpc-adsp` and `hexagonrpcd_dsp=adsp` with `hexagonrpcd_fw_dir=/var/lib/droid-juicer/sensors/` and `-s`.
- **Active local workaround:** `/etc/systemd/system/hexagonrpcd.service.d/override.conf` (installed by [`gt2pro-rootfs-sync`](gt2pro-rootfs-sync)) sets `hexagonrpcd_device=/dev/fastrpc-sdsp`, `hexagonrpcd_dsp=sdsp`, `hexagonrpcd_fw_dir=/var/lib/droid-juicer/sensors/`, orders after `gt2pro-sensors-init.service`, polls `/dev/fastrpc-sdsp` in `ExecStartPre`, sleeps `2s` in `ExecStartPost`, and configures `Restart=on-failure`. Running daemon: `/usr/libexec/hexagonrpc/hexagonrpcd -f /dev/fastrpc-sdsp -d sdsp -s -R /var/lib/droid-juicer/sensors/`.
- **Reference patch (`patch -p1 --dry-run` verified against installed `hexagonrpcd 0.4.0-2` `/usr/bin/hexagonrpcd`):**

```diff
--- a/usr/bin/hexagonrpcd
+++ b/usr/bin/hexagonrpcd
@@ -8,7 +8,7 @@
 				hexagonrpcd_device=${hexagonrpcd_device:-"/dev/fastrpc-adsp-secure"}
 				break
 				;;
-			"qcom,sdm845")
+			"qcom,sdm845"|"qcom,sm8450")
 				hexagonrpcd_device=${hexagonrpcd_device:-"/dev/fastrpc-sdsp"}
 				hexagonrpcd_dsp=${hexagonrpcd_dsp:-"sdsp"}
 				break
```
- **Hybrid-DTB caveat on `mb009`:** When booting the `gt2pro_hybrid_dtb.py` image with stock ABL and `dtbo_ferrari`, live `/proc/device-tree/compatible` is `qcom,waipio-mtp qcom,waipio qcom,mtp` rather than `qcom,sm8450`. Upstream SM8450 DTs expose `"qcom,sm8450"`.

### 2. `hexagonrpcd` VFS `..` traversal & write refusals (`hexagonrpcd 0.4.0-2`, unpatched here)

- **Installed state:** `hexagonrpcd(1)` maps `sensors/registry` to `/mnt/vendor/persist/sensors/registry/registry`. On `mb009`, SLPI repeatedly opens `/mnt/vendor/persist/sensors/registry/registry/../sns_reg_version` (`10` `No such file or directory` read errors + `10` write refusals in boot journal, even with [`gt2pro-sensors-init`](gt2pro-sensors-init) creating `registry/sns_reg_version -> ../sns_reg_version`) and `/mnt/vendor/persist/sensors/registry/registry/../temp.json` (`3,460` `Tried to open ... for writing` refusals in the `2026-12-14` boot journal, continuing on runtime queries).
- **Impact:** Delays initial SLPI registry readiness (`~36–39 s` after `hexagonrpcd` startup on cold boot: `05:33:14` -> `iio-sensor-proxy` ready at `05:33:53`), exceeding `libssc`'s `30 s` SUID wait if `iio-sensor-proxy` starts immediately.
- **Active local workaround:** `/etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf` orders `After=hexagonrpcd.service` and runs `ExecStartPre` probing `ssccli --sensor compass --timeout 1` (up to two attempts with `1 s` sleep).

### 3. `/usr/lib/udev/rules.d/80-iio-sensor-proxy.rules` omits `ssc-accel`/`ssc-proximity` and uses `fastrpc-sdsp*` glob (`iio-sensor-proxy 3.9-1`)

- **Installed state:** Line 25 sets `SUBSYSTEM=="misc", KERNEL=="fastrpc-sdsp*", ENV{IIO_SENSOR_PROXY_TYPE}+="ssc-light ssc-compass"`, omitting `ssc-accel` and `ssc-proximity` (per `iio-sensor-proxy` `3.8-1.ssc0` Debian changelog: intentionally disabled while upstreamed). In addition, `KERNEL=="fastrpc-sdsp*"` matches both `/dev/fastrpc-sdsp` and `/dev/fastrpc-sdsp-secure` when a `-secure` node exists, causing `iio-sensor-proxy` to discover and probe every SSC sensor twice in sequence (measured in `#73` on `2026-12-11`; on `7.3.0-g152c42579f3e` only `/dev/fastrpc-sdsp` exists).
- **Active local workaround:** `/etc/udev/rules.d/81-gt2pro-iio-sensor-proxy.rules` (installed by [`gt2pro-rootfs-sync`](gt2pro-rootfs-sync)) overrides `ENV{IIO_SENSOR_PROXY_TYPE}="ssc-accel ssc-light ssc-proximity ssc-compass"`, verified via `udevadm info /dev/fastrpc-sdsp`.
- **Reference patch (`patch -p1 --dry-run` verified against installed `iio-sensor-proxy 3.9-1` `/usr/lib/udev/rules.d/80-iio-sensor-proxy.rules`):**

```diff
--- a/usr/lib/udev/rules.d/80-iio-sensor-proxy.rules
+++ b/usr/lib/udev/rules.d/80-iio-sensor-proxy.rules
@@ -22,7 +22,7 @@
 # Some devices expose the sensors via a separate SDSP while others re-use ADSP.
 # These DSPs expose itself as /dev/fastrpc-* in the misc subsystem.
 SUBSYSTEM=="misc", KERNEL=="fastrpc-adsp*", ENV{IIO_SENSOR_PROXY_TYPE}+="ssc-light ssc-compass"
-SUBSYSTEM=="misc", KERNEL=="fastrpc-sdsp*", ENV{IIO_SENSOR_PROXY_TYPE}+="ssc-light ssc-compass"
+SUBSYSTEM=="misc", KERNEL=="fastrpc-sdsp", ENV{IIO_SENSOR_PROXY_TYPE}+="ssc-accel ssc-light ssc-proximity ssc-compass"
 
 ENV{IIO_SENSOR_PROXY_TYPE}=="", GOTO="iio_sensor_proxy_end"
```

### 4. `iio-sensor-proxy 3.9-1` startup `PropertiesChanged` race & SLPI accel orientation (`#73`, `#102`, `#104`)

- **Installed state:** `iio-sensor-proxy` acquires `net.hadess.SensorProxy` before `name_acquired_handler` finishes synchronous `libssc` discovery (`find_sensors()`), and `send_dbus_event()` only emits `PropertiesChanged` to already-claimed clients. Existing session clients (`deck`, `gsd-power`, `gsd-media-keys`) react to `NameOwnerChanged`, read `HasAccelerometer=false`, `HasAmbientLight=false`, and `HasProximity=false`, and never claim sensors (`#73`, `#102`). Separately, SLPI `bmi26x` reports upright portrait as `Y ≈ +9.6 m/s^2`, which `iio-sensor-proxy` maps to `bottom-up` unless negated (`#104`).
- **Active local workaround:** [`gt2pro-sensor-proxy-fix.c`](gt2pro-sensor-proxy-fix.c) compiled to `/usr/local/lib/gt2pro-sensor-proxy-fix.so` and preloaded via `LD_PRELOAD` in `/etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf` broadcasts `PropertiesChanged` on `/net/hadess/SensorProxy` and `/net/hadess/SensorProxy/Compass` after `name_acquired_handler` returns, supports `/run/gt2pro-accel-sim` (`gt2pro-accel-test`), and negates live SLPI accel X/Y axes.

## Acceptance Notes Before Retiring Local Drop-ins

Keep all three local drop-ins active until every item in the corresponding group is verified on cold boot with upgraded distro packages:

1. **Retiring `/etc/systemd/system/hexagonrpcd.service.d/override.conf`:**
   - Packaged `hexagonrpcd` wrapper includes `"qcom,sm8450"` (and on hybrid-DTB `mb009`, `/proc/device-tree/compatible` matches either `"qcom,sm8450"` or `"qcom,waipio"`), selects `/dev/fastrpc-sdsp` + `-d sdsp`, and passes the droid-juicer/populated `fw_dir` without env overrides.
   - Packaged `hexagonrpcd.service` orders cleanly after `gt2pro-sensors-init.service` (or `droid-juicer`) and waits for `/dev/fastrpc-sdsp` readiness.
2. **Retiring `/etc/udev/rules.d/81-gt2pro-iio-sensor-proxy.rules`:**
   - Packaged `80-iio-sensor-proxy.rules` includes `ssc-accel`, `ssc-light`, `ssc-proximity`, and `ssc-compass` on `fastrpc-sdsp` without matching `fastrpc-sdsp-secure` (`0` duplicate SSC discovery lines under `G_MESSAGES_DEBUG=all`).
3. **Retiring `/etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf` (and `LD_PRELOAD=/usr/local/lib/gt2pro-sensor-proxy-fix.so`):**
   - `hexagonrpcd` resolves `..` registry paths / write handling (or `iio-sensor-proxy` / `libssc` waits reliably for SLPI SUIDs beyond `30 s`) without `ExecStartPre` `ssccli` polling.
   - `iio-sensor-proxy` either owns `net.hadess.SensorProxy` after `find_sensors()` or broadcasts `PropertiesChanged` on `Has*` updates so already-running `deck`, `gsd-power`, and `gsd-media-keys` claim sensors on cold boot without `LD_PRELOAD`.
   - Upright SLPI accel axis orientation (`#104`: `normal` when upright, verified via `monitor-sensor` and `deck`/`keel` `DisplayConfig` transform `0`) is handled cleanly without `gt2pro-sensor-proxy-fix.so` X/Y negation.

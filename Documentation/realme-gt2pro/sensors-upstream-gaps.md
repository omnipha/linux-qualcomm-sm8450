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
- **Reference patch (`patch --dry-run -p1 -d /` verified against installed `hexagonrpcd 0.4.0-2` `/usr/bin/hexagonrpcd`):** [patches/hexagonrpcd-0.4.0-2-sm8450-sdsp.patch](patches/hexagonrpcd-0.4.0-2-sm8450-sdsp.patch) (adds `"qcom,sm8450"` alongside `"qcom,sdm845"` to default `hexagonrpcd_device=/dev/fastrpc-sdsp` and `hexagonrpcd_dsp=sdsp`).
- **Hybrid-DTB caveat on `mb009`:** When booting the `gt2pro_hybrid_dtb.py` image with stock ABL and `dtbo_ferrari`, live `/proc/device-tree/compatible` is `qcom,waipio-mtp qcom,waipio qcom,mtp` rather than `qcom,sm8450`. Upstream SM8450 DTs expose `"qcom,sm8450"`.

### 2. `hexagonrpcd` VFS `..` traversal & write refusals (`hexagonrpcd 0.4.0-2`, unpatched here)

- **Installed state:** `hexagonrpcd(1)` maps `sensors/registry` to `/mnt/vendor/persist/sensors/registry/registry`. On `mb009`, SLPI repeatedly opens `/mnt/vendor/persist/sensors/registry/registry/../sns_reg_version` (`10` `No such file or directory` read errors + `10` write refusals in boot journal, even with [`gt2pro-sensors-init`](gt2pro-sensors-init) creating `registry/sns_reg_version -> ../sns_reg_version`) and `/mnt/vendor/persist/sensors/registry/registry/../temp.json` (`3,460` `Tried to open ... for writing` refusals in the `2026-12-14` boot journal, continuing on runtime queries).
- **Impact:** Delays initial SLPI registry readiness (`~36–39 s` after `hexagonrpcd` startup on cold boot: `05:33:14` -> `iio-sensor-proxy` ready at `05:33:53`), exceeding `libssc`'s `30 s` SUID wait if `iio-sensor-proxy` starts immediately.
- **Active local workaround:** `/etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf` orders `After=hexagonrpcd.service` and runs `ExecStartPre` probing `ssccli --sensor compass --timeout 1` (up to two attempts with `1 s` sleep).

### 3. `/usr/lib/udev/rules.d/80-iio-sensor-proxy.rules` omits `ssc-accel`/`ssc-proximity` and uses `fastrpc-sdsp*` glob (`iio-sensor-proxy 3.9-1`)

- **Installed state:** Line 25 sets `SUBSYSTEM=="misc", KERNEL=="fastrpc-sdsp*", ENV{IIO_SENSOR_PROXY_TYPE}+="ssc-light ssc-compass"`, omitting `ssc-accel` and `ssc-proximity` (per `iio-sensor-proxy` `3.8-1.ssc0` Debian changelog: intentionally disabled while upstreamed). In addition, `KERNEL=="fastrpc-sdsp*"` matches both `/dev/fastrpc-sdsp` and `/dev/fastrpc-sdsp-secure` when a `-secure` node exists, causing `iio-sensor-proxy` to discover and probe every SSC sensor twice in sequence (measured in `#73` on `2026-12-11`; on `7.3.0-g152c42579f3e` only `/dev/fastrpc-sdsp` exists).
- **Active local workaround:** `/etc/udev/rules.d/81-gt2pro-iio-sensor-proxy.rules` (installed by [`gt2pro-rootfs-sync`](gt2pro-rootfs-sync)) overrides `ENV{IIO_SENSOR_PROXY_TYPE}="ssc-accel ssc-light ssc-proximity ssc-compass"`, verified via `udevadm info /dev/fastrpc-sdsp`.
- **Reference patch (`patch --dry-run -p1 -d /` verified against installed `iio-sensor-proxy 3.9-1` `/usr/lib/udev/rules.d/80-iio-sensor-proxy.rules`):** [patches/iio-sensor-proxy-3.9-1-ssc-rules.patch](patches/iio-sensor-proxy-3.9-1-ssc-rules.patch) (changes `KERNEL=="fastrpc-sdsp*"` to `KERNEL=="fastrpc-sdsp"` and adds `ssc-accel` and `ssc-proximity` alongside `ssc-light ssc-compass`).
- **Source-level quilt/git patch:** [patches/iio-sensor-proxy/0001-udev-enable-ssc-accel-ssc-proximity-and-match-exact-.patch](patches/iio-sensor-proxy/0001-udev-enable-ssc-accel-ssc-proximity-and-match-exact-.patch) (updates `data/80-iio-sensor-proxy.rules` and adds `test_udev_fastrpc_sdsp_rules` in `tests/integration-test.py`).

### 4. `iio-sensor-proxy 3.9-1` startup `PropertiesChanged` race & SLPI accel orientation (`#73`, `#102`, `#104`)

- **Installed state:** `iio-sensor-proxy` acquires `net.hadess.SensorProxy` before `name_acquired_handler` finishes synchronous `libssc` discovery (`find_sensors()`), and `send_dbus_event()` only emits `PropertiesChanged` to already-claimed clients. Because `libssc` synchronous calls (`ssc_sensor_*_new_sync()` / `*_close_sync()`) pump `g_main_context_default()`, incoming `GetAll` / `Get` calls from existing session clients (`deck`, `gsd-power`, `gsd-media-keys`) reacting to `NameOwnerChanged` are dispatched mid-discovery and return `HasAccelerometer=false`, `HasAmbientLight=false`, and `HasProximity=false` without any subsequent `PropertiesChanged` signal (`#73`, `#102`). Separately, SLPI `bmi26x` reports upright portrait as `Y ≈ +9.6 m/s^2`, which `iio-sensor-proxy` maps to `bottom-up` unless negated (`#104`).
- **Active local workaround:** [`gt2pro-sensor-proxy-fix.c`](gt2pro-sensor-proxy-fix.c) compiled to `/usr/local/lib/gt2pro-sensor-proxy-fix.so` and preloaded via `LD_PRELOAD` in `/etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf` broadcasts `PropertiesChanged` on `/net/hadess/SensorProxy` and `/net/hadess/SensorProxy/Compass` after `name_acquired_handler` returns, supports `/run/gt2pro-accel-sim` (`gt2pro-accel-test`), and negates live SLPI accel X/Y axes.
- **Source-level quilt/git patch:** [patches/iio-sensor-proxy/0002-dbus-discover-sensors-before-owning-name-and-broadca.patch](patches/iio-sensor-proxy/0002-dbus-discover-sensors-before-owning-name-and-broadca.patch):
  - When `net.hadess.SensorProxy` is not already owned (`!bus_name_has_owner()`), runs `discover_and_open_sensors()` in `bus_acquired_handler()` before `RequestName` exposes the bus name (exiting without claiming the name if no sensors exist) and registers D-Bus objects only after sensors are ready; preserves the `--replace` ordering when replacing an existing owner.
  - Allows `send_dbus_event_for_client()` to broadcast availability-only `Has*` properties (`destination_bus_name == NULL`) without expanding or leaking sensor measurements (`AccelerometerOrientation`, `AccelerometerTilt`, `LightLevel`, `ProximityNear`, `CompassHeading`) to unclaimed clients, emitting `Has*` `PropertiesChanged` on startup (`name_acquired_handler()`) and on hotplug `add`/`remove` (`send_driver_changed_dbus_event()`).
  - Adds deterministic regression tests in `tests/integration-test.py` (`test_already_running_client_startup_properties`, `test_replace_already_running_client_properties`, `test_hotplug_add_remove_broadcasts_has_properties`).

## Isolated `iio-sensor-proxy 3.9-1` Source Build & Regression Verification (`2026-12-15`)

Verified in an isolated user-owned workspace (`/home/user/sm8450-73-env/`) on `mb009` (`RMX3300`, kernel `7.3.0-g459a098911d5`, `boot_id` `20a23f5c-4223-422f-8b18-48e21095b58a`, commit `34f4c3ef8`) without installing into `/usr` or `/etc` and without restarting `hexagonrpcd`, `iio-sensor-proxy`, `deck`, `keel`, `rudder`, or any network/graphics service (`dpkg -V iio-sensor-proxy hexagonrpcd libssc2 libssc-bin` clean):

### Source & Build Artifact Identity (SHA-256)

- **Upstream Debian `forky/main arm64` source (`iio-sensor-proxy 3.9-1`, `apt-get update` verified against `/usr/share/keyrings/debian-archive-keyring.pgp`):**
  - `iio-sensor-proxy_3.9-1.dsc` (`2133` B): `92fa4df9f49c8c1596dad44b44212ba30f4958acf86327dec215548ffaa716bd`
  - `iio-sensor-proxy_3.9.orig.tar.bz2` (`67842` B): `19a4ae99b1b8af603fc789841025f9747bf445418d69ec7389e75adb6c8186bf`
  - `iio-sensor-proxy_3.9-1.debian.tar.xz` (`5592` B): `49312126d19f2249f90c760934665c1ae6fe04d7da452227a694dfd537d34c02`
- **Staged patches (`patch -F0 -p1` clean on `iio-sensor-proxy 3.9-1`):**
  - `0001-udev-enable-ssc-accel-ssc-proximity-and-match-exact-.patch`: `ca2b088ffb91fec7642bfe452c179fa99434ba18c9cc485730a40c7962339826`
  - `0002-dbus-discover-sensors-before-owning-name-and-broadca.patch`: `58bb823aed60e42dee4da73730787102a369c42ea78d4b3be54314946374b81c`
- **Isolated `3.0 (quilt)` package rebuild (`dpkg-source -b` `rc=0`, `dpkg-source -x` `rc=0`, `dpkg-buildpackage -us -uc -b -d` `rc=0`, `meson test` `3/3` passed):**
  - `iio-sensor-proxy_3.9-1+sm8450.1.dsc` (`1289` B): `40dc7fd5347300de8537732e5920382ca0ee6c279a411a37d94fee6bd4892f85`
  - `iio-sensor-proxy_3.9-1+sm8450.1.debian.tar.xz` (`11472` B): `bc6d0c2dc4efe823991b2ec8daf2ce8511343fb8e075ca49393f515b64d8f1d5`
  - `iio-sensor-proxy_3.9-1+sm8450.1_arm64.deb` (`37256` B): `1c785f36dcea31f5f492699cd8ac318304bc89dfda1e6c872235c5173192488d` (`Depends: libc6 (>= 2.38), libglib2.0-0t64 (>= 2.76.0), libgudev-1.0-0 (>= 234), libpolkit-gobject-1-0 (>= 0.99), libssc2 (>= 0.4.2)`, zero `RPATH`/`RUNPATH`)
  - `iio-sensor-proxy-dbgsym_3.9-1+sm8450.1_arm64.deb` (`115140` B): `4f01acd21c4c0059bc9ef82333554e0673143ebfac7472717605271417a7680d`
  - Payload vs installed `3.9-1`: `debroot/usr/libexec/iio-sensor-proxy` (`134432` B, `d2b641ac...`) vs `/usr/libexec/iio-sensor-proxy` (`dbe9ee03...`); `debroot/usr/lib/udev/rules.d/80-iio-sensor-proxy.rules` (`2190` B, `0dc3984c...`) vs `/usr/lib/udev/rules.d/80-iio-sensor-proxy.rules` (`3d50c919...`).

### Before vs After Deterministic Test Results

1. **Isolated D-Bus + SSC startup ordering (`repro_baseline.py` vs `repro_debroot.py`, `Gio.TestDBus` + `UMockdev.Testbed` `/dev/fastrpc-sdsp` talking to live read-only SLPI QRTR, `gt2pro-sensor-proxy-fix.so` unset):**
   - **Before (`3.9-1` baseline build):** `+0.0000s NameOwnerChanged (':1.4')` -> `+0.0170s GetAll` returned `HasAccelerometer=False, HasAmbientLight=False, HasProximity=False` -> **0** `PropertiesChanged` signals emitted -> `+2.4761s GetAll_after` returned `HasAccelerometer=True, HasAmbientLight=True, HasProximity=True`.
   - **After (`3.9-1+sm8450.1` unpacked `.deb` binary):** `+0.0000s NameOwnerChanged (':1.4')` -> `+0.0139s GetAll` returned `HasAccelerometer=True, HasAmbientLight=True, HasProximity=True` -> `+0.0173s PropertiesChanged` on `/net/hadess/SensorProxy` (`{'HasAccelerometer': True, 'HasAmbientLight': True, 'HasProximity': True}`) -> `+0.0179s PropertiesChanged` on `/net/hadess/SensorProxy/Compass` (`{'HasCompass': True}`), with zero measurement properties in the broadcast.
2. **Isolated `udevadm test --action=add` (`umockdev-wrapper` + `unshare -U -r -m` masking `/etc/udev/rules.d` with `tmpfs` and loading only the packaged `80-iio-sensor-proxy.rules`):**
   - **Before (`3.9-1`):** `fastrpc-sdsp` (`rc=0`) matched `IIO_SENSOR_PROXY_TYPE=ssc-light ssc-compass` (omitting `ssc-accel` and `ssc-proximity`) and `fastrpc-sdsp-secure` (`rc=0`) erroneously also matched `IIO_SENSOR_PROXY_TYPE=ssc-light ssc-compass`, `SYSTEMD_WANTS=iio-sensor-proxy.service`.
   - **After (`3.9-1+sm8450.1`):** `fastrpc-sdsp` (`rc=0`) matched `IIO_SENSOR_PROXY_TYPE=ssc-accel ssc-light ssc-proximity ssc-compass` and `SYSTEMD_WANTS=iio-sensor-proxy.service`; `fastrpc-sdsp-secure` (`rc=0`) emitted neither `IIO_SENSOR_PROXY_TYPE` nor `SYSTEMD_WANTS`.
3. **Regression & full suite checks:**
   - **Targeted 4-test regression run (`Tests.test_already_running_client_startup_properties`, `Tests.test_replace_already_running_client_properties`, `Tests.test_hotplug_add_remove_broadcasts_has_properties`, `Tests.test_udev_fastrpc_sdsp_rules`):** `4/4` failed (`rc=1`, `16.992s`) against baseline `3.9-1`; `4/4` passed (`rc=0`, `2.029s`) against the patched build.
   - **Packaged `.deb` binary full `integration-test.py` (`UNDER_JHBUILD=1 JHBUILD_PREFIX=/home/user/sm8450-73-env/debroot/usr`):** `23/23` passed (`rc=0`, `25.392s`), testing `debroot/usr/libexec/iio-sensor-proxy` and `debroot/usr/bin/monitor-sensor`.
   - **Full Meson test suite on patched tree (`meson test -C build`):** `29/30` passed (`test-mount-matrix`, `test-orientation`, `net.hadess.SensorProxy.policy`, `23/23` `integration-test.py`, `test_ssc_compass`, plus upstream `@unittest.skip` `test_ssc_accel`/`test_ssc_proximity`); `test_ssc_light` failed (`1/30`, identical to baseline `3.9-1`) because upstream `ssc-test.py` expects a mocked `LightLevel == 7` whereas live `mb009` SLPI reports `0.000000` lux.

### Reproducible Build & Test Commands (Isolated)

```sh
# Fetch and verify Debian forky iio-sensor-proxy 3.9-1 source
dpkg-source -x iio-sensor-proxy_3.9-1.dsc iio-sensor-proxy-3.9
for p in Documentation/realme-gt2pro/patches/iio-sensor-proxy/*.patch; do
  patch -F0 -p1 -d iio-sensor-proxy-3.9 < "$p"
done
# Build & test in an isolated Meson prefix (with Debian build-deps in $DEPS)
meson setup build --prefix="$PREFIX" -Dssc-support=enabled -Dtests=true \
  -Dudevrulesdir="$PREFIX/lib/udev/rules.d" -Dsystemdsystemunitdir="$PREFIX/lib/systemd/system"
meson compile -C build
meson test -C build --print-errorlogs
# Run targeted D-Bus & udev regression suite against unpacked .deb binaries
UNDER_JHBUILD=1 JHBUILD_PREFIX="$DEBROOT/usr" top_builddir=/nonexistent top_srcdir="$SRC" \
  python3 "$SRC/tests/integration-test.py" -v
```

*Scope boundary:* All tests above ran against isolated `Gio.TestDBus` / `UMockdev.Testbed` / `unshare` instances; live distro packages remain `3.9-1` with local overrides intact, and cold-boot acceptance without overrides (plus `hexagonrpcd` `qcom,sm8450` / `..` / write handling and `#104` SLPI X/Y axis negation) remains open under `#73`.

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

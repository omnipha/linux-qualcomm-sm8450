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

### 2. `hexagonrpcd` VFS `..` traversal, directory-depth mismatch & write refusals (`hexagonrpcd 0.4.0-2` & upstream `3702396`)

- **Installed & upstream source root causes (`hexagonrpcd/hexagonfs.c`, `rpcd_builder.c`, `apps_std.c`, `listener.c`):**
  - **Virtual-parent `..` traversal (`hexagonfs.c` `pop_dir()` + `rpcd_builder.c`):** `rpcd_builder.c` mounts `<fw_dir>/sensors/registry/` as `hfs_map("registry", sns_reg)` inside a single-entry virtual directory (`hfs_mkdir("registry", 1, ...)` at `/mnt/vendor/persist/sensors/registry` and `/persist/sensors/registry`). When SLPI opens `/mnt/vendor/persist/sensors/registry/registry/../sns_reg_version`, `hexagonfs_openat()` enters mapped `registry` and `..` calls `pop_dir()`, returning to the virtual directory (`hexagonfs_virt_dir_ops`) whose static entry list contains only `"registry"`, returning `-ENOENT` (`rc=1` `AEE_EFAILED`) even when `sns_reg_version` exists on disk.
  - **Stale `errno` logging (`apps_std.c`):** `apps_std_fopen_with_env()` logs `strerror(errno)` instead of `strerror(-fd)` on `hexagonfs_openat()` failure; because `virt_dir_openat()` returns `-ENOENT` without setting `errno`, isolated calls with `errno=0` log `Success` instead of `No such file or directory`.
  - **Host/VFS registry depth mismatch (`rpcd_builder.c` vs [`gt2pro-sensors-init`](gt2pro-sensors-init)):** `rpcd_builder.c` (`#define SENSORS_REGISTRY "/sensors/registry/"`, matching `hexagonrpcd(1)`) maps `<fw_dir>/sensors/registry/` to VFS `/mnt/vendor/persist/sensors/registry/registry`, whereas `gt2pro-sensors-init` mirrors Android `persist/sensors/registry/` (`sns_reg_version` at `<fw_dir>/sensors/registry/sns_reg_version` and `245` registry files one level deeper at `<fw_dir>/sensors/registry/registry/`). Consequently, `apps_std_opendir("/mnt/vendor/persist/sensors/registry/registry")` exposes only `sns_reg_version` and the nested `registry/` subdir rather than the `245` registry files directly; SLPI initializes sensors from `/vendor/etc/sensors/config/` (`47` JSON files patched with identity `.placement` by `gt2pro-sensors-init`).
  - **Unconditional write refusal & missing `fwrite`/listener exit (`apps_std.c`, `listener.c`, `hexagonrpcd.service`):** `apps_std_fopen_with_env()` rejects `rw_mode == 'w' || rw_mode == 'a'` with `AEE_EUNSUPPORTED` (`20`, `"Tried to open ... for writing"`), `apps_std_procs[]` leaves `freopen` (`[1]`), `fwrite` (`[5]`), and `mkdir` (`[29]`) as `NULL` (with no `rename`/`unlink`), `listener.c` terminates `run_fastrpc_listener()` if any `NULL` proc slot is invoked, and `debian/hexagonrpcd.service` enforces `ProtectSystem=strict` with no `ReadWritePaths=`. Upstream `linux-msm/hexagonrpc` `HEAD` (`3702396`, past `v0.5.0`) retains all of these behaviors.
- **Measured live boot timing (`mb009`, `boot_id` `20a23f5c-4223-422f-8b18-48e21095b58a`):**
  - `gt2pro-sensors-init.service` runs `11:43:07.741..11:43:07.842`; `hexagonrpcd.service` starts `11:43:13.758` (`ExecStartPost=/bin/sleep 2` finishes `11:43:16.384`).
  - `11:43:14.386..11:43:14.479`: `10` `Could not open .../sns_reg_version: No such file or directory` (~`10.3 ms`/retry, `92.8 ms`).
  - `11:43:14.489..11:43:14.582`: `10` `Tried to open .../sns_reg_version for writing` (~`10.3 ms`/retry, `92.7 ms`).
  - `11:43:14.916..11:44:02.032`: `3,420` `Tried to open .../temp.json for writing` (`342` write attempts x `10` retries, `47.117 s` total), delaying SLPI SUID readiness past `libssc2` (`0.4.4-2.1`)'s `30 s` timeout (`'registry' sensor unavailable after %ds, is hexagonrpcd running?`) until `iio-sensor-proxy` finishes `ExecStartPre` at `11:44:03.387`.
  - Post-boot runtime (`11:50:09.862..11:50:10.065`, coinciding with `keel` DSI-1 modeset at `11:50:09.858`): `20` additional `.../temp.json` write refusals (`2` x `10` retries, `202.5 ms`), totalling `20` `sns_reg_version` lines and `3,450` `for writing` lines in the boot journal.
- **Active local workaround:** `/etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf` orders `After=hexagonrpcd.service` and runs `ExecStartPre` probing `ssccli --sensor compass --timeout 1` (up to two attempts with `1 s` sleep).
- **Source-level quilt/git patches (against Debian `hexagonrpc 0.4.0-2`, tested in isolation only):**
  - [patches/hexagonrpc/0001-debian-bin-hexagonrpcd-select-sdsp-for-qcom-sm8450.patch](patches/hexagonrpc/0001-debian-bin-hexagonrpcd-select-sdsp-for-qcom-sm8450.patch): adds `"qcom,sm8450"` alongside `"qcom,sdm845"` in `debian/bin/hexagonrpcd`.
  - [patches/hexagonrpc/0002-hexagonrpcd-resolve-sns_reg_version-parent-and-log-o.patch](patches/hexagonrpc/0002-hexagonrpcd-resolve-sns_reg_version-parent-and-log-o.patch): maps `sns_reg_version` inside the virtual `persist/sensors/registry` parent (`<prefix>/sensors/sns_reg_version` or `<prefix>/sensors/registry/sns_reg_version` when present), fixes `strerror(-fd)` in `apps_std_fopen_with_env()`, and adds `tests/test_hexagonfs.c` `..` traversal regression checks.
  - [patches/hexagonrpc/0003-hexagonrpcd-add-scoped-writable-SLPI-registry-suppor.patch](patches/hexagonrpc/0003-hexagonrpcd-add-scoped-writable-SLPI-registry-suppor.patch): adds narrowly scoped writable SLPI registry support confined to `<fw_dir>/sensors/registry/` (`hexagonfs_virt_rw_dir_ops` + `hexagonfs_mapped_rw_ops` with `O_NOFOLLOW` on write/create/mkdir paths and refcounted `hexagonfs_fd` lifetimes), implements `apps_std_fwrite` (`[5]`) and `apps_std_mkdir` (`[29]`), validates `fopen` modes (`r/w/a/+b`) and NUL-terminated C strings, fixes `apps_std_fflush` (`[2]` `in_nums=1`, no `NULL` `outbufs` dereference) and `apps_std_fseek` bounds/signed offset, keeps `run_fastrpc_listener()` alive on `AEE_EUNSUPPORTED`/`AEE_EBADPARM`, wires `adsp_listener_get_in_bufs2` (`[5]`) for `>256B` input buffers, and adds `tests/test_apps_std.c`. *Note:* Tested in isolated synthetic directories only; live `hexagonrpcd` remains `0.4.0-2` pending cold-boot and writable-state-dir acceptance.
  - [patches/hexagonrpc/0004-hexagonrpcd-add-scoped-frename-fremove-and-service-R.patch](patches/hexagonrpc/0004-hexagonrpcd-add-scoped-frename-fremove-and-service-R.patch): implements scoped `apps_std_fremove` (`[24]`) and `apps_std_frename` (`[33]`) confined to `<fw_dir>/sensors/registry/` with `O_NOFOLLOW`/`AT_SYMLINK_NOFOLLOW` symlink and traversal refusal, adds extended (`>30`) `REMOTE_SCALARS_METHOD(sc) == 31` dispatch (`n_procs=34`) with non-fatal `AEE_EUNSUPPORTED`/`AEE_EBADPARM` handling in `listener.c`, adds `debian/hexagonrpcd.service` `ReadWritePaths=-/var/lib/droid-juicer/sensors/sensors/registry` hardening draft (not installed live), and expands `tests/test_apps_std.c`.
  - [patches/hexagonrpc/0005-hexagonrpcd-align-nested-SLPI-registry-directory-dep.patch](patches/hexagonrpc/0005-hexagonrpcd-align-nested-SLPI-registry-directory-dep.patch): aligns nested `<fw_dir>/sensors/registry/registry/` directory depth in `rpcd_builder.c` when both `<fw_dir>/sensors/registry` and `<fw_dir>/sensors/registry/registry` are real directories (`lstat` `S_ISDIR`), mapping `<fw_dir>/sensors/registry/registry` to VFS `/mnt/vendor/persist/sensors/registry/registry` and `/persist/sensors/registry/registry` while keeping `virt_rw_dir` at `<fw_dir>/sensors/registry` for `../sns_reg_version` and `../temp.json` without shadowing by stray `<fw_dir>/sensors/sns_reg_version`, preserving flat `man hexagonrpcd` layout (`lstat` `S_ISREG` for read-only `<fw_dir>/sensors/sns_reg_version`) and symlink-trap refusal.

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

## Isolated `hexagonrpc 0.4.0-2` Source Verification & Build (`2026-12-15`)

Verified in an isolated user-owned workspace (`/home/user/sm8450-73-hex/`) on `mb009` (`RMX3300`, kernel `7.3.0-g459a098911d5`, `boot_id` `20a23f5c-4223-422f-8b18-48e21095b58a`) using synthetic temporary directories and `unshare -U -r -m` mocks (zero unit calibration/user data, without touching `/usr`, `/etc`, `/var/lib/droid-juicer`, or restarting `hexagonrpcd`/`iio-sensor-proxy`/`deck`; `dpkg -V hexagonrpcd iio-sensor-proxy libssc2 libssc-bin` clean):

### Source & Build Artifact Identity (SHA-256)

- **Upstream Debian `forky/main arm64` source (`hexagonrpc 0.4.0-2`):**
  - `hexagonrpc_0.4.0-2.dsc` (`2234` B): `7e9abe86de83f5635e73625958702a33f0f71e3ee2b6d3e31f73d6b586ee7aa1`
  - `hexagonrpc_0.4.0.orig.tar.gz` (`41978` B): `fe742549a2672902d59a90dafd741a9a0acbeca059e07ff5130e2b525a66574f`
  - `hexagonrpc_0.4.0-2.debian.tar.xz` (`5728` B): `67bb853f436fce2333321fbce0be0ff19edd03809a0a15baa6b0466a64ce4730`
- **Staged patches (`patch -F0 -p1` clean on `hexagonrpc 0.4.0-2`):**
  - `0001-debian-bin-hexagonrpcd-select-sdsp-for-qcom-sm8450.patch` (`1141` B): `81003486092086c1129702988cfcb864ef4c065a89f14afe7b180158ed0ed89d`
  - `0002-hexagonrpcd-resolve-sns_reg_version-parent-and-log-o.patch` (`8714` B): `d749de78b65a1368e4d9c286100b698f9038d668f55209371056fcc9b5e23227`
- **Isolated `3.0 (quilt)` package rebuild (`dpkg-source -b` `rc=0`, `dpkg-source -x` `rc=0`, `dpkg-buildpackage -us -uc -b -d` `rc=0`, `meson test` `2/2` passed):**
  - `hexagonrpc_0.4.0-2+sm8450.1.dsc` (`1387` B): `d9e56d35dd92f0822b0eed916a7d6657a95631a8a49e929c0307df05a607b785`
  - `hexagonrpc_0.4.0-2+sm8450.1.debian.tar.xz` (`8272` B): `74b168a4f35591946d404f8ad079cdbb5419070143ea14e36c970c3c8bb3d567`
  - `hexagonrpcd_0.4.0-2+sm8450.1_arm64.deb` (`24328` B): `3cf74011de7ae9d89f8cd57c39580e328bf006ee0a413233d3bfd15acf45dd64` (`Depends: udev, systemd | systemd-standalone-sysusers | systemd-sysusers, libc6 (>= 2.34), libhexagonrpc0.4 (>= 0.4.0)`, zero `RPATH`/`RUNPATH`)
  - `libhexagonrpc0.4_0.4.0-2+sm8450.1_arm64.deb` (`7400` B): `1e51108717607666e76910a198ff12d636511abe567504a1ecd1568b45531a63`

### Before vs After Isolated Test Results (Synthetic Mocks, Not Installed Live)

1. **`/usr/bin/hexagonrpcd` DT wrapper (`unshare -U -r -m` bind-mounting synthetic `/proc/device-tree/compatible` and argv-stub `/usr/libexec/hexagonrpc/hexagonrpcd`):**
   - **Before (installed `0.4.0-2`):** `qcom,sdm845` -> `-f /dev/fastrpc-sdsp -d sdsp -s -R /var/lib/droid-juicer/sensors/`; `qcom,sm8450` and `qcom,waipio` -> `-f /dev/fastrpc-adsp -d adsp -s -R /var/lib/droid-juicer/sensors/`.
   - **After (`debroot` `0.4.0-2+sm8450.1`):** `qcom,sm8450` -> `-f /dev/fastrpc-sdsp -d sdsp -s -R /var/lib/droid-juicer/sensors/`; `qcom,waipio` -> still `-f /dev/fastrpc-adsp -d adsp -s -R /var/lib/droid-juicer/sensors/`.
2. **`apps_std_interface` & `hexagonfs_openat()` (`repro_0.4.0-2` / `repro_upstream` `3702396` vs `repro_patched` on synthetic Layout A [`gt2pro-sensors-init` hierarchy] & Layout B [`man hexagonrpcd` flat + `sensors/sns_reg_version`]):**
   - **Before (`0.4.0-2` and upstream `3702396`):**
     - `apps_std_fopen_with_env` (`"r"`) on `/mnt/vendor/persist/sensors/registry/registry/../sns_reg_version` and `/persist/sensors/registry/registry/../sns_reg_version` both fail with `rc=1` (`AEE_EFAILED`, internal `-ENOENT`), logging stale `strerror(errno)` (`Success` when `errno=0`) even when `sns_reg_version` exists in both `sensors/registry/` and `sensors/registry/registry/`.
     - `apps_std_fopen_with_env` (`"w"`) on `../sns_reg_version` and `../temp.json` returns `rc=20` (`AEE_EUNSUPPORTED`, `"Tried to open ... for writing"`); `procs[1]` (`freopen`), `procs[5]` (`fwrite`), and `procs[29]` (`mkdir`) are `NULL`.
     - `apps_std_opendir("/mnt/vendor/persist/sensors/registry/registry")` lists `. .. sns_reg_version registry` in Layout A (hiding `dummy_0_platform.config` one directory deeper) vs `. .. dummy_0_platform.config sns_reg_version` in Layout B.
   - **After (`0.4.0-2+sm8450.1`):**
     - `apps_std_fopen_with_env` (`"r"`) on `/mnt/vendor/persist/sensors/registry/registry/../sns_reg_version` and `/persist/sensors/registry/registry/../sns_reg_version` both succeed (`rc=0`, reading `10` bytes `"version=1\n"`) in both Layout A and Layout B.
     - When `sns_reg_version` is absent, `apps_std_fopen_with_env` logs `No such file or directory` (`strerror(-fd)`) instead of stale `errno`.
     - `../temp.json` (`"w"`) still returns `rc=20` (`AEE_EUNSUPPORTED`); `meson test` passes `2/2` (`fastrpc:iobuffer`, `fastrpc:hexagonfs` with 3 new `..` layout/missing checks).

*Scope boundary:* Live `hexagonrpcd` remains `0.4.0-2` with local overrides untouched; whether resolving `sns_reg_version` and aligning `gt2pro-sensors-init` registry depth reduces SLPI `temp.json` write retries on cold boot is unmeasured and requires rebuilt-package cold-boot testing under `#73`.

## Isolated `hexagonrpc 0.4.0-2+sm8450.2` Scoped Writable Registry Verification (`2026-12-15`)

Verified in a private user-owned workspace (`/home/user/sm8450-73-hex/wr-work/`, mode `700`; logs mode `600`) on `mb009` (`RMX3300`, kernel `7.3.0-g459a098911d5`, `boot_id` `20a23f5c-4223-422f-8b18-48e21095b58a`) using synthetic temporary directories only (zero unit calibration/user data, without installing packages or touching `/usr`, `/etc`, `/var/lib/droid-juicer`, `/dev/fastrpc*`, or restarting `hexagonrpcd`/`iio-sensor-proxy`/`deck`; `dpkg -V hexagonrpcd iio-sensor-proxy libssc2 libssc-bin` clean):

### Source & Build Artifact Identity (SHA-256)

- **Staged patch `0003` (`patch -F0 -p1` clean on `0.4.0-2` + `0001` + `0002`):**
  - `0003-hexagonrpcd-add-scoped-writable-SLPI-registry-suppor.patch` (`87955` B): `08c5ae0037a048dc9bd0bbdf5eff963c180dc60b7a4524dc7454fb71d97c5932`
- **Isolated `3.0 (quilt)` package rebuild (`dpkg-source -b` `rc=0`, `dpkg-source -x` `rc=0`, `dpkg-buildpackage -us -uc -b -d` `rc=0`, `meson test` `3/3` passed):**
  - `hexagonrpc_0.4.0-2+sm8450.2.dsc` (`1390` B): `48e44e28c002871504ae5abee994f6b5ea38ba9efff5094e4bb3fcd01a530282`
  - `hexagonrpc_0.4.0-2+sm8450.2.debian.tar.xz` (`23088` B): `ec68d63f109c7b1c51a32e8ea90cddcbd6ffe185ff8f26f810ccde721a22a754`
  - `hexagonrpcd_0.4.0-2+sm8450.2_arm64.deb` (`28040` B): `181d2fdb3137d62667eb5f4d3b863e8b45f6950ef2577b8f5d0ff5435fb57096` (`Depends: udev, systemd | systemd-standalone-sysusers | systemd-sysusers, libc6 (>= 2.34), libhexagonrpc0.4 (>= 0.4.0)`, zero `RPATH`/`RUNPATH`)
  - `libhexagonrpc0.4_0.4.0-2+sm8450.2_arm64.deb` (`7624` B): `dffb37567dc13760fa7b1bfe43a81a9d8bb923431838cfe20649a68dda4fb5af`
  - `libhexagonrpc-dev_0.4.0-2+sm8450.2_arm64.deb` (`5668` B): `b3f478ff5a210a2503621da8ff26dc08d1540a40f1b3a5ddae4596957310f14d`
  - Unpacked binaries (`debroot`): `usr/libexec/hexagonrpc/hexagonrpcd` (`68800` B, `4b18bc05...`), `usr/bin/hexagonrpcd` (`904` B, `452db3b2...`).

### Baseline vs Patched Synthetic Regression Results

1. **Before vs After (`repro_0.4.0-2` / `repro_sm8450_1` vs `repro_sm8450_2` on synthetic Layout A):**
   - **Baseline `0.4.0-2`:** `procs`: `fflush=impl fwrite=NULL mkdir=NULL`; `../sns_reg_version` (`"r"`) -> `rc=1` (`Success`); `../temp.json` (`"w"`) -> `rc=20` (`AEE_EUNSUPPORTED`); `mkdir ../sub` -> `rc=20`.
   - **Prior `0.4.0-2+sm8450.1`:** `../sns_reg_version` (`"r"`) -> `rc=0` (`"version=1\n"`); `../temp.json` (`"w"`) -> `rc=20` (`AEE_EUNSUPPORTED`); `fwrite`/`mkdir` `NULL`.
   - **Patched `0.4.0-2+sm8450.2`:** `procs`: `fflush=impl fwrite=impl mkdir=impl`; `../temp.json` (`"w"`) -> `rc=0`, `fwrite` (`40` B) -> `rc=0`, `fclose` -> `rc=0`, `../temp.json` (`"r"`) readback -> `rc=0` (`40` B exact match); `mkdir ../sub` -> `rc=0`; symlink `escape_file` (`"w"`) -> `rc=1` (`Too many levels of symbolic links`), symlink `escape_dir/pwn.txt` (`"w"`) -> `rc=1` (`Not a directory`), outside-root `/vendor/etc/sensors/config/ro.json` (`"w"`) -> `rc=20` (`AEE_EUNSUPPORTED`), traversal `../../sns_reg.conf` (`"w"`) -> `rc=20` (`AEE_EUNSUPPORTED`).
2. **`meson test` (`3/3` passed: `iobuffer` `0.03s`, `hexagonfs` `0.02s`, `apps_std` `0.03s`; UBSan `-Db_sanitize=undefined`: `hexagonfs` + `apps_std` passed, `iobuffer` hit pre-existing upstream unaligned `uint32_t` store in `iobuffer.c:215`; ASan blocked by 39-bit kernel user VA limit):**
   - **Access flags & overwrites:** `"r"`/`"rb"` read-only (`-ENOENT` on absent, `fwrite` rejected); `"w"`/`"wb"` create/truncate (verified size shrinks on shorter overwrite); `"w+"`/`"w+b"` create/truncate + `fseek(0, SEEK_SET)` + `fread` readback (including `4096` B payload); `"a"`/`"ab"`/`"a+"` append + readback; `"r+"` fails `-ENOENT` on absent and updates in place with negative `SEEK_CUR`.
   - **RPC protocol error paths & wire codec:** `listener_invoke_procedure()` returns `0` (keeps daemon alive) with `AEE_EBADPARM` (`14`) on non-zero handle bits, buffer-count mismatch, `check_inbuf_sizes()` mismatch, empty/non-NUL/embedded-NUL strings, unknown env vars, invalid modes (`""`, `"x"`, `"rw"`), and `fseek` `whence >= 3`, and `AEE_EUNSUPPORTED` (`20`) on invalid handle or `NULL` proc slots (`fopen[0]`, `freopen[1]`, `rmdir[30]`); `outbufs_encode()` + `inbuf_decode()` + `listener_invoke_procedure()` verified for `>256B` (`512` B) `fwrite` payload; `fflush`/`fseek`/`fclose` reject invalid/closed/wrong-mode fds with `AEE_EFAILED` (`1`).
   - **Confinement, traversal, symlink escapes, `mkdir`, concurrency:** `16` outside-root/traversal targets under `/vendor`, `/system`, `/usr`, `/sys`, `/persist`, relative `ADSP_LIBRARY_PATH`/`ADSP_AVS_CFG_PATH`, and Layout B flat `sensors/sns_reg_version` all refused (`AEE_EUNSUPPORTED` or `AEE_EFAILED` for missing `/etc`); `9` directory/trailing-slash write paths refused (`-EISDIR`); `9` symlink escape probes across both `sensors/registry/` and `sensors/registry/registry/` refused (`-ELOOP`/`-ENOTDIR`, external `victim.txt` and `sns_reg.conf` intact, read-only `registry/registry/registry/sns_reg_version` symlink still readable); `mkdir` succeeds only inside `sensors/registry/` (`../sub1`, `registry/sub2/`) and refuses read-only/symlink/existing/missing-parent paths; `1,000` repeated `temp.json` write/flush/close/readback cycles, interleaved multi-fd I/O, `HEXAGONFS_MAX_FD` exhaustion/recovery, and `4`-thread concurrent `apps_std` runs all pass.
3. **Unpacked `.deb` wrapper & binary check:** `debroot/usr/bin/hexagonrpcd` selects `-f /dev/fastrpc-sdsp -d sdsp` on `qcom,sm8450` and `adsp` on `qcom,waipio`; `debroot/usr/libexec/hexagonrpc/hexagonrpcd` loads cleanly against `debroot/usr/lib/aarch64-linux-gnu/libhexagonrpc.so.0.4`.

### Security Limits & Missing Protocol Operations

- **Systemd / filesystem permissions:** `debian/hexagonrpcd.service` keeps `ProtectSystem=strict` (`User=fastrpc`, no `ReadWritePaths=`), and live `/var/lib/droid-juicer/sensors/` is `root:fastrpc` `a+rX`; live persistent writes remain blocked until packaging defines a dedicated writable state path or `ReadWritePaths=` without exposing `/sensors/config/` or `/dsp/`.
- **Symlinks & traversal boundaries:** Write/create/`mkdir` paths enforce `O_NOFOLLOW` at every segment inside `sensors/registry/`, while read-only opens retain symlink traversal for `Layout A`'s `sns_reg_version -> ../sns_reg_version` link. Relative `..` traversal from `ADSP_LIBRARY_PATH` / `ADSP_AVS_CFG_PATH` can reach `/mnt/vendor/persist/sensors/registry/` via `/`, though writes remain confined to `<fw_dir>/sensors/registry/`.
- **Resource & concurrency limits:** No per-file byte quota, rate limit, or cross-process file lock is enforced in `apps_std`; `apps_std_ctx` assumes single-threaded FastRPC listener dispatch per instance.
- **Missing protocol operations:** `0.4.0-2` `interp2` dispatch uses 5-bit `REMOTE_SCALARS_METHOD(sc)` (`0..31`), so `fopen` (`[0]`), `freopen` (`[1]`), `rmdir` (`[30]`), `ftell`/`fgetpos`/`fsetpos`/`rewind`/`flen`, and extended (`>31`) `apps_std` calls such as `frename` and `fremove` remain unimplemented (returning `AEE_EUNSUPPORTED` cleanly). `adsp_listener_get_in_bufs2` (`[5]`) for `>256B` FastRPC kernel payloads is wired in `listener.c` but untested against `/dev/fastrpc-sdsp` ioctls.
- **No live/cold-boot equivalence:** Synthetic tests do not verify SLPI live registry persistence, cold-boot SUID timing, or whether boot retry duration improves on-device; `#73` remains open.

## Isolated `hexagonrpc 0.4.0-2+sm8450.3` Scoped `frename`/`fremove` & Service Hardening Verification (`2026-12-15`)

Verified in a private user-owned workspace (`/home/user/sm8450-73-hex/wr-ext-work/`, mode `700`; logs mode `600`) on `mb009` (`RMX3300`, kernel `7.3.0-g459a098911d5`, `boot_id` `20a23f5c-4223-422f-8b18-48e21095b58a`) using synthetic temporary directories only (zero unit calibration/user data, without installing packages or touching `/usr`, `/etc`, `/var/lib/droid-juicer`, `/dev/fastrpc*`, or restarting `hexagonrpcd`/`iio-sensor-proxy`/`deck`; `dpkg -V hexagonrpcd iio-sensor-proxy libssc2 libssc-bin` clean):

### SLPI ABI & Source/Build Artifact Identity (SHA-256)

- **SM8450 SLPI `apps_std` interface (`slpi.b14` read-only descriptor check):** `34` methods (`0..33`); `fremove` is slot `24` (`1` string in, `0` out), `stat` is slot `31`, `ftrunc` is slot `32` (kept unimplemented -> `AEE_EUNSUPPORTED`), `frename` is slot `33` (`2` strings in, `0` out; extended `>30` method ID sent in `decoded[0]` with `REMOTE_SCALARS_METHOD(sc) == 31`).
- **Staged patch `0004` (`patch -F0 -p1` clean on `0.4.0-2` + `0001`..`0003`):**
  - `0004-hexagonrpcd-add-scoped-frename-fremove-and-service-R.patch` (`36130` B): `23beb2673b3a8683c71f7b44251ae6e2235c287c85b25795a67cbe69c985ab01`
- **Isolated `3.0 (quilt)` package rebuild (`dpkg-source -b` `rc=0`, `dpkg-source -x` `rc=0`, `dpkg-buildpackage -us -uc -b -d` `rc=0`, `meson test` `3/3` passed):**
  - `hexagonrpc_0.4.0-2+sm8450.3.dsc` (`1390` B): `a744dedeb5f36a1b5777b7c88706ad8cd288ba6156c94367a53772d417663c81`
  - `hexagonrpc_0.4.0-2+sm8450.3.debian.tar.xz` (`26704` B): `e0a048786b58f407df356ff63defc57f1ff17e7fc7f489231daf01d8cf8f6971`
  - `hexagonrpcd_0.4.0-2+sm8450.3_arm64.deb` (`29464` B): `f44c487d54445c40b8d934c3631c9159dacd1dd8ea39230e7f5bcd8bd01df495` (`Depends: udev, systemd | systemd-standalone-sysusers | systemd-sysusers, libc6 (>= 2.34), libhexagonrpc0.4 (>= 0.4.0)`, zero `RPATH`/`RUNPATH`)
  - `libhexagonrpc0.4_0.4.0-2+sm8450.3_arm64.deb` (`7876` B): `18822797e800845b7aba5cfb812cb01efc45fd6ce69f0cdc9cc781d19a88b539`
  - `libhexagonrpc-dev_0.4.0-2+sm8450.3_arm64.deb` (`5928` B): `3ff2034b2db802787ffc98088236dcc9b4d09714a7cf15449a6595b8a678afdb`
  - `hexagonrpcd-dbgsym_0.4.0-2+sm8450.3_arm64.deb` (`71052` B): `01f301b923beb22c45a80b93589eecc4d7e6a45f2b3b14ed3ba7ea4473540ce4`
  - `libhexagonrpc0.4-dbgsym_0.4.0-2+sm8450.3_arm64.deb` (`7796` B): `59eb859d2284012d7ad1be32dcc5aeab63e9d25153b0748c427a537b69551102`
  - Unpacked payloads (`debroot`): `usr/libexec/hexagonrpc/hexagonrpcd` (`68912` B, `6d341213...`), `usr/bin/hexagonrpcd` (`904` B, `452db3b2...`), `usr/lib/systemd/system/hexagonrpcd.service` (`967` B, `628e9882...`; `systemd-analyze verify --man=no` `rc=0`).

### Baseline vs Patched Synthetic Regression Results

1. **Before vs After (`repro_sm8450_2` vs `repro_sm8450_3` on synthetic Layout A):**
   - **Prior `0.4.0-2+sm8450.2`:** `n_procs=32`, `fremove[24]=NULL`, `frename[33]=NULL`; `../temp.json` open/write/fflush/fclose/readback (`40` B) -> `rc=0`; `frename ../temp.json -> ../temp.renamed.json` -> `rc=14` (`Unexpected buffer count: 1f030000` hitting `stat[31]`); `fremove` -> `rc=20` (`AEE_EUNSUPPORTED`); `ext[32]` (`ftrunc`) and `ext[34]` (`oob`) -> `rc=14`.
   - **Patched `0.4.0-2+sm8450.3`:** `n_procs=34`, `fremove[24]=impl`, `frename[33]=impl`; `../temp.json` open/write/fflush/fclose/readback (`40` B) -> `rc=0`; `frename ../temp.json -> ../temp.renamed.json` -> `rc=0` with exact `40` B readback (`rc=0`); `fremove ../temp.renamed.json` -> `rc=0` (subsequent `fremove` -> `rc=1`); symlink escapes (`escape_file`, `escape_dir/pwn.txt`) refused for `fremove`/`frename` (`rc=1`, `-ELOOP`/`-ENOTDIR`); outside-root `/vendor/etc/sensors/config/ro.json` and traversal `../../sns_reg.conf` refused (`rc=20`, `AEE_EUNSUPPORTED`); `ext[32]` (`ftrunc`) and `ext[34]` (`oob`) return `lret=0` (non-fatal) with `rc=20` (`AEE_EUNSUPPORTED`).
2. **`meson test` (`3/3` passed: `iobuffer` `0.02s`, `hexagonfs` `0.01s`, `apps_std` `0.07s`; non-alignment UBSan `-Db_sanitize=undefined -Dc_args=-fno-sanitize=alignment`: `hexagonfs` + `apps_std` `2/2` passed; default UBSan hits pre-existing upstream unaligned `uint32_t` store at `iobuffer.c:215` during odd-length `outbufs_encode()`):**
   - **Extended `>30` listener & `stat`/`frename`/`fremove` coverage in `test_apps_std`:** verifies extended `stat` (`[31]`), non-fatal `AEE_EBADPARM` on truncated/missing/`<31` extended IDs, non-fatal `AEE_EUNSUPPORTED` on `ftrunc` (`[32]`) and `>=34` slots, cross-subdir (`virt_rw_dir` <-> `mapped_rw`) and `/persist` alias renames, atomic destination overwrite, wire codec roundtrips for `[24]` and `[33]`, refusal of `15` outside-root/traversal targets + virtual `"registry"` mountpoint/subdir + trailing slashes + `7` symlink traps (both `old` and `new`) + Layout B read-only `sns_reg_version`, and `HEXAGONFS_MAX_FD` exhaustion recovery.
3. **Systemd hardening draft (`debian/hexagonrpcd.service`, not installed live):** adds `ReadWritePaths=-/var/lib/droid-juicer/sensors/sensors/registry` under `ProtectSystem=strict`, keeping `/var/lib/droid-juicer/sensors/sensors/config/` and `/var/lib/droid-juicer/sensors/dsp/` read-only; live `/var/lib/droid-juicer/sensors/sensors/registry` currently has `root:fastrpc` `0755` permissions, so host DAC ownership/mode and cold-boot acceptance remain open under `#73` (alongside unimplemented `fopen` `[0]`, `freopen` `[1]`, `rmdir` `[30]`, `ftrunc` `[32]`, and `ftell`/`fgetpos`/`fsetpos`/`rewind`/`flen`).

## Isolated `hexagonrpc 0.4.0-2+sm8450.4` Registry Directory-Depth Alignment (`2026-12-15`)

Verified in a private user-owned workspace (`/home/user/sm8450-73-hex/depth-work/`, mode `700`; logs mode `600`) on `mb009` (`RMX3300`, kernel `7.3.0-g459a098911d5`, `boot_id` `20a23f5c-4223-422f-8b18-48e21095b58a`, `cold` mode) using synthetic temporary directories only (zero unit calibration/user data, without installing packages or touching `/usr`, `/etc`, `/var/lib/droid-juicer`, `/dev/fastrpc*`, or restarting `hexagonrpcd`/`iio-sensor-proxy`/`deck`; `dpkg -V hexagonrpcd iio-sensor-proxy libssc2 libssc-bin` clean).

### Android Path Semantics & Build Artifact Identity (SHA-256)

- **Established Android layout semantics (read-only evidence):** static `/var/lib/droid-juicer/sensors/sensors/sns_reg.conf` (`/vendor/etc/sensors/sns_reg_config`) specifies `file=output=/mnt/vendor/persist/sensors/registry/registry` and `property=...=/mnt/vendor/persist/sensors/registry/file{1,2}`; [`gt2pro-sensors-init`](gt2pro-sensors-init) copies `PARTLABEL=persist/sensors/registry/sns_reg_version` to `<fw_dir>/sensors/registry/sns_reg_version` (`10` B) and `persist/sensors/registry/registry/*` (`245` files) to `<fw_dir>/sensors/registry/registry/` with symlink `registry/sns_reg_version -> ../sns_reg_version`; live `/var/lib/droid-juicer/sensors/sensors/sns_reg_version` (`10` B) also coexists outside `registry/`.
- **Staged patch `0005` (`patch -F0 -p1` clean on `0.4.0-2` + `0001`..`0004`):**
  - `0005-hexagonrpcd-align-nested-SLPI-registry-directory-dep.patch` (`28062` B): `f0aac88c7355f15144d405b0c27b7a143f55def44f30dc14b11e838e22a9f37c`
- **Isolated `3.0 (quilt)` package rebuild (`dpkg-source -b` `rc=0`, `dpkg-source -x` `rc=0`, `dpkg-buildpackage -us -uc -b -d` `rc=0`, `meson test` `3/3` passed):**
  - `hexagonrpc_0.4.0-2+sm8450.4.dsc` (`1390` B): `17608ac5b7f699910ce56ccf75f52ec4a20803e723950b9b0ba19a32252d01d3`
  - `hexagonrpc_0.4.0-2+sm8450.4.debian.tar.xz` (`29188` B): `bc59bd38dd215302bafd32295857b692da21e689feb57a174f1bdb12823d1303`
  - `hexagonrpcd_0.4.0-2+sm8450.4_arm64.deb` (`29896` B): `09c89695b3e8670df06037d271c0d8c43d302e9a372d83df3409d2c1e5c66a06` (`Depends: udev, systemd | systemd-standalone-sysusers | systemd-sysusers, libc6 (>= 2.34), libhexagonrpc0.4 (>= 0.4.0)`, zero `RPATH`/`RUNPATH`)
  - `libhexagonrpc0.4_0.4.0-2+sm8450.4_arm64.deb` (`8080` B): `73ef072179323c3dc011d3ab277f54d4753b2e2d9247446508ae972df665173a`
  - `libhexagonrpc-dev_0.4.0-2+sm8450.4_arm64.deb` (`6120` B): `17f9fb9f82b31ca9748ec126ab80b40260cf0e9ead938787ae934d983efd46bd`
  - `hexagonrpcd-dbgsym_0.4.0-2+sm8450.4_arm64.deb` (`71792` B): `c9aa8869697cb8f83ae59802321b4d8f2d4131e89fd91ae1cf9ee801d54562f2`
  - `libhexagonrpc0.4-dbgsym_0.4.0-2+sm8450.4_arm64.deb` (`7800` B): `92916ae24903790fd8f56587917f83179a877f68f005a8649e9f2783d661729e`
  - Unpacked payloads (`debroot`): `usr/libexec/hexagonrpc/hexagonrpcd` (`68912` B, `0b8ffbc3...`), `usr/bin/hexagonrpcd` (`904` B, `452db3b2...`), `usr/lib/systemd/system/hexagonrpcd.service` (`967` B, `628e9882...`; `systemd-analyze verify --man=no` `rc=0`).

### Baseline vs Patched Synthetic Regression Results

1. **Before vs After (`repro_depth_0.4.0-2` & `repro_depth_sm8450_3` vs `repro_depth_sm8450_4`):**
   - **Layout A (`gt2pro-sensors-init` nested, pre-existing `sns_reg_version`):** `0.4.0-2` and `+sm8450.3` `opendir` on `/mnt/vendor/persist/sensors/registry/registry` and `/persist/sensors/registry/registry` returned `[.,..,escape_dir,escape_file,registry,sns_reg_version]` and `read(.../registry/dummy_0_platform.config)` failed `rc=1`; `+sm8450.4` `opendir` on both aliases returns `[.,..,dummy_0_platform.config,sns_reg_version]` (`dummy_0_platform.config` read `rc=0`, `../sns_reg_version` read/write `rc=0`, `../temp.json` write/rename/remove `rc=0`).
   - **Layout A with missing `sensors/registry/sns_reg_version` + stray `sensors/sns_reg_version`:** `+sm8450.3` erroneously shadowed `../sns_reg_version` with read-only `sensors/sns_reg_version` (`read` `rc=0`, `write` `rc=20`); `+sm8450.4` leaves stray `sensors/sns_reg_version` untouched (`../sns_reg_version` `read` `rc=1`, `write` `rc=0` creating `sensors/registry/sns_reg_version`, `dummy_0_platform.config` read `rc=0` on both aliases).
   - **Layout B (flat `man hexagonrpcd` + read-only `sensors/sns_reg_version`, plus missing variant):** `opendir` and `read` on both `/mnt/vendor/persist` and `/persist` expose `dummy_0_platform.config` directly (`rc=0`), pre-existing `sensors/sns_reg_version` stays read-only (`read` `rc=0`, `write` `rc=20`), missing `sns_reg_version` returns `rc=1` on read and creates inside `sensors/registry/` on write (`rc=0`), and `../temp.json` stays confined inside `sensors/registry/`.
   - **Boundaries & symlink traps:** symlink `sensors/registry/registry -> outside` is ignored by `lstat` (`!S_ISDIR`), symlink `sensors/sns_reg_version -> outside` is ignored (`!S_ISREG`), outside-root `/vendor/etc/sensors/config/ro.json` and traversal `../../sns_reg.conf` return `rc=20`, symlink escapes (`../escape_file`, `escape_dir/pwn.txt`) return `rc=1`, and `outside/victim.txt` stays intact.
2. **Test suites (`meson test`):**
   - **Baseline `0.4.0-2` (`build-0.4.0`):** `2/2` passed (`iobuffer` `0.02s`, `hexagonfs` `0.01s`; no `apps_std` suite).
   - **Prior `+sm8450.3` (`build-sm8450-3`):** `3/3` passed (`iobuffer` `0.02s`, `hexagonfs` `0.01s`, `apps_std` `0.04s`).
   - **Patched `+sm8450.4` (`build-patched` + `dpkg-buildpackage`):** `3/3` passed (`iobuffer` `0.02s`, `hexagonfs` `0.02s`, `apps_std` `0.07s`); non-alignment UBSan (`-Db_sanitize=undefined -Dc_args=-fno-sanitize=alignment`) `hexagonfs` + `apps_std` `2/2` passed (`0.03s`, `0.04s`).

*Scope boundary:* Live `hexagonrpcd` (`0.4.0-2`), `/var/lib/droid-juicer/sensors/`, and local overrides remain untouched; synthetic Layout A/B depth alignment does not prove live SLPI boot behavior without rebuilt-package cold-boot testing under `#73`.

## Acceptance Notes Before Retiring Local Drop-ins

Keep all three local drop-ins active until every item in the corresponding group is verified on cold boot with upgraded distro packages:

1. **Retiring `/etc/systemd/system/hexagonrpcd.service.d/override.conf`:**
   - Packaged `hexagonrpcd` wrapper includes `"qcom,sm8450"` (and on hybrid-DTB `mb009`, `/proc/device-tree/compatible` matches either `"qcom,sm8450"` or `"qcom,waipio"`), selects `/dev/fastrpc-sdsp` + `-d sdsp`, and passes the droid-juicer/populated `fw_dir` without env overrides.
   - Packaged `hexagonrpcd.service` orders cleanly after `gt2pro-sensors-init.service` (or `droid-juicer`) and waits for `/dev/fastrpc-sdsp` readiness.
2. **Retiring `/etc/udev/rules.d/81-gt2pro-iio-sensor-proxy.rules`:**
   - Packaged `80-iio-sensor-proxy.rules` includes `ssc-accel`, `ssc-light`, `ssc-proximity`, and `ssc-compass` on `fastrpc-sdsp` without matching `fastrpc-sdsp-secure` (`0` duplicate SSC discovery lines under `G_MESSAGES_DEBUG=all`).
3. **Retiring `/etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf` (and `LD_PRELOAD=/usr/local/lib/gt2pro-sensor-proxy-fix.so`):**
   - `hexagonrpcd` resolves `..` `sns_reg_version` paths cleanly (`0` `sns_reg_version: No such file or directory` and `0` `sns_reg_version for writing` lines) and host `sensors/registry` file depth matches `rpcd_builder.c` (`SENSORS_REGISTRY`), AND either `hexagonrpcd` handles SLPI `temp.json` writes / read-only registry cleanly or `iio-sensor-proxy`/`libssc` cold-boot SUID discovery succeeds beyond SLPI registry startup without `ExecStartPre` `ssccli` retry overrides (verified via rebuilt-package cold boot).
   - `iio-sensor-proxy` either owns `net.hadess.SensorProxy` after `find_sensors()` or broadcasts `PropertiesChanged` on `Has*` updates so already-running `deck`, `gsd-power`, and `gsd-media-keys` claim sensors on cold boot without `LD_PRELOAD`.
   - Upright SLPI accel axis orientation (`#104`: `normal` when upright, verified via `monitor-sensor` and `deck`/`keel` `DisplayConfig` transform `0`) is handled cleanly without `gt2pro-sensor-proxy-fix.so` X/Y negation.

## Live Package Installation & Service-Restart Verification (`2026-12-15`)

Verified live on `mb009` (`RMX3300`, kernel `7.3.0-g459a098911d5`, `boot_id` `20a23f5c-4223-422f-8b18-48e21095b58a`, `cold` mode) with all local sensor drop-in workarounds disabled and without touching `deck`, `keel`, `rudder`, network, or graphics services. A private mode-`700` rollback backup (`/home/user/sm8450-73-rollback/`) holds the stock `.deb`s (`hexagonrpcd_0.4.0-2` `cc35eb45...`, `libhexagonrpc0.4_0.4.0-2` `c89ec3fa...`, `iio-sensor-proxy_3.9-1` `a72d111c...`), the three removed override/udev files, `gt2pro-sensor-proxy-fix.so`, `gt2pro-sensors-init`, and a pre-install snapshot of `/var/lib/droid-juicer/sensors/sensors/registry/`.

### Live Integration Gaps Closed

1. **Hybrid-DTB `qcom,waipio` selection & systemd restart in `hexagonrpcd` (`0006`):** Live `/proc/device-tree/compatible` on `mb009` exposes `qcom,waipio-mtp qcom,waipio qcom,mtp` rather than `qcom,sm8450`. [patches/hexagonrpc/0006-debian-bin-hexagonrpcd-select-sdsp-for-qcom-waipio.patch](patches/hexagonrpc/0006-debian-bin-hexagonrpcd-select-sdsp-for-qcom-waipio.patch) (`1167` B, `431311a2104a9462018b7694740e58b7a5bce3e5853ef045096a8ecb4e68104a`) adds `"qcom,waipio"` alongside `"qcom,sm8450"` in `debian/bin/hexagonrpcd` and adds `Restart=on-failure` / `RestartSec=2` to `debian/hexagonrpcd.service`.
2. **SLPI `fd == 2` stdio truncation bug in `hexagonfs` (`0007`):** When `<fw_dir>/acdb/` is absent, `fastrpc_apps_std_init()` fails to open `/vendor/etc/acdbdata/` and leaves slot `2` free; the first `apps_std_fopen_with_env()` returns `fd=2`. Live `HEXAGONRPC_VERBOSE` + RPC tracing showed SM8450 SLPI `sns_registry` skips `fwrite`/`fclose` on `fd=2` and immediately calls `frename(temp.json, alsps_platform.prox.fac_cal)`, truncating the `463` B proximity factory calibration file to `0` B. [patches/hexagonrpc/0007-hexagonfs-reserve-stdio-fd-numbers-0-2.patch](patches/hexagonrpc/0007-hexagonfs-reserve-stdio-fd-numbers-0-2.patch) (`1583` B, `a52f642ce7f956c72c6ad9d42432ef992c7105efbfe6fc5b136fbda0c8558eb3`) reserves slots `0..2` in `allocate_file_number()` so allocated fds are always `>= 3`, and adds a `fd >= 3` assertion in `tests/test_apps_std.c`.
3. **Native `ACCEL_MOUNT_MATRIX` (`#104`) & `hexagonrpcd` ordering in `iio-sensor-proxy` (`0003`):** [patches/iio-sensor-proxy/0003-udev-set-sm8450-accel-mount-matrix-and-order-after-h.patch](patches/iio-sensor-proxy/0003-udev-set-sm8450-accel-mount-matrix-and-order-after-h.patch) (`5746` B, `6d7dcfaabf3c110ae40ed74a7563540dbfcca21dcac687afee9ae37deed92b92`) sets `ENV{ACCEL_MOUNT_MATRIX}="-1, 0, 0; 0, -1, 0; 0, 0, 1"` on `fastrpc-sdsp` when `ATTR{[devicetree/base]compatible}` matches `realme,gt2pro*|qcom,sm8450*|qcom,waipio*` (and `ACCEL_MOUNT_MATRIX` is unset), adds `After=hexagonrpcd.service` to `data/iio-sensor-proxy.service.in`, and adds DT-compatible udev and mount-matrix X/Y-inversion tests in `tests/integration-test.py`.
4. **Host registry ownership in [`gt2pro-sensors-init`](gt2pro-sensors-init):** Updated to grant `fastrpc:fastrpc` `u+rwX,go=rX` recursively on `${REG_ROOT}` (`/var/lib/droid-juicer/sensors/sensors/registry`, including `registry/`) while keeping `socinfo/`, `sensors/config/`, and `sensors/sns_reg.conf` `root:fastrpc` read-only (`u+rwX,go=rX`), with regression coverage in [`tools/testing/gt2pro/test_sensors_init.py`](../../tools/testing/gt2pro/test_sensors_init.py).

### Built & Installed Package Identity (SHA-256)

- **`hexagonrpc 0.4.0-2+sm8450.5` (intermediate `qcom,waipio` wrapper build; `meson test` `3/3`, `systemd-analyze verify` `rc=0`, zero `RPATH`/`RUNPATH`):**
  - `hexagonrpc_0.4.0-2+sm8450.5.dsc` (`1390` B): `664399cca7f0e86c69dcdfa09fa2f6675f38e5adc58f93986db76961b08acdc6`
  - `hexagonrpc_0.4.0-2+sm8450.5.debian.tar.xz` (`29296` B): `48356f1a6e962ce92f45b9508524262f0d13d9dd52e55e09900acf8f7fe16f30`
  - `hexagonrpcd_0.4.0-2+sm8450.5_arm64.deb` (`30148` B): `a763631bbee1da904be9dbea8e58a7407251062c02606e24aaa6289bc8b5d189`
  - `libhexagonrpc0.4_0.4.0-2+sm8450.5_arm64.deb` (`8172` B): `f97f64c2b97092cc9d3a0c3587a4b0a791f83b7441ff4eecd64384cc3688909e`
- **`hexagonrpc 0.4.0-2+sm8450.6` (installed live; `meson test` `3/3`, `systemd-analyze verify` `rc=0`, zero `RPATH`/`RUNPATH`):**
  - `hexagonrpc_0.4.0-2+sm8450.6.dsc` (`1390` B): `9b9c10bda8ad0c9799c1eb1099c88d42e74fb41ced7492b20f52b56f11a62536`
  - `hexagonrpc_0.4.0-2+sm8450.6.debian.tar.xz` (`29808` B): `4bc4cd1a53c8148a41fd296a523d663f92aa0c13ea4d846992417d3e48f7d4c6`
  - `hexagonrpcd_0.4.0-2+sm8450.6_arm64.deb` (`30288` B): `63f116023b8dc6ce222a2eb9349ab308c4b7701e87ad58c9d2fd200647aaba23`
  - `libhexagonrpc0.4_0.4.0-2+sm8450.6_arm64.deb` (`8328` B): `b424491163070e1f3740b6f1534467f9d5e9c95245e69bb1dfaf6f6dc8cd32c5`
  - `libhexagonrpc-dev_0.4.0-2+sm8450.6_arm64.deb` (`6380` B): `276feb84e112bffd8408fa646036ed86622d8dbe75862f12241824ac3400d63c`
- **`iio-sensor-proxy 3.9-1+sm8450.2` (installed live; `meson test` `3/3`, `integration-test.py` `24/24` against `debroot`, `systemd-analyze verify` `rc=0`, zero `RPATH`/`RUNPATH`):**
  - `iio-sensor-proxy_3.9-1+sm8450.2.dsc` (`1289` B): `153ed4ca49e53e210a47d46aaf321ee28526bacbf210f0623adaa05786fa8f4c`
  - `iio-sensor-proxy_3.9-1+sm8450.2.debian.tar.xz` (`12560` B): `fcb7c0138fb56764a127022caf2a8aafde941a74c1813cbeac82c7890abe247a`
  - `iio-sensor-proxy_3.9-1+sm8450.2_arm64.deb` (`37704` B): `9f32a318bbecb35dd8ddbbc95c56219970b29287ac69b153fbb5f1c47530c9a9`
  - `iio-sensor-proxy-dbgsym_3.9-1+sm8450.2_arm64.deb` (`115140` B): `24b7c2ac084d7fd23fcd05bda13a8e8394870fc4dd9f0bd7dd308c57c70a6869`

### Live Service-Restart Results (Overrides Removed)

- Installed `libhexagonrpc0.4` + `hexagonrpcd` `0.4.0-2+sm8450.6` and `iio-sensor-proxy` `3.9-1+sm8450.2` (`dpkg -V` clean); removed `/etc/systemd/system/hexagonrpcd.service.d/override.conf`, `/etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf`, `/etc/udev/rules.d/81-gt2pro-iio-sensor-proxy.rules`, and `/usr/local/lib/gt2pro-sensor-proxy-fix.so`.
- Synced and ran `/usr/local/sbin/gt2pro-sensors-init` (`test_sensors_init.py` `2/2` passed plus root `fastrpc` ownership check); restored `alsps_platform.prox.fac_cal` (`463` B) from rollback backup before restarting with `+sm8450.6`.
- `udevadm info /dev/fastrpc-sdsp` reports `IIO_SENSOR_PROXY_TYPE=ssc-accel ssc-light ssc-proximity ssc-compass` and `ACCEL_MOUNT_MATRIX=-1, 0, 0; 0, -1, 0; 0, 0, 1`.
- `hexagonrpcd` (`fastrpc:fastrpc`) runs `/usr/libexec/hexagonrpc/hexagonrpcd -f /dev/fastrpc-sdsp -d sdsp -s -R /var/lib/droid-juicer/sensors/`; `iio-sensor-proxy` runs without `LD_PRELOAD` and owns `net.hadess.SensorProxy` (`:1.171`).
- Journal since restart (`2026-12-15 18:31:18` UTC) has `0` `sns_reg_version` ENOENT lines, `0` `temp.json` / `for writing` refusal lines, and `0` `'registry' sensor unavailable` lines; `alsps_platform.prox.fac_cal` updated cleanly (`463` B, `dynamic_cali_offset` `ver: 169246`, `0` empty registry files).
- `monitor-sensor` reported `Has accelerometer (orientation: normal, tilt: vertical)`, `Has ambient light sensor (value: 0.000000, unit: lux)`, `Has proximity sensor (near: 0)`, and `Has compass` (`233.705170`); `org.gnome.Mutter.DisplayConfig.GetCurrentState` remained at transform `0` (`1080x2412@120`).

*Scope boundary (pre-reboot):* All live verification above ran via `systemctl restart` on `boot_id` `20a23f5c-4223-422f-8b18-48e21095b58a` before the cold-boot verification below.

## Cold-Boot Verification Without Sensor Drop-ins (`2026-12-15`)

Supervisor-executed cold boot on `mb009` (`RMX3300`, kernel `7.3.0-g459a098911d5`, `boot_id` `531d75ee-e1ab-47a1-afdb-8871cbb1d9ff`, `uptime -s` `2026-12-15 18:57:30`, `/sys/kernel/reboot/mode` = `cold`) with rollback snapshots preserved under `/home/user/sm8450-73-rollback/` (`coldboot-pre.txt`, `coldboot-post.txt`, `SHA256SUMS`, `debs/`, `overrides/`, `sensors-state/`).

### Measured Cold-Boot State

- **Packages (`dpkg -V` clean, exit `0`):** `hexagonrpcd` `0.4.0-2+sm8450.6`, `libhexagonrpc0.4` `0.4.0-2+sm8450.6`, `iio-sensor-proxy` `3.9-1+sm8450.2`.
- **No sensor drop-ins active:** `/etc/systemd/system/hexagonrpcd.service.d/override.conf`, `/etc/systemd/system/iio-sensor-proxy.service.d/10-gt2pro-ssc.conf`, and `/etc/udev/rules.d/81-gt2pro-iio-sensor-proxy.rules` remain absent (`DropInPaths=` and `Environment=` empty on both `hexagonrpcd.service` and `iio-sensor-proxy.service`); `hexagonrpcd.service`, `iio-sensor-proxy.service`, and `gt2pro-sensors-init.service` are `active` with `0` failed systemd units.
- **Processes & D-Bus ownership:** `hexagonrpcd` (`fastrpc`, PID `737`) runs `/usr/libexec/hexagonrpc/hexagonrpcd -f /dev/fastrpc-sdsp -d sdsp -s -R /var/lib/droid-juicer/sensors/`; `iio-sensor-proxy` (`root`, PID `674`) runs `/usr/libexec/iio-sensor-proxy` with `0` `LD_*` environment variables, `0` `/proc/*/maps` hits for `gt2pro-sensor-proxy-fix.so`, and owns `net.hadess.SensorProxy` (`:1.13`).
- **Boot journal counts (`hexagonrpcd.service` / `iio-sensor-proxy.service`):** `0` `sns_reg_version` ENOENT lines, `0` `for writing` refusal lines, and `0` `'registry' sensor unavailable` lines (`journalctl -b -u hexagonrpcd.service -u iio-sensor-proxy.service` shows only the 3 systemd start lines at `18:57:31`..`18:57:33`). *(Note: un-filtered whole-boot `journalctl -b` greps in `coldboot-post.txt` matched `1` line each for `sns_reg_version` and `for writing` solely from the `sudo` command line that ran the check.)*
- **Registry integrity:** `0` empty files (`249` total files) under `/var/lib/droid-juicer/sensors/sensors/registry`; `.fac_cal` files (`ak0991x_0_platform.mag.fac_cal*`, `alsps_platform.als.fac_cal`, `alsps_platform.cct.fac_cal`, `bmi26x_0_platform.accel.fac_cal`) were rewritten cleanly at `18:57:31`..`18:57:32` UTC (`alsps_platform.prox.fac_cal` stays `463` B and updates cleanly on sensor activity).
- **Sensor stream & `deck` orientation:** `monitor-sensor` reports `Has accelerometer (orientation: normal, tilt: vertical)`, `Has ambient light sensor (value: 0.000000, unit: lux)`, `Has proximity sensor (near: 0)`, and `Has compass` (`313.193634` -> `233.919556`); `org.gnome.Mutter.DisplayConfig.GetCurrentState` (`deck`) reports transform `0` (`1080x2412@120` on `DSI-1`).

### Known Residual & `gt2pro-rootfs-sync` Migration Status (`#73` Stays Open)

- **Repo version-gated migration (`2026-12-15`, isolated temp-root/chroot/overlayfs verified):**
  - [`gt2pro-rootfs-sync`](gt2pro-rootfs-sync) and its generated `gt2pro-early-setup` now query `dpkg-query` (`hexagonrpcd >= 0.4.0-2+sm8450.6`, `libhexagonrpc0.4 >= 0.4.0-2+sm8450.6`, and `iio-sensor-proxy >= 3.9-1+sm8450.2`, never trusting binary existence alone).
  - When all three patched packages are verified installed, `gt2pro-rootfs-sync` and `gt2pro-early-setup` suppress creation/compilation of `hexagonrpcd.service.d/override.conf`, `iio-sensor-proxy.service.d/10-gt2pro-ssc.conf`, `81-gt2pro-iio-sensor-proxy.rules`, `/usr/local/src/gt2pro-sensor-proxy-fix.c`, and `/usr/local/lib/gt2pro-sensor-proxy-fix.so`, and idempotently back up (mode `0700` under `/var/backups/gt2pro-sensor-migration/` with `cmp -s` + `SHA256SUMS` verification) before retiring pre-existing *managed* artifacts while preserving any unknown/custom files, symlinks, `gt2pro-sensors-init.service`, and all camera preloads (`gt2pro-megapixels-*-fix` + `/usr/local/bin/megapixels`).
  - On stock, old, partial/mixed, missing-package, or missing-metadata roots (including absent or corrupt `/opt/ssc-debs` with `--require-versions` in `gt2pro-early-setup` and [`scripts/build-gt2pro-set.sh`](../../scripts/build-gt2pro-set.sh)), the working drop-in + `gt2pro-sensor-proxy-fix.so` fallback is retained untouched.
  - [`gt2pro-ssc-debs-build`](gt2pro-ssc-debs-build) reproducibly stages and verifies `out/ssc-debs/` (`15` `.deb`s + `.dsc`/`.debian.tar.xz` source identity, `VERSIONS` `ed3c3b1e...`, `SHA256SUMS` `0cf8a942...`) from the pinned `#73` packages and `12` verified `forky/main` runtime dependency `.deb`s, updating `out/dist/SHA256SUMS` (`131ba519...`) without touching live `/`.
  - **Isolated test verification:** `sh -n` / `bash -n` / `py_compile` clean, `gt2pro-deb-bundle verify --name ssc-debs --src out/ssc-debs --require-versions` (`OK`), `test_sensors_init.py` (`2/2` `OK`), and `test_deb_bundles.py` (`17/17` `OK` across missing metadata + fake binaries, stock & partial/mixed versions, absent & corrupt bundles, unmanifested `wifi-debs` with newer `libdw1t64`, real `out/ssc-debs` `unshare -Ur -m` chroot upgrade + `dpkg -V` clean, `unshare` overlayfs `gt2pro-early-setup` live-like deploy & boot compilation/retirement, repeated idempotence, custom override/symlink preservation, and camera preload preservation).
- **Live deployment on `mb009` (`2026-12-15`, `boot_id` `531d75ee-e1ab-47a1-afdb-8871cbb1d9ff` unchanged):**
  - Pre-deploy `/usr/local/sbin/gt2pro-rootfs-sync` (`ce8f8741...`) and `/usr/local/sbin/gt2pro-early-setup` (`cb2918ca...`) were backed up with preserved permissions under `/var/backups/gt2pro-rootfs-deploy/20261215T202008Z` (`SHA256SUMS` verified `OK`).
  - Deployed reversibly from committed repo sources without running live `gt2pro-rootfs-sync` or `gt2pro-early-setup` and without retiring live `/usr/local/lib/gt2pro-sensor-proxy-fix.so` or `/usr/local/src/gt2pro-sensor-proxy-fix.c`: `/usr/local/sbin/gt2pro-rootfs-sync` (`79e5d382...`), `/usr/local/sbin/gt2pro-deb-bundle` (`5d3a2e77...`), `/usr/local/sbin/gt2pro-early-setup` (`a5e10fa7...`, generated from committed `gt2pro-rootfs-sync` in an isolated staging root), and `/usr/local/share/gt2pro/bundles/{gps,modem,ui}-debs.manifest` (`be846d1c...`, `0d1d335c...`, `ca0b046b...`).
  - Post-deploy read-only checks on `mb009` (`531d75ee`): all deployed file SHA-256 hashes match repo/generated artifacts (`cmp -s` clean), `/usr/local/sbin/gt2pro-deb-bundle verify --name wifi-debs --src /opt/wifi-debs` (`OK`) and `--dry-run --check iw --check rfkill` (`SKIP: wifi-debs: already installed (idempotent)`), installed `hexagonrpcd` / `libhexagonrpc0.4` (`0.4.0-2+sm8450.6`) and `iio-sensor-proxy` (`3.9-1+sm8450.2`) unchanged with `dpkg -V` clean, `gt2pro-sensors-init.service` / `hexagonrpcd.service` / `iio-sensor-proxy.service` all `active`, `0` failed units, and `boot_id` unchanged. (The subsequent `42ff3d1d` cold boot retired `.so`/`.c`, documented below; clean-image `ROOTFS_IMG` cold-boot testing and upstream/Debian integration remain open under `#73`.)

## Cold-Boot Retirement of Sensor Workarounds & Deployed Scripts (`2026-12-15`)

Supervisor-executed clean cold reboot on `mb009` (`RMX3300`, kernel `7.3.0-g459a098911d5`, `boot_id` `42ff3d1d-c4c5-4a21-87b4-021e60571881` replacing pre-reboot `531d75ee-e1ab-47a1-afdb-8871cbb1d9ff`, `uptime -s` `2026-12-15 21:11:31` UTC, `/sys/kernel/reboot/mode` = `cold`, `/boot/boot.img` `d82ffea35dd6bb675733c3995b827707680335696936ad879d7831d17d488b45`), verified post-boot via read-only probes without re-running `gt2pro-rootfs-sync` or `gt2pro-early-setup` manually and without restarting `hexagonrpcd`, `iio-sensor-proxy`, `deck`/`keel`/`rudder`, network, or graphics services:

- **`gt2pro-early-setup.service` retirement & backup:** `active (exited)` (`ExecMainStatus=0`, `PID 404`, `2026-12-15 21:11:24..21:11:26` UTC). `journalctl -b -u gt2pro-early-setup.service` records `SKIP: wifi-debs: already installed (idempotent)`, `SKIP: {ssc,ui,audio,camera,modem,gps}-debs: bundle absent (/opt/*-debs)`, and `INFO` retirement of `/usr/local/lib/gt2pro-sensor-proxy-fix.so` and `/usr/local/src/gt2pro-sensor-proxy-fix.c` into `/var/backups/gt2pro-sensor-migration/20261215T211126Z-404` (`SHA256SUMS` `2/2` `OK`: `.so` `4d0b37b3...`, `71488` B; `.c` `583180f5...`, `10943` B).
- **Deployed scripts & packages verified:** Live `/usr/local/sbin/gt2pro-rootfs-sync` (`a83a97ff8449c703b973c84b78a0dea091bdd62b8e638d239efe9469f45838da`) equals repo [`Documentation/realme-gt2pro/gt2pro-rootfs-sync`](gt2pro-rootfs-sync); `/usr/local/sbin/gt2pro-early-setup` (`d7e9a306aaa371b98c9f5956cd4ea70ee308bf7291f1d5fe8492a5fb84686051`) and `/usr/local/sbin/gt2pro-deb-bundle` (`5d3a2e772436333bc1f49b527a189eee658eadc79bb388366340d3f6939d4ce`) match deployed scripts. `hexagonrpcd` `0.4.0-2+sm8450.6`, `libhexagonrpc0.4` `0.4.0-2+sm8450.6`, and `iio-sensor-proxy` `3.9-1+sm8450.2` are `install ok installed` with `dpkg -V` (`rc=0`) and `dpkg --audit` (`rc=0`) clean.
- **Sensor workarounds remain absent:** `/usr/local/lib/gt2pro-sensor-proxy-fix.so`, `/usr/local/src/gt2pro-sensor-proxy-fix.c`, `/etc/systemd/system/hexagonrpcd.service.d`, `/etc/systemd/system/iio-sensor-proxy.service.d`, and `/etc/udev/rules.d/81-gt2pro-iio-sensor-proxy.rules` are all absent (`DropInPaths=` and `Environment=` empty on both `hexagonrpcd.service` and `iio-sensor-proxy.service`).
- **Services, udev & D-Bus:** `hexagonrpcd.service` (`active (running)`, `PID 1627`, `fastrpc`, `/usr/libexec/hexagonrpc/hexagonrpcd -f /dev/fastrpc-sdsp -d sdsp -s -R /var/lib/droid-juicer/sensors/`), `iio-sensor-proxy.service` (`active (running)`, `PID 1628`, `root`, `/usr/libexec/iio-sensor-proxy`, owns `net.hadess.SensorProxy` `:1.13`), and `gt2pro-sensors-init.service` (`active (exited)`, `PID 1501`, `ExecMainStatus=0`) are active with `0` failed systemd units (`systemctl --failed` empty). `udevadm info /dev/fastrpc-sdsp` reports `IIO_SENSOR_PROXY_TYPE=ssc-accel ssc-light ssc-proximity ssc-compass` and `ACCEL_MOUNT_MATRIX=-1, 0, 0; 0, -1, 0; 0, 0, 1`.
- **Boot journal & registry counts:** `journalctl -b -u hexagonrpcd.service -u iio-sensor-proxy.service` has `0` `sns_reg_version` errors, `0` `for writing` errors, and `0` `registry-unavailable` (`'registry' sensor unavailable`) errors. `/var/lib/droid-juicer/sensors/sensors/registry` has `249` files and `0` empty files.
- **Live sensor stream & `deck` orientation:** `timeout 5s monitor-sensor` reports `Has accelerometer (orientation: normal, tilt: vertical)`, `Has ambient light sensor (value: 0.000000, unit: lux)`, `Has proximity sensor (near: 0)`, and `Has compass` (`314.111786` -> `232.631332`). `deck.service` is `active` and `org.gnome.Mutter.DisplayConfig.GetCurrentState` reports transform `0` (`uint32 0`, `1080x2412@120` on `DSI-1`).
- **Remaining open gates (`#73` stays open):** Clean-image `ROOTFS_IMG` sync (`scripts/build-gt2pro-set.sh`) and upstream/Debian `forky/main arm64` acceptance of the `hexagonrpc`/`iio-sensor-proxy` patches.

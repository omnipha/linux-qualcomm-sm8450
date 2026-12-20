# Build and Flash Path — realme GT 2 Pro (`SM8450` / `taro`, `RE547F`)

This document describes how to build the baseline kernel and device tree from `omnipha_sm8450_defconfig` and how the device owner packages and flashes/boots them via bootloader `fastboot` on an unlocked realme GT 2 Pro (`RMX3300` CN / `RMX3301` global, device `RE547F`).

> [!NOTE]
> Boot, USB gadget, display, GPU, touch, WLAN, BT, UFS OTA, and camera sensor bring-up are now measured on `mb009` (`RMX3300` / `RE547F`); see [STATUS.md](STATUS.md) for current verified results and remaining gaps. The owner / operator performs flashing on the target unit within the slot-`a` allowlist.

## 1. Prerequisites

Host or self-hosted on-device (`mb009`) build tools (Ubuntu/Debian `forky`):

- `clang`, `lld`, `llvm` (`LLVM=1` build)
- `flex`, `bison`, `bc`, `libssl-dev`, `libelf-dev`, `pahole`, `python3`, `device-tree-compiler` (`dtc`), `kmod` (`depmod`)
- `mkbootimg` (`mkbootimg`, `unpack_bootimg` for Android Boot Image v4 packaging) and `android-sdk-platform-tools` (`adb`, `fastboot`, host flashing/recovery)
- `binutils` (`ar`), `tar`, `gzip`, `lz4`, `cpio`, `file`, and `apt` multi-arch `arm64` enabled on non-arm64 hosts (`dpkg --add-architecture arm64`) for reproducible `busybox-static:arm64` extraction
- `payload_dumper` (host recovery: extracting stock `boot.img` and `vendor_boot.img` from OTA `payload.bin`)

On a self-hosted `mb009` Debian `arm64` rootfs, install the packaging tools with `sudo apt-get install -y mkbootimg lz4 file kmod busybox-static`.

### Self-Hosted `mb009` Rescue-Build Toolchain Alignment (`#88`)

To keep self-hosted on-device builds on `mb009` (`Debian forky`) aligned with the known-good Ubuntu `21.1.8-6ubuntu1` rescue build (`~/rescue/7.3.0-g28e5916c1944/`) without modifying Debian system packages:

- **Ubuntu LLVM 21 toolchain**: [`build-gt2pro.sh`](../../build-gt2pro.sh) automatically prepends `/opt/ubuntu-llvm-21/bin` (`Ubuntu clang version 21.1.8 (6ubuntu1)`, `Ubuntu LLD 21.1.8`) to `PATH` when present (override with `LLVM_TOOLCHAIN_BIN=...`).
- **Disable `pahole` / BTF metadata drift**: `PAHOLE=false` is passed by default (`CONFIG_PAHOLE_VERSION=0`), matching the rescue host build (`omnipha_sm8450_defconfig` does not enable `CONFIG_DEBUG_INFO_BTF`).
- **Match cross-compile `CC_CAN_LINK` state**: `USERLDFLAGS=-fuse-ld=nonexistent` is passed by default during `Kconfig` (`scripts/cc-can-link.sh`) so native `arm64` keeps `# CONFIG_CC_CAN_LINK is not set`, avoiding the 3-byte `ikconfig` drift vs the `x86_64` cross-build (`0` differing bytes in `.text`/`.rodata`/`.data`/`ikconfig`; only the three 20-byte `NT_GNU_BUILD_ID` SHA-1 notes differ when `O=`/`srctree` paths change, verified on `28e5916c1944` `Image` size `22970376` B).
- **Static BusyBox pinning**: when byte-identical `initramfs.cpio.lz4` vs rescue (`BusyBox v1.37.0` `1:1.37.0-7ubuntu1`) is required instead of Debian `busybox-static:arm64` (`1:1.38.0-3+b2`), pass `--busybox /path/to/busybox` (or `BUSYBOX=...`).

## 2. Build the Kernel, Modules, and Device Trees

```sh
make -j"$(nproc)" O=out ARCH=arm64 LLVM=1 omnipha_sm8450_defconfig
make O=out ARCH=arm64 LLVM=1 olddefconfig
make -j"$(nproc)" O=out ARCH=arm64 LLVM=1 Image.gz modules dtbs
```

Expected key outputs:

- Kernel image: `out/arch/arm64/boot/Image.gz` (or uncompressed `out/arch/arm64/boot/Image`)
- realme GT 2 Pro DTB: `out/arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dtb`
- Upstream SM8450 reference DTBs: `out/arch/arm64/boot/dts/qcom/sm8450-{hdk,qrd,samsung-r0q,sony-xperia-nagara-pdx223,sony-xperia-nagara-pdx224}.dtb`

To build only the device trees:

```sh
make O=out ARCH=arm64 LLVM=1 dtbs
```

## 3. Consoles: Visible Display (`simpledrm` + `tty0`), UART (`ttyMSM0`), and USB Gadget (`ttyGS0`)

`omnipha_sm8450_defconfig` enables:

- **Visible display console**: `CONFIG_DRM_SIMPLEDRM=y`, `CONFIG_DRM_CLIENT_LIB=y`, `CONFIG_DRM_CLIENT_SELECTION=y`, `CONFIG_DRM_CLIENT_SETUP=y`, `CONFIG_DRM_GEM_SHMEM_HELPER=y`, `CONFIG_DRM_FBDEV_EMULATION=y`, `CONFIG_DRM_CLIENT_DEFAULT_FBDEV=y`, `CONFIG_FRAMEBUFFER_CONSOLE=y`, `CONFIG_FRAMEBUFFER_CONSOLE_DETECT_PRIMARY=y`, `# CONFIG_FRAMEBUFFER_CONSOLE_DEFERRED_TAKEOVER is not set`, `CONFIG_VT=y`, `CONFIG_VT_CONSOLE=y`, `CONFIG_LOGO=y`, `CONFIG_FONT_8x8=y`, `CONFIG_FONT_8x16=y`.
- **Early-boot ARM64 / QCOM baseline**: 4K pages (`CONFIG_ARM64_4K_PAGES=y`), 39-bit VA / 48-bit PA (`CONFIG_ARM64_VA_BITS_39=y`, `CONFIG_ARM64_PA_BITS_48=y`, matching stock 5.10.66), `# CONFIG_ARM64_LPA2`, `MTE`, `PTR_AUTH`, `BTI`, `E0PD`, `EPAN`, `POE`, `HAFT`, `GCS`, `LSUI`, `SVE`, `SME`, and `RANDOMIZE_BASE` disabled to avoid EL2/MMU early-boot traps; `CONFIG_QCOM_TZMEM_MODE_GENERIC=y`, `CONFIG_QCOM_SOCINFO=y`, `CONFIG_QCOM_SCM=y`, `CONFIG_QCOM_RPMH=y`, `CONFIG_QCOM_SMEM=y`, `CONFIG_QCOM_AOSS_QMP=y`, `CONFIG_SM_GCC_8450=y`, `CONFIG_RESET_QCOM_PDC=y`, `CONFIG_POWER_RESET_QCOM_PON=y`, `CONFIG_QCOM_GPI_DMA=y`, `CONFIG_QCOM_LLCC=y`, `CONFIG_QCOM_PBS=y` all built-in (`=y`).
- **Serial UART**: `CONFIG_SERIAL_QCOM_GENI=y`, `CONFIG_SERIAL_QCOM_GENI_CONSOLE=y`.
- **USB gadget serial console and Ethernet**: `CONFIG_USB_GADGET=y`, `CONFIG_USB_DWC3=y`, `CONFIG_USB_DWC3_DUAL_ROLE=y`, `CONFIG_USB_DWC3_QCOM=y`, `CONFIG_PHY_QCOM_USB_SNPS_FEMTO_V2=y`, `CONFIG_USB_CONFIGFS=y`, `CONFIG_USB_CONFIGFS_ACM=y`, `CONFIG_USB_CONFIGFS_RNDIS=y`, `CONFIG_USB_CONFIGFS_ECM=y`, `CONFIG_USB_CONFIGFS_NCM=y`, `CONFIG_USB_U_SERIAL=y`, `CONFIG_U_SERIAL_CONSOLE=y`, `CONFIG_USB_U_ETHER=y`.
- **Persistent crash logging (`pstore` / `ramoops`) and panic policy**: `CONFIG_PSTORE=y`, `CONFIG_PSTORE_RAM=y`, `CONFIG_PSTORE_CONSOLE=y`, `CONFIG_PSTORE_PMSG=y`, `# CONFIG_PSTORE_COMPRESS is not set` (uncompressed plain-text logs), `CONFIG_PANIC_TIMEOUT=5`.
- **Cmdline policy (`CONFIG_CMDLINE_FROM_BOOTLOADER=y`)**:
  - `omnipha_sm8450_defconfig` (`CONFIG_CMDLINE`) and [`build-gt2pro.sh`](../../build-gt2pro.sh) (`DEFAULT_CMDLINE`):
    `earlycon=tty0,115200n8 console=tty0 console=ttyMSM0,115200n8 console=ttyGS0 ignore_loglevel loglevel=8 initcall_debug printk.time=1 clk_ignore_unused pd_ignore_unused nokaslr panic=5 oops=panic`
  - [`scripts/build-gt2pro-set.sh`](../../scripts/build-gt2pro-set.sh) (`DEFAULT_CMDLINE`, used for Debian rootfs / OTA image sets):
    `earlycon=tty0,115200n8 console=ttyGS0 console=ttyMSM0,115200n8 console=tty0 ignore_loglevel loglevel=8 initcall_debug clk_ignore_unused pd_ignore_unused nokaslr printk.time=1 printk.devkmsg=on panic_on_no_udc=1 oops=panic panic=120 reboot=cold no_autorender root=PARTLABEL=linux rootfstype=ext4 rw rootwait debian_url=http://172.16.42.2:8081/debian-rootfs-ui-arm64.img`
  - `oops=panic panic=120 reboot=cold` converts oopses into panics and, when the kernel reaches panic handling, holds 120 s before `nvmem_reboot_mode_panic` reboots to bootloader fastboot (`18d1:d00d`) with normal cold reboot behavior (`reboot=cold`). [`gt2pro-kernel-update`](gt2pro-kernel-update) enforces split guards: a pre-flash `boot.img` v4 header gate (requiring a single canonical decimal `panic=<1..600>` in the `boot.img` cmdline without inspecting `vendor_boot.img`, DT `/chosen/bootargs`, `CONFIG_CMDLINE`, or bootloader-appended parameters) and a read-only post-boot runtime guard (`--check-runtime-panic`, checking effective left-to-right `/proc/cmdline` `panic=` against `/proc/sys/kernel/panic` in `1..600`, compatibility-accepting multiple bounded `panic=<1..600>` sources with a future-ordering diagnostic while rejecting missing, `0`, out-of-range, malformed, shadowed unbounded, or mismatched values), both honoring `--allow-no-panic-timeout`. Neither check guarantees autonomous hostless recovery (`#87`). `panic_on_no_udc=1` triggers fastboot recovery if `a600000.usb` fails to bind in initramfs, and `root=PARTLABEL=linux rootfstype=ext4 rw rootwait` mounts the Debian UI rootfs.

In `sm8450-realme-gt2pro.dts`:

- `/memory` replaces the inherited `sm8450.dtsi` `memory@a0000000` node (`/delete-node/ memory@a0000000;`) with `reg = <0x0 0x0 0x0 0x0>` (matching the stock DTB), so Qualcomm ABL populates the real physical RAM base (`0x80000000`) and size rather than misaligning RAM above the `0x80000000..0x9f500000` firmware reserved regions.
- `/reserved-memory/ramoops@e8000000` (`reg = <0x0 0xe8000000 0x0 0x280000>`, `record-size = <0x40000>`, `console-size = <0x40000>`, `pmsg-size = <0x200000>`, `no-map`) captures oops/panic kmsg dumps and live console output across warm reboots in write-combined (`mem-type = 0`) memory inside the `0xe5700000..0xe8800000` gap verified unreserved in both `sm8450.dtsi` and `/tmp/stock.dts` (completely clear of `qheebsp_reserved_mem@e0000000`).
- `/reserved-memory/splash_region` (`0xb8000000`, size `0x2b00000`, `label = "cont_splash_region"`, `no-map`) matches downstream `waipio-sde-display.dtsi` and instructs Qualcomm ABL to keep the display pipeline powered across kernel handoff.
- `/chosen/framebuffer@b8000000` (`compatible = "simple-framebuffer"`, `1080x2412`, stride `4320`, `format = "a8r8g8b8"`) exposes the bootloader-initialized splash framebuffer (matching downstream `dsi-panel-oplus21631-samsung-1440-3216-dsc-cmd-t0.dtsi` default `cell-index = <0>` timing `timing@fhd_sdc_120`).
- `/chosen/stdout-path = "framebuffer0"` (`aliases/serial0 = &uart7` at `0x99c000`, matching stock `/soc/qcom,qup_uart@99c000:115200n8`) and `/chosen/bootargs` enables `tty0`, `ttyMSM0`, and `ttyGS0` (with `earlycon=tty0`, `clk_ignore_unused`, and `pd_ignore_unused` so unused GCC display clocks and `MMCX` are not gated off while `simpledrm` scans out). For bootable `mb009` images, [`tools/gt2pro_hybrid_dtb.py`](../../tools/gt2pro_hybrid_dtb.py) builds a stock-`dtb0`-based hybrid DTB (`--hybrid-dtb`).
- `usb_1` (`0xa600000`) is configured in USB 2.0 peripheral mode (`dr_mode = "peripheral"`).

Include [`gadget-setup.sh`](gadget-setup.sh) (and [`initramfs-init.example`](initramfs-init.example) for a minimal BusyBox ramdisk) in `initramfs.cpio.lz4` so the initramfs mounts configfs and binds `acm.usb0` (`ttyGS0`) + `rndis.usb0`/`ecm.usb0` (`usb0`) to `a600000.usb` automatically at boot. Once bound, the kernel replays `printk` (`CON_PRINTBUFFER`) over USB-C and exposes `/dev/ttyACM*` plus the USB Ethernet link (`usb0` / `enx*`) on the Linux host.

See [USB-GADGET.md](USB-GADGET.md) for initramfs hook/integration details, `gadget_net=ecm|rndis` overrides, and the full host-side `/dev/ttyACM0` console and SSH verification steps.

## 4. Reproducible Build Scripts & Packaging (`boot.img` / `vendor_boot.img`, Header v4)

### Full Image-Set & OTA Artifact Builder (`scripts/build-gt2pro-set.sh`)

Use [`scripts/build-gt2pro-set.sh`](../../scripts/build-gt2pro-set.sh) for production/OTA builds on `mb009`. It exports the `oops=panic panic=120 reboot=cold panic_on_no_udc=1 root=PARTLABEL=linux` cmdline and invokes [`build-gt2pro.sh`](../../build-gt2pro.sh) with `--sync-defconfig --with-modules --hybrid-dtb`:

```sh
./scripts/build-gt2pro-set.sh
# Repackage boot/OTA/rootfs artifacts without recompiling the kernel:
./scripts/build-gt2pro-set.sh --skip-kernel
# Refresh only out/dist/rootfs-sync.tar.gz and its out/dist/SHA256SUMS entry:
./scripts/build-gt2pro-set.sh --update-rootfs-sync
```

In addition to `boot.img` and `vendor_boot.img` (using the stock-`dtb0`-based hybrid DTB via `tools/gt2pro_hybrid_dtb.py`), `scripts/build-gt2pro-set.sh` produces:

- `out/dist/boot-payload/`: `boot.img`, `vendor_boot.img`, `Image`, `initramfs.cpio.lz4`, `sm8450-realme-gt2pro.dtb`, and `SHA256SUMS` (also synced into `/boot/` inside `ROOTFS_IMG` when present).
- `out/dist/rootfs-sync.tar.gz`: tarball of the `gt2pro-*` helper scripts (`gt2pro-bt-init`, `gt2pro-wifi-init`, `gt2pro-udhcpc-hook`, `gt2pro-wifi-connect`, `gt2pro-reboot-fastboot`, `gt2pro-kernel-update`, `gt2pro-live-dmesg`, `gt2pro-pstore-archive`, `gt2pro-screenshot`, `gt2pro-ufs-verify`, `gt2pro-sensors-init`, `gt2pro-deb-bundle`, `gt2pro-rootfs-sync`, `gt2pro-tap-capture.py`, `gt2pro-tap-capture-start`) plus `bundles/*.manifest` consumed automatically by [`gt2pro-kernel-update`](gt2pro-kernel-update). Refresh this bundle (via `--update-rootfs-sync` or a full rebuild) whenever helpers change so `out/dist/` does not serve stale updaters; [`gt2pro-rootfs-sync`](gt2pro-rootfs-sync) (`# gt2pro-rootfs-sync-version: 2`, with `#87` SHA-256 `9a78de52...` as `v1`) enforces version-ordered installation for `gt2pro-kernel-update` (`# gt2pro-kernel-update-version: <N>`, currently `9` with `N >= 9` for future edits, plus committed SHA-256 history `1..7`), and `gt2pro-kernel-update` checks bundled `gt2pro-rootfs-sync` compatibility/freshness (writable version signal `N >= 1`, not cryptographic authenticity) before any backup/flash/module/`/boot` write and again on the extracted script before execution, failing closed on unversioned/unknown scripts unless `--no-rootfs-sync` or `--allow-old-rootfs-sync` is passed (see [ota-kernel-update.md](ota-kernel-update.md)).
- `out/dist/modules.tar.gz`: stripped `/lib/modules/<kernelrelease>` archive (including `depmod` indices) and `<rootfs>.sha256` when `ROOTFS_IMG` exists; when `ROOTFS_IMG` (`out/dist/debian-rootfs-ui-arm64.img`) is absent (e.g. self-hosted on-device builds on `mb009`), `scripts/build-gt2pro-set.sh` stages `INSTALL_MOD_PATH` into a temporary directory, runs `depmod -a -b`, and emits `out/dist/modules.tar.gz` into `out/dist/SHA256SUMS`. Both `rootfs-sync.tar.gz` and `modules.tar.gz` are recorded in `out/dist/SHA256SUMS` for verified OTA updates.
- When `STOCK_VENDOR_BOOT` (`~/mb009-build/rescue/stock-partitions/vendor_boot_a_A12.img`, or `out/stock/vendor_boot_a_A12.img`) is absent on-device, `build-gt2pro.sh --hybrid-dtb` checks for `STOCK_DTB` + a verified 4-DTB `BASE_VENDOR_BOOT`, or reuses the verified 4-DTB hybrid `dtb#0` and `vendor_ramdisk` from `/boot/vendor_boot.img` (or `/boot/backup/vendor_boot_a.img`, maintained by `gt2pro-kernel-update`). If neither `STOCK_VENDOR_BOOT` nor a valid 4-DTB base image is available, `build-gt2pro.sh` refuses to silently emit an unbootable single-DTB stub `vendor_boot.img` (unless `--allow-stub-vendor-boot` is passed explicitly for non-device CI checks).
- When `ROOTFS_IMG` (`out/dist/debian-rootfs-ui-arm64.img`) exists, `scripts/build-gt2pro-set.sh` also runs [`gt2pro-rootfs-sync`](gt2pro-rootfs-sync), syncs cached firmware / offline `.deb` bundles (`ssc-debs`, `ui-debs`, `audio-debs`, `camera-debs`, `modem-debs`, `gps-debs`) via [`gt2pro-deb-bundle`](gt2pro-deb-bundle) / sensor configs / UI overrides, installs stripped kernel modules + `depmod`, and updates `/boot/` inside the rootfs image. [`gt2pro-deb-bundle`](gt2pro-deb-bundle) skips absent bundles cleanly, fails loudly on partial/corrupt bundles or failed `dpkg` verification, skips `dpkg -i` idempotently when target packages are already installed, and uses `--force-confold` without restarting live services.

#### Optional Non-Git `out/` Inputs for Clean Rootfs Rebuilds

When `ROOTFS_IMG` exists, `scripts/build-gt2pro-set.sh` looks for these optional non-git directories under `OUT_DIR` (default `out/`):

- **`out/firmware/qcom/`**: copied to `/lib/firmware/qcom/` inside `ROOTFS_IMG` (Qualcomm DSP/GPU/WLAN/BT firmware blobs extracted from stock images or copied from `/lib/firmware/qcom/` on a provisioned unit).
- **`out/ssc-debs/*.deb`**: unmanifested bundle (no `bundles/*.manifest`) verified via bundle-local `VERSIONS` + `SHA256SUMS` (`--require-versions` in [`scripts/build-gt2pro-set.sh`](../../scripts/build-gt2pro-set.sh) and `gt2pro-early-setup`), copied to `/opt/ssc-debs/` inside `ROOTFS_IMG`, and installed via `chroot dpkg -i -G --force-confold` whenever any bundle package is missing or older than the bundle (with `gt2pro-early-setup` providing a verified first-boot fallback). Populate `out/ssc-debs/` reproducibly with the pinned patched `hexagonrpcd` (`0.4.0-2+sm8450.6`), `libhexagonrpc0.4` (`0.4.0-2+sm8450.6`), `iio-sensor-proxy` (`3.9-1+sm8450.2`), and their `12` verified `forky/main` runtime dependencies using [`gt2pro-ssc-debs-build`](gt2pro-ssc-debs-build) (which verifies all `.dsc`/`.debian.tar.xz`/`.deb` SHA-256 checksums, tracked patches under [`patches/`](patches/), and zero `RPATH`/`RUNPATH`, writes `VERSIONS` + `SHA256SUMS`, and updates `out/dist/SHA256SUMS` via `--update-ssc-sha256`):

  ```sh
  # Stage and verify the patched offline ssc-debs bundle (15 .debs + source identity):
  ./Documentation/realme-gt2pro/gt2pro-ssc-debs-build
  ./Documentation/realme-gt2pro/gt2pro-deb-bundle verify --name ssc-debs --src out/ssc-debs \
    --require-versions --check hexagonrpcd --check libhexagonrpc0.4 --check iio-sensor-proxy
  ```

  On stock/missing/partial sensor package installations (when `out/ssc-debs` is absent or unpatched), [`gt2pro-rootfs-sync`](gt2pro-rootfs-sync) and `gt2pro-early-setup` retain the working local drop-in fallback (`hexagonrpcd.service.d/override.conf`, `iio-sensor-proxy.service.d/10-gt2pro-ssc.conf`, `81-gt2pro-iio-sensor-proxy.rules`, and `gt2pro-sensor-proxy-fix.so`); only when `dpkg-query` verifies `hexagonrpcd >= 0.4.0-2+sm8450.6`, `libhexagonrpc0.4 >= 0.4.0-2+sm8450.6`, and `iio-sensor-proxy >= 3.9-1+sm8450.2` are those managed sensor workarounds suppressed and safely backed up before retirement.

- **`out/ui-debs/*.deb`**: verified against [`bundles/ui-debs.manifest`](bundles/ui-debs.manifest) (`22` `.deb`s, `42.52 MiB`), copied to `/opt/ui-debs/` inside `ROOTFS_IMG`, and installed via `chroot dpkg -i --force-confold` if `upower`, `gnome-backgrounds` (`blobs-d.svg`), `gnome-console`, or `gnome-system-monitor` is not yet installed (with `gt2pro-early-setup` providing a verified first-boot fallback alongside `/opt/wifi-debs/` for `iw` and `rfkill`). Populate `out/ui-debs/` from the pinned Debian `forky/main arm64` snapshot (`libupower-glib3`, `libgudev-1.0-0`, and `libpolkit-gobject-1-0` are already in the base `debian-rootfs-ui-arm64.img`, so only the `22` non-base packages are required; include those three too if starting from a slimmer base):

  ```sh
  mkdir -p out/ui-debs
  (
    cd out/ui-debs
    apt-get download \
      upower:arm64 libimobiledevice-1.0-6:arm64 libimobiledevice-glue-1.0-0:arm64 \
      libusbmuxd-2.0-7:arm64 libplist-2.0-12:arm64 \
      gnome-backgrounds:all iw:arm64 rfkill:arm64 libnl-3-200:arm64 libnl-genl-3-200:arm64 \
      gnome-console:arm64 libgtop-2.0-11:arm64 libgtop2-common:all \
      libvte-2.91-gtk4-0:arm64 libvte-2.91-common:arm64 libsimdutf35:arm64 \
      gnome-system-monitor:arm64 libgtkmm-4.0-0:arm64 libglibmm-2.68-1t64:arm64 \
      libcairomm-1.16-1:arm64 libpangomm-2.48-1t64:arm64 libsigc++-3.0-0:arm64
  )
  ./Documentation/realme-gt2pro/gt2pro-deb-bundle verify --name ui-debs --src out/ui-debs --manifest Documentation/realme-gt2pro/bundles/ui-debs.manifest
  ```

- **`out/modem-debs/*.deb`**: verified against [`bundles/modem-debs.manifest`](bundles/modem-debs.manifest) (`8` `.deb`s, `1.21 MiB`), copied to `/opt/modem-debs/` inside `ROOTFS_IMG`, and installed via `chroot dpkg -i --force-confold` if `rmtfs` or `libqmi-utils` is not yet installed (with `gt2pro-early-setup` providing a verified first-boot fallback). Upstream Debian `rmtfs 1.3-1` ships `/usr/lib/systemd/system/rmtfs.service` with `ExecStart=/usr/bin/rmtfs -r -P -s` (read-only `-r`, triggered by `rmtfs.rules` on `qcom_rmtfs_mem*`) and leaves `rmtfs-dir.service` disabled; `--force-confold` preserves any local configuration without restarting running services. Populate `out/modem-debs/` with `rmtfs`, `libqmi-utils`, and their self-contained non-base runtime dependencies:

  ```sh
  mkdir -p out/modem-debs
  (
    cd out/modem-debs
    apt-get download \
      rmtfs:arm64 libqrtr1:arm64 \
      libqmi-utils:arm64 libqmi-glib5:arm64 libqmi-proxy:arm64 \
      libmbim-glib4:arm64 libmbim-proxy:arm64 libqrtr-glib0:arm64
  )
  ./Documentation/realme-gt2pro/gt2pro-deb-bundle verify --name modem-debs --src out/modem-debs --manifest Documentation/realme-gt2pro/bundles/modem-debs.manifest
  ```

- **`out/gps-debs/*.deb`**: verified against [`bundles/gps-debs.manifest`](bundles/gps-debs.manifest) (`8` `.deb`s, `1.59 MiB`), copied to `/opt/gps-debs/` inside `ROOTFS_IMG`, and installed via `chroot dpkg -i --force-confold` if `gpsd` or `gpsd-tools` is not yet installed (with `gt2pro-early-setup` providing a verified first-boot fallback). `dpkg -i --force-confold` preserves any custom `/etc/default/gpsd` and enables `gpsd.socket` (`127.0.0.1:2947`, `[::1]:2947`, `/run/gpsd.sock`) for on-demand NMEA consumption by [`gt2pro-gnss`](gt2pro-gnss). Populate `out/gps-debs/` with `gpsd`, `gpsd-tools`, and their non-base runtime dependencies:

  ```sh
  mkdir -p out/gps-debs
  (
    cd out/gps-debs
    apt-get download \
      gpsd:arm64 gpsd-tools:arm64 adduser:all \
      libgps33:arm64 python3-gps:arm64 \
      libbluetooth3:arm64 libusb-1.0-0:arm64 libncurses6:arm64
  )
  ./Documentation/realme-gt2pro/gt2pro-deb-bundle verify --name gps-debs --src out/gps-debs --manifest Documentation/realme-gt2pro/bundles/gps-debs.manifest
  ```

  - **Verified temp-root / chroot dry-run (`mb009`, `7.3.0-g66ff82582676-dirty`, `boot_id 3322096c-0b2a-4e98-9018-0fa8c15b3f9a`, `2026-12-20`, `#119`):** `gt2pro-deb-bundle verify` passed for `out/ui-debs` (`22` `.deb`s, `44,587,112` B), `out/modem-debs` (`8` `.deb`s, `1,265,124` B), and `out/gps-debs` (`8` `.deb`s, `1,672,032` B) with `0` SHA-256 mismatches and exact `forky/main arm64` candidate parity (`apt-cache policy` matches all six target packages); `out/dist/SHA256SUMS` and `out/dist/rootfs-sync.tar.gz` match repo HEAD (`rc=0`); `bash -n scripts/build-gt2pro-set.sh`, `sh -n Documentation/realme-gt2pro/gt2pro-rootfs-sync`, `sh -n Documentation/realme-gt2pro/gt2pro-deb-bundle`, and `python3 -m py_compile tools/testing/gt2pro/test_deb_bundles.py` all returned `0`; `DebBundleUnitTests` + `RealBundleIsolatedChrootTests.test_real_bundles_in_unshare_chroot` (`9/9` `OK`) and temp-root `gt2pro-rootfs-sync` + `stage`/`install --dry-run` verified `dpkg -V` clean (`rc=0`), `rmtfs.service` (`ExecStart=/usr/bin/rmtfs -r -P -s`, `rmtfs-dir.service` disabled) and `gpsd.socket` (`ListenStream=/run/gpsd.sock`, `[::1]:2947`, `127.0.0.1:2947`) SHA-256-intact, `0` failed units, and `0` live service restarts. Live `/opt/{ui,modem,gps}-debs` and `ROOTFS_IMG` (`out/dist/debian-rootfs-ui-arm64.img`) are absent on `mb009`, so fresh-image `ROOTFS_IMG` sync and cold-boot verification remain unmeasured (outside `#119`'s non-flashing offline reproducibility scope).

- **`out/audio-debs/*.deb`**: copied to `/opt/audio-debs/` inside `ROOTFS_IMG` and installed via `chroot dpkg -i --force-confold` if `alsa-ucm-conf` is not yet installed (with `gt2pro-early-setup` providing a first-boot fallback, and `gt2pro-rootfs-sync` staging the `SM8450-HDK` UCM2 profile so PipeWire exposes `Built-in Audio` sinks/sources). Populate `out/audio-debs/` with `alsa-utils`, `alsa-ucm-conf`, and their direct runtime dependencies:

  ```sh
  mkdir -p out/audio-debs
  (
    cd out/audio-debs
    apt-get download \
      alsa-utils:arm64 alsa-ucm-conf:all \
      libatopology2t64:arm64 libsamplerate0:arm64
  )
  ```

- **`out/camera-debs/*.deb`**: unmanifested bundle (no `bundles/*.manifest`) copied to `/opt/camera-debs/` inside `ROOTFS_IMG` (including bundle-local `VERSIONS` + `SHA256SUMS`) and installed via `chroot dpkg -i -G --force-confold` whenever any bundle package is missing or installed at an older version than the bundle (with `gt2pro-early-setup` providing a verified first-boot fallback via `--require-versions` + `99_gt2pro_megapixels.gschema.override` compilation if installed at boot, and `gt2pro-rootfs-sync` staging `/etc/megapixels/config/realme,gt2pro.conf` with `qcom,sm8450.conf` / `qcom,waipio-mtp.conf` symlinks). Populate `out/camera-debs/` from the same Debian `forky` snapshot as `ROOTFS_IMG` (noting `gir1.2-glib-2.0` / `libgirepository-2.0-0` pin `libglib2.0-0t64` exact version) for `imagemagick`, `libimage-exiftool-perl`, and runtime dependencies, then run [`gt2pro-camera-debs-build`](gt2pro-camera-debs-build) to reproducibly build and stage the patched `libdng1` (`0.2.2-1+sm8450.2`), `libmegapixels1` (`0.2.3-1+sm8450.1`), and `megapixels` (`2.1.0-1+sm8450.3`) `.deb`s plus their `.dsc`/`.debian.tar.xz` identity, bundle-local `VERSIONS`, and `SHA256SUMS` in `out/camera-debs/` (and record their SHA-256 checksums in `out/dist/SHA256SUMS` via `update_dist_sha256` in [`scripts/build-gt2pro-set.sh`](../../scripts/build-gt2pro-set.sh)) without touching live `/`:

  ```sh
  mkdir -p out/camera-debs
  (
    cd out/camera-debs
    apt-get download \
      libconfig15:arm64 libraw-bin:arm64 libraw25:arm64 \
      libzbar0t64:arm64 libv4l-0t64:arm64 libv4lconvert0t64:arm64 libjson-c5:arm64 \
      python3-gi:arm64 gir1.2-gstreamer-1.0:arm64 \
      gir1.2-girepository-3.0:arm64 gir1.2-glib-2.0:arm64 libgirepository-2.0-0:arm64 \
      imagemagick:arm64 imagemagick-7.q16:arm64 imagemagick-7-common:all \
      libmagickwand-7.q16-10:arm64 libmagickcore-7.q16-10:arm64 \
      libfftw3-double3:arm64 liblqr-1-0:arm64 libltdl7:arm64 \
      libwebpdemux2:arm64 libwebpmux3:arm64 \
      libimage-exiftool-perl:all perl:arm64 perl-modules-5.44:all \
      libperl5.44:arm64 libgdbm6t64:arm64 libgdbm-compat4t64:arm64
  )
  ./Documentation/realme-gt2pro/gt2pro-camera-debs-build
  ./Documentation/realme-gt2pro/gt2pro-deb-bundle verify --name camera-debs --src out/camera-debs \
    --require-versions --check megapixels --check imagemagick --check libimage-exiftool-perl
  ```

  - **Verified version-aware stock-upgrade & idempotence dry-run (`mb009`, `7.3.0-g459a098911d5`, `2026-12-15`, `#116`):** `gt2pro-camera-debs-build --refresh-versions` wrote `out/camera-debs/VERSIONS` (`34` lines / `31` packages, SHA-256 `e7882d7a9cfac9bcb35b89a395187c9059b3e44a47ab66f08dffb4f0fb5c0a19`) and `out/camera-debs/SHA256SUMS` (`32` entries, SHA-256 `d97408bfcd4853d8d6fa9f2a9328fae3e0c725ab8445a7b201ebd7295a0200ab`); `gt2pro-deb-bundle verify --require-versions` passed for `out/camera-debs` and `(cd out/camera-debs && sha256sum -c SHA256SUMS)` (`32/32`) plus `(cd out/dist && sha256sum -c SHA256SUMS)` (`23/23`, SHA-256 `aec163e34f74d7b2a02c84f734732331602ee93add6675d`) passed (`rc=0`). `tools/testing/gt2pro/test_deb_bundles.py` (`9/9` `OK`) and an isolated `unshare -Ur -m` chroot against reconstructed base `dpkg/status` seeded with stock `libdng1` (`0.2.2-1`), `libmegapixels1` (`0.2.3-1+b1`), `megapixels` (`2.1.0-1`), `imagemagick` (`8:7.1.2.36+dfsg1-2`), and `libimage-exiftool-perl` (`13.55+dfsg-1`) verified pre-install `DRY-RUN: camera-debs: install required` -> `OK: camera-debs: installed and verified (31 debs)` (`libdng1 0.2.2-1+sm8450.2`, `libmegapixels1 0.2.3-1+sm8450.1`, `megapixels 2.1.0-1+sm8450.3`), clean `dpkg -V`, and post-install `gt2pro-early-setup` `SKIP: camera-debs: already installed (idempotent)`; live `/` `dpkg -V` remained clean (`0` live changes). `out/dist/debian-rootfs-ui-arm64.img` is absent on `mb009`, so clean-image `ROOTFS_IMG` sync and cold-boot verification remain open.

  - **Standard on-device video encoding path (`#110`):** Use GStreamer via `python3-gi` (`gir1.2-gstreamer-1.0` `1.28.9-1` in `out/camera-debs/` plus `gstreamer1.0-plugins-base` `1.28.9-1` and `gstreamer1.0-plugins-good` `1.28.9-1` installed in the UI rootfs via `rudder` Recommends, providing `appsrc`, `videoconvert`, `vp8enc`, `vp9enc`, `jpegenc`, `theoraenc`, `webmmux`, `matroskamux`, `avimux`, `mp4mux`, `vp8dec`, `vp9dec`, `jpegdec`, `matroskademux`, `avidemux`, `decodebin`, and `appsink`) for on-device tooling such as [`tools/gt2pro_eis.py`](../../tools/gt2pro_eis.py) (`.webm`, `.mkv`, `.avi`). `ffmpeg` (`7:9.1-3` `forky/main` `arm64`, `.deb` `1,778,220 B` / `2,451 KiB` installed) is intentionally **not** installed or staged in `out/*-debs/`: although `mb009`'s `/dev/sda15` has `158G` free (`36G`/`204G` used), `apt-get -s install ffmpeg` pulls `67` new packages (`46.08 MiB` `.deb`s / `117.83 MiB` installed; `--no-install-recommends`: `61` packages / `44.46 MiB` `.deb`s / `113.13 MiB` installed — more than triple the entire `20M` `out/camera-debs/` bundle) while [`tools/gt2pro_eis.py`](../../tools/gt2pro_eis.py) needs nothing GStreamer cannot already provide (`90`-frame `1920x1080` `gt2pro_eis.py selftest`, `300`-frame live capture `stabilize`, and a 15-frame `320x240` `vp8enc ! webmmux` / `matroskademux ! vp8dec` round trip verified on `mb009`).

- **`out/sensors-config/sensors/`**: copied to `/var/lib/droid-juicer/sensors/sensors/` inside `ROOTFS_IMG` for `hexagonrpcd` (`hexagonrpcd_fw_dir=/var/lib/droid-juicer/sensors/`). Populate it with `sns_reg.conf` and `config/*.json` from stock `vendor/etc/sensors/` (extracted from `super` / `vendor_a`) or from a provisioned unit's `/var/lib/droid-juicer/sensors/sensors/`:

  ```sh
  mkdir -p out/sensors-config/sensors
  # On a provisioned device (excluding per-unit registry/ or including it as needed):
  rsync -a --exclude='registry/' /var/lib/droid-juicer/sensors/sensors/ out/sensors-config/sensors/
  # Or from an extracted stock vendor tree:
  # cp -a /path/to/vendor/etc/sensors/{sns_reg.conf,config} out/sensors-config/sensors/
  ```

  Per-unit `socinfo/` metadata and read-only `PARTLABEL=persist` sensor calibration/registry files under `registry/` are populated on boot by [`gt2pro-sensors-init`](gt2pro-sensors-init) (`gt2pro-sensors-init.service`).

### Standalone Kernel & Boot Image Builder (`build-gt2pro.sh`)

Use [`build-gt2pro.sh`](../../build-gt2pro.sh) directly when building standalone kernel/DTB/bisect artifacts (`Image`, `Image.gz`, `sm8450-realme-gt2pro.dtb`, `boot.img`, `vendor_boot.img`, `boot-minimal.img`, `boot-e1.img`, `vendor_boot-e2.img`) into `out/dist/` (with `SHA256SUMS`):

```sh
./build-gt2pro.sh
# Optional: supply an explicit arm64 static busybox, custom initramfs/vendor ramdisk, or hybrid DTB
BUSYBOX=/path/to/aarch64-busybox ./build-gt2pro.sh
INITRAMFS=/path/to/initramfs.cpio.lz4 VENDOR_RAMDISK=/path/to/vendor_ramdisk.cpio.lz4 ./build-gt2pro.sh
./build-gt2pro.sh --sync-defconfig --with-modules --hybrid-dtb
```

By default, `build-gt2pro.sh` packages a runnable POSIX `/init` alongside [`gadget-setup.sh`](gadget-setup.sh) (`/sbin/gadget-setup.sh`) and a static `aarch64` BusyBox (`/bin/busybox` with `/bin/sh -> busybox` and symlinks for `mount`, `setsid`, `cat`, `ls`, `mkdir`, `grep`, `ln`, `sleep`, `ip`, etc.), as well as a Test-D minimal variant (`boot-minimal.img` + `initramfs-minimal.cpio.lz4` with `/bin/sh` only and no `gadget-setup.sh`, also selectable as `boot.img` via `--minimal-initramfs`). [`initramfs-init.example`](initramfs-init.example) remains in the documentation as a minimal reference example.

To fetch the static `aarch64` BusyBox binary reproducibly (Ubuntu/Debian `busybox-static:arm64`, ~1.98 MB; `build-gt2pro.sh` automates this into `out/tools/busybox-aarch64` when `BUSYBOX` is unset):

```sh
mkdir -p /tmp/busybox-arm64 && cd /tmp/busybox-arm64
apt-get download busybox-static:arm64
ar x busybox-static_*_arm64.deb
tar -xf data.tar.* ./usr/bin/busybox
file usr/bin/busybox   # ELF 64-bit LSB executable, ARM aarch64, statically linked
```

`build-gt2pro.sh` pins `SOURCE_DATE_EPOCH`, `KBUILD_BUILD_TIMESTAMP`, `KBUILD_BUILD_VERSION=1`, `KBUILD_BUILD_USER=omnipha`, `KBUILD_BUILD_HOST=sm8450`, `LC_ALL=C`, `TZ=UTC0`, `cpio --reproducible`, and `lz4 -l -9 -c` (legacy LZ4 frames for seamless concatenation with stock vendor ramdisk) so repeated runs against the same inputs yield identical SHA-256 checksums. All outputs stay inside git-ignored `out/` (`out/dist/`).

SM8450 (`taro`, Android 12+ firmware) uses the split `boot` + `vendor_boot` v4 layout (4096-byte pages):

- `boot.img` (header v4): uncompressed `Image` (matching stock `boot_a_A12.img`, which ships an uncompressed ARM64 `Image`) + generic/initramfs ramdisk + `--cmdline`
- `vendor_boot.img` (header v4): `sm8450-realme-gt2pro.dtb` + vendor ramdisk + `--vendor_cmdline` + explicit load addresses

Derived `mkbootimg` parameters (and their reference-tree sources):

| Parameter | Value | Reference Source |
|---|---|---|
| `--header_version` | `4` | `lineageos-realmegt2pro/source/patches/lineage-23.2/0001-remove-stale-vintf-conflict.patch` (`BoardConfigCommon.mk`: `BOARD_BOOT_HEADER_VERSION := 4`), `lineageos-realmegt2pro/release.json` & `INSTALL.md`, `test_bootimg.py` |
| `--pagesize` | `4096` | `lineageos-realmegt2pro/source/lineage-24.0/tools/bootimg/bootimage.py` (`BOOT_IMAGE_HEADER_V3_PAGESIZE = 4096`), `test_bootimg.py`, `pmaports-mirror` OnePlus SM8250 `deviceinfo` |
| `--base` | `0x00000000` | `lineageos-realmegt2pro/source/lineage-24.0/tools/tests/test_bootimg.py` (`build_vendor_boot_v4` unshifted addresses), `pmaports-mirror` OnePlus SM8250 `deviceinfo` (must be explicit because `mkbootimg` defaults to `0x10000000`) |
| `--kernel_offset` | `0x00008000` | `test_bootimg.py` (`kernel_addr = 0x8000`), `pmaports-mirror` OnePlus SM8250 `deviceinfo` |
| `--ramdisk_offset` | `0x01000000` | `test_bootimg.py` (`ramdisk_addr = 0x1000000`), `pmaports-mirror` OnePlus SM8250 `deviceinfo` |
| `--tags_offset` | `0x00000100` | `test_bootimg.py` (`tags_addr = 0x100`), `pmaports-mirror` OnePlus SM8250 `deviceinfo` |
| `--dtb_offset` | `0x01f00000` | `test_bootimg.py` (`dtb_addr = 0x1F00000`), `pmaports-mirror` OnePlus SM8250 `deviceinfo` |
| `--dtb` | `out/arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dtb` | Placed in `vendor_boot.img` per Android Boot Image v4 (`bootimage.py`) |

Equivalent manual `mkbootimg` commands:

```sh
mkbootimg \
  --header_version 4 \
  --kernel out/arch/arm64/boot/Image \
  --ramdisk initramfs.cpio.lz4 \
  --cmdline "earlycon=tty0,115200n8 console=ttyGS0 console=ttyMSM0,115200n8 console=tty0 ignore_loglevel loglevel=8 initcall_debug clk_ignore_unused pd_ignore_unused nokaslr printk.time=1 printk.devkmsg=on panic_on_no_udc=1 oops=panic panic=120 reboot=cold no_autorender root=PARTLABEL=linux rootfstype=ext4 rw rootwait" \
  --output boot.img

mkbootimg \
  --header_version 4 \
  --pagesize 4096 \
  --base 0x00000000 \
  --kernel_offset 0x00008000 \
  --ramdisk_offset 0x01000000 \
  --tags_offset 0x00000100 \
  --dtb_offset 0x01f00000 \
  --dtb out/dist/sm8450-realme-gt2pro.dtb \
  --vendor_cmdline "earlycon=tty0,115200n8 console=tty0 console=ttyMSM0,115200n8 console=ttyGS0 ignore_loglevel loglevel=8 initcall_debug printk.time=1 clk_ignore_unused pd_ignore_unused nokaslr panic=5 oops=panic" \
  --vendor_ramdisk vendor_ramdisk.cpio.lz4 \
  --vendor_boot vendor_boot.img
```

If testing with an empty vendor ramdisk, provide a minimal empty cpio archive as `vendor_ramdisk.cpio.lz4`. Keep `cmdline` consistent with your root/initramfs setup (`console=tty0` and `console=ttyGS0` must be preserved so kernel `printk` routes to both the panel framebuffer console and the USB gadget serial console; a single bounded decimal `panic=<1..600>` value in the `boot.img` v4 header cmdline is required by `gt2pro-kernel-update`, which fails safe on missing, zero, out-of-range, malformed, or multiple/conflicting `panic=` arguments unless `--allow-no-panic-timeout` is passed, though this header check does not inspect `vendor_boot.img`, DT `/chosen/bootargs`, `CONFIG_CMDLINE`, or bootloader arguments).

## 5. Owner Flash and Verified Recovery Path (Unlocked Bootloader)

On SM8450 (`taro`, Android Boot Image v4), `boot.img` contains the uncompressed kernel (`Image`) and `initramfs.cpio.lz4`, while `vendor_boot.img` contains the device tree (`sm8450-realme-gt2pro.dtb`). The bootloader loads the DTB from `vendor_boot.img`, so a plain `fastboot boot boot.img` pairs the mainline kernel with the stock `vendor_boot` DTB and **cannot** boot the mainline kernel. Both `boot.img` and `vendor_boot.img` must be flashed together to the active slot; the bootloader itself (`xbl`, `xbl_config`, `abl`, `devcfg`) is left completely untouched. For on-device / WLAN OTA flashing to slot `a`, see [ota-kernel-update.md](ota-kernel-update.md).

Before any write:

1. Verify bootloader fastboot over USB (`18d1:d00d`, `is-userspace: no`, `product: taro`, `unlocked: yes`) and record the active slot:

   ```sh
   adb reboot bootloader
   fastboot devices
   fastboot getvar is-userspace
   fastboot getvar product
   fastboot getvar unlocked
   fastboot getvar current-slot
   ```

2. **Guarded partitions — NEVER flash or relock:**
   `xbl`, `xbl_config`, `abl`, `devcfg`, `modem*`, `efs`, `fsc`, `fsg`, `persist`, `vbmeta`. Never run `fastboot flashing lock`. (Only `boot` and `vendor_boot` are written; bootloader, radio, and NV partitions are never touched.)

3. **Flash paired mainline `boot.img` and `vendor_boot.img` (active slot, bootloader untouched):**

   ```sh
   fastboot flash boot out/dist/boot.img
   fastboot flash vendor_boot out/dist/vendor_boot.img
   fastboot reboot
   ```

   (Or target the slot explicitly per `fastboot getvar current-slot`, e.g. `fastboot flash boot_a out/dist/boot.img` and `fastboot flash vendor_boot_a out/dist/vendor_boot.img`.)

4. **What to look for on the device screen and USB-C host after `fastboot reboot`:**

   - **Expected visible display console (`simpledrm` + `fbcon` on `/dev/tty0`):**
     The realme splash logo remains lit (preserved by `/reserved-memory/splash_region`) until `simpledrm` binds to `/chosen/framebuffer@b8000000` (`1080x2412`), then Tux logo(s) and white-on-black Linux `7.3.0` kernel `printk` boot messages scroll on the panel (`[    0.000000] Booting Linux...` through driver probing and `initramfs:` status lines).
   - **If the kernel reaches `/init`:**
     Look for `initramfs: mounted /proc /sys /dev /dev/pts` and either `initramfs: usb gadget bound OK` + `initramfs: starting shell on /dev/ttyGS0` (followed by `/dev/ttyACM*` `1d6b:0104` appearing on the host, see [USB-GADGET.md](USB-GADGET.md)) or `initramfs: gadget-setup failed ...` with an interactive BusyBox shell on `/dev/tty0`.
   - **If the kernel fails mid-boot or reboots before `/dev/ttyACM0` comes up:**
     `omnipha_sm8450_defconfig` sets `CONFIG_PANIC_TIMEOUT=5` (`build-gt2pro.sh` uses `panic=5 oops=panic`), whereas `scripts/build-gt2pro-set.sh` sets `oops=panic panic=120 reboot=cold panic_on_no_udc=1`. With `panic=120`, when the kernel reaches panic handling, a kernel panic or oops remains on the panel (`console=tty0`) for 120 s (and systemd watchdog defaults to `RuntimeWatchdogSec=60s` / `RebootWatchdogSec=120s`, both under 5 min) before `nvmem_reboot_mode_panic` reboots into bootloader fastboot (`18d1:d00d`) for host recovery (a bounded timeout does not guarantee hostless rollback; pass `panic=0` with `--allow-no-panic-timeout` only if you want an indefinite halt). With `reboot=cold` (and `/sys/kernel/reboot/mode = cold` set in initramfs `/init` and userspace via `gt2pro-pstore-archive.service`), Linux-to-Linux resets default to PSCI `SYSTEM_RESET` cold reset; `reboot=warm` / PSCI v1.1 `SYSTEM_RESET2` is forbidden until proven safe (see `#87`).
   - **If the screen still stays stuck on the realme logo and reboot-loops without text:**
     That indicates the failure happens before `simpledrm` / `fbcon` initializes (either inside ABL before kernel entry or very early in kernel startup prior to `arch_initcall_sync`). Recover to stock via step 6 and capture the exact timing (seconds on realme logo before reboot).

5. **Reading a saved `pstore` / `ramoops` log after a panic or reboot:**

   The packaged BusyBox initramfs automatically mounts `pstore` at `/sys/fs/pstore`, copies entries into `/run/pstore/` and `/mnt/var/lib/pstore-archive/initramfs-early/` before `switch_root`, and `gt2pro-pstore-archive.service` (`Before=systemd-pstore.service sysinit.target`) archives `/sys/fs/pstore/*` into timestamped directories under `/var/lib/pstore-archive/` before `systemd-pstore.service` moves them to `/var/lib/systemd/pstore/`. If the kernel panicked on the previous boot and rebooted into the mainline initramfs shell (over `/dev/ttyACM0` or `/dev/tty0`), inspect the preserved records directly:

   ```sh
   ls -la /sys/fs/pstore
   cat /sys/fs/pstore/dmesg-ramoops-*
   cat /sys/fs/pstore/console-ramoops-*
   ```

   If `pstore` is not yet mounted (for example in a custom ramdisk or after restoring stock Android 12 with `adb shell`), mount it manually and read the plain-text dumps:

   ```sh
   mount -t pstore pstore /sys/fs/pstore
   ls -la /sys/fs/pstore
   cat /sys/fs/pstore/dmesg-ramoops-* /sys/fs/pstore/console-ramoops-*
   ```

   Note that on the stock Android 12 kernel (`ramoops` placed dynamically via `alloc-ranges`), `pstore` will only see a fixed `0xe8000000` dump if the stock kernel is passed `ramoops.mem_address=0xe8000000` or if the mainline kernel itself boots past `postcore_initcall` (`ramoops_init`). Clear consumed crash files with `rm /sys/fs/pstore/*` once copied.

6. **Verified Recovery Path (restore stock Android 12 `boot` and `vendor_boot`):**

   The original `boot` and `vendor_boot` partition images are preserved in the untouched CN OTA package at `~/mb009-build/cn/RMX3300_11_A_OTA_0250_all_CN.zip` (and its extracted `~/mb009-build/cn/payload.bin`). Because `xbl`, `xbl_config`, and `abl` are never touched or relocked, bootloader `fastboot` remains reachable to restore stock images at any time:

   ```sh
   # If extracting directly from the OTA zip (already extracted at ~/mb009-build/cn/payload.bin):
   # unzip -o ~/mb009-build/cn/RMX3300_11_A_OTA_0250_all_CN.zip payload.bin -d /tmp/stock-ota

   payload_dumper --partitions boot,vendor_boot --out /tmp/stock-boot ~/mb009-build/cn/payload.bin
   fastboot flash boot /tmp/stock-boot/boot.img
   fastboot flash vendor_boot /tmp/stock-boot/vendor_boot.img
   fastboot reboot
   ```

   (Or flash explicitly to the active slot, e.g. `boot_a` / `vendor_boot_a`.)

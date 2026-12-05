# Build and Flash Path — realme GT 2 Pro (`SM8450` / `taro`, `RE547F`)

This document describes how to build the baseline kernel and device tree from `omnipha_sm8450_defconfig` and how the device owner packages and flashes/boots them via bootloader `fastboot` on an unlocked realme GT 2 Pro (`RMX3300` CN / `RMX3301` global, device `RE547F`).

> [!NOTE]
> This is a bring-up baseline only. No boot test or hardware measurement has been run from this kernel tree yet; only the build and device-tree compilation are verified here. The owner performs all flashing on the target unit.

## 1. Prerequisites

Host build tools (Ubuntu/Debian):

- `clang`, `lld`, `llvm` (`LLVM=1` build)
- `flex`, `bison`, `bc`, `libssl-dev`, `libelf-dev`, `pahole`, `python3`, `device-tree-compiler` (`dtc`)
- `mkbootimg` (for Android Boot Image v4 packaging) and `android-sdk-platform-tools` (`adb`, `fastboot`)
- `binutils` (`ar`), `tar`, `gzip`, `cpio`, `file`, and `apt` multi-arch `arm64` enabled (`dpkg --add-architecture arm64`) for reproducible `busybox-static:arm64` extraction
- `payload_dumper` (for extracting stock `boot.img` and `vendor_boot.img` from OTA `payload.bin` during recovery)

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

## 3. USB Gadget Serial Console and Network (`console=ttyGS0` + RNDIS/ECM)

`omnipha_sm8450_defconfig` enables built-in USB gadget serial console and Ethernet support (`CONFIG_USB_GADGET=y`, `CONFIG_USB_DWC3_QCOM=y`, `CONFIG_PHY_QCOM_USB_SNPS_FEMTO_V2=y`, `CONFIG_USB_CONFIGFS=y`, `CONFIG_USB_CONFIGFS_ACM=y`, `CONFIG_USB_CONFIGFS_RNDIS=y`, `CONFIG_USB_CONFIGFS_ECM=y`, `CONFIG_USB_CONFIGFS_NCM=y`, `CONFIG_USB_U_SERIAL=y`, `CONFIG_U_SERIAL_CONSOLE=y`, `CONFIG_USB_U_ETHER=y`) and sets `CONFIG_CMDLINE="console=ttyGS0"` (`CONFIG_CMDLINE_FROM_BOOTLOADER=y`).

In `sm8450-realme-gt2pro.dts`, `usb_1` (`0xa600000`) is configured in USB 2.0 peripheral mode (`dr_mode = "peripheral"`) and `/chosen/bootargs` defaults to `"console=ttyGS0"`.

Include [`gadget-setup.sh`](gadget-setup.sh) (and [`initramfs-init.example`](initramfs-init.example) for a minimal BusyBox ramdisk) in `initramfs.cpio.gz` so the initramfs mounts configfs and binds `acm.usb0` (`ttyGS0`) + `rndis.usb0`/`ecm.usb0` (`usb0`) to `a600000.usb` automatically at boot. Once bound, the kernel replays `printk` (`CON_PRINTBUFFER`) over USB-C and exposes `/dev/ttyACM*` plus the USB Ethernet link (`usb0` / `enx*`) on the Linux host.

See [USB-GADGET.md](USB-GADGET.md) for initramfs hook/integration details, `gadget_net=ecm|rndis` overrides, and the full host-side `/dev/ttyACM0` console and SSH verification steps.

## 4. Reproducible Build Script & Packaging (`boot.img` / `vendor_boot.img`, Header v4)

Use [`build-gt2pro.sh`](../../build-gt2pro.sh) from the repository root to build `Image`, `Image.gz`, `sm8450-realme-gt2pro.dtb`, `boot.img`, and `vendor_boot.img` reproducibly into `out/dist/` (with `SHA256SUMS`):

```sh
./build-gt2pro.sh
# Optional: supply an explicit arm64 static busybox or custom initramfs / vendor ramdisk
BUSYBOX=/path/to/aarch64-busybox ./build-gt2pro.sh
INITRAMFS=/path/to/initramfs.cpio.gz VENDOR_RAMDISK=/path/to/vendor_ramdisk.cpio.gz ./build-gt2pro.sh
```

By default, `build-gt2pro.sh` packages a runnable POSIX `/init` alongside [`gadget-setup.sh`](gadget-setup.sh) (`/sbin/gadget-setup.sh`) and a static `aarch64` BusyBox (`/bin/busybox` with `/bin/sh -> busybox` and symlinks for `mount`, `setsid`, `cat`, `ls`, `mkdir`, `grep`, `ln`, `sleep`, `ip`, etc.). [`initramfs-init.example`](initramfs-init.example) remains in the documentation as a minimal reference example.

To fetch the static `aarch64` BusyBox binary reproducibly (Ubuntu `busybox-static:arm64` `1:1.37.0-7ubuntu1`, ~1.98 MB; `build-gt2pro.sh` automates this into `out/tools/busybox-aarch64` when `BUSYBOX` is unset):

```sh
mkdir -p /tmp/busybox-arm64 && cd /tmp/busybox-arm64
apt-get download busybox-static:arm64
ar x busybox-static_*_arm64.deb
tar -xf data.tar.* ./usr/bin/busybox
file usr/bin/busybox   # ELF 64-bit LSB executable, ARM aarch64, statically linked
```

`build-gt2pro.sh` pins `SOURCE_DATE_EPOCH`, `KBUILD_BUILD_TIMESTAMP`, `KBUILD_BUILD_VERSION=1`, `KBUILD_BUILD_USER=omnipha`, `KBUILD_BUILD_HOST=sm8450`, `LC_ALL=C`, `TZ=UTC0`, `cpio --reproducible`, and `gzip -n -9` so repeated runs against the same inputs yield identical SHA-256 checksums. All outputs stay inside git-ignored `out/` (`out/dist/`).

SM8450 (`taro`, Android 12+ firmware) uses the split `boot` + `vendor_boot` v4 layout (4096-byte pages):

- `boot.img` (header v4): `Image.gz` + generic/initramfs ramdisk + `--cmdline` (including `console=ttyGS0`)
- `vendor_boot.img` (header v4): `sm8450-realme-gt2pro.dtb` + vendor ramdisk + `--vendor_cmdline "console=ttyGS0"` + explicit load addresses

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
  --kernel out/arch/arm64/boot/Image.gz \
  --ramdisk initramfs.cpio.gz \
  --cmdline "console=ttyGS0 earlycon" \
  --output boot.img

mkbootimg \
  --header_version 4 \
  --pagesize 4096 \
  --base 0x00000000 \
  --kernel_offset 0x00008000 \
  --ramdisk_offset 0x01000000 \
  --tags_offset 0x00000100 \
  --dtb_offset 0x01f00000 \
  --dtb out/arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dtb \
  --vendor_cmdline "console=ttyGS0" \
  --vendor_ramdisk vendor_ramdisk.cpio.gz \
  --vendor_boot vendor_boot.img
```

If testing with an empty vendor ramdisk, provide a minimal empty cpio archive as `vendor_ramdisk.cpio.gz`. Keep `cmdline` consistent with your root/initramfs setup (`console=ttyGS0` must be preserved so kernel `printk` routes to the USB gadget serial console).

## 5. Owner Flash and Verified Recovery Path (Unlocked Bootloader)

On SM8450 (`taro`, Android Boot Image v4), `boot.img` contains the compressed kernel (`Image.gz`) and `initramfs.cpio.gz`, while `vendor_boot.img` contains the device tree (`sm8450-realme-gt2pro.dtb`). The bootloader loads the DTB from `vendor_boot.img`, so a plain `fastboot boot boot.img` pairs the mainline kernel with the stock `vendor_boot` DTB and **cannot** boot the mainline kernel. Both `boot.img` and `vendor_boot.img` must be flashed together to the active slot; the bootloader itself (`xbl`, `xbl_config`, `abl`, `devcfg`) is left completely untouched.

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

4. Observe the host for `/dev/ttyACM*` (`1d6b:0104`) enumeration over USB-C and capture `printk` + BusyBox shell output on `/dev/ttyGS0` (see [USB-GADGET.md](USB-GADGET.md)).

5. **Verified Recovery Path (restore stock Android 12 `boot` and `vendor_boot`):**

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

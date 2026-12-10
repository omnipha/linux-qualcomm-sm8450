# Build and Flash Path — realme GT 2 Pro (`SM8450` / `taro`, `RE547F`)

This document describes how to build the baseline kernel and device tree from `omnipha_sm8450_defconfig` and how the device owner packages and flashes/boots them via bootloader `fastboot` on an unlocked realme GT 2 Pro (`RMX3300` CN / `RMX3301` global, device `RE547F`).

> [!NOTE]
> Boot, USB gadget, display, GPU, touch, WLAN, BT, UFS OTA, and camera sensor bring-up are now measured on `mb009` (`RMX3300` / `RE547F`); see [STATUS.md](STATUS.md) for current verified results and remaining gaps. The owner / operator performs flashing on the target unit within the slot-`a` allowlist.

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

## 3. Consoles: Visible Display (`simpledrm` + `tty0`), UART (`ttyMSM0`), and USB Gadget (`ttyGS0`)

`omnipha_sm8450_defconfig` enables:

- **Visible display console**: `CONFIG_DRM_SIMPLEDRM=y`, `CONFIG_DRM_CLIENT_LIB=y`, `CONFIG_DRM_CLIENT_SELECTION=y`, `CONFIG_DRM_CLIENT_SETUP=y`, `CONFIG_DRM_GEM_SHMEM_HELPER=y`, `CONFIG_DRM_FBDEV_EMULATION=y`, `CONFIG_DRM_CLIENT_DEFAULT_FBDEV=y`, `CONFIG_FRAMEBUFFER_CONSOLE=y`, `CONFIG_FRAMEBUFFER_CONSOLE_DETECT_PRIMARY=y`, `# CONFIG_FRAMEBUFFER_CONSOLE_DEFERRED_TAKEOVER is not set`, `CONFIG_VT=y`, `CONFIG_VT_CONSOLE=y`, `CONFIG_LOGO=y`, `CONFIG_FONT_8x8=y`, `CONFIG_FONT_8x16=y`.
- **Early-boot ARM64 / QCOM baseline**: 4K pages (`CONFIG_ARM64_4K_PAGES=y`), 39-bit VA / 48-bit PA (`CONFIG_ARM64_VA_BITS_39=y`, `CONFIG_ARM64_PA_BITS_48=y`, matching stock 5.10.66), `# CONFIG_ARM64_LPA2`, `MTE`, `PTR_AUTH`, `BTI`, `E0PD`, `EPAN`, `POE`, `HAFT`, `GCS`, `LSUI`, `SVE`, `SME`, and `RANDOMIZE_BASE` disabled to avoid EL2/MMU early-boot traps; `CONFIG_QCOM_TZMEM_MODE_GENERIC=y`, `CONFIG_QCOM_SOCINFO=y`, `CONFIG_QCOM_SCM=y`, `CONFIG_QCOM_RPMH=y`, `CONFIG_QCOM_SMEM=y`, `CONFIG_QCOM_AOSS_QMP=y`, `CONFIG_SM_GCC_8450=y`, `CONFIG_RESET_QCOM_PDC=y`, `CONFIG_POWER_RESET_QCOM_PON=y`, `CONFIG_QCOM_GPI_DMA=y`, `CONFIG_QCOM_LLCC=y`, `CONFIG_QCOM_PBS=y` all built-in (`=y`).
- **Serial UART**: `CONFIG_SERIAL_QCOM_GENI=y`, `CONFIG_SERIAL_QCOM_GENI_CONSOLE=y`.
- **USB gadget serial console and Ethernet**: `CONFIG_USB_GADGET=y`, `CONFIG_USB_DWC3=y`, `CONFIG_USB_DWC3_DUAL_ROLE=y`, `CONFIG_USB_DWC3_QCOM=y`, `CONFIG_PHY_QCOM_USB_SNPS_FEMTO_V2=y`, `CONFIG_USB_CONFIGFS=y`, `CONFIG_USB_CONFIGFS_ACM=y`, `CONFIG_USB_CONFIGFS_RNDIS=y`, `CONFIG_USB_CONFIGFS_ECM=y`, `CONFIG_USB_CONFIGFS_NCM=y`, `CONFIG_USB_U_SERIAL=y`, `CONFIG_U_SERIAL_CONSOLE=y`, `CONFIG_USB_U_ETHER=y`.
- **Persistent crash logging (`pstore` / `ramoops`)**: `CONFIG_PSTORE=y`, `CONFIG_PSTORE_RAM=y`, `CONFIG_PSTORE_CONSOLE=y`, `CONFIG_PSTORE_PMSG=y`, `# CONFIG_PSTORE_COMPRESS is not set` (uncompressed plain-text logs).
- **Default cmdline (`CONFIG_CMDLINE_FROM_BOOTLOADER=y`)**:
  `earlycon=tty0 console=ttyMSM0,115200n8 console=ttyGS0 console=tty0 clk_ignore_unused pd_ignore_unused loglevel=7`

In `sm8450-realme-gt2pro.dts`:

- `/memory` replaces the inherited `sm8450.dtsi` `memory@a0000000` node (`/delete-node/ memory@a0000000;`) with `reg = <0x0 0x0 0x0 0x0>` (matching the stock DTB), so Qualcomm ABL populates the real physical RAM base (`0x80000000`) and size rather than misaligning RAM above the `0x80000000..0x9f500000` firmware reserved regions.
- `/reserved-memory/ramoops@e8000000` (`reg = <0x0 0xe8000000 0x0 0x280000>`, `record-size = <0x40000>`, `console-size = <0x40000>`, `pmsg-size = <0x200000>`, `no-map`) captures oops/panic kmsg dumps and live console output across warm reboots in write-combined (`mem-type = 0`) memory inside the `0xe5700000..0xe8800000` gap verified unreserved in both `sm8450.dtsi` and `/tmp/stock.dts` (completely clear of `qheebsp_reserved_mem@e0000000`).
- `/reserved-memory/splash_region` (`0xb8000000`, size `0x2b00000`, `label = "cont_splash_region"`, `no-map`) matches downstream `waipio-sde-display.dtsi` and instructs Qualcomm ABL to keep the display pipeline powered across kernel handoff.
- `/chosen/framebuffer@b8000000` (`compatible = "simple-framebuffer"`, `1080x2412`, stride `4320`, `format = "a8r8g8b8"`) exposes the bootloader-initialized splash framebuffer (matching downstream `dsi-panel-oplus21631-samsung-1440-3216-dsc-cmd-t0.dtsi` default `cell-index = <0>` timing `timing@fhd_sdc_120`).
- `/chosen/stdout-path = "serial0:115200n8"` (`serial0 = &uart7` at `0x99c000`, matching stock `/soc/qcom,qup_uart@99c000:115200n8`) and `/chosen/bootargs` enables `ttyMSM0`, `ttyGS0`, and `tty0` (with `earlycon=tty0`, `clk_ignore_unused`, and `pd_ignore_unused` so unused GCC display clocks and `MMCX` are not gated off while `simpledrm` scans out).
- `usb_1` (`0xa600000`) is configured in USB 2.0 peripheral mode (`dr_mode = "peripheral"`).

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

By default, `build-gt2pro.sh` packages a runnable POSIX `/init` alongside [`gadget-setup.sh`](gadget-setup.sh) (`/sbin/gadget-setup.sh`) and a static `aarch64` BusyBox (`/bin/busybox` with `/bin/sh -> busybox` and symlinks for `mount`, `setsid`, `cat`, `ls`, `mkdir`, `grep`, `ln`, `sleep`, `ip`, etc.), as well as a Test-D minimal variant (`boot-minimal.img` + `initramfs-minimal.cpio.gz` with `/bin/sh` only and no `gadget-setup.sh`, also selectable as `boot.img` via `--minimal-initramfs`). [`initramfs-init.example`](initramfs-init.example) remains in the documentation as a minimal reference example.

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
  --ramdisk initramfs.cpio.gz \
  --cmdline "earlycon=tty0 console=ttyMSM0,115200n8 console=ttyGS0 console=tty0 clk_ignore_unused pd_ignore_unused loglevel=7" \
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
  --vendor_cmdline "earlycon=tty0 console=ttyMSM0,115200n8 console=ttyGS0 console=tty0 clk_ignore_unused pd_ignore_unused loglevel=7" \
  --vendor_ramdisk vendor_ramdisk.cpio.gz \
  --vendor_boot vendor_boot.img
```

If testing with an empty vendor ramdisk, provide a minimal empty cpio archive as `vendor_ramdisk.cpio.gz`. Keep `cmdline` consistent with your root/initramfs setup (`console=tty0` and `console=ttyGS0` must be preserved so kernel `printk` routes to both the panel framebuffer console and the USB gadget serial console).

## 5. Owner Flash and Verified Recovery Path (Unlocked Bootloader)

On SM8450 (`taro`, Android Boot Image v4), `boot.img` contains the uncompressed kernel (`Image`) and `initramfs.cpio.gz`, while `vendor_boot.img` contains the device tree (`sm8450-realme-gt2pro.dtb`). The bootloader loads the DTB from `vendor_boot.img`, so a plain `fastboot boot boot.img` pairs the mainline kernel with the stock `vendor_boot` DTB and **cannot** boot the mainline kernel. Both `boot.img` and `vendor_boot.img` must be flashed together to the active slot; the bootloader itself (`xbl`, `xbl_config`, `abl`, `devcfg`) is left completely untouched.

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
     With `CONFIG_PANIC_TIMEOUT=0`, a kernel panic or oops halts on screen so you can photograph/read the last `Call trace:` / `Kernel panic` lines directly off the panel (`console=tty0`). If the device resets (or after a manual power-cycle into a working boot), the panic and console buffers are preserved in `ramoops` (`0xe8000000`).
   - **If the screen still stays stuck on the realme logo and reboot-loops without text:**
     That indicates the failure happens before `simpledrm` / `fbcon` initializes (either inside ABL before kernel entry or very early in kernel startup prior to `arch_initcall_sync`). Recover to stock via step 6 and capture the exact timing (seconds on realme logo before reboot).

5. **Reading a saved `pstore` / `ramoops` log after a panic:**

   The packaged BusyBox initramfs automatically mounts `pstore` at `/sys/fs/pstore`. If the kernel panicked on the previous boot and rebooted into the mainline initramfs shell (over `/dev/ttyACM0` or `/dev/tty0`), inspect the preserved records directly:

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

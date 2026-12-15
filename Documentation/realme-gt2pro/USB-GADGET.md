# USB-C Gadget Console and SSH Bring-Up — realme GT 2 Pro (`SM8450` / `taro`)

This document describes the USB-C composite gadget path (`ttyGS0` serial console + `usb0` Ethernet over RNDIS/ECM) for initial bring-up on the realme GT 2 Pro (`RMX3300` / `RMX3301`, device `RE547F`).

> [!NOTE]
> The USB-C composite gadget path (`ttyGS0` + `usb0` `172.16.42.1/24` + SSH) is verified live on `mb009` (`RMX3300` / `RE547F`); see [STATUS.md](STATUS.md) for current measured hardware status.

## 1. End-to-End Kernel and Device-Tree Wiring

### Kernel Configuration (`omnipha_sm8450_defconfig`)

All required drivers and console hooks are built into the kernel (`=y`) so the gadget can be brought up from a minimal initramfs with no module loading:

- UDC and PHY: `CONFIG_USB_GADGET=y`, `CONFIG_USB_DWC3=y`, `CONFIG_USB_DWC3_DUAL_ROLE=y`, `CONFIG_USB_DWC3_QCOM=y`, `CONFIG_PHY_QCOM_USB_SNPS_FEMTO_V2=y`
- ConfigFS composite framework: `CONFIG_CONFIGFS_FS=y`, `CONFIG_USB_CONFIGFS=y`
- Serial console function: `CONFIG_USB_CONFIGFS_ACM=y` (`CONFIG_USB_F_ACM=y`), `CONFIG_USB_U_SERIAL=y`, `CONFIG_U_SERIAL_CONSOLE=y`
- Network functions: `CONFIG_USB_CONFIGFS_RNDIS=y` (`CONFIG_USB_F_RNDIS=y`), `CONFIG_USB_CONFIGFS_ECM=y` (`CONFIG_USB_F_ECM=y`), `CONFIG_USB_CONFIGFS_NCM=y` (`CONFIG_USB_F_NCM=y`), `CONFIG_USB_U_ETHER=y`
- Kernel command line fallback: `CONFIG_CMDLINE="console=ttyGS0"`, `CONFIG_CMDLINE_FROM_BOOTLOADER=y`

### Device Tree (`arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts`)

- `/chosen/bootargs` is set to `"console=ttyGS0"`.
- `&usb_1` (`usb@a600000`) is enabled in USB 2.0 OTG mode (`dr_mode = "otg"`, `role-switch-default-mode = "peripheral"`, `maximum-speed = "high-speed"`, `qcom,select-utmi-as-pipe-clk`, `phys = <&usb_1_hsphy>`) and linked to `pmic-glink` `connector@0` for Type-C dual-role switching. On legacy `vendor_boot_a` hybrid DTBs that still declare `dr_mode = "peripheral"`, `CONFIG_QCOM_GT2PRO_USB_DRD_FIXUP=y` (`drivers/soc/qcom/gt2pro_usb_drd.c`) applies an `arch_initcall` DT overlay from `boot_a` before platform device population (disable with `gt2pro_usb_drd=0`).
- `&usb_1_hsphy` (`phy@88e3000`) is enabled with its RPMh regulator supplies (`pm8350_l5`, `pm8350c_l1`, `pm8350_l2`).

### Boot Console Flow

1. `mkbootimg` passes `console=ttyGS0` in `--cmdline` (`boot.img`) and `--vendor_cmdline` (`vendor_boot.img`).
2. When early userspace creates `functions/acm.usb0` in configfs, `f_acm` allocates `ttyGS0` (`port_num = 0`) and `u_serial` registers the `ttyGS` console with `CON_PRINTBUFFER`.
3. Once the gadget is bound to UDC `a600000.usb`, buffered kernel `printk` messages replay over USB-C and live kernel logs + `/dev/ttyGS0` tty traffic become available on the host.

## 2. Initramfs Integration

Two reference files are provided in `Documentation/realme-gt2pro/`:

- [`gadget-setup.sh`](gadget-setup.sh): POSIX `sh` script (BusyBox-compatible) that mounts `proc`/`sysfs`/`devtmpfs`/`configfs`, waits for `a600000.usb`, configures `gt2pro` (`1d6b:0104`) with `rndis.usb0` (or `ecm.usb0`/`ncm.usb0`) + `acm.usb0`, sets Microsoft OS descriptors for RNDIS, binds the UDC, and assigns `172.16.42.1/24` to `usb0`.
- [`initramfs-init.example`](initramfs-init.example): minimal BusyBox `/init` example showing how `gadget-setup.sh`, an optional SSH server (`dropbear`), and an interactive shell on `/dev/ttyGS0` plug into `initramfs.cpio.lz4`.

### Option A: Packaged BusyBox Initramfs (`build-gt2pro.sh`, default)

[`build-gt2pro.sh`](../../build-gt2pro.sh) packages a runnable `initramfs.cpio.lz4` into `boot.img` automatically. It installs a static `aarch64` BusyBox binary at `/bin/busybox` with `/bin/sh -> busybox` and POSIX/bring-up symlinks (`mount`, `setsid`, `cat`, `ls`, `mkdir`, `grep`, `ln`, `sleep`, `ip`, etc.), copies [`gadget-setup.sh`](gadget-setup.sh) to `/sbin/gadget-setup.sh`, and writes a runnable POSIX `/init` that mounts `proc`/`sysfs`/`devtmpfs`/`devpts`, runs `/sbin/gadget-setup.sh`, and spawns an interactive shell on `/dev/ttyGS0`.

To fetch the static `aarch64` BusyBox binary manually and reproducibly (Ubuntu `busybox-static:arm64`, e.g. `1:1.37.0-7ubuntu1`, ~1.98 MB; `build-gt2pro.sh` runs this automatically when `BUSYBOX` is unset):

```sh
mkdir -p /tmp/busybox-arm64 && cd /tmp/busybox-arm64
apt-get download busybox-static:arm64
ar x busybox-static_*_arm64.deb
tar -xf data.tar.* ./usr/bin/busybox
file usr/bin/busybox
```

You can also pass a pre-fetched binary via `BUSYBOX=/tmp/busybox-arm64/usr/bin/busybox ./build-gt2pro.sh`, or pack a custom ramdisk manually using [`initramfs-init.example`](initramfs-init.example) as an example template:

```sh
install -m 0755 /tmp/busybox-arm64/usr/bin/busybox rootfs/bin/busybox
ln -s busybox rootfs/bin/sh
for cmd in mount setsid cat ls mkdir grep ln sleep ip; do ln -s busybox "rootfs/bin/$cmd"; done
install -m 0755 Documentation/realme-gt2pro/gadget-setup.sh rootfs/sbin/gadget-setup.sh
install -m 0755 Documentation/realme-gt2pro/initramfs-init.example rootfs/init
(cd rootfs && find . -print0 | cpio --null -ov --format=newc | gzip -9) > initramfs.cpio.gz
```

### Option B: Debian / Ubuntu `initramfs-tools` Hook

If building the ramdisk with `initramfs-tools`, copy `gadget-setup.sh` into the initramfs via a hook (`/etc/initramfs-tools/hooks/usb-gadget`) and invoke it from `scripts/init-top/usb-gadget`:

```sh
# /etc/initramfs-tools/hooks/usb-gadget
#!/bin/sh
set -e
[ "$1" = "prereqs" ] && exit 0
. /usr/share/initramfs-tools/hook-functions
copy_exec /usr/local/sbin/gadget-setup.sh /sbin/gadget-setup.sh
```

```sh
# /etc/initramfs-tools/scripts/init-top/usb-gadget
#!/bin/sh
[ "$1" = "prereqs" ] && exit 0
exec /sbin/gadget-setup.sh
```

### Runtime Overrides

`gadget-setup.sh` defaults to `rndis` + `acm` with device IP `172.16.42.1/24`. You can switch to CDC-ECM (recommended if your Linux host disables or blacklists `rndis_host`) or change the IP without rebuilding the ramdisk via kernel cmdline parameters or environment variables:

- Kernel cmdline: `gadget_net=ecm` (or `rndis`, `ncm`), `gadget_ip=172.16.42.1/24` (or `none`)
- Environment / argument: `GADGET_NET=ecm /sbin/gadget-setup.sh` or `/sbin/gadget-setup.sh ecm`

## 3. Host-Side Verification Path (Linux Host)

Connect the realme GT 2 Pro to the Linux host over USB-C after booting the packaged `boot.img` + `vendor_boot.img`.

### 3.1 Verify USB Enumeration

```sh
lsusb -d 1d6b:0104
dmesg | tail -n 30
```

Expected host kernel bindings:

- **Serial console (`acm.usb0`)**: `cdc_acm` binds and creates `/dev/ttyACM0` (or next free `/dev/ttyACM*`).
- **Network (`rndis.usb0`, default)**: `rndis_host` binds and creates `usb0` (or a systemd predictable name such as `enx020000845002` derived from `host_addr=02:00:00:84:50:02`).
- **Network (`ecm.usb0`, when `gadget_net=ecm`)**: `cdc_ether` binds and creates `usb0` / `enx020000845002`.

Check the exact device nodes created on the host:

```sh
ls -l /dev/ttyACM* /dev/serial/by-id/ 2>/dev/null
ip -br link
```

### 3.2 Open the Serial Console (`/dev/ttyACM0`)

Attach a serial terminal (ensure your user is in the `dialout` group, or run with `sudo`):

```sh
picocom -b 115200 /dev/ttyACM0
# Alternatives:
# tio /dev/ttyACM0
# screen /dev/ttyACM0 115200
```

Once `gadget-setup.sh` binds `a600000.usb`, kernel `printk` output (`console=ttyGS0`) and the initramfs shell on `/dev/ttyGS0` appear on `/dev/ttyACM0`.

### 3.3 Bring Up the USB Network Link and SSH (`usb0` / `enx*`)

Replace `<host_iface>` below with the interface name reported by `ip -br link` (typically `usb0` or `enx020000845002`):

```sh
sudo ip link set <host_iface> up
sudo ip addr replace 172.16.42.2/24 dev <host_iface>
ping -c 3 172.16.42.1
```

Once an SSH server (e.g. `dropbear` in the bring-up initramfs or `openssh-server` in rootfs) is listening on `172.16.42.1:22`:

```sh
ssh root@172.16.42.1
```

If `rndis_host` is blocked or missing on the host (`modprobe rndis_host` fails or no network interface appears), boot with `gadget_net=ecm` in the `mkbootimg --cmdline` so the gadget uses standard CDC-ECM (`cdc_ether`).

### 3.4 Persistent Host Access Without `sudo` (`udev` / `dialout` & NetworkManager)

By default on Debian/Ubuntu hosts, `/dev/ttyACM0` is owned by `root:dialout` (`0660`) and `NetworkManager` leaves `enx020000845002` disconnected (`fe80::` only) across device reboots. To allow non-root access to the serial console and keep HTTP readback (`http://172.16.42.1:8080/live-dmesg.txt`) working automatically after reboots:

```sh
# 1) Allow dialout/plugdev access to 1d6b:0104 (/dev/ttyACM* and symlink /dev/ttyGT2PRO):
sudo install -m 0644 Documentation/realme-gt2pro/99-gt2pro-gadget.rules /etc/udev/rules.d/
sudo usermod -aG dialout "$USER"
# If a prior root redirection left a regular file at /dev/ttyACM0 masking 166:0, clear it:
[ ! -c /dev/ttyACM0 ] && sudo rm -f /dev/ttyACM0
sudo udevadm control --reload-rules && sudo udevadm trigger --subsystem-match=tty

# 2) Persist static host IP 172.16.42.2/24 on enx020000845002 (host_addr=02:00:00:84:50:02):
sudo nmcli connection add type ethernet ifname enx020000845002 con-name gt2pro-usb \
  ipv4.method manual ipv4.addresses 172.16.42.2/24 ipv6.method link-local autoconnect yes
sudo nmcli connection up gt2pro-usb
```

Note that `usermod -aG dialout` applies to new login sessions (`newgrp dialout` for the current shell), whereas `GROUP="plugdev"` and `TAG+="uaccess"` in [`99-gt2pro-gadget.rules`](99-gt2pro-gadget.rules) apply immediately on the next `udev` event for local users already in `plugdev`.

### 3.5 Autonomous Return to Bootloader Fastboot

On SM8450 (`nvmem-reboot-mode` on `soc:reboot_reason` → `c42d000.qcom,spmi:qcom,pmk8350@0:sdam@7100` `reboot-reason@48`, `mode-bootloader = <0x02>`, read-only mode table at `/sys/class/reboot-mode/nvmem-reboot-mode/reboot_modes`), plain SysRq `b` (`echo b > /proc/sysrq-trigger`) calls `emergency_restart()` directly without invoking `reboot_notifier_list` or `panic_notifier_list`, and BusyBox/forced `reboot -f` only issues `RB_AUTOBOOT` without `"bootloader"`. Returning to bootloader fastboot (`18d1:d00d`) requires either `LINUX_REBOOT_CMD_RESTART2` (`"bootloader"`, triggering `reboot_notifier_list` -> `nvmem_reboot_mode_write(0x02)`) or `panic()` (`sysrq c` -> `nvmem_reboot_mode_panic()`).

The boot chain provides three triggers without physical device interaction:

1. **Debian userspace helper (`/usr/local/sbin/gt2pro-reboot-fastboot`, via `/dev/ttyACM0` or SSH):**
   ```sh
   printf 'gt2pro-reboot-fastboot\n' > /dev/ttyACM0
   ```
   Installed from [`Documentation/realme-gt2pro/gt2pro-reboot-fastboot`](gt2pro-reboot-fastboot). Runs as `root` and executes:
   1. Snapshot `dmesg` into `/run/pstore/live-dmesg.txt` + `sync`.
   2. **Primary (`reboot_modes` includes `bootloader`):** `python3` syscall `__NR_reboot` (`142`, `LINUX_REBOOT_MAGIC1`, `LINUX_REBOOT_MAGIC2`, `LINUX_REBOOT_CMD_RESTART2` `0xa1b2c3d4`, `"bootloader"`) → writes `0x02` (`bootloader`) to `pmk8350` `sdam@7100` via `nvmem-reboot-mode` and resets cleanly. Skipped when `/sys/class/reboot-mode/nvmem-reboot-mode/reboot_modes` is empty (`-ENODATA`, e.g., Realme stock DT `/soc/reboot_reason` lacking `mode-bootloader`, where `RESTART2("bootloader")` would otherwise normal-reboot back into Linux).
   3. **Fallback 1 (guarded):** if `/proc/sys/kernel/sysrq` allows `SYSRQ_ENABLE_DUMP` (`mask == 1` or `(mask & 0x08) != 0`), set `/proc/sys/kernel/panic = 2` and trigger `c > /proc/sysrq-trigger` (`nvmem_reboot_mode_panic()`, which writes `0x02` for `qcom,reboot-reason` even without `mode-bootloader` in DT).
   4. **Fallback 2 (guarded):** if `/proc/sys/kernel/sysrq` allows `SYSRQ_ENABLE_BOOT` (`mask == 1` or `(mask & 0x80) != 0`), trigger `b > /proc/sysrq-trigger` (never unconditional).
   5. **Fallback 3:** `exec reboot -f`.
2. **Pre-`switch_root` cmdline watchdog (`gt2pro_autoreboot=<seconds>`, default `0` = disabled):**
   Pass `gt2pro_autoreboot=120` on the boot cmdline for test images that must auto-recover if `switch_root` never completes. `/init` writes `/run/.pre_switch_root`, clears it right before `switch_root`, and otherwise invokes `/sbin/reboot-bootloader 2` after `<seconds>`. Leave omitted/`0` for normal Debian boots so Debian stays running until triggered.
3. **Initramfs direct trigger (`/sbin/reboot-bootloader` or `reboot_bootloader_after=<seconds>`):**
   Inside the pre-`switch_root` BusyBox shell, run `reboot-bootloader` (sets `/proc/sys/kernel/panic` to `2` s and writes `c > /proc/sysrq-trigger`), or pass `reboot_bootloader_after=<seconds>` on the boot cmdline.



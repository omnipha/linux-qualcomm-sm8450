# Debian arm64 Userspace Bring-Up & Rootfs Plan (`SM8450` / `realme GT 2 Pro`)

This document defines the reproducible host build path for a minimal Debian `arm64` (`trixie`) userspace rootfs, the two kernel/initramfs boot paths on the realme GT 2 Pro (`RMX3300`/`RMX3301`, `RE547F`), and the current packaging state across the `omnipha` repositories.

> [!NOTE]
> As of `cont34` (2026-12-08), **no Debian rootfs `.ext4` or `.tar.xz` artifact has been built or booted on `b45e5986` yet** because host prerequisites (`mmdebstrap`, `uidmap`) are not installed on `vmware007` and unprivileged user namespaces are restricted by AppArmor (`kernel.apparmor_restrict_unprivileged_userns = 1`). All host facts and kernel config/DT facts below were directly checked in files and command outputs.

---

## 1. Host Debian `arm64` Rootfs Build (Reproducible Path)

### 1.1 Measured Host Status (`vmware007`, 2026-12-08)

- **Present and working:**
  - `e2fsprogs` (`1.47.2-3ubuntu4`): `/sbin/mkfs.ext4` and `/sbin/mke2fs` (`mke2fs -d <dir>` creates an `ext4` image without root or loop mounting).
  - `qemu-user` (`1:10.2.1+ds-1ubuntu3.3`, `/usr/bin/qemu-aarch64`) + `qemu-user-binfmt` (`/proc/sys/fs/binfmt_misc/qemu-aarch64` registered).
  - `systemd-container` (`259.9-0ubuntu0.1`), `perl` (`5.40.1-7ubuntu0.5`), `squashfs-tools` (`1:4.7.5-1`).
- **Missing / blocked for unprivileged build:**
  - `mmdebstrap` (apt candidate `1.5.7-3`), `debootstrap` (apt candidate `1.0.142ubuntu2`), `uidmap`, `fakeroot`, `fakechroot`, and `proot` are **not installed**.
  - `/proc/sys/kernel/apparmor_restrict_unprivileged_userns` is `1`, so `unshare -Ur id` fails with `unshare: Schreiben fehlgeschlagen /proc/self/uid_map: Vorgang nicht zulässig` (matching the limit already recorded in `omnipha/builder` commit `cf9e741`, `docs/debian-rootfs.md`).

### 1.2 Target Package Set

Minimum bring-up package selection on Debian `trixie` (`arm64`, `minbase` variant):

- `ca-certificates`
- `openssh-server`
- `systemd-networkd` (alternatively `systemd-sysv` provides `systemd` PID 1 + `systemd-networkd`)
- `systemd-timesyncd`
- `python3`
- `sudo`

### 1.3 Reproducible Build Commands (Run Once Host Prerequisites Exist)

Owner host prerequisite setup (one-time, with `sudo`):

```sh
sudo apt-get update
sudo apt-get install -y mmdebstrap uidmap qemu-user-static arch-test binfmt-support e2fsprogs
```

#### Method A — Via `omnipha/builder` (`debian_rootfs`, commit `cf9e741`)

Produces a rootfs-only tarball `<output>/debian-rootfs-trixie-arm64.tar.xz` using rootless `mmdebstrap --mode=unshare`:

```sh
python3 -m debian_rootfs \
  --suite trixie \
  --arch arm64 \
  --variant minbase \
  --package ca-certificates \
  --package systemd-sysv \
  --package systemd-timesyncd \
  --package openssh-server \
  --package python3 \
  --package sudo \
  --output out/debian-rootfs
```

#### Method B — Direct `mmdebstrap` + Unprivileged `mke2fs -d` to `.ext4`

Produces both a rootfs directory/tarball and a raw `ext4` image without mounting a loop device (when AppArmor allows `mmdebstrap --mode=unshare`, or with `--mode=root` under `sudo`):

```sh
mkdir -p out/debian-rootfs/staging out/debian-rootfs/root
mmdebstrap --mode=unshare --arch=arm64 --variant=minbase \
  --include=ca-certificates,systemd-sysv,systemd-timesyncd,openssh-server,python3,sudo \
  --customize-hook='chroot "$1" mkdir -p /etc/systemd/network && printf "[Match]\nName=usb0\n\n[Network]\nAddress=172.16.42.1/24\n" > "$1/etc/systemd/network/10-usb0.network" && chroot "$1" systemctl enable systemd-networkd ssh' \
  trixie out/debian-rootfs/debian-rootfs-trixie-arm64.tar.xz http://deb.debian.org/debian

tar --numeric-owner -xpf out/debian-rootfs/debian-rootfs-trixie-arm64.tar.xz -C out/debian-rootfs/root
truncate -s 1024M out/debian-rootfs/debian-rootfs-trixie-arm64.ext4
/sbin/mke2fs -t ext4 -L omnipha-root -d out/debian-rootfs/root out/debian-rootfs/debian-rootfs-trixie-arm64.ext4
sha256sum out/debian-rootfs/debian-rootfs-trixie-arm64.tar.xz out/debian-rootfs/debian-rootfs-trixie-arm64.ext4 > out/debian-rootfs/SHA256SUMS
```

Record the generated `SHA256SUMS` for both files alongside any build log. Do not commit SSH private keys, firmware blobs, or device dumps.

---

## 2. Kernel Config, Storage & Network Pre-Checks (`out/.config`, `sm8450-realme-gt2pro.dts`)

Verified directly from `arch/arm64/configs/omnipha_sm8450_defconfig`, `out/.config`, `arch/arm64/boot/dts/qcom/sm8450.dtsi`, `arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts`, and `out/dist/test19/live-dmesg-host-readback.txt`:

- **Relevant kernel options (`out/.config`):**
  - Built-in (`=y`): `CONFIG_EXT4_FS=y`, `CONFIG_BLK_DEV_LOOP=y`, `CONFIG_BLK_DEV_SD=y`, `CONFIG_SCSI_UFSHCD=y`, `CONFIG_SCSI_UFSHCD_PLATFORM=y`, `CONFIG_SCSI_UFS_QCOM=y`, `CONFIG_SYSCTL=y`, `CONFIG_MAGIC_SYSRQ=y`, `CONFIG_NVMEM_REBOOT_MODE=y`.
  - Modular (`=m`): `CONFIG_BLK_DEV_NBD=m` (not usable before modules or `=y` change).
  - Not set: `CONFIG_BLK_DEV_RAM` (`# CONFIG_BLK_DEV_RAM is not set`), `CONFIG_9P_FS` (unset).
- **UFS status on hardware (important blocker before Path A):**
  - `arch/arm64/boot/dts/qcom/sm8450.dtsi` defines `ufs_mem_hc: ufshc@1d84000` and `ufs_mem_phy: phy@1d87000` with `status = "disabled"`.
  - [`arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts`](../arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts#L242-L243) does not enable `&ufs_mem_hc` or `&ufs_mem_phy` (they remain stubbed in `dtbo-stubs`), so `test19` `live-dmesg` logs `ufs_qcom_pltform_init returned 0` without probing `1d84000.ufshc` or enumerating `/dev/sd*`.
  - In `test20-udc-hold`, HTTP `curl http://172.16.42.1:8080/live-dmesg.txt` timed out because host interface `enx020000845002` had no static `172.16.42.2/24` IPv4 after reboot (`curl: (28)`), so live `/proc/partitions` could not yet be read from `b45e5986`. Never guess partition numbers or names (`sda..sdf`) before reading `/proc/partitions` on device!

---

## 3. Target Boot Paths (Plan Only — No Flash in `cont34`)

### Path A — `ext4` Rootfs on Writable UFS Partition (`root=... rootwait`)

1. **UFS DT bring-up & read-only inspection first:**
   - Enable `&ufs_mem_hc` and `&ufs_mem_phy` with verified RMX3300 PMIC regulator supplies (`vcc-supply`, `vccq-supply`, `vdd-hba-supply`, `vdda-phy-supply`, `vdda-pll-supply`, reset GPIO) in `sm8450-realme-gt2pro.dts`.
   - Boot a ramdisk-only kernel (`test20`-style UDC + `/dev/ttyACM0`) and read `/proc/partitions`, `/sys/block/sd*/device/*`, and `sgdisk -p /dev/sd*` read-only.
   - Verify no guarded partitions (`xbl*`, `abl`, `devcfg`, `modem*`, `efs`, `fsc`, `fsg`, `persist`, `vbmeta`) can ever be targeted. Choose a verified writable non-guarded partition (typically `userdata` only after explicit owner consent/backup, or a dedicated spare non-critical partition).
2. **Flash & boot:**
   - Flash the `.ext4` (or `img2simg` sparse image) to the verified target partition via `fastboot flash <verified_part> debian-rootfs-trixie-arm64.ext4`.
   - Pass `root=PARTLABEL=<verified_part> rootfstype=ext4 rw rootwait` on boot cmdline.
   - BusyBox `/init` sets up USB gadget (`1d6b:0104`), mounts the target partition at `/newroot`, moves `/dev`/`/proc`/`/sys`/`/sys/kernel/config` (preserving live `ttyGS0`/`usb0` or handing network config to `systemd-networkd`), and runs `exec switch_root /newroot /sbin/init`.

### Path B — Rootfs over Working USB Gadget into RAM / Loop (`switch_root`, Zero UFS Risk)

Because USB RNDIS/ECM (`172.16.42.1/24` <-> `172.16.42.2/24`) already comes up cleanly in `6–7 s` and the device has 8–12 GB RAM, Debian userspace can boot with **zero writes to UFS**:

1. **Transport over `usb0`:**
   - Initramfs `/init` runs `/sbin/gadget-setup.sh` (`usb0 = 172.16.42.1/24`) and fetches either:
     - `debian-rootfs-trixie-arm64.tar.xz` via `wget`/`curl` from host HTTP server (`http://172.16.42.2:8000/`) and extracts directly into a `tmpfs` mount (`/newroot`, e.g. `mount -t tmpfs -o size=1536M tmpfs /newroot`), **or**
     - `debian-rootfs-trixie-arm64.ext4` into `/tmp/rootfs.ext4` and mounts it via `CONFIG_BLK_DEV_LOOP=y` (`mount -t ext4 -o loop,rw /tmp/rootfs.ext4 /newroot`).
   - Note: `CONFIG_BLK_DEV_NBD=m` could also stream a host `.ext4` without holding it in RAM if changed to `=y` in `omnipha_sm8450_defconfig` and `nbd-client` is added to initramfs; for a ~150–300 MB minimal rootfs, RAM `tmpfs`/`loop` requires **no kernel config changes**.
2. **Switch root while keeping `usb0` alive:**
   - Move `/proc`, `/sys`, `/dev`, and `/sys/kernel/config` into `/newroot` (`mount --move`), avoid tearing down `$CONFIGFS_GADGET/gt2pro`, and execute `exec switch_root /newroot /sbin/init`.
   - `systemd-networkd` finds `usb0` already created by configfs and applies `10-usb0.network` (`172.16.42.1/24`), after which `ssh root@172.16.42.1` connects directly into Debian PID 1 (`systemd`).

---

## 4. Ecosystem Packaging Check (`cont34`) & Follow-Up Issue Proposal

Inspected local clones and `omnipha` GitHub repositories:

| Repo | Observed State (2026-12-08) | Gap for RMX3300/RMX3301 Debian |
|---|---|---|
| `omnipha/ports` | [`devices/realme-rmx3301/device.yaml`](file:///home/gregor/github_repos/ports/devices/realme-rmx3301/device.yaml) exists (added `2026-10-19`, metadata only: `soc: sm8450`, `nura: unverified / image: none`). Other ports (`oneplus-instantnoodlep`) still use transitional Alpine `APKBUILD`/`deviceinfo`. | No kernel/DT/udev/systemd Debian device package (`device-realme-rmx3301`) yet. |
| `omnipha/images` | Only `nothing-asteroids`, `oneplus-instantnoodlep`, `xiaomi-laurel` exist; `README.md` confirms zero public artifacts built (`builder#1` blocked on `#3`, `#4`). | No `devices/realme-rmx3301/image.yaml` and no Debian ext4/tarball builder integration yet. |
| `omnipha/builder` | Commit `cf9e741` (`builder#7`) added rootfs-only `python3 -m debian_rootfs` (`mmdebstrap --mode=unshare`, `.tar.xz` only); `builder#1` (`--non-interactive` `image.yaml` mode) remains open & blocked on `#3`/`#4`. | No `.ext4` emission (`mke2fs -d`), no SSH key / `systemd-networkd` customization hooks, no Omnipha APT repo or device-package injection, and host `vmware007` lacks `mmdebstrap`/`uidmap`/unprivileged `userns`. |
| `omnipha/deck`, `omnipha/keel`, `omnipha/rudder` | Forks of phosh/phoc/stevia `v0.59.0`, renamed to `deck`/`keel`/`rudder` with `debian/` packages `deck`, `keel`, `rudder` (`0.59.0-1omnipha7`). | Not yet built into an Omnipha Debian APT repository or wired into `builder`/`recipes`. |
| `omnipha/recipes` | Contains YAML specs (`3dprint-klipper`, `agent-host`, `homeassistant-satellite`, `security-lab`). | Package lists are conceptual/recipe YAML, not yet consumed by `debian_rootfs` or Debian metapackages. |

### Proposed Follow-Up Issue (Draft for `omnipha/builder` / `omnipha/ports` + `omnipha/linux-qualcomm-sm8450`)

- **Title:** `debian: extend rootfs-only path with unprivileged ext4 output, usb0 systemd-networkd/ssh wiring, and RMX3301 device bring-up`
- **Scope:**
  1. Provision host builder prerequisites (`mmdebstrap`, `uidmap`, `qemu-user-static`, permitted AppArmor userns profile on build host) so `python3 -m debian_rootfs` runs end-to-end on `vmware007`.
  2. Add optional `--format ext4` (via `mke2fs -t ext4 -d` + `sha256sum`) and a clean headless bring-up overlay hook (`openssh-server`, authorized key input, `systemd-networkd` `usb0 = 172.16.42.1/24`, optional `gadget-setup.sh` systemd unit for rootfs-level restarts) in `omnipha/builder`.
  3. Enable `&ufs_mem_hc`/`&ufs_mem_phy` in `arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts` and verify live `/proc/partitions` over `1d6b:0104` HTTP/`ttyACM0` before deciding on UFS Path A vs USB-to-RAM Path B `switch_root` test in initramfs.
  4. Defer `deck`/`keel`/`rudder` `.deb` repository publishing (`ports`/`images` integration) until Debian headless SSH boot over `usb0` succeeds first.

---

## 5. Measured Hardware Result (`cont35`, 2026-12-08 — Debian `trixie` `arm64` PID 1 Live via Path B)

- **Owner-built rootfs artifact on host (`2026-12-08 18:02`):**
  - File: `out/dist/debian-rootfs-arm64.img` (`1,677,721,600` bytes / `1.6 GB` ext4)
  - SHA-256: `db1a6a7eb07a0429db877ab0f4cbdb636f9a28f4396f20431346e9685195572c`
  - Embedded `/init`: mounts `proc`/`sysfs`/`devtmpfs`/`devpts`, logs `DEBIAN-ROOTFS-PID1-START` to `/dev/kmsg`, prints `/etc/hostname`, `/`, `/etc/os-release`, `ip addr`, `/proc/partitions`, and runs `exec /bin/sh`.
- **Initramfs + Flash Setup (`RE547F` / `b45e5986`, `slot_a`, `2026-12-08T17:06:56Z` / `18:06:56 CET`):**
  - Added `debian_url=` RAM-loop `switch_root` support (`wget`, `mount`/`losetup`, `switch_root`, `chroot` fallback, `mount --move /run /proc /sys /dev`) to `build-gt2pro.sh`, repacked `--skip-kernel` with the identical `test20` `Image` (`2f7221546d3ce0b9eebbf891b22619d1a70ea34c62f7dbcd4d3a41624c6dcfe2`) into `out/dist/debian-boot/boot.img` (`sha256: 6e4bf3becaadd43dd31e8a042f6ccab72435dfb8949183889cbe47e80a95d6ef`), paired with `out/dist/test20/vendor_boot-t20_mainline.img` (`ed756794...`).
  - Configured persistent host NetworkManager profile `gt2pro-usb` (`172.16.42.2/24` on `enx020000845002`) and served `out/dist` on `172.16.42.2:8081`.
- **Measured Boot Timeline ([`out/dist/flash-test-cont35.log`](../out/dist/flash-test-cont35.log), `out/dist/debian-boot/live-dmesg-cont35-final.txt`):**
  - `T+7 s`: `enx020000845002` ready (`172.16.42.2/24`), phone starts `GET /debian-rootfs-arm64.img` (`200`).
  - `T+79.6 s` (`[   79.635934]`): downloaded `1677721600` B to `/debian.img`.
  - `[   79.638324]` / `[   79.645435]`: `loop0` (`3276800` sectors) mounted `EXT4-fs (loop0)` (`be998527-1505-405e-8305-9c57ea6bff1e`).
  - `[   79.646286]`: `initramfs: switching root to Debian /mnt /init` (`</mnt/dev/ttyGS0 >/mnt/dev/tty0 2>&1`).
  - `[   79.709834]`: **`DEBIAN-ROOTFS-PID1-START`** logged to `/dev/kmsg`.
- **Live Verification Inside Debian (`/dev/ttyACM0` + HTTP `http://172.16.42.1:8080/live-dmesg.txt` `132,923` B):**
  - `/proc/1/exe -> /usr/bin/dash`; `/etc/os-release`: **`Debian GNU/Linux 13 (trixie)`** (`DEBIAN_VERSION_FULL=13.8`).
  - `df -h /`: `/dev/loop0  1.6G  406M  1.1G  29% /`; `free -m`: `Mem: 11154 total, 1835 used, 9383 free, 9318 available`.
  - Owner panel photo confirmation pending visual inspection (`stdout` of Debian `/init` directed to `/dev/tty0`).
- **Task 2 — WLAN Inventory (Read-Only Inside Debian, `cont35`):**
  - `ip link`: `lo` (`DOWN`) and `usb0` (`UP`, `02:00:00:84:50:01`) only; no `wlan0`.
  - `dmesg | grep -iE "ath11k|qcom,pcie|..."`: zero `ath11k` lines; only `1c00000.qcom,pcie` / `1c08000.qcom,pcie` `sync_state() pending`.
  - `ls -la /sys/firmware`: `devicetree` and `fdt` (`1264281` B) only.
  - Rootfs & kernel gaps: `/lib/modules` does not exist; `/lib/firmware` contains only `regulatory.db*` (no `ath11k/` / WCN6855 blobs); `out/.config` has `# CONFIG_PCI is not set` and `# CONFIG_CFG80211 is not set` (no `CONFIG_ATH11K*`); `sm8450-realme-gt2pro.dts` only stubs `wlan: stub-wlan { };` without PCIe/WCN6855 DT wiring.

---

## 6. Autonomous Fastboot Return from Running Debian (`cont39`, 2026-12-08 — Issue #11)

- **Root Cause Verified on Hardware (`RE547F` / `b45e5986`, `Dev 093` → `Dev 094`):**
  - On stock `vendor_boot` DT (`/soc/reboot_reason`, `compatible = "qcom,reboot-reason"`, `nvmem-cell-names = "restart_reason"` → PMK8350 `sdam@7100` `restart@48`, `bits = <1 7>`), no `mode-*` DT properties exist (`mode-bootloader` absent), so `/sys/class/reboot-mode/nvmem-reboot-mode/reboot_modes` returns `-ENODATA` (`[]`).
  - Consequently, not only does BusyBox/forced `reboot -f` lack `"bootloader"`, even a direct `syscall(__NR_reboot=142, LINUX_REBOOT_MAGIC1, LINUX_REBOOT_MAGIC2, LINUX_REBOOT_CMD_RESTART2, "bootloader")` sees `get_reboot_mode_magic() == 0` and performs a normal reboot back into Linux (`Dev 093` → `Dev 094` `1d6b:0104` confirmed live).
  - By contrast, `drivers/power/reset/nvmem-reboot-mode.c` wires `nvmem_reboot_mode_panic()` to `QCOM_REBOOT_REASON_BOOTLOADER` (`0x02`) for `qcom,reboot-reason` even when `mode-bootloader` is absent in DT.
- **Implementation (`cont39`):**
  - **Debian userspace helper:** [`Documentation/realme-gt2pro/gt2pro-reboot-fastboot`](../Documentation/realme-gt2pro/gt2pro-reboot-fastboot) installed as `/usr/local/sbin/gt2pro-reboot-fastboot` inside `out/dist/debian-rootfs-ui-arm64.img` (`2,726,297,600` B / `2.6 GB`, `sha256: cef4fc2c58d3d7f196e3598a8550af77c2aaf08ed7e5a78250dd48983ba46caf`). Checks `/sys/class/reboot-mode/nvmem-reboot-mode/reboot_modes` for `bootloader` first: invokes `LINUX_REBOOT_CMD_RESTART2("bootloader")` only when `bootloader` is registered (e.g. mainline DT `pmk8350.dtsi`), and otherwise uses `panic=2` + guarded SysRq `'c'` (`(mask == 1) || (mask & 0x08)`), plus guarded SysRq `'b'` (`(mask == 1) || (mask & 0x80)`) and `reboot -f` fallbacks.
  - **Pre-`switch_root` cmdline flag (`build-gt2pro.sh`):** opt-in `gt2pro_autoreboot=<seconds>` (default `0` = disabled so booted Debian stays up; triggers `/sbin/reboot-bootloader 2` only if `/run/.pre_switch_root` has not been cleared before `switch_root`).
- **Measured End-to-End Fastboot Return (`RE547F` / `b45e5986`, unchanged `boot_a` `2a99f912...` + `vendor_boot_a`, `out/dist/flash-test-cont39-e2e.log`):**
  - `T0 = 2026-12-08T21:02:01Z` (`22:02:01 CET`, `Dev 097` → `Dev 098`): `HTTP TRANSFER_DONE` at `t=126.3 s` (`2,726,297,600` B), `EXT4-fs (loop0)` → `DEBIAN-ROOTFS-PID1-START` (`[130.011899]`) → `Debian GNU/Linux 13 (trixie)` verified over `/dev/ttyACM0`.
  - Triggered `/usr/local/sbin/gt2pro-reboot-fastboot` at `2026-12-08T21:04:17.121926Z`: logged `reboot_modes=[]` → `panic=2 + sysrq-c (mask=1 has_bootloader=0)` → `Kernel panic - not syncing: sysrq triggered crash`.
  - USB gadget dropped in **`2.11 s`**; bootloader fastboot (`Bus 001 Device 099: ID 18d1:d00d`) re-enumerated at `2026-12-08T21:04:23.377238Z` (**`6.26 s`** total helper-to-fastboot, zero physical device interaction).
  - Post-return `fastboot -s b45e5986 getvar all`: `current-slot:a`, `slot-retry-count:a:7`, `slot-unbootable:a:no`, `product:taro`, `unlocked:yes`, `is-userspace:no`, `battery-voltage:8702` (`battery-soc-ok:yes`).

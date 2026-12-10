# realme GT 2 Pro (mb009) — WLAN OTA Kernel Update (`gt2pro-kernel-update`)

This document describes the on-device OTA kernel update path tracked in issue `#27`.

## Prerequisites on the Device

1. **UFS block access:** `sm8450-realme-gt2pro.dts` and `tools/gt2pro_hybrid_dtb.py` enable `ufshc@1d84000`, `ufs_mem_phy` (`1d87000`), and `crypto@1d88000` (`qcom-ice`), exposing `/dev/disk/by-partlabel/boot_a` (`/dev/sde13`) and `/dev/disk/by-partlabel/vendor_boot_a` (`/dev/sde24`).
2. **SSH over WLAN:** `/etc/ssh/sshd_config.d/99-gt2pro-usb0.conf` binds `ListenAddress 0.0.0.0` with public-key authentication only (`PasswordAuthentication no`, `PermitRootLogin prohibit-password`), allowing `ssh root@<phone-wlan-ip>` over `wlp1s0` (`MINDSTORMS`).

## A/B Slot Constraint and Recovery Plan

- Measured via fastboot (`b45e5986`):
  - `current-slot: a`, `slot-retry-count:a: 7`, `slot-unbootable:a: no`
  - `slot-unbootable:b: yes`, `slot-retry-count:b: 0` (mixed Android 15 firmware slot; never touch slot `b`)
- Because slot `b` is not safely bootable, `gt2pro-kernel-update` defaults to active slot `a` and refuses `--slot b` unless `--allow-slot-b` is explicitly given.
- **Safety and recovery guarantees:**
  - Enforces strict partition allowlist (`boot_a` / `vendor_boot_a`; never writes `vbmeta*`, `xbl*`, `abl*`, `modem*`, `dtbo*`, `persist`, `devinfo`, `misc`).
  - Verifies SHA-256 checksums before touching flash.
  - Validates Android Boot v4 (`ANDROID!`, header version 4, `kernel_size > 0`) and Vendor Boot v4 (`VNDRBOOT`, header version 4, `dtb_size > 0`), and requires `panic=600` in the `boot.img` cmdline by default.
  - Saves a pre-flash backup of active `boot_a` and `vendor_boot_a` to `/run/gt2pro-ota-backup/`.
  - Writes synchronously (`O_SYNC` + `fsync` + `BLKFLSBUF`) and verifies read-back SHA-256 before rebooting.
  - Host fallback: `panic_on_no_udc=1 oops=panic panic=600` returns a failing kernel to fastboot (`18d1:d00d`), where known-good `boot.img` / `vendor_boot.img` on the host can be flashed via `fastboot flash boot` / `vendor_boot`.

## Usage Over WLAN

On the host, serve `out/dist/` over HTTP (for example port `8081`):

```sh
python3 -m http.server 8081 --bind 0.0.0.0 --directory out/dist
```

From the host over WLAN SSH (`<phone-wlan-ip>` on `MINDSTORMS`, `<host-wlan-ip>` e.g. `192.168.178.173`):

```sh
# Dry-run verification over WLAN (no flash writes)
ssh root@<phone-wlan-ip> /usr/local/sbin/gt2pro-kernel-update \
  --dry-run \
  --boot http://<host-wlan-ip>:8081/boot.img \
  --vendor-boot http://<host-wlan-ip>:8081/vendor_boot.img \
  --sha256sums http://<host-wlan-ip>:8081/SHA256SUMS

# Live OTA flash + readback verify + reboot
ssh root@<phone-wlan-ip> /usr/local/sbin/gt2pro-kernel-update \
  --boot http://<host-wlan-ip>:8081/boot.img \
  --vendor-boot http://<host-wlan-ip>:8081/vendor_boot.img \
  --sha256sums http://<host-wlan-ip>:8081/SHA256SUMS
```

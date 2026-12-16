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
  - Validates Android Boot v4 (`ANDROID!`, header version 4, `kernel_size > 0`) and Vendor Boot v4 (`VNDRBOOT`, header version 4, `dtb_size > 0`), and enforces a single canonical decimal `panic=<1..600>` argument in the `boot.img` v4 header cmdline by default (failing safe on missing, `0`, out-of-range, malformed, or multiple/conflicting `panic=` arguments, as well as unterminated quotes or `panic=` placed after `--`; pass `--allow-no-panic-timeout` only to intentionally bypass this check).
  - **Split guard scope (`boot.img` header gate vs post-boot runtime guard):**
    - *Pre-flash boot-header gate:* `gt2pro-kernel-update` inspects only the `boot.img` v4 header cmdline (requiring a single canonical decimal `panic=<1..600>` unless `--allow-no-panic-timeout` is passed); it does not inspect or override `vendor_boot.img` (`vendor_cmdline`), DT `/chosen/bootargs`, built-in `CONFIG_CMDLINE`, or bootloader-appended parameters.
    - *Post-boot runtime guard:* `gt2pro-kernel-update --check-runtime-panic` validates effective `/proc/cmdline` and `/proc/sys/kernel/panic` using Linux `parse_args()` left-to-right semantics up to `--` (`core_param(panic, panic_timeout, int, 0644)` in `kernel/panic.c`, `param_set_int()` in `kernel/params.c`): it verifies `/proc/sys/kernel/panic` is bounded in `1..600` and matches the last `panic=` argument before `--`, and rejects missing, `0`, out-of-range, malformed, shadowed unbounded (`0`/`>600`/malformed), or mismatched values (preserving `--allow-no-panic-timeout` and `reboot=cold`). On `mb009` (`42ff3d1d`), `/boot/vendor_boot.img` `dtb#0` `/chosen/bootargs` carries `panic=600` (reused from hybrid DTB `DEFAULT_BOOTARGS` when `STOCK_VENDOR_BOOT` is absent) followed by `boot.img` `panic=120`, yielding effective `/proc/sys/kernel/panic = 120` (bounded) and `/sys/kernel/reboot/mode = cold`; `--check-runtime-panic` accepts this known-working bounded state (`OTA_RUNTIME_PANIC_COMPAT_OK`) while explicitly noting multiple bounded tokens and unproven future ABL/DT ordering across builds.
  - Saves a pre-flash backup of active `boot_a` and `vendor_boot_a` to `/boot/backup/` whenever `--boot-dir` (`/boot`) is an existing writable directory, and falls back to `/run/gt2pro-ota-backup/` otherwise (override with `--backup-dir`).
  - Writes synchronously (`O_SYNC` + `fsync` + `BLKFLSBUF`) and verifies read-back SHA-256 before updating `/boot/` (when writable, writing `boot.img`, `vendor_boot.img`, `Image`, `initramfs.cpio.lz4`, `sm8450-realme-gt2pro.dtb`, and `SHA256SUMS`) and triggering a normal reboot (with `reboot=cold` preserved on `mb009`).
  - Host fallback: `scripts/build-gt2pro-set.sh` packages `panic_on_no_udc=1 oops=panic panic=120 reboot=cold`. When a failing kernel reaches panic handling, `nvmem_reboot_mode_panic` reboots after the bounded timeout into bootloader fastboot (`18d1:d00d`), where known-good `boot.img` / `vendor_boot.img` on the host can be flashed via `fastboot flash boot` / `vendor_boot`. A bounded `panic=` timeout does **not** guarantee autonomous hostless recovery or rollback (early pre-panic failures or unbootable images still require host fastboot recovery; hostless rollback remains open in `#87`).

## Usage (On-Device or Over WLAN)

On the device directly (self-hosted build via `./scripts/build-gt2pro-set.sh` into `out/dist/`, requiring `mkbootimg`, `lz4`, `file`, and a readable 4-DTB `/boot/vendor_boot.img` or staged `STOCK_VENDOR_BOOT`):

```sh
# Build out/dist/{boot.img,vendor_boot.img,modules.tar.gz,rootfs-sync.tar.gz,SHA256SUMS} without ROOTFS_IMG
./scripts/build-gt2pro-set.sh

# Dry-run verification with local paths
sudo /usr/local/sbin/gt2pro-kernel-update \
  --dry-run \
  --boot out/dist/boot.img \
  --vendor-boot out/dist/vendor_boot.img \
  --sha256sums out/dist/SHA256SUMS

# Live flash + readback verify + /boot, modules, and rootfs-unit sync + reboot
sudo /usr/local/sbin/gt2pro-kernel-update \
  --boot out/dist/boot.img \
  --vendor-boot out/dist/vendor_boot.img \
  --sha256sums out/dist/SHA256SUMS

# Post-boot read-only runtime check on the booted device (/proc/cmdline + /proc/sys/kernel/panic)
/usr/local/sbin/gt2pro-kernel-update --check-runtime-panic
```

Or on a host, serve `out/dist/` over HTTP (for example port `8081`):

```sh
python3 -m http.server 8081 --bind 0.0.0.0 --directory out/dist
```

From the host over WLAN SSH (`<phone-wlan-ip>` on `MINDSTORMS`, `<host-wlan-ip>` e.g. `192.168.178.173`):

```sh
# Dry-run verification over WLAN (no flash writes; auto-resolves modules.tar.gz & rootfs-sync.tar.gz from SHA256SUMS)
ssh root@<phone-wlan-ip> /usr/local/sbin/gt2pro-kernel-update \
  --dry-run \
  --boot http://<host-wlan-ip>:8081/boot.img \
  --vendor-boot http://<host-wlan-ip>:8081/vendor_boot.img \
  --sha256sums http://<host-wlan-ip>:8081/SHA256SUMS

# Live OTA flash + readback verify + modules/rootfs-unit sync + reboot
ssh root@<phone-wlan-ip> /usr/local/sbin/gt2pro-kernel-update \
  --boot http://<host-wlan-ip>:8081/boot.img \
  --vendor-boot http://<host-wlan-ip>:8081/vendor_boot.img \
  --sha256sums http://<host-wlan-ip>:8081/SHA256SUMS
```

### Automatic Module & Rootfs Unit Sync

- When `--sha256sums` is provided and `--modules-tar` is omitted, `gt2pro-kernel-update` automatically resolves `modules.tar.gz` from the same directory/URL, verifies its SHA-256 against `SHA256SUMS`, extracts it into `/lib/modules/`, runs `depmod -a`, and enforces `a+rX` (`0755` directories, `0644` files) across the module trees including `depmod` output. Pass `--no-modules` only for kernel-unchanged updates (e.g., `--vendor-boot`-only DTB updates).
- When `rootfs-sync.tar.gz` is listed in `SHA256SUMS` (generated by `scripts/build-gt2pro-set.sh`), `gt2pro-kernel-update` automatically fetches, verifies, and runs the bundled `gt2pro-rootfs-sync --root / --src <sync_dir>` to sync `gt2pro-*` helpers, `systemd` units (removing stale `gt2pro-adsp-power.*`, `gt2pro-legacy-init`, and `gt2pro-usb0.service`), `modules-load.d` configs (`gt2pro-wifi-bt.conf`, `gt2pro-slpi.conf`), `gt2pro-sensors-init.service`, `journald` persistent config, `timesyncd` config, and deterministic `wlp1s0` MAC link provisioning (`--no-rootfs-sync` disables this step).
- **Version-ordered `gt2pro-kernel-update` install and bundled `gt2pro-rootfs-sync` freshness gate:**
  - `gt2pro-rootfs-sync` (`# gt2pro-rootfs-sync-version: <N>`, currently `2` with `N >= 2` for future edits) installs `gt2pro-kernel-update` using monotonic version ordering (`# gt2pro-kernel-update-version: <N>`, currently `9` with `N >= 9` for future edits, plus `v8` `844bfb892b924270f58fd9c6f20664cb71224a808c98d979f86ffdfa1e826b53` and the committed SHA-256 history `1..7` through `ccab8f48bbb4e2cfccf27c20de26a0450ab8fd6eff84fee5c7bea0659184254c`): it installs when absent, upgrades older installed updaters, keeps a newer or equal installed updater, preserves symlinks and non-managed/custom files, and refuses to replace a known installed updater with an unversioned/unknown source.
  - Before any backup, flash, `/boot`, or `/lib/modules` write (including during `--dry-run`) and again on the extracted `gt2pro-rootfs-sync` file right before executing it, `gt2pro-kernel-update` checks bundled `gt2pro-rootfs-sync` compatibility/freshness: the script must be a regular non-symlink file carrying either a single `# gt2pro-rootfs-sync-version: <N>` header with `N >= 1` (`MIN_ROOTFS_SYNC_VERSION`, accepting any future `N >= 1`) or a known-good hardened SHA-256 (`9a78de5274152eea5cc7280e006abfb3072ac0f69b5d5e9640a7b80fcf76fdc0` from `#87`, mapped to `v1`). This writable version marker is a compatibility/freshness signal, not cryptographic authenticity (`SHA256SUMS` covers manifest integrity only). Unversioned, malformed, duplicate-header, below-minimum, or unknown scripts (including pre-`#87` archives that could downgrade `/usr/local/sbin/gt2pro-kernel-update`) fail closed with a clear error before any write; future bundles remain compatible by retaining `# gt2pro-rootfs-sync-version: <N>`, while `--no-rootfs-sync` skips syncing and `--allow-old-rootfs-sync` provides an explicit compatibility/recovery override when executing an unheadered or legacy bundle is intentionally required.
  - Whenever `Documentation/realme-gt2pro/gt2pro-kernel-update` or other `gt2pro-*` helpers change without a full image build, refresh `out/dist/rootfs-sync.tar.gz` and `out/dist/SHA256SUMS` with `./scripts/build-gt2pro-set.sh --update-rootfs-sync` so the supported `out/dist/` OTA manifest does not carry a stale helper bundle.

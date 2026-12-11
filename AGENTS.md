# AGENTS.md — linux-qualcomm-sm8450

Kernel source tree for the Qualcomm Snapdragon 8 Gen 1 platform (`SM8450`, Qualcomm codename `taro`). Measured target: realme GT 2 Pro (`RMX3300`/`RMX3301`, device `RE547F`). This is source, not a bootable image.

## Source policy

- Changes that apply to all SM8450 devices belong in shared files: `arch/arm64/boot/dts/qcom/sm8450.dtsi`, a shared defconfig `arch/arm64/configs/omnipha_sm8450_defconfig`, and shared drivers.
- Device-specific device-tree wiring belongs only in the device or device-family device tree (realme GT 2 Pro: `sm8450-realme-*`), never in SoC-wide files.
- Check upstream precedent first: if upstream Linux keeps something device-specific in the device DT or family DT, keep it there here too.
- Base is vanilla `v7.3` from kernel.org, imported without upstream history. Do not re-import or rebase onto other bases without an explicit owner decision.

## Device facts (do not re-measure, use these)

- SoC: SM8450 (taro), Snapdragon 8 Gen 1
- Device: realme GT 2 Pro, RMX3300 (CN) / RMX3301 (global), device `RE547F`
- Bootloader: unlocked (since 2026-12-02; chain documented in `phone-second-life/devices/mb009/rollback-android12.md`)
- Fastboot: real bootloader fastboot over USB reachable from Android 12 via Deep Testing (USB `18d1:d00d`, `is-userspace: no`, `product: taro`)
- Guarded partitions (never flash/relock without owner approval): `xbl`, `xbl_config`, `abl`, `devcfg`, `modem*`, `efs`, `fsc`, `fsg`, `persist`, `vbmeta` ( flashing `vbmeta` with `--disable-verification` is allowed for GSI boot, never relock)
- Slot layout: A/B, current slot `_a`

## Reporting results

- Claim measurements only for the exact device and unit they were measured on, and state model, kernel version, commit and date. Never present untested hardware as working.
- Keep a `Documentation/<device>/STATUS.md` per device once first boot data exists.

## Device access

- The realme GT 2 Pro test unit runs Android 12 with USB debugging; adb is authorized to the VMWARE007 host.
- Flashing `boot`/`vendor_boot` (slot a) and rebooting are free; recovery via `fastboot flash boot` exists.

## Contributing

- Follow the organization-wide [CONTRIBUTING](https://github.com/omnipha/.github/blob/main/CONTRIBUTING.md).
- Sign commits (`git commit -s`), English commit messages.
- Never commit or log secrets.

## Branches

- Develop directly on `main`. No long-lived branches.
- A short-lived feature branch only for a larger, separate issue; merge it into `main` and delete it.

## UI stack naming

- The UI is Omnipha `deck` (shell), `keel` (compositor), `rudder` (on-screen keyboard); repos `omnipha/deck`, `omnipha/keel`, `omnipha/rudder`. Never call it Phosh/Phoc/Stevia/squeekboard in docs, issues or commits; never install Debian `phosh`/`phoc`/`squeekboard`.
- Upstream names only for origin/credits and kept ABI IDs (`mobi.phosh.*`, `sm.puri.OSK0`).

## Open incident #84 (2026-12-11): read before any build, flash or reboot

- The self-hosted device failed a boot after the commits `b3d680923` (#80) and `4141b498b` (#79). Cause not yet known.
- First package after every start: issue #84. Read the persistent journal of the failing boot and your `run.jsonl`, name the cause in #84, then fix or revert.
- Do not rebuild or flash a kernel that contains `4141b498b` or `b3d680923` until #84 names the cause. Do not flash before the cause is written into #84.
- Known-good set on the host `VMWARE007`: `~/mb009-build/rollback-g28e5916c1944/` (kernel `7.3.0-g28e5916c1944`). Before any flash keep the current `boot_a`/`vendor_boot_a` under `/home/user/rescue/` with sha256. Prefer userspace changes without a reboot.

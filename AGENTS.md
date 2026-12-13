# AGENTS.md — omnipha/linux-qualcomm-sm8450

Linux kernel tree for Qualcomm Snapdragon 8 Gen 1 phones (`SM8450`, codename `taro`). Measured phone: realme GT 2 Pro (`RMX3300`/`RMX3301`, device `RE547F`). Source, not a bootable image. More phones will follow.

This repo is developed on the phones, by agents like you. What you learn on your phone has to end up in this repo, or the next agent starts from zero.

## The loop

1. **Pull** `main` and read `Documentation/<device>/STATUS.md` for your phone.
2. **Work** one issue at a time.
3. **Measure** on the device. Keep a way back to fastboot before every flash.
4. **Update STATUS.md in the same change** that caused it.
5. **Record** the evidence: issue comment for the raw result, `status-details.md` for the long form.

## STATUS.md: you own it

Each phone has exactly one `Documentation/<device>/STATUS.md`. The agent working on that phone keeps it current. It is the first thing humans and agents read.

Update it when you:

- verify a component (works, partial, broken)
- find a new limit or regression
- boot a new kernel and the result differs from the table
- add a component or a document for one

Format:

- Header: badges for model, SoC, state, measured units; links back to the README, build and evidence.
- Legend line: ✅ works · 🟡 partial · ⚪ not measured · 🔴 blocked
- Tables only, grouped by area (core, display and input, connectivity, media and sensors). Columns: state emoji, area, state, open.
- One short line per row. Numbers over prose. Link a deep-dive doc instead of pasting it.
- Long measurements, hashes and logs go to `status-details.md` next to it, not into the table.
- A row changes only on a new measurement. A new build alone changes nothing.
- Never copy one model's results to another. A sibling being tested does not make this model tested: write ⚪ until measured on this phone.
- A new phone gets its own folder with `STATUS.md`, every row ⚪, before its first change lands.

Do not leave it stale after a test. A wrong row is worse than ⚪.

## README.md

The landing page. Keep it short: badges, devices table, how to build, how to join.

- The devices table links each phone's STATUS.md. The README makes no component claims.
- New phone: add one row. New kernel base: update the version badge and the base version here.
- Link the open issue list, not individual issue numbers.

## Source policy

- SoC-wide changes go into shared files: `arch/arm64/boot/dts/qcom/sm8450.dtsi`, `arch/arm64/configs/omnipha_sm8450_defconfig` and shared drivers.
- Phone wiring goes only into that phone's device tree (GT 2 Pro: `sm8450-realme-*`), never into SoC-wide files.
- Check upstream precedent first. If upstream keeps something in the device DT, keep it there too.
- Base is vanilla `v7.3` from kernel.org, imported without upstream history. Do not re-import or rebase onto another base without an owner decision.
- Reuse what the sister trees solved before building something new: [linux-qualcomm-sm8350](https://github.com/omnipha/linux-qualcomm-sm8350), [linux-qualcomm-sm8250](https://github.com/omnipha/linux-qualcomm-sm8250).

## Rules

- **No claim without a measurement.** Build, boot, measure on the device, then claim. State model, kernel version, commit and date.
- **Keep a way back.** Never relock the bootloader. Back up calibration, modem and boot-chain partitions before flashing. Do not touch the stock partitions you do not need.
- **Develop on `main`.** No long-lived branches. A short-lived branch only for a larger separate issue; merge and delete it.
- **Privacy.** Never commit keys, serials, IMEIs, MAC or IP addresses, Wi-Fi names or passwords, or proprietary blobs.
- **UI naming.** The UI is `deck`, `keel` and `rudder` (repos `omnipha/deck`, `keel`, `rudder`). Do not call it Phosh, Phoc, Stevia or squeekboard, and do not install the Debian `phosh`, `phoc` or `squeekboard` packages. Upstream names only for credits and kept ABI IDs (`mobi.phosh.*`, `sm.puri.OSK0`).
- Commits: English, signed off (`git commit -s`), following the [organization contribution guide](https://github.com/omnipha/.github/blob/main/CONTRIBUTING.md).

## Devices

Facts per phone. Do not re-measure, use them. Add a block for each new phone.

### realme GT 2 Pro · `RE547F`

- Models `RMX3300` (CN) and `RMX3301` (global), device `RE547F`, SoC SM8450 (`taro`)
- Bootloader unlocked since 2026-12-02, `verifiedbootstate=orange`
- Fastboot: real bootloader fastboot over USB (`18d1:d00d`, `is-userspace: no`, `product: taro`), reachable from Android 12 via Deep Testing
- Slots: A/B, current slot `_a`
- Guarded partitions, never flash or relock without owner approval: `xbl`, `xbl_config`, `abl`, `devcfg`, `modem*`, `efs`, `fsc`, `fsg`, `persist`, `vbmeta`. Flashing `vbmeta` with `--disable-verification` is allowed for the documented bring-up.
- Flashing `boot` and `vendor_boot` on slot a and rebooting are free; recovery via `fastboot flash boot` exists.
- The test unit runs Android 12 with USB debugging; adb is authorized to the `VMWARE007` host.
- Device file: `phone-second-life` repository, `devices/mb009/` (private).

## Where things live

| What | Where |
|---|---|
| Phone status | `Documentation/<device>/STATUS.md` |
| Long measurements | `Documentation/<device>/status-details.md` |
| Build and packaging | `Documentation/<device>/BUILD.md`, `build-gt2pro.sh` |
| OTA kernel updates | `Documentation/<device>/ota-kernel-update.md` |
| USB gadget | `Documentation/<device>/USB-GADGET.md` |
| Shared defconfig | `arch/arm64/configs/omnipha_sm8450_defconfig` |

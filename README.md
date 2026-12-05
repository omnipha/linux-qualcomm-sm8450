# Linux on Qualcomm SM8450

Mainline-based Linux kernel tree for devices using the Qualcomm Snapdragon 8 Gen 1 platform (`SM8450`, Qualcomm codename `taro`). The first measured target is the realme GT 2 Pro (`RMX3300` China / `RMX3301` global, device `RE547F`).

This is a kernel source tree, not a bootable image and not an installer.

## Source

- Upstream: [kernel.org stable Linux](https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git)
- Base tag: `v7.3`
- Linux version: 7.3.0
- Branch `omnipha`: base plus the measured realme GT 2 Pro source changes
- History note: imported shallow (no upstream commit history), developed forward from here

## Devices

The table lists every device tree in this tree, using the real `model` property of each source file. A device tree does not by itself prove working hardware support. "Device tree present" means Omnipha has not tested that device; only the realme GT 2 Pro has been measured so far.

| Device tree | Model | DT present | Measured |
|---|---|---|---|
| (none yet — first bring-up in progress) | | | |

SoC facts (measured on the realme GT 2 Pro via adb, 2026-12-05):

- `ro.soc.model = SM8450`
- `ro.board.platform = taro`
- `ro.product.board = taro`
- Bootloader: unlocked (`ro.boot.flash.locked = 0`, `verifiedbootstate = orange`, `vbmeta.device_state = unlocked`)
- Running OS at import time: ColorOS/realme UI `RMX3300_11_A.25` (Android 12), slot `_a`

## Status

No device status document yet; first boot attempt pending. This section and `Documentation/<device>/STATUS.md` will be filled with measured results only (model, kernel version, commit, date) — never untested claims.

## Related

- Device file (Geräteakte): `phone-second-life` repository, `devices/mb009/`
- Sister trees: [linux-qualcomm-sm8250](https://github.com/omnipha/linux-qualcomm-sm8250) (SM8250/taro predecessor platform work), [linux-google-gs101](https://github.com/omnipha/linux-google-gs101) (Pixel 6 Pro)

## Contributing

- Follow the organization-wide [CONTRIBUTING](https://github.com/omnipha/.github/blob/main/CONTRIBUTING.md).
- Sign commits (`git commit -s`), English commit messages.
- Never commit or log secrets.

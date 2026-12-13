<div align="center">

# 🐧 Linux for Snapdragon 8 Gen 1 (SM8450)

**Mainline Linux on Qualcomm SM8450. Developed on the phone, for the phone.**

![Kernel](https://img.shields.io/badge/Linux-7.3-FCC624?logo=linux&logoColor=black)
![SoC](https://img.shields.io/badge/SoC-Snapdragon%208%20Gen%201-3253DC?logo=qualcomm&logoColor=white)
![Arch](https://img.shields.io/badge/arch-arm64-0091BD?logo=arm&logoColor=white)
![Status](https://img.shields.io/badge/status-experimental-orange)
![Dev](https://img.shields.io/badge/developed%20on-the%20phone-brightgreen)

[📱 Devices](#-devices) · [🧭 What this is](#-what-this-is) · [🤖 On the phone](#-developed-on-the-phone) · [🚀 Try it](#-try-it) · [🤝 Join in](#-join-in)

</div>

---

## 🧭 What this is

A kernel tree that boots real Linux on Snapdragon 8 Gen 1 phones: **Linux 7.3 with SM8450 device support**, one device tree per phone. Upstream Linux already carries the SM8450 platform and a few boards (HDK, QRD, Galaxy S22 5G, Sony Xperia 1 IV and 5 IV). The realme GT 2 Pro is not upstream; this tree adds it and the drivers it needs.

The kernel does not lock you into an operating system. **We run Debian on the phones**, with our own interface: [deck](https://github.com/omnipha/deck) (shell), [keel](https://github.com/omnipha/keel) (Wayland compositor) and [rudder](https://github.com/omnipha/rudder) (on-screen keyboard). That is our choice, not a requirement. Boot whatever you like on top of this kernel.

- 🧬 **One kernel per SoC.** SM8450 code lives once in the shared tree. Each phone adds its own device tree and wiring, so most work carries over.
- 🔬 **Honest status.** Every result names the phone, the kernel build and the evidence. Nothing is claimed that was not measured.
- 📦 **Source, not an installer.** You get a buildable kernel and the notes to run it. There is no one-click image yet.

The base is vanilla Linux `v7.3` from kernel.org, imported without upstream history and developed forward from here.

## 📱 Devices

| | Device | Model | SoC | Codename | Status |
|---|---|---|---|---|---|
| 🟢 | **realme GT 2 Pro** | RMX3300 / RMX3301 | Snapdragon 8 Gen 1 | `RE547F` | [GT 2 Pro status](Documentation/realme-gt2pro/STATUS.md) |
| 🟡 | Samsung Galaxy S22 5G | SM-S901E | Snapdragon 8 Gen 1 | `r0q` | Upstream device tree; not measured by Omnipha |
| 🟡 | Sony Xperia 1 IV | XQ-CT54 / XQ-CT72 | Snapdragon 8 Gen 1 | `nagara-pdx223` | Upstream device tree; not measured by Omnipha |
| 🟡 | Sony Xperia 5 IV | XQ-CQ54 / XQ-CQ72 | Snapdragon 8 Gen 1 | `nagara-pdx224` | Upstream device tree; not measured by Omnipha |

Another phone on the same SoC mostly needs a device tree, not a new kernel. Own an SM8450 phone? [Open an issue](https://github.com/omnipha/linux-qualcomm-sm8450/issues) and help us test.

## 🤖 Developed on the phone

This tree is **developed directly on the phones**. The GT 2 Pro runs Debian from its UFS, builds its own kernel and flashes it to its own boot slot. The phone is dev machine, test bench and target at once. Humans and agents work on it together.

- 🔁 Edit, build, flash, measure, all against the real device
- 🛟 A broken boot returns to fastboot, where the phone can be reflashed
- 📝 Findings go into issues and the status page as they happen
- ♻️ The phone updates its own kernel with an on-device OTA helper

## 🚀 Try it

```sh
git clone https://github.com/omnipha/linux-qualcomm-sm8450.git
cd linux-qualcomm-sm8450
./build-gt2pro.sh
```

The script builds the kernel, modules and device tree from `omnipha_sm8450_defconfig` and packs Android `boot.img` and `vendor_boot.img` plus checksums. Details and flags: [Build guide](Documentation/realme-gt2pro/BUILD.md). Kernel updates from the running phone: [OTA guide](Documentation/realme-gt2pro/ota-kernel-update.md).

> ⚠️ **Not an installer.** Flashing boot partitions can brick the phone or erase data. Unlock the bootloader only if you accept that, back up calibration and modem partitions first, and keep a way back to fastboot and stock.

## 🤝 Join in

The fastest way to help is to use the thing. Install this kernel on your phone, install a coding agent on the phone and clone this repo onto it. When something is missing, fix it right there on the device and send it back. The next person gets it for free.

- 🐛 [Open issues](https://github.com/omnipha/linux-qualcomm-sm8450/issues)
- 📋 Report results with exact model, kernel build, config and logs. Strip serials, IMEIs, MACs, IPs and credentials.
- 🔀 Contributions welcome: [organization contribution guide](https://github.com/omnipha/.github/blob/main/CONTRIBUTING.md).

## 📚 Docs

- [GT 2 Pro status](Documentation/realme-gt2pro/STATUS.md) and [full measurements](Documentation/realme-gt2pro/status-details.md)
- [Build guide](Documentation/realme-gt2pro/BUILD.md)
- [OTA kernel updates](Documentation/realme-gt2pro/ota-kernel-update.md)
- [USB gadget](Documentation/realme-gt2pro/USB-GADGET.md)
- [General Linux kernel README](README)

## 🙏 Credits and license

Built on Linux from [kernel.org](https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git) and the SM8450 platform work in upstream Linux. Sister trees: [linux-qualcomm-sm8350](https://github.com/omnipha/linux-qualcomm-sm8350) and [linux-qualcomm-sm8250](https://github.com/omnipha/linux-qualcomm-sm8250). Authorship, SPDX identifiers and license terms are retained.

Kernel licensing: [COPYING](COPYING).

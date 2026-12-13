<div align="center">

# 📱 realme GT 2 Pro · `RE547F`

![Model](https://img.shields.io/badge/model-RMX3300%20%2F%20RMX3301-FFBB00)
![SoC](https://img.shields.io/badge/SoC-Snapdragon%208%20Gen%201%20(SM8450)-325EA8)
![State](https://img.shields.io/badge/state-mostly%20working-brightgreen)
![Units](https://img.shields.io/badge/measured%20on-1%20unit-lightgrey)

[⬅ Back to overview](../../README.md) · [🔬 Full measurements](status-details.md) · [🛠️ Build](BUILD.md) · [💿 OTA updates](ota-kernel-update.md)

</div>

✅ works · 🟡 partial · ⚪ not measured · 🔴 blocked

Measured on one unit, kernel `7.3.0-g28e5916c1944` and later. Results do not transfer to other units or models.

## 🧱 Core

| | Area | State | Open |
|---|---|---|---|
| ✅ | Boot, storage | Boots from flashed boot images, UFS, OTA kernel updates | |
| ✅ | CPU frequency | 3 clusters, schedutil, load scaling | |
| 🟡 | Persistent rootfs | Debian `forky`, deck session, 0 failed units | |

## 🖥️ Display and input

| | Area | State | Open |
|---|---|---|---|
| ✅ | Display | DSI panel with backlight and HBM control | |
| ✅ | GPU | Adreno 730, GMU firmware loads cleanly | |
| ✅ | Touch, keys | Synaptics TCM, power and volume keys | |
| ✅ | Haptics | `qcom-hv-haptics` | |

## 📡 Connectivity

| | Area | State | Open |
|---|---|---|---|
| ✅ | Wi-Fi | WCN6855, deterministic MAC | |
| ✅ | Bluetooth | `hci0` up, RFCOMM, BNEP, HIDP | |
| ✅ | USB | Composite gadget, SSH over `usb0` | |
| ⚪ | Modem, GPS, NFC | Not measured | |

## 🔊 Media and sensors

| | Area | State | Open |
|---|---|---|---|
| ✅ | Audio | Headphone and mic via WCD938x, dual speakers | |
| 🟡 | Cameras | 4 sensors, EEPROMs, VCM | OIS blocked |
| ✅ | Sensors | Accel, gyro, magnetometer, light, proximity | |
| 🟡 | Fingerprint | Goodix G7 transport, TA load, capture | Enrollment, key minting |
| 🟡 | Battery, charger | VADC fallback readings | ADSP charger |
| ✅ | Flash LEDs | Amber and white | |

## 🔗 Evidence

[Full measurements](status-details.md) · [Build](BUILD.md) · [OTA updates](ota-kernel-update.md) · [USB gadget](USB-GADGET.md) · [Open issues](https://github.com/omnipha/linux-qualcomm-sm8450/issues)

Firmware comes from the device's own partitions and the Linux firmware archive. Not an installer: flashing can brick the phone or erase data.

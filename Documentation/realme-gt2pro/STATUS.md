<div align="center">

# 📱 realme GT 2 Pro · `RE547F`

![Model](https://img.shields.io/badge/model-RMX3300%20%2F%20RMX3301-FFBB00)
![SoC](https://img.shields.io/badge/SoC-Snapdragon%208%20Gen%201%20(SM8450)-325EA8)
![State](https://img.shields.io/badge/state-mostly%20working-brightgreen)
![Units](https://img.shields.io/badge/measured%20on-1%20unit-lightgrey)

[⬅ Back to overview](../../README.md) · [🛠️ Build](BUILD.md) · [💿 OTA updates](ota-kernel-update.md)

</div>

✅ works · 🟡 partial · ⚪ not measured · 🔴 blocked

Measured on one unit (`mb009`, `RMX3300`), kernel `7.3.0-g66ff82582676-dirty` (`boot_id 3322096c`, `2026-12-20`). Results do not transfer to other units or models.

## 🧱 Core

| | Area | State | Open |
|---|---|---|---|
| ✅ | Boot, storage, reboot | UFS (`sda15`), OTA (`gt2pro-kernel-update`), hostless `ttyGS0` boot/shutdown, cold mode  | |
| 🔴 | Recovery, pstore | Failed boots need fastboot; `ramoops` ECC unrecoverable (parked); runtime `/proc/sys/kernel/panic=120` bounded (`42ff3d1d`, `/proc/cmdline` `panic=600` then `120`)  | [#87](https://github.com/omnipha/linux-qualcomm-sm8450/issues/87), [#91](https://github.com/omnipha/linux-qualcomm-sm8450/issues/91), [#121](https://github.com/omnipha/linux-qualcomm-sm8450/issues/121) |
| ✅ | CPU frequency | 3 clusters (`1.79` / `2.50` / `2.84` GHz), `schedutil`, load scaling  | |
| 🟡 | Persistent rootfs | Debian `forky`, `deck`/`keel`/`rudder`, `ui`/`modem`/`gps-debs` (`22`/`8`/`8`, `38`/`38` verified, temp-root `dpkg -V` clean, `0` failed units, `boot_id 3322096c`, `2026-12-20`, `#119` closed); clean `ROOTFS_IMG` (`out/dist/debian-rootfs-ui-arm64.img`, `3,221,225,472` B, `2.9G` / `1.1G` used, `sha256 42ac9374...`, `2026-12-20`, `#116`) from `mmdebstrap` `forky` base (`313` pkgs, `libupower-glib3 1.91.5-1+b1` pinned): `/opt/{ui,modem,gps,camera,ssc}-debs` verified, `gt2pro-early-setup`/`gt2pro-rootfs-sync` match HEAD, `dpkg -V` clean (`78` pkgs), first-boot chroot install & idempotent re-run OK (`out/wifi-debs` & `out/audio-debs` absent); full `modules` rebuild (`7.3.0-g66ff82582676-dirty`, Ubuntu clang 21.1.8, `PAHOLE=0`, `703` `.ko`, `modules.tar.gz` `6,877,472` B `sha256 94113d34...`, `SHA256SUMS` OK) installed in image: `/lib/modules` `0755`, `depmod -e -F System.map` `rc=0` (`0` warnings), `703/703` `vermagic` OK, `12/12` key `.ko` + `phy-qcom-snps-femto-v2` built-in, `703/703` list & `modules.dep` match live (`701/703` sha256 identical; `qcom_battmgr`/`typec_ucsi` live built w/ Debian clang); live `/opt/{ui,modem,gps}-debs` absent & fresh-image cold-boot unmeasured | |
| ✅ | Build, containers | On-device LLVM 21 aligned (`PAHOLE=0`); Docker/OCI netfilter & cgroup modules  | |

## 🖥️ Display and input

| | Area | State | Open |
|---|---|---|---|
| ✅ | Display | `DSI-1` `1080x2412@120`, backlight (`0..4095`), HBM, `gt2pro-screenshot`, auto-rotate  | |
| 🟡 | DisplayPort (USB-C) | Stage 2 `vendor_boot_a` (`boot_id 3322096c`, `2026-12-20`, `7.3.0-g66ff82582676-dirty`): `88e8000.phy-ml`, `fsa4480` (`8-0042`), `pmic_glink.altmode.0`, `aux_hpd_bridge`, `aux_bridge` & `ae90000.displayport-controller` bound; `card1-DP-1` exposed (`disconnected`), bridge chain & `disp_cc_mdss_dptx0_*` clocks wired; `9 V` PD charging intact (`8.88–8.93 V`, `2.00 A` ICL); DP monitor attach, altmode SVID, EDID/modes, picture, cold-boot & `#114` unplug storage open | [#132](https://github.com/omnipha/linux-qualcomm-sm8450/issues/132) |
| ✅ | GPU | Adreno 730, GMU `v4.0.5`; HFI/OOB timeouts recover cleanly (`e50415c00`, 20-min stress); cross-ring idle hangcheck fixed (`d17cbaba3`, `7.3.0-gfa17a4a5175f-dirty` `2026-12-16`, `test_race2` & 60-min `DSI-1 dpms=On` `0` lockups)  | |
| ✅ | Touch, keys | Synaptics TCM (`event3`), `pmic_pwrkey`, `pmic_resin`, `gpio-keys`  | |
| ✅ | Haptics | `qcom-hv-haptics` (`event5`)  | |

## 📡 Connectivity

| | Area | State | Open |
|---|---|---|---|
| ✅ | Wi-Fi | WCN6855 (`wlp1s0`), deterministic MAC, `regulatory.db` clean, `rfkill` + `deck` toggle  | |
| ✅ | Bluetooth controller | `hci0` `UP RUNNING` (`HCI 5.3`, `bluetooth.service` `active`), ordered init (`0` boot errors, `missing options:` empty), LE active scan (`8` devices, `a33e29d63`), RFCOMM/BNEP/HIDP, `deck` toggle  | |
| ⚪ | Bluetooth audio / HID | Pairing, A2DP/headset audio, HID input: not measured  | [#112](https://github.com/omnipha/linux-qualcomm-sm8450/issues/112) |
| ✅ | USB device mode | Composite gadget (`usb0` SSH, `ttyGS0`), non-blocking detached writes  | |
| 🟡 | USB host mode | Cold-boot `boot_a` (`7.3.0-g59937f0c8529-dirty`, `8f0f32b4`, `2026-12-17`): UCSI + `qcom_battmgr` (`prop 14/15/21`, `5.50 V` OTG boost when `[source]`, `ecb45d295`) + `phy-qcom-snps-femto-v2` (`set_mode` UTMI-override release) + `dwc3` (`phy_set_mode` pre-`dwc3_host_init`) enumerate `05e3:0756` HS (`480 Mbps`, `7.05s`) & `sdh` (`119.4 GiB`); `4/4` `host -> device -> host` `usb_role` cycles (`CFG0=0x0`, `source [sink]` PD splitter `4.72–4.80 V`) re-enumerate `1-1`/`sdh` (`1.88–1.92s`, `0` `-71` errors), `sdh2`/`sdh4` reads & `device` (`usb0` `172.16.42.1/24`, SSH, `ttyGS0`) verified; `boot_id 3322096c` (`7.3.0-g66ff82582676-dirty`, `2026-12-20`): `CONFIG_USB_STORAGE=y`, `CONFIG_USB_UAS=m`, `CONFIG_ISO9660_FS=m`, `CONFIG_JOLIET=y` active (`isofs.ko`/`uas.ko` in `modules.dep`), read-only probe sees only charge-only PD partner (`pd1` rev `3.0`, `usb_communication_capable=0`, `dual_role_data=0`, `9 V` charging intact) & internal `sda`–`sdf` (no removable storage attached); ISO9660/UAS reads, physical unplug, USB mouse, SuperSpeed & external `usb0` peer open | [#114](https://github.com/omnipha/linux-qualcomm-sm8450/issues/114) |
| 🟡 | NFC | NXP SN100T (`nfc0`), NCI reset/Netlink work; tag poll & NDEF read unmeasured | [#113](https://github.com/omnipha/linux-qualcomm-sm8450/issues/113) |
| 🟡 | Modem | MPSS, `rmtfs -r`, QMI/AT, `IPA v5.1` (`rmnet_ipa0`), `rmnet` mux & `modules.tar.gz` (`rmnet.ko`/`depmod`) verified; QMI UIM (`7.3.0-gfa17a4a5175f-dirty`): no SIM detected (`Slot 1/2` `no-atr-received (3)`, `absent`, `0` apps, no ICCID; HW/DT cause unproven); SIM, data & voice/SMS open | [#106](https://github.com/omnipha/linux-qualcomm-sm8450/issues/106) |
| 🟡 | GPS | QMI Location ([`gt2pro-gnss`](gt2pro-gnss)), NMEA, `gpsd` PTY, XTRA3 & indoor SV tracking work; outdoor fix unmeasured | [#106](https://github.com/omnipha/linux-qualcomm-sm8450/issues/106) |

## 🔊 Media and sensors

| | Area | State | Open |
|---|---|---|---|
| ✅ | Audio | ADSP/CDSP FastRPC, `WCD938x` + dual `tfa9874` stereo speakers, PipeWire/UCM2, `snd_pcm_drain()` fixed  | |
| 🟡 | Camera, rear main (`imx766`) | `megapixels` `4096x3072` DNG/JPEG, `ak7377` AF, flash/torch work; live `+sm8450.7` (`dfcb4d15`, `2026-12-17`) `mean 0.428`, `std 0.279`, `S 0.043`, `C* 1.93`, `1/30`, `ISO 3125`; cold-boot `3322096c` (`2026-12-20`, `0 lx` room, `torch=128`) `mean 0.438`, `std 0.290`, `S 0.155`, `C* 5.40`, `1/30`, `ISO 25594`, `BlackLevel=64`, `dng_validate rc=0` (near-black gone); `.dcp`, pipeline LSC/GainMap & owner check open | [#107](https://github.com/omnipha/linux-qualcomm-sm8450/issues/107), [#115](https://github.com/omnipha/linux-qualcomm-sm8450/issues/115), [#124](https://github.com/omnipha/linux-qualcomm-sm8450/issues/124) |
| 🟡 | Camera, ultrawide (`s5kjn1`) | `megapixels` `4080x3072` DNG/JPEG works; live `+sm8450.7` (`dfcb4d15`, `2026-12-17`) `mean 0.484`, `std 0.249`, `S 0.058`, `C* 3.13`, `1/34`, `ISO 2200`; cold-boot `3322096c` (`2026-12-20`, `0 lx` room, `torch=128`) `mean 0.338`, `std 0.299`, `S 0.185`, `C* 4.03`, `1/30`, `ISO 6400`, `GRBG`, `BlackLevel=64`, `dng_validate rc=0` (near-black gone); `.dcp`, pipeline LSC/GainMap & owner check open | [#107](https://github.com/omnipha/linux-qualcomm-sm8450/issues/107), [#115](https://github.com/omnipha/linux-qualcomm-sm8450/issues/115), [#124](https://github.com/omnipha/linux-qualcomm-sm8450/issues/124) |
| 🟡 | Camera, front (`imx615`) | `megapixels` `6560x4928` DNG/JPEG (`3280x2464` preview) works; live `+sm8450.7` (`dfcb4d15`, `2026-12-17`) `mean 0.574`, `std 0.246`, `S 0.166`, `C* 8.58`, `1/36`, `ISO 6400`; cold-boot `3322096c` (`2026-12-20`, `0 lx` room, `DSI-1=4095`) `mean 0.567`, `std 0.272`, `S 0.432`, `C* 19.92`, `1/9`, `ISO 36839`, `BlackLevel=64`, `dng_validate rc=0` (near-black gone); lacks DNG `GainMap` (`libraw25` ignores opcodes); door inset 5x5 raw `R/G -2.8%..-11.9%`, `B/G -2.6%..+7.6%` (`a* -5.7..+4.5` blotches across illuminants); flat-field LSC, `.dcp` & owner check open | [#107](https://github.com/omnipha/linux-qualcomm-sm8450/issues/107), [#115](https://github.com/omnipha/linux-qualcomm-sm8450/issues/115), [#124](https://github.com/omnipha/linux-qualcomm-sm8450/issues/124) |
| 🟡 | Camera, macro (`gc02m1`) | `1600x1200` `RGGB` (`SRGGB10_1X10`, `galaxycore,gc02m1`, `gt2pro_gc02m1` overlay `a33e29d63`) DNG/JPEG, fixed-focus (no actuator); live `+sm8450.7` (`dfcb4d15`, `2026-12-17`) `mean 0.394`, `std 0.282`, `S 0.052`, `C* 2.42`, `1/38`, `ISO 125`; cold-boot `3322096c` (`2026-12-20`, `0 lx` room, `torch=128`) `mean 0.574`, `std 0.235`, `S 0.160`, `C* 7.49`, `1/31`, `ISO 1200`, `CFAPattern2=0 1 1 2`, `BlackLevel=64`, `dng_validate rc=0` (near-black gone); fixed-focus distance/range (needs target), `.dcp`, pipeline LSC/GainMap & owner check open | [#107](https://github.com/omnipha/linux-qualcomm-sm8450/issues/107), [#115](https://github.com/omnipha/linux-qualcomm-sm8450/issues/115), [#124](https://github.com/omnipha/linux-qualcomm-sm8450/issues/124) |
| 🟡 | Camera userspace packaging | [Patched `.deb`s](camera-upstream-gaps.md) (`megapixels 2.1.0-1+sm8450.7`, `libmegapixels1 0.2.3-1+sm8450.4`, `libdng1 0.2.2-1+sm8450.3`) staged (`/opt/camera-debs`), live-deployed (`dfcb4d15`, `dpkg -V` clean, idempotent `SKIP`, 4-camera capture verified); clean `ROOTFS_IMG` verified (`2026-12-20`, `31/31`, `dpkg -V` clean, first-boot chroot install & `LD_PRELOAD=<unset>`); cold-boot check (`+sm8450.7`), fresh-image cold-boot & upstream open | [#116](https://github.com/omnipha/linux-qualcomm-sm8450/issues/116), [#124](https://github.com/omnipha/linux-qualcomm-sm8450/issues/124) |
| 🟡 | Camera stabilization | `BU63169` OIS blocked; [gyro EIS prototype](eis-route2-prototype.md) stationary verified, hand-moved video unmeasured | [#53](https://github.com/omnipha/linux-qualcomm-sm8450/issues/53), [#109](https://github.com/omnipha/linux-qualcomm-sm8450/issues/109) |
| ✅ | Accelerometer, orientation | SLPI accel stream, axis correction, auto-rotate verified (#102, #104)  | |
| ✅ | Gyroscope | BMI26X stream `25.09 Hz`, frame clock lock measured (#109)  | |
| 🟡 | Compass | Stationary upright SLPI `ak0991x` (`boot_id 3322096c`, `2026-12-20`): same pose (`0.22°` accel delta), `X=-134.23..-130.79`, `Y=-134.37..-130.22`, `Z=-46.56..-43.35 μT` (`|B|=192.8 μT`), settled heading `218.7°` (`ssccli`) / `218.1–218.2°` (`monitor-sensor`, `-13.8..-14.9°` vs Dec 15 `232.4–233.1°`, `0` fallback warnings); left/right/upside-down & cardinal poses unmeasured | [#118](https://github.com/omnipha/linux-qualcomm-sm8450/issues/118) |
| ✅ | Light, proximity | Front ALS/proximity + rear `cct_rear`/`tcs3408` streams measured  | |
| 🟡 | Sensor userspace packaging | [Patched `.deb`s](sensors-upstream-gaps.md) (`+sm8450.6`/`+sm8450.2`) & `gt2pro-early-setup` cold-boot retirement verified (`42ff3d1d`, backup `/var/backups/gt2pro-sensor-migration/20261215T211126Z-404`, `0` journal/registry/failed-unit errors, `monitor-sensor` + `deck` transform `0`); clean `ROOTFS_IMG` verified (`2026-12-20`, `15/15`, `dpkg -V` clean, first-boot chroot install retires `gt2pro-sensor-proxy-fix` + drop-ins w/ backup); fresh-image cold-boot & upstream open | [#73](https://github.com/omnipha/linux-qualcomm-sm8450/issues/73) |
| 🟡 | Fingerprint | Goodix G7 transport, TEE TA identify/capture/HBM, `GK22` read-only; enrollment/HAT blocked at `0x21001`  | [#26](https://github.com/omnipha/linux-qualcomm-sm8450/issues/26), [#54](https://github.com/omnipha/linux-qualcomm-sm8450/issues/54), [#55](https://github.com/omnipha/linux-qualcomm-sm8450/issues/55), [#56](https://github.com/omnipha/linux-qualcomm-sm8450/issues/56), [#57](https://github.com/omnipha/linux-qualcomm-sm8450/issues/57), [#58](https://github.com/omnipha/linux-qualcomm-sm8450/issues/58) |
| 🟡 | Battery, charger | ADSP `qcom-battmgr` (`capacity`, `status`, `current_now`, `charge_full`, `temp`), `upower`, `deck` bar; direct PD (#131): `6` PDOs, `8.88–9.08 V` / `2.00 A` ICL (`5 min`); hub PD passthrough (`05e3:0610`, `0fa1bf967`, `qcom_battmgr.ko` `4bcc232c`, `typec_ucsi.ko` `40cddf40`, `7.3.0-g66ff82582676-dirty`): live reload (`boot_id a63c235b`, `2026-12-19`) `8.375–8.557 V` / `2.00 A` ICL / `+1433..+885 mA` (`5 min`, `11/11`); cold boot (`boot_id 921a40c8`, `2026-12-19 23:40:54Z`, no manual write/reload) `pd` fallback `6.59 s`, `9V` confirmed `7.37 s` (`8.723 V`, `2.00 A` ICL) and after replug `+719 s` (`8.816 V`); live `00:08Z` `data=host [device]`, `pwr=source [sink]`, `ucsi 9.00 V/3.00 A`, `q_usb 8.90 V/0.43 A/icl=2.00 A`, `bat 100%/4.344 V`; direct charger `8.83–8.93 V` / `2 A` ICL (#133 closed 2026-12-20); hub USB storage (#114) open; `6 h` CV float on direct PD (`361` samples, `100%`, `4.344–4.345 V`, `11 -> 0 mA`, `charge_full` `1959 -> 1954 mAh`), `status=Full` not reached, `upower`/`deck` bar `100%` (`grim -o DSI-1` after wake); `100 -> 79%` unplug-free discharge (`2026-12-20`, `49` samples, `2880 s`, `USB_INPUT_CURR_LIMIT=0` suspend cleared by `prop 26=0`): `1916 -> 1513 mAh`, `v_now 4.288 -> 4.081 V` (`9.18 mV/%`), `ocv` lagged `v_now` (`15–30 s`), `cap=ceil(100*cc/cf)` (`max err 0.93%`), `charge_full` `1917 -> 1916 mAh`, `89–93%` matches 13 Dec after `I*R` (`167–213 mΩ` step); `84 -> 10%` discharge (`2026-12-20`, `160` samples, `9514 s`, `avg 536 mA`): `1607 -> 191 mAh`, `v_now 4.178 -> 3.639 V` (`11%` rested, `10%` `3.589 V` mid-load), `cap=ceil(100*cc/cf)` (`0/160` mismatch, `max err 0.99%`), `charge_full` `1916 mAh` constant (resumed to `14%`), `R_eff(13%)=127–130 mΩ`, `R_eff(11%)=121.5 mΩ`, 13 Dec `45%/47%` (`3.848 V` at `cur[0]`, `3.896 V` `+358 mA`, `3.913 V` `+359 mA`) match within `-5..+7 mV` at `142–162 mΩ`, 18 Dec `13%/3.804 V` (`+324 mA`) is `+76 mV` (`+16 pp` at `127 mΩ`, post-deep-discharge `0%` anchor/polarization); no `qcom_battmgr` fault (#128 closed 2026-12-20) | [#133](https://github.com/omnipha/linux-qualcomm-sm8450/issues/133) |
| ✅ | Flash LEDs | `amber:flash` & `white:flash`: torch, `1.28 s` strobe, dual simultaneous mode & udev permissions work | |

## 🔗 Evidence

[Build](BUILD.md) · [OTA updates](ota-kernel-update.md) · [USB gadget](USB-GADGET.md) · [Open issues](https://github.com/omnipha/linux-qualcomm-sm8450/issues)

Firmware comes from the device's own partitions and the Linux firmware archive. Not an installer: flashing can brick the phone or erase data.

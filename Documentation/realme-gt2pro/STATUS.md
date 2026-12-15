<div align="center">

# 📱 realme GT 2 Pro · `RE547F`

![Model](https://img.shields.io/badge/model-RMX3300%20%2F%20RMX3301-FFBB00)
![SoC](https://img.shields.io/badge/SoC-Snapdragon%208%20Gen%201%20(SM8450)-325EA8)
![State](https://img.shields.io/badge/state-mostly%20working-brightgreen)
![Units](https://img.shields.io/badge/measured%20on-1%20unit-lightgrey)

[⬅ Back to overview](../../README.md) · [🛠️ Build](BUILD.md) · [💿 OTA updates](ota-kernel-update.md)

</div>

✅ works · 🟡 partial · ⚪ not measured · 🔴 blocked

Measured on one unit (`mb009`, `RMX3300`), running kernel `7.3.0-g459a098911d5` (`459a09891`, `2026-12-15`; prior subsystem rows `4613f3d62` / `152c42579` / `4cf136cc8` / `14b7691b7` / `758bbfec1`). Results do not transfer to other units or models.

## 🧱 Core

| | Area | State | Open |
|---|---|---|---|
| ✅ | Boot, storage, reboot | UFS (`sda15`), OTA (`gt2pro-kernel-update`), hostless `ttyGS0` boot/shutdown, cold mode  | |
| 🔴 | Recovery, pstore | Failed boots need fastboot; `ramoops` ECC unrecoverable (parked)  | [#87](https://github.com/omnipha/linux-qualcomm-sm8450/issues/87), [#91](https://github.com/omnipha/linux-qualcomm-sm8450/issues/91) |
| ✅ | CPU frequency | 3 clusters (`1.79` / `2.50` / `2.84` GHz), `schedutil`, load scaling  | |
| 🟡 | Persistent rootfs | Debian `forky`, `deck`/`keel`/`rudder`, 0 failed units; `ui-debs` (`22`), `modem-debs` (`8`), `gps-debs` (`8`) verified via [`gt2pro-deb-bundle`](gt2pro-deb-bundle) in isolated `chroot` (`6/6` tests); clean `ROOTFS_IMG` & cold-boot acceptance open | [#119](https://github.com/omnipha/linux-qualcomm-sm8450/issues/119) |
| ✅ | Build, containers | On-device LLVM 21 aligned (`PAHOLE=0`); Docker/OCI netfilter & cgroup modules  | |

## 🖥️ Display and input

| | Area | State | Open |
|---|---|---|---|
| ✅ | Display | `DSI-1` `1080x2412@120`, backlight (`0..4095`), HBM, `gt2pro-screenshot`, auto-rotate  | |
| ✅ | GPU | Adreno 730, GMU `v4.0.5`; HFI/OOB timeouts recover cleanly (`e50415c00`, 20-min stress)  | |
| ✅ | Touch, keys | Synaptics TCM (`event3`), `pmic_pwrkey`, `pmic_resin`, `gpio-keys`  | |
| ✅ | Haptics | `qcom-hv-haptics` (`event5`)  | |

## 📡 Connectivity

| | Area | State | Open |
|---|---|---|---|
| ✅ | Wi-Fi | WCN6855 (`wlp1s0`), deterministic MAC, `regulatory.db` clean, `rfkill` + `deck` toggle  | |
| 🟡 | Bluetooth controller | `hci0` `UP RUNNING` (`HCI 5.3`), ordered init (`0` boot errors), RFCOMM/BNEP/HIDP, `deck` toggle  | |
| ⚪ | Bluetooth audio / HID | Pairing, A2DP/headset audio, HID input: not measured  | [#112](https://github.com/omnipha/linux-qualcomm-sm8450/issues/112) |
| ✅ | USB device mode | Composite gadget (`usb0` SSH, `ttyGS0`), non-blocking detached writes  | |
| 🟡 | USB host mode | Cold-booted `boot_a` `gt2pro_usb_drd` DT overlay fixup (`7.3.0-g4613f3d62dad`, `vendor_boot_a` unchanged) & reversible `device` <-> `host` <-> `device` role switch verified (`/sys/class/usb_role/a600000.usb-ml-role-switch`, `/sys/class/typec/port0`, `GCTL=0x00101000` `xhci-hcd` `usb1`/`usb2` -> `GCTL=0x00102000` `gt2pro` rebound, `usb0` `172.16.42.1:22` & `ttyGS0` intact; `2026-12-15`); UCSI partner-triggered switching, 5V VBUS sourcing, USB mouse input, USB storage mount/read, and external-host `usb0` SSH unmeasured | [#114](https://github.com/omnipha/linux-qualcomm-sm8450/issues/114) |
| 🟡 | NFC | NXP SN100T (`6-0028`), `/sys/class/nfc/nfc0` active, NCI reset/Netlink verified; tag poll/NDEF read not measured  | [#113](https://github.com/omnipha/linux-qualcomm-sm8450/issues/113) |
| 🟡 | Modem | MPSS + `rmtfs` (`-r`) + `tqftpserv` (`modem_pr/` staged: `380` files, `50,035,583` B) up on first cold boot (`0` `qrtr` handshake errors, `0` `dog_hal_common.c` crashes, `49` QMI QRTR services; `152c42579`); `rpmsg_wwan_ctrl` binds `DATA1`/`DATA4` -> `/dev/wwan0at0`/`wwan0at1` (`AT`/`ATI` OK on blocking write, `O_NONBLOCK` `EBUSY`); DMS `online` succeeds (`RC=0`, `AT+CFUN: 1`), GSM/WCDMA/LTE/NR5G bands populated, NAS camps GSM `limited` (`PLMN 262-03`, `ARFCN 978`, `-72 dBm`); UIM `absent`/`no-atr-received` (`atr={}`); `IPA v5.1` (`ipa_fws.*` staged read-only from `modem_a`) cold-booted via `boot_a` `gt2pro_ipa` DT overlay (`7.3.0-g459a098911d5`, `vendor_boot_a` unchanged, `2026-12-15`): `1700000.interconnect` (`qcom,sm8450-aggre2-noc`) + `3f40000.ipa` (`5.1`, `MAPv5`, tx/rx `2`/`23`) probed (`0` errors), `remoteproc3` `running`, `rmnet_ipa0` reversible `UP`/`DOWN` (`ipa`/`gsi`/`ipa-clock-query` IRQs `1`/`51`/`0`) & `remoteproc3` `stop`->`start` re-registration (`svc=49` `2`/`1`), `usb0`/`ttyGS0`/`a600000.usb-ml` (`dwc3-qcom`, `gt2pro_usb_drd` intact), `rmtfs -r`, `0` failed units, `deck` active; `CONFIG_RMNET=m` (`CONFIG_ETHERNET=y`, `CONFIG_NET_VENDOR_QUALCOMM=y`) enabled in `omnipha_sm8450_defconfig` (`modules.tar.gz` verified) & ABI-matched `rmnet.ko` (`intree: Y`, `7.3.0-g459a098911d5`, `rtnl-link-rmnet`) loaded on `mb009` (`2026-12-15`): `modprobe rmnet` (`rc=0`, taint `4`), temporary QMAP mux `rmnet_data0@rmnet_ipa0` (`mux_id 1`, `mtu 1496`) create/inspect/del (`rc=0`), `modprobe -r` + RTNL auto-load verified, `rmnet_ipa0` restored; physical SIM, QMAP traffic, cellular data, and voice/SMS open  | [#106](https://github.com/omnipha/linux-qualcomm-sm8450/issues/106) |
| 🟡 | GPS | QMI Location (`svc=16`) session, 1 Hz NMEA (`$GP*`/`$GN*`/`$GL*`), `gpsd` (`3.28-3`) PTY consumption (`TPV`/`SKY`), `0x00A7` XTRA3 injection (`2026-12-14T08:00:00Z`, `168 h`), and indoor 4-constellation SV search/tracking (`GPS:23` `24.7–28.1 dB-Hz`, `47–53` SVs in view; indoor no-fix; `0` `/dev/gnss*`) verified via [`gt2pro-gnss`](gt2pro-gnss) (`152c42579`): clearing `SetEngineLock` `TLV 0x12` (`clientsConfig=0`) + `RegisterEvents` `TLV 0x11` (`AFW=1`) + `DMS online` + `InjectUtcTime` unblocks `0x0021`/`0x0022`; outdoor fix unmeasured  | [#106](https://github.com/omnipha/linux-qualcomm-sm8450/issues/106) |

## 🔊 Media and sensors

| | Area | State | Open |
|---|---|---|---|
| ✅ | Audio | ADSP/CDSP FastRPC, `WCD938x` + dual `tfa9874` stereo speakers, PipeWire/UCM2, `snd_pcm_drain()` fixed  | |
| 🟡 | Camera, rear main (`imx766`) | Installed `megapixels` app cycle verified (`7.3.0-g459a098911d5`, `2026-12-15`: `4096x3072` DNG + `3072x4096` JPEG + `grim`, `rc=0`), `ak7377` AF `0..4095` (#108), dual (`2x` `white:flash`+`amber:flash`) & `1x` strobe with `libmegapixels_flash_off` reset (`0` faults), torch (`brightness=255`, restored post-strobe), `.dcp` lookup fixed; real `.dcp` (#115) & owner check (#107) open | [#107](https://github.com/omnipha/linux-qualcomm-sm8450/issues/107), [#115](https://github.com/omnipha/linux-qualcomm-sm8450/issues/115) |
| 🟡 | Camera, ultrawide (`s5kjn1`) | Installed `megapixels` app switch + capture verified (`7.3.0-g459a098911d5`, `2026-12-15`: `4080x3072` DNG + `3072x4080` JPEG + `grim`, `rc=0`); `.dcp` lookup fixed, real color `.dcp` (#115) & owner check (#107) open | [#107](https://github.com/omnipha/linux-qualcomm-sm8450/issues/107), [#115](https://github.com/omnipha/linux-qualcomm-sm8450/issues/115) |
| 🟡 | Camera, front (`imx615`) | Installed `megapixels` app switch + capture verified (`7.3.0-g459a098911d5`, `2026-12-15`: `3280x2464` preview + `6560x4928` DNG + `4928x6560` JPEG + `grim`, `rc=0`; `1920x1080` `pRAA` raw stream verified); `.dcp` lookup fixed, real color `.dcp` (#115) & owner check (#107) open | [#107](https://github.com/omnipha/linux-qualcomm-sm8450/issues/107), [#115](https://github.com/omnipha/linux-qualcomm-sm8450/issues/115) |
| 🟡 | Camera, macro (`gc02m1`) | Installed `megapixels` app switch + capture verified (`7.3.0-g459a098911d5`, `2026-12-15`: `1600x1200` `Y10P` `Linear Raw` DNG + `1200x1600` Gray JPEG + `grim`, `rc=0`); stock metadata Bayer `RGGB`, physical CFA & owner check open (#107) | [#107](https://github.com/omnipha/linux-qualcomm-sm8450/issues/107) |
| 🟡 | Camera userspace packaging | 5 `LD_PRELOAD` fixes (`mono-fix` `1600x1200` `Y10P` `Linear Raw` `dng_validate` `rc=0`, `2026-12-15`); [upstream patch series](camera-upstream-gaps.md), isolated `.dsc` & local `.deb`s (`libdng` `0.2.2-1+sm8450.2`, `libmegapixels` `0.2.3-1+sm8450.1`, `megapixels` `2.1.0-1+sm8450.3`; `dpkg-buildpackage` `rc=0`, not installed); isolated runtime (`LD_PRELOAD` unset): 4 sensors + `torch` + `1x`/`2x` strobe (`0` faults) + `app.quit` (`rc=0`), `dumpdng` `rc=0`, `dng_validate` `4/4` sensors `rc=0` (`gc02m1` `0` warnings; `imx766`/`s5kjn1`/`imx615` uncalibrated CFA `rc=0` vs `rc=106` on `+sm8450.1`; `#117` `CalibrationIlluminant1/2` & corrupt-`.dcp`/`tone_curve` fixes verified across non-device & synthetic `.dcp` runs with `dng_validate` `rc=0`, `0` invalid-pair warnings, `0` leaks, plus live `grim`/GLES2 FBO preview `sRGB_to_XYZD65` fallback & `inv_gamma=1.0` verified on valid->corrupt `.dcp` switch), upstream/distro integration open (#116)  | [#116](https://github.com/omnipha/linux-qualcomm-sm8450/issues/116) |
| 🟡 | Camera stabilization | `BU63169` firmware/API blocked (#53); Route 2 gyro EIS stationary `off`/`on` comparison & predicted warp verified ([prototype](eis-route2-prototype.md)), hand-moved video unmeasured (#109)  | [#53](https://github.com/omnipha/linux-qualcomm-sm8450/issues/53), [#109](https://github.com/omnipha/linux-qualcomm-sm8450/issues/109) |
| ✅ | Accelerometer, orientation | SLPI accel stream, axis correction, auto-rotate verified (#102, #104)  | |
| ✅ | Gyroscope | BMI26X stream `25.09 Hz`, frame clock lock measured (#109)  | |
| 🟡 | Compass | Stationary upright SLPI `ak0991x` (`X=-134.57..-132.14`, `Y=-126.22..-123.81`, `Z=-51.60..-47.13 μT`) & settled heading `232.4–233.1°` (`ssccli` / `monitor-sensor`, `0` fallback warnings); left/right/upside-down & cardinal poses unmeasured | [#118](https://github.com/omnipha/linux-qualcomm-sm8450/issues/118) |
| ✅ | Light, proximity | Front ALS/proximity + rear `cct_rear`/`tcs3408` streams measured  | |
| 🟡 | Sensor userspace packaging | Local `hexagonrpcd` / `iio-sensor-proxy` overrides active; isolated `iio-sensor-proxy` `3.9-1+sm8450.1` `.dsc`/`.deb` (`23/23` `integration-test.py`, `udevadm test`, SSC `PropertiesChanged` verified) & isolated `hexagonrpc` `0.4.0-2+sm8450.3` `.dsc`/`.deb` (`sm8450` SDSP wrapper, `..` `sns_reg_version` parent + `strerror(-fd)`, scoped writable `sensors/registry/` `temp.json` open/write/flush/readback + `fwrite`/`mkdir`/`frename` `[33]`/`fremove` `[24]` + `>30` extended dispatch + non-fatal `AEE_EUNSUPPORTED` + `O_NOFOLLOW`/`AT_SYMLINK_NOFOLLOW`/traversal/outside-root confinement + `hexagonrpcd.service` `ReadWritePaths=` draft, `3/3` `meson test`, `repro_sm8450_3` verified; not installed); live `hexagonrpcd` (`0.4.0-2`, `3,420` boot / `20` wake `temp.json` retries, `ProtectSystem=strict`) and cold-boot acceptance open (#73)  | [#73](https://github.com/omnipha/linux-qualcomm-sm8450/issues/73) |
| 🟡 | Fingerprint | Goodix G7 transport, TEE TA identify/capture/HBM, `GK22` read-only; enrollment/HAT blocked at `0x21001`  | [#26](https://github.com/omnipha/linux-qualcomm-sm8450/issues/26), [#54](https://github.com/omnipha/linux-qualcomm-sm8450/issues/54), [#55](https://github.com/omnipha/linux-qualcomm-sm8450/issues/55), [#56](https://github.com/omnipha/linux-qualcomm-sm8450/issues/56), [#57](https://github.com/omnipha/linux-qualcomm-sm8450/issues/57), [#58](https://github.com/omnipha/linux-qualcomm-sm8450/issues/58) |
| ✅ | Battery, charger | ADSP `qcom-battmgr` (`capacity`, `status`, `current_now`, `charge_full`, `temp`), `upower`, `deck` bar  | |
| ✅ | Flash LEDs | `amber:flash` and `white:flash`: torch `1..255`, `1.28 s` strobe, dual simultaneous torch/strobe (`0` faults); cold-boot udev `brightness` & `flash_strobe` `0660 root:video` | |

## 🔗 Evidence

[Build](BUILD.md) · [OTA updates](ota-kernel-update.md) · [USB gadget](USB-GADGET.md) · [Open issues](https://github.com/omnipha/linux-qualcomm-sm8450/issues)

Firmware comes from the device's own partitions and the Linux firmware archive. Not an installer: flashing can brick the phone or erase data.

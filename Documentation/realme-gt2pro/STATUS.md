<div align="center">

# 📱 realme GT 2 Pro · `RE547F`

![Model](https://img.shields.io/badge/model-RMX3300%20%2F%20RMX3301-FFBB00)
![SoC](https://img.shields.io/badge/SoC-Snapdragon%208%20Gen%201%20(SM8450)-325EA8)
![State](https://img.shields.io/badge/state-mostly%20working-brightgreen)
![Units](https://img.shields.io/badge/measured%20on-1%20unit-lightgrey)

[⬅ Back to overview](../../README.md) · [🔬 Full measurements](status-details.md) · [🛠️ Build](BUILD.md) · [💿 OTA updates](ota-kernel-update.md)

</div>

✅ works · 🟡 partial · ⚪ not measured · 🔴 blocked

Measured on one unit (`mb009`, `RMX3300`), running kernel `7.3.0-g152c42579f3e` (`152c42579`, `2026-12-14`; prior subsystem rows `4cf136cc8` / `14b7691b7` / `758bbfec1`). Results do not transfer to other units or models.

## 🧱 Core

| | Area | State | Open |
|---|---|---|---|
| ✅ | Boot, storage, reboot | UFS (`sda15`), OTA (`gt2pro-kernel-update`), hostless `ttyGS0` boot/shutdown, cold mode ([details](status-details.md#subsystem-matrix)) | |
| 🔴 | Recovery, pstore | Failed boots need fastboot; `ramoops` ECC unrecoverable (parked) ([details](status-details.md#open--blocked-items)) | [#87](https://github.com/omnipha/linux-qualcomm-sm8450/issues/87), [#91](https://github.com/omnipha/linux-qualcomm-sm8450/issues/91) |
| ✅ | CPU frequency | 3 clusters (`1.79` / `2.50` / `2.84` GHz), `schedutil`, load scaling ([details](status-details.md#subsystem-matrix)) | |
| 🟡 | Persistent rootfs | Debian `forky`, `deck`/`keel`/`rudder`, 0 failed units; ad-hoc apps local only ([details](status-details.md#verified-baseline)) | |
| ✅ | Build, containers | On-device LLVM 21 aligned (`PAHOLE=0`); Docker/OCI netfilter & cgroup modules ([details](status-details.md#subsystem-matrix)) | |

## 🖥️ Display and input

| | Area | State | Open |
|---|---|---|---|
| ✅ | Display | `DSI-1` `1080x2412@120`, backlight (`0..4095`), HBM, `gt2pro-screenshot`, auto-rotate ([details](status-details.md#subsystem-matrix)) | |
| ✅ | GPU | Adreno 730, GMU `v4.0.5`; HFI/OOB timeouts recover cleanly (`e50415c00`, 20-min stress) ([details](status-details.md#subsystem-matrix)) | |
| ✅ | Touch, keys | Synaptics TCM (`event3`), `pmic_pwrkey`, `pmic_resin`, `gpio-keys` ([details](status-details.md#subsystem-matrix)) | |
| ✅ | Haptics | `qcom-hv-haptics` (`event5`) ([details](status-details.md#subsystem-matrix)) | |

## 📡 Connectivity

| | Area | State | Open |
|---|---|---|---|
| ✅ | Wi-Fi | WCN6855 (`wlp1s0`), deterministic MAC, `regulatory.db` clean, `rfkill` + `deck` toggle ([details](status-details.md#subsystem-matrix)) | |
| ✅ | Bluetooth | `hci0` `UP RUNNING` (`HCI 5.3`), ordered init (`0` boot errors), RFCOMM/BNEP/HIDP, `deck` toggle ([details](status-details.md#subsystem-matrix)) | |
| ✅ | USB | Composite gadget (`usb0` SSH, `ttyGS0`), non-blocking detached writes ([details](status-details.md#subsystem-matrix)) | |
| ✅ | NFC | NXP SN100T (`6-0028`), `/sys/class/nfc/nfc0` active, NCI reset/Netlink verified ([details](status-details.md#subsystem-matrix)) | |
| 🟡 | Modem | MPSS + `rmtfs` (`-r`) + `tqftpserv` (`modem_pr/` staged: `380` files, `50,035,583` B) up on first cold boot (`0` `qrtr` handshake errors, `0` `dog_hal_common.c` crashes, `49` QMI QRTR services; `152c42579`; kept `offline` at rest); `rpmsg_wwan_ctrl` binds `DATA1`/`DATA4` -> `/dev/wwan0at0`/`wwan0at1` (`AT`/`ATI` OK on blocking write, `O_NONBLOCK` `EBUSY`); DMS `online` succeeds (`RC=0`, `AT+CFUN: 1`), GSM/WCDMA/LTE/NR5G bands populated, NAS camps GSM `limited` (`PLMN 262-03`, `ARFCN 978`, `-72 dBm`); UIM `absent`/`no-atr-received` (`atr={}`); `IPA v5.1` Step A built & Step B1 `0`-probe baseline verified (Step B2 blocked on `vendor_boot_a` DTB; `boot_a`-only path not viable) ([details](status-details.md#subsystem-matrix)) | [#106](https://github.com/omnipha/linux-qualcomm-sm8450/issues/106) |
| 🟡 | GPS | QMI Location (`svc=16`, port `102`) `standalone` / engine lock `all` / `UMTS_SLP` `supl.google.com:7275` / `NMEA 0x20000` (`qmicli` `none`) / orbits `2026-11-13` (`152c42579`); `pd-mapper` resolves `gps/gps_service`; `oem_stanvbk`/`oem_dycnvbk` absent in `rmtfs` (`oplus*` on `sdf3`/`sdf2`) & `0`/`25` active `PDC` configs; `Inform Client Revision` (`0x0020`) `SUCCESS` (`0`) leaves `--loc-start` `GeneralError` (`46`) + `Register Events` `InvalidArgument` (`48`) + `Internal` (`3`) unchanged (`0x0024` `ENGINE_LOCKED` `7`) -> no-fix (`0` `/dev/gnss*`) ([details](status-details.md#subsystem-matrix)) | [#106](https://github.com/omnipha/linux-qualcomm-sm8450/issues/106) |

## 🔊 Media and sensors

| | Area | State | Open |
|---|---|---|---|
| ✅ | Audio | ADSP/CDSP FastRPC, `WCD938x` + dual `tfa9874` stereo speakers, PipeWire/UCM2, `snd_pcm_drain()` fixed ([details](status-details.md#subsystem-matrix)) | |
| 🟡 | Cameras | 4 sensors (incl. `imx615` front), 4 EEPROMs, `ak7377` AF (`#108`), EIS gyro/frame clock lock (`25.09 Hz` vs `30.01 fps`, [doc](eis-timestamp-alignment.md)) & prototype ([eis-route2-prototype.md](eis-route2-prototype.md)), CAMSS; `megapixels` `imx766`/`s5kjn1`/`imx615` (`1920x1080`) stream, switch, DNG+JPEG save & `app.quit` wrapper verified (`#107`), `gc02m1` `Y10P` blocked upstream, `BU63169` OIS & upstream CAMSS blocked ([details](status-details.md#open--blocked-items)) | [#25](https://github.com/omnipha/linux-qualcomm-sm8450/issues/25), [#53](https://github.com/omnipha/linux-qualcomm-sm8450/issues/53), [#69](https://github.com/omnipha/linux-qualcomm-sm8450/issues/69), [#107](https://github.com/omnipha/linux-qualcomm-sm8450/issues/107), [#109](https://github.com/omnipha/linux-qualcomm-sm8450/issues/109) |
| ✅ | Sensors | SLPI/SSC (`hexagonrpcd` + `iio-sensor-proxy`), 6 streams, auto-rotate (`gt2pro-sensor-proxy-fix`) ([details](status-details.md#subsystem-matrix)) | [#73](https://github.com/omnipha/linux-qualcomm-sm8450/issues/73) |
| 🟡 | Fingerprint | Goodix G7 transport, TEE TA identify/capture/HBM, `GK22` read-only; enrollment/HAT blocked at `0x21001` ([details](status-details.md#open--blocked-items)) | [#26](https://github.com/omnipha/linux-qualcomm-sm8450/issues/26), [#54](https://github.com/omnipha/linux-qualcomm-sm8450/issues/54), [#55](https://github.com/omnipha/linux-qualcomm-sm8450/issues/55), [#56](https://github.com/omnipha/linux-qualcomm-sm8450/issues/56), [#57](https://github.com/omnipha/linux-qualcomm-sm8450/issues/57), [#58](https://github.com/omnipha/linux-qualcomm-sm8450/issues/58) |
| ✅ | Battery, charger | ADSP `qcom-battmgr` (`capacity`, `status`, `current_now`, `charge_full`, `temp`), `upower`, `deck` bar ([details](status-details.md#subsystem-matrix)) | |
| ✅ | Flash LEDs | `amber:flash` and `white:flash` ([details](status-details.md#subsystem-matrix)) | |

## 🔗 Evidence

[Full measurements](status-details.md) · [Build](BUILD.md) · [OTA updates](ota-kernel-update.md) · [USB gadget](USB-GADGET.md) · [Open issues](https://github.com/omnipha/linux-qualcomm-sm8450/issues)

Firmware comes from the device's own partitions and the Linux firmware archive. Not an installer: flashing can brick the phone or erase data.

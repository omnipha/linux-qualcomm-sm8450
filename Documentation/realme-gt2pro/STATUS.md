# Hardware & Bring-Up Status — realme GT 2 Pro (`SM8450` / `RE547F`)

Measured status for the `realme GT 2 Pro` test unit (`mb009`, `RMX3300` CN hardware, device `RE547F`, serial `b45e5986`, unlocked bootloader `orange`, active slot `a`).

## Verified Baseline

- **Date measured:** `2026-12-10`
- **Repository commit:** `8b48ba391` (`omnipha/linux-qualcomm-sm8450`, `main`)
- **Running kernel:** `7.3.0-g8b48ba391f77 #1 SMP PREEMPT Sun Dec 06 10:52:05 UTC 2026 aarch64` (Clang 21.1.8 / LLD 21.1.8)
- **Flashed images (slot `a`, verified readback SHA-256):**
  - `boot_a` (`out/dist/boot.img`, `24,162,304` B): `23bb7581a7eafcd54e0535963b43eca444f80462cca34138f6fa43ebe0d9cf69`
  - `vendor_boot_a` (`out/dist/vendor_boot.img`, `14,602,240` B): `d011b968b048f780f3c9240af21ae27cfb6b0fab135c79d2ca4f3e3fee1958a5`
- **Userspace (`PARTLABEL=linux` on `/dev/sda15`, `207.8G` `ext4`):**
  - `Debian GNU/Linux forky/sid` (`aarch64`), `0` failed systemd units (`systemctl --failed`).
  - UI stack running under `deck.service` as `user` (`uid 1000`):
    - `deck` `0.59.0-1omnipha8` (`/usr/libexec/deck`)
    - `keel` `0.59.0-1omnipha7` (`/usr/bin/keel`)
    - `rudder` `0.59.0-1omnipha8` (`/usr/bin/rudder --allow-replacement`, `omnipha/rudder` `673aff6`)

## Subsystem Matrix (`mb009`, `7.3.0-g8b48ba391f77`)

| Subsystem | Status | Observed Evidence on `mb009` |
|---|---|---|
| Boot / UFS (`ufshc@1d84000`) | Working | `sda` (`234.6G`, `sda15` mounted `/`) and `sde` (`boot_a`/`vendor_boot_a`) active; OTA via [`gt2pro-kernel-update`](gt2pro-kernel-update) verified |
| USB-C Gadget (`1d6b:0104`) | Working | `usb0` (`172.16.42.1/24`) + `ttyGS0` + SSH (`root@172.16.42.1`) active |
| Display (`ae01000.display-controller`) | Working | `card1-DSI-1` connected (`ae94000.dsi.0` backlight), DSC 1.2 RC matched |
| GPU (`3d00000.gpu` / Adreno 730) | Working | `renderD128` active; `3d6a000.gmu` loads `qcom/a730_sqe.fw` and `qcom/gmu_gen70000.bin` (`GMU v4.0.5`) after rootfs mount |
| Touchscreen & Keys | Working | `event0` (`pmic_pwrkey`), `event1` (`pmic_resin`), `event2` (`Synaptics TCM Oncell Touchscreen`), `event3` (`gpio-keys`), `event4` (`qcom-hv-haptics`) |
| WLAN (`ath11k_pci` / WCN6855) | Working | `gt2pro-wifi-init.service` active; `wlp1s0` up with deterministic MAC provisioning |
| Bluetooth (`hci_uart` / WCN6855) | Working (HFP/RFCOMM absent) | `gt2pro-bt-init.service` active; `hci0` `UP RUNNING` (`HCI 5.3`); `bluetoothd` logs `RFCOMM` `Protocol not supported (93)` |
| Flash LEDs & Battery (`qcom-battmgr`) | Working | `/sys/class/leds/{amber:flash,white:flash}` and `qcom-battmgr-{bat,usb,wls}` present |
| Cameras (`camcc-sm8450`, `i2c-qcom-cci`, `qcom-camss`) | Partial (sensors probe; OIS/VCM blocked) | `/dev/media0`, `/dev/video0..16`, `/dev/v4l-subdev0..31`; `imx766 7-0010` (`msm_csiphy1`), `s5kjn1 8-0010` (`msm_csiphy3`), `gc02m1 9-0037` (`msm_csiphy5`), `imx615 10-0010` (`msm_csiphy4`) probe `0` |

## Open / Blocked Items

- **ADSP / SoundWire / Audio (`remoteproc`)**: Deferred by project scope (`3210000.soundwire`, `33b0000.soundwire`, `3200000.codec`, `3220000.codec`, `33f0000.codec`, `snd-sc8280xp` remain in `devices_deferred`).
- **Issue `#25` / `#33` (ROHM `BU63169` OIS, rear `AK7377` VCM actuator, EEPROMs)**: Blocked — `BU63169` requires proprietary DSP firmware blobs (`.prog`/`.coeff`) and an upstream OIS subsystem does not exist; `AK7377` (`pm8010i_l6` `2800mV`, `users=0`) lacks a confirmed DT I2C address and upstream driver without vendor camera blobs.
- **Issue `#26` (Goodix optical G7 fingerprint)**: Blocked — DT nodes `soc:goodix_fp` (`goodix,goodix_fp`) and `soc:oplus_fp_common` (`oplus,fp_common`) are present, `/dev/spidev*` is not exposed (SPI bus is TrustZone/QSEE-owned via `fingerpr.mdt`; `qseecom` skips `untested machine`), and no upstream Linux driver or open register/capture specification exists.

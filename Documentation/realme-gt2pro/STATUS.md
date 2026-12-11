# Hardware & Bring-Up Status — realme GT 2 Pro (`SM8450` / `RE547F`)

Measured status for the `realme GT 2 Pro` test unit (`mb009`, `RMX3300` CN hardware, device `RE547F`, serial `b45e5986`, unlocked bootloader `orange`, active slot `a`).

## Verified Baseline

- **Date measured:** `2026-12-11`
- **Repository commit:** `a004ba116` (`omnipha/linux-qualcomm-sm8450`, `main`)
- **Running kernel:** `7.3.0-ga004ba116106 #1 SMP PREEMPT Sun Dec 06 10:52:05 UTC 2026 aarch64` (Clang 21.1.8 / LLD 21.1.8)
- **Flashed images (slot `a`, verified readback SHA-256):**
  - `boot_a` (`out/dist/boot.img`, `24,162,304` B): `9d146f5e72f06f823de01abae305dc7ce2103b16aa3f79da6bf178ad5290d7c5`
  - `vendor_boot_a` (`out/dist/vendor_boot.img`, `14,602,240` B): `378647f7465f9eb3edcbec54519f23676dcc7b2eb16a56362d65bc48f785ae3e`
- **Userspace (`PARTLABEL=linux` on `/dev/sda15`, `207.8G` `ext4`):**
  - `Debian GNU/Linux forky/sid` (`aarch64`), `0` failed systemd units (`systemctl --failed`).
  - UI stack running under `deck.service` as `user` (`uid 1000`):
    - `deck` `0.59.0-1omnipha8` (`/usr/libexec/deck`)
    - `keel` `0.59.0-1omnipha7` (`/usr/bin/keel`)
    - `rudder` `0.59.0-1omnipha8` (`/usr/bin/rudder --allow-replacement`, `omnipha/rudder` `673aff6`)

## Subsystem Matrix (`mb009`, `7.3.0-ga004ba116106`)

| Subsystem | Status | Observed Evidence on `mb009` |
|---|---|---|
| Boot / UFS (`ufshc@1d84000`) | Working | `sda` (`234.6G`, `sda15` mounted `/`) and `sde` (`boot_a`/`vendor_boot_a`) active; OTA via [`gt2pro-kernel-update`](gt2pro-kernel-update) verified |
| USB-C Gadget (`1d6b:0104`) | Working | `usb0` (`172.16.42.1/24`) + `ttyGS0` + SSH (`root@172.16.42.1`) active |
| Display (`ae01000.display-controller`) | Working | `card1-DSI-1` connected (`ae94000.dsi.0` backlight), DSC 1.2 RC matched |
| GPU (`3d00000.gpu` / Adreno 730) | Working | `renderD128` active; `3d6a000.gmu` loads `qcom/a730_sqe.fw` and `qcom/gmu_gen70000.bin` (`GMU v4.0.5`) after rootfs mount |
| Touchscreen & Keys | Working | `event0` (`pmic_pwrkey`), `event1` (`pmic_resin`), `event2` (`Synaptics TCM Oncell Touchscreen`), `event3` (`gpio-keys`), `event4` (`qcom-hv-haptics`) |
| WLAN (`ath11k_pci` / WCN6855) | Working | `gt2pro-wifi-init.service` active; `wlp1s0` up with deterministic MAC provisioning |
| Bluetooth (`hci_uart` / WCN6855, RFCOMM/BNEP/HIDP) | Working | `gt2pro-bt-init.service` active; `hci0` `UP RUNNING` (`HCI 5.3`, `Class 0x6c0000`); `rfcomm`, `bnep`, `hidp`, `uhid` modules active; `rfcomm listen` succeeds; `bluetoothd` logs 0 protocol 93/BNEP errors |
| Flash LEDs & Battery (`qcom-battmgr`) | Working | `/sys/class/leds/{amber:flash,white:flash}` and `qcom-battmgr-{bat,usb,wls}` present |
| Cameras (`camcc-sm8450`, `i2c-qcom-cci`, `qcom-camss`, `at24`, `ak7375`) | Partial (sensors, EEPROMs, AK7377 VCM working; BU63169 OIS blocked) | `/dev/media0`, `/dev/video0..16`, `/dev/v4l-subdev0..32`; sensors `imx766 9-0010` (`msm_csiphy1`), `s5kjn1 10-0010` (`msm_csiphy3`), `gc02m1 7-0037` (`msm_csiphy5`), `imx615 8-0010` (`msm_csiphy4`), EEPROMs `at24 9-0050` (`24c128`), `10-0050` (`24c256`), `7-0052` (`24c64`), `8-0054` (`24c64`), and rear main VCM `ak7377 9-000c` (`asahi-kasei,ak7377`, `/dev/v4l-subdev32`, `focus_absolute 0..4095`, `pm8010i_l6` `2.8V`, I²C readback `0x1230` at `291`) probe `0` |
| QSEECOM TEE (`qcom_scm`, `qcom_qseecom_tee`) | Working (out-of-tree ABI) | `qcom_scm` logs `qseecom: found qseecom with version 0x1402000`; `qcom_qseecom` probes (`qcom.tz.uefisecapp`); `/dev/tee0` (`impl_id=5`) and `/dev/teepriv0` (`gen_caps=0x2`) active; ELF64 `goodixfp.mdt` loads as `app 6`, client open/invoke and listener register/unregister verified |

## Open / Blocked Items

- **ADSP / SoundWire / Audio (`remoteproc`)**: Deferred by project scope (`3210000.soundwire`, `33b0000.soundwire`, `3200000.codec`, `3220000.codec`, `33f0000.codec`, `snd-sc8280xp` remain in `devices_deferred`).
- **Issue `#25` / `#53` (ROHM `BU63169` OIS, upstream CAMSS gap)**: Blocked — `#53` supersedes the OIS sub-item of closed `#33`; `BU63169` requires proprietary DSP firmware blobs (`.prog`/`.coeff`) and an upstream OIS subsystem does not exist (`linux-next` checked `2026-12-10`); `linux-next` also still lacks `qcom,sm8450-camss` (upstream `linux-media` has only an unmerged `changes-requested` v1 Waipio series, while local SM8450 CAMSS support works on `mb009`). Rear main `AK7377` VCM (`asahi-kasei,ak7377` at `9-000c`) is now wired and verified.
- **Issue `#26` / `#54` (Goodix optical G7 fingerprint)**: Partial (`#54` out-of-tree QSEECOM TEE ABI & ELF64 `goodixfp.mdt` load/invoke/listener verified; fingerprint capture still blocked) — DT nodes `soc:goodix_fp` (`goodix,goodix_fp`) and `soc:oplus_fp_common` (`oplus,fp_common`) are present, `/dev/spidev*` is not exposed (SPI bus is TrustZone/QSEE-owned); `goodixfp.mdt` loads over `/dev/teepriv0`, but no mainline `goodix,goodix_fp` GPIO/regulator/IRQ driver, QSEE listener daemon, or open `goodixfp` TA protocol exists.

# Hardware & Bring-Up Status — realme GT 2 Pro (`SM8450` / `RE547F`)

Measured status for the `realme GT 2 Pro` test unit (`mb009`, `RMX3300` CN hardware, device `RE547F`, serial `b45e5986`, unlocked bootloader `orange`, active slot `a`).

## Verified Baseline

- **Date measured:** `2026-12-11`
- **Repository commit:** `efce0ec0d` (`omnipha/linux-qualcomm-sm8450`, `main`)
- **Running kernel:** `7.3.0-gefce0ec0d060 #1 SMP PREEMPT Sun Dec 06 10:52:05 UTC 2026 aarch64` (Clang 21.1.8 / LLD 21.1.8)
- **Flashed images (slot `a`, verified readback SHA-256):**
  - `boot_a` (`out/dist/boot.img`, `24,162,304` B): `1102de936365f7dc84c9c78f8d1ad4a2f47df4c0c4743296482df4b382ebc99f`
  - `vendor_boot_a` (`out/dist/vendor_boot.img`, `14,602,240` B): `7744c0e5f97f24e062ed64579bf61a55b706d3fff19c12f23ab1f394571b011e`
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
| Display (`ae01000.display-controller`) | Working | `card1-DSI-1` connected (`ae94000.dsi.0` backlight, `hbm` & `panel_state` sysfs), DSC 1.2 RC matched; HBM pulse (`rdctrld=0x28 -> 0xe0 -> 0x28`, `rddisbv=0x00a0 -> 0x0eff -> 0x00a0`) verified via `tools/s6e3hc3_hbm.py` (`7.3.0-g425db4ed8302-dirty`, `2026-12-11`) |
| GPU (`3d00000.gpu` / Adreno 730) | Working | `renderD128` active; `3d6a000.gmu` loads `qcom/a730_sqe.fw` and `qcom/gmu_gen70000.bin` (`GMU v4.0.5`) after rootfs mount |
| Touchscreen & Keys | Working | `event0` (`pmic_pwrkey`), `event1` (`pmic_resin`), `event2` (`uinput-goodix`), `event3` (`Synaptics TCM Oncell Touchscreen`), `event4` (`gpio-keys`), `event5` (`qcom-hv-haptics`) |
| WLAN (`ath11k_pci` / WCN6855) | Working | `gt2pro-wifi-init.service` active; `wlp1s0` up with deterministic MAC provisioning |
| Bluetooth (`hci_uart` / WCN6855, RFCOMM/BNEP/HIDP) | Working | `gt2pro-bt-init.service` active; `hci0` `UP RUNNING` (`HCI 5.3`, `Class 0x6c0000`); `rfcomm`, `bnep`, `hidp`, `uhid` modules active; `rfcomm listen` succeeds; `bluetoothd` logs 0 protocol 93/BNEP errors |
| Flash LEDs & Battery (`qcom-battmgr`) | Working | `/sys/class/leds/{amber:flash,white:flash}` and `qcom-battmgr-{bat,usb,wls}` present |
| Cameras (`camcc-sm8450`, `i2c-qcom-cci`, `qcom-camss`, `at24`, `ak7375`) | Partial (sensors, EEPROMs, AK7377 VCM working; BU63169 OIS blocked) | `/dev/media0`, `/dev/video0..16`, `/dev/v4l-subdev0..32`; sensors `imx766 9-0010` (`msm_csiphy1`), `s5kjn1 10-0010` (`msm_csiphy3`), `gc02m1 7-0037` (`msm_csiphy5`), `imx615 8-0010` (`msm_csiphy4`), EEPROMs `at24 9-0050` (`24c128`), `10-0050` (`24c256`), `7-0052` (`24c64`), `8-0054` (`24c64`), and rear main VCM `ak7377 9-000c` (`asahi-kasei,ak7377`, `/dev/v4l-subdev32`, `focus_absolute 0..4095`, `pm8010i_l6` `2.8V`, I²C readback `0x1230` at `291`) probe `0` |
| QSEECOM TEE (`qcom_scm`, `qcom_qseecom_tee`) | Working (out-of-tree ABI) | `qcom_scm` logs `qseecom: found qseecom with version 0x1402000`; `qcom_qseecom` probes (`qcom.tz.uefisecapp`); `/dev/tee0` (`impl_id=5`) and `/dev/teepriv0` (`gen_caps=0x2`) active; ELF64 `goodixfp.mdt` loads as `app 6`, client open/invoke and listener register/unregister verified |
| Goodix G7 Fingerprint (`goodix_fp_spi`, `pm8350c_l11`, `goodixfp` TA) | Partial (transport, HW IRQ, Oplus G7 TA identify/init/capture sequence, QSEE FS/GPFS storage roundtrip & optical HBM hook verified; enrollment HAL pending) | `goodix_fp fingerprint: probed (irq=178, firmware=goodixfp)`, `/dev/goodix_fp`, `uinput-goodix` (`event2`); `GF_IOC_ENABLE_POWER` (`pm8350c_l11` `3008mV` / `100mA`) + `GF_IOC_RESET` (`gpio41`) + `GF_NETLINK_PROTO 25` (`32`B `0100` RX on `gpio40` IRQ `178`, stops on `GF_IOC_DISABLE_IRQ`) + `GF_IOC_INPUT_KEY_EVENT` (`[(1, 212, 1), (0, 0, 0), (1, 212, 0), (0, 0, 0)]`); `tools/qseecom_fs_listener.py` (`fs=0xa` `20480`B, `gpfs=0x7000` `516096`B) + `tools/goodix_g7_identify.py` via `/dev/teepriv0` + `/dev/tee0` (`40B` envelope + `48B` module header): `sensor_pre_detect` (`1002,0` `errno=0`), `sensor_detect` (`1002,1` `errno=0`, `sensor_type=3`, `chip_type=0x103`, `102x108`), `sensor_init` (`1002,2` `errno=0`, cold GPFS writes `gf_otp_0.so`/`gf_otp_0.so_bak` `100`B + FS write `gf_otp_0.so.unlocked` `176`B, warm GPFS readback `4`B+`100`B & FS `open`/`lseek`), `sensor_get_irq_type` (`1002,5` `errno=0`), `sensor_wakeup`/`sleep` (`1002,9/8` `errno=0`), `fpcore_gen_challenge` (`1000,14` `errno=0`); optical HBM illumination hook (`panel-samsung-s6e3hc3` `hbm`/`panel_state` sysfs + `tools/s6e3hc3_hbm.py` on `7.3.0-g425db4ed8302-dirty`, `2026-12-11`) verified (`0x53 0xe0`, `0x51 0x0e 0xff`, `rdctrld 0x28 -> 0xe0 -> 0x28`); end-to-end TA capture probe (`tools/goodix_g7_capture.py`, `7.3.0-g425db4ed8302-dirty`, `2026-12-11`) under HBM pulse verified `sensor_capture_img` (`1002,3` `errno=0`), `delmar_sensor_read_image` (`1002,101` `errno=0`), `pt_capture_image` (`1003,12` `errno=0`) and confirmed production `goodixfp` TA keeps `102x108` (`22,032`B) raw frames TZ-internal (`1004` `GF_TARGET_DUMP` omitted); `spi@*` remain `disabled` (TZ-owned) |

## Open / Blocked Items

- **ADSP / SoundWire / Audio (`remoteproc`)**: Deferred by project scope (`3210000.soundwire`, `33b0000.soundwire`, `3200000.codec`, `3220000.codec`, `33f0000.codec`, `snd-sc8280xp` remain in `devices_deferred`).
- **Issue `#25` / `#53` (ROHM `BU63169` OIS, upstream CAMSS gap)**: Blocked — `#53` supersedes the OIS sub-item of closed `#33`; `BU63169` requires proprietary DSP firmware blobs (`.prog`/`.coeff`) and an upstream OIS subsystem does not exist (`linux-next` checked `2026-12-10`); `linux-next` also still lacks `qcom,sm8450-camss` (upstream `linux-media` has only an unmerged `changes-requested` v1 Waipio series, while local SM8450 CAMSS support works on `mb009`). Rear main `AK7377` VCM (`asahi-kasei,ak7377` at `9-000c`) is now wired and verified.
- **Issue `#26` / `#54` (Goodix optical G7 fingerprint)**: Partial (`#54` out-of-tree QSEECOM TEE ABI, ELF64 `goodixfp.mdt` load/invoke/listener, `goodix_fp_spi` `/dev/goodix_fp` + `pm8350c_l11` + `GF_NETLINK_PROTO 25` hardware IRQ + `uinput-goodix`, Oplus `G_OPTICAL_G7` TA sensor identification/init/capture sequence via `tools/goodix_g7_identify.py` + `tools/goodix_g7_capture.py`, QSEE FS/GPFS storage roundtrip via `tools/qseecom_fs_listener.py`, and optical display HBM illumination hook via `panel-samsung-s6e3hc3` + `tools/s6e3hc3_hbm.py` verified; biometric enrollment/matching still blocked) — `/dev/spidev*` is not exposed because SPI buses are TrustZone/QSEE-owned (`spi@*` `disabled`), production TA keeps raw frames TZ-internal (`1004` omitted), and userspace enrollment/matching HAL remains missing.

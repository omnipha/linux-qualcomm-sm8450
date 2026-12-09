# WLAN & Bluetooth Bring-Up Plan (`SM8450` / `realme GT 2 Pro`, `WCN6855` / `QCA6490`)

This plan inventories the exact kernel, device-tree, firmware, and Debian userspace requirements for bringing up WLAN (`ath11k_pci`) and companion Bluetooth on `RMX3300`/`RMX3301` (`RE547F`). **Status in `cont37`: planning & offline inventory only; no kernel config, DT, or firmware changes have been flashed or tested yet.**

Every `[present]` / `[missing]` tag below was verified directly against `arch/arm64/configs/omnipha_sm8450_defconfig`, `out/.config`, `out/dist/test20/t20_mainline.dts`, `arch/arm64/boot/dts/qcom/sm8450.dtsi`, `arch/arm64/boot/dts/qcom/sm8450-hdk.dts`, `drivers/net/wireless/ath/ath11k/*`, and the live Debian `trixie` (`arm64`) rootfs (`out/dist/debian-rootfs-arm64.img`).

---

## 1. Hardware Bus & Chip Identification

From the merged stock/mainline DT (`out/dist/test20/t20_mainline.dts` L10243–10280, L16946–17035):

- Stock downstream nodes are `qcom,cnss-qca6490@b0000000` (with `qcom,wlan-rc-num = <0x00>`) and `bt_qca6490`, attached to PCIe root complex **`pcie0` (`qcom,pcie@1c00000` -> `pcie0_rp/cnss_pci`)** (while `pcie1` `1c08000` hosts `qcom,mhi@0`).
- Upstream Linux identifies this SoC-paired chipset (`QCA6490` / **`WCN6855`**) as PCI device **`pci17cb,1103`** (`WCN6855_DEVICE_ID = 0x1103` in `drivers/net/wireless/ath/ath11k/pci.c` L32), **not** an SNOC/AHB AHB-bus radio. Therefore `ath11k` uses **`CONFIG_ATH11K_PCI`** (`ath11k_pci`), not `CONFIG_ATH11K_AHB` / downstream `cnss` SNOC.

---

## 2. Kernel Configuration Inventory

Checked against `arch/arm64/configs/omnipha_sm8450_defconfig` and `out/.config` (built on commit `25ca45280`):

| Option | Status | Role / Notes |
|---|---|---|
| `CONFIG_PCI` | `[missing]` (`# CONFIG_PCI is not set`) | PCIe bus core required by `PCIE_QCOM` & `ATH11K_PCI` |
| `CONFIG_PCIE_QCOM` | `[missing]` | SM8450 PCIe0 host controller (`qcom,pcie-sm8450-pcie0`) |
| `CONFIG_PHY_QCOM_QMP` / `CONFIG_PHY_QCOM_QMP_COMBO` | `[present]` (`=y` in `out/.config`; `=y` `QMP` in defconfig) | QMP PHY core |
| `CONFIG_PHY_QCOM_QMP_PCIE` | Check on enabling `CONFIG_PCI` | PCIe0 QMP PHY (`phy@1c06000`); ensure `=y` when `PCI=y` |
| `CONFIG_POWER_SEQUENCING` | `[present]` (`=y`) | Power sequencing core |
| `CONFIG_POWER_SEQUENCING_QCOM_WCN` | `[present]` as `=m` in `out/.config` (implicit default; **should be `=y` if initramfs/built-in**) | `drivers/power/sequencing/pwrseq-qcom-wcn.c` (`qcom,wcn6855-pmu`) |
| `CONFIG_CFG80211` | `[missing]` (`# CONFIG_CFG80211 is not set`) | Wireless cfg80211 core |
| `CONFIG_MAC80211` | `[missing]` (only `STA_HASH_MAX_SIZE=0`) | 802.11 stack required by `ATH11K` |
| `CONFIG_ATH11K` | `[missing]` | Qualcomm 802.11ax core (`selects ATH_COMMON`, `QCOM_QMI_HELPERS`) |
| `CONFIG_ATH11K_PCI` | `[missing]` | PCI transport for `WCN6855` (`0x1103`); `selects MHI_BUS`, `QRTR`, `QRTR_MHI`, `PCI_PWRCTRL_PWRSEQ` (`drivers/net/wireless/ath/ath11k/Kconfig` L20–26) |
| `CONFIG_ATH11K_AHB` | `[missing]` (not needed for `pcie0`) | Note: mainline Kconfig has `ATH11K_AHB`, not `ATH11K_SNOC` |
| `CONFIG_QRTR` | `[present]` as **`=m`** (needs `=y` if no `/lib/modules` or built-in) | QMI/IPC Router |
| `CONFIG_QRTR_MHI` | `[present]` as **`=m`** | QRTR over MHI transport |
| `CONFIG_QCOM_QMI_HELPERS` | `[present]` as **`=m`** | Selected by `ATH11K` |
| `CONFIG_MHI_BUS` | `[present]` as **`=m`** (needs `=y` if built-in `ath11k_pci`) | Modem Host Interface bus (`drivers/bus/mhi/host/Kconfig` L8) |
| `CONFIG_MHI_BUS_PCI_GENERIC` | `[missing]` | Optional generic MHI PCI controller (note: `ath11k_pci` embeds its own MHI registration in `drivers/net/wireless/ath/ath11k/mhi.c`; there is no `CONFIG_MHI_QCOM_MHI` in this tree) |
| `CONFIG_BT` / `CONFIG_BT_HCIUART` / `CONFIG_BT_HCIUART_QCA` / `CONFIG_BT_QCA` | `[missing]` | Companion Bluetooth (`qcom,wcn6855-bt` on `uart20` / `894000`) |

> [!IMPORTANT]
> Inside the current Debian `trixie` rootfs (`out/dist/debian-rootfs-arm64.img`), `/lib/modules` **does not exist**. Unless modules are installed into `/lib/modules/$(uname -r)` (`make modules_install`), all options above (`=y`) or a matching `/lib/modules/$(uname -r)` tree must be shipped together.

---

## 3. Device-Tree Inventory (Stock Merged DT vs Mainline Upstream)

### 3.1 Present in `out/dist/test20/t20_mainline.dts` (Stock/Merged, Downstream Bindings)

- **`/soc/qcom,pcie@1c00000`** (`pcie0`, `pcie0_rp/cnss_pci`, `cnss_pci_iommu_group`): downstream PCIe node (`qcom,pcie-sm8450` downstream properties).
- **`/soc/qcom,pcie@1c08000`** (`pcie1`, `pcie1_rp/qcom,mhi@0`): secondary PCIe slot (stock `mhi_0`).
- **`/soc/qcom,cnss-qca6490@b0000000`** (`wlan` alias): downstream CNSS platform node:
  - GPIOs: `wlan-en-gpio = <0x9e 0x50 0x00>` (`&tlmm` GPIO 80), `qcom,bt-en-gpio = <0x9e 0x51 0x00>` (`&tlmm` GPIO 81), `qcom,xo-clk-gpio = <0x9e 0xcc 0x00>` (`&tlmm` GPIO 204).
  - Supplies: `vdd-wlan-aon-supply`, `vdd-wlan-dig-supply`, `vdd-wlan-io-supply`, `vdd-wlan-rfa1-supply`, `vdd-wlan-rfa2-supply`, `wlan-ant-switch-supply`.
- **`/soc/bt_qca6490`** (`bluetooth` alias): downstream QCA6490 BT node (`bt-reset-gpio` 81, `wl-reset-gpio` 80, `bt-sw-ctrl-gpio` 82, `xo-clk-gpio` 204, `bt-vdd-{aon,dig,rfa1,rfa2,asd}-supply`).
- **`/soc/qcom,qup_uart@894000`** (`hsuart0` / `qupv3_se20_4uart`, `status = "ok"`): downstream 4-wire UART for BT (`uart20: serial@894000` in mainline `sm8450.dtsi` L1196).
- **`/reserved-memory/cnss_wlan_region`**: reserved memory region (`cnss_wlan_mem`).

### 3.2 Status in `arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts` (Upstream Mainline Target)

- **`&pcie0`, `&pcie0_phy`, `&pcieport0`, `wifi@0` (`compatible = "pci17cb,1103"`):** `[missing]` — `pcie0` (`pcie@1c00000`) and `pcie0_phy` (`phy@1c06000`) exist in `sm8450.dtsi` L1934/L2072 (`disabled`), not yet enabled in `sm8450-realme-gt2pro.dts`.
- **`wcn6855-pmu` (`compatible = "qcom,wcn6855-pmu"`):** `[missing]` — needed for upstream power sequencing (`wlan-enable-gpios = <&tlmm 80 ...>`, `bt-enable-gpios = <&tlmm 81 ...>`, `swctrl-gpios = <&tlmm 82 ...>`, `xo-clk-gpios = <&tlmm 204 ...>` + PMIC regulator rails `vddio`, `vddaon`, `vddpmu`, `vddpmumx`, `vddpmucx`, `vddrfa*`, `vddpcie*`, matching `sm8450-hdk.dts` L251–295 mapped to verified RMX3300 PMIC rails!).
- **`&uart20` (`bluetooth { compatible = "qcom,wcn6855-bt"; }`):** `[missing]` — defined in `sm8450.dtsi` L1196 (`serial@894000`), not yet enabled in `sm8450-realme-gt2pro.dts` (`sm8450-hdk.dts` L1159–1177 serves as the exact upstream template).
- Stub node in `sm8450-realme-gt2pro.dts` L249: `wlan: stub-wlan { };` (`[present]` only as an empty DTBO placeholder).

---

## 4. Firmware Paths (`ath11k`), OTA Source & Debian Layout

### 4.1 Exact Paths Requested by `ath11k` (`linux-7.3`)

Verified from `drivers/net/wireless/ath/ath11k/hw.h` L74–82, `core.h` L1342–1359, `core.c` L219–576, `fw.h` L9, `mhi.c` L357, and `qmi.c` L2532:

- Root prefix: `ATH11K_FW_DIR = "ath11k"` under `/lib/firmware/` (optional DT `"firmware-name"` subdirectory inserted if set on OF node).
- Note: `ath11k` uses **`firmware-2.bin`** (`ATH11K_FW_API2_FILE`, `fw.c` L151) **or** separate **`amss.bin`** (`ATH11K_AMSS_FILE`, MHI firmware) + **`m3.bin`** (`ATH11K_M3_FILE`), plus **`board-2.bin`** (`ATH11K_BOARD_API2_FILE`, fallback **`board.bin`**) and **`regdb.bin`** (`ATH11K_REGDB_FILE_NAME` when `supports_regdb = true`). *(`firmware-5.bin` is `ath10k`, not `ath11k`.)*
- **`hw_params` directories (`drivers/net/wireless/ath/ath11k/core.c`):**
  - `WCN6855 hw2.0` (`pci.c` `WCN6855_DEVICE_ID 0x1103`): `.fw.dir = "WCN6855/hw2.0"` -> `/lib/firmware/ath11k/WCN6855/hw2.0/{amss.bin,m3.bin,board-2.bin,regdb.bin}` (or `firmware-2.bin` + `board-2.bin`)
  - `WCN6855 hw2.1`: `.fw.dir = "WCN6855/hw2.1"` -> `/lib/firmware/ath11k/WCN6855/hw2.1/{amss.bin,m3.bin,board-2.bin,regdb.bin}`
  - `QCA6390 hw2.0` (`QCA6390_DEVICE_ID 0x1101`): `.fw.dir = "QCA6390/hw2.0"` -> `/lib/firmware/ath11k/QCA6390/hw2.0/{amss.bin,m3.bin,board-2.bin}` (`supports_regdb = false`)

### 4.2 Firmware Status on Phone & Host (`Never commit blobs`)

- **On running Debian `trixie` (`cont35`/`cont36`):**
  - `/lib/firmware`: `[missing]` WLAN firmware — contains only Debian `regulatory.db*` (`wireless-regdb`).
  - `/lib/modules/$(uname -r)`: `[missing]` (`/lib/modules` does not exist yet).
  - `/sys/firmware`: `[present]` only `devicetree` and `fdt` (`1264281` B).
- **Where blobs live locally (host/phone, never committed to git):**
  - Stock phone Android partitions (while booted on Android 12 or unpacked read-only): `/vendor/firmware_mnt/image/amss*` / `wlan/` (and `bdwlan*` -> `board-2.bin` or upstream `linux-firmware` `ath11k/WCN6855/hw2.0/` + `hw2.1/`).
  - Local untouched OTA directory on host `/home/gregor/mb009-build/cn/`: contains `payload.bin` (`7,337,737,872` B from `RMX3300_11_A_OTA_0250_all_CN.zip`, plus unpacked partitions in `img/` such as `my_stock.img`, `system.img`, `product.img`). `modem` / `vendor` can be extracted locally to an untracked staging folder when needed — **never commit firmware blobs to the repository**.
  - Upstream `linux-firmware` (`ath11k/WCN6855/hw2.0/` & `hw2.1/`) provides `amss.bin`, `m3.bin`, `board-2.bin`, `regdb.bin` (with Realme RMX3300/RMX3301 board entry if matched, else device `bdwlan*` via `qca-swiss-army-knife` `ath11k-bdencoder`).

### 4.3 Debian Side Layout

```text
/lib/firmware/ath11k/WCN6855/hw2.0/   (and/or hw2.1/ depending on chip revision probed by ath11k_pci)
  ├── amss.bin       (or firmware-2.bin)
  ├── m3.bin
  ├── board-2.bin
  └── regdb.bin
/lib/modules/7.3.0-g.../kernel/drivers/net/wireless/ath/ath11k/{ath11k.ko,ath11k_pci.ko}   (only if =m; =y needs no /lib/modules)
```

Runtime load check (if modular): `modprobe ath11k_pci` (never `ath11k_snoc`, which does not exist in `linux-7.3`).

---

## 5. One-Page "First WLAN Boot" Recipe (Offline Preparation Until Owner Approval)

1. **Kernel defconfig (`arch/arm64/configs/omnipha_sm8450_defconfig`):**
   - Enable `CONFIG_PCI=y`, `CONFIG_PCIE_QCOM=y`, `CONFIG_PHY_QCOM_QMP_PCIE=y`, `CONFIG_POWER_SEQUENCING_QCOM_WCN=y`, `CONFIG_PCI_PWRCTRL_PWRSEQ=y`.
   - Enable `CONFIG_MHI_BUS=y`, `CONFIG_QRTR=y`, `CONFIG_QRTR_MHI=y`, `CONFIG_QCOM_QMI_HELPERS=y`.
   - Enable `CONFIG_CFG80211=y`, `CONFIG_MAC80211=y`, `CONFIG_ATH11K=y`, `CONFIG_ATH11K_PCI=y` (`=y` avoids needing `/lib/modules` during RAM-loop boot; alternatively run `make modules_install` into Debian rootfs if `=m`).
2. **Device tree (`arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts`):**
   - Add `wcn6855-pmu` (TLMM GPIOs `80`, `81`, `82`, `204` and PMIC supplies cross-checked against `t20_mainline.dts` `qcom,cnss-qca6490@b0000000` phandles `0xab..0xae`, `0xc1..0xc2`).
   - Enable `&pcie0`, `&pcie0_phy`, and `&pcieport0` with `wifi@0 { compatible = "pci17cb,1103"; ... }` (matching `sm8450-hdk.dts` L743–769).
3. **Rootfs firmware (`debian-rootfs-arm64.img`, host-only staging):**
   - Populate `/lib/firmware/ath11k/WCN6855/hw2.0/` and `hw2.1/` inside the rootfs image (`amss.bin`, `m3.bin`, `board-2.bin`, `regdb.bin`) + `wpasupplicant` / `iw` / `wireless-regdb`. (Never commit blobs.)
4. **Rebuild & Boot (over existing `usb0` RAM-loop path):**
   - Rebuild kernel + `boot.img` + `vendor_boot.img` (`build-gt2pro.sh`), flash `boot_a` + `vendor_boot_a`, keep `/dev/ttyACM0` + `http://172.16.42.1:8080/live-dmesg.txt` active.
5. **Verify Inside Debian:**
   - `lspci` / `ls /sys/bus/pci/devices` (expect `17cb:1103`),
   - `dmesg | grep -iE "pcie|pwrseq|mhi|ath11k"`,
   - `ip link` (expect `wlan0`), `iw dev wlan0 scan`.

---

## 6. Measured Bring-Up Results (`cont60` — Issue #12, 2026-12-09)

Measured on `realme GT 2 Pro` (`RMX3300`, `RE547F`, serial `b45e5986`, slot `a`, `slot-retry-count:a = 7`) running kernel `7.3.0-g8a4781a21202-dirty #9 SMP PREEMPT` (`Image` + modules, `out/dist/cont60/boot-wlan.img` + `vendor_boot-l2.img`) and the native Debian `forky` UI rootfs (`keel`/`deck`/`rudder` `0.59.0` + SSH).

### 6.1 Key Hardware Findings

1. **Power sequencing + PCIe0 link:** `wcn6855-pmu` (`pwrseq-qcom_wcn`), `1c06000.phy-ml` (`qcom-qmp-pcie-phy`), and `pci-pwrctrl-pwrseq` bring up PCIe0 Gen 2 x1 (`5.0 GT/s`, `4.000 Gb/s`) cleanly (`1c00000.pcie-ml`) and enumerate `0000:01:00.0` as `17cb:1103` (subsystem `17cb:0108`, `BAR 0 [mem 0x60400000-0x605fffff 64bit]`, MSI cap 32 vectors).
2. **Interconnect cell-count fix (`t21l` DTB):** `t21k_combined.dts` left `interconnect@0` (`clk_virt`, `<0xc7>`) and `interconnect@16c0000` (`pcie_noc`, `<0xc3>`) as downstream `qcom,waipio-*` with `#interconnect-cells = <1>`. Converting both to `qcom,sm8450-clk-virt` and `qcom,sm8450-pcie-anoc` with `#interconnect-cells = <2>` resolved `-517`/parse failures on mainline `pcie0` and `uart20`.
3. **GICv3-ITS vs DesignWare iMSI-RX:**
   - **Run 1 (`vendor_boot-l.img`, `msi-map` -> `&gic_its`):** Both `pcieport` and `ath11k_pci` failed MSI allocation (`ath11k_pci 0000:01:00.0: failed to enable msi: -22`); `pcieport` fell back to INTx and hit `WARN_ON(*type == IRQ_TYPE_NONE)` in `gic_irq_domain_translate` because stock `intc` omits `#address-cells` (`0` vs `2` assumed in mainline `interrupt-map`).
   - **Run 2 (`vendor_boot-l2.img`, `/delete-property/ msi-map` + 3-cell `intc` `interrupt-map`):** Removing `msi-map` and `msi-map-mask` enabled DesignWare integrated iMSI-RX (`pp->use_imsi_rx = true`, `msi0..msi7` = `GIC_SPI 141..148`). Zero GIC warnings; `ath11k_pci` allocated **32 MSI vectors** (`DW-PCI-MSI-0000:01:00.0`, IRQ `150..174`: `bhi`, `mhi`, `ce0..8`, `DP_EXT_IRQ`).
4. **WLAN (`ath11k_pci`) Live Scan:**
   - `ath11k_pci 0000:01:00.0: wcn6855 hw2.1`, `chip_id 0x12`, `board_id 0xff`, `soc_id 0x400c1211`, `fw_version 0x11088c35` (`WLAN.HSP.1.1-03125-QCAHSPSWPL_V1_V2_SILICONZ_LITE-3.6510.41`), `mhi0_IPCR` (`qcom_mhi_qrtr`) probed `0`, created `wlp1s0` (renamed from `wlan0`).
   - `ip link set wlp1s0 up` + `iw dev wlp1s0 scan` returned **`14` nearby 2.4 GHz APs** (`2412–2472 MHz`, `-50 dBm` to `-74 dBm`, public BSSIDs/SSIDs omitted from docs).
5. **Companion Bluetooth (`uart20` / `serial0-0` / `hci_uart_qca`):**
   - `894000.serial` (`ttyHS1`, `serial1` alias) + `hci_uart_qca` probed `0` (`QCA Product ID 0x13`, `SOC 0x400c1211`, `ROM 0x201`, uploaded `qca/wcnhpbtfw21.tlv` + `qca/wcnhpnv21g.bin`, build `BTFW.HSP.2.1.0-00660-USB_UART_PATCHZ-6`).
   - OTP BD address starts unconfigured (`00:00:00:00:5a:ad`, `DOWN RAW`); after `btmgmt public-addr <addr>`, `btmgmt power on`, and `btmgmt le on`, `hci0` is `UP RUNNING` (HCI/LMP 5.3) and `btmgmt find` discovers nearby BLE devices.

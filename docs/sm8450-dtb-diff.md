# SM8450 / realme GT 2 Pro (`RMX3300`) — Stock vs. Mainline DTB Diff Analysis (Issue #10)

## 1. Sources & Scope

- **Stock DTB (`dtb0`)**: `/tmp/stock_full.dts` (22,496 lines), byte-identical to DTB #0 extracted from `/home/gregor/mb009-build/rescue/stock-partitions/vendor_boot_a_A12.img`.
- **Mainline Baseline DTB**: `out/dist/sm8450-realme-gt2pro.dtb` (decompiled via `dtc -I dtb -O dts`: 6,446 lines), compiled from [`arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts`](../arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts) + `sm8450.dtsi` + `pm8350/b/c`, `pm8450`, `pmk8350`, `pmr735a` `.dtsi`.
- **Reported Live Device Properties (Android 12, slot `_a`)**:
  - `ro.boot.slot_suffix=_a`
  - `ro.boot.dtb_idx=0`
  - `ro.boot.dtbo_idx=2`
  - `ro.build.version.incremental=S.202206110251`
  - Note: `/proc/device-tree/` could not be read via `adb` in this session because the device is in bootloader fastboot (`18d1:d00d`, serial `b45e5986`) with a wedged USB endpoint.

---

## 2. Stock `vendor_boot` 4-FDT Chain & In-Place DTB#0 Hypothesis

The stock `vendor_boot_a_A12.img` (header v4, `dtb_size = 1972836` bytes) carries **four concatenated FDT blobs** in its DTB region:

| Index | Offset | Size (bytes) | `qcom,msm-id` | `qcom,board-id` | `model` | `compatible` |
|---|---|---|---|---|---|---|
| `dtb0` | `0` | `493518` | `<0x1c9 0x20000>` | `<0x0 0x0>` | `Qualcomm Technologies, Inc. Waipio v2 SoC` | `qcom,waipio` |
| `dtb1` | `493518` | `493086` | `<0x1c9 0x10000>` | `<0x0 0x0>` | `Qualcomm Technologies, Inc. Waipio SoC` | `qcom,waipio` |
| `dtb2` | `986604` | `493118` | `<0x1e2 0x20000>` | `<0x0 0x0>` | `Qualcomm Technologies, Inc. WaipioP v2 SoC` | `qcom,waipiop` |
| `dtb3` | `1479722` | `493114` | `<0x1e2 0x10000>` | `<0x0 0x0>` | `Qualcomm Technologies, Inc. WaipioP SoC` | `qcom,waipiop` |

**Core Hypothesis (Issue #10):**
1. Earlier tests (`vendor_boot-e2.img` and `test0-stock0-single-dtb`) used `tools/mkvendorboot_dtb_swap.py`, which replaced the entire `1,972,836`-byte 4-FDT region with a **single** FDT blob (`109,917` B for our DTB; `493,518` B for stock `dtb0`). Both failed (`DEAD`), including `test0-stock0-single-dtb` which used unmodified stock `dtb0`.
2. [`tools/mkvendorboot_dtb_inplace.py`](../tools/mkvendorboot_dtb_inplace.py) instead replaces only `dtb0` in-place and zero-pads its FDT `totalsize` from `109,917` to `493,518` bytes, keeping `dtb1..dtb3` at their exact stock offsets (`493518`, `986604`, `1479722`) and leaving `dtb_size` (`1972836`), `vendor_ramdisk` (`12615520` B), `vendor_ramdisk_table` (`108` B), and `vendor_bootconfig` (`85` B) byte-identical.
3. **Secondary risk even with valid 4-FDT layout**:
   - **Bootloader DTBO overlay (`ro.boot.dtbo_idx=2`)**: ABL applies a device-tree overlay from `dtbo` onto the selected base DTB. Stock `dtb0` contains `/__symbols__` and `/soc/...` paths (e.g., `/soc/pinctrl@f000000`), whereas our mainline DTB uses `/soc@0/...` (e.g., `/soc@0/pinctrl@f100000`) and omits `/__symbols__`. If `dtbo` index 2 fails to apply cleanly, ABL itself can abort before kernel entry.
   - **Stock 5.10 kernel (`boot_a_A12.img`) vs. Mainline 7.3 DTB**: Pairing the downstream A12 kernel with a mainline DTB (`E2`) tests ABL + early handoff, but the downstream 5.10 kernel drivers expect downstream compatibles (`qcom,waipio`, `qcom,waipio-gcc`, `qcom,msm-geni-console`, `qcom,spmi@c42d000`, `/soc/psci`, etc.) and will fail to probe core devices once the kernel executes.

---

## 3. Top-Level & Boot-Critical Node Comparison

Summary counts: Stock `dtb0` has **3,130** nodes (526 directly under `/soc`), while our DTB has **938** nodes (95 directly under `/soc@0`).

### 3.1 Root Properties & Board Identification

| Property | Stock (`dtb0`) | Mainline (`sm8450-realme-gt2pro.dtb`) | Impact / Notes |
|---|---|---|---|
| `model` | `"Qualcomm Technologies, Inc. Waipio v2 SoC"` | `"realme GT 2 Pro (RE547F, RMX3300/RMX3301)"` | Informational |
| `compatible` | `"qcom,waipio"` | `"realme,gt2pro", "qcom,sm8450"` | Downstream kernel uses `"qcom,waipio"` |
| `qcom,msm-id` | `<0x1c9 0x20000>` | `<0x1c9 0x20000>` | **Matches** (`dtb_idx=0` Waipio v2) |
| `qcom,board-id` | `<0x00 0x00>` | `<0x00 0x00>` | **Matches** |
| `interrupt-parent` | `<0x01>` (GICv3) | `<0x01>` (GICv3) | **Matches** |
| `#address-cells` / `#size-cells` | `<0x02>` / `<0x02>` | `<0x02>` / `<0x02>` | **Matches** |
| Top-level nodes only in Stock | `/ddr-regions`, `/sram@17D09400` (`scp-shmem@0`), `/idle-states`, `/soc`, `/__symbols__` | — | `/__symbols__` needed for DTBO if unresolved; `/soc` vs `/soc@0` |
| Top-level nodes only in Ours | `/clocks`, `/ete-0..7`, `/funnel-ete`, `/interconnect-0..1`, `/pmu`, `/psci`, `/opp-table-qup`, `/smp2p-*`, `/soc@0`, `/sound`, `/thermal-zones`, `/timer`, `/reboot-mode`, `/gpio-keys`, `/vph-pwr-regulator` | — | Mainline moves `psci`, `clocks`, `timer`, `pmu`, `smp2p-*`, `thermal-zones` out of `/soc` to `/` |

### 3.2 `/chosen`

- **Stock**:
  - `stdout-path = "/soc/qcom,qup_uart@99c000:115200n8";`
  - `bootargs = "console=ttyMSM0,115200n8 loglevel=6 kpti=0 log_buf_len=256K kernel.panic_on_rcu_stall=1 swiotlb=noforce loop.max_part=7 cgroup.memory=nokmem,nosocket pcie_ports=compat service_locator.enable=1 msm_rtb.filter=0x237 allow_mismatched_32bit_el0 cpufreq.default_governor=performance pelt=8 kasan=off rcupdate.rcu_expedited=1 rcu_nocbs=0-7 irqaffinity=0-3 ftrace_dump_on_oops pstore.compress=none fsa4480_i2c.async_probe=1 can.stats_timer=0";`
- **Ours**:
  - `stdout-path = "serial0:115200n8";` (`serial0 = "/soc@0/geniqup@9c0000/serial@99c000";`)
  - `bootargs = "earlycon=tty0 console=ttyMSM0,115200n8 console=ttyGS0 console=tty0 clk_ignore_unused pd_ignore_unused loglevel=7";`
  - Child node: `framebuffer@b8000000` (`compatible = "simple-framebuffer"`, `1080x2412`, `a8r8g8b8`).

### 3.3 `/memory`

- **Stock**: `device_type = "memory"; reg = <0x00 0x00 0x00 0x00>;`
- **Ours**: `device_type = "memory"; reg = <0x00 0x00 0x00 0x00>;` (matches; ABL populates actual DRAM banks).

### 3.4 `/reserved-memory` (52 Stock vs. 42 Ours)

Fixed static regions `0x80000000..0xe9b00000` largely align, with **critical exceptions**:

| Region / Node | Stock (`dtb0`) | Mainline (`sm8450-realme-gt2pro.dtb`) | Notes |
|---|---|---|---|
| `0x80640000..0x80800000` | Single `xbl_ramdump_region@80640000` (`0x1c0000`) | Split `memory@80640000` (`0x180000`) + `memory@807c0000` (`0x40000`) | Same span |
| `0x80900000` | `smem_region@80900000` (no `compatible`; referenced by `/soc/qcom,smem`) | `memory@80900000` (`compatible = "qcom,smem"`) | Binding difference |
| `0x9fd00000` | **Absent** in `/reserved-memory` (uses `/soc/qcom,rmtfs_sharedmem@0` dynamic UIO) | `memory@9fd00000` (`0x280000`, `qcom,rmtfs-mem`) | Inherited from `sm8450.dtsi` |
| `0xbb000000` | **Absent** in `/reserved-memory` | `memory@bb000000` (`0x5000000`) | Inherited from `sm8450.dtsi` (`ipa`/subsystem) |
| `0xb8000000` | **Absent** in base DTB (added in DTBO `waipio-sde-display`) | `splash_region` (`0xb8000000`, `0x2b00000`, `no-map`) | Intentional for `simpledrm` |
| `0xe0000000` | `qheebsp_reserved_region@e0000000` **size = `0x00`** | `memory@e0000000` **size = `0x600000`** | Potential ABL / hyp overlap |
| `0xe0b00000` | `trust_ui_vm_region@e0b00000` **size = `0x00`** | `memory@e0b00000` **size = `0x4af3000`** | Potential ABL / TZ-VM overlap |
| `0xe8000000` | Dynamic `ramoops_region` (`alloc-ranges`, `size = 0x240000`, `mem-type = 2`) | Fixed `ramoops@e8000000` (`0x280000`, `no-map`) | Gap `0xe5700000..0xe8800000` |
| Dynamic CMA/DMA pools (14 nodes) | `non_secure_display_region` (`0xa400000`), `demura_heap_region`, `va_md_mem_region`, `sp_region`, `user_contig_region`, `qseecom_region`, `qseecom_ta_region`, `cnss_wlan_region`, `audio_cma_region`, `cdsp_eva_region`, `adsp_heap_region`, `sdsp_region`, `linux,cma`, `mem_dump_region` | **Absent** | Needed only by downstream A12 drivers |

### 3.5 `/psci`, `/cpus`, and `/idle-states`

- **PSCI location**: Stock places `psci` at `/soc/psci` (`compatible = "arm,psci-1.0"`, `method = "smc"`, children `cpu-pd0..7`, `cluster-pd`). Mainline places `/psci` at root with `power-domain-cpu0..7`, `power-domain-cpu-cluster0`.
- **CPUs**:
  - Stock: `compatible = "qcom,kryo"`, `cpu-idle-states = <&silver-c4 / &gold-c4>`, `qcom,freq-domain = <0x06 idx 0x04>`.
  - Ours: `compatible = "qcom,kryo780"`, `qcom,freq-domain = <&cpufreq_hw idx>`, `clocks = <&cpufreq_hw idx>`.
- **Idle states**: Stock uses root `/idle-states/{silver-c4,gold-c4,cluster-d4,cluster-e3}`; mainline uses `/cpus/idle-states/{cpu-sleep-0-0,cpu-sleep-1-0}` and `/cpus/domain-idle-states/{cluster-sleep-0,cluster-sleep-1}` (identical `arm,psci-suspend-param` values `0x40000004`, `0x41000044`, `0x4100c344`).

### 3.6 `/soc` vs. `/soc@0` Subsystems

| Subsystem | Stock (`/soc`, 32-bit cells) | Mainline (`/soc@0`, 64-bit cells) | Notes |
|---|---|---|---|
| **Clocks** | `/soc/clocks/{xo_board,sleep_clk}` (`xo_board=0x493e000` = 76.8 MHz, `sleep_clk=0x7d00` = 32,000 Hz); `qcom,waipio-gcc`, `qcom,waipio-gpucc-v2`, `qcom,waipio-videocc`, `qcom,waipio-camcc-v2`, `qcom,waipio-dispcc`, `qcom,waipio-rpmh-clk` | `/clocks/{xo-board,sleep-clk}` (`xo-board=0x493e000`, `sleep-clk=0x7ffc` = 32,764 Hz); `qcom,gcc-sm8450`, `qcom,sm8450-gpucc`, `qcom,sm8450-videocc`, `qcom,sm8450-camcc`, `qcom,sm8450-dispcc` (`disabled`), `qcom,sm8450-rpmh-clk` | Same register bases (`0x100000`, `0x3d90000`, `0xaaf0000`, `0xade0000`, `0xaf00000`); different `compatible` strings |
| **Interconnects** | `qcom,waipio-{clk_virt,mc_virt,config_noc,system_noc,pcie_anoc,aggre1_noc,aggre2_noc,mmss_noc,gem_noc,nsp_noc,lpass_ag_noc}` | `qcom,sm8450-{clk-virt,mc-virt,config-noc,system-noc,pcie-anoc,aggre1-noc,aggre2-noc,mmss-noc,gem-noc,nsp-noc,lpass-ag-noc}` | Same register bases; `clk-virt`/`mc-virt` at `/` in mainline |
| **TLMM / Pinctrl** | `/soc/pinctrl@f000000`, `compatible = "qcom,waipio-pinctrl"`, `reg = <0xf000000 0x1000000>`, `qcom,gpios-reserved = <0x1c..0x1f 0x24..0x27>` | `/soc@0/pinctrl@f100000`, `compatible = "qcom,sm8450-tlmm"`, `reg = <0x0 0xf100000 0x0 0x300000>`, `gpio-reserved-ranges = <28 4>, <36 4>` | Reserved GPIOs match (28-31, 36-39); different node path & base offset |
| **GENI / UART** | `/soc/qcom,qupv3_0_geni_se@9c0000` (`ok`), `/soc/qcom,qup_uart@99c000` (`qcom,msm-geni-console`, `ok`), `hsuart0` at `0x894000` (`ok`) | `/soc@0/geniqup@9c0000` (`okay`), `/soc@0/geniqup@9c0000/serial@99c000` (`qcom,geni-debug-uart`, `okay`); `geniqup@8c0000`, `geniqup@ac0000` (`disabled`) | UART7 address (`0x99c000`) & IRQ (`0x260`) match |
| **USB** | `/soc/hsphy@88e3000` (`qcom,usb-hsphy-snps-femto`), `/soc/ssphy@88e8000` (`qcom,usb-ssphy-qmp-dp-combo`), `/soc/ssusb@a600000` (`qcom,dwc-usb3-msm` + `dwc3@a600000`, `otg`, `super-speed-plus`) | `/soc@0/phy@88e3000` (`qcom,sm8450-usb-hs-phy`, `okay`), `/soc@0/phy@88e8000` (`disabled`), `/soc@0/usb@a600000` (`qcom,sm8450-dwc3`, `peripheral`, `high-speed`, `okay`) | Same MMIO bases; mainline scoped to USB 2.0 peripheral |
| **UFS / MMC** | `ufshc@1d84000` (`disabled`, 3 reg ranges + `ufsphy_mem@1d87000`), `sdhci@8804000` (`disabled`) | `ufshc@1d84000` (`disabled`, splits `crypto@1d88000` ICE), `mmc@8804000` (`disabled`) | Both disabled in base DTB (enabled by DTBO / board DT) |
| **PMIC / SPMI / GLINK** | Dual SPMI buses `qcom,spmi@c42d000` (`bus-id=0`) & `qcom,spmi@c432000` (`bus-id=1`); `qcom,pmic_glink` + `qcom,pmic_glink_log` | Single SPMI `spmi@c400000` (`reg` spans `c400000`, `c500000`, `c440000`, `c4c0000`, `c42d000`) with `pmic@0,1,2,3,4,7`; no `pmic_glink` | Mainline omits `pmic_glink` / `pm8010` / `pmr735b` / `smb139x` |
| **RMTFS / SMEM / Firmware** | `/soc/qcom,smem` + `/reserved-memory/smem_region@80900000`; `/soc/qcom,rmtfs_sharedmem@0` (`qcom,sharedmem-uio`); `/firmware/{qcom_scm,qtee_shmbridge,qcom_smcinvoke,android}` | `/reserved-memory/memory@80900000` (`qcom,smem`); `/reserved-memory/memory@9fd00000` (`qcom,rmtfs-mem`); `/firmware/scm` (`qcom,scm-sm8450`) | Mainline uses upstream `qcom,smem` and `qcom,rmtfs-mem` reserved-memory bindings |

---

## 4. Unused/Extra Mainline Nodes vs. Nagara Inheritance

Inspection of [`arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts`](../arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts) confirms it does **not** `#include "sm8450-sony-xperia-nagara.dtsi"`, only `sm8450.dtsi` and the PMIC `.dtsi` files. However, `sm8450.dtsi` still leaves several nodes implicitly enabled (without `status = "disabled";`) that differ from or are absent on RMX3300:
- `clock-controller@3d90000` (`gpucc`), `clock-controller@aaf0000` (`videocc`), `clock-controller@ade0000` (`camcc`)
- `codec@31e0000`, `3200000`, `3220000`, `3240000` (LPASS audio macros) and `pinctrl@3440000` (`lpi_tlmm`)
- `gmu@3d6a000`, `crypto@1d88000`, `crypto@1dfa000`, `dma-controller@1dc4000`
- `coresight` nodes (`cti@*`, `funnel@*`, `replicator@*`, `stm@*`, `tmc@*`, `tpda@*`, `tpdm@*`, `ete-0..7`)
- `/reserved-memory/memory@9fd00000` (`qcom,rmtfs-mem`), `/reserved-memory/memory@bb000000`, and non-zero `memory@e0000000` (`0x600000`) / `memory@e0b00000` (`0x4af3000`).

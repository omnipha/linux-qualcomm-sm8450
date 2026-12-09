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

---

## 5. Stock `dtbo.img` Index 2 Overlay Compatibility Analysis

### 5.1 Stock `dtbo.img` Inspection & Target Entry

Inspection of `/tmp/stock_dtbo/dtbo.img` (DTBO header `magic = 0xd7b7ab1e`, `total_size = 10,734,028` bytes, 19 entries) confirms entry `2` (`dtbo_2.dtb`, offset `0x124770`, size `892,297` bytes, `sha256: 2463098cdc17497a8389fcc96da1db4abd550ab7e3ad5e336388a378ec5945e4`) corresponds to the realme GT 2 Pro (`ferrari` / `RE547F`, `ro.boot.dtbo_idx=2`):

- `model = "Qualcomm Technologies, Inc. Waipio MTP with PM8010,ferrari"`
- `compatible = "qcom,waipio-mtp", "qcom,waipio", "qcom,mtp"`
- `qcom,msm-id = <0x1c9 0x20000 0x1e2 0x20000 0x1c9 0x10000 0x1e2 0x10000>`
- `qcom,board-id = <0x10008 0x00>`
- `oplus,project-id = <0x216ac 0x547f>` (`136876`, `21631`)

### 5.2 Overlay Application Tests (`fdtoverlay`)

`dtbo_2.dtb` contains **125 fragments**, **0** `target-path` entries, and **120** external symbol references in `/__fixups__` (38 used as `fragment@N:target:0` targets and 82 used solely in property phandle fixups). Every fragment relies on base-DTB `/__symbols__` resolution:

| Base DTB | `fdtoverlay` Result | Observed Error / Behavior |
|---|---|---|
| Stock `dtb0` (`/tmp/stock_dtbs/stock_0.dtb`, 1,469 `/__symbols__`) | **`rc=0`** | Applies cleanly (`0` of 120 `__fixups__` missing; 112 resolve to `/soc/...`, 8 to `/soc`, `/cpus/cpu@{0,400,700}`, `/firmware`, `/reserved-memory`, `/reserved-memory/{video,adsp}_region@...`) |
| Mainline `out/dist/sm8450-realme-gt2pro.dtb` (no `-@`) | **`rc=1`** | Immediate `FDT_ERR_BADOFFSET`: `base blob does not have a '/__symbols__' node, make sure you have compiled the base blob with '-@' option` |
| Mainline DTS compiled with `dtc -@` (542 `/__symbols__`, `/tmp` test) | **`rc=1`** | Immediate `FDT_ERR_NOTFOUND` due to 102 unresolved symbols |

### 5.3 Symbol & Path Mismatch Breakdown (`18` matched / `102` missing)

Even when compiled with `dtc -@` (542 symbols total), only **18 of 120** `__fixups__` symbol names from `dtbo_2` exist in the mainline DTB, and even those 18 differ in node paths, `#address-cells`/`#size-cells`, or bindings:

- **18 matched symbol names (with structural path/binding differences)**:
  - `soc` -> `/soc@0` (64-bit cells) vs. Stock `/soc` (32-bit cells); 18 fragments target `soc` directly (e.g., `fragment@13`, `fragment@19`, `fragment@29`, `fragment@51`, `fragment@97`, `fragment@98`, `fragment@120`).
  - `tlmm` -> `/soc@0/pinctrl@f100000` vs. Stock `/soc/pinctrl@f000000` (90 fixup references).
  - `spmi_bus` -> `/soc@0/spmi@c400000` vs. Stock `/soc/qcom,spmi@c42d000` (8 `target` fragments; `fragment@0` adds `qcom,pmk8350@0`, whereas mainline already defines `pmk8350@0` via `pmk8350.dtsi`).
  - `reserved_memory` -> `/reserved-memory` (`fragment@99` adds `splash_region`, which is already defined in [`sm8450-realme-gt2pro.dts`](../arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts#L116-L120)).
  - `apps_rsc`, `video_mem`, `adsp_mem`, `mdss_mdp` (`display-controller@ae01000` vs. `qcom,mdss_mdp@ae00000`), `mdss_dsi0`, `mdss_dsi1`, `sdhc_2` (`mmc@8804000` vs. `sdhci@8804000`), `pm8350_{l5,l6,l7,l9,s12}`, `pm8350c_{l6,l11}`.
- **102 missing symbol names**:
  - **29 missing fragment `target` symbols**: `ufshc_mem`, `ufsphy_mem`, `usb0`, `usb2_phy0`, `firmware`, `qupv3_se4_i2c`, `qupv3_se9_i2c`, `qupv3_se13_i2c`, `qupv3_se14_i2c`, `cam_cci0`, `cam_cci1`, `i2c_freq_{100Khz,400Khz,1Mhz}_cci0`, `i2c_freq_{400Khz,1Mhz}_cci1`, `sde_dp`, `lpi_tlmm`, `lpass_cdc`, `spf_core_platform`, `dai_mi2s2`, `va_cdc_dma_0_tx`, `battery_charger`, `ucsi`, `fsa4480`, `wlan`, `thermal_zones`, `L1D`, `L3C`.
  - **73 remaining missing property-phandle symbols**: PMIC rail aliases (`BOB`, `S10B`, `L2C`, `L7C`, `L8C`, `L12C`, `L13C`, `L4H`), clock/GDSC/bus handles (`clock_camcc`, `clock_dispcc`, `cam_cc_titan_top_gdsc`, `gcc_ufs_phy_gdsc`, `qmp_aop`), CPU/thermal/GPU/subsystem handles (`CPU0`, `CPU4`, `CPU7`, `APC1_pause`, `cpu5..7_hotplug`, `msm_gpu`, `cdsp_sw`), and board pinctrl states (`ts_*`, `cam_sensor_*`, `nfc_*`, `spkr*_sd_n_*`, `sdc2_*`, `tert_mi2s_*`, `wcd938x_reset_*`).

**Conclusion (DTBO Hypothesis)**: Stock ABL selects `dtbo` index `2` based on board/project IDs and applies it onto the base DTB from `vendor_boot` prior to kernel handoff. Because our mainline DTB omits `/__symbols__` and uses upstream `/soc@0` node paths and labels rather than the 120 downstream symbol names expected by `dtbo_2`, stock ABL overlay application cannot succeed (`FDT_ERR_BADOFFSET` without `-@`, `FDT_ERR_NOTFOUND` even with `-@`). This is a primary candidate for pre-kernel boot failure on `E2` even after fixing the 4-FDT chain via `mkvendorboot_dtb_inplace.py`, and must be tested once fastboot USB access to `b45e5986` is restored.

---

## 6. Downstream Android 12 Kernel Compatibility Boundary (Separate from Issue #10)

Even if ABL completes DTB selection and DTBO overlay without aborting, pairing the unmodified stock Android 12 kernel (`boot_a_A12.img`, Linux 5.10 downstream) with an upstream Linux 7.3 mainline DTB hits a separate, non-DTBO compatibility boundary. Verified differences between `/tmp/stock_dtb0.dts` and our compiled mainline DTB (`out/dist/sm8450-realme-gt2pro.dtb`) include:

| Subsystem | Stock A12 DTB (`/tmp/stock_dtb0.dts`) | Mainline 7.3 DTB (`out/dist/sm8450-realme-gt2pro.dtb`) | Downstream Impact |
|---|---|---|---|
| Root `compatible` | `"qcom,waipio"` (L5) | `"realme,gt2pro", "qcom,sm8450"` (L8) | Downstream board/mach matching expects `qcom,waipio` |
| Serial / GENI UART | `compatible = "qcom,msm-geni-console"` under `/soc/qcom,qup_uart@99c000` (L10416) | `compatible = "qcom,geni-debug-uart"` under `/soc@0/geniqup@9c0000/serial@99c000` (L1549) | Downstream `msm_geni_serial` driver does not bind to `qcom,geni-debug-uart` |
| SPMI bus | `/soc/qcom,spmi@c42d000` (`spmi_bus` / `spmi0_bus`, L9708) | `/soc@0/spmi@c400000` (L3146) | Downstream SPMI/PMIC drivers probe `qcom,spmi@c42d000` binding and single-bus layout |
| PSCI | `/soc/psci` (`compatible = "arm,psci-1.0"`, L1172-1173) | Root `/psci` (`compatible = "arm,psci-1.0"`, L570-571) | Downstream SMP/idle setup checks `/soc/psci` |
| Clocks / TLMM | `qcom,waipio-gcc` (L761), `qcom,waipio-pinctrl` (L1477) | `qcom,gcc-sm8450` (L996), `qcom,sm8450-tlmm` (L3473) | Core clock and pinctrl drivers fail to probe on stock 5.10 kernel |

Per Issue #10 scope, we intentionally **do not** port mainline `sm8450-realme-gt2pro.dts` to downstream `qcom,waipio` bindings. Once slot `_b` control (`ctl-real-stock`) and in-place mainline DTB (`dtbtest-inplace-ourdtb`) are evaluated on hardware, the mainline DTB must be evaluated with a working mainline kernel (`Image.gz`), not only the downstream A12 kernel.

---

## 7. Hardware Slot `_b` Control Measurement (`ctl-real-stock`) & Test Log Audit

### 7.1 Invalidation of Earlier `test0`–`test2` Slot `_b` Runs

The first three `DEAD` entries in `out/dist/flash-test.log` are **invalid as slot `_b` stock controls** because all three flashed `/tmp/vendor_boot-stock0.img` (`13,123,584` B, `sha256: 97ecc46ffa857b3b68cfbb64df9cc88a45b2d9d25470b44261e025316625b4cd`), which contains only a **single** FDT blob (`dtb_size = 493518`) instead of the stock 4-FDT chain (`dtb_size = 1972836`):

- `test0-stock0-single-dtb` (`2026-12-06T13:42:48Z`): single-DTB by design (`DEAD`, `timeout_90s`, `PRE_SLOT=a`, `PRE_B_RETRY=7`).
- `test1-ctl-stock-unmodified` (`2026-12-06T17:22:21Z`): accidentally flashed the same single-DTB `/tmp/vendor_boot-stock0.img` (`DEAD`, `timeout_75s`, `PRE_SLOT=b`, `PRE_B_RETRY=6`).
- `test2-ctl-stock0-v2` (`2026-12-06T17:39:34Z`): again flashed `/tmp/vendor_boot-stock0.img` (`DEAD`, `timeout_75s`, `PRE_SLOT=b`, `PRE_B_RETRY=6`).

### 7.2 Real Full-Chain Stock Control (`ctl-real-stock`)

On `2026-12-06T17:50:46Z` (`18:50:46` CET), unit `b45e5986` (`RMX3300`, `RE547F`) was tested with byte-exact Android 12 stock images from slot `_a`:

- `boot_b`: `/home/gregor/mb009-build/rescue/stock-partitions/boot_a_A12.img` (`201,326,592` B, `sha256: a41f8e0749a3beccd725b27966321aa389473261d1d12cb559e726c7e1c9d6c1`)
- `vendor_boot_b`: `out/dist/vendor_boot-stock.img` (`201,326,592` B, `sha256: 9b5b31b8b5f30f04cae7f13a8110a128f648f226fce9d5c6c7f848ba9b3e472b`, full 4-FDT chain `dtb_size = 1972836`)
- Pre-flash bootloader state: `PRE_SLOT=a`, `PRE_A_OK=yes`, `PRE_B_RETRY=0`
- Flash & switch: `boot_b` (`5.322s` OKAY), `vendor_boot_b` (`5.243s` OKAY), `set_active b` (`0.069s` OKAY), `reboot` (`0.051s` OKAY)
- **Measured result**: **`RESULT=DEAD`**, `DETAIL=timeout_120s`, no USB enumeration (`lsusb` shows zero `22d9:*`, `18d1:*`, `05c6:9008`, or `05c6:900e` devices; unit remains unreachable without manual button/power-cycle recovery).

### 7.3 Root Cause: Slot `_b` Cross-Version Mismatch (`A15` vs. `A12`)

Per the device rollback history (`phone-second-life/devices/mb009/rollback-android12.md`), the test unit ran CN Android 15 (`RMX3300_15.0.0.110(CN01)`) on **slot `_b`** prior to the `2026-12-02` rollback, which installed CN Android 12 (`RMX3300_11_A.25`) onto **slot `_a`**. Consequently, the remaining `_b` partitions (`abl_b`, `xbl_b`, `tz_b`, `dtbo_b`, `vbmeta_b`, `vbmeta_system_b`, `vbmeta_vendor_b`, `super`/dynamic `_b` partitions, etc.) are still Android 15 and `slot-retry-count:b` was `0`.

Flashing only `boot_b` + `vendor_boot_b` with A12 stock images therefore cannot boot slot `_b`: **even the unmodified full-4-FDT stock control (`ctl-real-stock`) is `DEAD` on slot `_b`**. Because the unit did not re-enumerate on USB after `ctl-real-stock`, `dtbtest-inplace-ourdtb` (`out/dist/vendor_boot-dtbtest.img`, `sha256: 55fa6cec`) could not be executed in the same session, and a manual power-cycle/button recovery back to fastboot (and `fastboot set_active a`) is required before further hardware tests.

---

## 8. Schritt C: Hardware Flash & Measurement on Slot `_a` (Commit `b1e3421a8`, 2026-12-07)

On `2026-12-07T13:43:13Z` (`14:43:13` CET), unit `b45e5986` (`RMX3300`, `RE547F`) was reachable in real bootloader fastboot (`18d1:d00d`, `is-userspace: no`, `current-slot: a`, `slot-retry-count:a: 7`) and flashed with the commit `b1e3421a8` artifacts:

- `boot_a`: `out/dist/boot.img` (`9,318,400` B, `sha256: ed57519f29362a60a48aea9ae36cd7006840c7843930327b845de7f90f219e76`) — `Sending 'boot_a' (9100 KB) OKAY [0.336s]`, `Writing 'boot_a' OKAY [0.010s]`.
- `vendor_boot_a`: `out/dist/vendor_boot.img` (`14,602,240` B, `sha256: 332f25845e2fa88b424ba25fdb57cbce410837f7b81e38cac0748952b71417ac`) — `Sending 'vendor_boot' (14260 KB) OKAY [0.541s]`, `Writing 'vendor_boot' OKAY [0.069s]`.
- `fastboot -s b45e5986 set_active a` -> `OKAY [0.002s]`; immediate `getvar slot-retry-count:a` remained `7`.
- `fastboot -s b45e5986 reboot` at `2026-12-07T13:43:15Z` -> `OKAY [0.001s]`.

**Measured result (`2026-12-07T13:43:24Z` .. `13:44:56Z`, 92 s, 19 samples at ~5 s intervals):**
- **Result**: **`BOOTED_FASTBOOT_FALLBACK`** (kernel/Android did not boot; no `1d6b:0104` USB gadget, no `22d9`/`4ee9`, no `adb devices`, no `/dev/ttyACM*`).
- USB re-enumerated from `Bus 001 Device 025` to `Bus 001 Device 026: ID 18d1:d00d Google Inc. Xiaomi Mi/Redmi 2 (fastboot)` within 9 s (`13:43:24Z`) and remained in `b45e5986 fastboot` for the entire 92 s observation window.
- Post-measurement bootloader state: `current-slot: a`, `slot-retry-count:a: 7`, `slot-unbootable:a: no`, `slot-successful:a: no`, `is-userspace: no`.
- Raw log recorded in local `out/dist/flash-test.log` (`label=schritt-c-b1e3421a8`).

---

## 9. Isolation Test A: `out/dist/boot.img` + Stock `vendor_boot_a_A12.img` on Slot `_a` (2026-12-07)

On `2026-12-07T13:51:30Z` (`14:51:30` CET), unit `b45e5986` (`RMX3300`, `RE547F`) in bootloader fastboot (`18d1:d00d`, `is-userspace: no`, `current-slot: a`, `slot-retry-count:a: 7`, `unlocked: yes`) kept `boot_a = out/dist/boot.img` (`9,318,400` B, `sha256: ed57519f29362a60a48aea9ae36cd7006840c7843930327b845de7f90f219e76`) from Schritt C and had `vendor_boot` flashed with the byte-exact stock full dump `/home/gregor/mb009-build/rescue/stock-partitions/vendor_boot_a_A12.img` (`201,326,592` B, `sha256: 9b5b31b8b5f30f04cae7f13a8110a128f648f226fce9d5c6c7f848ba9b3e472b`):

- `fastboot -s b45e5986 flash vendor_boot /home/gregor/mb009-build/rescue/stock-partitions/vendor_boot_a_A12.img` -> `Sending 'vendor_boot' (196608 KB) OKAY [6.807s]`, `Writing 'vendor_boot' OKAY [0.356s]` (`Total time: 7.314s`).
- `fastboot -s b45e5986 set_active a` -> `OKAY [0.001s]`; `getvar slot-retry-count:a` remained `7`.
- `fastboot -s b45e5986 reboot` at `2026-12-07T13:51:39Z` -> `OKAY [0.001s]`.

**Measured result (`2026-12-07T13:51:43Z` .. `13:53:39Z`, 90 s loop + checks up to 115 s since reboot):**
- **Result**: **`DEAD`** (`no_fastboot_fallback_no_adb_no_usb_120s_after_reboot`).
- Unlike Schritt C (`out/dist/vendor_boot.img`, which returned to `18d1:d00d` fastboot within 9 s with `slot-retry-count:a: 7`), pairing `out/dist/boot.img` with stock `vendor_boot_a_A12.img` **did not trigger ABL fastboot fallback** — ABL accepted `out/dist/boot.img` and proceeded to boot the kernel, which hung/died before USB gadget initialization (`lsusb` showed zero `18d1:*`, `22d9:*`, `1d6b:0104`, or `05c6:*` devices; `adb devices` and `fastboot devices` empty).
- Post-reboot `slot-retry-count:a` could not be queried because the unit dropped off USB completely and requires manual button/power-cycle recovery back to fastboot.
- Raw log recorded in local `out/dist/flash-test.log` (`label=test-a-ourboot-stockvboot`).

**Byte-level `vendor_boot.img` vs. stock audit:**
- Direct comparison of `out/dist/vendor_boot.img` (`14,602,240` B) against the first `14,602,240` bytes of `vendor_boot_a_A12.img` confirms **0 differing bytes** in the header/page 0 (`[0..4096)`), `vendor_ramdisk`, `dtb1..dtb3`, `vendor_ramdisk_table`, and `vendor_bootconfig` — all `311,881` differing bytes lie strictly inside `dtb0` (`[12619776..13113294)`).
- `14,602,240` B is the exact page-aligned v4 payload size (`4096 + 12615680 + 1974272 + 4096 + 4096`); in `vendor_boot_a_A12.img`, the `AVB0` metadata block begins immediately at offset `14,602,240` (with `AVBf` footer at `201,326,528`). Thus the ABL fastboot fallback in Schritt C was triggered specifically by either the `dtb0` payload (e.g. `dtbo_2` overlay/path compatibility) or the missing `AVB0`/`AVBf` trailing structure on `vendor_boot_a`, not by header/ramdisk/table/bootconfig layout.

---

## 10. Stock-Framed `vendor_boot` Test (H1 Evaluation) & Step 3 Offline Analysis (2026-12-07)

### 10.1 Build & Byte Verification (`out/dist/vendor_boot-framed.img`)

To isolate Hypothesis **H1** (missing `AVB0`/`AVBf` footer on `out/dist/vendor_boot.img`), `out/dist/vendor_boot-framed.img` (`201,326,592` B, `sha256: 2f151572e894b0ae87ec6e03251a547c89880fa96f569c9b39e1653ac784f8ac`) was constructed from a byte-exact copy of `/home/gregor/mb009-build/rescue/stock-partitions/vendor_boot_a_A12.img` (`201,326,592` B, `sha256: 9b5b31b8b5f30f04cae7f13a8110a128f648f226fce9d5c6c7f848ba9b3e472b`), replacing **only** `dtb0` `[12619776..13113294)` with `out/dist/sm8450-realme-gt2pro.dtb` zero-padded to `493,518` B (`sha256: 7c9a4d569d6d80f8d6a1e5cc7d7e7e3afdad28e9c73fb0a7f81fac3fff5460a0`):

- **Full-image byte diff vs. stock**: exactly `311,881` differing bytes, all within `[12619789..13113292]` (strictly inside `dtb0`); `0` differing bytes anywhere outside `[12619776..13113294)`.
- **Tail & AVB framing**: `[14602240..201326528)` and `[201326528..201326592)` are byte-identical to stock (`AVB0` at `14,602,240`; `AVBf` at `201,326,528`).
- **Offline DTBO check**: `fdtoverlay -i out/dist/sm8450-realme-gt2pro.dtb -o /tmp/merged.dtb /tmp/dtbo_ferrari.dtb` -> `rc=0`; `fdtoverlay` on the padded `493,518` B `dtb0` slice -> `rc=0`.

### 10.2 Hardware Flash & 120 s Measurement (`label=framed-vendor-boot`)

On `2026-12-07T15:22:26Z` (`16:22:26` CET), unit `b45e5986` (`RMX3300`, `RE547F`) in bootloader fastboot (`current-slot: a`, `slot-retry-count:a: 7`, `boot_a` keeping `out/dist/boot.img` `sha256: ed57519f...`) was flashed with `out/dist/vendor_boot-framed.img`:

- `fastboot -s b45e5986 flash vendor_boot out/dist/vendor_boot-framed.img` -> `Sending 'vendor_boot' (196608 KB) OKAY [6.151s]`, `Writing 'vendor_boot' OKAY [0.345s]`, `Total time: 6.648s`.
- `fastboot -s b45e5986 set_active a` -> `OKAY [0.001s]`; `slot-retry-count:a: 7`.
- `fastboot -s b45e5986 reboot` at `15:22:35Z` -> `OKAY [0.001s]`.
- **120 s measurement (`15:22:40Z` .. `15:24:36Z`, 5 s polling)**:
  - **Result**: **`BOOTED_FASTBOOT_FALLBACK`** (H1 **falsified**).
  - At `t=10s` (`15:22:45Z`), USB re-enumerated directly into `Bus 001 Device 028: ID 18d1:d00d Google Inc. Xiaomi Mi/Redmi 2 (fastboot)` (`b45e5986 fastboot`) and stayed there for the entire `121` s window (`ADB_SEEN=0`, `GADGET_SEEN=0`, `TTY_SEEN=0`).
  - Post-measurement bootloader state (`15:24:36Z`): `current-slot: a`, `slot-retry-count:a: 7` (no increment), `slot-unbootable:a: no`, `slot-successful:a: no`, `is-userspace: no`.
  - Raw log recorded in local `out/dist/flash-test.log` (`label=framed-vendor-boot`).

### 10.3 Step 3 Offline Header, DTB & DTBO Analysis (H2)

Because `vendor_boot-framed.img` differs from booting stock `vendor_boot_a_A12.img` **only** in `dtb0` `[12619776..13113294)` (and the resulting SHA-256 mismatch against the stock `AVB0` hash descriptor), offline checks were recorded in `out/dist/vendor_boot.abgleich.txt`:

1. **Header `[0..4096)` byte-by-byte & field-by-field vs. stock**:
   - `0` differing bytes across `[0..4096)` between stock `vendor_boot_a_A12.img`, `out/dist/vendor_boot-framed.img`, and `out/dist/vendor_boot.img` (`header_size = 2128`, trailing `[2128..4096)` all-zero in all three).
   - Every v4 field matches identically: `magic = VNDRBOOT`, `header_version = 4`, `page_size = 4096`, `kernel_addr = 0x8000`, `ramdisk_addr = 0x1000000`, `vendor_ramdisk_size = 12615520`, `cmdline = 'video=vfb:640x400,bpp=32,memsize=3072000 msm_geni_serial.con_enabled=0 bootconfig'`, `tags_addr = 0x100`, `name = ''`, `dtb_size = 1972836`, `dtb_addr = 0x1f00000`, `vendor_ramdisk_table_size = 108`, `vendor_ramdisk_table_entry_num = 1`, `vendor_ramdisk_table_entry_size = 108`, `vendor_bootconfig_size = 85` (`dtbo_size` is N/A in `vendor_boot` v4).
2. **`/chosen` & `/chosen/bootargs` structural check**:
   - `out/dist/sm8450-realme-gt2pro.dtb` contains `/chosen` with `bootargs = "earlycon=tty0 console=ttyMSM0,115200n8 console=ttyGS0 console=tty0 clk_ignore_unused pd_ignore_unused loglevel=7";`, `stdout-path = "serial0:115200n8";`, and `framebuffer@b8000000`. Stock `dtb0` contains `/chosen` with `bootargs` and `stdout-path = "/soc/qcom,qup_uart@99c000:115200n8";` (so `/chosen/bootargs` is not missing).
3. **DTBO Entry 2 (`dtbo_idx=2`) / `qcom,board-id` / `qcom,pmic-id` & post-overlay structure (Open Hypothesis H2)**:
   - Base `out/dist/sm8450-realme-gt2pro.dtb` has `qcom,msm-id = <0x1c9 0x20000>` and `qcom,board-id = <0x00 0x00>` (no root `qcom,pmic-id`), matching stock `dtb0`.
   - DTBO Entry 2 (`/tmp/dtbo_ferrari.dtb`) has `qcom,msm-id = <0x1c9 0x20000 0x1e2 0x20000 0x1c9 0x10000 0x1e2 0x10000>`, `qcom,board-id = <0x10008 0x00>`, `qcom,pmic-id = <0x2f 0x00 0x00 0x00 0x00 0x00 0x00 0x00 0x41 0x41>`, `qcom,pmic-id-size = <0x0a>`, and `oplus,project-id = <0x216ac 0x547f>`.
   - Although `fdtoverlay` returns `rc=0` on both raw and padded `dtb0`, **Hypothesis H2** remains open: ABL may reject the merged DTB after applying `dtbo_idx=2` (e.g., `qcom,board-id` `<0x00 0x00>` vs `<0x10008 0x00>` / `qcom,pmic-id` validation, missing `/ddr-regions` node populated by ABL, `/soc@0` 64-bit cells vs stock `/soc` 32-bit cells, `dtbo-stubs` nodes, or FDT `totalsize = 493518` padding beyond `off_strings + size_strings = 159964`). Separately, stock `vendor_boot_a_A12.img` carries an `AVB0` HashDescriptor at `14,602,240` for stock payload digest `f6d393ff...` (vs. `332f2584...` in `vendor_boot-framed.img`), though unlocked ABL booted `out/dist/boot.img` without an `AVB0` footer in Test A.

---

## 11. `dtb0` Stock-Control Test (H2 Confirmation & Hardware Blocker, 2026-12-07)

### 11.1 `dtb0` Extraction, Byte-Diff & Control Image (`out/dist/vendor_boot-stockdtb0.img`)

- **Extracted stock `dtb0` (`out/dist/dtb0-stock.bin`)**: `[12619776..13113294)` (`493,518` B, `sha256: 82489ec3ef922807b6f50330dfc009e6f225394449dbb250f97a6e609b2bb49d`) from `/home/gregor/mb009-build/rescue/stock-partitions/vendor_boot_a_A12.img` (`201,326,592` B, `sha256: 9b5b31b8b5f30f04cae7f13a8110a128f648f226fce9d5c6c7f848ba9b3e472b`).
- **Byte diff vs. padded `dtb0` slice in `out/dist/vendor_boot-framed.img`** (`493,518` B, `sha256: 7c9a4d569d6d80f8d6a1e5cc7d7e7e3afdad28e9c73fb0a7f81fac3fff5460a0`):
  - `311,881 / 493,518` differing bytes across `58,583` contiguous ranges (`[13..493517)` relative to `dtb0`, i.e., `[12619789..13113293)` in image).
  - Stock `dtb0` FDT header: `totalsize = 493518`, `off_dt_struct = 56`, `size_dt_struct = 449580`, `off_dt_strings = 449636`, `size_dt_strings = 43882` (`used_end = 493518`).
  - Framed `dtb0` FDT header: `totalsize = 493518`, `off_dt_struct = 56`, `size_dt_struct = 147704`, `off_dt_strings = 147760`, `size_dt_strings = 12204` (`used_end = 159964`, followed by `333,554` bytes of zero padding).
- **Control image (`out/dist/vendor_boot-stockdtb0.img`)**: byte-exact copy of `vendor_boot_a_A12.img` with `[12619776..13113294)` replaced by `out/dist/dtb0-stock.bin` (`201,326,592` B, `sha256: 9b5b31b8b5f30f04cae7f13a8110a128f648f226fce9d5c6c7f848ba9b3e472b`, **`0` differing bytes** vs. stock).
- **Offline `fdtoverlay` & `fdtget` check (`dtb0-stock.bin` + `/tmp/dtbo_ferrari.dtb`)**:
  - `fdtoverlay` -> `rc=0`.
  - `/chosen:bootargs = "console=ttyMSM0,115200n8 ..."`, `/chosen:stdout-path = "/soc/qcom,qup_uart@99c000:115200n8"`, `/:qcom,board-id = <0 0>`, `/:qcom,msm-id = <457 131072>`, `/:oplus,project-id = FDT_ERR_NOTFOUND` (same `0 0` / `457 131072` / missing `oplus,project-id` as `fdtoverlay` on `out/dist/sm8450-realme-gt2pro.dtb`).

### 11.2 Hardware Flash & 120 s Measurement (`label=dtb0-stock-control`)

On `2026-12-07T15:44:48Z` (`16:44:48` CET), unit `b45e5986` (`RMX3300`, `RE547F`) in bootloader fastboot (`18d1:d00d`, `is-userspace: no`, `unlocked: yes`, `current-slot: a`, `slot-retry-count:a: 7`, `boot_a` keeping `out/dist/boot.img` `sha256: ed57519f...`) was flashed with `out/dist/vendor_boot-stockdtb0.img`:

- `fastboot -s b45e5986 flash vendor_boot out/dist/vendor_boot-stockdtb0.img` -> `Sending 'vendor_boot' (196608 KB) OKAY [6.870s]`, `Writing 'vendor_boot' OKAY [0.384s]`, `Total time: 7.406s`.
- `fastboot -s b45e5986 set_active a` -> `OKAY [0.002s]`; `slot-retry-count:a: 7`.
- `fastboot -s b45e5986 reboot` at `15:44:57Z` -> `OKAY [0.001s]`.
- **120 s measurement (`15:45:01Z` .. `15:46:57Z`, 5 s polling)**:
  - **Result**: **`DEAD`** (`no_fastboot_fallback_no_adb_no_usb_120s_after_reboot`).
  - `FASTBOOT_SEEN=0`, `ADB_SEEN=0`, `GADGET_SEEN=0`, `TTY_SEEN=0`, `QCOM_SEEN=0`.
  - Host `journalctl -k` USB history: `16:22:35` (`15:22:35Z`) disconnect dev 27 -> `16:22:40` (`15:22:40Z`) re-enumerate `18d1:d00d` (`b45e5986`) dev 28 -> `16:44:57` (`15:44:57Z`) `usb 1-1: USB disconnect, device number 28`, with **no** subsequent USB enumeration.
  - Raw log recorded in local `out/dist/flash-test.log` (`label=dtb0-stock-control`).

### 11.3 Conclusion & Next Step

1. **Test logic & `dtb0` isolation confirmed**: replacing `dtb0` with `out/dist/dtb0-stock.bin` (`vendor_boot-stockdtb0.img`) eliminated the 10 s ABL fastboot fallback seen with `vendor_boot-framed.img` (`2f151572...`) and reproduced the Test A kernel-boot path (`DEAD` before USB init with `boot_a = out/dist/boot.img`). Thus ABL's rejection in `vendor_boot-framed.img` is caused strictly by the `dtb0` window `[12619776..13113294)` (either its DTB content under H2 or the mismatch against the stock `AVB0` hash descriptor at `14,602,240` covering `[0..14602240)`).
2. **Hardware blocker (`Schritt 2` deferred)**: because the control probe entered the kernel-boot path and died before USB initialization, unit `b45e5986` is offline (`DEAD`) and post-reboot `slot-retry-count:a` could not be read. Manual button/power-cycle recovery back to bootloader fastboot (`18d1:d00d`) is required before running `Schritt 2` (binary slicing of `dtb0`, max 4 flash cycles) and checking whether `slot-retry-count:a` changed.

---

## 12. Display-Konsole & Kernel-Bringup-Debug (Hypothese H3 & Offline-Analysen, 2026-12-07)

### 12.1 Hypothese H3 — `splash_region`, `simple-framebuffer` und `/chosen` (`dtc`-Vergleich)

Decompilation via `dtc -I dtb -O dts` across stock `dtb0` (`/tmp/stock_dtb0.dtb`, `493,518` B, 22,496 DTS lines), our DTB (`out/dist/sm8450-realme-gt2pro.dtb`, `160,024` B after cmdline rebuild, 7,762 DTS lines), and the ferrari DTBO (`/tmp/dtbo_ferrari.dtb`, `892,297` B, 17,446 DTS lines) confirms:

| Node / Property | Stock `dtb0` (`/tmp/stock_dtb0.dtb`) | Mainline DTB (`out/dist/sm8450-realme-gt2pro.dtb`) | Ferrari Overlay (`/tmp/dtbo_ferrari.dtb`) |
|---|---|---|---|
| `/chosen/stdout-path` | `"/soc/qcom,qup_uart@99c000:115200n8"` | `"serial0:115200n8"` | absent |
| `/chosen/bootargs` | `"console=ttyMSM0,115200n8 loglevel=6 ..."` | `"earlycon=tty0,115200n8 console=tty0 console=ttyMSM0,115200n8 console=ttyGS0 ignore_loglevel loglevel=8 initcall_debug printk.time=1 clk_ignore_unused pd_ignore_unused nokaslr"` | absent |
| `/chosen/framebuffer@b8000000` (`simple-framebuffer`) | **absent** | **present** (`compatible = "simple-framebuffer"`, `reg = <0x00 0xb8000000 0x00 0x2b00000>`, `width = <0x438>` = 1080, `height = <0x96c>` = 2412, `stride = <0x10e0>` = 4320, `format = "a8r8g8b8"`) | **absent** |
| `/reserved-memory` | 52 child nodes (`hyp_region@80000000` .. `mem_dump_region`); **no `splash_region`** | 42 child nodes including `splash_region` (`reg = <0x00 0xb8000000 0x00 0x2b00000>`, `label = "cont_splash_region"`, `no-map`) and `ramoops@e8000000` | `fragment@99` (`target = <&reserved_memory>`) adds `splash_region` (`reg = <0x00 0xb8000000 0x00 0x2b00000>`, `label = "cont_splash_region"`) |
| `/__symbols__` | `1,469` symbols (no `splash_memory`, no `framebuffer0`) | `544` symbols (`splash_memory = "/reserved-memory/splash_region"`, `framebuffer0 = "/chosen/framebuffer@b8000000"`) | `splash_memory = "/fragment@99/__overlay__/splash_region"` |

**Result & Options (H3):**
- Stock `dtb0` itself contains neither `splash_region` nor `simple-framebuffer`, yet `/tmp/dtbo_ferrari.dtb` `fragment@99` injects `splash_region` into `/reserved-memory` whenever the overlay is applied (verified by `fdtoverlay -i /tmp/stock_dtb0.dtb -o /tmp/stock_merged.dtb /tmp/dtbo_ferrari.dtb`, `rc=0`).
- Removing `splash_region` from our base DTB alone is therefore insufficient as long as ABL applies `dtbo_ferrari` (`dtbo_idx=2`): `fragment@99` re-creates `/reserved-memory/splash_region`.
- Options for controlling display handoff on `sm8450-realme-gt2pro.dtb`:
  1. Keep `/chosen/framebuffer@b8000000` (`simple-framebuffer`) so `simpledrm` + `fbcon` can take over the continuous-splash buffer (`0xb8000000`, `0x2b00000`) when ABL leaves the display pipe active.
  2. Omit `splash_region` **and** `framebuffer0` in a base DTB **without** overlay application (or with a modified/disabled `fragment@99` if DTBO is ever customized — noting `dtbo` is a guarded partition and must not be flashed without owner approval), or omit `reserved_memory` from `/__symbols__` if avoiding `fragment@99` (which would also block `fragment@31` targeting `reserved_memory`).

### 12.2 Kernel Cmdline Rebuild, Header v4 Verification & Display-Console Flash Test (`label=display-console`)

- **Updated cmdline** in [`arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts`](../arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts#L67), [`arch/arm64/configs/omnipha_sm8450_defconfig`](../arch/arm64/configs/omnipha_sm8450_defconfig#L45), and [`build-gt2pro.sh`](../build-gt2pro.sh#L121):
  ```
  earlycon=tty0,115200n8 console=tty0 console=ttyMSM0,115200n8 console=ttyGS0 ignore_loglevel loglevel=8 initcall_debug printk.time=1 clk_ignore_unused pd_ignore_unused nokaslr
  ```
- **Build & header v4 verification** (`./build-gt2pro.sh`, `Image.gz` + `mkbootimg --header_version 4`):
  - `out/dist/Image.gz`: `8,270,910` B (`sha256: cd67fd11049b41f9aba54b76feb67133ce6d27ff369d2afd072d54f9e0a8a0ab`).
  - `out/dist/boot.img`: `9,314,304` B (`sha256: 06ae3cb79562e816cf7be0673851c40ce1c01db80cf677a37c34b49a7433040a`).
  - Binary header check (`boot_img_hdr_v4`): `magic = b'ANDROID!'`, `header_version@40 = 4`, `header_size@20 = 1584`, `kernel_size@8 = 8270910` (`== Image.gz`), `ramdisk_size@12 = 1034649`, `cmdline@44` exact match.
- **Hardware Flash & 120 s Measurement (`2026-12-07T16:00:12Z` .. `16:02:22Z`, `b45e5986`, slot `_a`):**
  - Pre-flash: `pgrep -a -x fastboot` empty, `current-slot: a`, `slot-retry-count:a: 7`, `unlocked: yes`, `is-userspace: no`.
  - Flashed `boot_a` = `out/dist/boot.img` (`0.494s` OKAY) + `vendor_boot_a` = byte-exact stock `/home/gregor/mb009-build/rescue/stock-partitions/vendor_boot_a_A12.img` (`201,326,592` B, `sha256: 9b5b31b8...`, `6.956s` OKAY), `set_active a` (`0.001s` OKAY, `slot-retry-count:a: 7`), `reboot` at `16:00:21Z` (`0.001s` OKAY).
  - **USB/Host Measurement (121 s, 24 samples at 5 s intervals)**: **`RESULT=DEAD`** (`FASTBOOT_SEEN=0`, `ADB_SEEN=0`, `GADGET_SEEN=0`, `TTY_SEEN=0`, `QCOM_SEEN=0`); `journalctl -k`: `Dez 07 17:00:21 vmware007 kernel: usb 1-1: USB disconnect, device number 29` with no subsequent USB enumeration.
  - **Display status**: Physical display output cannot be observed from the host; owner visual check / photo is required to determine whether kernel text appeared on the screen or only the realme logo remained visible. Raw log in local `out/dist/flash-test.log` (`label=display-console`).

### 12.3 Offline Display-Console & DTB Variant Verification (Aufgabe 3)

1. **`fdtoverlay` on rebuilt DTB (`out/dist/sm8450-realme-gt2pro.dtb` + `/tmp/dtbo_ferrari.dtb`)**:
   - `fdtoverlay -i out/dist/sm8450-realme-gt2pro.dtb -o /tmp/merged.dtb /tmp/dtbo_ferrari.dtb` -> **`rc=0`**.
   - Verified in `/tmp/merged.dtb` via `fdtget`: `/chosen:bootargs` retains the full updated cmdline (`earlycon=tty0,115200n8 ... nokaslr`), `/reserved-memory/splash_region` (`label = "cont_splash_region"`, `reg = <0x0 0xb8000000 0x0 0x2b00000>`) is present, and `/chosen/framebuffer@b8000000:compatible = "simple-framebuffer"` is preserved.
2. **Second DTB variant without `splash_region` and without `/chosen/framebuffer@b8000000` (`/tmp/nosplash.dtb`, `159,590` B)**:
   - Compiled with `dtc -@` from `sm8450-realme-gt2pro.dts` minus `framebuffer@b8000000` and `splash_region` (leaving only `stdout-path` + `bootargs` in `/chosen`).
   - `fdtoverlay -i /tmp/nosplash.dtb -o /tmp/nosplash_merged.dtb /tmp/dtbo_ferrari.dtb` -> **`rc=0`** (`1,001,323` B).
   - Verified in `/tmp/nosplash_merged.dtb`: `fragment@99` re-injects `/reserved-memory/splash_region` (`reg = <0x0 0xb8000000 0x0 0x2b00000>`, `label = "cont_splash_region"`), `/chosen:bootargs` stays intact, and `/chosen/framebuffer@b8000000` remains absent (`FDT_ERR_NOTFOUND`).
3. **Kernel framebuffer/DRM config check** (`arch/arm64/configs/omnipha_sm8450_defconfig` & `out/.config`):
   - Enabled (`=y`): `CONFIG_FB=y` (defconfig L370 / `.config` L3370), `CONFIG_FRAMEBUFFER_CONSOLE=y` (L779 / L3428), `CONFIG_FRAMEBUFFER_CONSOLE_DETECT_PRIMARY=y` (L780 / L3430), `CONFIG_DRM_SIMPLEDRM=y` (L369 / L3346), `CONFIG_VT_CONSOLE=y` (L782 / L2148).
   - Disabled: `# CONFIG_DRM_MSM is not set` (`.config` L3290) and all `CONFIG_DRM_PANEL_*` panel drivers are unset (`.config` L3296–L3330, L3352). Consequently, `simple-framebuffer` (`simpledrm` + `fbcon`) is the only active display-console driver path in this kernel; note also that stock `vendor_boot` (`dtb0` + `dtbo_ferrari`) does not statically contain a `/chosen/framebuffer@*` node (ABL must inject it at runtime, or an accepted mainline DTB must carry `framebuffer@b8000000`).
4. **RAM base confirmation**:
   - Both stock `dtb0` and `out/dist/sm8450-realme-gt2pro.dtb` set `/memory` to `reg = <0x00 0x00 0x00 0x00>` for ABL population.
   - Physical RAM base `0x80000000` (not `0xa0000000` from `sm8450.dtsi`) is confirmed by commit `706087b00` and `phone-second-life/devices/mb009/README.md` (`hyp_region@80000000` .. `qtee_region@e9b00000` in live FDT `/sys/firmware/devicetree/base`).

---

## 13. Display-Konsole nach mb005-Muster (`label=fb-console`, 2026-12-07)

### 13.1 Offline-Belegarbeit: DTS-Labels, `splash_region`-Test & Kconfig-Prüfung

1. **Verifizierte `sm8450.dtsi`-Bezeichner für `framebuffer0`** (`arch/arm64/boot/dts/qcom/sm8450.dtsi`):
   - Provider: `&dispcc` (`dispcc: clock-controller@af00000`, L3690) und `&gcc`.
   - Power-Domain: `<&dispcc MDSS_GDSC>` (L3333).
   - Alle 9 Clocks aus dem mb005-Muster (`sm8250-oneplus-instantnoodlep.dts`) existieren 1:1 in `sm8450.dtsi`:
     - `<&dispcc DISP_CC_MDSS_AHB_CLK>` (L3335, L3360, L3532)
     - `<&gcc GCC_DISP_HF_AXI_CLK>` (L3336, L3358, L3533)
     - `<&gcc GCC_DISP_SF_AXI_CLK>` (L3337, L3359)
     - `<&dispcc DISP_CC_MDSS_VSYNC_CLK>` (L3363, L3371)
     - `<&dispcc DISP_CC_MDSS_MDP_CLK>` (L3338, L3362)
     - `<&dispcc DISP_CC_MDSS_BYTE0_CLK>` (L3528)
     - `<&dispcc DISP_CC_MDSS_BYTE0_INTF_CLK>` (L3529)
     - `<&dispcc DISP_CC_MDSS_PCLK0_CLK>` (L3530)
     - `<&dispcc DISP_CC_MDSS_ESC0_CLK>` (L3531)
   - Zusätzlich in [`arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts`](../arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts): `stdout-path` auf `"framebuffer0"` umgestellt (mit Beibehaltung von `console=ttyMSM0,115200n8` in `bootargs`) und `&dispcc` von `status = "disabled"` auf `status = "okay"` gesetzt, damit `simpledrm` nicht durch ein deaktiviertes `dispcc` im `-EPROBE_DEFER` hängen bleibt.

2. **`splash_region`-Entfernung & `fdtoverlay`-Rückholtest**:
   - `splash_memory: splash_region` wurde aus `/reserved-memory` in [`arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts`](../arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts) entfernt (`fdtget -l out/dist/sm8450-realme-gt2pro.dtb /reserved-memory` listet nur noch `ramoops@e8000000`, kein `splash_region`).
   - `fdtoverlay -i out/dist/sm8450-realme-gt2pro.dtb -o /tmp/merged.dtb /tmp/dtbo_ferrari.dtb` → **`rc=0`**.
   - **Belegter Befund (`splash_region` = ja)**: `fdtget -l /tmp/merged.dtb /reserved-memory` zeigt erneut `splash_region` (`reg = <0x0 0xb8000000 0x0 0x2b00000>`, `label = "cont_splash_region"`), weil `dtbo_ferrari` `fragment@99` (`target = <&reserved_memory>`) den Knoten wieder injiziert. Außerdem bleiben `/chosen/stdout-path = "framebuffer0"`, `/chosen/framebuffer@b8000000` (inkl. `clocks` + `power-domains`) und `/soc@0/clock-controller@af00000` (`status = "okay"`) in `/tmp/merged.dtb` erhalten.

3. **Kconfig-Prüfung (`omnipha_sm8450_defconfig` & `out/.config`)**:
   - Geprüft in `drivers/gpu/drm/msm/Kconfig`, `drivers/gpu/drm/panel/Kconfig` und `drivers/video/fbdev/Kconfig`:
     - Existieren: `CONFIG_DRM_MSM` (L3), `CONFIG_DRM_MSM_KMS` (L63, `def_bool n`), `CONFIG_DRM_MSM_KMS_FBDEV` (L74, `def_bool DRM_FBDEV_EMULATION`), `CONFIG_DRM_MSM_MDSS` (L79, `bool`), `CONFIG_DRM_PANEL` (`drivers/gpu/drm/panel/Kconfig:2`, `bool`).
     - Existiert **nicht**: `CONFIG_FB_SIMPLE_FRAMEBUFFER` (in `drivers/video/fbdev/Kconfig:1762` existiert nur `config FB_SIMPLE`, das `depends on !DRM_SIMPLEDRM` hat und damit bei aktivem `CONFIG_DRM_SIMPLEDRM=y` nicht aktivierbar ist) → weggelassen.
   - Falle bei `CONFIG_DRM_MSM=y`: `CONFIG_QCOM_OCMEM` (`drivers/soc/qcom/Kconfig:73`) steht auf `default m if ARCH_QCOM`, und `DRM_MSM` hat `depends on QCOM_OCMEM || QCOM_OCMEM=n`. Ohne explizites `# CONFIG_QCOM_OCMEM is not set` stuft `olddefconfig` `CONFIG_DRM_MSM` auf `=m` herunter. Mit `# CONFIG_QCOM_OCMEM is not set` und `CONFIG_DRM_MSM=y` in [`arch/arm64/configs/omnipha_sm8450_defconfig`](../arch/arm64/configs/omnipha_sm8450_defconfig) bestätigt `out/.config`:
     - `CONFIG_DRM_MSM=y`, `CONFIG_DRM_MSM_KMS=y`, `CONFIG_DRM_MSM_MDSS=y`, `CONFIG_DRM_MSM_KMS_FBDEV=y`, `CONFIG_DRM_PANEL=y`, `CONFIG_DRM_SIMPLEDRM=y`, `CONFIG_FB=y`, `CONFIG_FRAMEBUFFER_CONSOLE=y`, `CONFIG_FRAMEBUFFER_CONSOLE_DETECT_PRIMARY=y`, `CONFIG_VT=y`, `CONFIG_VT_CONSOLE=y`.

### 13.2 Build-, Header-v4- & Hardware-Messung (`label=fb-console`)

- **Build (`./build-gt2pro.sh`) & Header-v4-Prüfung**:
  - `out/dist/Image`: `20,695,048` B (`sha256: a8022b3f5df18af5b60ed7ba6e37cb66cca3ab23c4a016e854bbdc9161221dd2`).
  - `out/dist/Image.gz`: `8,788,022` B (`sha256: cd5272615a2b86752c4e168aeccab1c3c48ab818b69cdad13f0ffd091532e93d`).
  - `out/dist/sm8450-realme-gt2pro.dtb`: `159,950` B (`sha256: 7e119f9af8f93214e1c82c34936081569ed25aa11ad993ba0cee7bcd2e406926`, mit `dtc -@`).
  - `out/dist/boot.img`: `9,830,400` B (`sha256: 8a4774d882ba4194ef09bb4b849596cf928ebf489d16b6a7af13f59e4d9e754d`).
  - Binäre Header-Prüfung: `magic = b'ANDROID!'`, `header_version@40 = 4`, `header_size@20 = 1584`, `kernel_size@8 = 8,788,022` (`== Image.gz`), `ramdisk_size@12 = 1,034,649`, Kernel-Bereich `0x8000..0x869836` (`< 0x1000000`, kein Kernel/Ramdisk-Overlap), `cmdline@44 = 'earlycon=tty0,115200n8 console=tty0 console=ttyMSM0,115200n8 console=ttyGS0 ignore_loglevel loglevel=8 initcall_debug printk.time=1 clk_ignore_unused pd_ignore_unused nokaslr'`.
- **Hardware-Flash & 120-s-Messung (`2026-12-07T16:23:32Z` .. `16:25:43Z`, `b45e5986`, Slot `_a`)**:
  - Vorprüfung: `pgrep -a -x fastboot` leer, `is-userspace: no`, `product: taro`, `unlocked: yes`, `current-slot: a`, `slot-retry-count:a: 7` (`< 8`).
  - Geflasht: `boot` = `out/dist/boot.img` (`0.531s` OKAY), `vendor_boot` = byte-exakter Stock `/home/gregor/mb009-build/rescue/stock-partitions/vendor_boot_a_A12.img` (`201,326,592` B, `sha256: 9b5b31b8b5f30f04cae7f13a8110a128f648f226fce9d5c6c7f848ba9b3e472b`, `7.323s` OKAY), `set_active a` (`0.032s` OKAY), `reboot` (`16:23:41Z`, `0.051s` OKAY).
  - **Ergebnis (122 s, 5-s-Takt)**: `DETECTED=none`, `FASTBOOT_SEEN=0`, `ADB_SEEN=0`, `GADGET_SEEN=0`, `TTY_SEEN=0`, `QCOM_SEEN=0`; `journalctl -k`: `Dez 07 17:23:41 vmware007 kernel: usb 1-1: USB disconnect, device number 30` (keine erneute USB-Enumeration). Rohlog in `out/dist/flash-test.log` (`label=fb-console`).
  - **Hinweis**: Da `vendor_boot` per Vorgabe byte-exakter Stock blieb (weil `out/dist/vendor_boot.img` unter H2 noch in Fastboot zurückfällt), bootete der Kernel (`CONFIG_DRM_MSM=y`, `CONFIG_DRM_SIMPLEDRM=y`) gegen das Stock-`dtb0` + `dtbo_ferrari` (ohne `framebuffer@b8000000` im Basis-DTB). Physische Display-Ausgabe (Text vs. nur realme-Logo) erfordert Owner-Sichtprüfung vor Ort sowie ggf. Tasten-Recovery zurück in Fastboot (`18d1:d00d`).

---

## 14. Pstore-/Ramoops-Analyse & Hardware-Probe (cont10, `label=pstore-readback`, 2026-12-07)

### 14.1 Stock-DTB/`bootargs` vs. Mainline-DTS/Kconfig (`ramoops` / `pstore`)

1. **Stock `dtb0` (`/tmp/stock_dtb0.dtb`) & `dtbo_ferrari` (`/tmp/dtbo_ferrari.dtb`)**:
   - `/reserved-memory/ramoops_region` existiert in Stock `dtb0` (`dtc -I dtb -O dts /tmp/stock_dtb0.dtb`):
     - `compatible = "ramoops";`
     - `alloc-ranges = <0x00 0x00 0xffffffff 0xffffffff>;` (dynamische Allokation ohne festes `reg` und ohne `no-map`)
     - `size = <0x00 0x240000>;` (`2,25` MiB)
     - `pmsg-size = <0x200000>;` (`2` MiB)
     - `console-size = <0x40000>;` (`256` KiB)
     - `mem-type = <0x02>;` (`MEM_TYPE_NORMAL`, gecacht)
     - **kein `record-size`** (Stock nutzt `console-ramoops-0` und `pmsg-ramoops-0`, keine `dmesg-ramoops-*`-Zone).
   - Stock `/chosen/bootargs`: `console=ttyMSM0,115200n8 loglevel=6 ... ftrace_dump_on_oops pstore.compress=none ...`
   - `/tmp/dtbo_ferrari.dtb` enthält keinen `ramoops`-Knoten.

2. **Mainline-DTS (`arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts` L129–136) & Kconfig (`out/.config`)**:
   - `/reserved-memory/ramoops@e8000000` in unserem DTS / `out/dist/sm8450-realme-gt2pro.dtb`:
     - `compatible = "ramoops";`
     - `reg = <0x0 0xe8000000 0x0 0x280000>;` (`2,5` MiB fest)
     - `record-size = <0x40000>;` (`256` KiB)
     - `console-size = <0x40000>;` (`256` KiB — ausreichend für `initcall_debug`)
     - `pmsg-size = <0x200000>;` (`2` MiB)
     - `no-map;` (`mem-type` weggelassen → Default `0` = write-combined)
     - `dump_oops` / `max-reason`: `no-dump-oops` und `max-reason` nicht gesetzt → [`fs/pstore/ram.c`](../fs/pstore/ram.c#L675-L678) setzt `pdata->max_reason = KMSG_DUMP_OOPS` (entspricht `dump_oops=1`).
   - Kconfig (`arch/arm64/configs/omnipha_sm8450_defconfig` & `out/.config`):
     - `CONFIG_PSTORE=y`, `CONFIG_PSTORE_RAM=y`, `CONFIG_PSTORE_CONSOLE=y`, `CONFIG_PSTORE_PMSG=y`, `# CONFIG_PSTORE_COMPRESS is not set`, `# CONFIG_PSTORE_BLK is not set`, `CONFIG_PSTORE_DEFAULT_KMSG_BYTES=10240`.
     - Ein eigenes Kconfig-Symbol `CONFIG_PSTORE_RECORD_BACKEND` existiert in `fs/pstore/Kconfig` (Linux 7.3) nicht; das Backend stellt `CONFIG_PSTORE_RAM=y` (`ramoops`).

3. **Architektur-Hinweis für den Stock-Readback**:
   - Solange `vendor_boot` byte-exakt Stock (`vendor_boot_a_A12.img`) ist, erhält unser Kernel vom ABL das **Stock-`dtb0`** (nicht `sm8450-realme-gt2pro.dtb`) und nutzt daher `/reserved-memory/ramoops_region` (`alloc-ranges`, `size=0x240000`, `console-size=0x40000`, `pmsg-size=0x200000`, `mem-type=2`, `record-size=0`).
   - In Linux 7.3 wird der Plattform-Device-Eintrag für `/reserved-memory/ramoops_region` erst in `of_platform_default_populate_init()` (`arch_initcall_sync`, [`drivers/of/platform.c`](../drivers/of/platform.c#L566-L573)) angelegt. Stirbt unser Kernel davor, oder vergibt `memblock_phys_alloc_range` in 7.3 eine andere physische Adresse als im Stock-5.10-Kernel, oder löscht der harte PMIC-Reset beim Tasten-Recovery den DRAM, bleibt `/sys/fs/pstore/` nach dem Stock-Boot leer.

### 14.2 Hardware-Flash & 120-s-Messung (`label=pstore-readback`)

- **Pre-Flash (`2026-12-07T17:17:41Z`, Unit `b45e5986`, Slot `_a`)**:
  - `pgrep -a -x fastboot` leer, `current-slot: a`, `slot-retry-count:a: 7` (`< 8`), `slot-unbootable:a: no`, `slot-successful:a: no`, `unlocked: yes`, `is-userspace: no`, `product: taro`.
  - `out/dist/boot.img`: `9,830,400` B (`sha256: 80354e7c45f951cd3dfe2397038624410d36be31019f23d4574d30905c36ebea`), `header_version@40 = 4`, `kernel_size@8 = 8,788,289`, `ramdisk_size@12 = 1,034,649`, `cmdline@44 = 'earlycon=tty0,115200n8 console=tty0 console=ttyMSM0,115200n8 console=ttyGS0 ignore_loglevel loglevel=8 initcall_debug printk.time=1 clk_ignore_unused pd_ignore_unused nokaslr'`.
- **Flash & Reboot**:
  - `boot_a` = `out/dist/boot.img` (`0.528s` OKAY), `vendor_boot_a` = Stock `vendor_boot_a_A12.img` (`sha256: 9b5b31b8b5f30f04cae7f13a8110a128f648f226fce9d5c6c7f848ba9b3e472b`, `7.409s` OKAY), `set_active a` (`0.031s` OKAY), `reboot` (`0.051s` OKAY).
- **120-s-Messung (`17:17:49Z` .. `17:19:52Z`, 24 Samples im 5-s-Takt)**:
  - **`RESULT=DEAD`** (`DETECTED=none`, `FASTBOOT_SEEN=0`, `ADB_SEEN=0`, `GADGET_SEEN=0`, `TTY_SEEN=0`, `QCOM_SEEN=0`).
  - `journalctl -k`: `Dez 07 18:17:51 vmware007 kernel: usb 1-1: USB disconnect, device number 31` (danach keine USB-Enumeration). Rohlog in `out/dist/flash-test.log` (`label=pstore-readback`).
- **Blocker vor Schritt 5 (Stock-Kernel-Rückflash & Pstore-Readback)**:
  - Da der Kernel im `DEAD`-Zustand ohne Fastboot-Fallback hängt, ist `fastboot` für Schritt 5 (`flash boot boot_a_A12.img` → Android booten → `/sys/fs/pstore/` auslesen) ohne physische Tasten-Recovery (`Vol+ + Power` bis schwarz, dann `Vol−` laut `devices/mb009/tastenkombis-usb-modes.md`) nicht erreichbar.

### 14.3 Stock-Rückflash & Pstore-Readback-Versuch (cont10b, `label=pstore-readback-2`, 2026-12-07)

- **Ausgangslage & Pre-Flash (`17:52Z`, Unit `b45e5986`, Slot `_a`)**:
  - `pgrep -a -x fastboot` leer, `fastboot -s b45e5986 devices` → `b45e5986 fastboot`, `slot-retry-count:a: 7` (`< 8`), `current-slot: a`, `is-userspace: no`, `unlocked: yes`.
- **Stock-Kernel-Flash & Reboot (`boot_a` only; `vendor_boot_a` unverändert Stock)**:
  - `boot_a` = `/home/gregor/mb009-build/rescue/stock-partitions/boot_a_A12.img` (`201,326,592` B, `sha256: a41f8e0749a3beccd725b27966321aa389473261d1d12cb559e726c7e1c9d6c1`) → `OKAY` (`7.260s`); `getvar partition-size:boot_a` = `0xC000000`, `partition-type:boot_a` = `raw`.
  - `set_active a` → `OKAY` (`0.032s`), `reboot` → `OKAY` (`0.051s`).
- **Android-Boot & USB-Übergang (Unit `b45e5986` lebt in Stock-Android, aber ohne ADB-Interface)**:
  - `t=15s` (`17:52:41Z` / `18:52:37` lokal): `22d9:2769` (`WAIPIO-MTP _SN:B45E5986`), `adb devices` meldete kurzzeitig `b45e5986 device`.
  - `t=20s` (`18:52:42` lokal): `22d9:2769` trennte noch vor dem `adb shell`-Abruf, wechselte `18:52:43..44` kurz auf `22d9:2766` (RNDIS) und blieb ab `18:52:45` auf `18d1:4ee8` (`Google Inc. Nexus/Pixel Device (MIDI)`, `Product: WAIPIO-MTP _SN:B45E5986`, `SerialNumber: b45e5986`).
  - `lsusb -d 18d1:4ee8 -v`: exponiert ausschließlich `bInterfaceClass 1 Audio / Control Device` + `MIDI Streaming` — **kein ADB-Interface**. `adb devices` (auch nach `adb kill-server`) leer; `out/dist/pstore-readback.log` enthielt daher nur `adb: device 'b45e5986' not found` und wurde nicht als Readback gewertet. Rohlog in `out/dist/flash-test.log` (`label=pstore-readback-2`).
- **Kritischer Hinweis für den nächsten Schritt (NICHT neu starten!)**:
  - Stock-Android läuft aktuell auf dem Gerät. Ein Reboot würde `console-ramoops-0` mit dem Console-Log des aktuell laufenden Stock-Boots überschreiben.
  - Statt Reboot muss am laufenden Gerät der Screen entsperrt bzw. in den Entwickleroptionen / der USB-Benachrichtigung USB-Debugging / Dateiübertragung aktiviert werden, sodass `b45e5986` wieder im ADB erscheint und `/sys/fs/pstore/` direkt ausgelesen werden kann.

---

## 15. DTB-Fehlerstellenkatalog & Hypothese H6 (cont11, 2026-12-07)

### 15.1 Hypothese H6 — Offline-Prüfung (`compatible`, `model`, `qcom,pmic-id`)

Offline-Abgleich zwischen `/tmp/stock_dtb0.dts` (`493,518` B, `22,496` DTS-Zeilen), `/tmp/dtbo_ferrari.dts` (Entry 2) und unserem aktuellen DTB (`out/dist/sm8450-realme-gt2pro.dtb`, `159,950` B, `7,756` dekompilierte DTS-Zeilen):

| Property / Pfad | Stock `dtb0` (`/tmp/stock_dtb0.dts`) | Ferrari DTBO (`/tmp/dtbo_ferrari.dts`) | Unser DTB (`sm8450-realme-gt2pro.dtb`) | Befund H6 |
|---|---|---|---|---|
| `/` `model` | `"Qualcomm Technologies, Inc. Waipio v2 SoC"` (L4) | `"Qualcomm Technologies, Inc. Waipio MTP with PM8010,ferrari"` (L7) | `"realme GT 2 Pro (RE547F, RMX3300/RMX3301)"` | Abweichend |
| `/` `compatible` | `"qcom,waipio"` (L5) | `"qcom,waipio-mtp", "qcom,waipio", "qcom,mtp"` (L8) | `"realme,gt2pro", "qcom,sm8450"` | **H6-Hauptverdacht**: ABL prüft `"qcom,waipio"` statt `"qcom,sm8450"` |
| `/` `qcom,msm-id` | `<0x1c9 0x20000>` (L6) | `<0x1c9 0x20000 0x1e2 0x20000 0x1c9 0x10000 0x1e2 0x10000>` | `<0x1c9 0x20000>` | Identisch |
| `/` `qcom,board-id` | `<0x00 0x00>` (L10) | `<0x10008 0x00>` | `<0x00 0x00>` | Identisch |
| `/` `qcom,pmic-id` | **nicht vorhanden** (`grep -n 'pmic-id' /tmp/stock_dtb0.dts` leer, `FDT_ERR_NOTFOUND`) | `<0x2f 0x00 0x00 0x00 0x00 0x00 0x00 0x00 0x41 0x41>` (`qcom,pmic-id-size = <0x0a>`, L4–5) | nicht vorhanden | Base-DTB im Stock hat **kein** `qcom,pmic-id` (nur DTBO) |
| `/chosen/stdout-path` | `"/soc/qcom,qup_uart@99c000:115200n8"` | — | `"framebuffer0"` | Bleibt für unseren Kernel erhalten |
| `/chosen/bootargs` | A12-Cmdline | — | `earlycon=tty0 ... console=tty0 console=ttyMSM0,115200n8 ... initcall_debug ... nokaslr` | Bleibt für unseren Kernel erhalten |

Hinweis zur Mainline-Kernel-Verträglichkeit von `compatible = "qcom,waipio"` (ohne `"qcom,sm8450"`): Im Linux-7.3-Tree prüfen nur vier optionale Treiber direkt auf Root-`compatible = "qcom,sm8450"` ([`drivers/cpufreq/cpufreq-dt-platdev.c`](../drivers/cpufreq/cpufreq-dt-platdev.c#L187), [`drivers/soc/qcom/qcom_pd_mapper.c`](../drivers/soc/qcom/qcom_pd_mapper.c#L662), [`drivers/soc/qcom/ubwc_config.c`](../drivers/soc/qcom/ubwc_config.c#L163), [`drivers/misc/fastrpc.c`](../drivers/misc/fastrpc.c#L2527)). Core-Arm64-Init, GICv3, Timer, PSCI, GCC/DISPCC, TLMM, SPMI, RPMh, GENI-UART, DWC3-USB, `simpledrm` und `ramoops` binden ausschließlich über Subnode-`compatible`-Strings und benötigen Root-`"qcom,sm8450"` nicht für den Early-Boot.

### 15.2 Vollständiger DTB-Subsystem-Abgleich (Stock `dtb0` + `dtbo_ferrari` vs. Mainline)

Auswertung per `dtc -I dtb -O dts` über `/tmp/stock_dtb0.dts` (`3,130` Knoten), `/tmp/stock_merged.dts` (`dtb0` + `dtbo_ferrari`, `4,355` Knoten) und unseren DTB (`1,040` Knoten):

#### 1. `regulator` / PMIC (SPMI, `pm8350`, `pm8350b`, `pm8350c`, `pm8450`, `pmr735a/b`, `pmk8350`, `pm8010`)

| Bereich / Node | Stock (`dtb0` / `stock_merged`) | Unser DTB (`sm8450-realme-gt2pro.dtb`) | Mainline-Bedarf & Kernel-Treiber |
|---|---|---|---|
| **SPMI-Bus** | Dual-Bus `/soc/qcom,spmi@c42d000` (`bus-id=0`) + `@c432000` (`bus-id=1`) + `qcom,pmic_glink` (`spmi_glink_debug`) | Konsolidierter Bus `/soc@0/spmi@c400000` (`qcom,spmi-pmic-arb`) | Upstream-Treiber (`drivers/spmi/spmi-pmic-arb.c`) nutzt konsolidierte 5-Regionen-Map (`sm8450.dtsi`) |
| **PMIC-Knoten am SPMI** | `pmk8350@0`, `pm8350@1`, `pm8350c@2`, `pm8350b@3`, `pmr735a@4`, `pmr735b@5`, `pm8450@7`, `pm8010i@8`, `pm8010j@9` (im DTBO) | `pmk8350@0`, `pm8350@1`, `pm8350c@2`, `pm8350b@3`, `pmr735a@4`, `pm8450@7` (fehlend: `pmr735b@5`, `pm8010@8/9`) | `pm8350b@3` nur für PON/ADC/GPIO (`drivers/pinctrl/qcom/pinctrl-spmi-gpio.c`); `pmr735b.dtsi` + `pm8010.dtsi` erst für Kamera/Audio/Modem nötig (P2) |
| **RPMh-Regulatoren (VRM)** | 41 aktive VRM-Rails inkl. `pm8350b_l1` (`1.2–1.296 V`), `pmr735b_l1/l2/l4/l5/l6`, `pm8350_l5/l6_{ao,so}`, `pm8350c_bob` (`3.008–3.96 V`) | 40 RPMh-Rails (`pm8350`, `pm8350c`, `pm8450`, `pmr735a`, `vreg_bob`), **ohne `pm8350b_l1` und `pmr735b_*`** | [`drivers/regulator/qcom-rpmh-regulator.c`](../drivers/regulator/qcom-rpmh-regulator.c#L1390-L1874) unterstützt `pm8350b_vreg_data` (`ldo1`) und `pmr735b_vreg_data`; `pm8350b_l1` ist in P2 zu ergänzen (`_ao`/`_so` in Mainline nicht nötig) |
| **RPMh-ARC-Level-Regulatoren** | 17 `qcom,rpmh-arc-regulator`-Nodes (`pm8350_s5_level`, `pm8350_l8_level`, `pm8350c_s2/s4/s6_*`, `pm8450_s2/s4/s6/l1_*`) | Ersetzt durch `/soc@0/rsc@17a00000/power-controller` (`qcom,sm8450-rpmhpd`) | Mainline verwendet [`drivers/pmdomain/qcom/rpmhpd.c`](../drivers/pmdomain/qcom/rpmhpd.c) statt ARC-Regulatoren |
| **`regulator-*`-Flags & Display-Regler** | DTBO fügt `display_panel_avdd` (`qti-regulator-fixed`, `regulator-boot-on`) sowie `pm8350b` `amoled` (`ibb`, `ab`, `oledb`, `regulator-allow-set-load`) hinzu; `pm8350c_bob` ohne `initial-mode` | `vph_pwr` hat `regulator-always-on; regulator-boot-on;`; `pm8350*_ldo*` haben `regulator-initial-mode = <RPMH_REGULATOR_MODE_HPM>` (`vreg_bob` `AUTO`), `pmr735a_*` ohne `initial-mode` | Für Early-Boot reicht `vph_pwr` + genutzte LDOs (`pm8350_l2/l5`, `pm8350c_l1`); Panel-AMOLED-Regler (`ibb/ab/oledb` / `display_panel_avdd`) werden erst für natives `DRM_MSM`-Panel (P2) gebraucht |

#### 2. `clocks` / `power-domains` je Node

| Subsystem / Node | Stock (`dtb0`) | Unser DTB | Mainline-Bedarf & Kernel-Treiber |
|---|---|---|---|
| **Core Clocks** | `/soc/clocks/{xo_board=76.8MHz, sleep_clk=32000Hz}`, `qcom,waipio-{gcc,rpmh-clk,aoss-qmp}` | `/clocks/{xo-board=76.8MHz, sleep-clk=32764Hz}`, `qcom,gcc-sm8450`, `qcom,sm8450-rpmh-clk`, `qcom,sm8450-aoss-qmp` | P1-Pflicht über [`drivers/clk/qcom/gcc-sm8450.c`](../drivers/clk/qcom/gcc-sm8450.c) und [`drivers/clk/qcom/clk-rpmh.c`](../drivers/clk/qcom/clk-rpmh.c); `sleep-clk` Abweichung (32000 vs 32764 Hz) ist Downstream-Rundung |
| **GDSC / Power-Domains** | 21 eigenständige `/soc/qcom,gdsc@*`-Nodes + `/soc/psci/{cpu-pd0..7,cluster-pd}` | GDSCs in Clock-Controllern (`#power-domain-cells = <1>` an `gcc`, `dispcc`, `gpucc`, `videocc`, `camcc`), `rpmhpd`, `/psci/power-domain-cpu*` | Mainline nutzt integrierte Clock-Controller-GDSCs + [`drivers/pmdomain/qcom/rpmhpd.c`](../drivers/pmdomain/qcom/rpmhpd.c) |
| **`dispcc` (`af00000`) & `framebuffer0`** | `qcom,waipio-dispcc` (`ok`); `framebuffer0` fehlt im Stock-DTB | `qcom,sm8450-dispcc` (`status = "okay"`); `framebuffer0` mit 9 `dispcc`/`gcc`-Clocks und `power-domains = <&dispcc MDSS_GDSC>` | P1 für Display-Konsole via [`drivers/clk/qcom/dispcc-sm8450.c`](../drivers/clk/qcom/dispcc-sm8450.c) + [`drivers/gpu/drm/sysfb/simpledrm.c`](../drivers/gpu/drm/sysfb/simpledrm.c) |
| **`gpucc` (`3d90000`), `videocc` (`aaf0000`), `camcc` (`ade0000`), LPASS-Makros (`31e0000..3240000`)** | Aktiviert für A12-Subsysteme | In `sm8450.dtsi` implizit `okay` (ohne Firmware/Consumers) | [`drivers/clk/qcom/gpucc-sm8450.c`](../drivers/clk/qcom/gpucc-sm8450.c), [`videocc-sm8450.c`](../drivers/clk/qcom/videocc-sm8450.c), [`camcc-sm8450.c`](../drivers/clk/qcom/camcc-sm8450.c) proben passiv; erst mit GPU/Video/Cam-Nutzung relevant (P2) |
| **`gcc` Parent-Clock-Referenz `usb3_phy_wrapper_gcc_usb30_pipe_clk`** | `ssphy@88e8000` ist `ok` | `gcc` referenziert `<&usb_1_qmpphy QMP_USB43DP_USB3_PIPE_CLK>`, obwohl `usb_1_qmpphy` `disabled` ist | Unkritisch (P3): `gcc-sm8450.c` meldet fehlende optionale Parent-Clock nur als unregistriert, da `usb_1` `qcom,select-utmi-as-pipe-clk` nutzt |

#### 3. `interrupts` / `interrupt-parent`

| Controller / Node | Stock (`dtb0`) | Unser DTB | Mainline-Bedarf & Kernel-Treiber |
|---|---|---|---|
| **GICv3 & PDC** | `/soc/interrupt-controller@17100000` (`arm,gic-v3`, `3` cells), `/soc/interrupt-controller@b220000` (`qcom,pdc`, `2` cells) | Identisch unter `/soc@0/` (`qcom,sm8450-pdc`, `qcom,pdc`) | P1-Basis (`drivers/irqchip/irq-gic-v3.c`, `drivers/irqchip/qcom-pdc.c`) vollständig vorhanden |
| **TLMM / SPMI-GPIO / IPCC / SMP2P** | `qcom,waipio-pinctrl` (`2` cells), `qcom,ipcc` (`3` cells), `spmi@c42d000` (`4` cells), `smp2p-*` | `qcom,sm8450-tlmm` (`2` cells), `pm8350/b/c/8450/pmk8350/pmr735a` GPIOs (`2` cells), `qcom,sm8450-ipcc` (`3` cells), `smp2p-*` | Vorhanden (`drivers/pinctrl/qcom/pinctrl-sm8450.c`, `pinctrl-spmi-gpio.c`); `smp2p-dsps` heißt in Mainline `smp2p-slpi` |
| **Peripheral-IRQs (UART7 / USB / UFS)** | UART7 GIC_SPI `608` (`0x260`); USB `dwc3` GIC_SPI `133, 130, 131` + PDC `14, 15, 17`; UFS GIC_SPI `265` (`0x109`) | Identische IRQ-Nummern in `sm8450.dtsi` | P1 (`uart7`, `usb_1`) stimmt 1:1 |

#### 4. `pinctrl`-Zustände (USB / UFS / Display / UART / Keys)

| Subsystem | Stock (`stock_merged`) | Unser DTB | Mainline-Bedarf & Kernel-Treiber |
|---|---|---|---|
| **UART7 (`99c000`)** | `qupv3_se7_2uart_active` (`gpio26`, `gpio27`, `qup7`, `drive-strength=2`, `bias-disable`) | `qup_uart7_rx` (`gpio26`) + `qup_uart7_tx` (`gpio27`, `qup7`, `drive-strength=2`, `bias-disable`) | P1 für serielle Konsole (`drivers/tty/serial/qcom_geni_serial.c`) — identisch |
| **USB (`a600000` / `88e8000`)** | `usb_phy_ps` (`gpio91`, `usb_phy`) am `ssphy@88e8000` + `pm8350` `usbtemp_{l,r}_gpio_default`; HS-PHY ohne Pinmux | Keine TLMM-Pinctrl an `usb_1` / `usb_1_hsphy` | Für USB 2.0 HS-Peripheral (P1) nicht nötig (`drivers/phy/qualcomm/phy-qcom-snps-femto-v2.c`); `gpio91` (SS-Mux) erst für USB3/Type-C (P2) |
| **UFS (`1d84000`)** | `reset-gpios = <&tlmm 210 GPIO_ACTIVE_LOW>` (kein TLMM-Pinctrl-Block nötig) | `ufs_mem_hc` `disabled` (ohne `reset-gpios` in `sm8450-realme-gt2pro.dts`) | Für Initramfs-Boot P2; für Rootfs-Zugriff über [`drivers/ufs/host/ufs-qcom.c`](../drivers/ufs/host/ufs-qcom.c) nötig (`gpio210` aktiv low) |
| **Display (`ae00000`)** | `pmx_sde` (`gpio3` Reset, `gpio4` Secondary), `pmx_sde_te` (`gpio86`/`87` `mdp_vsync`), `display_gpio_regulator@1` Pin | Nur `simple-framebuffer` (`framebuffer0`) ohne Panel-/TE-Pinctrl | P1-`simpledrm` nutzt vorinitialisiertes Panel ohne GPIO-Toggle; für natives [`drivers/gpu/drm/msm/msm_drv.c`](../drivers/gpu/drm/msm/msm_drv.c) (P2) nötig |
| **Keys** | `gpio_keys`: PM8350 GPIO 6 (`KEY_VOLUMEDOWN` = `0x72`) | `pm8350_gpios` `gpio6` (`vol_down_n`) + `pon_pwrkey` + `pon_resin` (`KEY_VOLUMEUP`) | P2/P3 vorhanden |

#### 5. `phy` / `usb` / `ufs` / `i2c` / `spi`

| Subsystem | Stock (`stock_merged`) | Unser DTB | Mainline-Bedarf & Kernel-Treiber |
|---|---|---|---|
| **USB-Controller (`a600000`)** | `qcom,dwc-usb3-msm` + `dwc3@a600000`, `dr_mode="otg"`, `qcom,ucsi-glink` (`pmic_glink`) | `qcom,sm8450-dwc3` mit `dr_mode="peripheral"`, `maximum-speed="high-speed"`, `phys=<&usb_1_hsphy>`, **aber `usb-role-switch;` und `ports` aus `sm8450.dtsi` geerbt** | **P1-Risiko** in [`drivers/usb/dwc3/dwc3-qcom.c`](../drivers/usb/dwc3/dwc3-qcom.c#L686-L699) und [`drivers/usb/dwc3/core.c`](../drivers/usb/dwc3/core.c#L95): Bei gesetztem `usb-role-switch` ohne Type-C-Switch (`pmic_glink`/`ucsi`) sollte `usb-role-switch` per `/delete-property/` entfernt werden, bis `pmic_glink` + `ucsi_glink` (P2: [`drivers/soc/qcom/pmic_glink.c`](../drivers/soc/qcom/pmic_glink.c), [`drivers/usb/typec/ucsi/ucsi_glink.c`](../drivers/usb/typec/ucsi/ucsi_glink.c)) verdrahtet sind |
| **USB PHYs (`88e3000`, `88e8000`)** | `hsphy` (`qcom,usb-hsphy-snps-femto`, `ok`) + `ssphy` (`qcom,usb-ssphy-qmp-dp-combo`, `ok`, Init-Sequenz) | `usb_1_hsphy` (`okay`, `pm8350_l5`, `pm8350c_l1`, `pm8350_l2`); `usb_1_qmpphy` `disabled` | P1-Gadget läuft mit [`drivers/phy/qualcomm/phy-qcom-snps-femto-v2.c`](../drivers/phy/qualcomm/phy-qcom-snps-femto-v2.c); USB3/DP braucht [`phy-qcom-qmp-combo.c`](../drivers/phy/qualcomm/phy-qcom-qmp-combo.c) (P2) |
| **UFS (`1d84000`, `1d87000`)** | Im DTBO `ok`, `vdd-hba`, `vcc` (`pm8350_l7`), `vccq` (`pm8350_l9`), `vdda-phy` (`pm8350_l5`), `vdda-pll` (`pm8350_l6`), `reset-gpios = <&tlmm 210>` | Beide `disabled` (`sm8450.dtsi`) | P2 für UFS-Storage via [`drivers/ufs/host/ufs-qcom.c`](../drivers/ufs/host/ufs-qcom.c) + [`drivers/phy/qualcomm/phy-qcom-qmp-ufs.c`](../drivers/phy/qualcomm/phy-qcom-qmp-ufs.c) |
| **I2C / SPI (`geniqup`)** | QUPv3_0/1/2 `ok`; DTBO aktiviert `i2c@990000` (Touch `synaptics_tcm@20`), `i2c@994000`, `i2c@a84000` (Hall/NFC `nq@28`), `i2c@a94000`, `i2c@a98000` (`fsa4480@42`) | Nur `qupv3_id_0` + `uart7` aktiv; `qupv3_id_1/2` und alle `i2c@*`/`spi@*` `disabled` | P2 für Touch/NFC/Audio-Switch via [`drivers/i2c/busses/i2c-qcom-geni.c`](../drivers/i2c/busses/i2c-qcom-geni.c) und [`drivers/spi/spi-geni-qcom.c`](../drivers/spi/spi-geni-qcom.c) |

#### 6. `reserved-memory` (inkl. `splash_region`, `ramoops`, `mem_dump`)

| Region / Adresse | Stock (`dtb0` / `stock_merged`) | Unser DTB | Mainline-Bedarf & Kernel-Treiber |
|---|---|---|---|
| **`0x80000000..0xa7000000`** | Identische Firmware-Bereiche (`hyp`, `xbl`, `aop`, `smem`, `adsp`, `slpi`, `cdsp`, `mpss`, `cvp`, `camera`), bis auf `0x9fd00000` (`absent`) und `video@85700000` (`0x9fd00000` nach DTBO) | Identisch + `memory@9fd00000` (`0x280000`, `qcom,rmtfs-mem`) aus `sm8450.dtsi` | `no-map` schützt TZ/Subsystem-RAM (`drivers/of/of_reserved_mem.c`); `qcom,rmtfs-mem` erst für Modem-RMTFS nötig (P2) |
| **`0xbb000000` (`0x5000000`)** | **fehlt** in Stock | `memory@bb000000` (`0x5000000`, `no-map`) aus `sm8450.dtsi` | P3 (80 MiB unnötig reserviert auf RMX3300, kollisionsfrei mit `splash_region`) |
| **`0xe0000000` (`0x600000`) & `0xe0b00000` (`0x4af3000`)** | Im Stock beide **`size = 0x00`** (`qheebsp_reserved_region`, `trust_ui_vm_region`) | Fix reserviert mit `0x600000` und `0x4af3000` (`no-map`) | P2/P3 (`no-map` schadet nicht, reserviert aber ~81 MiB mehr als Stock) |
| **`splash_region` (`0xb8000000`, `0x2b00000`)** | Im Base-`dtb0` nicht vorhanden; DTBO `fragment@99` injiziert `splash_region` (`label = "cont_splash_region"`, **ohne `no-map`**) | Aus Base-DTS entfernt, wird durch DTBO `fragment@99` wieder injiziert (**ohne `no-map`**) | **P1-Prüfpunkt** für [`drivers/gpu/drm/sysfb/simpledrm.c`](../drivers/gpu/drm/sysfb/simpledrm.c): Wenn `dtbo_ferrari` ohne `no-map` injiziert, liegt `0xb8000000` im Linear-Map; falls ABL kein DTBO anwendet, fehlt `splash_region` komplett |
| **`ramoops` (`0xe8000000`, `0x280000`)** | `ramoops_region` (`alloc-ranges`, `size=0x240000`, `console-size=0x40000`, `pmsg-size=0x200000`, `mem-type=2`, kein `record-size`) | `ramoops@e8000000` (`reg=<0 0xe8000000 0 0x280000>`, `record/console=0x40000`, `pmsg=0x200000`, `no-map`) | P1 für Crash-Diagnose via [`fs/pstore/ram.c`](../fs/pstore/ram.c); feste Lücke `0xe5700000..0xe8800000` verifiziert |
| **`mem_dump_region` + 13 CMA-Pools** | `mem_dump_region` (`0x3400000`), `non_secure_display_region` (`0xa400000`), `cnss_wlan_region`, `linux,cma` (`0x2000000`), etc. | Nicht vorhanden | Downstream-ION/DMA-Pools, von Mainline nicht benötigt (P3) |

#### 7. `cpus` / `cpu_capacity` / `idle-states` / `psci`

| Bereich | Stock (`dtb0`) | Unser DTB | Mainline-Bedarf & Kernel-Treiber |
|---|---|---|---|
| **CPUs (`cpu@0..700`)** | `compatible = "qcom,kryo"`, `capacity-dmips-mhz = <0x400>` (0–3), `<0x8cd>` (4–6), `<0x952>` (7); `qcom,freq-domain = <cpufreq_hw idx 0x04>` | `compatible = "qcom,kryo780"`, **kein `capacity-dmips-mhz`**, `qcom,freq-domain = <&cpufreq_hw idx>`, `clocks = <&cpufreq_hw idx>` | [`drivers/cpufreq/qcom-cpufreq-hw.c`](../drivers/cpufreq/qcom-cpufreq-hw.c) funktioniert ohne `capacity-dmips-mhz`; fehlende Kapazitäten kosten nur EAS/Scheduler-Asymmetrie (P2) |
| **PSCI & Idle-States** | `/soc/psci` (`arm,psci-1.0`, `cpu-pd0..7`, `cluster-pd`), `/idle-states/{silver-c4,gold-c4,cluster-d4,cluster-e3}` (`0x40000004`, `0x41000044`, `0x4100c344`) | Root `/psci` (`arm,psci-1.0`, `power-domain-cpu0..7`, `power-domain-cpu-cluster0`), `/cpus/idle-states/{cpu-sleep-0-0,cpu-sleep-1-0}` + `/cpus/domain-idle-states/{cluster-sleep-0,cluster-sleep-1}` (gleiche PSCI-Params) | P1-kompatibel mit [`drivers/firmware/psci/psci.c`](../drivers/firmware/psci/psci.c) und [`drivers/cpuidle/cpuidle-psci.c`](../drivers/cpuidle/cpuidle-psci.c) |
| **Thermal (`tsens` / `thermal-zones`)** | `/soc/thermal-sensor@{c263000,c265000}` (`qcom,tsens-v2`), `/soc/thermal-zones` | `/soc@0/thermal-sensor@{c263000,c265000}` (`qcom,sm8450-tsens`), `/thermal-zones` (33 Zonen) | Vorhanden (`drivers/thermal/qcom/tsens.c`, `tsens-v2.c`, `lmh.c`) |

---

### 15.3 Priorisierte Fehlerstellenliste (P1 / P2 / P3) & DTS-Snippets

#### P1 — Boot-Blocker (ohne das startet ABL/Kernel nicht bis Konsole/Gadget)

1. **P1.1 — Root-`compatible` / `model` für ABL-DTB-Akzeptanz (H6)**:
   - Stock `dtb0` trägt `compatible = "qcom,waipio"` und `model = "Qualcomm Technologies, Inc. Waipio v2 SoC"`; unser DTB trug `"realme,gt2pro", "qcom,sm8450"`. Wenn ABL nur `"qcom,waipio"` akzeptiert, fällt er sofort auf Fastboot zurück.
   - **Konkretes DTS-Snippet (`arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts`):**
     ```dts
     / {
     	model = "Qualcomm Technologies, Inc. Waipio v2 SoC"; /* bzw. zuerst mit GT2Pro-Model testen */
     	compatible = "qcom,waipio";
     	qcom,msm-id = <0x1c9 0x20000>;
     	qcom,board-id = <0 0>;
     };
     ```
2. **P1.2 — `&usb_1` `usb-role-switch` ohne Type-C-Switch (`drivers/usb/dwc3/core.c`, `dwc3-qcom.c`)**:
   - `sm8450.dtsi` setzt `usb-role-switch;` und `ports` auf `usb_1`, während `sm8450-realme-gt2pro.dts` auf `dr_mode = "peripheral"` ohne `pmic_glink`/`ucsi_glink` läuft. Solange kein Role-Switch-Provider aktiv ist, sollte `usb-role-switch` im Minimal-Bring-up explizit gelöscht werden:
     ```dts
     &usb_1 {
     	/delete-property/ usb-role-switch;
     	qcom,select-utmi-as-pipe-clk;
     	dr_mode = "peripheral";
     	maximum-speed = "high-speed";
     	phys = <&usb_1_hsphy>;
     	phy-names = "usb2-phy";
     	status = "okay";
     };
     ```
3. **P1.3 — `splash_region` `no-map` bei aktivem `simpledrm` (`drivers/gpu/drm/sysfb/simpledrm.c`)**:
   - DTBO `fragment@99` injiziert `splash_region` ohne `no-map;`. Falls `simpledrm` auf `0xb8000000` zugreift, während der Kernel diesen Bereich im Linear-Map hält (oder falls ABL kein DTBO anwendet und `splash_region` fehlt), sollte `splash_region` im Basis-DTB mit `no-map;` abgesichert sein (bzw. bei DTBO-Merge mit `/__overlay__/splash_region` konsistent bleiben):
     ```dts
     	reserved-memory {
     		splash_memory: splash_region {
     			reg = <0x0 0xb8000000 0x0 0x2b00000>;
     			label = "cont_splash_region";
     			no-map;
     		};
     	};
     ```

#### P2 — Feature-Blocker (für UFS, Display, Touch, Laden, SMP/EAS, Audio, Kamera)

1. **UFS (`drivers/ufs/host/ufs-qcom.c`, `phy-qcom-qmp-ufs.c`)**: `&ufs_mem_hc` + `&ufs_mem_phy` aktivieren (`reset-gpios = <&tlmm 210 GPIO_ACTIVE_LOW>`, `vcc = <&pm8350_l7>`, `vccq = <&pm8350_l9>`, `vdda-phy = <&pm8350_l5>`, `vdda-pll = <&pm8350_l6>`).
2. **USB3 / Type-C / Charger (`drivers/soc/qcom/pmic_glink.c`, `drivers/usb/typec/ucsi/ucsi_glink.c`, `phy-qcom-qmp-combo.c`)**: `&usb_1_qmpphy` + `pmic_glink` + `usb-c-connector` nach `sm8450-qrd.dts`-Vorbild verdrahten.
3. **PMICs & Regulatoren (`drivers/regulator/qcom-rpmh-regulator.c`)**: `pm8350b_l1` ergänzen; `pmr735b.dtsi` und `pm8010.dtsi` für Kamera/Audio/Modem einbinden.
4. **Natives Display (`drivers/gpu/drm/msm/msm_drv.c`)**: `mdss`, `mdss_dsi0`, `mdss_dsi0_phy`, `gpio3` (Reset), `gpio86` (TE), `pm8350b` AMOLED (`ibb`/`ab`/`oledb`) bzw. `display_panel_avdd` und Panel-Treiber ergänzen.
5. **CPU-Kapazitäten (`capacity-dmips-mhz`)**: `capacity-dmips-mhz` (`430`/`960`/`1024` bzw. normalisiert aus Stock `0x400`/`0x8cd`/`0x952`) für heterogenes Scheduling/EAS ergänzen.
6. **I2C/Touch/NFC/Audio/Kamera (`i2c-qcom-geni.c`)**: `qupv3_id_1/2`, Touch (`synaptics` @ `0x20` auf I2C4), `fsa4480` @ `0x42`, NFC (`nq@28`) und `remoteproc_{adsp,cdsp,slpi,mpss}` aktivieren.

#### P3 — Kosmetik / Aufräumen

1. Ungenutztes `/reserved-memory/memory@bb000000` (`80` MiB) und auf Stock-`0x00` stehende `memory@e0000000` (`6` MiB) / `memory@e0b00000` (~`75` MiB) aus `sm8450.dtsi` per `/delete-node/` freigeben, falls voller RAM gewünscht ist.
2. Ungenutzte Default-`okay`-Clock-Controller (`gpucc`, `videocc`, `camcc`) und LPASS-Makros (`codec@31e0000..3240000`) bis zur Nutzung auf `disabled` setzen.
3. `sleep-clk` (`32764` Hz in `sm8450.dtsi` vs. `32000` Hz in Stock) belassen (`clk-rpmh`/QTimer arbeiten mit Mainline-Wert).

---

## 16. Hardware-Messung H6 & Aufgabe C (`vendor_boot-ourdtb.img`, 2026-12-07)

Beide Varianten wurden auf Basis einer byte-exakten Kopie von `/home/gregor/mb009-build/rescue/stock-partitions/vendor_boot_a_A12.img` (`201,326,592` B, `sha256: 9b5b31b8...`) gebaut, bei der ausschließlich das `dtb0`-Fenster `[12619776..13113294)` (`493,518` B) ersetzt wurde (`0` abweichende Bytes in `vendor_ramdisk`, `dtb1..3`, `vendor_ramdisk_table`, `vendor_bootconfig`, `AVB0` @ `14,602,240`, `AVBf` @ `201,326,528`). Auf Slot `_a` lief durchgehend `boot_a = out/dist/boot.img` (`9,830,400` B, `sha256: 80354e7c45f951cd3dfe2397038624410d36be31019f23d4574d30905c36ebea`, mit `initcall_debug`, `console=tty0`, `console=ttyMSM0,115200n8`).

| Variante / Test-Label | Root `model` & `compatible` | `dtb` Raw / `vendor_boot-ourdtb.img` SHA-256 | Byte-Diff vs. Stock | `fdtoverlay` (raw & padded) | Hardware-Ergebnis (`b45e5986`, Slot `_a`) |
|---|---|---|---|---|---|
| **Variante 1 (H6)** `h6-compat-waipio-v1` | `model = "realme GT 2 Pro (RE547F, RMX3300/RMX3301)"`, `compatible = "qcom,waipio"`, `msm-id = <0x1c9 0x20000>`, `board-id = <0 0>` | `159,934` B (`3527c70f...`) / `af8fe5c3...` | `311,863` B nur in `[12619776..13113294)` | `rc=0` / `rc=0` (`643` Symbole) | **`BOOTED_FASTBOOT_FALLBACK`** in `5` s (`19:27:02 -> 19:27:07`), `slot-retry-count:a: 7` |
| **Variante 2 (Aufgabe C)** `h6-model-compat-waipio-v2` | `model = "Qualcomm Technologies, Inc. Waipio v2 SoC"`, `compatible = "qcom,waipio"`, `msm-id = <0x1c9 0x20000>`, `board-id = <0 0>` (Stock-identisch, ohne `qcom,pmic-id`) | `159,934` B (`95d28c27...`) / `7079117d...` | `311,863` B nur in `[12619776..13113294)` | `rc=0` / `rc=0` (`643` Symbole) | **`BOOTED_FASTBOOT_FALLBACK`** in `5` s (`19:28:07 -> 19:28:12`), `slot-retry-count:a: 7` |

### Bewertung & Folgerung

1. **Hypothese H6 falsifiziert**: Auch mit exakt angeglichenen Root-Properties (`model`, `compatible = "qcom,waipio"`, `qcom,msm-id`, `qcom,board-id`, fehlendes `qcom,pmic-id`), `643` `/__symbols__` (`fdtoverlay rc=0`) und byte-exaktem Stock-`vendor_boot`-Framing verwirft der ABL unser DTB in ~`5` s und kehrt in den Bootloader-Fastboot (`18d1:d00d`) zurück (`slot-retry-count:a` bleibt `7`).
2. **Abgrenzung vs. Stock-`dtb0`-Kontrolle**: Mit unverändertem `dtb0-stock.bin` (Abschnitt 11.2, `dtb0-stock-control`) startete derselbe ABL ohne Fastboot-Fallback in den Kernel-Boot-Pfad. Die ABL-Ablehnung liegt daher nicht an `model`/`compatible`/`msm-id`/`board-id`/`pmic-id`, sondern an der internen DTB-Struktur (z. B. `/soc@0` mit 64-bit-Zellen vs. `/soc` mit 32-bit-Zellen beim `libufdt`-DTBO-Merge, fehlendes `/ddr-regions`, `totalsize`-Padding oder `AVB0`-Hash-Prüfung auf `vendor_boot` bei veränderten Bytes).
3. **Nächster Pfad (Aufgabe C)**: Unser Kernel muss zunächst mit dem vom ABL akzeptierten **Stock-`dtb0`** bootfähig gemacht werden (oder über einen minimalen DTB-/`chosen`-Patch am Stock-`dtb0` bzw. binäre Bisection zwischen Stock-`dtb0` und unserem DTB eingegrenzt werden).
4. **Aktueller Gerätezustand**: `b45e5986` steht sauber im Bootloader-Fastboot (`18d1:d00d`, `current-slot: a`, `slot-retry-count:a: 7`, `unlocked: yes`), mit `boot_a = out/dist/boot.img` (`80354e7c...`) und `vendor_boot_a = out/dist/vendor_boot-ourdtb.img` (`7079117d...`). Rohlogs in lokalem `out/dist/flash-test.log`.

---

## 17. Test 1 (`vendor_boot-padcandidate.img`): 1-Byte-AVB-Hash-Test & Test-2-Vorbereitung (cont12, 2026-12-07)

### 17.1 Aufbau & Byte-Verifikation (`out/dist/vendor_boot-padcandidate.img`)

Um zu isolieren, ob der ABL veränderte `vendor_boot`-Images wegen des `AVB0`-Hash-Deskriptors oder wegen des `dtb0`-Inhalts verwirft, wurde `out/dist/vendor_boot-padcandidate.img` (`201,326,592` B, `sha256: 65ab033c37866f7433f2cf21b8dbebb2b50832834db63f0722b62eac8483fe31`) konstruiert:

1. **Stock-`dtb0`-Framing**: `out/dist/dtb0-stock.bin` (`493,518` B, `sha256: 82489ec3ef922807b6f50330dfc009e6f225394449dbb250f97a6e609b2bb49d`) per [`tools/mkvendorboot_dtb_inplace.py`](../tools/mkvendorboot_dtb_inplace.py) in `/home/gregor/mb009-build/rescue/stock-partitions/vendor_boot_a_A12.img` eingesetzt (`14,602,240` B Payload = `0` Diff-Bytes gegen Stock) und den Stock-Tail `[14602240..201326592)` (`AVB0` + Padding + `AVBf`) unverändert angehängt.
2. **DTB-/Padding-Prüfung**: Im unveränderten Stock-`dtb0` (und ebenso in `dtb1..dtb3`) ist `off_dt_strings + size_dt_strings == totalsize` (`449636 + 43882 = 493518`), es existiert also kein Null-Padding innerhalb der einzelnen FDT-Blobs. Die `4`-KiB-Seiten-Nullpadding-Zone hinter den FDT-`totalsize`-Grenzen (zwischen Ende der 4 FDTs bei `14,592,612` und `vtab` bei `14,594,048`) umfasst `[14592612..14594048)` (`1,436` Null-Bytes).
3. **Gezielte 1-Byte-Änderung**: Genau ein Byte in dieser Null-Padding-Zone bei Offset `14594047` (letztes Padding-Byte der DTB-Sektion vor `vtab`, außerhalb aller 4 FDT-Strukturen, außerhalb `dtb_size = 1972836`, außerhalb `__symbols__` und FDT-Header) von `0x00` auf `0x01` geändert.
4. **AVB0-Prüfung**: Der Stock-`AVB0`-HashDescriptor bei `14,602,240` deckt `image_size = 14602240` Bytes (`[0..14602240)`) mit SHA-256 `f6d393ffafc48b6bbebdb064e1f4f20f2e46192506ebcd831cc40131987f1877` ab (gegen Stock verifiziert). Byte `14594047` liegt innerhalb `[0..14602240)` und invalidiert somit den `AVB0`-SHA-256-Hash exakt wie eine Änderung in `dtb0`.
5. **Vollbild-Diff gegen Stock**: exakt `1` abweichendes Byte über alle `201,326,592` Bytes (Offset `14594047`: `0x00 -> 0x01`).

### 17.2 Hardware-Flash & 120-s-Messung (`label=test1-padcandidate-1byte`)

- **Pre-Flash (`2026-12-07T18:46:35Z`, Unit `b45e5986`, Slot `_a`)**: `pgrep -a -x fastboot` leer, `current-slot: a`, `slot-retry-count:a: 7`, `unlocked: yes`, `is-userspace: no`, `product: taro`. `boot_a` blieb `out/dist/boot.img` (`9,830,400` B, `sha256: 80354e7c45f951cd3dfe2397038624410d36be31019f23d4574d30905c36ebea`).
- **Flash & Reboot**: `fastboot -s b45e5986 flash vendor_boot out/dist/vendor_boot-padcandidate.img` (`Sending 6.831s`, `Writing 0.382s`, `Total time: 7.365s` OKAY), `set_active a` (`0.032s` OKAY, `slot-retry-count:a: 7`), `reboot` at `18:46:44Z` (`0.051s` OKAY).
- **120-s-Messung (`18:46:49Z` .. `18:48:44Z`, 24 Samples im 5-s-Takt)**:
  - **Ergebnis**: **`DEAD`** (`FIRST_FB_S=None`, `FASTBOOT_SEEN=0`, `ADB_SEEN=0`, `GADGET_SEEN=0`, `TTY_SEEN=0`, `QCOM_SEEN=0`).
  - `journalctl -k`: `Dez 07 19:46:44 vmware007 kernel: usb 1-1: USB disconnect, device number 39`, danach keine USB-Enumeration. Rohlog in `out/dist/flash-test.log` (`label=test1-padcandidate-1byte`).

### 17.3 Auswertung & Test-2-Vorbereitung (Offline-Befund + Blocker)

1. **AVB-Hash als Ursache falsifiziert — ABL validiert den DTB-Inhalt**: Obwohl `vendor_boot-padcandidate.img` den `AVB0`-SHA-256-Hash über `[0..14602240)` bricht, hat der ABL **keinen** Fastboot-Fallback ausgelöst, sondern den Kernel gestartet (`DEAD`, identisch zu unverändertem Stock-`dtb0`). Damit ist belegt, dass die Verwerfung unseres `vendor_boot-ourdtb.img` nicht an AVB0/Signatur, sondern am **Inhalt von `dtb0`** liegt. Test 1b entfällt.
2. **Offline-Befund für Test 2 Schritt 1 (`dtc`-Roundtrip)**: `dtc -I dtb -O dts` + `dtc -@ -I dts -O dtb` (DTC `1.7.2`, auch ohne `-@`) auf `out/dist/dtb0-stock.bin` erzeugt `493,540` B (`size_dt_struct = 449580` unverändert, `size_dt_strings = 43904` statt `43882`, also `+22` B) und wendet `fdtoverlay` gegen `/tmp/dtbo_ferrari.dtb` mit `rc=0` an. Da `493,540 > 493,518` B, passt ein `dtc`-Rekompilat von Stock-`dtb0` nicht ohne Verschiebung von `dtb1..dtb3` in den `493,518`-B-Slot von [`tools/mkvendorboot_dtb_inplace.py`](../tools/mkvendorboot_dtb_inplace.py) (`1,436` B Page-Padding hinter `dtb3` reichen jedoch für `+22` B und aktualisiertes `dtb_size = 1972858`).
3. **Hardware-Blocker vor Test 2**: Da der Kernel in Test 1 im `DEAD`-Zustand vor der USB-Initialisierung starb, ist `b45e5986` offline (weder `fastboot` noch `adb` am USB). Für Test 2 (DTB-Bisection) ist zunächst manuelle Tasten-Recovery in Bootloader-Fastboot (`18d1:d00d`) nötig (`Vol+ + Power` bis schwarz, loslassen, sofort `Vol-` halten; danach `slot-retry-count:a` prüfen, Stopp falls `>= 8`).

---

## 18. Test 2 — DTB-Bisection (`out/dist/test2/vendor_boot-t2_*.img`, cont12, 2026-12-07)

### 18.1 Aufbau & Offline-Verifikation aller 7 Bisection-Varianten

Alle sieben Bisection-Varianten (`T2.0`–`T2.6`) wurden offline auf Basis von `/home/gregor/mb009-build/rescue/stock-partitions/vendor_boot_a_A12.img` (`201,326,592` B, Stock-Tail `[14602240..201326592)` unverändert) und [`tools/mkvendorboot_dtb_inplace.py`](../tools/mkvendorboot_dtb_inplace.py) gebaut und vorab verifiziert:
- `dtb`-Header-Invariante auf allen Roh-DTBs: `off_dt_struct + size_dt_struct == off_dt_strings` und `off_dt_strings + size_dt_strings == totalsize` (sowie `dtc -I dtb -O dts` + `dtc -@ -I dts -O dtb` Roundtrip ohne Fehler).
- `fdtoverlay` gegen `/tmp/dtbo_ferrari.dtb`: jeweils `rc=0` sowohl auf dem Roh-DTB als auch auf dem aus `[12619776..13113294)` extrahierten eingebetteten `dtb0`.
- Vollbild-Byte-Diff gegen Stock `vendor_boot_a_A12.img`: `0` abweichende Bytes außerhalb des `dtb0`-Fensters `[12619776..13113294)`.
- Ausgangsbasis für `T2.3`–`T2.6`: `out/dist/sm8450-realme-gt2pro.dtb` (`159,934` B, `sha256: 95d28c27...`, mit Stock-`model`/`compatible = "qcom,waipio"` aus Abschnitt 16). Ausgangsbasis für `T2.0`–`T2.2`: `out/dist/dtb0-stock.bin` (`493,518` B, `sha256: 82489ec3...`). Für `T2.2` wurden die Property-Strings suffix-dedupliziert (`493,543 -> 492,716` B) und wie bei `T2.1`/`T2.3` bis `493,518` B über `size_dt_strings` mit Nul-Bytes aufgefüllt.

### 18.2 Messreihenfolge & Hardware-Ergebnisse (`b45e5986`, Slot `_a`)

Auf Slot `_a` lief durchgehend `boot_a = out/dist/boot.img` (`9,830,400` B, `sha256: 80354e7c45f951cd3dfe2397038624410d36be31019f23d4574d30905c36ebea`, mit `initcall_debug`, `console=tty0`, `console=ttyMSM0,115200n8`, `simpledrm`). Um vor dem erwarteten `DEAD`-Stopp einer Stock-`dtb0`-Variante möglichst viele Hypothesen in einer einzigen Fastboot-Sitzung zu trennen, wurden zunächst die `ourdtb`-Varianten (`T2.3`–`T2.6`) und anschließend `T2.1` gemessen; bei `T2.1` trat `DEAD` ein (Abbruchkriterium erreicht, kein weiterer Flash ohne Fastboot).

| Variante | Test-Label (`out/dist/flash-test.log`) | Änderung / Konstruktion | `dtb` Raw / `vendor_boot` SHA-256 | Byte-Diff vs. Stock (nur `[12619776..13113294)`) | `fdtoverlay` (raw / emb) | Ergebnis (`b45e5986`, Slot `_a`) | `slot-retry-count:a` |
|---|---|---|---|---|---|---|---|
| **T2.3** | `test2-t3-ourdtb-totalsize` | Unser DTB (`159,934` B), `size_dt_strings` (`12,190 -> 345,774` B) & `totalsize` auf `493,518` B mit Nul-Bytes gedehnt | `493,518` B (`0c3b77ff...`) / `ac2aacf0f2e5...` | `311,864` B | `rc=0` / `rc=0` | **`BOOTED_FASTBOOT_FALLBACK`** (`5` s: `20:25:52 -> 20:25:57`, `ELAPSED_S=9`) | `7 -> 7` |
| **T2.4** | `test2-t4-ourdtb-toplevel` | Unser DTB + `/ddr-regions`, `/idle-states`, `/sram@17D09400` aus Stock ergänzt | `160,754` B (`8ea0731b...`) / `f510a50d08dd...` | `311,923` B | `rc=0` / `rc=0` | **`BOOTED_FASTBOOT_FALLBACK`** (`5` s: `20:26:14 -> 20:26:19`, `ELAPSED_S=9`) | `7 -> 7` |
| **T2.5** | `test2-t5-ourdtb-soc32` | Unser DTB mit `/soc@0` → `/soc`, `#address-cells=<1>`, `#size-cells=<1>`, 32-bit `reg`/`ranges` | `158,114` B (`41d6dfe3...`) / `521839c81946...` | `311,063` B | `rc=0` / `rc=0` | **`BOOTED_FASTBOOT_FALLBACK`** (`5` s: `20:26:35 -> 20:26:40`, `ELAPSED_S=9`) | `7 -> 7` |
| **T2.6** | `test2-t6-ourdtb-stockchosen` | Unser DTB + Stock-`/chosen` (`bootargs` & `stdout-path`), Rest unverändert | `160,214` B (`3e93383b...`) / `46efbc08604a...` | `311,875` B | `rc=0` / `rc=0` | **`BOOTED_FASTBOOT_FALLBACK`** (`5` s: `20:26:56 -> 20:27:01`, `ELAPSED_S=9`) | `7 -> 7` |
| **T2.1** | `test2-t1-stock-chosen-fb` | Stock-`dtb0` + unsere `/chosen/bootargs` + `stdout-path = "framebuffer0"` + `framebuffer@b8000000` (`simple-framebuffer`, ohne `clocks`/`power-domains`), `dtc`-rekompiliert | `493,518` B (`bad24cd1...`) / `c67c6a170836...` | `345,048` B | `rc=0` / `rc=0` | **`DEAD`** (`120`-s-Timeout, `usb 1-1: USB disconnect` `20:27:22`, kein Fastboot-Fallback) | Pre-Flash `7` (offline) |
| **T2.2** | *(vorbereitet, nicht geflasht)* | Stock-`dtb0` + `ramoops@e8000000` statt `ramoops_region` (`dedup` + `size_dt_strings` auf `493,518` B) | `493,518` B (`0f057483...`) / `d757bf5c425f...` | `271,905` B | `rc=0` / `rc=0` | *übersprungen wegen `DEAD`-Stopp nach `T2.1`* | — |
| **T2.0** | *(bereits in Abschnitt 11/17 belegt; vorbereitet)* | Unverändertes `out/dist/dtb0-stock.bin` (`493,518` B) | `493,518` B (`82489ec3...`) / `9b5b31b8b5f3...` | `0` B | `rc=0` / `rc=0` | *übersprungen wegen `DEAD`-Stopp nach `T2.1`* | — |

### 18.3 Bewertung, Aufgabe B & aktueller Blocker

1. **Vier Einzelhypothesen für die ABL-Ablehnung unseres DTB falsifiziert (`T2.3`–`T2.6`)**: Weder `size_dt_strings`/`totalsize`-Dehnung (`T2.3`), noch fehlende Top-Level-Nodes `/ddr-regions`/`/idle-states`/`/sram@17D09400` (`T2.4`), noch `/soc@0 -> /soc` mit 32-bit-Zellen (`T2.5`), noch unser `/chosen`-Inhalt (`T2.6`) beheben allein die Ablehnung unseres DTB durch den ABL.
2. **Durchbruch bei `T2.1` (Stock-`dtb0` + `/chosen/bootargs` + `framebuffer@b8000000` akzeptiert)**:
   - Ein mit `DTC 1.7.2` dekompiliertes und neu kompiliertes Stock-`dtb0` (mit `size_dt_strings`-Padding auf `493,518` B) wird vom ABL **akzeptiert** und startet unseren Mainline-Kernel.
   - Unsere `/chosen/bootargs` (`earlycon=tty0,115200n8 console=tty0 console=ttyMSM0,115200n8 console=ttyGS0 ignore_loglevel loglevel=8 initcall_debug printk.time=1 clk_ignore_unused pd_ignore_unused nokaslr`), `stdout-path = "framebuffer0"` und `framebuffer@b8000000` (`simple-framebuffer` @ `0xb8000000`, ohne `dispcc`/`gcc`-Clocks, damit `simpledrm` nicht in `-EPROBE_DEFER` läuft) werden vom ABL **nicht** verworfen.
3. **Aufgabe B (Pstore-/Display-Readback-Status bei `T2.1`)**:
   - `console=tty0` und `initcall_debug` sind in `/chosen/bootargs` von `T2.1` aktiv, und `framebuffer@b8000000` (`simple-framebuffer`) liegt im laufenden Kernel an. **Nächster Schritt für den Owner**: Bitte **Foto vom Display** aufnehmen (ob `simpledrm`/`fbcon` erste Kernel-Zeilen ausgibt), bevor per Tasten-Recovery neu gestartet wird.
   - `ramoops` in `T2.1` entspricht noch dem Stock-`ramoops_region` (`alloc-ranges`, `size = 0x240000`, `console-size = 0x40000`, `pmsg-size = 0x200000`, **ohne** `record-size` und **ohne** `no-map`); `T2.2` (`vendor_boot-t2_2.img` mit `ramoops@e8000000`, `record-size = 0x40000`, `no-map`) liegt verifiziert bereit, falls nach Recovery weiterhin Pstore benötigt wird.
4. **Aktueller Hardware-Blocker**: Nach `T2.1` (`RESULT=DEAD`) befindet sich `b45e5986` offline vor USB-Init (kein `fastboot`, kein `adb`, letzter Kernel-Log `usb 1-1: USB disconnect, device number 44` um `20:27:22`). Für weitere Bisection-Schritte (binäre Suche auf Stock-`dtb0` vs. unser DTB bzw. `T2.2`) ist zunächst ein Display-Foto (Aufgabe B) und danach manuelle Tasten-Recovery in Bootloader-Fastboot (`18d1:d00d`) erforderlich.

---

## 19. mb005-Weg (`boot.img` v2 mit DTB) & Mainline-Adaption auf Stock-`dtb0`-Basis (cont13, 2026-12-07)

### 19.1 Aufgabe A — `boot.img` mit DTB (`test3-mb005-bootdtb`)

1. **Offline-Prüfung `/usr/bin/mkbootimg` (AOSP)**:
   - `/usr/bin/mkbootimg` unterstützt `--header_version 4` **nicht** mit `--dtb`: `write_header_v3_and_above()` schreibt kein `dtb_size`/`dtb_offset`-Feld, und `write_data()` hängt `args.dtb` ausschließlich bei `--header_version == 2` an. Ein Testbau mit `--header_version 4 --dtb out/dist/sm8450-realme-gt2pro.dtb` war byte-identisch mit `out/dist/boot.img`.
   - Daraufhin wurde nach mb005-Muster `out/dist/boot-mb005-v2.img` (`9,994,240` B, `sha256: 63a35268a01efa020626506e209b8dfca0bfaa3e9ee4af61b804b394cbddf5b8`) mit `--header_version 2 --base 0x00000000 --kernel_offset 0x00008000 --ramdisk_offset 0x01000000 --second_offset 0x00000000 --tags_offset 0x00000100 --dtb_offset 0x01f00000 --pagesize 4096` aus `out/dist/Image.gz` (`8,788,289` B), `out/dist/initramfs.cpio.gz` (`1,034,649` B) und `out/dist/sm8450-realme-gt2pro.dtb` (`159,934` B, `sha256: 95d28c27f07d70d3711a40cda496f5e960452bde5552c19a18371de053c478ee`) gebaut.
   - **Binär-Check (`boot-mb005-v2.img`)**: `magic = ANDROID!`, `kernel_size@8 = 8788289`, `ramdisk_size@16 = 1034649`, `header_version@40 = 2`, `header_size@1644 = 1660`, `dtb_size@1648 = 159934`, `dtb_addr@1652 = 0x1f00000`, `cmdline@64 = "earlycon=tty0,115200n8 console=tty0 console=ttyMSM0,115200n8 console=ttyGS0 ignore_loglevel loglevel=8 initcall_debug printk.time=1 clk_ignore_unused pd_ignore_unused nokaslr"`, `unpack_bootimg`-Abgleich für Kernel/Ramdisk/DTB byte-identisch.
2. **Hardware-Messung (`b45e5986`, Slot `_a`, `label=test3-mb005-bootdtb`)**:
   - **Pre-Flash (`19:48:41Z`)**: `pgrep -a -x fastboot` leer, `current-slot: a`, `slot-retry-count:a: 7`, `unlocked: yes`, `is-userspace: no`, `product: taro`.
   - **Flash**: `boot_a` = `out/dist/boot-mb005-v2.img` (`0.517s` OKAY), `vendor_boot_a` = Stock `vendor_boot_a_A12.img` (`sha256: 9b5b31b8b5f30f04cae7f13a8110a128f648f226fce9d5c6c7f848ba9b3e472b`, `7.502s` OKAY), `set_active a`, `reboot` (`19:48:50Z`).
   - **Ergebnis**: **`BOOTED_FASTBOOT_FALLBACK`** nach `5` s (`20:48:50 -> 20:48:55` lokal, `ELAPSED_S=9`), `slot-retry-count:a: 7`, `slot-unbootable:a: no`. Der SM8450-ABL akzeptiert `boot.img` v2 (mb005-Weg) **nicht**; der Pfad ist damit widerlegt.

### 19.2 Aufgabe B — Live-DTB-Status

- Nicht ausführbar in cont13, da `b45e5986` zu Beginn im Bootloader-Fastboot (`18d1:d00d`, `adb devices` leer) stand und nach `test3-mb005-bootdtb` direkt wieder in Fastboot zurückkehrte. Ein Boot nach Stock-Android wurde nicht durchgeführt, um keinen Verlust des Fastboot-Kanals über den in Abschnitt 14.3 belegten MIDI-ohne-ADB-Zustand (`18d1:4ee8`) zu riskieren.

### 19.3 Aufgabe C — Mainline-Adaption auf Stock-`dtb0`-Basis (`test3-stockdtb-mainline`)

1. **Aufbau & Offline-Verifikation (`out/dist/test3/vendor_boot-t3_mainline.img`)**:
   - Ausgehend von `out/dist/test2/stock_base.dts` (`out/dist/dtb0-stock.bin`, `/soc` 32-bit, Stock-`qcom,waipio`, `/ddr-regions`, `/idle-states`, `/sram@17D09400`) wurden die P1-Mainline-Anpassungen eingespielt:
     - `/reserved-memory`: `ramoops@e8000000` (`reg = <0 0xe8000000 0 0x280000>`, `record-size = <0x40000>`, `console-size = <0x40000>`, `pmsg-size = <0x200000>`, `no-map;`) sowie `splash_region` (`reg = <0 0xb8000000 0 0x2b00000>`, `label = "cont_splash_region"`, **`no-map;`**).
     - `/chosen`: `stdout-path = "framebuffer0"`, `bootargs` (`earlycon=tty0,115200n8 console=tty0 console=ttyMSM0,115200n8 console=ttyGS0 ignore_loglevel loglevel=8 initcall_debug printk.time=1 clk_ignore_unused pd_ignore_unused nokaslr`), `framebuffer@b8000000` (`simple-framebuffer`, `memory-region` auf `splash_region`, 5 MDSS-Clocks `DISP_CC_MDSS_AHB_CLK`/`GCC_DISP_HF_AXI_CLK`/`GCC_DISP_SF_AXI_CLK`/`DISP_CC_MDSS_VSYNC_CLK`/`DISP_CC_MDSS_MDP_CLK` + `power-domains = <&dispcc MDSS_GDSC>`).
     - `/soc`: `clock-controller@100000` (`qcom,gcc-sm8450`, `#power-domain-cells = <1>`), `clock-controller@af00000` (`qcom,sm8450-dispcc`, `#power-domain-cells = <1>`, `status = "okay"`), `rsc@17a00000/qcom,rpmhclk` (`qcom,sm8450-rpmh-clk`), `power-controller` (`qcom,sm8450-rpmhpd` + `opp-table`/`opp4`), `regulators-0` (`qcom,pm8350-rpmh-regulators` mit `smps11/12`, `ldo2/5`) & `regulators-1` (`qcom,pm8350c-rpmh-regulators` mit `bob`, `ldo1`) + `/vph-pwr-regulator`, `phy-ml@88e3000` (`qcom,sm8450-usb-hs-phy`, `qcom,usb-snps-hs-7nm-phy`), `usb-ml@a600000` (`qcom,sm8450-dwc3`, `qcom,snps-dwc3`, `dr_mode = "peripheral"`, `maximum-speed = "high-speed"`, `qcom,select-utmi-as-pipe-clk`, ohne `usb-role-switch`), `geniqup-ml@9c0000` + `serial@99c000` (`qcom,geni-debug-uart`); stock-`ssusb@a600000` auf `status = "disabled"` gesetzt sowie `ufshc@1d84000` / `qcom,kgsl-3d0@3d00000` / `qcom,adreno-smmu` vom `vmlinux`-Match entkoppelt.
   - Zur Einhaltung des `493,518`-B-Slots wurden `450` unbenutzte Coresight/Debug-Einträge aus `/__symbols__` entfernt (alle `120` `__fixups__`-Symbole von `dtbo_ferrari.dtb` plus `framebuffer0` blieben erhalten) und Strings suffix-dedupliziert (`462,675` B, per `size_dt_strings` auf `493,518` B gepaddet, `sha256: e925e4081c7369b437b02b79ee8ff509052ef2c3f614755d63406a4d1c2d84d8`).
   - **Offline-Abnahme**: `fdtoverlay` gegen `/tmp/dtbo_ferrari.dtb` ergab `rc=0` sowohl auf dem Roh-DTB als auch auf dem aus `vendor_boot-t3_mainline.img` (`201,326,592` B, `sha256: 530e6c00c9372894d1d07e2840800dfb54f5ac97418b72a665e88011e82adcba`) extrahierten eingebetteten `dtb0`; `0` Diff-Bytes außerhalb `[12619776..13113294)`; im gemergten DTB blieben `splash_region/no-map`, `ramoops@e8000000` und `usb-ml@a600000` (`peripheral`, ohne `usb-role-switch`) intakt und `ssusb@a600000` `disabled`.
2. **Hardware-Messung (`b45e5986`, Slot `_a`, `label=test3-stockdtb-mainline`)**:
   - **Pre-Flash (`19:55:59Z`)**: `pgrep -a -x fastboot` leer, `current-slot: a`, `slot-retry-count:a: 7`, `unlocked: yes`, `is-userspace: no`, `product: taro`.
   - **Flash**: `boot_a` = `out/dist/boot.img` (`sha256: 80354e7c45f951cd3dfe2397038624410d36be31019f23d4574d30905c36ebea`, `0.525s` OKAY), `vendor_boot_a` = `out/dist/test3/vendor_boot-t3_mainline.img` (`sha256: 530e6c00c9372894d1d07e2840800dfb54f5ac97418b72a665e88011e82adcba`, `7.054s` OKAY), `set_active a`, `reboot` (`19:56:08Z`).
   - **Ergebnis (`19:56:12Z .. 19:58:08Z`, 120 s)**: **`RESULT=DEAD`** (`DETAIL=timeout_120s`, `ELAPSED_S=120`, `journalctl -k`: `usb 1-1: USB disconnect, device number 47` um `20:56:08`, kein Fastboot-Fallback, kein USB-Gadget).

### 19.4 Aufgabe D — Bewertung & aktueller Hardware-Blocker

1. **ABL-Akzeptanz für Mainline-Nodes auf Stock-`dtb0`-Basis belegt**: Im Gegensatz zu unserem DTS (`ourdtb`, selbst mit `/soc`-32-bit in `T2.5`) akzeptiert der ABL die mainline-adaptierte Stock-`dtb0`-Variante `t3_mainline.dtb` (inkl. `qcom,gcc-sm8450`, `qcom,sm8450-dispcc`, `qcom,sm8450-rpmh-clk`, `qcom,sm8450-rpmhpd`, `qcom,pm8350/c-rpmh-regulators`, `qcom,sm8450-dwc3`, `qcom,sm8450-usb-hs-phy`, `framebuffer@b8000000` mit Clocks/GDSC, `ramoops@e8000000` und `splash_region/no-map`) ohne Fastboot-Fallback und startet den Kernel-Boot-Pfad.
2. **Nächste Schritte (Aufgabe D)**:
   - **Display-Foto vom Owner anfordern** vor einem Reboot, um zu prüfen, ob `simpledrm`/`fbcon` mit den nun gebundenen MDSS-Clocks/`MDSS_GDSC`/`splash_region no-map;` erste Kernel-Zeilen ausgibt.
   - **Hardware-Blocker**: Nach `RESULT=DEAD` ist `b45e5986` offline vor USB-Init (kein `fastboot`, kein `adb`). Für weitere Tests (bzw. Pstore-Readback mit `T2.2`) ist manuelle Tasten-Recovery in Bootloader-Fastboot (`18d1:d00d`) nötig (`Vol+ + Power` bis schwarz, loslassen, sofort `Vol−` halten; `slot-retry-count:a` vor nächstem Flash prüfen).

---

## 20. Stock-Wiederherstellung & Live-DTB-Readback-Probe (cont14, 2026-12-07)

### 20.1 Ausgangslage & Stock-Wiederherstellung auf Slot `_a` (`label=cont14-restore-stock`)

1. **Pre-Flash-Befund (`2026-12-07T21:12:12Z`, Unit `b45e5986`, Slot `_a`)**:
   - `pgrep -a -x fastboot` leer, `current-slot: a`, `slot-retry-count:a: 7`, `slot-unbootable:a: no`, `unlocked: yes`, `is-userspace: no`, `product: taro`.
   - Abweichung zum Auftragstext (`vendor_boot bleibt Stock 9b5b31b8...`): Laut `out/dist/flash-test.log` (`test3-stockdtb-mainline` um `19:56:01Z`) war `vendor_boot_a` zuletzt mit `out/dist/test3/vendor_boot-t3_mainline.img` (`sha256: 530e6c00c9372894d1d07e2840800dfb54f5ac97418b72a665e88011e82adcba`, in dem u. a. `qcom,waipio-gcc` geändert, `ufshc@1d84000` entkoppelt und `ssusb@a600000` `disabled` gesetzt sind) beschrieben worden. Ein alleiniger `boot`-Flash hätte den Stock-A12-Kernel gegen das Mainline-DTB gestartet.
2. **Flash & Android-Boot (`21:12:14Z .. 21:13:19Z`)**:
   - `boot_a`: `/home/gregor/mb009-build/rescue/stock-partitions/boot_a_A12.img` (`sha256: a41f8e0749a3beccd725b27966321aa389473261d1d12cb559e726c7e1c9d6c1`, `7.249s` OKAY).
   - `vendor_boot_a`: `/home/gregor/mb009-build/rescue/stock-partitions/vendor_boot_a_A12.img` (`sha256: 9b5b31b8b5f30f04cae7f13a8110a128f648f226fce9d5c6c7f848ba9b3e472b`, `7.331s` OKAY).
   - `set_active a` (`0.032s` OKAY), `reboot` (`0.051s` OKAY).
   - USB-Verlauf: `t=15s` `22d9:2769`, `t=25..45s` `18d1:4ee8` (MIDI), **`t=50s`** `22d9:2765` mit `adb devices` -> `b45e5986 device` und `sys.boot_completed = 1` (`uname -a`: `Linux localhost 5.10.66-android12-9-gc634142fd3d8-ab8094802 #1 SMP PREEMPT Wed Jan 19 19:31:18 UTC 2022 aarch64`). Rohlog in `out/dist/flash-test.log`.

### 20.2 Live-DTB-Readback-Messung (nur lesen, kein Reboot, kein Flash)

- **Boot-Properties (`out/dist/live-dtb-props.txt`)**: `ro.boot.dtb_idx = 0`, `ro.boot.dtbo_idx = 2`, `ro.boot.bootreason = bootloader`, `ro.boot.slot_suffix = _a`.
- **Blob- & Property-Readback (`out/dist/live-dtb-readback.log`)**:
  - `cat /proc/device-tree/base` -> `No such file or directory` (`rc=1`, `out/dist/live-base.dtb` `0` B).
  - `tar cf - -C /sys/firmware/devicetree/base .` -> `rc=1` (`out/dist/live-base.tar` `43,520` B, nur 83 leere Verzeichnis-Einträge; alle Property-Dateien `Permission denied`).
  - `cat /sys/firmware/fdt`, `/proc/device-tree/{model,compatible,chosen/bootargs,chosen/stdout-path}`, `/sys/firmware/devicetree/base/{model,chosen/bootargs}` -> **`Permission denied`** (`uid=2000(shell)`, `context=u:r:shell:s0`, `getenforce = Enforcing`).
  - `ls -la /sys/firmware/devicetree/base/{soc,cpus}/` -> **`Permission denied`**; `su` -> `inaccessible or not found` (`rc=127`); `adb root` -> `adbd cannot run as root in production builds`.
- **Auslesbare Strukturdaten (Verzeichnis-/Symbol-Ebene ohne Property-Werte)**:
  - Root (`out/dist/live-dtb-subdirs.txt`): Eigenschaften `#address-cells`, `#size-cells`, `compatible`, `interrupt-parent`, `model`, `name`, `qcom,board-id`, `qcom,msm-id` (kein `qcom,pmic-id` am Root).
  - `/chosen`: `bootargs`, `kaslr-seed`, `linux,initrd-end`, `linux,initrd-start`, `name`, `phandle`, `stdout-path` (**kein `framebuffer0`**).
  - `/reserved-memory`: `58` Subnodes (inkl. `ramoops_region` und `splash_region`).
  - `/__symbols__` (`out/dist/live-dtb-symbols.txt`): `1,470` Einträge (inkl. `clock_dispcc`, `disp_cc_mdss_core_gdsc`, `mdss_mdp`, `mdss_dsi0/1`, `usb0`, `usb2_phy0`, `usb_qmp_dp_phy`, `ufshc_mem`, `ufsphy_mem`, `qupv3_se0..12_*`).
  - `/idle-states`: `cluster-d4`, `cluster-e3`, `gold-c4`, `silver-c4`; `/ddr-regions`: `region0..2`.

### 20.3 Blocker & aktueller Gerätestand

- **Abbruch nach Schritt 2 (`PACKAGE_BLOCKED #11 live_dtb_readback_denied`)**: Da beide Device-Tree-Pfade (`/proc/device-tree/` und `/sys/firmware/devicetree/base/`) sowie `/sys/firmware/fdt` für `shell` (`SELinux Enforcing`) `Permission denied` liefern und weder `su` noch `adb root` verfügbar sind, ist kein Live-DTB-Blob-Readback möglich. Gemäß Auftragsabbruchbedingung wurden Schritt 3 (`adb reboot bootloader`) und Schritt 4 (`test4-v1`..`v4`) **nicht** ausgeführt.
- **Aktueller Gerätestand**: `b45e5986` läuft im Stock-Android 12 auf Slot `_a` mit aktivem ADB (`b45e5986 device`, `sys.boot_completed=1`).

---

## 21. Kernel-Log-Readback, E8-Bestätigung & V1-Test (`test5-v1`, cont15, 2026-12-07)

### 21.1 Kernel-Log- & Live-DTB-Readback (nur lesend unter Stock-Android 12)

1. **Logcat / dmesg / pstore / Dropbox (`b45e5986`, Stock-A12 `S.202206110251`, `uid=2000`, `SELinux Enforcing`)**:
   - `out/dist/logcat-kernel.txt`: `0` B (`logcat -b kernel` leer; `out/dist/logcat-all.txt` `2,893,461` B / `24,276` Zeilen enthält nur `crash`, `events`, `radio`, `system`, `main`).
   - `out/dist/dmesg.txt`: `dmesg: klogctl: Permission denied`.
   - `out/dist/lastkmsg-ls.txt`: `/proc/last_kmsg: No such file or directory`, `/sys/fs/pstore/: Permission denied`.
   - `out/dist/bootreason.txt`: `bootloader,1517231264` / `bootloader,1517219257` / `bootloader,1517188245` / `bootloader,1517141943`.
   - `out/dist/logcat-crash.txt` (`457` B): nur `2` Stock-`init`-`SIGABRT`-Meldungen (`crash_dump helper failed to exec, or was killed`).
   - `out/dist/dropbox.txt` (`2,000` Zeilen / `135,199` B) & `out/dist/dropbox-index.txt` (`117` Einträge: `87x system_server_wtf`, `17x SYSTEM_BOOT`, `6x event_data`, `5x storage_trim`, `2x event_log`): kein `SYSTEM_LAST_KMSG`, kein Kernel-Panic/Oops.
   - **Keyword-Audit (`logcat-all.txt` & `dropbox.txt`)**:
     - `0` Treffer in beiden Dateien für `panic`, `Oops`, `Unable to handle`, `Call trace`, `internal error`, `Kernel panic`, `subsystem restart`, `reboot: `, `qcom_geni`, `dispcc`, `ufshcd`, `dwc3`, `simple-framebuffer`.
     - Ausschließlich Userspace-/Substring-Treffer in `logcat-all.txt`: `BUG:` (`4`x `debug:` in `heytap.market`/`OplusWIFICapCenterManager`), `watchdog` (`5`x `Watchdog`/`adbd`), `rpmh` (`196`x `RpmhManager`/`midas@1.0-service` `errno:2` auf `/sys/power/rpmh_stats/*`), `spmi` (`2`x `com.tencent.qqspmi`/`getSPMiid`), `drm` (`148`x `HWDeviceDRM`/`DRMPanelFeatureMgr`/`MediaPlayer`).
     - Letzte Logcat-Zeile: `01-29 14:29:19.238  1282  1282 D vendor.oplus.hardware.charger@1.0-service: wireless adapter power -22`.
   - **Ergebnis**: Kein Kernel-Log unseres Mainline-Kernels über `logcat`/`dmesg`/`pstore`/`dropbox` auslesbar → kein V5-Panic-Fix möglich, weiter mit inkrementellem **V1**.
2. **Live-DTB-Werte — E8 bestätigt (`out/dist/live-base.tar` & `dd`/`od`)**:
   - `out/dist/live-base.tar` (`43,520` B) nach `out/dist/live-base-fs` entpackt: `83` Verzeichnisse, `0` reguläre Property-Dateien (`find ... -type f` = `0`).
   - `dd if=/proc/device-tree/{chosen/bootargs,model}` und `/sys/firmware/devicetree/base/{chosen/bootargs,model}` liefern jeweils `Permission denied` (`0 bytes copied`).
   - **E8**: Das Auslesen von Live-DTB-Property-Werten ist auf diesem Stock-Production-Build (`uid=2000`, `SELinux Enforcing`) unmöglich.

### 21.2 V1-Test (`test5-v1` — `vendor_boot-v1.img`, nur `/chosen/bootargs` auf Stock-`dtb0`)

1. **Aufbau & Offline-Verifikation (`out/dist/test5/`)**:
   - Basis `out/dist/test2/stock_base.dts` (strukturell exaktes Stock-`dtb0`), ausschließlich `/chosen/bootargs` ersetzt durch `earlycon=tty0,115200n8 console=tty0,115200n8 console=ttyMSM0,115200n8 console=ttyGS0,115200n8 ignore_loglevel loglevel=8 initcall_debug printk.time=1 clk_ignore_unused pd_ignore_unused nokaslr` (`out/dist/test5/v1.dts`).
   - `dtc -@ -I dts -O dtb` → `out/dist/test5/v1_raw.dtb` (`493,300` B, `sha256: abb141d87202d4213843b11633907ae4067e2fb213cb5d6bdc655f46f242e4f2`), per [`tools/mkvendorboot_dtb_inplace.py`](../tools/mkvendorboot_dtb_inplace.py) auf `493,518` B in-place in `/home/gregor/mb009-build/rescue/stock-partitions/vendor_boot_a_A12.img` eingesetzt + Stock-Tail `[14602240..201326592)` → `out/dist/test5/vendor_boot-v1.img` (`201,326,592` B, `sha256: a3d5c20e33817d7c9c2c1d3f1eb06aa8adb208d4e833a4ae2bf573a94e06c37d`).
   - Byte-Diff gegen Stock: `332,112` Bytes ausschließlich in `[12619790..13113292]` (innerhalb `dtb0` `[12619776..13113294)`). `fdtoverlay` gegen `/tmp/dtbo_ferrari.dtb`: `rc=0` auf `v1_raw.dtb` und eingebettetem `v1_emb.dtb` (`sha256: f32bbc1ccb930b6e674c88c3325d520a88276582611589cf0bf134e62cb2fdbb`).
2. **Hardware-Flash & 120-s-Messung (`b45e5986`, Slot `_a`, `label=test5-v1`)**:
   - `adb -s b45e5986 reboot bootloader` → nach `8` s Fastboot (`18d1:d00d`, `is-userspace: no`, `product: taro`, `unlocked: yes`, `current-slot: a`, `slot-retry-count:a: 7`, `slot-unbootable:a: no`).
   - Flash (`21:37:00Z .. 21:37:08Z`): `boot_a` = `out/dist/boot.img` (`9,830,400` B, `Image.gz`, Header v4, `sha256: 80354e7c45f951cd3dfe2397038624410d36be31019f23d4574d30905c36ebea`, `0.526s` OKAY), `vendor_boot_a` = `out/dist/test5/vendor_boot-v1.img` (`7.258s` OKAY), `set_active a` (`0.032s` OKAY), `reboot` (`0.051s` OKAY).
   - **Ergebnis (`21:37:08Z .. 21:39:08Z`, 120 s)**: **`RESULT=DEAD`** (`DETAIL=timeout_120s`, `ELAPSED_S=120`, `FIRST_FB_S=None`, `FASTBOOT_SEEN=0`, `ADB_SEEN=0`, `GADGET_SEEN=0`, `TTY_SEEN=0`, `QCOM_SEEN=0`). `journalctl -k`: `Dez 07 22:37:08 vmware007 kernel: usb 1-1: USB disconnect, device number 56`, danach keine USB-Enumeration. Rohlog in `out/dist/flash-test.log`.

### 21.3 Bewertung & aktueller Blocker

- **V1 bestätigt Kernel-Pfad**: Auch mit exakt strukturiertem Stock-`dtb0` und nur geänderten `/chosen/bootargs` wird `vendor_boot-v1.img` vom ABL ohne Fastboot-Fallback akzeptiert und startet unseren Mainline-Kernel, der vor USB-Init im Boot-Pfad stehenbleibt (`DEAD`).
- **Blocker (`PACKAGE_BLOCKED #10 v1_dead_needs_button_recovery`)**: Vor jedem weiteren Flash sind **(1) ein Foto des Displays** (ob Kernel-Text auf dem Panel sichtbar ist) und **(2) manuelle Tasten-Recovery in Bootloader-Fastboot (`18d1:d00d`)** nötig (`Vol+ + Power` bis schwarz, loslassen, sofort `Vol-` halten).

---

## 22. V2-Test (`test5-v2` — V1 + `stdout-path = "framebuffer0"`, cont16, 2026-12-08)

### 22.1 Pre-Flash-Zustand (`b45e5986`, Bootloader-Fastboot)

- `pgrep -a -x fastboot` leer (kein Konkurrent).
- `fastboot -s b45e5986` Read-Only-Check: `current-slot: a`, `slot-retry-count:a: 7` (`< 8`, `>= 5`), `slot-unbootable:a: no`, `unlocked: yes`, `is-userspace: no`, `product: taro`.
- Vor dem Flash einmalig `fastboot -s b45e5986 set_active a` (`0.032s` OKAY), `slot-retry-count:a` blieb `7`.

### 22.2 Aufbau & Offline-Verifikation (`out/dist/test5/`)

- Basis `out/dist/test5/v1.dts` (strukturell exaktes Stock-`dtb0`, V1-`bootargs` unverändert); ausschließlich `/chosen/stdout-path` von `"/soc/qcom,qup_uart@99c000:115200n8"` auf `"framebuffer0"` geändert (`out/dist/test5/v2.dts`).
- `dtc -@ -I dts -O dtb` (`rc=0`) → `out/dist/test5/v2_raw.dtb` (`493,280` B, `sha256: 24fbf3b9ef4ac546fe871ceff2c4745302ee50b023dce6bf35d140660f7258ad`).
- Per [`tools/mkvendorboot_dtb_inplace.py`](../tools/mkvendorboot_dtb_inplace.py) auf `493,518` B in-place in `/home/gregor/mb009-build/rescue/stock-partitions/vendor_boot_a_A12.img` eingesetzt (`out/dist/test5/vendor_boot-v2.part`, `14,602,240` B, `sha256: f1581d03fa88f1341e986fc8c8f555367804cf108286aacdc699c779c6dc7fb4`) + Stock-Tail `[14602240..201326592)` → `out/dist/test5/vendor_boot-v2.img` (`201,326,592` B, `sha256: d08e839f225cca4ff9aeefee6ca1a600e86ecee7e98c27449b9d429a93e234e8`).
- Eingebettetes `out/dist/test5/v2_emb.dtb`: `493,518` B, `sha256: 72b00bdb53f7bc267a28e4f934090c100f3983fc7924a3f8faab66113330b7f1`.
- Byte-Diff gegen Stock `vendor_boot_a_A12.img` und gegen Stock-`dtb0` (`out/dist/dtb0-stock.bin`): `349,611` Bytes, ausschließlich in `[12619790..13113292]` (strikt innerhalb `dtb0`-Fenster `[12619776..13113294)`).
- `fdtoverlay` gegen `/tmp/dtbo_ferrari.dtb`: **`rc=0`** auf `v2_raw.dtb` (`v2_raw_merged.dtb`) und eingebettetem `v2_emb.dtb` (`v2_emb_merged.dtb`); `fdtget` bestätigt `/chosen/stdout-path == "framebuffer0"` vor und nach Overlay-Merge.

### 22.3 Hardware-Flash & 120-s-Messung (`b45e5986`, Slot `_a`, `label=test5-v2`)

- Flash (`01:58:25Z .. 01:58:33Z`): `boot_a` = `out/dist/boot.img` (`9,830,400` B, `sha256: 80354e7c45f951cd3dfe2397038624410d36be31019f23d4574d30905c36ebea`, `0.509s` OKAY), `vendor_boot_a` = `out/dist/test5/vendor_boot-v2.img` (`7.361s` OKAY), `set_active a` (`0.032s` OKAY), `reboot` (`0.051s` OKAY, `REBOOT_TS=2026-12-08T01:58:33Z`).
- **Ergebnis (`01:58:33Z .. 02:00:33Z`, 120 s)**: **`RESULT=DEAD`** (`DETAIL=timeout_120s`, `ELAPSED_S=120`, `FIRST_FB_S=None`, `FASTBOOT_SEEN=0`, `ADB_SEEN=0`, `GADGET_SEEN=0`, `TTY_SEEN=0`, `QCOM_SEEN=0`). `journalctl -k`: `Dez 08 02:58:32 vmware007 kernel: usb 1-1: USB disconnect, device number 57`, danach keine USB-Re-Enumeration. Rohlog in `out/dist/flash-test.log`.

### 22.4 Bewertung & aktueller Blocker (`test5-v2`)

- **ABL-Akzeptanz bestätigt**: Auch mit `stdout-path = "framebuffer0"` + V1-`bootargs` im in-place Stock-`dtb0` kein Fastboot-Fallback (< 15 s) — ABL akzeptiert V2 und springt in den Kernel-Pfad, der erneut vor USB-Init hängenbleibt (`DEAD`).
- **Blocker (`PACKAGE_BLOCKED #10 v2_dead_needs_display_photo`)**: Display-Foto vom Owner erforderlich (ist mit V2 Framebuffer-Text sichtbar?) sowie Tasten-Recovery vor dem nächsten Flash (`Vol+ + Power` bis schwarz, loslassen, sofort `Vol-` halten).
- **Nächste Hypothese (abhängig vom Display-Foto)**: Falls das Display weiter nur das realme-Logo zeigt, fehlt in Stock-`dtb0` der `/chosen/framebuffer` (`simple-framebuffer`)-Knoten (und im Base-`dtb0` `splash_region`, das erst `dtbo_ferrari` `fragment@99` ohne `no-map` injiziert), sodass `stdout-path = "framebuffer0"` allein kein `simpledrm`/`fbcon` binden kann → nächster Schritt V3 (`/chosen/framebuffer@b8000000` mit Clocks/Power-Domain auf Stock-`dtb0`). Falls Text sichtbar ist, liefert das Foto direkt die Abbruchstelle im Kernel-Boot.

---

### 22.5 V2-Panel-Console (`test6-v2` — Top-Level `/framebuffer@b8000000` + `/chosen/framebuffer0`, 2026-12-08)

#### Symbol-/Phandle-Prüfung gegen Stock-`dtb0` (`out/dist/live-dtb-symbols.txt`, `out/dist/test2/stock_base.dts`)

Vor dem Bau von `test6-v2` wurden alle 7 Bezeichner des mb005-Musters (`devices/mb005/rebuild.md`, `out/dist/test3/t3_mainline.dts` L20–30) gegen Stock-`dtb0` geprüft:

| Ziel-Bezeichner (mb005 / `t3_mainline`) | Befund in Stock-`dtb0` (`live-dtb-symbols.txt` & `stock_base.dts`) | Entscheidung für `test6-v2` & Begründung |
|---|---|---|
| `dispcc` | Fehlt unter diesem Namen; Stock-Symbol ist `clock_dispcc = "/soc/clock-controller@af00000"` (`live-dtb-symbols.txt` L251, `stock_base.dts` L21385, `phandle = <0x25>`, `compatible = "qcom,waipio-dispcc", "syscon"`, ohne `#power-domain-cells`) | `compatible = "qcom,waipio-dispcc"` bindet in Linux 7.3 nicht ([`dispcc-sm8450.c`](../drivers/clk/qcom/dispcc-sm8450.c#L1792) prüft nur `"qcom,sm8450-dispcc"`). |
| `MDSS_GDSC` | Fehlt auf `0x25` (`clock-controller@af00000` hat kein `#power-domain-cells`); Stock hat `disp_cc_mdss_core_gdsc = "/soc/qcom,gdsc@af09000"` (`phandle = <0x2b>`, `compatible = "qcom,gdsc"` Regulator-GDSC ohne `#power-domain-cells`) | **`power-domains` weggelassen**, da im unveränderten Stock-`dtb0` kein Genpd-Provider mit `#power-domain-cells` existiert. |
| `DISP_CC_MDSS_AHB_CLK` | Stock-Phandle in `qcom,mdss_mdp@ae00000` (`stock_base.dts` L17779): `<0x25 0x01>` (`iface_clk`) | **`clocks` weggelassen** (`clk_ignore_unused pd_ignore_unused` bleiben in V1-`bootargs`): Referenziert `/framebuffer@b8000000` `<0x25 ...>` bzw. `<0x23 ...>`, liefern `of_clk_get()` / `of_clk_get_hw_from_clkspec()` ([`drivers/clk/clk.c`](../drivers/clk/clk.c#L5345-L5364)) permanent `-EPROBE_DEFER`, sodass [`simpledrm_device_init_clocks()`](../drivers/gpu/drm/sysfb/simpledrm.c#L315-L319) die Probe sofort abbricht. |
| `GCC_DISP_HF_AXI_CLK` | Stock-Phandle (`clock_gcc` L21382, `0x23`): `<0x23 0x1c>` (`gcc_bus`, L17779) | Weggelassen (wie oben, `compatible = "qcom,waipio-gcc"` bindet in Linux 7.3 [`gcc-sm8450.c`](../drivers/clk/qcom/gcc-sm8450.c#L3406) nicht). |
| `GCC_DISP_SF_AXI_CLK` | Stock-Phandle: `<0x23 0x1d>` (`gcc_nrt_bus`, L17779) | Weggelassen (wie oben). |
| `DISP_CC_MDSS_VSYNC_CLK` | Stock-Phandle: `<0x25 0x4b>` (`vsync_clk`, L17779) | Weggelassen (wie oben). |
| `DISP_CC_MDSS_MDP_CLK` | Stock-Phandle: `<0x25 0x3c>` (`branch_clk`, L17779) | Weggelassen (wie oben). |

#### Aufbau, Verifikation & Hardware-Messung (`label=test6-v2`)

- **Aufbau (`out/dist/test6/`)**:
  - Basis `out/dist/test5/v1.dts` (strukturell exaktes Stock-`dtb0` mit V1-`bootargs`); **ausschließlich** ergänzt:
    - `/chosen/stdout-path = "framebuffer0";`
    - `/chosen/framebuffer0 = <0x56e>;`
    - Top-Level `/framebuffer@b8000000` (`compatible = "simple-framebuffer"`, `reg = <0x00 0xb8000000 0x00 0x2b00000>`, `width = <0x438>`, `height = <0x96c>`, `stride = <0x10e0>`, `format = "a8r8g8b8"`, `phandle = <0x56e>`)
    - `/__symbols__/framebuffer0 = "/framebuffer@b8000000";`
  - `dtc -@ -I dts -O dtb` → `out/dist/test6/v2_raw.dtb` (`493,552` B); verlustfreie Suffix-Deduplizierung der DT-Strings → `out/dist/test6/v2_dedup.dtb` (`492,703` B, `sha256: 58ee1218fa401ffbdce7fd08b86d714691e74deceaeb18c3432144062aebc1bb`, `815` B Reserve im `493,518`-B-Slot; `dtc -I dtb -O dts` Roundtrip-Diff `0` B gegen `v2_raw.dtb`).
  - Per [`tools/mkvendorboot_dtb_inplace.py`](../tools/mkvendorboot_dtb_inplace.py) in Stock `vendor_boot_a_A12.img` eingesetzt + Stock-Tail `[14602240..201326592)` → `out/dist/test6/vendor_boot-v2.img` (`201,326,592` B, `sha256: cbcd9a2b9b661b57a098d57647054428c7f767deaac0311cb8cd6513ffd04c07`), eingebettetes `v2_emb.dtb` (`493,518` B, `sha256: e2880e599add1663b0fc3edc335800e1ff383e82f90b983b907a4d8dc348ac01`).
  - **Byte-Diff gegen Stock**: exakt **`337,811`** Bytes, ausschließlich in `[12619791..13113292]` (`outside_dtb0 = 0`).
  - **`fdtoverlay` gegen `/tmp/dtbo_ferrari.dtb`**: `rc=0` auf `v2_dedup.dtb` und eingebettetem `v2_emb.dtb`; `fdtget` auf `v2_emb_merged.dtb` bestätigt `stdout-path = "framebuffer0"`, `framebuffer0 = 1390 (0x56e)`, V1-`bootargs`, `/framebuffer@b8000000` (`simple-framebuffer`, `0xb8000000`, `0x2b00000`, `1080x2412`, stride `4320`, `a8r8g8b8`) und `/reserved-memory/splash_region`.
- **Pre-Flash (`2026-12-08T07:11:49Z`, Unit `b45e5986`, Fastboot `18d1:d00d`)**:
  - `pgrep -a -x fastboot` leer, `unlocked: yes`, `current-slot: a`, `slot-retry-count:a: 7` (`< 8`), `slot-unbootable:a: no`, `product: taro`, `is-userspace: no`.
- **Flash & 120-s-Messung (`07:11:51Z .. 07:13:59Z`, `label=test6-v2`)**:
  - `boot_a` = `out/dist/boot.img` (`sha256: 80354e7c45f951cd3dfe2397038624410d36be31019f23d4574d30905c36ebea`, `0.547s` OKAY), `vendor_boot` = `out/dist/test6/vendor_boot-v2.img` (`7.083s` OKAY), `set_active a` (`0.031s` OKAY), `reboot` (`0.051s` OKAY, `REBOOT_TS=2026-12-08T07:11:58Z`).
  - **Ergebnis**: **`RESULT=DEAD`** (`DETAIL=timeout_120s`, `ELAPSED_S=121`, `FIRST_FB_S=None`, `FASTBOOT_SEEN=0`, `ADB_SEEN=0`, `GADGET_SEEN=0`, `TTY_SEEN=0`, `QCOM_SEEN=0`). `journalctl -k`: `Dez 08 08:11:58 vmware007 kernel: usb 1-1: USB disconnect, device number 58`, keine erneute USB-Enumeration.
  - **Bewertung**: ABL akzeptiert auch Top-Level `/framebuffer@b8000000` + `/chosen/framebuffer0` ohne Fastboot-Fallback und springt in den Boot-Pfad; das Gerät stirbt erneut vor USB-Init (`PACKAGE_BLOCKED #10` für Tasten-Recovery + Display-Foto).

---

### 22.6 Offline Early-Death Analysis — P1-priorisierte Ursachenliste (2026-12-08)

Abgleich von `out/dist/test2/stock_base.dts`, `arch/arm64/boot/dts/qcom/sm8450.dtsi`, `out/.config`, `out/dist/boot.img`, `out/dist/initramfs.cpio.gz` und den Linux-7.3-Kernel-Sourcen:

#### P1.1 — `out/dist/boot.img` (Header v4) packt komprimiertes `Image.gz` statt unkomprimiertem `Image`
- **Beleg**:
  - Stock `/home/gregor/mb009-build/rescue/stock-partitions/boot_a_A12.img` (`header_version@40 = 4`) trägt ein **unkomprimiertes** ARM64-`Image` (`ksize = 49,040,756` B, Header-Magic `4d5a0091...ARMd` bei Offset `0x1000`, `img_size = 0x2cb0000`).
  - [`build-gt2pro.sh`](../build-gt2pro.sh#L59-L61) dokumentiert explizit: *„header v4 expects uncompressed Image, not Image.gz“*, nutzt in L119 aber weiterhin `KERNEL_IMAGE="Image.gz"` (`8,788,289` B, Gzip-Magic `1f8b0800`).
  - Seit Fix des defekten `boot.img`-Headers (Abschnitt 3 in `boot-bugs-2026-12-07.md`) wurde **ausschließlich** `Image.gz` geflasht — ein valides Header-v4-`boot.img` mit unkomprimiertem `out/dist/Image` (`20,695,048` B, `img_size = 0x1440000`, `ARMd`) wurde auf SM8450 noch nie getestet.
  - Overlap-Einwand widerlegt: `vendor_boot_a_A12.img` setzt `kernel_addr = 0x8000` und `ramdisk_addr = 0x1000000` (`16` MiB), dennoch bootet der `49,04`-MiB-Stock-Kernel problemlos (ABL v4 platziert Ramdisk kollisionsfrei hinter dem Kernel).
- **Wirkung**: Falls der SM8450-ABL v4 `Image.gz` ohne Gzip-Dekompression nach `0x8000` lädt und anspringt, führt die CPU `0x00088b1f` als Instruktion aus → sofortiger EL1/EL2-Exception-Hang noch vor `head.S`, was identisches `DEAD` ohne Ausgabe über alle DTB-Varianten (`dtb0-stock`, `V1`, `test5-v2`, `T2.1`, `t3_mainline`, `test6-v2`) erklärt.

#### P1.2 — Stock-`dtb0`-Compatibles binden in Linux 7.3 keine Clocks, Pinctrl, UART oder USB (`gadget-setup.sh` ohne UDC)
- **Beleg**:
  - Stock-`dtb0` (`out/dist/test2/stock_base.dts`): `clock-controller@100000` (`"qcom,waipio-gcc"`, L761), `clock-controller@af00000` (`"qcom,waipio-dispcc"`, L801), `pinctrl@f000000` (`"qcom,waipio-pinctrl"`, L1477), `qcom,qup_uart@99c000` (`"qcom,msm-geni-console"`, L10416), `ssusb@a600000` (`"qcom,dwc-usb3-msm"`, L11709), `hsphy@88e3000` (`"qcom,usb-hsphy-snps-femto"`, L11789).
  - Mainline-Treiber matchen diese Strings nicht: [`gcc-sm8450.c`](../drivers/clk/qcom/gcc-sm8450.c#L3406) (`"qcom,gcc-sm8450"`), [`dispcc-sm8450.c`](../drivers/clk/qcom/dispcc-sm8450.c#L1792) (`"qcom,sm8450-dispcc"`), [`qcom_geni_serial.c`](../drivers/tty/serial/qcom_geni_serial.c#L2194) (`"qcom,geni-debug-uart"`), [`dwc3-qcom.c`](../drivers/usb/dwc3/dwc3-qcom.c#L842) (`"qcom,snps-dwc3"`), [`phy-qcom-snps-femto-v2.c`](../drivers/phy/qualcomm/phy-qcom-snps-femto-v2.c#L499-L500) (`"qcom,sm8150-usb-hs-phy"`).
  - `out/dist/initramfs.cpio.gz` (`/init` → `/sbin/gadget-setup.sh`) wartet `UDC_TIMEOUT_S=5` auf `/sys/class/udc/a600000.usb` und bricht ohne UDC ab. Selbst bei komplettem Kernel-Boot bis `/init` bleibt USB unter reinem Stock-`dtb0` tot (nur Panel-Konsole via `simpledrm` kann ohne `dwc3` sichtbar werden).

#### P1.3 — `splash_region` ohne `no-map` in `dtbo_ferrari` & `stdout-path = "framebuffer0"` ohne Alias
- **Beleg**:
  - `dtbo_ferrari` `fragment@99` injiziert `/reserved-memory/splash_region` (`0xb8000000`, `0x2b00000`) ohne `no-map;`, sodass [`simpledrm.c`](../drivers/gpu/drm/sysfb/simpledrm.c#L775) per `devm_ioremap_wc` auf einen Bereich zugreift, der zugleich im gecachten Kernel-Linear-Map liegt (Cache-Attribut-Alias; auf Systemen mit TZ/Display-Firewall potenzieller Bus-Fault, falls kein `no-map` gesetzt ist).
  - [`drivers/of/base.c`](../drivers/of/base.c#L1958) / [`L1006-L1025`](../drivers/of/base.c#L1006-L1025): `stdout-path = "framebuffer0"` ohne `/aliases/framebuffer0` lässt `of_stdout = NULL` (unkritisch für `fbcon`/`tty0`, da `console=tty0` per Cmdline gesetzt ist; `earlycon=tty0,115200n8` liefert in [`drivers/tty/serial/earlycon.c`](../drivers/tty/serial/earlycon.c#L213) harmlos `-ENOENT`).

#### Geprüfte Nicht-Blocker (keine Abort-Ursache, mit Datei-/Zeilen-Beleg)
- **`/memory`**: `stock_base.dts` L8–9, L18–21 (`#address-cells = <2>`, `#size-cells = <2>`, `device_type = "memory"`, `reg = <0 0 0 0>`) entspricht `sm8450.dtsi` L32–33, L499–503 (`reg = <0 0xa0000000 0 0>`). [`early_init_dt_scan_memory()`](../drivers/of/fdt.c#L1037-L1089) überspringt `size == 0` (L1072) und erwartet die dynamische Befüllung durch den ABL, was für Stock-`dtb0` durch den laufenden Stock-Boot belegt ist.
- **CPUs / PSCI / Idle-States**: `stock_base.dts` L463–731 (`/cpus`, `/idle-states`) + L1172–1227 (`/soc/psci`, `arm,psci-1.0`) sind für Linux 7.3 bindungsfähig: [`psci_dt_init()`](../drivers/firmware/psci/psci.c#L815) sucht baumweit, [`cpu_ops.c`](../arch/arm64/kernel/cpu_ops.c#L68) liest `enable-method = "psci"`, [`cpuidle-psci.c`](../drivers/cpuidle/cpuidle-psci.c#L350) + [`dt_idle_states.c`](../drivers/cpuidle/dt_idle_states.c) folgen `cpu-idle-states`-Phandles (`0x04`/`0x0d`), und [`cpuidle-psci-domain.c`](../drivers/cpuidle/cpuidle-psci-domain.c#L180-L192) bindet `/soc/psci` (via `/soc` `simple-bus`). Abweichungen (`"qcom,kryo"` vs `"qcom,kryo780"`, `qcom,cpufreq-hw-epss` `#freq-domain-cells = <2>` vs `<1>` in `sm8450.dtsi` L5259–5270) deaktivieren nur `cpufreq`, brechen den Boot aber nicht ab.
- **`reserved-memory` (`ramoops_region`)**: `stock_base.dts` L364–372 (`alloc-ranges = <0 0 0xffffffff 0xffffffff>`, `size = 0x240000`, `console-size = 0x40000`, `pmsg-size = 0x200000`, `mem-type = 2`) ist für [`of_reserved_mem.c`](../drivers/of/of_reserved_mem.c#L486-L523) (`start = 0`, `end = U64_MAX`) und [`fs/pstore/ram.c`](../fs/pstore/ram.c#L646-L760) (`mem-type` wird geparst, `record-size` default `0`, `L757` prüft `console/pmsg != 0`) gültig — fehlt nur `dmesg-ramoops-*` bei Oops/Panic.
- **Kernel-Config (`out/.config`)**: `CONFIG_DRM_SIMPLEDRM=y` (L3478), `CONFIG_FB=y` (L3502), `CONFIG_DRM_FBDEV_EMULATION=y` (L3213), `CONFIG_USB_DWC3=y` (L3802), `CONFIG_USB_GADGET=y` (L3918), `CONFIG_USB_CONFIGFS_ACM=y` (L3955), `CONFIG_ARM64_4K_PAGES=y` (L437; `# CONFIG_ARM64_16K_PAGES is not set` L438), `# CONFIG_RANDOMIZE_BASE is not set` (L557), `# CONFIG_PCI is not set` (L1453). Core-Matching-Treiber (`CONFIG_QCOM_PDC=y` L5469, `CONFIG_QCOM_RPMH=y` L4702 mit 3 IRQs & `drv-id = 2` passend zu [`rpmh-rsc.c`](../drivers/soc/qcom/rpmh-rsc.c#L1107), `CONFIG_QCOM_SMEM=y` L4703, `CONFIG_SPMI_MSM_PMIC_ARB=y` L2355) sind aktiv.
- **`out/dist/boot.img`-Header**: `ANDROID!`, `header_version@40 = 4`, `header_size = 1584`, `kernel_size = 8,788,289` (`[4096..8792385)`), `ramdisk_size = 1,034,649` (`[8794112..9828761)`), `os_version = 0`, `sig_size = 0` — kein Datei-Overlap.

---

## 23. P1.1-Fix (`boot-image.img` unkomprimiert) & P1.2-Adaptionspfad auf Stock-`dtb0` (cont17, 2026-12-08)

### 23.1 P1.1 — Unkomprimiertes `Image` in `boot-image.img` & Fix in `build-gt2pro.sh` (offline)

- **Script-Fix ([`build-gt2pro.sh`](../build-gt2pro.sh#L119))**: Default `KERNEL_IMAGE` von `"Image.gz"` auf `"Image"` umgestellt (passend zum Header-Kommentar *„header v4 expects uncompressed Image, not Image.gz“*, L59–61), Flag `--kernel-uncompressed` ergänzt (`--kernel Image.gz` bleibt für expliziten Override erhalten), Kbuild-Targets auf `(Image Image.gz "${DTB_REL}")` gesetzt.
- **Erzeugte & verifizierte Images (altes `boot.img` unverändert erhalten)**:
  - **Bisheriges `out/dist/boot.img` (`Image.gz`, erhalten)**: `9,830,400` B, `sha256: 80354e7c45f951cd3dfe2397038624410d36be31019f23d4574d30905c36ebea` (`kernel_size = 8,788,289`, Gzip `1f8b0800`).
  - **Neues `out/dist/boot-image.img` (unkomprimiertes `out/dist/Image`)**: `21,737,472` B, `sha256: b537db8dac48c3d7d591e33a3142dc9229d14e6a36a32701c0e1cbd7ad7376cd`, gebaut via `DIST_DIR=/tmp/dist-uncomp ./build-gt2pro.sh --skip-kernel` mit identischer Cmdline und identischer `initramfs.cpio.gz` (`1,034,649` B, `sha256: 11d9d06c...`).
  - **Binäre Header-v4-Prüfung (`out/dist/boot-image.img`)**: `magic = b'ANDROID!'`, `header_version@40 = 4`, `header_size@20 = 1584`, `os_version = 0`, `sig_size = 0`, `kernel_size@8 = 20,695,048` (`== out/dist/Image`, `sha256: 7e801965...`, ARM64-Magic `1f2003d5...ARMd`), `ramdisk_size@12 = 1,034,649` (`1f8b0800`), Datei-Spans `[0..1584)` Header, `[4096..20699144)` Kernel, `[20701184..21735833)` Ramdisk — **kein Overlap**, `unpack_bootimg` + `cmp` gegen `Image` OK.
- **Hardware-Flash (`test7-uncompimg`, `2026-12-08T07:36:52Z .. 07:39:03Z`, `b45e5986`, Slot `_a`)**:
  - **Pre-Flash**: `pgrep -a -x fastboot` leer, `unlocked: yes`, `current-slot: a`, `slot-retry-count:a: 7` (`< 8`), `slot-unbootable:a: no`, `product: taro`, `is-userspace: no`.
  - **Flash**: `boot_a` = `out/dist/boot-image.img` (`21,737,472` B, `sha256: b537db8dac48c3d7d591e33a3142dc9229d14e6a36a32701c0e1cbd7ad7376cd`, `0.942s` OKAY), `vendor_boot` = byte-exakter Stock `vendor_boot_a_A12.img` (`201,326,592` B, `sha256: 9b5b31b8b5f30f04cae7f13a8110a128f648f226fce9d5c6c7f848ba9b3e472b`, `7.593s` OKAY), `set_active a` (`0.032s` OKAY), `reboot` (`0.051s` OKAY, `REBOOT_TS=2026-12-08T07:37:02Z`).
  - **120-s-Ergebnis (`out/dist/flash-test.log`)**:
    `=== MEASURE_END 2026-12-08T07:39:03Z RESULT=DEAD DETAIL=timeout_120s ELAPSED_S=121 FIRST_FB_S=None FASTBOOT_SEEN=0 ADB_SEEN=0 GADGET_SEEN=0 TTY_SEEN=0 QCOM_SEEN=0 ===`
    (`journalctl -k`: `Dez 08 08:37:02 vmware007 kernel: usb 1-1: USB disconnect, device number 59`, keine erneute USB-Enumeration).
  - **Bewertung — P1.1 falsifiziert**: Auch das unkomprimierte `Image` (`out/dist/boot-image.img`, Header v4) gegen byte-exakten Stock `vendor_boot_a_A12.img` läuft ohne Fastboot-Fallback in **`DEAD`** vor USB-Init. Die Kompression (`Image.gz` vs. `Image`) war damit **nicht** die alleinige Todesursache; weitere Isolation erfordert einen aktiven Ausgabekanal (`simpledrm`-Panel oder UART) bzw. P1.2-DTB-Bindings. Blocker: `PACKAGE_BLOCKED #10 uncompimg_dead_needs_button_recovery`.

### 23.2 P1.2-Adaptionspfad — Minimale Stock-`dtb0`-Ergänzungen für Clocks/Pinctrl/UART/USB (offline geplant)

Analyse aller Kandidaten auf Basis von `out/dist/test2/stock_base.dts`, `/tmp/dtbo_ferrari.dtb`, `out/dist/test3/t3_mainline.dts` und den Linux-7.3-Treibern:

#### P1 — Zwingend für UART-/USB-Gadget-Bring-up unter Linux 7.3

| Stock-Node (`stock_base.dts`) | Mainline-`compatible` (exakt) | In-Place machbar vs. Nebenbedingungen | ABL- & DTBO-Befund |
|---|---|---|---|
| `clock-controller@100000` (`clock_gcc`, L760–771) | **`"qcom,gcc-sm8450"`** ([`gcc-sm8450.c`](../drivers/clk/qcom/gcc-sm8450.c#L3406); **nicht** `"qcom,sm8450-gcc"`) | **Ja** (mit `#power-domain-cells = <1>` für `GCC_USB30_PRIM_GDSC`); `reg = <0x100000 0x1f4200>` und `xo_board`/`sleep_clk` passen 1:1. | `0` DTBO-Fixups; bereits in `t3_mainline` (`test3-stockdtb-mainline`) vom ABL akzeptiert. Extra-Compatible `"qcom,gcc-sm8450", "qcom,waipio-gcc", "syscon"` bewahrt Stock-Match. |
| `rsc@17a00000/qcom,rpmhclk` & `rpmhpd` + PM8350/C-Regulatoren | `"qcom,sm8450-rpmh-clk"`, `"qcom,sm8450-rpmhpd"`, `"qcom,pm8350{,c}-rpmh-regulators"` + `/vph-pwr-regulator` | **Erforderlich für `usb2_phy0` (`vdda-pll`/`vdda18`/`vdda33`)** und `dispcc` (`mmcx`), da Stock-SPMI (`qcom,spmi-pmic`) in Linux 7.3 nicht bindet. | Bereits in `t3_mainline.dts` (L8430–8460) vom ABL ohne Fallback akzeptiert. |
| `ssusb@a600000` (`usb0`, L11708) & `hsphy@88e3000` (`usb2_phy0`, L11788) | **`"qcom,snps-dwc3"`** ([`dwc3-qcom.c`](../drivers/usb/dwc3/dwc3-qcom.c#L842)) & **`"qcom,sm8150-usb-hs-phy"`** ([`phy-qcom-snps-femto-v2.c`](../drivers/phy/qualcomm/phy-qcom-snps-femto-v2.c#L499)) | **In-Place nicht direkt ausreichend**: (1) `dtbo_ferrari` `fragment@23` überschreibt `usb0` + `dwc3@a600000` mit `usb-role-switch;` und `dr_mode = "otg";` (ohne Type-C-Switch); (2) `hsphy@88e3000` hat `clock-names = "ref_clk_src"` + `vdd-supply` statt `"ref"` + `"vdda-pll"`, `"vdda33"`, `"vdda18"` (`phy-qcom-snps-femto-v2.c` L81–83, L161, L597); (3) `ssusb` nutzt `USB3_GDSC-supply` statt `power-domains = <&gcc 3>` und `usb-phy` statt `phys`/`phy-names`. | **Empfohlener P1-Weg**: Stock `usb0` (`status = "disabled"`) und `usb2_phy0` für DTBO `fragment@23`/`@47` belassen und parallele Mainline-Nodes `phy-ml@88e3000` + `usb-ml@a600000` (`peripheral`, `high-speed`, `qcom,select-utmi-as-pipe-clk`, ohne `usb-role-switch`) anlegen (wie `t3_mainline.dts` L11819–11855, bereits ABL-akzeptiert). |
| `qupv3_0_geni_se@9c0000` (`L10381`) + `qcom,qup_uart@99c000` (`L10415`) | Parent `"qcom,geni-se-qup"` (bereits identisch); Child **`"qcom,geni-debug-uart"`** ([`qcom_geni_serial.c`](../drivers/tty/serial/qcom_geni_serial.c#L2194)) | **Ja** in-place (oder als `geniqup-ml@9c0000/serial@99c000` wie `t3_mainline.dts` L11857): Parent braucht `clocks = <0x23 0x86 0x23 0x87>` (`clock-names = "m-ahb", "s-ahb"`), Child braucht `clock-names = "se"` und `clocks = <0x23 0x64>` (abhängig von `clock_gcc`). | `0` DTBO-Fixups auf `qupv3_se7_2uart`; in `t3_mainline` ABL-akzeptiert. |

#### P2 — Display-Clocks, Pinctrl & `splash_region` `no-map`

| Stock-Node (`stock_base.dts`) | Mainline-`compatible` (exakt) | Besonderheit / Risiko |
|---|---|---|
| `clock-controller@af00000` (`clock_dispcc`, L800) | **`"qcom,sm8450-dispcc"`** ([`dispcc-sm8450.c`](../drivers/clk/qcom/dispcc-sm8450.c#L1792)) | Braucht `#power-domain-cells = <1>`, `power-domains` (`rpmhpd` MMCX), und `clocks` inkl. `bi_tcxo`, `bi_tcxo_ao`, `<0x23 0x1b>` (`gcc_disp_ahb_clk`), `sleep_clk` (`t3_mainline.dts` L830–841, ABL-akzeptiert). Erst nach P2-Bindung dürfen `clocks`/`power-domains` an `/framebuffer@b8000000` gesetzt werden. |
| `pinctrl@f000000` (`tlmm`, L1476) | **`"qcom,sm8450-tlmm"`** ([`pinctrl-sm8450.c`](../drivers/pinctrl/qcom/pinctrl-sm8450.c#L1667)) | **Achtung Registerbasis-Falle**: Stock hat `reg = <0xf000000 0x1000000>`, Mainline [`sm8450.dtsi`](../arch/arm64/boot/dts/qcom/sm8450.dtsi#L3797) & [`pinctrl-msm.c`](../drivers/pinctrl/qcom/pinctrl-msm.c#L1622-L1626) erwarten `reg = <0x0f100000 0x300000>` + `gpio-ranges = <&tlmm 0 0 211>`. Ein bloßes Anhängen von `"qcom,sm8450-tlmm"` ohne `reg`-Anpassung verschiebt alle Pin-Register um `-0x100000`. Da ABL UART7/USB-HS bereits vorinitialisiert und 10 DTBO-Fragmente `&tlmm` nutzen, erst in P2 mit korrigierter `reg` umstellen. |
| `/reserved-memory/splash_region` + `ramoops@e8000000` | `ramoops` / `cont_splash_region` | `splash_region` (`no-map;`) im Base-DTB verhindert Linear-Map-Alias mit `simpledrm`; `ramoops@e8000000` (`record-size = <0x40000>`, `no-map`) ergänzt `dmesg-ramoops-*` (in `t3_mainline` beides ABL-akzeptiert). |

---

## 24. `test8-uncomp-mainlinedtb` (Unkomprimiertes `Image` + `t3_mainline.dtb`), Testmatrix & Binding-Lücken (cont18, 2026-12-08)

### 24.1 `test8-uncomp-mainlinedtb` — Bau, Offline-Verifikation & Hardware-Messung

- **Images**:
  - `boot`: unverändertes `out/dist/boot-image.img` (`21,737,472` B, unkomprimiertes `Image`, Header v4, `sha256: b537db8dac48c3d7d591e33a3142dc9229d14e6a36a32701c0e1cbd7ad7376cd`).
  - `vendor_boot`: `out/dist/test8/vendor_boot-test8.img` (`201,326,592` B, `sha256: 530e6c00c9372894d1d07e2840800dfb54f5ac97418b72a665e88011e82adcba`), gebaut per [`tools/mkvendorboot_dtb_inplace.py`](../tools/mkvendorboot_dtb_inplace.py) aus `out/dist/test3/t3_mainline.dtb` (`493,518` B, `sha256: e925e408...`, byte-identisch zu `out/dist/test3/vendor_boot-t3_mainline.img`).
  - **Byte-Diff & Overlay-Prüfung**: `355,066` abweichende Bytes gegen Stock `vendor_boot_a_A12.img` (`outside_dtb0 = False`); `fdtoverlay` gegen `/tmp/dtbo_ferrari.dtb` `rc=0` auf eingebettetem `t3_emb.dtb`. `fdtget` auf `t3_emb_merged.dtb` bestätigt `qcom,gcc-sm8450`, `qcom,sm8450-dispcc`, `qcom,sm8450-dwc3 qcom,snps-dwc3`, `qcom,sm8450-usb-hs-phy qcom,usb-snps-hs-7nm-phy`, `qcom,geni-debug-uart`, `stdout-path = "framebuffer0"`, `simple-framebuffer`.
- **Pre-Flash (`2026-12-08T07:47:59Z`, `b45e5986`, Fastboot `18d1:d00d`)**: `pgrep -a -x fastboot` leer, `unlocked: yes`, `current-slot: a`, `slot-retry-count:a: 7`, `slot-unbootable:a: no`, `product: taro`, `is-userspace: no`.
- **Flash & 120-s-Messung (`label=test8-uncomp-mainlinedtb`)**:
  - `boot_a` = `out/dist/boot-image.img` (`0.919s` OKAY), `vendor_boot` = `out/dist/test8/vendor_boot-test8.img` (`6.093s` OKAY), `set_active a` (`0.031s` OKAY), `reboot` (`07:48:08Z`, `0.051s` OKAY).
  - **Ergebnis (`out/dist/flash-test.log`)**:
    `=== MEASURE_END 2026-12-08T07:50:08Z RESULT=DEAD DETAIL=timeout_120s ELAPSED_S=120 FIRST_FB_S=None FASTBOOT_SEEN=0 ADB_SEEN=0 GADGET_SEEN=0 TTY_SEEN=0 QCOM_SEEN=0 ===`
    (`journalctl -k`: `Dez 08 08:48:08 vmware007 kernel: usb 1-1: USB disconnect, device number 60`, keine erneute USB-Enumeration).

### 24.2 Vollständige Testmatrix (`boot` × `vendor_boot`, Slot `_a`)

| `boot` | `vendor_boot` (DTB) | Test-Label | Ergebnis (`b45e5986`) | Aussage |
|---|---|---|---|---|
| Stock A12 (`a41f8e07`, unkomp. `5.10`) | Stock A12 (`9b5b31b8`, `dtb0`) | `cont14-restore-stock` | **`BOOTED_ADB`** (`50` s) | Einzige funktionierende Baseline |
| Mainline `Image.gz` (`80354e7c`, v4) | Unser eigenständiges DTB (alle Varianten) | `schritt-c`, `framed`, `h6-*`, `T2.3..6` | **`BOOTED_FASTBOOT_FALLBACK`** (`5–9` s) | ABL verwirft eigenständiges DTB |
| Mainline `Image.gz` (v2 `--dtb`) | Stock A12 (`9b5b31b8`) | `test3-mb005-bootdtb` | **`BOOTED_FASTBOOT_FALLBACK`** (`9` s) | ABL verwirft Header v2 |
| Mainline `Image.gz` (`80354e7c`, v4) | Stock `dtb0` / `V1` / `test5-v2` / `T2.1` / `test6-v2` | `test-a`, `test5-*`, `T2.1`, `test6-v2` | **`RESULT=DEAD`** (`120` s) | ABL springt in Kernel; Stock-`dtb0` ohne Mainline-USB |
| Mainline `Image.gz` (`80354e7c`, v4) | `t3_mainline.dtb` (`530e6c00`) | `test3-stockdtb-mainline` | **`RESULT=DEAD`** (`120` s) | ABL akzeptiert `t3_mainline`, aber `Image.gz` + DTB tot |
| Mainline `Image` unkomp. (`b537db8d`, v4) | Stock A12 (`9b5b31b8`) | `test7-uncompimg` | **`RESULT=DEAD`** (`120` s) | P1.1 falsifiziert (nicht allein Kompression) |
| Mainline `Image` unkomp. (`b537db8d`, v4) | `t3_mainline.dtb` (`530e6c00`) | **`test8-uncomp-mainlinedtb`** | **`RESULT=DEAD`** (`120` s) | **Auch unkomp. `Image` + `t3_mainline` stirbt vor USB-Init** |
| Stock A12 (`a41f8e07`, `5.10`) | `t3_mainline.dtb` / `test6-v2` | *(nicht getestet)* | — | Würde zeigen, ob `t3_mainline` Boot-Handoff selbst bricht (mit `test6-v2` nur Panel) |

### 24.3 Verbleibende Binding-Lücken in `out/dist/test3/t3_mainline.dts`

1. **`pinctrl@f000000` (`tlmm`, `t3_mainline.dts` L1506–1516)**:
   - Trägt weiterhin `compatible = "qcom,waipio-pinctrl";` und `reg = <0xf000000 0x1000000>;` statt `"qcom,sm8450-tlmm"` ([`pinctrl-sm8450.c`](../drivers/pinctrl/qcom/pinctrl-sm8450.c#L1667)).
   - Wie in Abschnitt 23.2 belegt, erwartet [`msm_pinctrl_probe()`](../drivers/pinctrl/qcom/pinctrl-msm.c#L1622-L1626) / [`sm8450.dtsi`](../arch/arm64/boot/dts/qcom/sm8450.dtsi#L3797) `reg = <0x0f100000 0x300000>` (Start bei `0x0f100000`, nicht `0x0f000000`) sowie `gpio-ranges = <&tlmm 0 0 211>;`. Ohne Bound-`tlmm` bleiben GPIO-Konsumenten ungebunden.
2. **UFS (`ufshc@1d84000` & `ufsphy_mem@1d87000`, `t3_mainline.dts` L8266–8317 vs. `t3_mainline_emb_merged.dts` L10470–10495)**:
   - `ufshc@1d84000` wurde in `t3_mainline.dts` L8279 absichtlich auf `compatible = "qcom,ufshc-disabled"; status = "disabled";` entkoppelt, sodass [`ufs-qcom.c`](../drivers/ufs/host/ufs-qcom.c#L3014) (`"qcom,ufshc"`) nicht probt.
   - Nach DTBO-Merge (`dtbo_ferrari`) wird `status = "ok"` gesetzt, `ufsphy_mem@1d87000` erhält jedoch `compatible = "qcom,ufs-phy-qmp-v4-waipio"` (L10475) und `clock-names = "ref_clk_src", "ref_aux_clk", "qref_clk", ...` (L10480), was [`phy-qcom-qmp-ufs.c`](../drivers/phy/qualcomm/phy-qcom-qmp-ufs.c#L2396-L2466) (`"qcom,sm8450-qmp-ufs-phy"`, `"ref"`, `"ref_aux"`, `"qref"`, `#clock-cells = <1>`) nicht bindet. Für reinen Initramfs-USB-Gadget-Boot ist UFS nicht nötig, blockiert aber jeden Rootfs-/Storage-Zugriff.

### 24.4 Ehrliches Gesamturteil (`test8` `DEAD`)

- Sowohl die Kompressions-Hypothese (P1.1: `Image.gz` → `Image`) als auch die fehlenden `gcc`/`dispcc`/`rpmh`/`dwc3`/`uart`-Knoten im `vendor_boot`-`dtb0` (`t3_mainline.dtb`) lösen den stummen Early-Death nicht: **auch `uncompressed Image + t3_mainline.dtb` endet nach 120 s in `RESULT=DEAD` ohne USB-Enumeration und ohne Fastboot-Fallback.**
- Da unter aktuellem Setup **keinerlei Boot-Ausgabe** ablesbar ist (`ttyMSM0`-UART nicht angeschlossen, `pstore` auf Stock-A12 für `shell` gesperrt, bisher keine Kernel-Textausgabe auf dem Display gemeldet), lässt sich vom Host aus nicht weiter eingrenzen, ob der Mainline-7.3-Kernel bereits vor/während `head.S`/`setup_arch` hängenbleibt (z. B. `boot_img_hdr_v4`-Ladeadresse/`Image`-Layout vs. ABL-Erwartung, `arm64`-MMU/EL2-Handoff) oder ob er in `initcall`s panikt bzw. ohne USB-Enumeration hängenbleibt.
- **Nötig für den nächsten Fortschritt:** (1) Tasten-Recovery in Fastboot (`18d1:d00d`) + Display-Foto (ob `test8` mit gebundenem `dispcc` Text auf dem Panel gezeigt hat), (2) serielles UART-Log über `ttyMSM0` (`gpio26`/`gpio27` @ 115200n8) oder ein gezielter ABL-Handoff-Check (Stock-`boot_a_A12` gegen `t3_mainline.dtb` bzw. minimaler ASM/Early-Boot-Framebuffer-Marker vor `start_kernel`).

---

## 25. `test9` Selbst-Recovery (Cmdline, Panic-/Lockup-Config, DTB-Watchdog, EDL-Status, cont20, 2026-12-08)

### 25.1 Cmdline & Rebuild von `out/dist/boot-image.img`

- **`build-gt2pro.sh` & Defconfig**: `DEFAULT_CMDLINE` in [`build-gt2pro.sh`](../build-gt2pro.sh#L121) sowie `CONFIG_CMDLINE` in [`arch/arm64/configs/omnipha_sm8450_defconfig`](../arch/arm64/configs/omnipha_sm8450_defconfig#L45) um `panic=5 oops=panic` erweitert; alle bestehenden V1-Tokens (`earlycon=tty0,115200n8 console=tty0 console=ttyMSM0,115200n8 console=ttyGS0 ignore_loglevel loglevel=8 initcall_debug printk.time=1 clk_ignore_unused pd_ignore_unused nokaslr`) bleiben vollständig erhalten.
- **Gebaute Images (unkomprimierter Kernel)**:
  - `out/dist/Image`: `20,695,048` B, `sha256: 90fd062cfc0a77db8b2d056b5acaae1fbc55f8b9fbe5d224edcf9b65f926027c`.
  - `out/dist/boot-image.img`: `21,737,472` B, `sha256: f9cccdc2956a3c5246ec59b27a65107a00a08a7898a89779a7a39629cbb6b63c` (gebaut via `DIST_DIR=/tmp/dist-test9 ./build-gt2pro.sh`, altes `out/dist/boot.img` unverändert belassen).
- **Binäre Header-v4-Prüfung (`out/dist/boot-image.img`)**:
  - `magic = b'ANDROID!'`, `header_version@40 = 4`, `header_size@20 = 1584`, `os_version = 0`, `kernel_size@8 = 20695048` (byte-identisch zu `out/dist/Image` ab Offset `4096`), `ramdisk_size@12 = 1034649`.
  - `cmdline@44`: `earlycon=tty0,115200n8 console=tty0 console=ttyMSM0,115200n8 console=ttyGS0 ignore_loglevel loglevel=8 initcall_debug printk.time=1 clk_ignore_unused pd_ignore_unused nokaslr panic=5 oops=panic`.

### 25.2 Kernel-Config (`omnipha_sm8450_defconfig` / `out/.config`)

In [`arch/arm64/configs/omnipha_sm8450_defconfig`](../arch/arm64/configs/omnipha_sm8450_defconfig#L788-L794) ergänzt und nach `olddefconfig` in `out/.config` verifiziert:

- `CONFIG_SOFTLOCKUP_DETECTOR=y`
- `CONFIG_BOOTPARAM_SOFTLOCKUP_PANIC=1` *(in Linux 7.3 [`lib/Kconfig.debug`](../lib/Kconfig.debug#L1107-L1118) als `int` definiert — `1` aktiviert Panic beim 1. Softlockup; `=y` wäre für `int` ungültig)*
- `CONFIG_DETECT_HUNG_TASK=y` (`CONFIG_DEFAULT_HUNG_TASK_TIMEOUT=120`)
- `CONFIG_BOOTPARAM_HUNG_TASK_PANIC=1` *(in [`lib/Kconfig.debug`](../lib/Kconfig.debug#L1257-L1272) ebenfalls `int` — `1` aktiviert Panic ab 1 Hung Task)*
- `CONFIG_PANIC_TIMEOUT=5` *(ergänzend zu `panic=5` auf der Cmdline)*
- `CONFIG_PANIC_ON_OOPS=y` — **Entscheidung & Begründung**: Obwohl `oops=panic` auf der Cmdline über `early_param("oops", oops_setup)` ([`kernel/panic.c`](../kernel/panic.c#L1239-L1247)) `panic_on_oops = 1` setzt, initialisiert `CONFIG_PANIC_ON_OOPS=y` `int panic_on_oops = IS_ENABLED(CONFIG_PANIC_ON_OOPS)` ([`kernel/panic.c`](../kernel/panic.c#L58)) bereits ab Instruktion 0 vor `parse_early_param()` und unabhängig von etwaiger Cmdline-Trunkierung durch den Bootloader. Auf einem Headless-Bringup-Zielgerät ohne aktive Konsole wird damit auch ein früher Oops in `init`/Kernel-Threads/Probes sofort in einen Panic mit `panic=5` → `emergency_restart()` überführt, statt dass der Task stirbt und das Gerät stumm hängenbleibt.
- Watchdog- & SCM-Einstellungen in `out/.config`: `CONFIG_QCOM_WDT=y`, `CONFIG_WATCHDOG_CORE=y`, `CONFIG_WATCHDOG_HANDLE_BOOT_ENABLED=y`, `CONFIG_WATCHDOG_OPEN_TIMEOUT=0`. In [`drivers/firmware/qcom/qcom_scm.c`](../drivers/firmware/qcom/qcom_scm.c#L41) steht `static u32 download_mode;` auf `0` (`QCOM_DLOAD_NODUMP`), sodass `qcom_scm_probe()` ([L2917](../drivers/firmware/qcom/qcom_scm.c#L2917), [L2922-L2923](../drivers/firmware/qcom/qcom_scm.c#L2922-L2923)) mit `qcom,dload-mode = <0x02 0x13000>` (`syscon@1fc0000` + `0x13000`) Download-Mode und SDI abschaltet — ein Panic-/Watchdog-Reset bootet regulär neu, statt im EDL-/Dload-Modus zu verharren.

### 25.3 DTB-Watchdog-Knoten (`out/dist/test9/vendor_boot-test9.img`)

- **SM8450-APCS-Layout & Treiber-Abgleich**:
  - Anders als SM8150/SM8250 (`watchdog@17c10000` vor `timer@17c20000`) liegt das APSS-Watchdog-Fenster ab SM8450 (Waipio) bei **`0x17410000`** (`0x1000` B) zwischen `qcom,rimps@17400000` (`0x17400000`) und `timer@17420000` (`0x17420000`), belegt durch [`arch/arm64/boot/dts/qcom/sm8450.dtsi`](../arch/arm64/boot/dts/qcom/sm8450.dtsi#L5083-L5109), [`pineapple-debug.dtsi`](../../android_kernel_qcom_sm8450-devicetrees/qcom/pineapple-debug.dtsi#L4123) (`<DCC_READ 0x17410000 6 0>` = 6 Register `0x00..0x14`), [`ravelin.dtsi`](../../android_kernel_qcom_sm8450-devicetrees/qcom/ravelin.dtsi#L487-L492) (`reg = <0x17410000 0x1000>`) und das gleiche APSS-Schema in [`hamoa.dtsi`](../arch/arm64/boot/dts/qcom/hamoa.dtsi#L8560-L8566).
  - [`drivers/watchdog/qcom-wdt.c`](../drivers/watchdog/qcom-wdt.c#L34-L40) `reg_offset_data_kpss` (`WDT_RST=0x4`, `WDT_EN=0x8`, `WDT_STS=0xC`, `WDT_BARK_TIME=0x10`, `WDT_BITE_TIME=0x14`) und [`match_data_kpss`](../drivers/watchdog/qcom-wdt.c#L205-L209) (`pretimeout = true`, `max_tick_count = 0xFFFFFU`) binden über `"qcom,kpss-wdt"` ([L391](../drivers/watchdog/qcom-wdt.c#L391)). Vorhandensein von `"qcom,kpss-wdt"` im DTB verhindert zudem gemäß [`qcom_scm_gunyah_wdt_init()`](../drivers/firmware/qcom/qcom_scm.c#L2506-L2526) eine konkurrierende `gunyah-wdt`-Registrierung; `qcom_wdt_probe()` übernimmt einen vom Bootloader laufenden WDT via `WDOG_HW_RUNNING` ([`qcom-wdt.c`](../drivers/watchdog/qcom-wdt.c#L348-L351)) und registriert `qcom_wdt_restart()` (128 ms Bite) als Kernel-Restart-Handler.
- **Aufbau & Offline-Verifikation (`out/dist/test9/`)**:
  - Basis `out/dist/test3/t3_mainline.dts` (vom ABL in `test3`/`test8` akzeptierte Stock-`dtb0`-Adaption); in `/soc` (`#address-cells = <0x01>`, `#size-cells = <0x01>`, `interrupt-parent = <0x01>`) vor `qcom,rimps@17400000` ergänzt (`out/dist/test9/t9_mainline.dts`):
    `watchdog@17410000 { compatible = "qcom,apss-wdt-sm8450", "qcom,kpss-wdt"; reg = <0x17410000 0x1000>; clocks = <0x20>; interrupts = <0x00 0x00 0x01>; timeout-sec = <0x1e>; };`
    (`0x20` = `sleep_clk` @ `32000` Hz → `max_timeout = 0xFFFFFU / 32000 = 32` s; GIC SPI 0 `IRQ_TYPE_EDGE_RISING`, GIC-seitig auf Stock-`dtb0` unbelegt).
  - `dtc -@ -I dts -O dtb` → `out/dist/test9/t9_mainline_raw.dtb` (`463,072` B), via [`tools/mkvendorboot_dtb_inplace.py`](../tools/mkvendorboot_dtb_inplace.py) in-place in Stock `vendor_boot_a_A12.img` auf `493,518` B gepaddet (`sha256: 9cf2c40b3120ab8105518fd2c0f59efd4db25e4618fb85e3f04c747f97e60706`) + Stock-Tail `[14602240..201326592)` → `out/dist/test9/vendor_boot-test9.img` (`201,326,592` B, `sha256: a8183d77558ece70a91b6bf5e2578894283516914205f2fdb01307281cc6ae9b`).
  - **Byte-Diff & Overlay-Check**: `350,426` abweichende Bytes strikt innerhalb `[12619790..13113292]` (`outside_dtb0 = 0`); `unpack_bootimg` bestätigt alle 4 FDTs `[(0, 493518), (493518, 493086), (986604, 493118), (1479722, 493114)]`; `fdtoverlay` gegen `/tmp/dtbo_ferrari.dtb` liefert `rc=0` auf `t9_mainline_raw.dtb` (`t9_mainline_merged.dtb`) und eingebettetem `t9_emb.dtb` (`t9_emb_merged.dtb`); `fdtget` bestätigt vor und nach Overlay `qcom,apss-wdt-sm8450 qcom,kpss-wdt`, `17410000 1000`, `20`, `0 0 1`, `30`, `stdout-path = "framebuffer0"` und `simple-framebuffer`.

### 25.4 10-Minuten-Messung & EDL-Status (Blockiert — kein Fastboot-Gerät)

- **Geräte- & Prozessprüfung (`2026-12-08T08:46Z`)**: `pgrep -a -x fastboot` leer; `lsusb`, `timeout 10 fastboot devices` und `timeout 10 adb devices` zeigen **kein Gerät** (`18d1:d00d` / `b45e5986` nicht vorhanden; Gerät nach `test8` `DEAD` weiterhin offline, Owner-Tasten-Recovery ausstehend). **Kein Flash ausgeführt.**
- **Offen bis Fastboot-Recovery**: (1) 10-Minuten-USB-Messung von `test9` (`boot-image.img` + `vendor_boot-test9.img`), (2) `fastboot -s b45e5986 reboot-edl` (ohne Flash).
- **EDL-Automatisierungslücke**: EDL `05c6:9008` (`QUSB_BULK_CID:0432_SN:B45E5986`, `ttyUSB0`) wurde auf diesem Gerät bereits früher gemessen, jedoch ist `/home/gregor/github_repos/edl/Loaders/` leer (`0` Programmer) — ohne signierten SM8450/ferrari-Firehose-Loader bleibt ein automatisiertes EDL-Flashing/-Recovery blockiert.
- **Status**: `PACKAGE_BLOCKED #10 test9_needs_fastboot_recovery no_fastboot_device_owner_key_combo_pending`.

---

## 26. `test9` Hardware-Flash, 10-Minuten-Messung & EDL-Status (cont21, 2026-12-08)

### 26.1 Pre-Flash-Check & Flash (`b45e5986`, Slot `_a`)

- **Pre-Flight (`2026-12-08T09:04:54Z` / `10:04:54+01:00`)**: `pgrep -a -x fastboot` leer; `timeout 10 fastboot devices` liefert exakt `b45e5986 fastboot` (`lsusb`: `Bus 001 Device 061: ID 18d1:d00d Google Inc. Xiaomi Mi/Redmi 2 (fastboot)`).
- **Slot-Variablen**: `current-slot: a`, `slot-retry-count:a: 7` (`< 8`), `slot-unbootable:a: no`, `slot-successful:a: no`.
- **Artefakt-Verifikation (`sha256sum`)**:
  - `out/dist/boot-image.img`: `21,737,472` B, `sha256: f9cccdc2956a3c5246ec59b27a65107a00a08a7898a89779a7a39629cbb6b63c`
  - `out/dist/test9/vendor_boot-test9.img`: `201,326,592` B, `sha256: a8183d77558ece70a91b6bf5e2578894283516914205f2fdb01307281cc6ae9b`
  - `out/dist/Image`: `20,695,048` B, `sha256: 90fd062cfc0a77db8b2d056b5acaae1fbc55f8b9fbe5d224edcf9b65f926027c`
- **Flash & Reboot (`09:04:54Z .. 09:05:02Z` / `10:04:54 .. 10:05:02+01:00`)**:
  - `fastboot -s b45e5986 flash boot_a out/dist/boot-image.img` (`09:04:54Z -> 09:04:55Z`): `Sending 'boot_a' (21228 KB) OKAY [0.745s]`, `Writing 'boot_a' OKAY [0.016s]`, `Total time: 0.949s`.
  - `fastboot -s b45e5986 flash vendor_boot_a out/dist/test9/vendor_boot-test9.img` (`09:04:55Z -> 09:05:02Z`): `Sending 'vendor_boot_a' (196608 KB) OKAY [6.981s]`, `Writing 'vendor_boot_a' OKAY [0.444s]`, `Total time: 7.577s`.
  - `fastboot -s b45e5986 set_active a` (`09:05:02Z`): `OKAY [0.002s]` (`Total time: 0.032s`).
  - `fastboot -s b45e5986 reboot` (`09:05:02Z`): `OKAY [0.001s]` (`Total time: 0.051s`).

### 26.2 10-Minuten-Selbst-Recovery-Messung (`label=test9-watchdog-selfrecovery`)

- **Messfenster**: `09:05:02Z .. 09:15:06Z` (`10:05:02 .. 10:15:06+01:00`, `604` s Polling im 2-s-Takt in `out/dist/flash-test.log`).
- **Messergebnis**:
  - **`RESULT=DEAD`** (`DETAIL=timeout_604s_no_usb_no_fastboot`, `ELAPSED_S=604`)
  - `FIRST_D00D_S=None`, `FIRST_FB_REACH_S=None` (`18d1:d00d` / `fastboot` nicht wiedergekehrt)
  - `FASTBOOT_POLLS_SEEN=0`, `ADB_SEEN=0`, `GADGET_4EE8_SEEN=0` (`18d1:4ee8`), `MTP_2765_SEEN=0` (`22d9:2765`), `EDL_9008_SEEN=0` (`05c6:9008`), `TTY_SEEN=0`, `OTHER_USB=[]`
- **`journalctl -k --since "2026-12-08 10:04:00"` (vollständig)**:
  - Einziger Kernel-USB-Eintrag: `Dez 08 10:05:02 vmware007 kernel: usb 1-1: USB disconnect, device number 61` — keinerlei Re-Enumeration und keine Target-USB-/`qcom,qcom-dload-mode`-Ereignisse über `604` s.

### 26.3 EDL-Escape-Hatch & Bewertung

- **EDL-Escape-Hatch (`fastboot -s b45e5986 reboot-edl`)**: Konnte **nicht** ausgeführt werden, da das Gerät nach dem 604-s-Lauf im Zustand `DEAD` (ohne Fastboot/USB) verblieb (`timeout 5 fastboot devices` und `lsusb` leer).
- **Verbleibende EDL-Automatisierungslücke**: `/home/gregor/github_repos/edl/Loaders/` ist weiterhin leer (`0` Dateien) — ohne signierten SM8450/ferrari-Firehose-Programmer lässt sich ein EDL-Recovery (`05c6:9008`) nicht automatisieren.
- **Folgerung für den Early-Death**: Auch mit `CONFIG_PANIC_ON_OOPS=y`, `CONFIG_PANIC_TIMEOUT=5`, `panic=5 oops=panic`, Softlockup-/Hung-Task-Panic (`=1`) und `/soc/watchdog@17410000` (`qcom,apss-wdt-sm8450`, `qcom,kpss-wdt`, `timeout-sec = 30`) erfolgt innerhalb von `604` s weder ein Reboot noch eine Fastboot-Rückkehr. Der Hänger/Absturz liegt damit vor dem `qcom_wdt`-Probe und bevor Linux-Panic-/Lockup-Handler greifen (und ohne aktiv weiterlaufenden ABL-Watchdog).
- **Status & nächste manuelle Aktion**: `PACKAGE_BLOCKED #10 test9_dead_604s_needs_button_recovery` — erneute Tasten-Recovery in Bootloader-Fastboot (`18d1:d00d`) durch den Owner nötig (danach optional `fastboot -s b45e5986 reboot-edl` ohne Flash testen sowie serielles `ttyMSM0`-UART-Log oder Display-Foto/Early-Boot-Marker erfassen).

---

## 27. Warum kein automatischer Fastboot-Fallback nach Fehlboot? — ABL-Probe, Retry-Mechanismus & Fix-Design (cont22, 2026-12-08)

### 27.1 Read-Only ABL-Probe (`out/dist/test10/abl-probe.txt`, `b45e5986`)

Pre-Flight (`pgrep -a -x fastboot` leer, `Bus 001 Device 062: ID 18d1:d00d`, `b45e5986 fastboot`), reine Lese-Probes (`2026-12-08T09:47:26Z`):

- **`fastboot -s b45e5986 getvar all` (`rc=0`)**:
  - `kernel:uefi`, `product:taro`, `serialno:b45e5986`, `unlocked:yes`, `secure:yes`, `is-userspace:no`, `slot-count:2`, `current-slot:a`, `has-slot:boot:yes`
  - **`slot-retry-count:a:7`**, **`slot-unbootable:a:no`**, **`slot-successful:a:no`**
  - **`slot-retry-count:b:0`**, **`slot-unbootable:b:yes`**, **`slot-successful:b:no`**
  - `partition-size:boot(_a): 0xC000000`, `partition-type:boot(_a): raw`
- **`fastboot -s b45e5986 oem help` (`rc=1`)**: `FAILED (remote: 'unknown command')`.
- **`fastboot -s b45e5986 oem device-info` (`rc=0`)**: `Verity mode: true`, `Device unlocked: true`, `Device critical unlocked: false`, `Charger screen enabled: false` (`OKAY`).
- **`fastboot -s b45e5986 getvar unlock` (`rc=0`)**: `FAILED (remote: 'GetVar Variable Not found')` (Variable heißt `unlocked`, Wert `yes`).
- **Probe-Ergebnis**: Es existiert **kein** `fastboot oem`-Befehl zum Setzen von `slot-retry-count` oder zum Erzwingen von Fastboot/Recovery/EDL; `oem help` ist unbekannt, `oem device-info` ist rein lesend.

### 27.2 Befund zum ABL-Retry-Mechanismus (warum keine automatische Fastboot-Rückkehr erfolgt)

1. **Keine ABL-/XBL-Quellen oder -Dokumentation im Kernel-Tree**:
   - `find` über den Tree (`*abl*`, `*aboot*`, `*xbl*`, `Documentation/`, `docs/`) bestätigt explizit: Qualcomm UEFI ABL (`abl_a`, `kernel:uefi`) und XBL (`xbl_a`) sind geschlossene Bootloader-Partitionen außerhalb von `linux-7.3`; es gibt im Tree **keine** ABL-Dokumentation zur `slot-retry-count`-Logik.
2. **Empirischer Beleg aus `test9` (~2-s-Reboot-Zyklus vs. `slot-retry-count:a = 7`)**:
   - Gegenüber `test8` (hing stumm am realme-Logo) meldete der Owner bei `test9` **wiederholte Reboots im ~2-s-Zyklus** — `test9` durchlief also hunderte Male ABL → Kernel → Reset innerhalb von `604` s, ohne dass zwischenzeitlich `fastboot set_active a` aufgerufen wurde (Rückkehr erst per Owner-Tastenkombi).
   - Trotzdem zeigt die Probe unmittelbar danach **`slot-retry-count:a: 7`** und **`slot-unbootable:a: no`** (unverändert gegenüber Pre-Flash!).
   - Da Slot `_b` bereits `slot-retry-count:b: 0` und `slot-unbootable:b: yes` trägt, würde ein Herunterzählen von `_a` auf `0` beide Slots unbootable machen und damit den A/B-Fastboot-Fallback auslösen — **weil diese Oplus-/realme-UEFI-ABL (`unlocked:yes`) den Counter `7` bei diesem Fehlboot-Pfad nicht herunterzählt, versucht sie Slot `_a` endlos neu zu booten statt in Fastboot zu fallen.**
   - Zudem wird vom Kernel auf dem Crash-/Panic-Pfad kein Bootloader-Reboot-Reason gesetzt (siehe 27.3), sodass jeder Reset wie ein normaler Reboot wieder in Slot `_a` startet.

### 27.3 Offline-Fix-Design & Lückenanalyse je Kandidat

| Kandidat | Verifizierter Code- / DT-Befund | Lücke / Urteil (offline) |
|---|---|---|
| **1. PSCI `SYSTEM_RESET2` mit ABL-Reason** | [`drivers/firmware/psci/psci.c`](../drivers/firmware/psci/psci.c#L309-L330): `psci_sys_reset()` ignoriert `void *data` und übergibt bei `REBOOT_WARM`/`REBOOT_SOFT` fest `(0, 0, 0)` (`SYSTEM_WARM_RESET`, `PSCI_1_1_FN_SYSTEM_RESET2`), sonst `PSCI_0_2_FN_SYSTEM_RESET`. [`arch/arm64/kernel/psci.c`](../arch/arm64/kernel/psci.c) enthält nur CPU-Ops. [`include/uapi/linux/psci.h`](../include/uapi/linux/psci.h#L101-L103) definiert keine Vendor-Cookies. `out/.config`: `CONFIG_ARM_PSCI_FW=y` (kein `CONFIG_ARM_PSCI_RESET`, Registrierung in `psci_0_2_set_functions()` L682). | **Dokumentierte Lücke**: Keine ABL-Doku und keine Qualcomm/realme-`SYSTEM_RESET2`-Vendor-Reason-Konstanten im Tree. Zudem nutzt Qualcomm SM8450 dafür nicht PSCI-Cookies, sondern PMIC-SDAM (`nvmem-reboot-mode`). |
| **2. `qcom_scm` / `qcom,dload-mode`** | [`drivers/firmware/qcom/qcom_scm.c`](../drivers/firmware/qcom/qcom_scm.c#L41), [L552-577](../drivers/firmware/qcom/qcom_scm.c#L552-L577), [L2056-2080](../drivers/firmware/qcom/qcom_scm.c#L2056-L2080), [L2917-2923](../drivers/firmware/qcom/qcom_scm.c#L2917-L2923): `download_mode` steht auf `0` (`QCOM_DLOAD_NODUMP`), `qcom_scm_probe()` schreibt `0` nach `qcom,dload-mode = <0x02 0x13000>` (`syscon@1fc0000 + 0x13000` = `0x1fd3000`) und ruft `qcom_scm_disable_sdi()` auf. Mit Cmdline `qcom_scm.download_mode=1` bleibt das Bit bei Panic (`qcom_scm_shutdown()` L2951 läuft nur bei sauberem Shutdown) gesetzt. | **Kein Fastboot & keine Automatisierung**: `dload-mode` leitet Warm-Resets (sofern `qcom_scm_probe()` vor dem Crash lief) in Qualcomm **EDL/Sahara (`05c6:9008`)**, nicht nach Fastboot (`18d1:d00d`) und dekrementiert keinen Slot-Counter. Da `/home/gregor/github_repos/edl/Loaders/` leer ist (kein signierter SM8450/ferrari-Firehose-Loader), ist EDL nicht automatisierbar. |
| **3. PMK8350 SDAM2 `nvmem-reboot-mode` (`mode-bootloader = <0x02>`)** | Upstream [`pmk8350.dtsi`](../arch/arm64/boot/dts/qcom/pmk8350.dtsi#L17-L24), [L87-98](../arch/arm64/boot/dts/qcom/pmk8350.dtsi#L87-L98) und geräteeigenes `/tmp/dtbo_ferrari.dts` (L392-403 `sdam@7100/restart@48`, `bits = <0x01 0x07>`; L1628-1632 `qcom,reboot-reason` — nicht im Mainline-Kernel) zeigen das echte Hardware-Ziel für `mode-bootloader = <0x02>`. | **Nicht direkt bau-/nutzbar ohne SPMI-Nachweis**: `t9_mainline.dts` hat weder `nvmem-reboot-mode` noch PMK8350-SDAM-DT; `out/.config` L2583 hat `CONFIG_NVMEM_REBOOT_MODE=m` (nicht in `out/dist/initramfs.cpio.gz` enthalten); [`reboot-mode.c`](../drivers/power/reset/reboot-mode.c#L104-L116) hängt nur an `register_reboot_notifier()` (sauberes `kernel_restart()`), **nicht** an `panic()`/`emergency_restart()`. Erfordert zuerst Nachweis (UART/Display), dass der Kernel SPMI+SDAM vor dem ~2-s-Reset überhaupt erreicht. |

### 27.4 Schritt 4 — Negativergebnis & verbleibende Recovery-Kanäle

- Da Schritt 1 keinen nutzbaren `fastboot oem`-Befehl für Fastboot/EDL/Retry-Reset ergab (`oem help` unbekannt), wurde kein Escape-Hatch-Test ausgeführt.
- **Verbleibende Wege bei Hänger/Bootloop:** ausschließlich (1) manuelle Tasten-Recovery in Bootloader-Fastboot (`18d1:d00d`: `Vol+ + Power` bis schwarz → loslassen → `Vol−` halten) oder (2) EDL (`05c6:9008`, `Vol+ + Vol− + Power`) — letzteres bis zum Vorliegen eines signierten SM8450/ferrari-Firehose-Loaders in `/home/gregor/github_repos/edl/Loaders/` nicht automatisierbar.

---

## 28. `test10-rebootreason` — PMK8350-SDAM2-Panic-Reboot-Reason & autonome Fastboot-Rückkehr (`15.4` s, cont23, 2026-12-08)

### 28.1 Analyse des Failure-/Reboot-Reason-Kanals (ohne DTB-Änderung)

Abgleich von `out/dist/test2/stock_base.dts`, `/tmp/dtbo_ferrari.dts`, [`drivers/firmware/qcom/qcom_scm.c`](../drivers/firmware/qcom/qcom_scm.c), [`drivers/spmi/spmi-pmic-arb.c`](../drivers/spmi/spmi-pmic-arb.c), [`drivers/mfd/qcom-spmi-pmic.c`](../drivers/mfd/qcom-spmi-pmic.c) und [`drivers/nvmem/qcom-spmi-sdam.c`](../drivers/nvmem/qcom-spmi-sdam.c):

- **`qcom,dload-mode` (TCSR-Register)**: `stock_base.dts` L429 (`/firmware/qcom_scm/qcom,dload-mode = <0x02 0x13000>`) + L5898 (`syscon@1fc0000`, `reg = <0x1fc0000 0x30000>`) → physikalische Adresse **`0x1fd3000`** (`0x1fc0000 + 0x13000`). [`qcom_scm_probe()`](../drivers/firmware/qcom/qcom_scm.c#L2917-L2923) schreibt dort mit `download_mode = 0` (`QCOM_DLOAD_NODUMP`) `0` und ruft `qcom_scm_disable_sdi()` auf; ein Setzen von `download_mode=1` würde Warm-Resets in EDL/Sahara (`05c6:9008`) statt Fastboot leiten.
- **PMK8350-SDAM2-Reboot-Reason (`sdam@7100 + 0x48`)**: Im Stock-DTB+DTBO (`/tmp/dtbo_ferrari.dts`, den der ABL unverändert mit Stock `vendor_boot_a_A12.img` zusammenführt) sind bereits alle Hardware-Knoten vorhanden:
  - `/soc/qcom,spmi@c42d000` (`stock_base.dts` L9827, `"qcom,spmi-pmic-arb"`, `CONFIG_SPMI_MSM_PMIC_ARB=y`; `pmic_arb_write_cmd()` nutzt `raw_spin_lock_irqsave`)
  - `qcom,pmk8350@0` (`dtbo_ferrari.dts` L22–28, `reg = <0x00 0x00>`, `"qcom,spmi-pmic"`, `CONFIG_MFD_SPMI_PMIC=y`, `spmi_regmap_config.fast_io = true`)
  - `sdam@7100` (`dtbo_ferrari.dts` L392–403, `"qcom,spmi-sdam"`, `CONFIG_NVMEM_SPMI_SDAM=y`, `add_legacy_fixed_of_cells = true`) mit Zelle `restart@48` (`reg = <0x48 0x01>; bits = <0x01 0x07>;`, Register **`0x7148`**, Bits `[7:1]`, Symbol `restart_reason`)
  - `/soc/reboot_reason` (`dtbo_ferrari.dts` L1628–1632, `compatible = "qcom,reboot-reason"`, `nvmem-cells = <&restart_reason>`, `nvmem-cell-names = "restart_reason"`).
- **Lücke vor `test10`**: In Linux 7.3 gab es keinen Treiber für `"qcom,reboot-reason"`, `CONFIG_NVMEM_REBOOT_MODE` stand in `arch/arm64/configs/omnipha_sm8450_defconfig` auf `=m` (nicht im Initramfs), und [`drivers/power/reset/reboot-mode.c`](../drivers/power/reset/reboot-mode.c#L104-L116) reagierte nur auf `register_reboot_notifier()` (sauberes `kernel_restart()`), nie auf `panic()` / `emergency_restart()`.

### 28.2 Implementierung & Build (`out/dist/test10/boot-test10.img`)

- [`arch/arm64/configs/omnipha_sm8450_defconfig`](../arch/arm64/configs/omnipha_sm8450_defconfig#L317): `CONFIG_NVMEM_REBOOT_MODE=y` (built-in) aktiviert; in `out/.config` verifiziert (`CONFIG_NVMEM_REBOOT_MODE=y`, `CONFIG_SPMI_MSM_PMIC_ARB=y`, `CONFIG_MFD_SPMI_PMIC=y`, `CONFIG_NVMEM_SPMI_SDAM=y`).
- [`drivers/power/reset/nvmem-reboot-mode.c`](../drivers/power/reset/nvmem-reboot-mode.c):
  - `nvmem_reboot_mode_of_match` um `{ .compatible = "qcom,reboot-reason", .data = "restart_reason" }` erweitert (`"nvmem-reboot-mode"` nutzt weiter `"reboot-mode"`).
  - Zelllänge `cell_len` einmalig in `nvmem_reboot_mode_probe()` gecacht; `panic_magic` aus `mode-bootloader` (bzw. Default `0x02` für `"qcom,reboot-reason"`, analog [`pmk8350.dtsi`](../arch/arm64/boot/dts/qcom/pmk8350.dtsi#L22), wird durch `bits = <1 7>` als `0x04` nach `0x7148` geschrieben).
  - `nvmem_reboot_mode_panic()` über `atomic_notifier_chain_register(&panic_notifier_list, ...)` registriert, sodass jeder Kernel-Panic vor `panic=5` / `emergency_restart()` `mode-bootloader = <0x02>` in PMK8350 SDAM2 `0x7148` schreibt.
- **Gebaute Images (DTB/Stock-`vendor_boot` unverändert!)**:
  - `out/dist/Image`: `20,695,048` B, `sha256: 593fc9f2b47f20a72c8ef3161fcaf33d0a754329b63e4721ee7cf5a2bed6182e`.
  - `out/dist/test10/boot-test10.img`: `21,737,472` B, `sha256: eca5790c6171483ce87c332055b2d9edd96df371b07c55959abe361666d15e5d` (`DIST_DIR=/tmp/dist-test10 ./build-gt2pro.sh`, Header v4 + `panic=5 oops=panic` verifiziert).

### 28.3 Flash & 10-Minuten-Messung (`label=test10-rebootreason`, `b45e5986`, Slot `_a`)

- **Pre-Flash (`2026-12-08T10:01:19Z` / `11:01:19+01:00`)**: `pgrep -a -x fastboot` leer, `18d1:d00d` (`Dev 062`), `current-slot: a`, **`slot-retry-count:a: 7`**, `slot-unbootable:a: no`, `slot-successful:a: no`.
- **Flash (`10:01:19Z .. 10:01:27Z`)**:
  - `boot_a` = `out/dist/test10/boot-test10.img` (`0.947s` OKAY)
  - `vendor_boot_a` = byte-exakter Stock `/home/gregor/mb009-build/rescue/stock-partitions/vendor_boot_a_A12.img` (`sha256: 9b5b31b8b5f30f04cae7f13a8110a128f648f226fce9d5c6c7f848ba9b3e472b`, `7.500s` OKAY)
  - `set_active a` (`0.033s` OKAY), `reboot` (`10:01:27Z` / `11:01:27+01:00`, `0.051s` OKAY).
- **Ergebnis (`out/dist/flash-test.log`, `10:01:27Z .. 10:11:31Z`, `603` s)**:
  - **`RESULT=FASTBOOT_RECOVERED 15.4`** (`DETAIL=fastboot_b45e5986_reachable_at_15.4s`, `FIRST_D00D_S=15.4`, `FIRST_FB_REACH_S=15.4`, `FASTBOOT_POLLS_SEEN=290`, `ADB_SEEN=0`, `GADGET_4EE8_SEEN=0`, `MTP_2765_SEEN=0`, `EDL_9008_SEEN=0`, `TTY_SEEN=0`).
  - **`journalctl -k --since "2026-12-08 11:01:27"`**:
    - `11:01:27`: `usb 1-1: USB disconnect, device number 62`
    - `11:01:41` (**`14` s nach Reboot!**): `usb 1-1: new high-speed USB device number 63 using xhci_hcd` → `idVendor=18d1, idProduct=d00d`, `SerialNumber: b45e5986` (stabil im Bootloader-Fastboot für volle `603` s).
  - **Post-Measurement `getvar` (`10:11:31Z`)**: `current-slot: a`, **`slot-retry-count:a: 7`** (`7 -> 7`, unverändert!), `slot-unbootable:a: no`, `slot-successful:a: no`, `is-userspace: no`.
- **Schlussfolgerung (doppelter Durchbruch)**:
  1. **Autonomer Fastboot-Recovery-Kanal funktioniert**: `nvmem-reboot-mode` (`qcom,reboot-reason` → PMK8350 SDAM2 `0x7148 = mode-bootloader 0x02`) im Panic-Pfad bringt das Gerät nach einem Kernel-Crash in **~14–15 s vollautomatisch ohne Tastenkombi zurück nach Bootloader-Fastboot (`18d1:d00d`)** (`slot-retry-count:a` bleibt `7`, weil `mode-bootloader` direkt Fastboot anfordert).
  2. **Kernel-Bringup-Beleg**: Da `vendor_boot_a` byte-exakter Stock war (vom ABL immer akzeptiert, in `test7-uncompimg` noch `DEAD`), beweist der Treffer auf `nvmem_reboot_mode_panic()`, dass unser Linux-7.3-Kernel **bis in `device_initcall` (`spmi_pmic_arb` → `qcom_spmi_pmic` → `qcom_spmi_sdam` → `nvmem_reboot_mode`) bootet**, danach einen Oops/Panic auslöst, über SPMI nach PMK8350 SDAM2 `0x7148` schreibt und nach `panic=5` per PSCI sauber in Fastboot neu startet.

---

## 29. `test11a–i` — Exakter Todespunkt (`unlz4`-Abbruch durch `gzip`-Initramfs → `No working init found`-Panic), pstore- & Kanal-Analyse (cont24, 2026-12-08)

### 29.1 Aufgabe 1: Feste `ramoops`-Adresse (`0xe8000000`) & `/init`-Pstore-Sicherung

- **Adresswahl & Kollisionsprüfung (`out/dist/test11/stock_ramoops.dts`)**: Stock-`dtb0` definiert `ramoops_region` ohne festes `reg` (`size = 0x240000`). In der `reserved-memory`-Map endet `trust_ui_vm_swiotlb@e5600000` (`reg = <0x00 0xe5600000 0x00 0x100000>`) bei `0xe5700000` und `tz_stat_region@e8800000` beginnt bei `0xe8800000`. `splash_region` (`cont_splash_region`) liegt bei `<0x00 0xb8000000 0x00 0x2b00000>` (`0xb8000000..0xbab00000`, `/tmp/dtbo_ferrari.dts` L13579–13583), `disp_rdump_region@e1000000` belegt `reg = <0xb8000000 0x800000>` (L13566–13570), und `vm-bootsys` ist eine UFS-Partition (kein DRAM-Bereich).
- **Festes `ramoops@e8000000`:** `reg = <0x00 0xe8000000 0x00 0x280000>`, `record-size = <0x40000>`, `console-size = <0x40000>`, `pmsg-size = <0x200000>`, `no-map` (passt kollisionsfrei in `0xe5700000..0xe8800000`; `out/.config`: `CONFIG_PSTORE=y`, `CONFIG_PSTORE_RAM=y`, `CONFIG_PSTORE_CONSOLE=y`, `CONFIG_PSTORE_PMSG=y`, `# CONFIG_PSTORE_COMPRESS is not set`).
- **Eigenes Initramfs-Readback ([`build-gt2pro.sh`](../build-gt2pro.sh))**: `/init` mountet `/sys/fs/pstore`, kopiert alle `/sys/fs/pstore/*` nach `/run/pstore/`, loggt Dateinamen/Größen nach `/dev/kmsg` und `/dev/tty0`, dumpt `dmesg > /run/pstore/live-dmesg.txt` und startet `httpd -p 172.16.42.1:8080 -h /run/pstore`. **Status:** noch kein Pstore-Readback vom Gerät, da `test11a–h` vor `/init` panikten und `test11i` ohne USB-UDC in `/init` blieb (siehe 29.3/29.4).

### 29.2 Aufgabe 2: Ausgabekanäle (UART, Framebuffer, USB-Gadget)

- **a) UART (`ttyMSM0`)**: `out/dist/test2/stock_base.dts` nutzt `/soc/qcom,qup_uart@99c000` (`aliases/serial0`, `stdout-path = "/soc/qcom,qup_uart@99c000:115200n8"`, `qupv3_se7_2uart_pins`) als interne UART-Verbindung und `qcom,msm-eud@88e0000` (Qualcomm Embedded USB Debugger, erfordert EUD-/TZ-Aktivierung). Über den Type-C-OTG-Port liegt nur `fsa4480@42` (`qcom,fsa4480-i2c`, Audio/SBU-Mux), **keine USB-UART-Bridge** vor.
- **b) Framebuffer (`simpledrm`, `test6`)**: `/tmp/dtbo_ferrari.dts` L12121ff. definiert das Samsung-AMOLED-Panel `qcom,mdss_dsi_panel_samsung_amb670yf07_1440_3216_dsc_cmd_t0` als **DSI-Command-Mode** (`qcom,mdss-dsi-panel-type = "dsi_cmd_mode"`, `timing@fhd_sdc_120`, `1080x2412` unter ABL). Im Command-Mode puffert das Panel ein eigenes GRAM; `simpledrm` ([`drivers/gpu/drm/sysfb/simpledrm.c`](../drivers/gpu/drm/sysfb/simpledrm.c)) schreibt linear per `MEMREMAP_WC` in `0xb8000000`, stößt aber ohne MDP-TE-/Frame-Flush keinen Display-Refresh an. Außerdem fehlte in `t3_mainline.dts` `/aliases/framebuffer0` (behoben in `t11_mainline.dts`: `framebuffer0 = "/chosen/framebuffer@b8000000"`), und sämtliche Läufe `test5–test11h` erreichten wegen des Initramfs-Abbruchs weder `fbcon` noch `/init` (behebbar erst nach `DRM_MSM` bzw. nach Überleben in `/init`).
- **c) USB-Gadget (`usb-ml@a600000`)**: Stock `dtb0` hat `usb-ml@a600000` (`compatible = "qcom,sm8450-dwc3", "qcom,snps-dwc3"`, flach ohne Kindknoten) sowie `phy-ml@88e3000` (`qcom,usb-snps-hs-7nm-phy`) mit Verweisen auf `gcc-sm8450`, `qcom,rpmhclk` (`0x1f`) und `pm8350`/`pm8350c` `rpmh-regulators`; diese Knoten müssen neben `ramoops@e8000000` für UDC-Bringup aktiv sein.

### 29.3 Bisektion & Messungen auf `b45e5986` (`test11a–i`, 2026-12-08)

Alle Läufe starteten von Bootloader-Fastboot (`18d1:d00d`, `slot_a`, `slot-retry-count:a: 7`):

| Test | `boot_a` | `vendor_boot_a` | Ergebnis (`b45e5986`) | Folgerung |
|---|---|---|---|---|
| `test11a` | `boot-test10.img` | `vendor_boot-stock-ramoops.img` (`ec08130b...`) | `FASTBOOT_RECOVERED` **14.1 s** (`slot-retry-count:a: 7`) | Festes `ramoops@e8000000` akzeptiert; selbe Panic-Zeit. |
| `test11b` | `boot-test11.img` (`46cd1692...`) | `vendor_boot-stock-usb-ramoops.img` (`62a4617d...`) | `FASTBOOT_RECOVERED` **14.1 s** (`Dev 065`) | `ufshc` deaktivieren ändert nichts. |
| `test11c` | `boot-test11.img` | `vendor_boot-usb-only.img` (`ac729b95...`) | `FASTBOOT_RECOVERED` **14.1 s** (`Dev 066`) | 18 nicht-USB-DT-Treiber (`kgsl`, `smmu`, `sdhci`, `tsens`, `glink`, `gpr`, `smp2p`, `ipcc`, `bcm-voter`, `scmi`, `adsp-pas`, ...) ausgeschlossen. |
| `test11d` | `boot-test11d.img` (`82623e77...`, diagnostisch ohne `CPU_IDLE`/`PMIC`-Leaves) | `vendor_boot-usb-only.img` | `FASTBOOT_RECOVERED` **14.1 s** (`Dev 067`) | `CPU_IDLE`/PSCI-cpuidle und 6 SPMI-PMIC-Treiber (`pwrkey`, `spmi-gpio`, `qcom-pon`, `temp-alarm`, `rtc`, `adc5`) ausgeschlossen. |
| `test11e` | `boot-test11d.img` | `vendor_boot-stock_usb_bisect1.img` (`42d2fcb0...`) | `FASTBOOT_RECOVERED` **14.1 s** (`Dev 068`) | `disp_rsc` (`rsc@af20000`), `mmio-sram` (`17D09400`) und `qcom,smem` ausgeschlossen. |
| `test11f` | `boot-test11d.img` | `vendor_boot-stock_usb_bisect2.img` (`50b34a1e...`) | `FASTBOOT_RECOVERED` **14.1 s** (`Dev 069`) | `qcom,scm` (`qtee`/`qseecom`) ausgeschlossen. |
| `test11g` | `boot-test11g.img` (`22001ed2...`, `initcall_blacklist` für 9 `late_initcall`s nach `sdam`) | `vendor_boot-stock_usb_bisect2.img` | `FASTBOOT_RECOVERED` **14.1 s** (`Dev 070`) | `gpio_keys_init`, `regulator_init_complete`, `of_platform_sync_state_init`, `sync_state_resume_initcall`, `qcom_cpufreq_init`, `qcom_icc_bcm_voter_driver_init` u. a. ausgeschlossen. |
| `test11h` | `boot-test11h_p15.img` (`cfbf28c9...`, nur `panic=15` statt `panic=5`) | `vendor_boot-stock_usb_bisect2.img` | `FASTBOOT_RECOVERED` **24.0 s** (`Dev 071`, `+9.9 s`) | Beweist direkt, dass `panic_timeout` den Reboot steuert (`9.1 s` Boot/Reboot + `panic` s). |
| `test11i` | `boot-test11i_lz4.img` (`656c8306...`, **nur** `gzip`→`lz4 -l` Initramfs gegenüber `test11d`) | `vendor_boot-stock_usb_bisect2.img` | **Kein Reboot in 14.1 s / >120 s; USB noch leer** (`awaiting fastboot recovery`) | **14.1-s-Panic komplett eliminiert!** Kernel erreicht PID 1 `/init` und läuft weiter; UDC blieb in `11i` aus, weil `boot-test11d` zuvor `CONFIG_ARM_PSCI_CPUIDLE_DOMAIN=n` setzte (`cluster-pd` `<0x37>` fehlt `apps_rsc` `power-domains = <0x37>` → `-EPROBE_DEFER` auf `apps_rsc` → `rpmh-clk`/`gcc`/`phy`/`usb`). |

- **Task-3-DT-Fix in `t11_mainline.dts` (`out/dist/test11/vendor_boot-t11_mainline.img`, `23b6157b...`)**: `pinctrl@f000000` (`qcom,waipio-pinctrl`, `reg = <0xf000000 0x1000000>`) auf `pinctrl@f100000` (`compatible = "qcom,sm8450-tlmm"`, `reg = <0x0f100000 0x300000>`, `gpio-ranges = <0x9e 0x00 0x00 0xd3>`, `__symbols__` angepasst), `/aliases/framebuffer0` ergänzt und `ramoops@e8000000` gesetzt (`fdtoverlay rc=0`, DTB-in-place-Build ok; Hardware-Test steht nach Owner-Fastboot-Recovery noch aus).

### 29.4 Aufgabe 4: Exakter Todespunkt & Root Cause (vollständig belegt)

1. **Todespunkt im Kernel:** [`init/main.c`](../init/main.c#L1621-L1628) `kernel_init()`:
   `panic("No working init found.  Try passing init= option to kernel.");` — ausgeführt nach allen Initcall-Stufen `1..7s` (deshalb war `nvmem_reboot_mode` nach `sdam_driver_init` bereits aktiv und führte mit `panic=5` in `14.1 s` bzw. `panic=15` in `24.0 s` autonom nach Fastboot zurück).
2. **Ursache in `initramfs` / `unlz4()`:**
   - Stock `vendor_boot_a_A12.img` trägt einen `12,615,520`-Byte-`vendor_ramdisk` im **Legacy-LZ4-Format (`02 21 4c 18` = `0x184c2102`)** über 6 Chunks ohne abschließenden `0x00000000`-EOF-Chunk (`pos = 12,615,520 / 12,615,520`). Stock `boot_a_A12.img` nutzt für seinen Ramdisk ebenfalls Legacy-LZ4 (`02 21 4c 18`).
   - Im v4-Boot hängt der ABL `[vendor_ramdisk] + [boot_ramdisk]` nahtlos aneinander in `[initrd_start .. initrd_end]`. [`lib/decompress_unlz4.c`](../lib/decompress_unlz4.c#L120-L171) liest nach Chunk 6 des `vendor_ramdisk` die nächsten 4 Byte von `boot_ramdisk`:
     - Bei `lz4 -l` (`0x184c2102` = `ARCHIVE_MAGICNUMBER`) springt `unlz4()` in L121 (`continue`) nahtlos auf das zweite Archiv.
     - Bei unserem bisherigen **`gzip` (`1f 8b 08 00` = `chunksize 0x00088b1f = 559,903` B)** interpretiert `unlz4()` den Gzip-Header als LZ4-Chunklänge, scheitert in `LZ4_decompress_safe()` (`"Decoding failed"` → `"decompressor failed"` in [`init/initramfs.c`](../init/initramfs.c#L563)), bricht `unpack_to_rootfs()` in L541 sofort ab und **entpackt unser `boot.img`-Initramfs mit `/init` gar nicht erst**.
3. **Fix umgesetzt & verifiziert (`build-gt2pro.sh`):**
   - `out/.config` sauber auf `arch/arm64/configs/omnipha_sm8450_defconfig` zurückgesetzt (`CONFIG_ARM_PSCI_CPUIDLE=y` / `CONFIG_ARM_PSCI_CPUIDLE_DOMAIN=y` wieder aktiv).
   - [`build-gt2pro.sh`](../build-gt2pro.sh) packt Initramfs jetzt deterministisch mit `lz4 -l -9` (`02214c18`, `out/dist/initramfs.cpio.lz4` `1,183,388` B, `sha256: f1f0fd8fa9236126e7535ea906d30f2b4022f9ddc509a782f10dec3a690b7ab8`) und unterstützt optionales `panic_on_no_udc=1` auf der Cmdline (löst bei fehlendem UDC via `/proc/sysrq-trigger` autonomen Fastboot-Recovery aus).
   - Vollbau `./build-gt2pro.sh`: `OVERALL_VERIFICATION: PASS` (`out/dist/Image` `20,695,048` B `145ab381e9402dd9eff8d326bb2f6c9873c3548eac72351998be3dd73ef94adb`, `out/dist/boot.img` `21,884,928` B `6f348dbcba28c009deda9fd7bd24252374eed2ab237c60c9e55f02238e62ce3e`).
4. **Offen bis zur Owner-Recovery:** Gerät `b45e5986` läuft aktuell in `test11i` (`/init`-Leerlauf ohne UDC und ohne APSS-Watchdog) und benötigt einmalige Tasten-Recovery in Fastboot (`18d1:d00d`), um `out/dist/boot.img` (`PSCI_CPUIDLE_DOMAIN=y` + `lz4 -l`) für USB-Gadget (`1d6b:0104`) und Pstore-Readback zu flashen.

---

## 30. `test12a–b` — PID 1 `/init` & `sysrq`-Recovery (`22.0` s) belegt, `t11_mainline` Hänger & UDC-Lücke (cont25, 2026-12-08)

### 30.1 Messungen auf `b45e5986` (`slot_a`, `slot-retry-count:a: 7`)

Vor dem Test (`Dev 072`, `18d1:d00d`, `pgrep -a -x fastboot` leer) zeigte `out/dist/boot.img` (`6f348dbc...`), dass dessen Cmdline kein `panic_on_no_udc=1` enthält; da Stock `vendor_boot_a_A12.img` (`9b5b31b8...`) weder `usb-ml@a600000` (`qcom,sm8450-dwc3`) noch einen Watchdog trägt, hätte ein Flash von `boot.img` + Stock-`vendor_boot` ohne Recovery-Hook im `/init`-Leerlauf gehangen und den Task-4-Flash verhindert. Daher wurde zunächst mit `out/dist/test12/boot-test12-udc.img` (`out/dist/boot.img` + `panic_on_no_udc=1`, `sha256: 523623aa63bf681bd9e155222fa317d7d62a21c106e644162aebbf5a45d2258d`) gegen USB-fähige `vendor_boot`-DTBs gemessen:

1. **`test12a` (`boot-test12-udc.img` + `out/dist/test11/vendor_boot-stock-usb-ramoops.img` `62a4617d...`, `11:30:44Z` / `12:30:44+01:00`):**
   - Ergebnis: **`FASTBOOT_RECOVERED` bei `22.0` s** (`Dev 073`, `12:31:05` / `18d1:d00d`, `slot-retry-count:a: 7`).
   - Zeitleiste belegt `/init`-Ausführung exakt: `14.1` s (Boot+Panic+Reboot) `+ 5` s (`UDC_TIMEOUT_S=5` in `gadget-setup.sh`) `+ 3` s (`sleep 3` vor `echo c > /proc/sysrq-trigger`) `= 22.1 s` (~`22.0` s gemessen). `/sys/class/udc` blieb auch mit `PSCI_CPUIDLE_DOMAIN=y` + `stock_usb_ramoops.dts` leer; `ramoops@e8000000` enthält den `test12a`-Kernel-/`sysrq`-Dump in DRAM, war aber ohne aktiven USB-/UART-Kanal noch nicht auslesbar.
2. **`test12b` (`boot-test12-udc.img` + `out/dist/test11/vendor_boot-t11_mainline.img` `23b6157b...`, `11:32:22Z` / `12:32:22+01:00`):**
   - Ergebnis: **`TIMEOUT 40s` (`>60` s, kein USB, kein Fastboot)**; `journalctl -k` meldet nur `usb 1-1: USB disconnect, device number 73`.

### 30.2 Exakter Abbruch-/Hängervergleich (`stock_usb_ramoops.dts` vs. `t11_mainline.dts`)

- Während `stock_usb_ramoops.dts` (`test12a`) sauber bis in PID 1 `/init` lief, blieb `t11_mainline.dts` (`test12b`) bereits vor `nvmem_reboot_mode_panic()`/`/init` stehen. Ein Abgleich aller aktiven `compatible`-Einträge beider DTs zeigt exakt **6** nur in `t11_mainline.dts` aktive Knoten:
  1. **`pinctrl@f100000` (`qcom,sm8450-tlmm`)**: übernahm aus `stock_base.dts` nur `qcom,gpios-reserved`, nicht aber das von [`drivers/pinctrl/qcom/pinctrl-msm.c`](../drivers/pinctrl/qcom/pinctrl-msm.c) ausgewertete **`gpio-reserved-ranges = <28 4>, <36 4>`** (`<0x1c 0x04 0x24 0x04>`, TZ-geschützte QUP-GPIOs wie in [`sm8450-realme-gt2pro.dts`](../arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts#L629)).
  2. **`clock-controller@af00000` (`qcom,sm8450-dispcc`)**: trug nur 4 Clock-Einträge statt der 16 Einträge aus [`sm8450.dtsi`](../arch/arm64/boot/dts/qcom/sm8450.dtsi#L3693-L3708) und keine `clock-names`; [`disp_cc_sm8450_probe()`](../drivers/clk/qcom/dispcc-sm8450.c#L1798-L1838) schreibt PLL/MISC-Register (`0xaf00000`), was ohne aktives `GCC_DISP_AHB_CLK`/MMCX zum Bus-Hänger führt.
  3. **`watchdog@17410000` (`qcom,apss-wdt-sm8450`, `qcom,kpss-wdt`)**: `qcom_watchdog_driver_init` liegt in `out/System.map` auf `idx 567` **vor** `sdam_driver_init` (`idx 587`), sodass jeder Fehler in [`qcom_wdt_probe()`](../drivers/watchdog/qcom-wdt.c#L223-L310) vor `nvmem_reboot_mode` greift (fehlt im Stock-DTB komplett).
  4. **`power-controller` (`qcom,sm8450-rpmhpd`)** (in `core_initcall` unter `rsc@17a00000`), `geniqup-ml@9c0000` (`qcom,geni-se-qup`) und `chosen/simple-framebuffer`.
- **Offline-Fix gebaut (`out/dist/test12/vendor_boot-t12_mainline.img`, `sha256: 77abb178e3c8957b24457d91c5e7f6a27945d0a3b5f1ac6e8ebb2fe43eb258ec`):** `t12_mainline.dts` (`fdtoverlay rc=0`, 4 FDTs intakt) ergänzt `gpio-reserved-ranges = <0x1c 0x04 0x24 0x04>` in `pinctrl@f100000` und schaltet `dispcc@af00000` (passiv `"qcom,waipio-dispcc", "syscon"`), `watchdog@17410000` (`disabled`) sowie `rpmhpd` (`disabled`) bis zum erfolgreichen UDC-Bringup ab.

### 30.3 `test12c` — Flash & 10-Minuten-Messung mit `vendor_boot-t12_mainline.img` (`22.0` s Fastboot-Recovery, 2026-12-08)

Nach Owner-Recovery in Bootloader-Fastboot (`Dev 074`, `18d1:d00d`, `slot-retry-count:a: 7`, `pgrep -a -x fastboot` leer) zeigte der Owner-Bericht zudem, dass `test12b` (`t11_mainline`) erneut in einer Bootloop hing. Anschließend Flash + 10-Minuten-Messung (`out/dist/flash-test-cont25.log`, 38 Polls alle `16` s über `610.6` s):

- **Flash (`11:49:59Z` / `12:49:59+01:00`):** `boot_a` = `out/dist/test12/boot-test12-udc.img` (`523623aa...`, `0.958s` OKAY), `vendor_boot_a` = `out/dist/test12/vendor_boot-t12_mainline.img` (`77abb178...`, `0.682s` OKAY), `set_active a`, `reboot` (`12:49:59`).
- **Messung:**
  - **`journalctl -k`:** `12:49:59` `USB disconnect, device number 74` → **`12:50:21` (`22` s nach Reboot!)** `new high-speed USB device number 75` (`18d1:d00d`, `SerialNumber: b45e5986`).
  - **Polls 1–38 (`16.1 s .. 610.6 s`):** Poll 1 (`16.1 s`) leer (`reboot`+`panic=5`+`UDC_TIMEOUT_S=5`+`sleep 3`), Polls 2–38 (`32.2 s .. 610.6 s`) durchgehend stabil `18d1:d00d` (`Dev 075`), `gadget_seen=0`, `adb=[]`. Post-Measurement `slot-retry-count:a: 7`, `slot-unbootable:a: no`, `current-slot: a`, `is-userspace: no`.
- **Ergebnis & UDC-/Log-Lücke:**
  1. **`t12_mainline`-Fix bestätigt:** Anders als `test12b` (`t11_mainline`) bootet `t12_mainline.dts` sauber ohne Bootloop/Hänger bis in PID 1 `/init` (`gadget-setup.sh` 5 s + `sysrq` 3 s → `22` s Fastboot-Recovery) und bleibt **autonom im Fastboot (`Dev 075`)** ohne Owner-Eingriff erreichbar.
  2. **UDC (`usb-ml@a600000`) & Pstore-Readback weiterhin offen:** Da kein `1d6b:0104`, ADB oder UART-Kabel aktiv war, konnte `dmesg`/`/sys/fs/pstore/*` (in DRAM unter `ramoops@e8000000`) noch nicht ausgelesen werden — die genaue Laufzeit-Fehlermeldung in `dmesg` bleibt damit dokumentierte Lücke. Quellcode-/DT-Analyse von `t12_mainline.dts` nennt als nächste konkrete UDC-Blocker: (a) `rsc@17a00000` (`apps_rsc`) trägt `power-domains = <0x37>` (`cluster-pd`), was bei Fehlschlag von [`psci_cpuidle_domain_probe()`](../drivers/cpuidle/cpuidle-psci-domain.c#L164-L174) (`psci_pd_remove()`) `apps_rsc` in `-EPROBE_DEFER` hält (obwohl [`rpmh_rsc_probe()`](../drivers/soc/qcom/rpmh-rsc.c#L1126-L1135) auch ohne `power-domains` arbeitet), und (b) [`clk_rpmh_probe()`](../drivers/clk/qcom/clk-rpmh.c#L1047-L1057) bricht bei fehlendem nicht-VRM-Eintrag in `sm8450_rpmh_clocks[]` (z. B. `"IP0"`) mit `-ENODEV` ab, sodass `bi_tcxo` (`gcc-sm8450`) und `ref` (`phy-ml@88e3000`) ausfallen.















## 31. `test13-udc` — `apps_rsc`-`cluster-pd` & `clk_rpmh`-BCM-Fix, 10-min-Messung (cont26, 2026-12-08)

- **Blocker-1-Fix (`t13_mainline.dts` / `vendor_boot-t13_mainline.img`):** Aus `out/dist/test12/t12_mainline.dts` wurde `power-domains = <0x37>;` (`cluster-pd`) auf `/soc/rsc@17a00000` (`apps_rsc`) und `cluster-device` entfernt, ebenso `/soc/psci/cpu-pd0..7` (`0x05`..`0x14`), `/soc/psci/cluster-pd` (`0x37`), deren `__symbols__`-Einträge sowie `power-domains`/`power-domain-names = "psci"` auf `cpu@0..5` und `cpu@700` (`cpu@600` behielt im Diff versehentlich ein verwaistes `power-domains = <0x12>;`, `/soc/psci` besitzt jedoch keine PD-Unterknoten mehr und `apps_rsc` referenziert kein `cluster-pd`). Gegenprobe: `/tmp/dtbo_ferrari.dts` referenziert weder `CLUSTER_PD` noch `CPU_PD*`. `fdtoverlay -i out/dist/test13/t13_mainline_dedup.dtb -o /tmp/t13_mainline_merged.dtb /tmp/dtbo_ferrari.dtb` lieferte `rc=0` (`462007 -> 461774` B, `t13_mainline_dedup.dtb` `sha256: d5c6fc0d1f600fad270d6386b77ee7cd803bde323532092467f34b980e1cc501`); `tools/mkvendorboot_dtb_inplace.py` packte `out/dist/test13/vendor_boot-t13_mainline.img` (`sha256: cff32ee1591d9f04cbeb41c40888cb0a5e95df0766c5b9676dd622cdd06a5aa0`, `4` FDTs intakt, `dtb#0` gepaddet auf `493518` B, `new dtb#0 sha256: d6da83780addd662cc663fe02cdfe27b0d8ef6666039d6dbcb585f357f2cc32a`).
- **Blocker-2-Fix (`drivers/clk/qcom/clk-rpmh.c` L1048–1065):** `aop_cmd_db_region@80860000` (`qcom,cmd-db`, `0x20000` B) und `cmd_db_dev_probe()` verifiziert. In `sm8450_rpmh_clocks[]` sind neben VRM-Clocks nur die ARC-Clocks `RPMH_CXO_CLK`/`RPMH_CXO_CLK_A` (`"xo.lvl"`) und die BCM-Clock `RPMH_IPA_CLK` (`clk_rpmh_ipa`, `"IP0"`, `&clk_rpmh_bcm_ops`, `res_addr = 0`) enthalten. In `clk_rpmh_probe()` führt ein fehlendes `cmd_db_read_addr()` bei BCM-Clocks (`rpmh_clk->hw.init->ops == &clk_rpmh_bcm_ops`) jetzt zu `dev_warn("optional RPMh BCM clock %s (%s) missing from cmd-db\n", ...)` + `continue` statt Abbruch des gesamten `qcom,sm8450-rpmh-clk`-Providers mit `-ENODEV`; fehlendes `"xo.lvl"` bricht weiterhin mit `-ENODEV` ab.
- **Kernel-Build & statische UDC-Prüfung:** `./build-gt2pro.sh` → `OVERALL_VERIFICATION: PASS` (`out/dist/Image` `sha256: ff9d71d64cd269713a213636af899ac5e1e7688378200489ea9f686803ba5c97`, `out/dist/boot.img` `sha256: 8e74cd7d04e61f16c0a73c1b0d264b57ee9ef4208e73c9bf6b6f17810f83a7a1`, `out/dist/initramfs.cpio.lz4` `sha256: f1f0fd8fa9236126e7535ea906d30f2b4022f9ddc509a782f10dec3a690b7ab8`), plus `out/dist/test13/boot-test13-udc.img` (`sha256: 804cd70073b3e3af7341e743c227e60ffc12fa8b59cc79cf9ef8ce8ecd657118`, mit `panic_on_no_udc=1`). In `out/.config` sind `USB_DWC3=y`, `USB_DWC3_DUAL_ROLE=y`, `USB_DWC3_QCOM=y`, `PHY_QCOM_USB_SNPS_FEMTO_V2=y`, `GENERIC_PHY=y`, `QCOM_COMMAND_DB=y`, `QCOM_CLK_RPMH=y`, `SM_GCC_8450=y`, `REGULATOR_QCOM_RPMH=y`, `REGULATOR_FIXED_VOLTAGE=y`, `QCOM_RPMH=y`, `QCOM_PDC=y`, `RESET_CONTROLLER=y`, `USB_GADGET=y`/`CONFIGFS`/`F_ACM`/`F_RNDIS`/`U_SERIAL_CONSOLE`/`USB_ROLE_SWITCH=y`; `QCOM_PMIC_GLINK`/`UCSI_PMIC_GLINK`/`TYPEC_UCSI=m` liegen nicht im Initramfs (im Merged-DT ist `usb-ml@a600000` mit `dr_mode = "peripheral"`, `maximum-speed = "high-speed"`, `phys = <0x57b>`, `phy-names = "usb2-phy"` davon entkoppelt). Alle USB-/PHY-Phandles im `/tmp/t13_mainline_merged.dts` (`0x01`, `0x1f`, `0x20`, `0x23` `GCC_USB30_PRIM_*`/`USB30_PRIM_GDSC`/`GCC_USB30_PRIM_BCR`/`GCC_QUSB2PHY_PRIM_BCR`, `0x3d` `qcom,pdc`, `0x272`, `0x571` `vph_pwr`, `0x577`–`0x57b`, `0x326`) und Stock-Namen (`smpb11`/`smpb12`/`ldob2`/`ldob5`/`ldoc1`/`bobc1`) wurden verifiziert.
- **10-min-Hardwaremessung `test13-udc` (`RE547F` / `b45e5986`, Slot `_a`, `2026-12-08T12:17:46Z`, Log [`out/dist/flash-test-cont26.log`](../out/dist/flash-test-cont26.log)):**
  - Vor Flash `slot-retry-count:a=7`; `boot_a` (`0.944 s`), `vendor_boot_a` (`0.768 s`), `set_active a`, `reboot` bei `12:17:46Z` (`13:17:46` lokal).
  - **`journalctl -k`:** `13:17:46` `USB disconnect, device number 75` → **`13:18:08` (`22` s nach `reboot`)** `18d1:d00d`, `SerialNumber: b45e5986` (`Dev 076`). `14.1 s` Kernel+`/init` + `5 s` `UDC_TIMEOUT_S` (`gadget-setup.sh`) + `3 s` `sleep` vor `echo c > /proc/sysrq-trigger` (`panic_on_no_udc=1`) = `22.1 s`.
  - **Polls 1–38 (`16.1 s .. 610.5 s`):** Poll 1 (`16.1 s`) leer; Polls 2–38 (`32.1 s .. 610.5 s`) durchgehend `18d1:d00d` (`Dev 076`), `gadget_seen=0`, `adb=[]`. Post-Measurement `slot-retry-count:a: 7`, `slot-unbootable:a: no`, `current-slot:a`, `is-userspace:no`.
  - **Offene Lücke:** `/sys/class/udc` erschien trotz beider Fixes nicht innerhalb von `UDC_TIMEOUT_S=5`. Da ohne aktives USB-Gadget (`1d6b:0104` / `172.16.42.1:8080`), ADB oder 1,8-V-UART (`serial@99c000`) kein Leseweg auf `/sys/fs/pstore` oder `/run/pstore/live-dmesg.txt` besteht, ist die genaue Laufzeit-Ursache (z. B. verbleibendes `-EPROBE_DEFER`/`-ENODEV` in `gcc-sm8450`, `regulators-0`/`regulators-1` oder `phy-ml@88e3000`/`usb-ml@a600000`, Probe > `UDC_TIMEOUT_S=5`, oder fehlende/fehlerhafte Clock/Supply-Initialisierung) aus diesem Lauf nicht direkt beobachtbar und wird nicht gemutmaßt.

## 32. `test14-fbpattern` — Roh-Testmuster in `0xb8000000` (`early_initcall`), Fastboot-Recovery `22` s (cont27, 2026-12-08)

- **Ziel (Priorität 1 — Sichtkontrolle auf DSI-Command-Mode-Panel):** Prüfung, ob der ABL-Continuous-Splash-Puffer (`0xb8000000`, `splash_region` `no-map` `0x2b00000` B, `1080x2412`, `stride=4320`, `a8r8g8b8`) nach Kernel-Übergabe ohne `DRM_MSM` und ohne `simpledrm`/`fbcon` weiterhin auf dem Panel aufgefrischt wird.
- **Minimaler Kernel-Hook ([`drivers/soc/qcom/gt2pro_fbpattern.c`](../drivers/soc/qcom/gt2pro_fbpattern.c), [`Kconfig`](../drivers/soc/qcom/Kconfig), [`Makefile`](../drivers/soc/qcom/Makefile)):**
  - Neues Opt-in-Symbol `CONFIG_QCOM_SM8450_FBPATTERN` (Standard `n`, nur lokal in `out/.config` aktiviert; `omnipha_sm8450_defconfig` bleibt unverändert).
  - `gt2pro_fbpattern_init()` (`early_initcall`) mappt `0xb8000000` über `ioremap_wc()` (`10,419,840` B = `4320 * 2412`), schreibt per `__iowrite32_copy()` + `wmb()` drei eindeutige `a8r8g8b8`-Bänder (oberes Drittel `y=0..803` Rot `0xffff0000`, mittleres Drittel `y=804..1607` 64×64-Schachbrett `0xffffffff`/`0xff000000`, unteres Drittel `y=1608..2411` Grün `0xff00ff00`) und gibt Mapping/Zeilenpuffer wieder frei (`iounmap()`).
- **Build & Verpackung (`test14-fbpattern`):** `./build-gt2pro.sh` → `OVERALL_VERIFICATION: PASS` (`out/dist/Image` `sha256: a2b11505a24af7bab83477dfaf435fe71cb79166b33d5cbe5be3921d0812f8ce`, Symbol `gt2pro_fbpattern_init` in `out/System.map`, `out/dist/initramfs.cpio.lz4` `sha256: f1f0fd8fa9236126e7535ea906d30f2b4022f9ddc509a782f10dec3a690b7ab8`). Gepackt mit `initcall_debug panic=5 oops=panic panic_on_no_udc=1` in `out/dist/test14/boot-test14-fbpattern.img` (`sha256: 08e077c81a6a02e8c208a4a7db4a1a4eb7a5f0bbbaedf682c4ed2ca68af029c8`).
- **Flash & Messung (`RE547F` / `b45e5986`, Slot `_a`, `2026-12-08T12:45:24Z`, Log [`out/dist/flash-test-cont27.log`](../out/dist/flash-test-cont27.log)):**
  - Vor Flash `slot-retry-count:a=7`; `boot_a` = `boot-test14-fbpattern.img` (`0.925 s`), `vendor_boot_a` = `out/dist/test13/vendor_boot-t13_mainline.img` (`0.729 s`), `set_active a`, `reboot`.
  - **`journalctl -k`:** `13:45:24` `USB disconnect, device number 76` → **`13:45:46` (`22` s nach `reboot`)** `18d1:d00d`, `SerialNumber: b45e5986` (`Dev 077`); Polls 2–4 (`32.2 s .. 64.3 s`) stabil im Fastboot, `gadget_seen=0`, Post-Measurement `slot-retry-count:a: 7`, `slot-unbootable:a: no`, `current-slot:a`.
  - Bestätigt: `gt2pro_fbpattern_init()` lief ohne Crash/Hänger vor `/init` und das Gerät kehrte nach `22` s autonom in den Fastboot (`Dev 077`) zurück. Für die Auswertung (Rot/Schachbrett/Grün sichtbar = ABL-Panel-Pipe live, `fbcon` ohne `DRM_MSM` möglich vs. nur statisches realme-Logo = Command-Mode-GRAM ohne MDP-Flush tot) steht noch die visuelle Sichtung/Foto durch den Owner während des ~`8–22` s Boot-Fensters (`fastboot -s b45e5986 reboot`) aus (`boot_a` bleibt mit `test14-fbpattern` auf dem Gerät).
  - Nebenbefund zu Task 3: In `out/.config` ist `CONFIG_DYNAMIC_DEBUG` derzeit deaktiviert (`# CONFIG_DYNAMIC_DEBUG is not set`) und `CONFIG_FRAMEBUFFER_CONSOLE=y` bereits aktiviert.

## 33. `test15-fbpattern-persist` — Dauerfenster (>10 min) für Panel-Foto, Auswertungsmatrix (cont28, 2026-12-08)

- **Hintergrund:** Bei `test14-fbpattern` (`out/dist/test14/boot-test14-fbpattern.img`, `sha256: 08e077c81a6a02e8c208a4a7db4a1a4eb7a5f0bbbaedf682c4ed2ca68af029c8`) betrug das sichtbare Fenster vor der autonomen Fastboot-Rückkehr (`panic_on_no_udc=1`) nur ~`14–22` s — zu kurz für ein Foto durch den Owner.
- **Persistenter Build (`test15-fbpattern-persist`):**
  - Unverändertes `out/dist/Image` (`sha256: a2b11505a24af7bab83477dfaf435fe71cb79166b33d5cbe5be3921d0812f8ce`, Symbol `gt2pro_fbpattern_init` in `early_initcall`, `CONFIG_QCOM_SM8450_FBPATTERN=y` lokal in `out/.config`) + `out/dist/initramfs.cpio.lz4` (`sha256: f1f0fd8fa9236126e7535ea906d30f2b4022f9ddc509a782f10dec3a690b7ab8`).
  - Neu verpackt in `out/dist/test15/boot-test15-fbpattern-persist.img` (`sha256: ed1442702a45c71fc4370acdaf38cf49b0a371a75d7a1128d83b57900e3839f8`) mit Cmdline ohne `panic=5`, ohne `oops=panic` und ohne `panic_on_no_udc=1`, stattdessen `panic=0` (`CONFIG_PANIC_TIMEOUT=5` damit überschrieben; `watchdog@17410000` bleibt in `t13_mainline.dts` `disabled`). `/init` bleibt nach dem 5-s-`gadget-setup.sh`-Timeout dauerhaft in `while :; do sleep 60; done`.
- **10-min-Hardwaremessung (`RE547F` / `b45e5986`, Slot `_a`, `2026-12-08T12:52:05Z`, Log [`out/dist/flash-test-cont28.log`](../out/dist/flash-test-cont28.log)):**
  - Vor Flash `slot-retry-count:a=7`; `boot_a` = `boot-test15-fbpattern-persist.img` (`0.914 s`), `vendor_boot_a` = `out/dist/test13/vendor_boot-t13_mainline.img` (`sha256: cff32ee1591d9f04cbeb41c40888cb0a5e95df0766c5b9676dd622cdd06a5aa0`, `0.746 s`), `set_active a`, `reboot`.
  - **`journalctl -k`:** `13:52:05` `USB disconnect, device number 78`. **Polls 1–38 (`16.1 s .. 610.3 s`):** durchgehend `usb=[] fb=[] adb=[]`, `first_usb=[]`, `gadget_seen=0`. Kein Reset und keine Fastboot-Rückkehr über `>10` min: das Muster liegt dauerhaft auf `0xb8000000`, solange `/init` läuft.
- **Entscheidungspfad nach Owner-Foto (Urteil steht noch aus):**
  1. **Rot/Schachbrett/Grün sichtbar:** ABL-Display-Pipe bleibt nach Kernel-Übergabe aktiv → `simpledrm`/`CONFIG_FRAMEBUFFER_CONSOLE=y` (`/chosen/framebuffer@b8000000` mit `stride = 4320`, `format = "a8r8g8b8"`, `/aliases/framebuffer0`, `stdout-path = "framebuffer0"` + `fbcon=map:0` — bereits im `t13`-DT vorbereitet, aktuell nur durch `dispcc` `disabled` in `simpledrm`-Clocks blockiert) weiterverfolgen.
  2. **Weiterhin nur statisches realme-Logo:** Das Samsung-`S6E3HC3`-Panel (`/tmp/dtbo_ferrari.dts` L12121ff, `qcom,mdss-dsi-panel-type = "dsi_cmd_mode"`) aktualisiert sein GRAM ohne MDP-TE-/Frame-Flush (`qcom,platform-te-gpio = 0x56`, `qcom,sm8450-mdss` `display-subsystem@ae00000`, `qcom,sm8450-dispcc` `clock-controller@af00000` mit `GCC_DISP_AHB_CLK`/`MDSS_GDSC`/`DISP_CC_MDSS_MDP_CLK`/`DISP_CC_MDSS_VSYNC_CLK`, `CONFIG_DRM_MSM`) nicht. Damit ist die einfache Framebuffer-Route ohne `DRM_MSM` geschlossen; nächster Pfad ist Task 3 (USB-Gadget mit `CONFIG_DYNAMIC_DEBUG=y` / `initcall_debug`) oder UART (`serial@99c000`).
- **Artefakte & Wiederherstellung nach Foto:** Für die Rückkehr zu autonomen Selbst-Recovery-Läufen (Schritt 4, nach Tasten-Recovery des Owners in den Fastboot) liegen `out/dist/test14/boot-test14-fbpattern.img` (`08e077c8...`, `panic_on_no_udc=1`) und `out/dist/test13/boot-test13-udc.img` (`804cd700...`, `panic_on_no_udc=1`) bereit.

## 34. `test16-fbconsole` — Panel-Pfad durch Owner-Foto belegt, Bitmap-Kernelkonsole gebaut (cont29, 2026-12-08)

- **Belegter Kanal (Owner-Foto 13:57 auf `test15-fbpattern-persist`):** Der Owner bestätigte per Foto um `13:57` alle drei Bänder (Rot / 64×64-Schachbrett / Grün) auf dem Display. Damit ist bewiesen, dass direkte `ioremap_wc`-Schreibzugriffe in `0xb8000000` (`a8r8g8b8`, `1080x2412`, `stride=4320`) ohne `CONFIG_DRM_MSM`, `dispcc` und expliziten MDP/DSI-Flush auf dem Panel erscheinen.
- **Gewählter Konsolen-Weg (`drivers/soc/qcom/gt2pro_fbconsole.c`, `CONFIG_QCOM_SM8450_FBCONSOLE`, Standard `n`):**
  - Selbstständige `register_console()`-Konsole (`"gt2fb"`, `.flags = CON_PRINTBUFFER | CON_ENABLED | CON_ANYTIME`) anstelle des Fallback-Pfads `simpledrm`/`fbcon`: weil `simpledrm` unter `t13_mainline.dts` wegen deaktiviertem `dispcc` (`0xaf00000`) im Clock-Defer hängt und bei `console=tty0 console=ttyMSM0` ohne eigenes `register_console(..., CON_ENABLED)` keine frühen Puffer auf `0xb8000000` ausgibt. Durch `CON_ENABLED` akzeptiert `kernel/printk/printk.c` (`register_console()`, L4127) die Konsole trotz bestehender `console=`-Parameter und gibt per `CON_PRINTBUFFER` ab Zeile 0 alle gepufferten `printk`-Meldungen aus.
  - **Geometrie & Rendering:** Mappt `0xb8000000` einmalig im `early_initcall` (`gt2pro_fbconsole_init()`) per `ioremap_wc()` (`10,419,840` B), hält eine `67×100`-Zeichenmatrix (`fb_chars[100][67]`, `2×2`-skalierter eingebetteter `8×8`-ASCII-Font aus [`lib/fonts/font_8x8.c`](../lib/fonts/font_8x8.c) = `16×16` Pixel Weiß auf Schwarz) in `y = 0..1599` (obere 2/3, 20-Zeilen-Jump-Scroll ohne WC-Lesezugriffe über `fb_line[]` + `__iowrite32_copy()` + `wmb()`, `oops_in_progress`-sicher) sowie das Bestätigungsmuster in `y = 1600..2411` (Rot `1600..1735`, 64×64-Schachbrett `1736..2055`, Grün `2056..2411`).
- **Build (`test16-fbconsole`):** `CONFIG_QCOM_SM8450_FBPATTERN` aus / `CONFIG_QCOM_SM8450_FBCONSOLE=y` lokal in `out/.config`, `./build-gt2pro.sh` → `OVERALL_VERIFICATION: PASS`:
  - `out/dist/Image`: `sha256: 9a37ae13757c721a66e9b47908ed75d69285b20b32d9643d0562108224ad4065` (`gt2pro_fbconsole_init`, `gt2pro_fbcon_write`, `gt2pro_fbcon` in `out/System.map`).
  - `out/dist/test16/boot-test16-fbconsole.img`: `sha256: 35420b356f29338c79161caf86fc852137d6e383ebbe2a21d051d0301b4dce4c` (`out/dist/initramfs.cpio.lz4` `f1f0fd8f...`, Cmdline `earlycon=tty0,115200n8 console=tty0 console=ttyMSM0,115200n8 console=ttyGS0 ignore_loglevel loglevel=8 printk.time=1 clk_ignore_unused pd_ignore_unused nokaslr panic=0` — bewusst ohne `panic_on_no_udc=1`, `oops=panic`, `panic=5` und ohne `initcall_debug`-Spam, damit Kernelfehler + `deferred probe pending:` nach `CONFIG_DRIVER_DEFERRED_PROBE_TIMEOUT=10` + `/init`-Logs auf den 100 Zeilen sichtbar bleiben; `watchdog@17410000` bleibt in `t13_mainline.dts` `disabled`).
- **Blocker vor Flash:** `lsusb` sieht kein USB-Gerät (`test15-fbpattern-persist` läuft noch dauerhaft im `/init`-Loop). Für den Flash von `boot-test16-fbconsole.img` + `vendor_boot-t13_mainline.img` (`cff32ee1...`) wird eine einmalige manuelle Fastboot-Rückkehr durch den Owner benötigt (Kabel dran, Power halten bis schwarz, loslassen, Vol- halten bis Fastboot `18d1:d00d`).
- **Update cont29a — Flash & 10-min-Hardwaremessung `test16-fbconsole` (`RE547F` / `b45e5986`, Slot `_a`, `2026-12-08T13:47:54Z`, Log [`out/dist/flash-test-cont29a.log`](../out/dist/flash-test-cont29a.log)):**
  - Nach manuellem Fastboot-Handgriff des Owners (`Dev 079`, `14:47`, `slot-retry-count:a=7`): `boot_a` = `out/dist/test16/boot-test16-fbconsole.img` (`35420b35...`, `0.941 s`), `vendor_boot_a` = `out/dist/test13/vendor_boot-t13_mainline.img` (`cff32ee1...`, `0.760 s`), `set_active a`, `reboot` (`14:47:54` `USB disconnect, device number 79`).
  - **Polls 1–16 (`16.1 s .. 257.0 s` / `4 min 17 s`):** `usb=[] fb=[] adb=[]` — der Kernel blieb **`271 s` (`4 min 31 s`)** aktiv auf dem Panel (ausreichendes Zeitfenster für Sichtung/Foto).
  - **`14:52:25` (`+271 s`):** `18d1:d00d` (`Dev 080`, `b45e5986`) zurück im Fastboot; **Polls 17–38 (`273.1 s .. 610.4 s`)** durchgehend Fastboot (`gadget_seen=0`, `slot-retry-count:a: 7`, `current-slot:a`). Da `panic=0` gesetzt war (Kernel-Panic ruft keinen `emergency_restart()` auf) und `watchdog@17410000` deaktiviert ist, erfolgte die Rückkehr bei `271 s` durch manuellen Owner-Handgriff oder Hardware-/PMIC-Reset.
  - **Offener Befund:** Das visuelle Urteil / Foto des Owners aus dem `271-s`-Fenster steht für diese Antwort noch aus (`boot_a` trägt weiterhin `test16-fbconsole`, d. h. ein `fastboot -s b45e5986 reboot` öffnet das Fenster jederzeit erneut).
  - **Vorschlag für Folgelauf (Task 4 — Autonomie + Panic-Readback, sobald Konsole auf dem Panel bestätigt ist):**
    1. **Autonomie wiederherstellen (`boot-test16-fbconsole-autorecover`):** gleiches `Image` (`9a37ae13...` mit `"gt2fb"`) + `initramfs.cpio.lz4` (`f1f0fd8f...`), gepackt mit `panic=30 oops=panic panic_on_no_udc=1` gegen `vendor_boot-t13_mainline.img`. Bei leerem `/sys/class/udc` löst `gadget-setup.sh` nach `5 + 3` s `echo c > /proc/sysrq-trigger` aus (`oops_in_progress`-sicher via `gt2pro_fbcon_write()`), `nvmem-reboot-mode` schreibt `0x02` (`mode-bootloader`), und `panic=30` hält den vollständigen Panic-/Call-Trace **30 s** lang lesbar auf dem Panel vor autonomer Rückkehr in den Fastboot (`~44 s` Gesamtzyklus statt `22 s` bei `panic=5`).
    2. **Gezielte Panic-Auslösung für Trace-Readback:** Alternativ/ergänzend `sysrq_always_enabled=1` oder reguläres `panic_on_no_udc=1` nach `CONFIG_DRIVER_DEFERRED_PROBE_TIMEOUT=10` (ggf. `UDC_TIMEOUT_S=12`), sodass sowohl die `deferred probe pending:`-Liste als auch der anschließende `sysrq c`-Panic-Backtrace vollständig auf `"gt2fb"` sichtbar werden und danach autonom nach Fastboot zurückkehren.
- **Update cont30 — Konsole durch Owner-Foto (`14:52`) bestätigt + erstes lesbares Kernel-Log + `test17-fbconsole-hold` (`2026-12-08T14:14:26Z`):**
  - **Bestätigtes Owner-Foto (`14:52`, `input-fcba4e71-bc27-47dd-95d6-84d1e91cdf2c.jpg`):** Oberer Teil (`y = 0..1599`) zeigt gestochen scharfen weißen Bitmap-Text auf Schwarz, unterer Teil (`y = 1600..2411`) zeigt Rot / 64×64-Schachbrett / Grün. Der Owner hat nach Sichtung manuell über Tastenkombination in Fastboot (`Dev 080`, `14:52:25`) gewechselt.
  - **Transkription der ersten lesbaren Kernel-Logzeilen aus dem Foto (`test16-fbconsole`, wörtlich):**
    ```text
    [    0.333027] calling  security_initcall_late_sync+0x0/0xfc @ 1
    [    0.333228] clk: Not disabling unused clocks
    [    0.333295] pd: genpd: Not disabling unused power domains
    [    0.334027] Freeing unused kernel memory: 896K
    [    0.334076] Run /init as init process
    [    0.340270] initramfs: mounted /proc /sys /dev /dev/pts
    [    0.340687] initramfs: /sys/fs/pstore empty
    [    5.362705] initramfs: gadget-setup failed (no UDC or configfs error)
    [    5.363532] initramfs: /dev/ttyGS0 unavailable; falling back to /dev/tty0 shell
    [   10.473621] probe of c42d000.qcom,spmi:qcom,pm8350@1:qcom,temp-alarm@a00 with driver spmi-temp-alarm returned -517 after 8 usecs
    [   10.473859] probe of c42d000.qcom,spmi:qcom,pm8350b@3:qcom,temp-alarm@a00 with driver spmi-temp-alarm returned -517 after 2 usecs
    [   10.474125] probe of c42d000.qcom,spmi:qcom,pmr735a@4:qcom,temp-alarm@a00 with driver spmi-temp-alarm returned -517 after 2 usecs
    [   10.474306] rpmh af20000.rsc: probe with driver rpmh failed with error -22
    [   10.474369] probe of af20000.rsc with driver rpmh returned 22 after 144 usecs
    [   10.474724] probe of 100000.clock-controller with driver gcc-sm8450 returned -517 after 11 usecs
    [   10.475370] probe of ac15000.qcom,cci0 with driver simple-pm-bus returned 19 after 474 usecs
    [   10.476231] probe of ac16000.qcom,cci1 with driver simple-pm-bus returned 19 after 301 usecs
    [   10.476677] probe of 88e3000.phy-ml with driver qcom-snps-hs-7nm-phy returned -517 after 10 usecs
    [   10.476862] probe of 9c0000.geniqup-ml with driver geni_se_qup returned -517 after 3 usecs
    [   10.479187] probe of b8000000.framebuffer with driver simple-framebuffer returned -517 after 2 usecs
    [   10.479463] probe of a600000.usb-ml with driver dwc3-qcom returned -517 after 2 usecs
    [   10.479961] platform c42d000.qcom,spmi:qcom,pm8350@1:qcom,temp-alarm@a00: deferred probe pending: platform: supplier c42d000.qcom,spmi:qcom,pmk8350@0:vadc@3100 not ready
    [   10.480026] platform c42d000.qcom,spmi:qcom,pm8350b@3:qcom,temp-alarm@a00: deferred probe pending: platform: supplier c42d000.qcom,spmi:qcom,pmk8350@0:vadc@3100 not ready
    [   10.480081] platform c42d000.qcom,spmi:qcom,pmr735a@4:qcom,temp-alarm@a00: deferred probe pending: platform: supplier c42d000.qcom,spmi:qcom,pmk8350@0:vadc@3100 not ready
    [   10.480137] platform 100000.clock-controller: deferred probe pending: platform: wait for supplier /soc/rsc@17a00000/qcom,rpmhclk
    [   10.480181] platform 88e3000.phy-ml: deferred probe pending: platform: wait for supplier /soc/rsc@17a00000/regulators-0/ldo2
    [   10.480222] platform 9c0000.geniqup-ml: deferred probe pending: platform: supplier 100000.clock-controller not ready
    [   10.480261] platform b8000000.framebuffer: deferred probe pending: platform: supplier 100000.clock-controller not ready
    [   10.480742] platform a600000.usb-ml: deferred probe pending: platform: supplier 88e3000.phy-ml not ready
    ```
  - **Kernbefund aus diesem Log:** `100000.clock-controller` (`gcc-sm8450`) und `88e3000.phy-ml` hängen beide auf Kindern von `/soc/rsc@17a00000` (`apps_rsc`: `qcom,rpmhclk` und `regulators-0/ldo2`), während `17a00000.rsc` selbst **nicht** in `deferred probe pending` steht (d. h. `cmd-db`, `17a00000.rsc` oder seine Kinder brachen bereits vor `0.33 s` mit hartem Fehler ab und scrollten heraus). `af20000.rsc` (`disp_rsc` in `t13_mainline_merged.dts`) scheiterte mit `-22` (`-EINVAL`).
  - **Build & Flash `test17-fbconsole-hold` (`2026-12-08T14:14:26Z` / `15:14:26 CET`, Log [`out/dist/flash-test-cont30.log`](../out/dist/flash-test-cont30.log)):**
    - `CONFIG_DYNAMIC_DEBUG=y` + `CONFIG_QCOM_SM8450_FBCONSOLE=y`: `out/dist/Image` (`21,213,192` B, nur `+452` KB gegenüber `20,760,584` B, `sha256: 2f7221546d3ce0b9eebbf891b22619d1a70ea34c62f7dbcd4d3a41624c6dcfe2`).
    - `out/dist/test17/initramfs-test17.cpio.lz4` (`sha256: 0626cd6fe09947f41b5f8ae4372ed57b1c233455bba126a46068338829e50f27`, Legacy-LZ4 `02214c18`): wartet nach `gadget-setup.sh` (`5 s`) weitere `12 s` (hinter `deferred_probe_timeout=10`) und schreibt `dmesg | grep -iE "cmd[-_ ]db|rpmh|17a00000|af20000|100000|88e3000|a600000|regulat|xo_board|dwc3|usb-ml|phy-ml|error|failed|defer" | grep -v "calling " | grep -v "returned 0"` erneut auf `/dev/kmsg`, sodass frühe `0..17 s`-Fehler nicht durch `initcall_debug`-Zeilen verdrängt werden.
    - `out/dist/test17/boot-test17-fbconsole-hold.img` (`sha256: 7b894b0cc2d059c4f428275f51ba19c26e523513c9b3b657916932ac88156f10`): Cmdline mit `initcall_debug panic=600 dyndbg="..."` (gezielt auf `rpmh*`, `cmd-db.c`, `clk-rpmh.c`, `gcc-sm8450.c`, `qcom-rpmh-regulator.c`, `phy-qcom-snps-femto-v2.c`, `drivers/usb/dwc3/*`), ohne `panic_on_no_udc=1` und ohne `oops=panic`.
    - Flash auf `Dev 080` (`slot-retry-count:a=7`): `boot_a` (`0.950 s`), `vendor_boot_a` (`cff32ee1...`, `0.710 s`), `set_active a`, `reboot` (`15:14:26 CET`). Polls 1–4 (`16.1 s .. 64.3 s`) ohne USB-Bounce (`usb=[] fb=[] adb=[]`): das Gerät hält das gefilterte Probe-Log dauerhaft für ein Foto bereit.
  - **Vorschlag für anschließende autonome Rückkehr & Panic-Readback (noch nicht geflasht):**
    - Folgebuild auf Basis derselben `gt2pro_fbconsole`-Konfiguration mit `panic=600 oops=panic panic_on_no_udc=1`: nach `UDC_TIMEOUT_S=5` (bzw. `sleep 12` nach `deferred_probe_timeout` + `echo c > /proc/sysrq-trigger`) druckt `"gt2fb"` den Panic-Backtrace (`oops_in_progress`-sicher), `nvmem-reboot-mode` setzt `0x02` (`mode-bootloader`), und `panic=600` (oder kürzer z. B. `panic=60`) hält den Panic-Text lesbar auf dem Panel, bevor der Kernel autonom in Fastboot zurückkehrt. (Hinweis: Ohne `panic_on_no_udc=1` bleibt `/init` in `test17` mangels ausgelöstem Panic im Schlaf-Loop; `panic=600` greift erst bei einem tatsächlichen `panic()`.)

## 35. `test18-fbconsole-autorecover` — Korrigierter `panic=600`-Hold nach `sysrq c` + autonome Fastboot-Rückkehr (`626` s, cont31, 2026-12-08)

- **Fehleranalyse (`test17-fbconsole-hold` → Handgriff `16:24`, `Dev 081`, Fehler-Ledger `E10`):** `panic=<N>` ist ausschließlich ein Post-Panic-Timeout vor `emergency_restart()`, kein Laufzeit-Timer. Weil `test17` weder `panic_on_no_udc=1` noch `oops=panic` trug, erreichte `/init` nie `panic()`, sondern verblieb im Endlos-`sleep 60` (`Dev 081` erst durch manuellen Handgriff).
- **Build (`test18-fbconsole-autorecover`):**
  - Gleiches `Image` (`sha256: 2f7221546d3ce0b9eebbf891b22619d1a70ea34c62f7dbcd4d3a41624c6dcfe2`, `CONFIG_DYNAMIC_DEBUG=y`, `CONFIG_QCOM_SM8450_FBCONSOLE=y`, `oops_in_progress`-sicheres `gt2pro_fbcon_write()` mit `raw_spin_trylock_irqsave`).
  - `out/dist/test18/initramfs-test18.cpio.lz4` (`sha256: add062b8df3a1e5ebde11b7e424787a60d55c420ee9b6a15e1bf8bfd8f50ded7`, Legacy-LZ4 `02214c18`): wartet `5 s` in `gadget-setup.sh` auf `/sys/class/udc`, schläft `12 s` (über `deferred_probe_timeout=10` hinaus), schreibt `=== TEST18 PROBE SUMMARY (0..17s) ===` + gefiltertes `dmesg` auf `/dev/kmsg`, und löst danach bei leerem `/sys/class/udc` + `panic_on_no_udc=1` per `echo c > /proc/sysrq-trigger` gezielt `panic()` aus.
  - `out/dist/test18/boot-test18-fbconsole-autorecover.img` (`sha256: 4b6fc7b739d703ca44a2f982da52a596549103cbf37a831f8a66f37397c237a6`): Cmdline mit `initcall_debug panic_on_no_udc=1 oops=panic panic=600` + gezieltem `dyndbg`-Filter auf `rpmh*`/`cmd-db.c`/`clk-rpmh.c`/`gcc-sm8450.c`/`qcom-rpmh-regulator.c`/`phy-qcom-snps-femto-v2.c`/`drivers/usb/dwc3/*`.
- **16-min-Hardwaremessung (`RE547F` / `b45e5986`, Slot `_a`, `2026-12-08T15:27:38Z` / `16:27:38 CET`, Log [`out/dist/flash-test-cont31.log`](../out/dist/flash-test-cont31.log)):**
  - Vor Flash `Dev 081`, `slot-retry-count:a=7`; `boot_a` (`0.949 s`), `vendor_boot_a` = `out/dist/test13/vendor_boot-t13_mainline.img` (`cff32ee1...`, `0.702 s`), `set_active a`, `reboot` (`16:27:38 CET` `USB disconnect, device number 81`).
  - **Polls 1–38 (`16.1 s .. 610.5 s`):** `usb=[] fb=[] adb=[]` — der `600-s`-Panic-Hold nach `~17 s` Initramfs (`5 s + 12 s`) hielt exakt durch.
  - **`journalctl -k`:** **`16:38:04–05 CET` (`+626 s` = `10 min 26 s` nach `reboot`, Poll 39 `626.6 s`)**: `18d1:d00d` (`Dev 082`, `b45e5986`) **autonom zurück im Fastboot** (`~9 s` ABL + `17 s` Kernel/Init + `600 s` `panic=600` = `626 s`), Polls 39–60 (`626.6 s .. 963.9 s`) durchgehend stabil im Fastboot, `gadget_seen=0`, Post-Measurement `slot-retry-count:a: 7`, `current-slot:a`, `is-userspace:no`.
- **Offener Prüfpunkt & Folgevorschlag:**
  - Ob der Owner während `16:28..16:38 CET` sowohl `=== TEST18 PROBE SUMMARY ===` (`17a00000.rsc`/`cmd-db`-Ursache) als auch den `sysrq c`-Panic-Backtrace auf `"gt2fb"` fotografiert hat, steht für die nächste Auswertung noch aus.
  - Sobald das Backtrace-Foto bestätigt ist: Folgelauf (noch nicht geflasht) mit identischem Kernel/`initramfs-test18.cpio.lz4` und verkürztem **`panic=60 oops=panic panic_on_no_udc=1`** (~`85 s` Gesamtzyklus statt `626 s`) für zügigere Debug-Iterationen.
- **Addendum cont31a — Owner-Foto `16:31:58` (`input-da546fd4-f843-4f1d-aba0-2a8823b24398.jpg`, Konsole `0xb8000000`):**
  - **Transkription des Panic-Backtraces (obere 2/3 weiß auf schwarz, unteres Drittel Rot/Schachbrett/Grün aktiv):**
    ```text
    [   17.386713] initramfs: panic_on_no_udc=1 set; triggering sysrq c
    [   17.396118] sysrq: trigger a crash
    [   17.396125] Kernel panic - not syncing: sysrq triggered crash
    [   17.396169] CPU: 0 PID: 1 Comm: init tainted: [S]CPU_OUT_OF_SPEC, [U]=WARN
    [   17.396202] Hardware name: Qualcomm Technologies, Inc. Unicorn MTP (DT)
    [   17.3968xx] Call trace:
      show_stack+0x14/0x7c (C)
      dump_stack+0x2c/0x38
      dump_stack_lvl+0x30/0x64
      panic+0x354/0x390
      ksysrq+0x120/0x138
      proc_syscall_write+0x10/0xf0
      vfs_write+0x150/0x43c
      __arm64_sys_write+0x18/0x20
    [   17.397627] CPU Features: 0x1,00000200,00780020,38100aa2,00000000
    [   17.397958] Memory Limit: none
    [   17.397994] Rebooting in 600 seconds...
    ```
  - **Damit vollständig belegt:**
    1. `gt2pro_fbconsole` überlebt den `panic()` (`oops_in_progress`-Guard wirkt): der vollständige Call Trace steht lesbar auf dem Panel bei gleichzeitiger Farbmuster-Ausgabe im unteren Drittel.
    2. `panic_on_no_udc=1` + `echo c > /proc/sysrq-trigger` löst exakt nach dem `5 + 12` s Initramfs-Zyklus bei `17,4` s Kernelzeit den Crash aus.
    3. `panic=600` hält den Panic-Trace `600` s auf dem Display (`16:31:58` fotografiert), gefolgt vom gemessenen autonomen Fastboot-Return bei **`16:38:04–05 CET` (`626 s` Gesamtzeit, `Dev 082`, `slot-retry-count:a: 7`)**.
    4. Der vollständige Readback- und Autonomie-Kreis (Bootlog + Panic-Backtrace auf dem Panel + autonomes Fastboot-Recovery ohne USB/ADB/UART) ist etabliert; für schnellere Zyklen bleibt als Folgevorschlag (noch nicht geflasht) die Verkürzung auf `panic=60` (`~85 s` Zyklus).

- **Addendum zu Sec 34/35 — Owner-Foto `16:24` zu `test17-fbconsole-hold` (`input-7194bfd0-cdd0-42ac-ba5f-aee45cf0e8dc.jpg`):**
  - Das sichtbare Textfenster beginnt erst bei `t ~ 0.34 s` (`calling ip_auto_config...` / `[    0.344981] Freeing unused kernel memory: 896K`); ein Fehler **vor** `0.33 s` (`apps_rsc`) ist daher in diesem Foto **nicht** sichtbar (und `/init` trat zuvor in die Endlosschleife `/bin/sh </dev/tty0` ein, sodass der geplante `=== TEST17 PROBE SUMMARY ===`-Hook vor `# Never exit PID 1` nicht ausgeführt wurde).
  - **Wörtliche Schlüsselzeilen aus `input-7194bfd0-cdd0-42ac-ba5f-aee45cf0e8dc.jpg`:**
    ```text
    [    0.343685] calling  ip_auto_config+0x0/0x3c0 @ 1
    [    0.344631] clk: Not disabling unused clocks
    [    0.344702] pd: genpd: Not disabling unused power domains
    [    0.344981] Freeing unused kernel memory: 896K
    [    0.345500] Run /init as init process
    [    0.352647] initramfs: mounted /proc /sys /dev /dev/pts
    [    0.353112] initramfs: /sys/fs/pstore empty
    [    5.375004] initramfs: gadget-setup failed (no UDC or configfs error)
    [   10.397005] initramfs: /dev/ttyGS0 unavailable; falling back to /dev/tty0 shell
    [   10.478742] rpmh af20000.rsc: probe with driver rpmh failed with error -22
    [   10.479016] probe of 100000.clock-controller with driver gcc-sm8450 returned -517 after 5 usecs
    [   10.479535] probe of 88e3000.phy-ml with driver qcom-snps-hs-7nm-phy returned -517 after 3 usecs
    [   10.479656] probe of b8000000.framebuffer with driver simple-framebuffer returned -517 after 0 usecs
    [   10.479743] probe of a600000.usb-ml with driver dwc3-qcom returned -517 after 2 usecs
    [   10.481023] platform 100000.clock-controller: deferred probe pending: platform: wait for supplier /soc/rsc@17a00000/qcom,rpmhclk
    [   10.481066] platform 88e3000.phy-ml: deferred probe pending: platform: wait for supplier /soc/rsc@17a00000/regulators-0/ldo2
    [   10.481109] platform 9c0000.geniqup-ml: deferred probe pending: platform: supplier 100000.clock-controller not ready
    [   10.481147] platform b8000000.framebuffer: deferred probe pending: platform: supplier 100000.clock-controller not ready
    [   10.481608] platform a600000.usb-ml: deferred probe pending: platform: supplier 88e3000.phy-ml not ready
    ```

## 36. `test19` — Root Cause `qcom,tcs-config` (10 → 8 Zellen) behoben: USB Gadget `1d6b:0104` in `7 s` aktiv (cont32, 2026-12-08)

- **Root Cause des `apps_rsc`-Ausfalls vor `0.33 s` (`drivers/soc/qcom/rpmh-rsc.c` L1007–1009):**
  - `rpmh_probe_tcs_config()` erzwingt `n == 2 * TCS_TYPE_NR` (`TCS_TYPE_NR = 4`, also exakt **8** `u32`-Elemente für `SLEEP_TCS=0`, `WAKE_TCS=1`, `ACTIVE_TCS=2`, `CONTROL_TCS=3`), während die aus dem Stock-DT übernommene Downstream-Eigenschaft `qcom,tcs-config` auf `rsc@17a00000` (`<0x02 0x03 0x00 0x02 0x01 0x02 0x03 0x00 0x04 0x01>`) und `rsc@af20000` (`<... 0x04 0x00>`) **10** Elemente (5 Paare inkl. `<0x04 ...>`) enthielt. Dadurch brach `rpmh_rsc_probe()` sofort mit `-EINVAL` (`-22`) ab, bevor `devm_of_platform_populate()` `qcom,rpmhclk`, `regulators-0`, `regulators-1` oder `bcm_voter` anlegen konnte.
- **Fix (`t19_mainline.dts` / `out/dist/test19/vendor_boot-t19_mainline.img`):**
  - `qcom,tcs-config` auf `/soc/rsc@17a00000` (`2 3 0 2 1 2 3 0`, exakt wie [`arch/arm64/boot/dts/qcom/sm8450.dtsi`](../arch/arm64/boot/dts/qcom/sm8450.dtsi#L5176)) und `/soc/rsc@af20000` (`2 0 0 1 1 1 3 0`) auf 8 Zellen gekürzt; verwaistes `power-domains`/`power-domain-names` auf `/cpus/cpu@600` entfernt. `fdtoverlay rc=0`, 4 FDTs intakt (`t19_mainline.dtb` `sha256: 93e61cd0ede074917798baf06b03c30f445cc795a23fe8905c71a9cc7168a738`, `vendor_boot-t19_mainline.img` `sha256: 79fa64094853da8dce2022ca5ac2e75f1ded0f583573fc4558160980b9603966`).
  - `out/dist/test19/initramfs-test19.cpio.lz4` (`sha256: d572436d27704e4acb4841b4044fa7e49b4bdbe1c6ed73adc37c87fc61d8188d`, Legacy-LZ4 `02214c18`) ergänzt auf beiden Pfaden von `gadget-setup.sh` den Block `=== EARLY 0..1.0s LOG ===` auf `/dev/kmsg`; gepackt mit `Image` (`2f722154...`) + `panic=60 oops=panic panic_on_no_udc=1` nach `out/dist/test19/boot-test19-udc.img` (`sha256: a3c8fb630d6623dae7905ecbd865c117a30a501ac51b9a8697c1e4eee5646bd0`).
- **Messung auf `RE547F` / `b45e5986` (`slot_a`, `2026-12-08T16:11:07Z` / `17:11:07 CET`, Log [`out/dist/flash-test-cont32.log`](../out/dist/flash-test-cont32.log)):**
  - Vor Flash `Dev 082`, `slot-retry-count:a=7`; `boot_a` (`0.996 s`), `vendor_boot_a` (`0.793 s`), `set_active a`, `reboot`.
  - **`journalctl -k`:** `17:11:07` `USB disconnect` (`Dev 82`) → **`17:11:14` (`+7 s`!)**: **`1d6b:0104` (`Bus 001 Device 083`, `Product: realme GT 2 Pro (SM8450)`, `Manufacturer: Omnipha`, `SerialNumber: 3026082182`)**, **`rndis_host` (`enx020000845002`, `02:00:00:84:50:02`)** und **`cdc_acm` (`/dev/ttyACM0`)** aktiv!
  - Polls 1–10 (`16.1 s .. 205.9 s`): durchgehend `1d6b:0104` (`gadget_seen=1`), kein Reset.
  - **Offene Host-Rechte zum Readback (ohne Privilege-Bypass dokumentiert):** `/dev/ttyACM0` gehört `root:dialout` (`0660`, `gregor` nicht in `dialout`) und `enx020000845002` hat nur IPv6 Link-Local (Host-IP `172.16.42.2/24` benötigt Admin-Rechte/Owner-Netzwerkbefehl für `curl http://172.16.42.1:8080/live-dmesg.txt` oder `dialout` für `ttyACM0`). Gerät läuft aktiv im Linux-Initramfs (`ttyGS0`-Shell + `httpd 172.16.42.1:8080`).
- **Update cont33 — Vollständiger Live-`dmesg`-Abzug & `test20-udc-hold`-Vorbereitung (2026-12-08):**
  - **Live-Readback auf Host verifiziert (`http://172.16.42.1:8080/live-dmesg.txt` → `out/dist/test19/live-dmesg-host-readback.txt`, `125,745` B / `1,750` Zeilen):**
    - `probe of 80860000.aop_cmd_db_region with driver cmd-db returned 0` (`0.135808`)
    - `probe of e8000000.ramoops with driver ramoops returned 0` (`0.136965`, `ramoops-1` aktiv)
    - `clk-rpmh 17a00000.rsc:qcom,rpmhclk: Registered RPMh clocks` → `returned 0` (`0.175420`)
    - `probe of 17a00000.rsc with driver rpmh returned 0` (`0.177303`)
    - `probe of 100000.clock-controller with driver gcc-sm8450 returned 0` (`0.204820`)
    - `17a00000.rsc:regulators-1` (`bobc1`/`ldoc1`) `returned 0` (`0.265900`); `17a00000.rsc:regulators-0` (`smpb12`/`ldob2`/`ldob5`) `returned 0` (`0.348688`)
    - `probe of 88e3000.phy-ml with driver qcom-snps-hs-femto-v2-phy returned 0` (`0.349829`)
    - `probe of a600000.usb-ml with driver dwc3-qcom returned 0` (`0.380243`)
    - `configfs-gadget.gt2pro gadget.0` (`MAC 02:00:00:84:50:01` / `02:00:00:84:50:02`) `returned 0` (`1.405762`) + `printk: legacy console [ttyGS0] enabled` (`1.373887`).
    - **Null** `deferred probe pending`-Zeilen im gesamten `1,750`-Zeilen-Log.
  - **Analyse & Fix `af20000.rsc` (`disp_rsc`, `t20_mainline.dts`):** In `t19` hatte `af20000.rsc` bereits 8-Zellen-`qcom,tcs-config` (`2 0 0 1 1 1 3 0`), scheiterte aber wiederholt mit `-517`, weil `af20000.rsc` (downstream-only, in `sm8450.dtsi` nicht vorhanden) auf `clocks = <0x25 0x48>` (`dispcc` `0xaf00000`, deaktiviert) wartet. Da MMIO-Zugriffe auf `0xaf20000` ohne aktiven `dispcc` unsicher sind und `disp_rsc` (`0x34f`) sonst nirgends aktiv referenziert wird, erhielt `rsc@af20000` in `t20_mainline.dts` `status = "disabled";` (`out/dist/test20/t20_mainline.dtb` `sha256: ab0ca687fa8f4e0c71b5480965d1a80787b0ec20c3b0f3a72456c6c2e966b283`, `fdtoverlay rc=0`, `vendor_boot-t20_mainline.img` `sha256: ed75679492b283f0f0e83e63e1531c71c032442dc77f0173898a2435fd408be1`).
  - **Dauerhafter HTTP-Abzug (`build-gt2pro.sh`):** `/init` aktualisiert `/run/pstore/live-dmesg.txt` jetzt alle `5 s` atomar (`dmesg > .live-dmesg.tmp && mv`). `./build-gt2pro.sh --skip-kernel` → `OVERALL_VERIFICATION: PASS`, `SHA256SUMS` 11/11 OK (`out/dist/initramfs.cpio.lz4` `bf1b946de857dded222fc62ac95cd794497689ccf559d545461de24a3768d043`).
  - **Bereites `test20-udc-hold` (`out/dist/test20/boot-test20-udc-hold.img`, `sha256: bc1a27e4335679371d0bd7dad4414e604b7021842edbae311c4e415544c09a97`):** Ohne `panic_on_no_udc` gebaut. Noch nicht geflasht: Gerät läuft aktiv auf `test19` (`1d6b:0104` `Dev 083`), `/dev/ttyACM0` gehört `root:dialout` (`0660`, ohne `dialout`/`sudo` kein Schreibzugriff für `gregor`; zudem nutzt BusyBox `reboot` kein `"bootloader"`-`RESTART2` — der sichere autonome Rückweg vom laufenden `test19` ist `echo c > /proc/sysrq-trigger` via `nvmem-reboot-mode` + `panic=60` oder Power+Vol- durch den Owner).

## 37. `test20-udc-hold` geflasht (`+6 s` UDC stabil `613 s`), Autonomie-Reboot-Helper & Debian-Userspace-Plan (cont34, 2026-12-08)

- **Teil 1 — Flash & 613-s-Messung `test20-udc-hold` (`RE547F` / `b45e5986`, Slot `_a`, `2026-12-08T16:41:49Z` / `17:41:49 CET`, Log [`out/dist/flash-test-cont34.log`](../out/dist/flash-test-cont34.log)):**
  - Vor Flash: `slot-retry-count:a=7` (`< 8`); `boot_a = out/dist/test20/boot-test20-udc-hold.img` (`sha256: bc1a27e4335679371d0bd7dad4414e604b7021842edbae311c4e415544c09a97`, `0.939 s`), `vendor_boot_a = out/dist/test20/vendor_boot-t20_mainline.img` (`sha256: ed75679492b283f0f0e83e63e1531c71c032442dc77f0173898a2435fd408be1`, `0.706 s`), `set_active a`, `reboot`. (`slot-retry-count:a` nach Boot nicht direkt abfragbar, da das Gerät im Linux-Kernel bleibt statt in Fastboot.)
  - **`journalctl -k`:** `17:41:49` `USB disconnect` (`Dev 84`) → **`17:41:55` (`+6 s`!)**: **`1d6b:0104` (`Bus 001 Device 085`, `Product: realme GT 2 Pro (SM8450)`, `Manufacturer: Omnipha`, `SerialNumber: 3026082182`)**, `rndis_host` (`enx020000845002`, `02:00:00:84:50:02`) und `cdc_acm` (`/dev/ttyACM0`) ohne Bounce aktiv.
  - **21 Polls / `613 s` (`> 10 min`):** alle 21 Polls (`21.1 s .. 613 s`) durchgehend `Bus 001 Device 085: ID 1d6b:0104`, `gadget_seen=1`, `fb=[]`, `adb=[]` → Wiederholungserfolg des `qcom,tcs-config`-Fixes auf der Hold-Variante (kein Panic-Reset, Kernel überlebt den alten `0.33 s`-Todespunkt dauerhaft).
  - **Host-Readback-Prüfung (`curl http://172.16.42.1:8080/live-dmesg.txt`):** Ohne `sudo` scheiterten `ip addr add 172.16.42.2/24 dev enx020000845002` (`RTNETLINK answers: Operation not permitted`) und `nmcli device connect enx020000845002` (`Not authorized to control networking`), weshalb `enx020000845002` auf `disconnected` (nur `fe80::` Link-Local) blieb und `curl` in `curl: (28) Connection timed out after 3003 milliseconds` lief; zusätzlich blockierte eine um `17:40` entstandene 9-B-Datei (`-rw-r--r-- root:root`) `/dev/ttyACM0` (`/sys/class/tty/ttyACM0` `166:0` am Kernel sauber gebunden). Daher noch kein `live-dmesg-cont34-host-readback.txt` und keine 10-s-Vergleichsmessung der 5-s-Refresh-Schleife auf `test20`.
- **Teil 2 — Autonomer Bootloader-Reboot-Helper & Host-Zugriff ohne `sudo`:**
  - [`drivers/tty/sysrq.c`](../drivers/tty/sysrq.c#L163-L168) / [`kernel/reboot.c`](../kernel/reboot.c#L94-L116): Reines SysRq `b` ruft `emergency_restart()` auf und umgeht sowohl `reboot_notifier_list` als auch `panic_notifier_list`, während SysRq `c` via `panic()` [`nvmem_reboot_mode_panic()`](../drivers/power/reset/nvmem-reboot-mode.c) auslöst (`QCOM_REBOOT_REASON_BOOTLOADER = 0x02`).
  - [`build-gt2pro.sh`](../build-gt2pro.sh) installiert jetzt `/sbin/reboot-bootloader [panic_delay_s]` (`echo ${delay} > /proc/sys/kernel/panic`, `echo 1 > /proc/sys/kernel/sysrq`, `echo c > /proc/sysrq-trigger`) und unterstützt im `/init` den Cmdline-Parameter `reboot_bootloader_after=<seconds>`. Bauprüfung `--skip-kernel` nach Temp-Dist-Dir bestanden (`OVERALL_VERIFICATION: PASS`, `cpio -t` weist `init`, `sbin/gadget-setup.sh`, `sbin/reboot-bootloader` aus; noch nicht geflasht).
  - Neue [`Documentation/realme-gt2pro/99-gt2pro-gadget.rules`](../Documentation/realme-gt2pro/99-gt2pro-gadget.rules) (`1d6b:0104`, `GROUP="plugdev"`, `MODE="0660"`, `TAG+="uaccess"`, `SYMLINK+="ttyGT2PRO"`) sowie Abschnitt `3.4`/`3.5` in [`Documentation/realme-gt2pro/USB-GADGET.md`](../Documentation/realme-gt2pro/USB-GADGET.md) dokumentieren Host-`dialout`/`udev`-Freigabe, Stale-`/dev/ttyACM0`-Bereinigung und persistentes `nmcli`-Profil (`172.16.42.2/24` auf `enx020000845002`).
- **Teil 3 — Debian `arm64` Userspace & Ökosystem-Check ([`docs/debian-rootfs.md`](debian-rootfs.md)):**
  - Host `vmware007`: `e2fsprogs` (`1.47.2-3ubuntu4`, `mke2fs -d`), `qemu-user` (`1:10.2.1+ds-1ubuntu3.3`), `qemu-user-binfmt` (`binfmt_misc/qemu-aarch64`) vorhanden; **`mmdebstrap`, `debootstrap`, `uidmap` fehlen** und `/proc/sys/kernel/apparmor_restrict_unprivileged_userns = 1` blockiert `unshare -Ur id` (`Vorgang nicht zulässig`), weshalb in `cont34` kein `.ext4`-Rootfs gebaut wurde (Befehle + Zielpaketliste `ca-certificates`, `openssh-server`, `systemd-networkd`/`systemd-sysv`, `python3`, `sudo` dokumentiert).
  - Boot-Pfad-Plan (kein Flash): (A) `ext4` auf verifizierter beschreibbarer UFS-Partition mit `rootwait` (aktuell sind `&ufs_mem_hc`/`&ufs_mem_phy` in `sm8450-realme-gt2pro.dts` noch deaktivierte Stubs, `/proc/partitions` auf Hardware ungemessen); (B) `.tar.xz`/`.ext4` über aktives `usb0` (`172.16.42.1/24`) in RAM-`tmpfs` bzw. `CONFIG_BLK_DEV_LOOP=y` + `switch_root` ohne UFS-Risiko.
  - Paketierungs-Check (`ports`, `images`, `builder`, `deck`, `keel`, `rudder`, `recipes`) inkl. Follow-up-Issue-Vorschlag in [`docs/debian-rootfs.md`](debian-rootfs.md) abgelegt.

## 38. `cont35` — Debian `trixie` `arm64` PID 1 Boot (`+79.7 s` via `usb0` RAM-Loop) & WLAN-Inventur (2026-12-08)

- **Setup & Flash (`RE547F` / `b45e5986`, `slot_a`, `2026-12-08T17:06:56Z` / `18:06:56 CET`, Log [`out/dist/flash-test-cont35.log`](../out/dist/flash-test-cont35.log)):**
  - Owner-Artefakt [`out/dist/debian-rootfs-arm64.img`](debian-rootfs.md#L120) (`1,677,721,600` B ext4, `sha256: db1a6a7eb07a0429db877ab0f4cbdb636f9a28f4396f20431346e9685195572c`).
  - [`build-gt2pro.sh`](../build-gt2pro.sh) erweitert um `debian_url=`-Bootpfad (`wget`, `mount`/`losetup`, `switch_root`, `chroot`-Fallback, `mount --move /run /proc /sys /dev`) und ohne Kernel-Rebuild (`--skip-kernel`, identisches `test20` `Image` `2f722154...`) gepackt nach `out/dist/debian-boot/boot.img` (`sha256: 6e4bf3becaadd43dd31e8a042f6ccab72435dfb8949183889cbe47e80a95d6ef`), geflasht mit `vendor_boot-t20_mainline.img` (`ed756794...`, `slot-retry-count:a=7`, `slot-unbootable:a=no`).
  - Persistentes Host-`nmcli`-Profil `gt2pro-usb` (`172.16.42.2/24` auf `enx020000845002`) + `python3 -m http.server 8081 --bind 172.16.42.2`.
- **Ergebnis (Debian PID 1 live):**
  - `T+7 s`: `enx020000845002` oben, Phone lädt `GET /debian-rootfs-arm64.img` (`200`).
  - **`[   79.635934]` .. `[   79.709834]`:** `/debian.img` (`1677721600` B) auf `loop0` als `ext4` gemountet → `switch_root /mnt /init` → **`DEBIAN-ROOTFS-PID1-START`**.
  - Über `/dev/ttyACM0` (`plugdev`) und `curl http://172.16.42.1:8080/live-dmesg.txt` (`132,923` B) bestätigt: `/proc/1/exe -> /usr/bin/dash`, **`Debian GNU/Linux 13 (trixie)`** (`DEBIAN_VERSION_FULL=13.8`), `/dev/loop0 1.6G (29% used)`, `9318 MiB` RAM frei, `usb0` (`172.16.42.1/24`) aktiv.
- **Task 2 — WLAN-Inventur (nur Read-Only):** Kein `wlan0` (`ip link`: nur `lo`, `usb0`), keine `ath11k`-Meldungen in `dmesg` (`1c00000.qcom,pcie`/`1c08000.qcom,pcie` `sync_state() pending`), `/sys/firmware` nur `devicetree` + `fdt`, `/lib/modules` fehlt, `/lib/firmware` ohne `ath11k`-Blobs, im Kernel `# CONFIG_PCI is not set` & `# CONFIG_CFG80211 is not set`, im DTS nur `wlan: stub-wlan { };`.
- **Update `cont36` — Panel-Analyse, DT-Geometrie-Fix in `gt2pro_fbconsole`/`gt2pro_fbpattern` & Debian-`kmsg`-Ausgabe (2026-12-08):**
  - **Foto-Befund `input-20c86cf7-5423-46f7-8b4a-d668be758ebd.jpg` (`18:14`):** Alle `64×64`-Schachbrettfelder sitzen rechtwinklig über die volle Breite (`16,875` Felder × `64 px = 1080 px`), rote/grüne/Schachbrett-Balken belegen exakt `y=1600..2411` (`1080×2412`, `stride=4320`). Grund der Unleserlichkeit im Textteil: (1) fehlender Zeilenabstand (`GLYPH_H=16` berührte Folgezeile ohne Abstand) + `initcall_debug`/`dyndbg`-Flut (`26× sync_state() pending` / `Skipping flush`), (2) `boot.img` leitete Debian-`/init` auf `/dev/tty0` (`dummycon` nach `simple-framebuffer` `-110`), wodurch nur `DEBIAN-ROOTFS-PID1-START` (`/dev/kmsg`) auf dem Panel erschien. Zudem meldet `/proc/cmdline` ein Samsung-`1440_3216`-Panel im `1080×2412`-ABL-`cont_splash`-Modus.
  - **Kernel-/Initramfs-Fix ([`gt2pro_fb_dt.h`](../drivers/soc/qcom/gt2pro_fb_dt.h), [`gt2pro_fbconsole.c`](../drivers/soc/qcom/gt2pro_fbconsole.c), [`gt2pro_fbpattern.c`](../drivers/soc/qcom/gt2pro_fbpattern.c), [`build-gt2pro.sh`](../build-gt2pro.sh)):**
    - `gt2pro_fb_read_geom()` liest `/chosen/framebuffer@b8000000` (`reg`, `width`, `height`, `stride`, `format`, Fallback `1080×2412` `stride=4320`), rechnet überall mit `row_pixels = stride / 4` (`fb_cols = (row_pixels - 4) / 16`), setzt `FB_LINE_H = 20` (`4 px` Zeilenzwischenraum, `105` Zeilen), räumt den oberen Bereich sauber frei und beschränkt die Testbalken auf die unteren `300 px` (`y=2112..2411`).
    - Debian-`/init` erhält `printk.devkmsg=on` + `>/mnt/dev/kmsg 2>&1`, sodass `DEBIAN-ROOTFS-PID1-START`, `hostname`, `/etc/os-release`, `usb0` und `loop0` direkt auf Panel + `dmesg` erscheinen; 5-s-`live-dmesg`-Loop setzt `PATH="/usr/bin:/bin:/usr/sbin:/sbin"`.
  - **Messung (`Dev 088` → `Dev 089`, `2026-12-08T17:25:55Z` / `18:25:55 CET`, [`out/dist/flash-test-cont36.log`](../out/dist/flash-test-cont36.log)):**
    - Nur `boot_a` geflasht (`out/dist/debian-boot/boot.img` `sha256: 2a99f912398ad1d3e4e41536ea267709cee465014f204592bdc4d78e2cbe20a2`, `vendor_boot_a` unverändert `test20`, Pre-Flash `slot-retry-count:a=7`, `slot-unbootable:a=no`).
    - `T+7 s`: `1d6b:0104` / `enx020000845002`; `T+80.2 s`: `/debian.img` (`1677721600` B) gemountet (`loop0`) → `switch_root /mnt /init` → **`[   80.279481] DEBIAN-ROOTFS-PID1-START`** bis `[   80.317487] === shell ready ===` vollständig im `dmesg` ([`out/dist/debian-boot/live-dmesg-cont36-final.txt`](../out/dist/debian-boot/live-dmesg-cont36-final.txt), `132,730` B / `1,870` Zeilen).
    - **Laufzeitprüfung in Debian (`/dev/ttyACM0`):** `/sys/firmware/devicetree/base/chosen/framebuffer@b8000000/*` = `1080×2412`, `stride=4320`, `format=a8r8g8b8`, `reg=0xb8000000` (`0x2b00000` B); `/proc/consoles` listet `gt2fb-1 -W- (E p a)`. Die `early_initcall`-Zeile `gt2fb: panel 1080x2412 stride 4320 ...` lief vor `0.162912 s` und wurde wegen `initcall_debug` im DT-`/chosen/bootargs` vor dem 128-KB-Ringpuffer-Umbruch verdrängt; neues Owner-Panelfoto steht noch aus.
- **Update `cont37` — Bestätigung Panel-Foto `19:18`, WLAN- & UI-Planung ohne Flash (2026-12-08):**
  - **Owner-Bestätigung (`19:18` Foto & Entscheidung `18:19`):** `gt2fb` liefert saubere einspaltige Konsolenausgabe (`DEBIAN-ROOTFS-PID1-START`, `/etc/os-release`, `/proc/partitions`, `=== shell ready ===`); die frühere Verzerrung lag am vorangegangenen ABL-Splash bzw. der alten Treiber-Zeilengeometrie vor der sauberen Treiber-Re-Initialisierung. Laufzeit-DT-Geometrie bestätigt als **`1080×2412`, `stride=4320`, `format=a8r8g8b8` @ `0xb8000000`** (`gt2fb-1` in `/proc/consoles`). Konsole wird nicht weiter iteriert (`Dev 090`, Fastboot `slot-retry-count:a=7`, kein Flash in `cont37`).
  - **Neue Architektur-Pläne:**
    - [`docs/wlan-plan.md`](wlan-plan.md): Vollständige `[present]`/`[missing]`-Inventur für `WCN6855` / `QCA6490` (`pci17cb,1103` auf `pcie0` `1c00000` mit `CONFIG_ATH11K_PCI`, nicht `SNOC`; `amss.bin`/`m3.bin`/`board-2.bin`/`regdb.bin` unter `ath11k/WCN6855/hw2.0` bzw. `hw2.1`; OTA-/Stock-Quellen & „First WLAN boot“-Rezept).
    - [`docs/debian-ui-plan.md`](debian-ui-plan.md): Debian-`trixie`-Kompatibilitätsstack (`phosh`/`phoc`/`squeekboard`, Migrationsziel `deck`/`keel`/`rudder`), `mmdebstrap`-Paketliste, `phoc 0.59` / `wlroots 0.20`-Backends (`DRM_MSM`+`a730` vs. `headless`-Rauchtest vs. fehlendem `fbdev` / optionalem `simpledrm`), Freedreno-`a730`-Status (Mesa `25.x`) und `seatd`/XDG-Umgebung.
- **Update `cont38` — UI-Debian-Rootfs (`debian-rootfs-ui-arm64.img`) gebootet & `phoc`-Headless-Rauchtest (2026-12-08):**
  - Neues Image [`out/dist/debian-rootfs-ui-arm64.img`](debian-ui-plan.md#L97) (`2,726,297,600` B / `2.6 GB` ext4, `sha256: 75de8266d3622d65508dae142130e2c2d446699d4ae3a31c1cd3ac5a7de077d8`) per `mmdebstrap --mode=unshare --arch=arm64` + `mke2fs -t ext4 -d -` ohne Loop-Mount gebaut (altes `debian-rootfs-arm64.img` `db1a6a7e...` unverändert).
  - Mit unverändertem `cont36` `boot.img` (`2a99f912...`) + `vendor_boot` auf `b45e5986` (`Dev 090` → `Dev 091`, `T0=19:39:56Z`) via `usb0` gebootet: Download `2.6 GB` bei `129.85 s` → `switch_root` → **`[  129.932027] DEBIAN-ROOTFS-PID1-START`** (`Debian 13 trixie`, `377` Pakete inkl. `phosh 0.46.0-3+deb13u1`, `phoc 0.46.0-1`, `squeekboard 1.43.1-1`, `seatd 0.9.1-1`, `pipewire 1.4.2-1`, `wireplumber 0.5.8-2`, `polkitd 126-2`, `openssh-server`, `python3`, `libgl1-mesa-dri 25.0.7-2+deb13u1`).
  - `phoc -S` Headless-Smoke-Test (`XDG_RUNTIME_DIR=/tmp/xdg WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 WLR_RENDERER=pixman timeout 3 phoc -S`): startet `wayland-0`, fügt `HEADLESS-1` hinzu, aktiviert `shell mode` und läuft stabil bis `timeout` (`RC=124`); ohne `XDG_RUNTIME_DIR` schlägt `phoc -S` beim Öffnen des Wayland-Sockets mit Segfault fehl (Details in [`docs/debian-ui-plan.md`](debian-ui-plan.md)).
- **Update `cont39` (Issue #11) — Autonome Fastboot-Rückkehr aus laufendem Debian ohne Handgriff (`6.26 s`, 2026-12-08):**
  - **Ursachenbeleg am Gerät (`Dev 093` → `Dev 094`):** Im Stock-DT (`/soc/reboot_reason`, `compatible = "qcom,reboot-reason"`, `nvmem-cell-names = "restart_reason"` → PMK8350 `sdam@7100` `restart@48` `bits=<1 7>`) fehlen alle `mode-*`-DT-Properties (`mode-bootloader` nicht vorhanden, `/sys/class/reboot-mode/nvmem-reboot-mode/reboot_modes` liefert `-ENODATA` / `[]`). Deshalb löst selbst ein rohes `syscall(__NR_reboot=142, LINUX_REBOOT_CMD_RESTART2, "bootloader")` keinen Reboot-Reason-Write aus (`get_reboot_mode_magic() == 0`) und startet Linux erneut statt Fastboot.
  - **Fix ([`gt2pro-reboot-fastboot`](../Documentation/realme-gt2pro/gt2pro-reboot-fastboot), [`build-gt2pro.sh`](../build-gt2pro.sh), [`USB-GADGET.md`](../Documentation/realme-gt2pro/USB-GADGET.md#L166)):** `/usr/local/sbin/gt2pro-reboot-fastboot` im UI-Rootfs (`debian-rootfs-ui-arm64.img`, `sha256: cef4fc2c58d3d7f196e3598a8550af77c2aaf08ed7e5a78250dd48983ba46caf`) prüft zuerst `/sys/class/reboot-mode/nvmem-reboot-mode/reboot_modes`: ruft `RESTART2("bootloader")` nur auf, wenn `"bootloader"` registriert ist (z. B. Mainline-DT `pmk8350.dtsi`), und nutzt andernfalls direkt `panic=2` + ge-guardetes `sysrq c` (`nvmem_reboot_mode_panic()` → `0x02`) sowie ge-guardetes `sysrq b` (`0x80`/`1`) / `reboot -f`. Pre-`switch_root`-Flag `gt2pro_autoreboot=<seconds>` (Default `0` = aus) ergänzt.
  - **E2E-Messung (`b45e5986`, unverändertes `boot_a` `2a99f912...`, [`out/dist/flash-test-cont39-e2e.log`](../out/dist/flash-test-cont39-e2e.log)):** Nach Debian-UI-Boot (`130.01 s` `DEBIAN-ROOTFS-PID1-START`) `/usr/local/sbin/gt2pro-reboot-fastboot` via `/dev/ttyACM0` gestartet (`21:04:17.12Z`) → `dt_gadget_drop=2.11 s` → **`18d1:d00d` Fastboot (`Dev 099`) in `6.26 s`** (`21:04:23.38Z`) ohne Handgriff; `getvar`: `current-slot:a`, `slot-retry-count:a:7`, `slot-unbootable:a:no`, `product:taro`, `battery-voltage:8702`.

---

## 39. `cont41` (Issue #13) — 3-stufiges Display-Bisect (`dispcc` → `rpmhpd` → `mdss/dpu/dsi/s6e3hc3`) nach `cont40`-Freeze (2026-12-09)

- **Kontext (`cont40` → `cont41`):** `cont40` (`t21_mainline`, `boot.img` ohne `panic_on_no_udc=1 oops=panic`) aktivierte gleichzeitig `rpmhpd`, `apps-smmu`, 4 NOCs, `dispcc-sm8450` und `mdss`/`dpu`/`dsi`/`s6e3hc3` und fror bei `t=+6 s` nach USB-D+-Pullup ein (`usb 1-1: device descriptor read/64, error -110`, `-71`). Nach manuellem Fastboot-Recovery (`Dev 109`, Slot `_a`, `slot-retry-count:a=7`) wurden alle drei Blöcke einzeln mit Cmdline `panic_on_no_udc=1 oops=panic panic=600` auf `b45e5986` gemessen.
- **Bisect-Matrix (jeweils ausgehend von `out/dist/test20/t20_mainline.dts`):**

| Stufe | Kernel / `vendor_boot` (`fdtoverlay rc=0`) | Aktive neue Blöcke | USB / Laufzeit / Rückkehr | Erstprobe & Endstatus je Block | Konsole / `/dev/dri` | `devices_deferred` (`t >= 30 s`) |
|---|---|---|---|---|---|---|
| **Image A** | `boot-ab.img` (`2f722154...`, `c9c5a03d...`) + `vendor_boot-a-dispcc.img` (`b7d1b7f9...`) | **`dispcc-sm8450`** (`af00000`, 16 Clocks, ohne `power-domains`) + `framebuffer0`-Clocks/`MDSS_GDSC` | `1d6b:0104` + `/dev/ttyACM0` bei `7.1 s`; **stabil `610 s` (10+ min)** → autonom `18d1:d00d` (`slot-retry-count:a=7`) | `af00000.clock-controller` (`disp_cc-sm8450`): **`0`** (`0.299776 s`); `b8000000.framebuffer` (`simpledrm`): **`0`** (`0.335560 s`); `b8000000` & `af00000` aus `gcc sync_state()`-Pending entfernt (andere Stock-Stubs bleiben pending) | `gt2fb-1` + `tty0` (`simpledrmdrmfb` `fb0`, `/dev/dri/card0`) | 3 PMIC `temp-alarm` (`vadc@3100`), 0 Display-/Clock-Nodes |
| **Image B** | `boot-ab.img` + `vendor_boot-b-rpmhpd.img` (`07b17ad1...`) | **A + `rpmhpd`** (`17a00000.rsc:power-controller`, `opp3/4/6/8/10`, `dispcc` `MMCX`) | `1d6b:0104` + `/dev/ttyACM0` bei `9.2 s`; **stabil `90 s`** → autonom `18d1:d00d` (`slot-retry-count:a=7`) | `power-controller` (`qcom-rpmhpd`): **`0`** (`0.212475 s`); `mdss_gdsc`: **`0`**; `disp_cc-sm8450`: **`0`** (`0.305108 s`); `simpledrm`: **`0`** (`0.340981 s`) | `gt2fb-1` + `tty0` (`simpledrmdrmfb`, `135x150` fbcon, `/dev/dri/card0`) | 3 PMIC `temp-alarm` (`vadc@3100`) |
| **Image C** | `boot-c.img` (`155f1cf46` + `FBCONSOLE=y`, `9abff52e...`) + `vendor_boot-c-panel.img` (`afb78aa5...`) | **B + `mdss`/`dpu`/`dsi0`/`dsi0_phy`/`s6e3hc3`** + Regulatoren/`tlmm` (ohne `apps-smmu`, ohne NOCs) | `1d6b:0104` + `/dev/ttyACM0` bei `6.1 s`; **stabil `60 s` (kein Freeze!)** → autonom `18d1:d00d` (`slot-retry-count:a=7`) | `f100000.pinctrl`: `-517` → **`0`** (`0.690605 s`); `regulators-2` (`pm8350b_l1`): **`0`**; `msm-mdss`: **`0`** (`0.349377 s`); `msm_dpu`: `-517` → **`0`** (`0.696879 s`); `msm_dsi_phy`: `-517` → **`0`** (`0.708415 s`); `msm_dsi`: `-517` → **`0`** (`0.756767 s`); `display-panel-avdd-regulator` (`gpio64`): **`-517`** (`can't get GPIO`); `ae94000.dsi.0` (`panel-samsung-s6e3hc3`): **`-517`** (`supplier display-panel-avdd-regulator not ready`) | `gt2fb-1` + `tty0` (`simpledrmdrmfb`, `/dev/dri/card0` aktiv; `msm`-KMS nicht gebunden) | 3 PMIC `temp-alarm` + `display-panel-avdd-regulator` (`can't get GPIO`) + `ae94000.dsi.0` (`supplier display-panel-avdd-regulator not ready`) |

- **Ergebnis & nächster Schritt:**
  1. `dispcc-sm8450`, `qcom-rpmhpd`, `msm-mdss`, `msm_dpu`, `msm_dsi_phy`, `msm_dsi` und `panel-samsung-s6e3hc3` sind durch A/B/C als **freeze-frei** belegt. Der `cont40`-Freeze (`t=+6 s`) wird eindeutig auf **`apps-smmu@15000000`** und/oder die **4 NOC-Interconnects (`mc_virt`, `config_noc`, `mmss_noc`, `gem_noc`)** eingegrenzt.
  2. Für das finale `DRM_MSM`-Bind sind in der Folge-Iteration zwei Punkte getrennt zu lösen: (a) `display-panel-avdd-regulator` (`gpio64`) `-517`-GPIO-Lookup klären, damit `panel-samsung-s6e3hc3` `mipi_dsi_attach()` ausführt; (b) NOCs (`mc_virt`/`config_noc`/`mmss_noc`/`gem_noc`) und `apps-smmu@15000000` (erforderlich für `msm_kms_init_vm()`, sonst `-ENODEV`) einzeln auf den Freeze-Auslöser bisizieren.
  3. **Panel-Konsole (`Task 2`):** In A/B/C band durch aktives `dispcc` auch `simpledrm` (`fb0: simpledrmdrmfb` + `Console: switching to colour frame buffer device 135x150`) auf `0xb8000000` zusätzlich zu `gt2fb-1`; bei sichtbarer Abweichung am Panel empfiehlt sich ein Owner-Foto.

## 40. `cont42` (Issue #13) — `GPIO_SHARED_PROXY=y` für `gpio64`/`gpio3` & Image D (`apps-smmu`) isoliert `cont40`-USB-Abbruch auf `USFCFG` ohne `usb-ml` `iommus` (2026-12-09)

- **Task 1 (`display-panel-avdd-regulator` `-517` gelöst, Proxy-Nachweis + Folgepanic):**
  - **Root Cause:** `dtbo_ferrari.dtb` fügt `/soc/display_gpio_regulator@1` (`gpio = <0x9e 0x40 0x0>`) sowie Downstream-Panel-Nodes (`qcom,platform-reset-gpio = <0x9e 0x03 0x0>`) ein. Dadurch erkennt Linux 7.3 `CONFIG_GPIO_SHARED=y` (`drivers/gpio/gpiolib-shared.c`) `gpio64` (und `gpio3`) als geteilte Pins und leitet `gpiod_get_optional()` auf `gpiolib_shared.proxy.N` um. Da `CONFIG_GPIO_SHARED_PROXY=m` in `out/.config` stand (Kconfig-Default `m`, keine Module im Initramfs), verblieb `display-panel-avdd-regulator` dauerhaft auf `-517` (`can't get GPIO`).
  - **Fix & Verifikation:** `CONFIG_GPIO_SHARED_PROXY=y` in `arch/arm64/configs/omnipha_sm8450_defconfig` (`out/dist/cont42/boot.img` `a651b6e0...`). Gegen `vendor_boot-b-rpmhpd.img` bootet der Kernel bei `t=9.0 s`, alle `gpiolib_shared.proxy.*`-Instanzen proben nach `f100000.pinctrl` (`0.434816 s`) mit **`0`** (`40 s` stabil, Fastboot-Rückkehr `9.8 s`, `dmesg-b-proxy-check.txt`). Gegen `vendor_boot-c-panel.img` tritt jedoch vor USB-Init (`< 6 s`) ein Kernel-Panic auf (`panic=600` liefert nach `609 s` autonomen Fastboot-Reset `18d1:d00d`, `/sys/fs/pstore` leer), sobald `avdd` freigegeben wird und `s6e3hc3` → `devm_mipi_dsi_attach()` → `msm_drm_bind()` / `msm_mdss_enable()` / `dpu_kms_hw_init()` auf dem NOC-/SMMU-losen `t21c_panel.dts` läuft.
- **Task 2 — Image D (`t21d_smmu.dts` / `vendor_boot-d-smmu.img` `f031925f...` + `boot-c.img`):**
  - Enthält ausschließlich Stage C + `apps-smmu@15000000` (`"qcom,sm8450-smmu-500", "arm,mmu-500"`, `reg = <0x15000000 0x100000>`, Stock-`qcom,skip-init`/`qcom,handoff-smrs` erhalten) + `iommus = <0x96 0x2800 0x402>` an `display-subsystem-ml@ae00000` (`fdtoverlay rc=0`).
  - **Messung (`09:05:58 CET`):** Exakte Reproduktion des `cont40`-Verhaltens — `09:06:04` (`t=+6 s`) `new high-speed USB device number 121`, danach `device descriptor read/64, error -110` (`09:06:09`), `error -71`, `unable to enumerate USB device` (`09:06:22`), Gerät bleibt ohne USB (`18d1:d00d` und `1d6b:0104` abwesend).
  - **Befund:** `CONFIG_ARM_SMMU_DISABLE_BYPASS_BY_DEFAULT=y` (`out/.config:4612`) aktiviert `ARM_SMMU_sCR0_USFCFG` (`drivers/iommu/arm/arm-smmu/arm-smmu.c:1695`), sodass nicht in `iommus` geführte DMA-Master blockiert werden. In `t20_mainline.dts`/`t21d_smmu.dts`/`t21_mainline.dts` fehlt am aktiven `usb-ml@a600000` das Upstream-`iommus = <&apps_smmu 0x0 0x0>;` (`arch/arm64/boot/dts/qcom/sm8450.dtsi:5486`), wodurch `dwc3`-USB-DMA bei `GET_DESCRIPTOR` (`t=+6 s`) abgewiesen wird (`error -110/-71`), nachdem `gadget-setup.sh` bereits lief (`panic_on_no_udc=1` greift nicht).
- **Status & Vorbau:** `out/dist/cont42/vendor_boot-e-nocs.img` (`t21e_nocs.dts`, Stage C + 4 NOCs) ist vorbereitet; weiterer Hardware-Test (Image E, `usb-ml` `iommus` + `arm-smmu.disable_bypass=0`, Task 3 `DRM_MSM`-KMS) erfordert manuelles Tasten-Recovery in ABL-Fastboot (`18d1:d00d`).

## 41. `cont46` (Issue #13) — Post-Recovery Isolation Test (`boot-c` + `vendor_boot-g`) Proves `apps-smmu` + 4 NOCs + `usb-ml` `iommus` Healthy (10+ min) (2026-12-09)

- **Context & Test Pairing (`RE547F` / `b45e5986`, slot `_a`, pre-flash `current-slot: a`, `slot-retry-count:a: 7`):**
  - After Image G (`cont45`: `boot-g.img` + `vendor_boot-g.img`) hard-hung pre-USB without `panic=600` return and the owner recovered the unit to ABL fastboot (`18d1:d00d`), `boot_a` was paired with `out/dist/cont41/boot-c.img` (`sha256: 9abff52e13490ab18ac5376533a5c49ea0b917e7964cbe78b3fc540dd97dde17`, `GPIO_SHARED_PROXY=m`, holding off `s6e3hc3`/`msm_drm_bind`) and `vendor_boot_a` kept on `out/dist/cont45/vendor_boot-g.img` (`sha256: aa697d505bff43e408faea3f11de4d2fa61c8a6cb3eda250c60918f8a5495afe`, `t21g_combined.dts`: Stage C + 4 NOCs + `apps-smmu@15000000` + `mdss` `iommus <0x2800 0x402>` + `usb-ml` `iommus <0x0 0x0>`).
  - Note: `boot-c.img` cmdline carries `panic_on_no_udc=1 oops=panic panic=600` and does **not** pass `arm-smmu.disable_bypass=0`, so `CONFIG_ARM_SMMU_DISABLE_BYPASS_BY_DEFAULT=y` remained active.
- **Measurement ([`out/dist/cont46/flash-stageH.log`](../out/dist/cont46/flash-stageH.log), [`out/dist/cont46/dmesg-bootc-vendorg.txt`](../out/dist/cont46/dmesg-bootc-vendorg.txt), `2026-12-09T10:40:07Z`):**
  - **USB enumeration & pstore:** `1d6b:0104` (`rndis_host` + `cdc_acm` `/dev/ttyACM0`) enumerated cleanly at `t=6.2 s` (`usb 1-1: new high-speed USB device number 7`); shell responsive at `t=6.5 s`; `/sys/fs/pstore` empty (`total 0`).
  - **Driver probes (`dmesg`):**
    - `15000000.apps-smmu` (`arm-smmu`): **`0`** (`preserved 0 boot mappings`; `a600000.usb-ml` added to IOMMU group `8`, `ae00000.display-subsystem-ml` to IOMMU group `10`).
    - All 4 NOCs (`soc:interconnect@1`, `1500000.interconnect`, `1740000.interconnect`, `19100000.interconnect`, `qnoc-sm8450`): **`0`**.
    - `a600000.usb-ml` (`dwc3-qcom`): **`0`** (`0.699399 s`).
    - `msm-mdss`: **`0`**, `msm_dpu`: **`0`**, `msm_dsi`: **`0`**, `disp_cc-sm8450`: **`0`**, `qcom-rpmhpd`: **`0`**; `ae94000.dsi.0` (`panel-samsung-s6e3hc3`) remained deferred (`-517`, `supplier display-panel-avdd-regulator not ready`) because `GPIO_SHARED_PROXY=m` in `boot-c.img`, preventing `msm_drm_bind()`.
    - `/dev/dri/card0` remained on `b8000000.framebuffer` (`simpledrm`).
  - **10-minute stability & post-boot return:** USB gadget `1d6b:0104` and `/dev/ttyACM0` remained alive and responsive across all polls through `t=605.8 s` (`10:50:13Z`) with zero USB disconnects or kernel panics (`panic=600` did not trigger). Triggered `/sbin/reboot-bootloader 2` at `t=605.8 s` -> returned cleanly to ABL fastboot (`18d1:d00d`, `usb 1-1: device number 8`) at `t=612.2 s`; post-boot `current-slot: a`, `slot-retry-count:a: 7`.
- **Verdict:**
  - `apps-smmu@15000000` + 4 NOCs + `usb-ml@a600000` `iommus` (`<0x0 0x0>`) are proven healthy and stable for >10 minutes (even with `disable_bypass=1` default).
  - The `cont45` Image-G hard hang is isolated to the `msm_drm_bind()` / `dpu_kms_hw_init()` / `mdss` IOMMU-attach (`0x2800 0x402`) / `drm_client_setup()` path triggered once `GPIO_SHARED_PROXY=y` allows `s6e3hc3` to bind.

## 42. `cont47` (Issue #13) — Variant H (`vendor_boot-h.img` without `mdss` `iommus`) Still Hard Hangs Pre-USB, Ruling Out `mdss` SMMU Attach as Sole Trigger (2026-12-09)

- **Context & Single-Variable Variant H (`out/dist/cont47/`, `RE547F` / `b45e5986`, slot `_a`):**
  - Pre-flash fastboot check (`lsusb` Bus 001 Device 008 `18d1:d00d` serial `b45e5986`): `current-slot: a`, `slot-retry-count:a: 7`.
  - Built `out/dist/cont47/t21h_combined.dts` (`sha256: b8c2ef717b8df1675c3b1e4a78d9026567f1c802e29fac57a0191101ca6e7a41`) as a single-line diff from `out/dist/cont45/t21g_combined.dts`: removed **only** `iommus = <0x96 0x2800 0x402>;` on `/soc/display-subsystem-ml@ae00000`. All other nodes remained identical to Image G (4 NOCs, `apps-smmu@15000000` with stock `qcom,skip-init`/`qcom,handoff-smrs`, `usb-ml@a600000` `iommus = <0x96 0x0 0x0>`).
  - Compiled `out/dist/cont47/t21h_combined.dtb` (`sha256: a1b06ce9d399156312ec944b9589a12d9de52f6997a8e01d5592186ae435f0f4`), validated `fdtoverlay` with `/tmp/dtbo_ferrari.dtb` -> `out/dist/cont47/t21h_merged.dtb` (`rc=0`, `sha256: 989ca9eb059d262c7567a5d412c517399a3bba5d9f5234fef17c2ec1685aa530`; verified `fdtget` on `/soc/display-subsystem-ml@ae00000 iommus` -> `FDT_ERR_NOTFOUND` and `/soc/usb-ml@a600000 iommus` -> `150 0 0`), and packed `out/dist/cont47/vendor_boot-h.img` via `tools/mkvendorboot_dtb_inplace.py` (`sha256: c931b65066eecacf415b66aa569e652602643983e5c8cd77f6301a8fdc3e9b3f`, `abgleich`: `ef5f372927d712ed11e03f2868d60b22a9b0266798f1e45550c088641fd19baf`).
  - Reused `out/dist/cont45/boot-g.img` unchanged (`sha256: 9ed9d06a68258da7d78db8dc672beecf34393ac9a82242bd3a90cff93d491d36`, `GPIO_SHARED_PROXY=y`, cmdline `... panic_on_no_udc=1 oops=panic panic=600 arm-smmu.disable_bypass=0`). Root `out/dist/SHA256SUMS` remains `11/11 OK`.
- **Measurement ([`out/dist/cont47/flash-stageH-bisect.log`](../out/dist/cont47/flash-stageH-bisect.log), `sha256: 8fed62b56c9656bd220c2743a5be9bdb4cba3c99443fd455b2bb4adb3fbe660f`, `2026-12-09T11:01:38Z`):**
  - Flashed only `boot_a` (`0.999 s`) and `vendor_boot_a` (`0.715 s`), `set_active a`, `reboot` (`11:01:39Z`).
  - At `t=45.5 s` (`11:02:24Z`): **no USB gadget** (`1d6b:0104` / `/sys/class/tty/ttyACM0` absent); `journalctl -k` shows only `usb 1-1: USB disconnect, device number 8` at `12:01:39` with zero re-enumeration events.
  - Through `t=640 s` (`11:12:19Z`): **no autonomous `panic=600` fastboot return** (`18d1:d00d` absent from `lsusb`), confirming the exact same pre-USB hard hang as Image G (`cont45`). (`/sys/fs/pstore`, `dmesg`, `/dev/dri/card0`, `/proc/consoles`, and `devices_deferred` are unreachable without USB enumeration or `panic=600` return.)
- **Verdict & Analysis:**
  1. **Variant H hard hangs pre-USB (no gadget, no panic, no return):** Removing `iommus = <0x96 0x2800 0x402>` from `ae00000.display-subsystem-ml` does **not** resolve the Image-G hard hang. Thus, the `mdss` SMMU attach is **not** the sole trigger; the culprit is inside the `msm_drm_bind()` / `dpu_kms_hw_init()` / `drm_client_setup()` path and/or the remaining `boot-g` / `apps-smmu` difference.
  2. **Key anomaly vs `cont44` Image F:** In Variant H, neither `display-subsystem-ml@ae00000` nor `display-controller@ae01000` has `iommus`, so `msm_kms_init_vm()` ([`drivers/gpu/drm/msm/msm_kms.c#L193-L200`](../drivers/gpu/drm/msm/msm_kms.c#L193-L200)) still returns `-ENODEV` and hits the `_dpu_kms_hw_destroy()` double-free ([`dpu_kms.c#L1289`](../drivers/gpu/drm/msm/disp/dpu1/dpu_kms.c#L1289) / [`#L916`](../drivers/gpu/drm/msm/disp/dpu1/dpu_kms.c#L916)). Yet `Image F` (`cont44`: `boot.img` + `vendor_boot-e-nocs.img`) panicked and returned via `panic=600` at `610.1 s`, whereas `Variant H` hard-hung without returning. Two unseparated differences remain between `(cont44 Image F, cont46)` and `(cont45 Image G, cont47 Variant H)`:
     - **`arm-smmu.disable_bypass=0` (`boot-g.img` only — absent in both `cont46` `boot-c.img` and `cont44` `boot.img`):** On `qcom,sm8450-smmu-500`, `qcom_smmu_cfg_probe()` ([`arm-smmu-qcom.c#L495-L510`](../drivers/iommu/arm/arm-smmu/arm-smmu-qcom.c#L495-L510)) activates `bypass_quirk` (`bypass_cbndx = num_context_banks - 1 = 74`) when `S2CR_TYPE_BYPASS` writes are rejected by the hypervisor; with `disable_bypass=0`, `arm_smmu_device_reset()` routes all unmatched streams (`S2CR_TYPE_BYPASS`) via `S2CR_TYPE_TRANS` to `CB 74` and clears `USFCFG` ([`arm-smmu.c#L1698`](../drivers/iommu/arm/arm-smmu/arm-smmu.c#L1698)) at `t=0.317 s` (pre-USB). Because `cont46` proved `apps-smmu` + `usb-ml` `iommus` works >10 min **without** `arm-smmu.disable_bypass=0`, this flag is unnecessary and directly suspect.
     - **`msm_drm_bind()` / `dpu_kms_hw_init()` / `aperture_remove_all_conflicting_devices()` interaction with active `apps-smmu`:** `msm_drm_kms_init()` tears down `simpledrm`, `dpu_kms_hw_init()` runs `pm_runtime_resume_and_get()` -> `dpu_runtime_resume()` (`dpu_vbif_init_memtypes`), while `apps-smmu` (`preserved 0 boot mappings`) wiped bootloader `cont_splash` mappings and `dtbo_ferrari.dtb` still injects `soc:qcom,smmu_sde_unsec_cb` (`iommus = <0x96 0x2800 0x402>`, IOMMU group 10 in `cont46`).
  3. **Next single variable (requires manual owner button recovery to ABL fastboot `18d1:d00d`; stopped here without blind flashing):**
     - Pair existing `out/dist/cont42/boot.img` (`sha256: a651b6e02a4445e6f3cc7373feffc02aebae73829ecb55e06e177e57c2944bc6`, `GPIO_SHARED_PROXY=y`, **without** `arm-smmu.disable_bypass=0`) with `out/dist/cont45/vendor_boot-g.img` (single variable vs Image G: drop `arm-smmu.disable_bypass=0`). If that still hard-hangs pre-USB, test dropping `CONFIG_DRM_FBDEV_EMULATION` (to bypass `drm_client_setup()`/`fbcon`) in the subsequent cycle.

## 43. `cont48` (Issue #13) — Dropping `arm-smmu.disable_bypass=0` Eliminates the Hard Hang (`panic=600` Returns at `609 s`), Pinpointing Dual-Device IOMMU Group 10 (`smmu_sde_unsec_cb`) as Remaining Pre-USB Panic (2026-12-09)

- **Context & Single-Variable Pair (`RE547F` / `b45e5986`, slot `_a`):**
  - Pre-flash check (`lsusb` Bus 001 Device 009 `18d1:d00d` serial `b45e5986`): `pgrep -a -x fastboot` empty, `current-slot: a`, `slot-retry-count:a: 7`.
  - Flashed **only** `boot_a` + `vendor_boot_a`, isolating **one variable** vs `cont45` Image G (drop `arm-smmu.disable_bypass=0`) and **one DTB delta** vs `cont44` Image F (add `apps-smmu@15000000` + `mdss` `iommus` + `usb-ml` `iommus`):
    - `boot_a`: `out/dist/cont42/boot.img` (`sha256: a651b6e02a4445e6f3cc7373feffc02aebae73829ecb55e06e177e57c2944bc6`, `CONFIG_GPIO_SHARED_PROXY=y`, cmdline `... panic_on_no_udc=1 oops=panic panic=600`, **without** `arm-smmu.disable_bypass=0`).
    - `vendor_boot_a`: `out/dist/cont45/vendor_boot-g.img` (`sha256: aa697d505bff43e408faea3f11de4d2fa61c8a6cb3eda250c60918f8a5495afe`, Stage C + 4 NOCs + `apps-smmu@15000000` + `display-subsystem-ml` `iommus = <0x96 0x2800 0x402>` + `usb-ml` `iommus = <0x96 0x0 0x0>`).
- **Measurement ([`out/dist/cont48/flash-cont48.log`](../out/dist/cont48/flash-cont48.log), `sha256: e8278c2b130d39049e92bf6844d58dbe2f5abafa491ba1e75e5885d2d5fe0898`, `2026-12-09T11:39:38Z`):**
  - `11:39:38Z`–`11:39:39Z` (`12:39:39 CET`): Flashed `boot` (`0.942 s`) + `vendor_boot` (`0.716 s`), `set_active a` (`0.032 s`), `reboot` (`0.051 s`); host `journalctl -k` recorded `usb 1-1: USB disconnect, device number 9`.
  - `t=26 s` (`11:40:05Z`) & `t=99 s` (`11:41:18Z`): **No USB gadget** (`1d6b:0104` / `/dev/ttyACM0` absent; only stale `/dev/ttyACM0` node from `11:50` CET), no USB re-enumeration before `t=600 s` -> pre-USB panic (`< 6 s`).
  - **`t=609 s` (`12:49:48 CET` / `11:49:48Z`):** **Autonomous `panic=600` fastboot return** (`usb 1-1: new high-speed USB device number 10`, `18d1:d00d`, `SerialNumber: b45e5986`); post-return `current-slot: a`, `slot-retry-count:a: 7`. *(Note: `dmesg` / `/sys/fs/pstore` could not be collected because USB never enumerated and `cont42` `pstore-c-avdd.txt` already proved `/sys/fs/pstore` is empty across `panic=600` resets.)*
- **Verdict & Exact Root Cause:**
  1. **Hard-hang trigger eliminated:** Removing `arm-smmu.disable_bypass=0` (with `vendor_boot-g.img` unchanged) turned the `cont45`/`cont47` pre-USB hard hang into a clean `panic=600` fastboot return (`t=609 s`). Thus `arm-smmu.disable_bypass=0` (`arm-smmu.c#L1698` + `arm-smmu-qcom.c#L500-L515`) must **stay out** of the kernel cmdline (`disable_bypass=1` default).
  2. **Exact cause of the remaining pre-USB panic (verified from `cont46` `dmesg` + mainline `v7.3` source):**
     - `out/dist/cont46/dmesg-bootc-vendorg.txt` (`L926-927`) logged **two** platform devices bound to the identical stream ID `<0x96 0x2800 0x402>` in **IOMMU group 10**:
       - `platform ae00000.display-subsystem-ml: Adding to iommu group 10`
       - `platform soc:qcom,smmu_sde_unsec_cb: Adding to iommu group 10` (inherited from stock DT in `out/dist/cont45/t21g_combined.dts#L18659-L18667`).
     - When `GPIO_SHARED_PROXY=y` unblocks `s6e3hc3_probe()` -> `msm_drm_bind()` -> `dpu_kms_hw_init()` ([`dpu_kms.c#L1181`](../drivers/gpu/drm/msm/disp/dpu1/dpu_kms.c#L1181)) -> `_dpu_kms_mmu_init()` -> `msm_kms_init_vm()` -> `msm_iommu_new()` -> `iommu_attach_device()`, [`drivers/iommu/iommu.c#L2206`](../drivers/iommu/iommu.c#L2206) enforces `if (list_count_nodes(&group->devices) != 1) goto out_unlock;` (`ret = -EINVAL`).
     - On `-EINVAL`, `dpu_kms_hw_init()` unwinds via `_dpu_kms_hw_destroy()` ([`dpu_kms.c#L1289`](../drivers/gpu/drm/msm/disp/dpu1/dpu_kms.c#L1289)) -> `dpu_kms_global_obj_fini()` -> `drm_atomic_private_obj_fini()` ([`drm_atomic.c#L1045`](../drivers/gpu/drm/drm_atomic.c#L1045)), and `msm_drm_uninit()` -> `dpu_kms_destroy()` ([`dpu_kms.c#L916`](../drivers/gpu/drm/msm/disp/dpu1/dpu_kms.c#L916)) invokes `_dpu_kms_hw_destroy()` a **second time**, causing a deterministic `list_del(&obj->head)` / double-free panic pre-USB.
  3. **Next single variable:** Keep `out/dist/cont42/boot.img` (without `arm-smmu.disable_bypass=0`) and build `vendor_boot-i.img` from `t21g_combined.dts` with `/soc/qcom,smmu_sde_unsec_cb` disabled (`status = "disabled";` or `iommus` removed) so `ae00000.display-subsystem-ml` is the sole device in IOMMU group 10 (`list_count_nodes(&group->devices) == 1`). Optionally also guard `dpu_kms_global_obj_fini()` against double-invocation.

## 44. `cont49` (Issue #13) — Image I (`vendor_boot-i.img` with Unique IOMMU Group 10) Still Panics Pre-USB (`panic=600` Return at `610 s`); Upstream-Style `dpu_kms_global_obj_fini()` Idempotency Guard Added (`507f5bc8c`, Rebuilt Unflashed) (2026-12-09)

- **Context & Image I Build (`out/dist/cont49/`, `RE547F` / `b45e5986`, slot `_a`):**
  - Pre-flash check (`lsusb` Bus 001 Device 010 `18d1:d00d` serial `b45e5986`): `pgrep -a -x fastboot` empty, `current-slot: a`, `slot-retry-count:a: 7`.
  - Built `out/dist/cont49/t21i_combined.dts` (`sha256: f0d4177fe27b285ae347430af6079a1f93499309543eb895e24d17e385825ada`) as a 1-line diff from `out/dist/cont45/t21g_combined.dts`: dropped `iommus = <0x96 0x2800 0x402>;` on `/soc/qcom,smmu_sde_unsec_cb` while keeping `/soc/qcom,smmu_sde_unsec_cb` (`phandle = <0x464>`) intact for `dtbo_ferrari.dtb` (`fragment@100`).
  - Compiled `out/dist/cont49/t21i_combined.dtb` (`sha256: 9ee3849f8f74d4090f9af12a44cc772dc64f908764fdbf5d6360454a34fb9521`), merged `fdtoverlay` with `/tmp/dtbo_ferrari.dtb` -> `out/dist/cont49/t21i_merged.dtb` (`rc=0`, `sha256: d6cc64fc796194491d1ed1548f3b3f2c4301dcd5b3e3fcc5b83002313ee0c8e6`). Verified via `fdtget`:
    - `/soc/display-subsystem-ml@ae00000 iommus` -> `150 10240 1026` (`<0x96 0x2800 0x402>`, sole owner in `t21i_merged.dtb`)
    - `/soc/qcom,smmu_sde_unsec_cb iommus` -> `FDT_ERR_NOTFOUND`
    - `/soc/usb-ml@a600000 iommus` -> `150 0 0`
  - Packed `out/dist/cont49/vendor_boot-i.img` via `tools/mkvendorboot_dtb_inplace.py` (`sha256: 48588a9e28a1415120d853724795b1ebce1e954a0937a3461abf3379bfc8e12d`, `vendor_boot-i.abgleich.txt` `sha256: 6abcf08cce42cb976ca361d8d1d4a23a6fc281783de020c51cd421fd5a4ee45b`).
- **Measurement ([`out/dist/cont49/flash-cont49.log`](../out/dist/cont49/flash-cont49.log), `sha256: bcdfc08faca3e79d0ff51e4e3bd93072b08707b92f07222a41683df382df912e`, `2026-12-09T11:57:25Z`):**
  - Flashed **only** `boot_a` (`out/dist/cont42/boot.img`, `1.005 s`) + `vendor_boot_a` (`out/dist/cont49/vendor_boot-i.img`, `0.730 s`), `set_active a` (`0.032 s`), `reboot` (`0.051 s`, `12:57:26 CET`, host `journalctl -k`: `usb 1-1: USB disconnect, device number 10`).
  - `t=5 s`, `t=27 s`, `t=39 s`: **No USB gadget** (`1d6b:0104` / `/dev/ttyACM0` absent) -> pre-USB panic (`< 6 s`), no hard hang.
  - **`t=610 s` (`13:07:36 CET` / `12:07:36Z`):** **Autonomous `panic=600` return to ABL fastboot (`18d1:d00d`)** (`usb 1-1: new high-speed USB device number 11`, `SerialNumber: b45e5986`); post-return `current-slot: a`, `slot-retry-count:a: 7`.
  - *(Note on `gt2fb` / `dmesg` / `pstore`: `dmesg` and `/sys/fs/pstore` could not be collected over USB because `1d6b:0104` never enumerated and `pstore` is cleared across `panic=600` resets per `cont42/pstore-c-avdd.txt`; capturing the `gt2fb` panel console directly requires an owner photograph of the panel before the `panic=600` reset.)*
- **Kernel Idempotency Patch & Unflashed Rebuild (`507f5bc8c`, `out/dist/cont49/boot-idemp.img`):**
  - Because **any** non-zero error return from `dpu_kms_hw_init()` ([`dpu_kms.c#L1181-L1289`](../drivers/gpu/drm/msm/disp/dpu1/dpu_kms.c#L1181-L1289)) triggers `_dpu_kms_hw_destroy()` at [`dpu_kms.c#L1289`](../drivers/gpu/drm/msm/disp/dpu1/dpu_kms.c#L1289) and then a second `_dpu_kms_hw_destroy()` via `dpu_kms_destroy()` ([`dpu_kms.c#L916`](../drivers/gpu/drm/msm/disp/dpu1/dpu_kms.c#L916)), any `DPU_ERROR` unwind crashes in `dpu_kms_global_obj_fini()` -> `drm_atomic_private_obj_fini()` before USB can boot and reveal the error in `dmesg`.
  - Added an upstream-style idempotency guard in [`dpu_kms_global_obj_fini()`](../drivers/gpu/drm/msm/disp/dpu1/dpu_kms.c#L403-L411) (commit `507f5bc8c`, checking `!dpu_kms->global_state.funcs && !dpu_kms->global_state.state` and clearing both to `NULL` after `drm_atomic_private_obj_fini()`).
  - Rebuilt `out/arch/arm64/boot/Image` (`sha256: 52fa2c5b6fe779d6ce5b8d8029d43b547ffbd58f2b97e5baff640161df6ade9e`) and packed `out/dist/cont49/boot-idemp.img` (`sha256: e1e6b7f94fbbbfb1e93ab91ac5a16a115d765008c111067dc07d8801f13f5bf6`, verified via `unpack_bootimg`; **not flashed** in `cont49`). Root `out/dist/SHA256SUMS` remains `11/11 OK`.
  - **Next step:** Flash `out/dist/cont49/boot-idemp.img` + `out/dist/cont49/vendor_boot-i.img` (or capture a `gt2fb` photo) so any `dpu_kms_hw_init()` failure unwinds cleanly without double-free panic and lets USB gadget `1d6b:0104` expose the exact `dmesg` error.

## 45. `cont50` (Issue #13) — `boot-idemp.img` + `vendor_boot-i.img` Survives Unwind (`10+ min` Gadget Stable), Exposing `disp_cc_mdss_mdp_lut1_clk` (`62` vs `63`) Clock-ID Typo in `dmesg` (2026-12-09)

- **Context & Flashed Pair (`RE547F` / `b45e5986`, slot `_a`):**
  - Pre-flash check (`lsusb` Bus 001 Device 011 `18d1:d00d` serial `b45e5986`): `pgrep -a -x fastboot` empty, `current-slot: a`, `slot-retry-count:a: 7`.
  - Flashed **only** `boot_a` + `vendor_boot_a`, `set_active a`, `reboot`:
    - `boot_a`: `out/dist/cont49/boot-idemp.img` (`sha256: e1e6b7f94fbbbfb1e93ab91ac5a16a115d765008c111067dc07d8801f13f5bf6`, commit `507f5bc8c` with `dpu_kms_global_obj_fini()` idempotency guard, `GPIO_SHARED_PROXY=y`, cmdline `... panic_on_no_udc=1 oops=panic panic=600`, no `arm-smmu.disable_bypass=0`).
    - `vendor_boot_a`: `out/dist/cont49/vendor_boot-i.img` (`sha256: 48588a9e28a1415120d853724795b1ebce1e954a0937a3461abf3379bfc8e12d`, unique IOMMU group 10).
- **Measurement ([`out/dist/cont50/flash-cont50.log`](../out/dist/cont50/flash-cont50.log), `sha256: 90e7c8c0fa3092ee07e79bd4be9b6871d43cab18ee1e04f5228f79e5eb5f7f4b`; full `dmesg`: [`out/dist/cont50/dmesg-cont50.txt`](../out/dist/cont50/dmesg-cont50.txt), `1748` lines, `sha256: 8bdb0bd9d3203b319ac54229ec0fa65f3b5baf06a0792bf3040285ae24b39875`):**
  - **`12:14:47Z` (`13:14:47 CET`, `t=0 s`):** `reboot` (`usb 1-1: USB disconnect, device number 11`).
  - **`12:14:53Z` (`t=6.0 s`):** **USB gadget `1d6b:0104` + `/dev/ttyACM0` + `enx020000845002` enumerated** (`Bus 001 Device 012`, `rndis_host` + `cdc_acm`).
  - **Live shell check (`t~41 s`):**
    - `uname -a`: `Linux (none) 7.3.0-g507f5bc8cdd8 #5 SMP PREEMPT Wed Dec  9 13:11:14 CET 2026 aarch64 GNU/Linux`
    - `/proc/uptime`: `41.41 330.34`; `/sys/fs/pstore`: empty (`total 0`).
    - `/dev/dri`: `No such file or directory` (`/sys/class/drm` has only `version`) — `aperture_remove_all_conflicting_devices()` tore down `simpledrm`, then `msm_drm_bind()` failed cleanly and unwound without panicking.
  - **10-minute stability (`t=618 s` / `13:25:05 CET`):** Gadget `1d6b:0104` remained alive with zero disconnects (`/proc/uptime = 614.06 4911.88`); **`panic=600` did NOT trigger**. Triggered `/sbin/reboot-bootloader 2` at `12:25:21Z` -> returned cleanly to ABL fastboot (`18d1:d00d`, `Bus 001 Device 013`, `current-slot: a`, `slot-retry-count:a: 7`).
- **Exact `dmesg` Probe Results & Root Cause (`out/dist/cont50/dmesg-cont50.txt`):**
  - `15000000.apps-smmu` (`arm-smmu`): **`0`** (`0.127850 s`, `preserved 0 boot mappings`); `a600000.usb-ml` in IOMMU group `8`, **`ae00000.display-subsystem-ml` alone in IOMMU group `10`** (`L627`), `soc:qcom,smmu_sde_sec_cb` in group `11`.
  - `disp_cc-sm8450`: **`0`** (`0.118093 s`), `msm-mdss`: **`0`** (`0.508041 s`), `msm_dpu`: **`0`** (`0.590294 s`), `msm_dsi`: **`0`** (`0.604703 s`), `a600000.usb-ml` (`dwc3-qcom`): **`0`** (`0.637560 s`).
  - `deferred probe pending`: only the 3 PMIC `temp-alarm@a00` nodes (`supplier vadc@3100 not ready`) — zero display or NOC deferrals.
  - **Exact failing call in `dpu_kms_hw_init()` (verbatim from `dmesg-cont50.txt` `L1400-1563`):**
    - `s6e3hc3_probe()` (`L1444`) called `devm_mipi_dsi_attach()` -> `msm_drm_bind()` -> `msm_drm_kms_init()` -> `dpu_kms_hw_init()+0x68/0xcd0` (`dpu_kms.c#L1162`: `pm_runtime_resume_and_get()`, **before** `_dpu_kms_mmu_init()` / `iommu_attach_device()` at `L1181` was ever reached).
    - `dpu_runtime_resume()+0x40/0xd0` (`clk_bulk_enable()`) hit **`disp_cc_mdss_mdp_lut1_clk status stuck at 'off'`** (`WARNING: drivers/clk/qcom/clk-branch.c:88`, `L1400-1401`) -> **`Failed to enable clk 'lut': -16`** (`L1477`), `[dpu error]clock enable failed rc:-16` (`L1478`), `msm_dpu ae01000.display-controller: [drm:msm_drm_kms_init] *ERROR* kms hw init failed: -16` (`L1479`), `msm_dpu ae01000.display-controller: adev bind failed: -16` (`L1560`), `panel-samsung-s6e3hc3 ae94000.dsi.0: error -EBUSY: Failed to attach to DSI host` (`L1561`).
    - Because of `507f5bc8c`, the second `_dpu_kms_hw_destroy()` during `msm_drm_kms_uninit()` (`L1515`, triggering a second harmless `clk-branch.c:88` warning at `L1480`) did **not** double-free `global_state`.
  - **Root cause verified against headers & upstream `sm8450.dtsi`:**
    - In [`include/dt-bindings/clock/qcom,sm8450-dispcc.h#L72-L73`](../include/dt-bindings/clock/qcom,sm8450-dispcc.h#L72-L73): `DISP_CC_MDSS_MDP_LUT1_CLK` = **`62`**, `DISP_CC_MDSS_MDP_LUT_CLK` = **`63`**.
    - In [`arch/arm64/boot/dts/qcom/sm8450.dtsi#L3361`](../arch/arm64/boot/dts/qcom/sm8450.dtsi#L3361), `mdss_mdp` uses `DISP_CC_MDSS_MDP_LUT_CLK` (`63`), whereas all patched `t21*` DTS files (`out/dist/cont49/t21i_combined.dts#L18004`) carried `clocks = <0x23 28 0x23 29 0x25 1 0x25 62 0x25 60 0x25 75>;` — an off-by-one clock-ID typo (`62` instead of `63`) for `"lut"`. (All other `mdss`/`dpu`/`dsi0`/`phy0` clock IDs in `t21i_combined.dts` match `qcom,sm8450-dispcc.h` and `qcom,gcc-sm8450.h`.)
  - **Next single variable:** Change `<0x25 62>` -> `<0x25 63>` on `/soc/display-subsystem-ml@ae00000/display-controller@ae01000` `"lut"` clock in `t21i_combined.dts` -> `vendor_boot-j.img` and pair with `out/dist/cont49/boot-idemp.img`.

## 46. `cont51` (Issue #13) — Fixing `"lut"` Clock `62` -> `63` Brings Up Real `msm` DRM `card1` + `s6e3hc3` (`probe=0`) + `msmdrmfb`, Exposing `extvdd` `rpmh_write()` `-ETIMEDOUT` and `t=20.892 s` Reset (2026-12-09)

- **Tree Audit & `vendor_boot-j.img` Build (`out/dist/cont51/`):**
  - Full-tree `git grep` across `arch/arm64/boot/dts/qcom/` and `tools/` confirmed `arch/arm64/boot/dts/qcom/sm8450.dtsi#L3361` and `arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts#L629-L631` (and `out/arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dtb`: `fdtget ... clocks` -> `67 28 67 29 196 1 196 63 196 60 196 75`) already use `DISP_CC_MDSS_MDP_LUT_CLK` (`63`); zero tracked source files used `62` as `"lut"`. The off-by-one `62` existed only in the generated `t21*` DTS files (`out/dist/cont41..cont49`).
  - Built `out/dist/cont51/t21j_combined.dts` (`sha256: fd402dfebf1fd8aaaeb89b1ea6211ab84328f538d17440e5fb4d2cb7c55d164b`) as a 1-line diff from `out/dist/cont49/t21i_combined.dts`: `0x25 62` -> `0x25 63` on `/soc/display-subsystem-ml@ae00000/display-controller@ae01000`.
  - Compiled `out/dist/cont51/t21j_combined.dtb` (`sha256: 1315a5cff98776376bac9a8724ed4d2aef7c65af3a3c7debd8e5afcf9ed09bc5`), merged `fdtoverlay` with `/tmp/dtbo_ferrari.dtb` -> `out/dist/cont51/t21j_merged.dtb` (`rc=0`, `sha256: 1f7e9dca93a142ef88af73c2c932bb0aa1e072eb476b3fda46be9d59920d0127`). `fdtget` verified `clocks = 35 28 35 29 37 1 37 63 37 60 37 75` (`bus nrt_bus iface lut core vsync`) and unique group 10 `iommus` on `display-subsystem-ml@ae00000`.
  - Packed `out/dist/cont51/vendor_boot-j.img` (`sha256: 5f71622afef7d63a3e7ca68fa93b76630f6dbe3b3346887e1f3738139160fac5`, `vendor_boot-j.abgleich.txt` `sha256: 82e8eff5c7ab4a73d8b23ed34065c46a783b8edd7630665ad68224ff29ce7bd3`).
- **Flash & Hardware Measurement ([`out/dist/cont51/flash-cont51.log`](../out/dist/cont51/flash-cont51.log), `sha256: af7f4320c34b985b119cc2b89ff74bac8aeb5cd7baae3d39676b5030544fa80c`; `dmesg`: [`out/dist/cont51/dmesg-cont51.txt`](../out/dist/cont51/dmesg-cont51.txt), `1741` lines, `sha256: 7b6351dffb2562bc63c7abb7c87172a260729fa745791760b737d528774d1753`; late stream: [`out/dist/cont51/dmesg-late-cont51.txt`](../out/dist/cont51/dmesg-late-cont51.txt), `sha256: 0f9c01f23031d5250abb437e6fb25dff0d0ca24d512b230f9bcf7da34344b69e`):**
  - Pre-check (`18d1:d00d` Dev 013 `b45e5986`, `current-slot: a`, `slot-retry-count:a: 7`, `pgrep` empty). Flashed `boot_a` (`out/dist/cont49/boot-idemp.img`, `0.891 s`) + `vendor_boot_a` (`out/dist/cont51/vendor_boot-j.img`, `0.678 s`), `set_active a`, `reboot` (`12:30:45Z` / `13:30:45 CET`).
  - **Gadget enumeration:** `1d6b:0104` + `/dev/ttyACM0` + `enx020000845002` came up at **`t=16 s` wall-clock** (`13:31:01 CET`, `11.14 s` kernel time — delayed 10.3 s by `s6e3hc3` / `rpmh_write` timeout below), then entered a ~35 s hardware-reset loop (disconnected ~13 s after enumeration). Stopped loop via `/sbin/reboot-bootloader 2` during Dev 25 -> parked cleanly in ABL fastboot (`18d1:d00d`, Bus 001 Dev 026, `current-slot: a`, `slot-retry-count:a: 7`).
  - **Display / DRM milestone (`out/dist/cont51/cont51-capture.txt`, `sha256: d566231f8855f1dcfd073aa2e95743781a07d506244a44461e447d2e77845cd2` & `dmesg-cont51.txt`):**
    - `dpu_kms_hw_init()` **succeeded** (no `lut` clock warning): `[    0.721867] [drm:dpu_kms_hw_init:1173] dpu hardware revision:0x80010000`.
    - `msm_drm_bind()` **completed**: `[    0.723574] [drm] Initialized msm 1.13.0 for ae01000.display-controller on minor 1` (`no GPU device was found`).
    - Real DRM device nodes created: `/dev/dri/card1` (`ae01000.display-controller`), `/dev/dri/renderD128`, `card1-DSI-1`, `card1-Writeback-1`.
    - `panel-samsung-s6e3hc3 ae94000.dsi.0`: probed **`0`** (`11.024190 s`), `msm_dsi`: **`0`** (`11.024460 s`), `Console: switching to colour frame buffer device 135x150`, `[   11.024026] msm_dpu ae01000.display-controller: [drm] fb0: msmdrmfb frame buffer device`.
    - `deferred probe pending`: only the 3 PMIC `temp-alarm@a00` nodes (`vadc@3100`). (Debian PID 1 did not run because `debian_http=` was not on the test cmdline.)
  - **Two new blockers exposed (`dmesg-cont51.txt` + `dmesg-late-cont51.txt`):**
    1. **`extvdd` (`pm8350b_l1`) `rpmh_write()` `-ETIMEDOUT` (`t=10.973 s`):** Inside `s6e3hc3_prepare()`, `regulator_bulk_enable_async()` -> `rpmh_regulator_enable()` -> `rpmh_write()` ([`drivers/soc/qcom/rpmh.c#L308`](../drivers/soc/qcom/rpmh.c#L308)) timed out after `10 s` with `Failed to enable extvdd: -ETIMEDOUT` (`L1607-1640`), leaving `s6e3hc3` unpowered on `extvdd` and potentially wedging an active TCS slot in `17a00000.rsc`.
    2. **Autonomous hardware reset at `t=20.892+ s` (`dmesg-late-cont51.txt`):** Exactly `10.000 s` after `of_platform_sync_state_init()` (`10.892 s`), `deferred_probe_timeout_work_func()` (`drivers/base/dd.c#L301-L317`) logged `deferred probe pending` and `sync_state() pending` down to `[   20.892558] qcom-rpmh-regulator 17a00000.rsc:regulators-0: sync_state() pending due to ...pm8350b@2:qcom,leds@ef00`, then immediately hardware-reset (`EOF` at `13:37:08`, bypassing `panic=600`).
  - **Next single variable:** Isolate why `extvdd` (`pm8350b_l1`, `regulators-2` `qcom,pmic-id = "d"`) times out in `rpmh_write()` (e.g., check `regulators-2` `pm8350b_l1` vs stock `rpmh-regulator-ldod1` / test `regulator-always-on` or dummy `extvdd` on `s6e3hc3`) and/or boot with `deferred_probe_timeout=60` to confirm whether `fw_devlink_probing_done()` / `sync_state()` at `+10 s` triggers the hardware reset.

## 47. `cont52` (Issue #13) — Pre-enabled Fixed `extvdd` (`vendor_boot-k.img`) Eliminates `rpmh_write()` `-ETIMEDOUT` and `t=21 s` Reset; DRM `card1` + `s6e3hc3` Stable >10 Min (2026-12-09)

- **Offline Root-Cause & Stock Comparison (Step 0):**
  - **Code path audit:**
    - `drivers/soc/qcom/rpmh.c#L292-L310`: `rpmh_write()` issues an `RPMH_ACTIVE_ONLY_STATE` request via `rpmh_rsc_send_data()` (`drivers/soc/qcom/rpmh-rsc.c#L651-L694`), which claims a TCS slot in `drv->tcs_in_use` and points `tcs->req[]` to the on-stack `DEFINE_RPMH_MSG_ONSTACK`, then blocks in `wait_for_completion_timeout(&compl, RPMH_TIMEOUT_MS)` (`10000 ms`). On timeout (`!ret`), it triggers `WARN_ON(!ret)` at line 308 and returns `-ETIMEDOUT` without reclaiming the TCS slot.
    - `drivers/regulator/qcom-rpmh-regulator.c#L289-L329`, `#L520-L545`, `#L1390-L1393`: `pm8350b-rpmh-regulators` (`qcom,pmic-id = "d"`, `pm8350b_vreg_data[]` -> `ldo1` = `pmic5_nldo`) resolves resource `"ldod1"` via `cmd_db_read_addr()`. During `regulators-2` probe (`0.127 s`), `set_machine_constraints()` calls `rpmh_regulator_vrm_set_mode()` (`rpmh_write(ldod1 + 0x8, 7)`) and `rpmh_regulator_determine_initial_mode()` (`rpmh_read(ldod1 + 0x4)`), both succeeding in `452 us`. However, `vreg->enabled` stays initialized to `-EINVAL` (never populated from hardware), so `rpmh_regulator_is_enabled()` returns `-EINVAL`. When `s6e3hc3_prepare()` (`drivers/gpu/drm/panel/panel-samsung-s6e3hc3.c#L190-L197`) calls `regulator_bulk_enable()` on `{vddio, vci, extvdd, avdd}`, `vddio` (`ldoc12`), `vci` (`ldoc13`), and `avdd` (`gpio64`) succeed, whereas `extvdd` (`pm8350b_l1`) sends `rpmh_write(ldod1 + 0x4, 1)` (`wait_for_ack=true`) and times out after `10 s`.
  - **Stock DTB comparison (`out/dist/cont51/t21j_combined.dts` & `t21j_merged.dtb`):**
    - Stock `rpmh-regulator-ldod1` (`qcom,resource-name = "ldod1"`, `regulator-pm8350b-l1`) uses `qcom,init-voltage = <1200000>`, `1200000..1296000 uV`, `qcom,supported-modes = <0x02 0x04>` (LPM/HPM), `qcom,init-mode = <0x04>` (HPM), and has neither `regulator-always-on`, `regulator-boot-on`, nor any disable flag.
    - `qcom,leds@ef00` lives under `qcom,pm8350c@2` (`SID 2`, `compatible = "qcom,tri-led"`, `pwms = <0x59c ...>`), while `qcom,pm8350b@3` (`SID 3`) hosts `amoled`/`haptics`/`bcl`/`pbs`/`temp-alarm`. Neither `leds@ef00` nor `pwms@e800` references any regulator supply in `t21j_merged.dtb`. Moreover, `drivers/regulator/qcom-rpmh-regulator.c` does not implement `.sync_state` (`dev_has_sync_state()` is false), and both `cont46` and `cont50` executed `deferred_probe_timeout_work_func()` + `fw_devlink_probing_done()` cleanly without resetting.
- **Single-Variable Candidate (`vendor_boot-k.img`, `out/dist/cont52/`):**
  - Why DT fixed pre-enabled supply instead of `regulator-always-on` on `pm8350b_l1` or kernel `is_enabled` fallback: `drivers/regulator/core.c#L1665-L1698` (`set_machine_constraints()`) still calls `_regulator_do_enable()` -> `rpmh_regulator_enable()` -> `rpmh_write()` when `always_on`/`boot_on` is set, and `rpmh_regulator_is_enabled()` returns `-EINVAL` rather than hardware state (while calling `rpmh_write(ldod1 + 0x4, 1)` still stalls 10 s and wedges an active TCS).
  - Built `out/dist/cont52/t21k_combined.dts` (`sha256: 738ac3e1d95ef408d7aa9583febd61ccd99f7983acdf337a83565efa32d6e5d4`) as a single-variable diff from `out/dist/cont51/t21j_combined.dts`: added `extvdd-fixed-regulator` (`regulator-fixed`, `"extvdd_fixed"`, `1200000 uV`, `regulator-always-on`, `regulator-boot-on`, `phandle = <0x596>`) representing the ABL-powered 1.2 V rail, and repointed `panel@0` `extvdd-supply` from `<0x58c>` (`pm8350b_l1`) to `<0x596>`.
  - Compiled `out/dist/cont52/t21k_combined.dtb` (`sha256: 6bdd6d7c6044e4ec375999e6c4c3ddc4af1bbad5bc76615f3edded54b308de69`), validated `fdtoverlay` with `/tmp/dtbo_ferrari.dtb` -> `out/dist/cont52/t21k_merged.dtb` (`rc=0`, `sha256: f81578cb0dbe53dde02290099d3225fff49f93a6f9119cc68649eef0fee53f86`; `fdtget` confirmed `extvdd-supply = 1430`, `extvdd_fixed`, and `clocks = 35 28 35 29 37 1 37 63 37 60 37 75`).
  - Packed `out/dist/cont52/vendor_boot-k.img` (`sha256: c42f90201540635b67402fe0e4f6b10fefa9b8708e8fb3fa4e0328b1f4fbba9c`, `vendor_boot-k.abgleich.txt` `sha256: 44dc29f2241ca9f19a83c3c215c421f156ac361a9fc313714ff4700c34f982ee`). Kept `out/dist/cont49/boot-idemp.img` (`sha256: e1e6b7f94fbbbfb1e93ab91ac5a16a115d765008c111067dc07d8801f13f5bf6`) byte-identical; `out/dist/SHA256SUMS` remains `11/11 OK`.
- **Run 1 Hardware Measurement (`out/dist/cont52/flash-run1-extvdd-fixed.log`, `sha256: bb300869ca6b50de0c3394b13ae4e3f277fdaa81528ac76b8e8bb90314f076c1`; `capture-run1-extvdd-fixed.txt`, `sha256: da57702c5ce5f264756696cbbf76b328bbd334eef99bc600743c2819d0823c64`; pristine `dmesg-run1-extvdd-fixed.txt`, `1719` lines, `sha256: 87dc4c17845cd59131985ddea1f0098b459dca3962f5535b19081167c2fdaf96`; `grep-run1-extvdd-fixed.txt`, `sha256: 45c1cd91af7b3a606fd700e94ae88e93870f7b0aeef85b5e8ce0beb9d060d757`):**
  - Pre-flight (`18d1:d00d` Dev 026 `b45e5986`, `current-slot: a`, `slot-retry-count:a: 7`, `pgrep` empty). Flashed only `boot_a` (`0.993 s`) and `vendor_boot_a` (`0.715 s`), `set_active a`, `reboot` (`13:02:41Z` / `14:02:41 CET`).
  - **Gadget enumeration & 10-min stability:** `1d6b:0104` + `/dev/ttyACM0` + `enx020000845002` came up at **`t=7 s` wall-clock** (`14:02:48 CET`, Dev 027 — no 10 s `rpmh_write` stall) and ran continuously with zero disconnect or reset through `14:13:05 CET` (`619.15 s` kernel `/proc/uptime`!). Parked cleanly via `/sbin/reboot-bootloader 2` to ABL fastboot (`18d1:d00d` Dev 028, `current-slot: a`, `slot-retry-count:a: 7`).
  - **Pristine `dmesg` & DRM/KMS verification (re-booted `boot_a`/`vendor_boot_a` untouched through `t=36.17 s` to capture un-cleared `0..36 s` ring buffer; returned cleanly to `18d1:d00d` Dev 030, `slot-retry-count:a: 7`):**
    - `dpu_kms_hw_init()`: `[    0.560672] [drm:dpu_kms_hw_init:1173] dpu hardware revision:0x80010000`.
    - `msm_drm_bind()`: `[    0.562005] [drm] Initialized msm 1.13.0 for ae01000.display-controller on minor 1`.
    - `panel-samsung-s6e3hc3 ae94000.dsi.0`: probed **`0`** in **`329.121 ms`** (`[    0.881257]`, down from `10,312 ms` in `cont51`), `msm_dsi`: **`0`**, `[    0.881167] msm_dpu ae01000.display-controller: [drm] fb0: msmdrmfb frame buffer device`.
    - **Zero `extvdd` `-ETIMEDOUT` or `rpmh_write()` warnings**; `deferred_probe_timeout_work_func()` (`10.975 s`) completed with zero reset.
    - `/dev/dri`: `card1`, `renderD128`; `/sys/class/drm/card1-DSI-1`: `status = connected`, `enabled = enabled`, `modes = 1080x2412` (`modetest` not present in minimal initramfs).
- **Verdict & Next Step:**
  - **PASS (>10 min stable, DRM `card1` + `s6e3hc3` `0`, zero `extvdd` timeout, zero `t=21 s` reset):** Run 2 (`deferred_probe_timeout=60`) is not needed. Avoiding the `rpmh_regulator_enable()` call on `pm8350b_l1` (`ldod1`) eliminated both the `-ETIMEDOUT` (which left a wedged active TCS / stack pointer in `17a00000.rsc`) and the `t=21 s` hard reset.
  - Display KMS path is ready for userspace compositor rendering + owner photo for Issue #13 acceptance.

## 48. `cont53` (Issue #13) — Userspace DRM KMS Render on `card1-DSI-1` (`modetest` + Static `drm-kms-render`, >10 Min Post-Render Stable; Awaiting Owner Photo) (2026-12-09)

- **Step 0 Tooling Choice (Option A — Minimal Initramfs DRM Tools):**
  - Built a static `aarch64` DRM KMS test/pattern renderer (`drm-kms-render`, compiled with `aarch64-linux-gnu-gcc -static` against `arm64` kernel UAPI `drm/drm.h` & `drm/drm_mode.h`) and staged official `modetest` (`libdrm-tests:arm64` `2.4.134-3~ubuntu0.26.04.1` + `libdrm2:arm64` + `libc6:arm64` `2.43`) into the `boot-idemp.img` initramfs (`out/dist/cont53/initramfs-modetest.cpio.lz4`, `sha256: fa9691f8fd289fa376618ea10a8e52d06d8ce844d337622ec8b5e05e4846864a`).
  - Repacked `out/dist/cont53/boot-modetest.img` (`sha256: b08963a79c7d2d3edc2ff81186f12234dec4231d4ca00c91646dfda2a993f590`) using the exact `boot-idemp.img` kernel (`20,760,584` B) and cmdline (`panic_on_no_udc=1 oops=panic panic=600`), with `/init` auto-launching `drm-kms-render --ppm /run/pstore/rendered-frame.ppm --hold` after USB gadget setup. `vendor_boot_a` remained untouched (`out/dist/cont52/vendor_boot-k.img`, `sha256: c42f90201540635b67402fe0e4f6b10fefa9b8708e8fb3fa4e0328b1f4fbba9c`).
- **Flash & Hardware Measurement (`out/dist/cont53/flash-cont53.log`, `sha256: 5f9ae8337dbb51a5012296a2cb7bbac36e51f1ecfb3ab2b2527fc52359b14cb2`; `shell-render-capture.txt`, `sha256: c3e3e4af2e4bbfa3b7b6f33e9ec539168882a2570139721c954bad5544d0bbc3`; `dmesg-cont53.txt`, `sha256: fc7cd2aa67eba0436dc2256295e058c6d084fd3a12e02a6355fc0a204109051b`):**
  - Pre-flight (`18d1:d00d` Dev 030 `b45e5986`, `pgrep -a -x fastboot` empty, `current-slot: a`, `slot-retry-count:a: 7`). Flashed **only** `boot_a` (`0.993 s`), `set_active a`, `reboot` (`13:34:44Z`).
  - **Gadget enumeration & DRM/panel bring-up:** `/dev/ttyACM0` opened cleanly at **`t=6.57 s`**. `dpu_kms_hw_init()` (`0.647618 s`, `dpu hardware revision:0x80010000`), `Initialized msm 1.13.0 for ae01000.display-controller on minor 1` (`0.649527 s`), `fb0: msmdrmfb frame buffer device` (`1.020781 s`), `panel-samsung-s6e3hc3 ae94000.dsi.0` returned **`0`** (`1.020874 s`), and `initramfs: usb gadget bound OK` (`1.114924 s`) + `launching drm-kms-render on card1-DSI-1` (`1.127834 s`).
  - **Official `modetest -M msm` verification:**
    - `modetest -M msm -c`: `opened device MSM Snapdragon DRM on driver msm (version 1.13.0 at 0)`, connector `id=36`, encoder `35`, `connected`, `DSI-1`, `70x155 mm`, `#0 1080x2412 120.00 1080 1144 1152 1202 2412 2414 2416 2424 349638 flags: ; type: preferred, driver` (`DPMS=On`, `link-status=Good`).
    - `modetest -M msm -p`: CRTC `id=91` (`1080x2412`, `GAMMA_LUT_SIZE=1024`), primary planes `43`, `49`, cursor plane `85` (`QCOM_COMPRESSED` + `LINEAR`).
    - `modetest -M msm -s 36:1080x2412`: `setting mode 1080x2412-120.00Hz on connectors 36, crtc 91`, `modetest_rc=0`; during scanout `/sys/class/drm/card1-DSI-1/{status,enabled,modes}` reported `connected` / `enabled` / `1080x2412`.
  - **Persistent `drm-kms-render` scanout & frame artifact:**
    - `selected: conn=36 enc=35 crtc=91 mode=1080x2412@120`, `rendered_buffer: fb_id=96 1080x2412 pitch=4352 size=10498048 fnv1a_32=0x89275453`, `SETCRTC: OK (crtc=91 conn=36 fb=96)`, `DIRTYFB: rc=0 errno=0`.
    - Saved PPM frame fetched via USB RNDIS (`http://172.16.42.1:8080/rendered-frame.ppm`): `out/dist/cont53/rendered-frame.ppm` (`7,814,897` B, `P6 1080x2412 255`, `sha256: 8895bb659f2991c9b422dd0bc4285a3abcc2ebb56fc1d753f6e3e8bf879722d1`).
  - **>10-minute post-render stability:** Monitored `31` consecutive polls over **`629.9 s`** post-render (`/proc/uptime = 663.76 s` final) — all `31/31` polls reported `DSI=connected/enabled`, `ALIVE=1`, zero resets, zero USB disconnects. Returned cleanly via `/sbin/reboot-bootloader 2` to ABL fastboot (`18d1:d00d` Dev 032, `current-slot: a`, `slot-retry-count:a: 7`).
- **Verdict & Next Step:**
  - **PASS (userspace DRM KMS render verified on `card1-DSI-1` + >10 min stable).** Issue #13 remains **OPEN** awaiting an **owner photo** of the physical panel output (`fastboot -s b45e5986 reboot` boots `boot-modetest.img` and auto-renders the `1080x2412` test pattern in ~7 s).

## 49. `cont54` (Issue #13) — Unflashed Reboot & Held DRM Frame (`fb=96` on CRTC `91`) for Owner Panel Photo (2026-12-09)

- **Action (`out/dist/cont54/cont54-hold.log`, `dmesg-cont54.txt`):** Verified `18d1:d00d` Dev 032 (`b45e5986`, `current-slot: a`, `slot-retry-count:a: 7`, zero flashing) and issued `fastboot -s b45e5986 reboot` at **`15:17:48Z` (`16:17:48 CET`)**.
- **Verification:** `/dev/ttyACM0` enumerated at **`t=6.57 s`** (`15:17:55Z`). Confirmed `drm-kms-render` (`PID 178`, `DRM_RENDER_ALIVE=1`, `SETCRTC: OK`, `DIRTYFB: rc=0`) and read-only `modetest -M msm -p` showing CRTC `91` driving `fb=96` (`1080x2412@120.00Hz`), `card1-DSI-1` = `connected`/`enabled`/`1080x2412`, and USB gadget `1d6b:0104` active across `3/3` hold polls (`UPTIME=56.78 s`).
- **Photo Window:** Opened at **`15:18:50Z` (`16:18:50 CET`)** with **no further reboot**, holding the rendered frame indefinitely on `card1-DSI-1` for the owner photo.

## 50. `cont55` (Issue #13) — Fixing `msm` Dumb-Buffer / Fbdev Stride Padding (`4352` -> `4320`) When No Adreno GPU Is Bound (2026-12-09)

- **Root Cause (`pitch = 4352` vs `4320`):**
  - On the `1080x2412` (`XRGB8888`) `card1-DSI-1` panel, `simpledrm` / `gt2fb` (`b8000000.framebuffer`) uses an unpadded scanline stride of `1080 * 4 = 4320` bytes.
  - By contrast, `drivers/gpu/drm/msm/msm_gem.c#L676-L707` (`msm_gem_dumb_create()`) unconditionally computed `pitch_align = drm_format_info_min_pitch(info, 0, 32)` (`128` bytes for Adreno 32-pixel alignment), causing `drm_mode_size_dumb()` to round `4320` up to **`4352`** (`1088 * 4`, `size = 10,498,048` B) for both `drm-kms-render` and `modetest`. Likewise, `drivers/gpu/drm/msm/msm_fbdev.c#L111` (`msm_fbdev_driver_fbdev_probe()`) unconditionally padded `ALIGN(sizes->surface_width, 32)` -> `4352`.
  - `_dpu_format_populate_plane_sizes_linear()` (`dpu_formats.c#L196-L197`) propagated `fb->pitches[0]` (`4352`) into `SSPP_SRC_YSTRIDE0` (`sspp_8` offset `0x24 = 0x1100` in live debugfs dump), while `layout->plane_size[0]` remained `1080 * 2412 * 4 = 10,419,840` B.
- **Minimal Kernel Fix (`drivers/gpu/drm/msm/msm_gem.c`, `drivers/gpu/drm/msm/msm_fbdev.c`):**
  - In `msm_gem_dumb_create()` and `msm_fbdev_driver_fbdev_probe()`, apply the 32-pixel Adreno pitch alignment only when `priv && priv->gpu_pdev` is non-NULL; when no Adreno GPU is attached (display-only DPU/DSI scanout), pass `pitch_align = 0` to `drm_mode_size_dumb()` and unpadded `sizes->surface_width` to `drm_format_info_min_pitch()`, yielding **`pitch = 4320`** (`size = 10,420,224` B page-rounded for dumb BOs).
- **Build, Flash & Verification (`out/dist/cont55/`):**
  - Rebuilt `out/arch/arm64/boot/Image` (`sha256: c3b31fa1daa6ea16ec1747276e1113b302321286caa7da74184d7cb654ebed0e`) and packed `out/dist/cont55/boot-pitch4320.img` (`sha256: 97d04ed09cc5cf4b849ab01b73c2b649e8b39f99086795abb332ee475a7a2aba`) with `out/dist/cont53/initramfs-modetest.cpio.lz4` and `panic_on_no_udc=1 oops=panic panic=600`.
  - Pre-flight (`18d1:d00d` Dev 034 `b45e5986`, `current-slot: a`, `slot-retry-count:a: 7`). Flashed `boot_a` (`0.957 s`) + unchanged `out/dist/cont52/vendor_boot-k.img` (`0.746 s`), `set_active a`, `reboot` (`15:25:42Z` / `16:25:42 CET`).
  - `/dev/ttyACM0` opened at **`t=6.57 s`** (`16:25:49 CET`). `dmesg` (`dmesg-cont55.txt`, `sha256: edaad68c20e8191c277a7abbcf938ba17d52f61a6eb9f70a0b977f329d6c18f3`): `simpledrm` probed on minor `0` (`0.140407 s`), `dpu_kms_hw_init` (`0.650815 s`), `Initialized msm 1.13.0 for ae01000.display-controller on minor 1` (`0.659598 s`), `fb0: msmdrmfb` (`1.033651 s`), `panel-samsung-s6e3hc3` **`0`** (`1.033753 s`), `usb gadget bound OK` (`1.127176 s`), `launching drm-kms-render` (`1.140162 s`). **`/dev/dri/card0` is NOT present** (`msm` owns `/dev/dri/card1` + `renderD128` on minor `1`).
  - **Pitch & Register Verification (`shell-cont55.txt`, `kms-dump-cont55.txt`):**
    - `drm-kms-render`: `fb_id=97 1080x2412 pitch=4320 size=10420224 fnv1a_32=0x76676d53`, `SETCRTC: OK (crtc=91 conn=36 fb=97)`, `DIRTYFB: rc=0`.
    - DebugFS `/sys/kernel/debug/dri/1/framebuffer`: both `framebuffer[97]` (`drm-kms-render`) and `framebuffer[93]` (`[fbcon]`) report `pitch[0]=4320`, `size=10420224`.
    - Hardware register `sspp_8` offset `0x24` (`SSPP_SRC_YSTRIDE0`): **`000010e0`** (`4320`, down from `00001100` / `4352`).
    - Pulled `out/dist/cont55/rendered-frame.ppm` (`7,814,897` B, `sha256: 8895bb659f2991c9b422dd0bc4285a3abcc2ebb56fc1d753f6e3e8bf879722d1`, byte-identical to `cont53`).
  - **Held Frame for Owner Photo:** `6/6` polls over `60 s` (`UPTIME=87.83 s`, `DSI=connected/enabled`, `ALIVE=1`, `1d6b:0104` active); **no reboot issued** — panel holds the `pitch=4320` frame indefinitely (`--hold`) for the new owner photo (`16:27:15 CET` / `15:27:15Z`).

## 51. `cont56` (Issue #13) — Self-Describing Acceptance Image (>=20 Min Hold) & Debian `phoc` Live on Real `/dev/dri/card1` (`DSI-1` `1080x2412@120Hz`) (2026-12-09)

- **Part A — Self-Describing Acceptance Image (`out/dist/cont56/boot-accept.img`, `sha256: 555f8132c0c6edc907944b43b53f6e510794345a90ba76ede087bfd16daa6899`):**
  - Replaced the `modetest`-style pattern in `drm-kms-render` with a single-glance acceptance frame (`GT2PRO-DRM-OK` in built-in 8x8 bitmap font scaled 8x, full-frame 1-px `120`-px grid + cyan center crosshair + 2-px white outer border, 8 labeled solid color patches `R G B Y C M W K`, `1080X2412 P4320` + `PITCH=4320 STRIPES=135` readouts, and `pitch/32 = 135` vertical corner stripes).
  - Flashed `boot_a` (`boot-accept.img`, `0.976 s`) + unchanged `out/dist/cont52/vendor_boot-k.img` (`0.742 s`), `set_active a`, `reboot` at **`15:47:33Z` (`16:47:33 CET`)**.
  - `/dev/ttyACM0` opened at **`t=6.57 s`** (`16:47:39 CET`). Confirmed `fb_id=96 1080x2412 pitch=4320 stripes=135 size=10420224 fnv1a_32=0x028c242f`, `/sys/kernel/debug/dri/1/framebuffer` `pitch[0]=4320` on both `drm-kms-render` and `[fbcon]`, `sspp_8` `0x24` = `000010e0` (`4320`), and pulled `out/dist/cont56/partA-rendered-frame.ppm` (`7,814,897` B, `sha256: c4463eab5e0c4d52f1107dd90598258cd1e07d5b0490d880eafe735ed67db3fe`).
  - Held the frame for **`1210.6 s`** (`40/40` polls over `>20 min`, final `UPTIME=1236.72 s`, `DSI=connected/enabled`, `ALIVE=1`, `1d6b:0104` active), then parked cleanly back in ABL fastboot (`18d1:d00d` Dev 038) via `/sbin/reboot-bootloader 2`.
- **Part B — Debian `trixie` UI Rootfs & Live `phoc -S` on `/dev/dri/card1` (`out/dist/debian-rootfs-ui-arm64.img`, `sha256: c46ce9c4cc06aec54e2eb95e555c057447d93441318bff4b5f35472e8ba07cb2`):**
  - Rebuilt `out/dist/debian-rootfs-ui-arm64.img` (`2,726,297,600` B, UUID `cd265c50-7091-4cad-8822-ed61187cd566`, adding `dbus-daemon`, `grim`, `libdrm-tests` to `cont38`/`cont39` lineage) with `/usr/local/bin/phoc` wrapper baking in: `XDG_RUNTIME_DIR=/run/user/0` creation (`0700`), `WLR_RENDERER=pixman` fallback when no Adreno/kgsl GPU is bound, `/dev/dri/card*` `DSI-*` connector detection (`WLR_DRM_DEVICES=/dev/dri/card1`, `WLR_BACKENDS=drm,libinput`, `WLR_LIBINPUT_NO_DEVICES=1`), `systemd-udevd` + `udevadm trigger`, and `/etc/phosh/phoc.ini` (`[output:DSI-1] scale = 2`).
  - Packed `out/dist/cont56/boot-debian-ui.img` (`sha256: 59447d9c62cfeff0d1120dcd627a6aca2c0afe9065709d5f8d98432ca6bff216`) with pitch-fixed `Image` + `initramfs-accept.cpio.lz4` + `panic_on_no_udc=1 oops=panic panic=600 no_autorender debian_url=http://172.16.42.2:8081/debian-rootfs-ui-arm64.img`, paired with unchanged `vendor_boot-k.img`.
  - Booted at **`16:08:44Z` (`17:08:44 CET`)**: `HTTP TRANSFER_DONE` (`2,726,297,600` B) at `t=122.9 s`, Debian PID 1 (`Debian GNU/Linux 13 (trixie)`) verified at `t=134.8 s`.
  - **Live `phoc` DRM verification (`out/dist/cont56/partB-shell.txt`, `partB-dmesg.txt`):**
    - `/dev/dri`: `card1`, `renderD128` (`msm` `1.13.0` on minor `1`); `/sys/class/drm/card1-DSI-1`: `connected` / `enabled` / `1080x2412`.
    - `phoc` (`PID 302`, `0.46.0-1`, `wlroots 0.18`) bound `/dev/dri/card1 (msm)` (`Found 2 DRM CRTCs`, `Found 8 DRM planes`, `WLR_RENDERER=pixman`, `Running compositor on wayland display 'wayland-0'`, `Found connector 'DSI-1'`, `1080x2412 @ 120.000 Hz (preferred)`, `Output 'DSI-1' added ('(null)'/'(null)'/'(null)'), 70mm x 155mm`, `Enabling shell mode`) — non-headless!
    - `modetest -M msm -p`: CRTC `91` active on `fb=95` (`1080x2412@120.00Hz`); DebugFS `/sys/kernel/debug/dri/1/framebuffer` confirms `phoc` `fb=94,95,96` (`XR24`, `pitch[0]=4320`, `size=10420224`) and `sspp_8` `0x24` = `000010e0` (`4320`).
    - Mounted `tmpfs` at `/dev/shm` and captured real Wayland compositor screenshot via `grim`: `out/dist/cont56/partB-phoc-screenshot.png` (`1080x2412` RGB PNG, `9,655` B, `sha256: 90601f27b1fe41d2c57b52c18096db2fe438a396aad7c2a4544f3faccaf8bc5`).
  - **Remaining gaps for `keel`/`deck` (`phosh`) full panel UI:** (1) bake `/dev/shm` `tmpfs` mount into Debian `/init` (required for `wl_shm` / `wlr_keyboard` keymap & `grim`/`phosh` buffers) and fix `seatd -u root -g root`, (2) launch `systemd` PID 1 / `phosh-session` (`phosh`/`deck` + `squeekboard`/`rudder` client instead of bare `phoc -S`), (3) enable touchscreen input driver/DT (`event0..2` currently only `pmic_pwrkey`, `pmic_resin`, `gpio-keys`), (4) enable Adreno 730 GPU (`a730_sqe.fw` / `kgsl` DT + `freedreno` Mesa) for `dmabuf`/GL instead of `pixman`, and (5) package `omnipha/keel`, `omnipha/deck`, `omnipha/rudder` `.deb`s in an Omnipha APT repo.

## 52. `cont57` (Issue #13) — DSC PPS Sync + `INTF_CONFIG2` Cleanup + Live `phoc`/`phosh`/`squeekboard` UI on `/dev/dri/card1` (2026-12-09)

- **Root-Cause Findings from `cont56` Hardware Register Dumps & MISR Inspection:**
  1. **Panel <-> DPU DSC 1.2 PPS mismatch (`panel-samsung-s6e3hc3.c`, `dsi_host.c`):** `panel-samsung-s6e3hc3.c` transmits the stock Oplus `21631` 89-byte `0x9e` PPS (`first_line_bpg_offset=14`, `initial_dec_delay=571`, `scale_increment_interval=821`, `nfl_bpg_offset=820`), whereas `dsi_populate_dsc_params()` in `drivers/gpu/drm/msm/dsi/dsi_host.c` unconditionally ran `drm_dsc_setup_rc_params(dsc, DRM_DSC_1_1_PRE_SCR)` (`first_line_bpg_offset=12`), programming `dce_0_0_enc` / `dce_0_1_enc` with mismatched values (`0x020e0200` / `dec_delay=526`, `0x00070378` / `scale_inc=888`, `0x0000000c` / `first_line_bpg=12`, `0x02d402bf` / `nfl_bpg=703`).
  2. **Stale ABL bits in `INTF_CONFIG2` (`dpu_hw_intf.c`):** `dpu_hw_intf_program_intf_cmd_cfg()` performed a read-modify-write on `INTF_CONFIG2`, preserving bootloader bits (`0x00001111`, notably `BIT(4) INTF_CFG2_DATA_HCTL_EN` with `DISPLAY_DATA_HCTL=0` / `ACTIVE_DATA_HCTL=0` and stale `BIT(8)`).
  3. **CRTC LM MISR behavior (`dpu_crtc.c`):** `dpu_crtc_get_lm_crc()` left `u32 crcs[CRTC_DUAL_MIXERS]` uninitialized on stack; under idle `phoc` in `cont56`, `lm_0` held `0x3384944f` while `lm_1` varied on consecutive reads.
- **Minimal Kernel Fixes:**
  - `drivers/gpu/drm/panel/panel-samsung-s6e3hc3.c`: set `ctx->dsc.first_line_bpg_offset = 14;` to match byte 27 (`0x0e`) of the panel `0x9e` PPS payload.
  - `drivers/gpu/drm/msm/dsi/dsi_host.c`: preserve non-zero panel `dsc->first_line_bpg_offset` across `drm_dsc_setup_rc_params(dsc, DRM_DSC_1_1_PRE_SCR)` so `drm_dsc_compute_rc_parameters()` derives matching `nfl_bpg_offset`, `initial_dec_delay`, and `scale_increment_interval` for both `DSC_0` and `DSC_1`.
  - `drivers/gpu/drm/msm/disp/dpu1/dpu_hw_intf.c`: initialize `u32 intf_cfg2 = 0;` in `dpu_hw_intf_program_intf_cmd_cfg()` instead of preserving stale bootloader bits.
  - `drivers/gpu/drm/msm/disp/dpu1/dpu_crtc.c`: zero-initialize `u32 crcs[CRTC_DUAL_MIXERS] = { };` in `dpu_crtc_get_lm_crc()`.
- **UI Rootfs Updates (`out/dist/debian-rootfs-ui-arm64.img`, `2,726,297,600` B, `sha256: 50c8cafb0ac7bbdc02abe09eb8ba13e76f0e8770f7df25b4f93ce7b232210825`):**
  - Updated `/init` with a PID-1 respawn loop (`while true; do /bin/sh; sleep 1; done` instead of `exec /bin/sh`, preventing serial EOF/syntax exits from triggering `panic=600`), added `tmpfs` mount on `/dev/shm` (`mode=1777`), generated `/etc/machine-id` via `dbus-uuidgen`, started `dbus-daemon --system --fork --nopidfile`, fixed `seatd -u root -g root` (both in `/init` and `/usr/local/bin/phoc`), and added `/usr/local/bin/gt2pro-phosh-child` launched from `/usr/local/bin/gt2pro-phoc-start` (`dbus-run-session -- /usr/local/bin/phoc -v -S -E "/usr/local/bin/gt2pro-phosh-child"` with `LIBGL_ALWAYS_SOFTWARE=1`, `GSK_RENDERER=cairo`, `squeekboard`, and `/usr/libexec/phosh`).
- **Build, Flash & Device-Side Hardware Verification (`out/dist/cont57/`):**
  - Built `out/arch/arm64/boot/Image` + packed `out/dist/cont57/boot-debian-ui.img` (`sha256: 5499943c08acd23f7bbfbc22c4f4b691bcabe8ed993ee6d0c025d069b9cfaadf`, keeping `panic_on_no_udc=1 oops=panic panic=600`), flashed `boot_a` (`1.018 s`) + unchanged `out/dist/cont52/vendor_boot-k.img` (`0.768 s`), `set_active a`, `reboot` at **`16:39:03Z` (`17:39:03 CET`)**.
  - `HTTP TRANSFER_DONE` (`2,726,297,600` B) at `t=123.0 s`; `/dev/dri/card1` (`msm 1.13.0`), `card1-DSI-1` (`connected` / `enabled` / `1080x2412` @ `120.000 Hz`), `seatd` (`seat0`, `root:root`), `phoc` (`PID 304`, `pixman`), `phosh` (`PID 321`, `Phosh ready after 0.31s`), and `squeekboard` (`PID 324`) all running live. Zero DPU/DSI/IOMMU/underrun errors in `live-dmesg.txt` (`probe of ae94000.dsi.0 with driver panel-samsung-s6e3hc3 returned 0 after 333367 usecs`).
  - **Live DPU/DSI/DSC register snapshot (`out/dist/cont57/kms-dump.txt`, `sha256: abe2d384...`):**
    - `dce_0_0_enc` == `dce_0_1_enc`: `0x40 = 0x023b0200` (`dec_delay=571`, `xmit_delay=512`), `0x48 = 0x00070335` (`scale_dec=7`, `scale_inc=821`), `0x4c = 0x0000000e` (`first_line_bpg=14`), `0x50 = 0x02d40334` (`slice_bpg=724`, `nfl_bpg=820`) — exact match with panel `0x9e` PPS.
    - `intf_1 0x60` (`INTF_CONFIG2`): **`0x00001001`** (`DATABUS_WIDEN | DCE_DATA_COMPRESS`; stale `BIT(4)`/`BIT(8)` cleared).
    - `sspp_8 0x24` (`SSPP_SRC_YSTRIDE0`): **`0x000010e0`** (`4320`), `ctl_0 0xfc` = `0x1`, `lm_0` & `lm_1` `540x2412` -> `DSC_0` & `DSC_1`.
  - **Live MISR / CRC verification (`out/dist/cont57/debugfs-probe.txt`, `sha256: 56515747...`):**
    - `crtc-0/crc` (`lm` mode, 8 consecutive frames `0x2168..0x216f`): **`lm_0 = 0xf2e54134`**, **`lm_1 = 0xb0bdca23`** — **both mixer halves 100% stable** across all 8 frames (random `lm_1` variation gone).
    - `crtc-0/crc` (`encoder` mode on `INTF_1` post-DSC merge, 8 consecutive frames `0x2172..0x2179`): **`0x817bb2f7`** — **100% deterministic and stable** across all 8 frames.
  - **Compositor screenshot (`out/dist/cont57/ui-screenshot.png`, `1080x2412` RGB, `29,254` B, `sha256: 3b6af6c2...`):** captures the rendered Phosh lockscreen (`23:14`, `Saturday, January 3`, `Slide up to unlock`) on `DSI-1`. Note: physical panel appearance of the right DSC slice on glass is optical-only; all device-side mixer/DSC/interface pipelines report aligned PPS and stable CRCs, and the unit remains booted live on Debian UI (`1d6b:0104` Dev `041`).

## 53. `cont58` (Issues #13 / #14) — Exact DSC 1.2 RC Params (`DRM_DSC_1_2_444`), Native `keel`/`deck`/`rudder` `0.59.0` `.deb`s & SSH-over-USB-C (2026-12-09)

- **Root-Cause Verification of `cont57` Scanline Bands:**
  - Inspected `out/dist/cont57/owner-photo-lockscreen-1751.jpg` against `out/dist/cont57/ui-screenshot.png` and `out/dist/cont58/baseline-grim.png` (`1080x2412`, framebuffer diff bbox `(509, 1073, 768, 2291)` covering clock digits `23:14` -> `23:29` only): compositor framebuffers are 100% clean (zero blue bands). `dpu_plane_atomic_check()` calls `drm_plane_enable_fb_damage_clips()`, with zero damage-clip consumers in `drivers/gpu/drm/msm/` (`Plane 43` scans full `1080x2412`), and `DSI_STATUS=0` / `DSI_FIFO_STATUS=0x11111010` show zero TE/underrun errors.
  - Register comparison against the stock Oplus `0x9e` PPS (`out/dist/cont57/kms-dump.txt`) pinpointed 6 mismatched RC ranges (`range[0]` `max_qp` `4` vs `8`; `range[10..14]`): `dsi_populate_dsc_params()` in `drivers/gpu/drm/msm/dsi/dsi_host.c` still called `drm_dsc_setup_rc_params(dsc, DRM_DSC_1_1_PRE_SCR)` even though the `S6E3HC3` panel runs DSC 1.2 4:4:4 (`dsc_version_minor = 2`). That localized DSC RC mismatch produced the quantized noise bands strictly inside active `540 x 36` DSC slices where UI glyphs raised block bit-rate.
- **Kernel Fix (`drivers/gpu/drm/msm/dsi/dsi_host.c`):**
  - Updated `dsi_populate_dsc_params()` (`L1911-1927`) to select `DRM_DSC_1_2_444` when `dsc->dsc_version_minor >= 2 && !dsc->native_422 && !dsc->native_420` (while preserving panel `first_line_bpg_offset = 14`).
  - Built `out/arch/arm64/boot/Image`, packed `out/dist/cont58/boot-dsc12-rc.img` (`sha256: 9be66404301b3cb84008855a66be1f3df080c6aca2e7c87329ac100db76e4421`, keeping `panic_on_no_udc=1 oops=panic panic=600`), flashed `boot_a` + unchanged `out/dist/cont52/vendor_boot-k.img` (`set_active a`), and verified:
    - **Run 1 (`16:57:21Z`, unchanged trixie UI rootfs, `out/dist/cont58/kms-dump-run1.txt`):** `dce_0_0_enc == dce_0_1_enc`: `0x78=0x00729480`, `0x7c=0x00739ce7`, **`0x80=0x0106a529`**, **`0x84=0x00b52508`**, `0x88=0x00e6b16b`, **`0x8c=0x01183dee`**, `0x90=0x3cf80002`, `0x94=0x36e38e3a`, `0x98=0x34d34d36` (**100% bit-for-bit match across all 89 bytes of panel `0x9e` PPS**); `intf_1 0x60=0x00001001`; `lm_0 = 0xf0a3656e`, `lm_1 = 0x6c8250dc` (`8/8` frames); `encoder` (`INTF_1`) `0xddb55ab9` (`8/8` frames); zero DPU/DSI/IOMMU/underrun errors. Owner photo `out/dist/cont58/owner-photo-1801-clean.jpg` (`17:01Z`) confirmed zero scanline/band artifacts on glass.
- **Run 2 — Native `keel`/`deck`/`rudder` `0.59.0` + SSH (`19:17:10Z`, `out/dist/cont58/`):**
  - Preserved `trixie` fallback at `out/dist/debian-rootfs-ui-trixie-fallback-arm64.img` (`sha256: 50c8cafb0ac7bbdc02abe09eb8ba13e76f0e8770f7df25b4f93ce7b232210825`).
  - Built native `arm64` `.deb`s from `~/github_repos/{keel,deck,rudder}` (`v0.59.0`, Debian `forky` unshare chroot; `keel` with `pkg.phoc.embedwlroots` for Phoc's patched `wlroots 0.20.2`; `.deb` artifacts archived under `out/dist/cont58/debs/`), installed into `out/dist/debian-rootfs-ui-arm64.img` (`2,147,483,648` B, `sha256: 080723086b9a7157a3a7d68ac5b721b828c8b0d065821db85468358251a28e6a`) alongside `gnome-settings-daemon-common 51.0-2` and `openssh-server 1:10.6p2-1` (`ListenAddress 172.16.42.1`, key-only root auth for `vmware007-flash`).
  - Cold-booted (`19:17:10Z`, `current-slot: a`, `slot-retry-count:a: 7`, HTTP transfer `t=97.7s`): **SSH round-trip passed on Attempt 1 (`t=109.8s`, `uid=0`, rw `/`)**, `Phoc 0.59.0` (`PID 296`), `Phosh 0.59.0` (`PID 314`, `Phosh ready after 1.05s`), and `Stevia 0.59.0` (`PID 317`) running live on `/dev/dri/card1` (`DSI-1` `1080x2412@120Hz`, `pitch[0]=4320`, `pixman`, `seatd`), `CRC_LM` (`10/10`: `0xff440ce0 0xe4337e44`), `CRC_ENCODER` (`10/10`: `0x0f89626f`), zero DPU/DSI/IOMMU/underrun errors in `dmesg-native.txt`, `ui-native-screenshot.png` (`27K`), `core_irq` active, stable > `215 s`.

## 54. `cont60` (Issue #12) — WLAN (`WCN6855` `ath11k_pci`) & Bluetooth (`hci_uart_qca`) Bring-Up on `RMX3300` (2026-12-09)

- **Defconfig (`arch/arm64/configs/omnipha_sm8450_defconfig`):**
  - Enabled PCIe & power-sequencing stack (`CONFIG_PCI=y`, `CONFIG_PCIEPORTBUS=y`, `CONFIG_PCI_MSI=y`, `CONFIG_PCIE_QCOM=y`, `CONFIG_PHY_QCOM_QMP_PCIE=y`, `CONFIG_POWER_SEQUENCING_QCOM_WCN=y`, `CONFIG_MHI_BUS=y`, `CONFIG_QRTR=y`, `CONFIG_QRTR_MHI=y`, `CONFIG_CFG80211=y`, `CONFIG_MAC80211=y`, `CONFIG_WLAN=y`, `CONFIG_WLAN_VENDOR_ATH=y`, `CONFIG_BT=y`, `CONFIG_BT_HCIUART_QCA=y`, `CONFIG_FW_LOADER_COMPRESS=y`, `CONFIG_FW_LOADER_COMPRESS_ZSTD=y`) and built `CONFIG_PCI_PWRCTRL_PWRSEQ=m`, `CONFIG_ATH11K=m`, `CONFIG_ATH11K_PCI=m`, `CONFIG_BT_QCA=m`, `CONFIG_BT_HCIUART=m` so modules load cleanly once Debian `/lib/firmware` is mounted after `switch_root`.
- **Devicetree (`arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts` & `t21l_combined.dtb`):**
  - Added `serial1 = &uart20;`, `wcn6855_pmu` (`qcom,wcn6855-pmu`, `tlmm` GPIOs `80`/`81`/`82`/`204` + RMX3300 PMIC rails `pm8350_s10`/`s11`/`s12`, `pm8350c_s1`, `pmr735a_s1`/`s2`/`s3`/`l1..l7`, `pm8350_l5`/`l6`), `&pcie0` (`max-link-speed = <2>`, `/delete-property/ msi-map`, `/delete-property/ msi-map-mask`), `&pcie0_phy`, `&pcieport0 { wifi@0 }`, `&qupv3_id_2`, and `&uart20 { bluetooth }`.
  - In `t21l_combined.dts` (`out/dist/cont60/vendor_boot-l2.img`), converted `interconnect@0` (`clk_virt`) and `interconnect@16c0000` (`pcie_noc`) to mainline `#interconnect-cells = <2>`, matched `intc`'s `0` `#address-cells` in `interrupt-map`, and omitted `msi-map`/`msi-map-mask` so `pcie-designware-host` uses DesignWare iMSI-RX (`msi0..msi7` = `GIC_SPI 141..148`).
- **Rootfs (`out/dist/debian-rootfs-ui-arm64.img`, host-local, no blobs committed to git):**
  - Installed `7.3.0-g8a4781a21202-dirty` stripped kernel modules (`19M`), host-staged `ath11k/WCN6855/hw2.{0,1}` + `qca/*` firmware (`13M`), and `arm64` `.deb` packages (`iw`, `rfkill`, `kmod`, `wpasupplicant`, `wireless-regdb`, `bluez`).
- **Verification on `b45e5986` (`out/dist/cont60/`, Run 2 at `19:59:15Z`, `GADGET_UP t=7s`, `SSH_UP t=110s`):**
  - **Run 1 (`vendor_boot-l.img` with `msi-map` -> `&gic_its`):** `Bluetooth: hci0` completed QCA setup + LE scan, PCIe Gen 2 x1 enumerated `0000:01:00.0` (`17cb:1103` / `17cb:0108`), `ath11k_pci` failed `failed to enable msi: -22` (`gic_its` unavailable / `interrupt-map` `#address-cells` mismatch).
  - **Run 2 (`vendor_boot-l2.img`, DW iMSI-RX):** Zero GIC warnings; `ath11k_pci` allocated `32` MSIs (`DW-PCI-MSI-0000:01:00.0`, IRQ `150..174`), probed `wcn6855 hw2.1` (`fw_build_id WLAN.HSP.1.1-03125-QCAHSPSWPL_V1_V2_SILICONZ_LITE-3.6510.41`), registered `wlp1s0` (renamed from `wlan0`), and **`iw dev wlp1s0 scan` returned `14` APs** (`2412–2472 MHz`, `-50` to `-74 dBm`). Simultaneous `hci0` BT setup (`BTFW.HSP.2.1.0-00660-USB_UART_PATCHZ-6`, `btmgmt public-addr` -> `power on` -> `le on` -> `btmgmt find` BLE scan) and native `keel`/`deck`/`rudder` UI remained live and stable.

## 55. `cont61` / `cont62` (Issue #16) — Synaptics S3908 Touchscreen Bring-Up & Evdev/Libinput Verification on `RMX3300` (2026-12-09)

- **Driver (`drivers/input/touchscreen/synaptics_s3908.c`, `Kconfig`, `Makefile`) & Defconfig (`arch/arm64/configs/omnipha_sm8450_defconfig`):**
  - Added `drivers/input/touchscreen/synaptics_s3908.c` (`compatible = "syna,s3908"`, `synaptics-tcm`) with `CONFIG_TOUCHSCREEN_SYNAPTICS_S3908=y` built-in (initramfs loads no modules).
- **Devicetree (`arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts` & `out/dist/cont61/t21m_combined.dtb`):**
  - Enabled `&qup_i2c4_data_clk` (`drive-strength = <2>; bias-pull-up;`), `&gpi_dma0`, and `&i2c4` (`990000.i2c`, `clock-frequency = <400000>; status = "okay";`), adding `touchscreen@4b` (`compatible = "syna,s3908"`, `reg = <0x4b>`, `interrupt-parent = <&tlmm>`, `interrupts = <21 IRQ_TYPE_LEVEL_LOW>`, `reset-gpios = <&tlmm 20 GPIO_ACTIVE_LOW>`, `vdd-supply = <&pm8350c_l3>`, `vcc-supply = <&pm8450_l4>`, `pinctrl-0 = <&ts_int_active &ts_reset_active>` on `gpio21`/`gpio20`).
- **Verification on `b45e5986` (`out/dist/cont61/probe-run4-touch.txt` & live device SSH `172.16.42.1`):**
  - `dmesg` (`run4` / live `#10`): `synaptics-tcm 5-004b: Synaptics TCM s3908-15.0.0 v1 mode 1`, `App fw v1.0 (AB172015) status 0 max 5759x12863`, `input: Synaptics TCM Oncell Touchscreen as /devices/platform/soc/9c0000.geniqup-ml/990000.i2c-ml/i2c-5/5-004b/input/input2`, `probe of 5-004b with driver synaptics-tcm returned 0 after 148972 usecs` (`157606 usecs` on live boot `#10`).
  - `/dev/input/event2` (`udevadm` & evdev ioctls): `ID_INPUT=1`, `ID_INPUT_TOUCHSCREEN=1`, `ID_BUS=i2c`, `ID_PATH=platform-990000.i2c-ml`, `INPUT_PROP_DIRECT`, `EV_SYN`/`EV_KEY`/`EV_ABS`, `ABS_MT_SLOT` `0..9`, `ABS_MT_POSITION_X` `0..5759`, `ABS_MT_POSITION_Y` `0..12863` (matches `1080x2412` display aspect at `16/3` subpixel scale), `ABS_MT_TOUCH_MAJOR`/`MINOR`/`PRESSURE` `0..255`.
  - `/proc/interrupts`: IRQ `140` (`msmgpio 21 Level synaptics_tcm_report`) count `10` (`run4`) / `11` (live idle `#10`, `gpio20` `out high`, `gpio21` `in high`).
  - `phoc` (`PID 5275`, `libinput.so.10.13.0`) holds `/dev/input/event2` open on fd `25`; `libinput_udev_assign_seat("seat0")` enumerates `event2` (`Synaptics TCM Oncell Touchscreen`) with `LIBINPUT_DEVICE_CAP_TOUCH = 1` (`touch_count = 10`).
  - Open item (requires human physical touch): live `ABS_MT_POSITION_X`/`Y` tap transcript and touch-unlock of the Phosh lockscreen.







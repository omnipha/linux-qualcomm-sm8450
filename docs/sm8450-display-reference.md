# SM8450 Native Display & Reference Architecture (`realme GT 2 Pro`, `RMX3300`/`RMX3301`)

This document cross-checks our mainline `v7.3` SM8450 display stack against the proven SM8450 mainline port **`aaronsb/sm-x800-linux`** (Samsung Galaxy Tab S8+, native `DRM_MSM` + DSI + DSC + Adreno 730 proven), the downstream Qualcomm/Xiaomi reference **`aospa-cupid/vendor_qcom_proprietary`** (`display-devicetree/`), mainline **`sm8450.dtsi`** / **`sm8450-hdk.dts`**, and our extracted `RMX3300` stock DT/DTBO (`out/dist/test20/t20_mainline.dts` and stock DTBO overlay `dtbo_ferrari`).

## Reference Sources & Exact Commits

| Source | Commit / Base | Relevant Files |
|---|---|---|
| [`aaronsb/sm-x800-linux`](https://github.com/aaronsb/sm-x800-linux) | `6f32485482581692135eb50867a395a82d5d76fb` | `docs/08-native-display.md`, `docs/07-input-and-wireless.md`, `pmaports-overlay/device/testing/linux-postmarketos-qcom-sm8450/panel-samsung-s6tuum1.c`, `sm8450.config`, `sm8450-samsung-gts8pwifi.dts` |
| [`aospa-cupid/vendor_qcom_proprietary`](https://github.com/aospa-cupid/vendor_qcom_proprietary) | `02e30cfc070639e76d0c19fc1834c6c75acb7edc` | `display-devicetree/display/waipio-sde.dtsi`, `waipio-sde-common.dtsi`, `waipio-sde-display.dtsi`, `waipio-sde-display-mtp.dtsi`, `cupid-sde-display-mtp.dtsi` |
| Mainline `linux-7.3` | `7bce4cd95` (vanilla `v7.3`) | `arch/arm64/boot/dts/qcom/sm8450.dtsi`, `arch/arm64/boot/dts/qcom/sm8450-hdk.dts`, `drivers/gpu/drm/msm/disp/dpu1/dpu_encoder.c`, `drivers/gpu/drm/msm/dsi/dsi_host.c` |
| Our board DT / panel / stock DTBO | Current `main` | `arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts`, `drivers/gpu/drm/panel/panel-samsung-s6e3hc3.c`, `out/dist/test20/t20_mainline.dts`, extracted DTBO `qcom,mdss_dsi_oplus21631_samsung_1440_3216_dsc_cmd_t0` |

---

## 1. Device-Tree Diff: `sm8450-realme-gt2pro.dts` vs `sm8450.dtsi` + `sm8450-hdk.dts` (and Stock / Xiaomi Reference)

When `arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts` is compiled on top of `sm8450.dtsi`, it inherits the upstream `dispcc`, `mdss`, `mdss_mdp`, `mdss_dsi0`, and `mdss_dsi0_phy` definitions. By contrast, stock-derived test DTs such as `out/dist/test20/t20_mainline.dts` used downstream `qcom,mdss_*` / `qcom,waipio-*` bindings and omitted several mainline properties.

### 1.1 Mainline SoC Display Properties (`sm8450.dtsi`) vs `sm8450-realme-gt2pro.dts` & `sm8450-hdk.dts`

| Node / Property | `sm8450.dtsi` Baseline | `sm8450-hdk.dts` / `sm8450-samsung-gts8pwifi.dts` | `sm8450-realme-gt2pro.dts` Status | Notes / Cross-Check (`aospa-cupid`, `t20_mainline.dts`) |
|---|---|---|---|---|
| `&dispcc` (`clock-controller@af00000`) | 16 clocks (`RPMH_CXO_CLK`, `RPMH_CXO_CLK_A`, `GCC_DISP_AHB_CLK`, `sleep_clk`, `mdss_dsi{0,1}_phy` byte/pixel PLLs, `usb_1_qmpphy` DP clocks, DP placeholders); `power-domains = <&rpmhpd RPMHPD_MMCX>`; `required-opps = <&rpmhpd_opp_low_svs>`; no `status = "disabled"` | Enabled by default in `hdk`; explicit `status = "okay"` in `gts8pwifi` | Explicit `status = "okay"` (L621–623); also `dtbo-stubs` has `clock_dispcc: stub-clock-dispcc {}` | Downstream `waipio-sde-display.dtsi` / `t20_mainline.dts` uses `clock_dispcc` and warns `dispcc sync_state()` drops clocks if MDSS stays deferred |
| `&mdss` (`display-subsystem@ae00000`) clocks & resets | `clocks = DISP_CC_MDSS_AHB_CLK`, `GCC_DISP_HF_AXI_CLK`, `GCC_DISP_SF_AXI_CLK`, `DISP_CC_MDSS_MDP_CLK`; `resets = <&dispcc DISP_CC_MDSS_CORE_BCR>` | Inherited (`status = "okay"`) | Inherited (`status = "okay"`, L625–627) | `t20_mainline.dts` put clocks directly on `qcom,mdss_mdp@ae00000` using 9 downstream names (`gcc_iface`, `gcc_bus`, `gcc_nrt_bus`, `iface_clk`, `branch_clk`, `core_clk`, `vsync_clk`, `lut_clk`, `rot_clk`) |
| `&mdss` `power-domains` | `<&dispcc MDSS_GDSC>` | Inherited | Inherited | Matches `waipio-sde-display.dtsi` `mdss_gdsc` |
| `&mdss` `interconnects` | `mdp0-mem` & `mdp1-mem`: `<&mmss_noc MASTER_MDP_DISP 0 &mc_virt SLAVE_EBI1_DISP 0>`; `cpu-cfg`: `<&gem_noc MASTER_APPSS_PROC QCOM_ICC_TAG_ACTIVE_ONLY &config_noc SLAVE_DISPLAY_CFG QCOM_ICC_TAG_ACTIVE_ONLY>` | Inherited | Inherited (all 4 NOCs required: `mmss_noc`, `mc_virt`, `gem_noc`, `config_noc`) | Downstream `t20_mainline.dts` / `waipio-sde-display.dtsi` names 4 paths (`qcom,sde-data-bus0`, `qcom,sde-data-bus1`, `qcom,sde-ebi-bus`, `qcom,sde-reg-bus`); `aospa-cupid` `waipio-sde.dtsi` matches SM8450 hardware |
| `&mdss` `iommus` | `<&apps_smmu 0x2800 0x402>` | Inherited (plus `gts8pwifi` notes `arm-smmu.disable_bypass=0` if legacy SMMU bypass needed) | Inherited; **requires `apps_smmu` enabled/stable** (`msm_kms_init_vm()` fails `-ENODEV` without IOMMU) | Matches downstream `qcom,sde-secure-sid-mask = <0x2801 0x2c01>` in `t20_mainline.dts` L17893 (`0x2800` stream ID) |
| `&mdss_mdp` (`display-controller@ae01000`) clocks | `bus` (`GCC_DISP_HF_AXI_CLK`), `nrt_bus` (`GCC_DISP_SF_AXI_CLK`), `iface` (`DISP_CC_MDSS_AHB_CLK`), `lut` (`DISP_CC_MDSS_MDP_LUT_CLK`), `core` (`DISP_CC_MDSS_MDP_CLK`), `vsync` (`DISP_CC_MDSS_VSYNC_CLK`) | Inherited | Explicit `status = "okay"` (L629–631) | Inherited cleanly from `sm8450.dtsi` |
| `&mdss_mdp` `assigned-clocks` / `assigned-clock-rates` | `assigned-clocks = <&dispcc DISP_CC_MDSS_VSYNC_CLK>`; `assigned-clock-rates = <19200000>` | Inherited | Inherited | Downstream uses `clock-rate` array on `qcom,mdss_mdp` (L17889) |
| `&mdss_mdp` `operating-points-v2` & `power-domains` | `operating-points-v2 = <&mdp_opp_table>` (172 / 200 / 325 / 375 / 500 MHz -> `rpmhpd_opp_low_svs_d1` .. `nom`); `power-domains = <&rpmhpd RPMHPD_MMCX>` | Inherited | Inherited (`qcom-rpmhpd` proven safe in cont41) | `t20_mainline.dts` omitted `operating-points-v2` (`mdp_opp_table`) and used `mmcx-supply` instead of `power-domains = <&rpmhpd RPMHPD_MMCX>` |
| `&mdss_dsi0` (`dsi@ae94000`) clocks & `assigned-clocks` | 6 clocks (`byte`, `byte_intf`, `pixel`, `core`, `iface`, `bus`); `assigned-clocks = <&dispcc DISP_CC_MDSS_BYTE0_CLK_SRC>`, `<&dispcc DISP_CC_MDSS_PCLK0_CLK_SRC>`; `assigned-clock-parents = <&mdss_dsi0_phy DSI_BYTE_PLL_CLK>`, `<&mdss_dsi0_phy DSI_PIXEL_PLL_CLK>` | Inherited (`status = "okay"`) | Inherited (`status = "okay"`, L633–658) | `t20_mainline.dts` `qcom,mdss_dsi_ctrl0` L18127 used 7 downstream clock names and had no `assigned-clock-parents` |
| `&mdss_dsi0` `operating-points-v2`, `power-domains`, `vdda-supply` | `operating-points-v2 = <&mdss_dsi_opp_table>` (187.5 / 300 / 358 MHz); `power-domains = <&rpmhpd RPMHPD_MMCX>` | `hdk` & `gts8pwifi`: `vdda-supply = <&vreg_l6b_1p2>` | `vdda-supply = <&pm8350_l6>` (1.2 V, L332–337, L634) | Rail matches `hdk`/`gts8pwifi` (`L6B` = `pm8350_l6`, 1.2 V) and `aospa-cupid` (`waipio-sde-display-mtp.dtsi` `vdda-1p2-supply`) |
| `&mdss_dsi0_phy` (`phy@ae94400`) clocks & `vdds-supply` | `clocks = <&dispcc DISP_CC_MDSS_AHB_CLK>`, `<&rpmhcc RPMH_CXO_CLK>` (`"iface"`, `"ref"`) | `hdk` & `gts8pwifi`: `vdds-supply = <&vreg_l5b_0p88>` (0.88 V) | `vdds-supply = <&pm8350_l5>` (`880000..912000` uV, L325–330, L665–668) | Rail matches `hdk`/`gts8pwifi` (`L5B` = `pm8350_l5`) and `aospa-cupid` (`vdda-0p9-supply`); `t20_mainline.dts` had 0xD6D80 (0.88 V) on `mdss_dsi_phy0` |
| `&mdss_dp0` & `&mdss_dp0_out` | `displayport-controller@ae90000`, `operating-points-v2 = <&dp_opp_table>`, `power-domains = <&rpmhpd RPMHPD_MMCX>` | Enabled in `hdk` (L735–741); disabled in `gts8pwifi` | Disabled (`dtbo-stubs` has `sde_dp: stub-sde-dp {}`) | Not needed for panel bring-up; uses USB-C QMP PHY |
| `&gpu` (`gpu@3d00000`) & `gpu_zap_shader` | Defined in `sm8450.dtsi` L2427/2448 (`disabled`) | Enabled in `hdk` (`a730_zap.mbn`, L644–650) and `gts8pwifi` (`a730_zap.mdt`, L1972–1978) | **Missing / disabled** (only `msm_gpu: stub-msm-gpu {}` at L212) | Required later for Adreno 730 3D acceleration (`kmscube` / compositors); KMS modesetting works without GPU via `DPU` + `drm_msm` |
| `reserved-memory` (ramoops vs splash) | Base placeholders in `sm8450.dtsi` | `gts8pwifi`: `framebuffer@e1000000` / simple-framebuffer handover (`2800x1752`) | `ramoops@e8000000` (`0x280000` bytes, L139–146); no `simple-framebuffer` in `gt2pro.dts` | Stock DTBO `fragment@98`/`99` defines `disp_rdump_region@e1000000` (`0xb8000000 0x800000`), `splash_region`, `demura_region_{0,1}` |
| `aliases` (`serial1 = &uart20`) | N/A (board-level) | `hdk` (L28–29) & `gts8pwifi` (L63–64): `serial0 = &uart7; serial1 = &uart20;` | **Missing `serial1 = &uart20;`** (only `serial0 = &uart7;` at L57–59) | Stock `t20_mainline.dts` L423 maps `hsuart0` to `/soc/qcom,qup_uart@894000` (`&uart20`). Without `serialN` alias, enabling `&uart20` fails probe with `-19` (`-ENODEV`) and blocks interconnect `sync_state()` |

### 1.2 Panel Rails & GPIOs Cross-Check (`cupid-sde-display-mtp.dtsi` / `dtbo_ferrari.dts` vs `gt2pro.dts`)

- **`vddio-supply` (1.8 V):** `<&pm8350c_l12>` (`L12C`, `1800000` uV) — matches `aospa-cupid` `L12C` and `dtbo_ferrari` `L12C` / `1800000` uV.
- **`vci-supply` (3.0 V):** `<&pm8350c_l13>` (`L13C`, `3000000` uV) — matches `aospa-cupid` `L13C` and `dtbo_ferrari` `L13C` / `3000000` uV (`0x2dc6c0`).
- **`extvdd-supply` (1.2 V):** `<&pm8350b_l1>` (`L1D`, `1200000` uV) — matches `dtbo_ferrari` `dsi_panel_pwr_supply_extvdd` (`0x124f80`, L13483–13490) and `L1D` alias (L4450). *(Xiaomi `cupid` does not wire `extvdd`.)*
- **`avdd-supply` (5.5 V, TLMM `gpio64`):** `sm8450-realme-gt2pro.dts` L112–124 defines `display_panel_avdd: display-panel-avdd-regulator` (`compatible = "regulator-fixed"`, `gpio = <&tlmm 64 GPIO_ACTIVE_HIGH>`, `regulator-boot-on`, `pinctrl-0 = <&display_panel_avdd_default>`). Stock `dtbo_ferrari.dts` `fragment@98` L13543–13557 ALSO injects `display_gpio_regulator@1` (`regulator-name = "display_panel_avdd"`, `compatible = "qti-regulator-fixed"`, `gpio = <tlmm 0x40 0x0>`, `pinctrl-0 = <0x9b>`) targeting the same `gpio64` (`0x40`).
- **Observed DTBO collision note (hypothesis for `gpio64` `-517`):** Because `sm8450-realme-gt2pro.dts` includes both `display-panel-avdd-regulator` AND ABL merges `dtbo_ferrari` (unless DTBO application is skipped or stripped), verify at runtime whether ABL's merged DT contains a competing node or `display_panel_avdd_default` `output-high` pinctrl config (stock L13143–13158 has `output-high;` on `gpio64`, whereas `gt2pro.dts` L700–705 omits `output-high;`). Note also `CONFIG_GPIO_SHARED_PROXY=y` is enabled in our defconfig.

---

## 2. Panel Driver Diff: `panel-samsung-s6e3hc3.c` vs `panel-samsung-s6tuum1.c` (`sm-x800`)

| Dimension | `drivers/gpu/drm/panel/panel-samsung-s6e3hc3.c` (Our Tree) | `panel-samsung-s6tuum1.c` (`sm-x800-linux`) | Key Difference / Risk for `RMX3300` |
|---|---|---|---|
| **Mode Geometry & Pixel Clock** | `1080x2412@120Hz`, porches `HFP=64, HSYNC=8, HBP=50`, `VFP=2, VSYNC=2, VBP=8`, `clock = 349638` kHz, `70 x 155` mm (`s6e3hc3_fhd_120_mode`, L247–260) | `2800x1752@120Hz`, porches `64/64/48` (H), `48/64/48` (V), `clock = (2800+64+64+48)*(1752+48+64+48)*120/1000` (457644 kHz) | Both hardcode a single fixed 120 Hz mode. `dtbo_ferrari` confirms `1080x2412@120Hz` (`0x438 x 0x96c`, `0x78` Hz) is the primary mode on RMX3300 despite `1440_3216` in the DTBO node name |
| **Regulator Supplies** | 4 bulk supplies: `vddio`, `vci`, `extvdd`, `avdd` (`L30–35`) | Single `vdd` supply (`regulator-panel-ldo`) | `s6e3hc3` waits on `avdd` (`gpio64`); `-517` on `avdd` blocks panel probe |
| **Reset Polarity & Sequence** | DT: `reset-gpios = <&tlmm 3 GPIO_ACTIVE_LOW>`. Driver `L322`: `GPIOD_OUT_LOW`. `s6e3hc3_reset()` (`L42–49`): `0 -> 10ms -> 1 -> 5ms -> 0 -> 10ms` | DT: `reset-gpios = <&tlmm 0 GPIO_ACTIVE_HIGH>`. Driver `L304`: `GPIOD_OUT_HIGH`. `s6tuum1_reset()` (`L47–54`): `1 -> 10ms -> 0 -> 1ms -> 1 -> 10ms` | **Check active-low vs active-high semantics:** Stock `dtbo_ferrari.dts` L10397/10428 has `qcom,platform-reset-gpio = <tlmm 0x03 0x00>` (active HIGH `0x00`) and `qcom,mdss-dsi-reset-sequence = <1 10 0 5 1 10>`. In mainline with `GPIO_ACTIVE_LOW`, logical `0` deasserts reset (HIGH on wire) and logical `1` asserts reset (LOW on wire), so `0 -> 1 -> 0` produces `HIGH -> LOW -> HIGH`, matching stock electrical waveform — **however**, `s6e3hc3_prepare()` failure / `s6e3hc3_unprepare()` sets logical `1` (LOW on wire, holding panel in reset) |
| **TCON-Ready Wait** | None | `s6tuum1_wait_tcon_ready()` (`L66–86`): checks optional `tcon-rdy-gpios`, sleeps 200 ms + polls up to 300 ms | Stock `dtbo_ferrari.dts` has **no** `tcon-rdy` GPIO on `s6e3hc3`, only `qcom,mdss-dsi-init-delay-us = <1000>` (`0x3e8`, L10419). Not an Anapass TCON |
| **Command Mode: LP vs HS** | Unconditionally sets `dsi->mode_flags \|= MIPI_DSI_MODE_LPM` in `s6e3hc3_on()` (`L57`), `enable()` (`L227`), `disable()` (`L238`), `bl_update_status()` (`L282`), `probe()` (`L332`) | Explicit **HS mode** (`L100–106`): **never sets `MIPI_DSI_MODE_LPM`**. Comment states LP commands (r30–r32) wrote short commands briefly before TE died permanently before first frame | **High-priority risk on `s6e3hc3`:** `dtbo_ferrari.dts` L10468 mixes per-packet flag bytes (`0x00` vs `0x40`) inside `qcom,mdss-dsi-on-command` (note `0x9e` PPS, `0x9d 0x01`, `0x11`, `0x51`, `0x53 0x28`, `0x29` have byte3=`0x00`, while register-unlocked `0xb0`/`0xb9`/`0xc3` sequences have `0x40` and HBM/timing-switch states are `"dsi_hs_mode"`). If `s6e3hc3` stalls or drops TE after `avdd` is fixed, switching non-LP init commands to HS mode (clearing `MIPI_DSI_MODE_LPM` during `on`/`enable`) is a direct fix from `sm-x800` |
| **DSC Configuration** | DSC `1.2`, `10 bpc`, `8 bpp` (`8 << 4`), `slice_height = 36`, `slice_width = 540`, `slice_count = 2`, `block_pred_enable = true`, `MIPI_DSI_MODE_DSC_ALL_SLICES_IN_PKT` (`L332–351`) | DSC `1.1`, `8 bpc`, `8 bpp`, `slice_height = 12`, `slice_width = 1400`, `slice_count = 2` (`L335–340`) | `s6e3hc3` parameters match stock `dtbo_ferrari` `timing@fhd_sdc_120` (`qcom,mdss-dsc-version = 0x12`, `bpp = 8`, `bpc = 10`, `slice-width = 0x21c` = 540, `slice-height = 0x24` = 36, `slice-per-pkt = 2`, `encoders = 2`) |
| **PPS Packing & Delivery** | Does **not** call `drm_dsc_pps_payload_pack()` / `mipi_dsi_picture_parameter_set()`. Sends raw 89-byte DCS long write to `0x9e` + `0x9d 0x01` (`L60–73`), matching stock `dtbo_ferrari` L10468 | Also skips `drm_dsc_pps_payload_pack()` and sends raw `0x9e` DCS long write (`L121–139`) after proving standard MIPI PPS packet (`0x0A`) was ignored by Samsung DDIC (r30/r31) | Both Samsung DDICs require raw DCS `0x9e` rather than standard `mipi_dsi_picture_parameter_set()` (`0x0A`). Notice `dsi_host.c` still uses `ctx->dsc` on the DPU/DSI host side via `dsi_populate_dsc_params()` (`L1048`) |
| **Init Ordering & Post-On Writes** | `0x9e` PPS -> `0x9d 0x01` -> `0x11` (Sleep Out, 6 ms) -> `0xb9` blocks -> 121 ms -> `0xf2`/`0xcb`/`0x60`/`0xbd` -> TE `0x35 0x00` -> `0x2a`/`0x2b` -> `0xc3` -> `0xf6`/`0xf4`/`0xb1`/`0x63` -> `0x53 0x28` -> `0x55 0x00` -> `0x1f` (`L60–187`) | `0x11` (120 ms) -> `0xd3`/`0x98`/`0x60`/`0x78` -> `mipi_dsi_compression_mode` -> `0x9e` PPS -> `0x9a`/`0x79`/`0x86`/`0x5d` -> TE `0x35 0x00` -> `0x53 0x20` (`L107–151`) | `s6e3hc3_on()` reproduces stock `dtbo_ferrari.dts` L10468 (`0x9e` -> `0x9d 0x01` -> `0x11` -> 6 ms -> `0xb9` -> `121 ms` -> `0xf2`..`0x1f`, including `0x2a`/`0x2b` windowing at L123–124). `s6e3hc3.c` puts `0x29` Display On in `enable()` whereas stock issues backlight writes after on |
| **Backlight DBV Width & Endianness** | 12-bit (`max_brightness = 4095`, default `1024`), calls `mipi_dsi_dcs_set_display_brightness_large(dsi, brightness)` (big-endian 2-byte `0x51`, `L284`, `L297–298`) | 11-bit (`max_brightness = 0x7ff` = `2047`, default `0x5d8`), calls `mipi_dsi_dcs_set_display_brightness()` (little-endian `0x51`, `L259–280`) | Stock `dtbo_ferrari` L10384–10391 explicitly has `qcom,mdss-dsi-bl-inverted-dbv`, `min = 1`, `normal-max = 0x7ff` (2047), `max = 0xfff` (4095), `default = 0x190` (400). So big-endian `_large()` matches the `inverted-dbv` flag; **caveat:** values `> 2047` enter HBM range which in stock also toggles `0x53 0xe0` and gamma/ELVSS `0xbd`/`0x65` (L10521–10531) |
| **DSI Attach Pattern** | `devm_mipi_dsi_attach(dev, dsi)` (`L357`) | `mipi_dsi_attach(dsi)` (`L342`) with explicit `mipi_dsi_detach()` in `.remove` (`L354`) | Both valid in `7.3`; keep `devm_mipi_dsi_attach` unless probe deferral cleanup shows stale DSI registration |

---

## 3. Applying `sm-x800`’s Three Lessons & Auditing Unported Stock Panel Properties

### 3.1 The 3 `sm-x800` Bugs Mapped to `s6e3hc3` / `RMX3300`

1. **Bug (a) — DSC `num_dsc` Misframe -> 2×2 Tiled Image:**
   - **What `sm-x800` hit (`docs/08-native-display.md`):** On `next-20241220`, `dpu_encoder_use_dsc_merge()` returned false (`num_dsc = 1`) during an intermediate refactor, producing a **2×2 tiled / doubled image** plus 96 ms DPU commit timeouts (`vsync_wait`). Fixed upstream by commit **`b6090ffb30f3`** (`"drm/msm/dpu: fix dsc merge check"`).
   - **Status in our `linux-7.3` tree:** Inspected `drivers/gpu/drm/msm/disp/dpu1/dpu_encoder.c` L622–636: `dpu_encoder_use_dsc_merge()` **already includes** the fix (`return (num_dsc > 0) && (num_dsc > intf_count);`, counting `hw_dsc[i]` over `MAX_CHANNELS_PER_ENC`).
   - **Mapping to our `18:14` framebuffer doubling symptom:** Our earlier `18:14` `gt2fb` image doubling came from simplefb/manual framebuffer writes mismatched to bootloader scanout geometry (`1080` vs `1440` or tiled/stride mismatch), **not** the pre-`b6090ffb30f3` DPU bug. Still, once `DRM_MSM` + `panel-samsung-s6e3hc3` bind, verify via `dmesg` / `sys/kernel/debug/dri/*/kms` that DPU allocates `num_dsc = 2` on `intf_count = 1` (`dpu_encoder_use_dsc_merge() == true`), matching `s6e3hc3.c`'s `slice_width = 540` (`slice_count = 2` across `1080` px) and stock `qcom,mdss-dsc-encoders = <0x02>` / `qcom,display-topology = <1 1 1 2 2 1>`.

2. **Bug (b) — TCON-Ready Wait & LP-vs-HS Command Trap After Reset:**
   - **What `sm-x800` hit (`docs/08-native-display.md`, `panel-samsung-s6tuum1.c`):** (i) Panel TCON took ~200–330 ms after reset (`samsung,tcon-rdy-gpio`); sending DCS init earlier failed silently; (ii) sending the init sequence with `MIPI_DSI_MODE_LPM` left the panel dead (TE stopped before frame 1), whereas HS-mode init kept TE alive.
   - **Mapping to `s6e3hc3` (`RMX3300`):** `dtbo_ferrari.dts` has **no** `tcon-rdy` GPIO on `s6e3hc3` (only `qcom,mdss-dsi-init-delay-us = <1000>`). However, `s6e3hc3.c` currently forces `MIPI_DSI_MODE_LPM` across the entire ~300-byte `s6e3hc3_on()` table, whereas stock `dtbo_ferrari.dts` sets HS/non-LP packet flags (`0x00`) on critical DCS writes and marks timing/HBM/loading-effect command sets `"dsi_hs_mode"`. Keep LPM-vs-HS as the top candidate if `mipi_dsi_attach()` succeeds (`avdd` fixed) and the screen stays dark or TE timeouts occur. Also inspect `sm-x800`'s temporary takeover diagnostic technique (`08-native-display.md`, r34: skip reset & init to prove DPU/DSI/DSC scanout while ABL's panel setup is still live).

3. **Bug (c) — Backlight DBV Wrap / Endianness -> Black Screen:**
   - **What `sm-x800` hit:** Writing `0x800` (`2048`) to an 11-bit Samsung DBV register (`0x7ff` max) wrapped the DDIC brightness to `0` (black screen), and `s6tuum1` needed little-endian `mipi_dsi_dcs_set_display_brightness()`.
   - **Mapping to `s6e3hc3`:** Stock `dtbo_ferrari.dts` L10384–10391 specifies `qcom,mdss-dsi-bl-inverted-dbv` (big-endian `0x51`), `min = 1`, `normal-max = 0x7ff` (`2047`), `max = 0xfff` (`4095`), `default = 0x190` (`400`). `s6e3hc3.c` already uses `mipi_dsi_dcs_set_display_brightness_large()` (big-endian) with `max_brightness = 4095`. Note two precautions inferred from stock:
     - Stock sets `qcom,mdss-dsi-bl-min-level = <1>` (0 blanks/turns off emission).
     - Values above `2047` (`0x7ff`) cross `normal-max-level` into HBM territory where stock issues extra `0x53 0xe0` / `0x63` / `0x65` commands (L10521–10531). Default brightness `1024` (`0x400`) stays safely inside normal range.

### 3.2 Unported Stock Panel Node Audit (`dtbo_ferrari.dts` L10356–10499)

Extracted from `qcom,mdss_dsi_oplus21631_samsung_1440_3216_dsc_cmd_t0`:

- **`qcom,platform-panel-vout-gpio = <tlmm 0x5a 0x0>` (GPIO 90):** **Unported** in `sm8450-realme-gt2pro.dts` and `panel-samsung-s6e3hc3.c`. Check whether ABL leaves GPIO 90 configured or if it gates panel VOUT/power state.
- **`qcom,platform-te-gpio = <tlmm 0x56 0x0>` (GPIO 86):** Ported (`sde_te_active` in `gt2pro.dts` L721–726).
- **`qcom,platform-te-gpio-1 = <tlmm 0x57 0x0>` (GPIO 87) & `qcom,dynamic-te-gpio = <tlmm 0x58 0x0>` (GPIO 88):** Unported (used for ADFR / dual-TE / dynamic refresh rate switching).
- **ADFR / Qsync / VRR / OHA / OFP / DC-dimming (`oplus,adfr-config`, `qcom,qsync-enable`, `oplus,dsi-dc-brightness`, `oplus,dsi-ofp-brightness`, `oplus,apollo_backlight_enable`):** Vendor extensions; not required for fixed 120 Hz KMS bring-up (`timing@fhd_sdc_120`).
- **ESD reg check (`qcom,esd-check-enabled`, `0x0a` expecting `0x9d`/`0x9f`):** Unported (optional later stability feature).
- **Wait/reset/timing metadata:** `qcom,mdss-dsi-init-delay-us = <1000>`, `qcom,mdss-dsi-reset-sequence = <1 10 0 5 1 10>`, `qcom,mdss-dsi-wr-mem-start = <0x2c>`, `qcom,mdss-dsi-wr-mem-continue = <0x3c>`, `qcom,mdss-dsi-traffic-mode = "burst_mode"`.

---

## 4. Kernel Configuration Comparison (`sm8450.config` vs `omnipha_sm8450_defconfig` / `out/.config`)

| Config Option | `aaronsb/sm-x800-linux` (`sm8450.config`) | Our `omnipha_sm8450_defconfig` / `out/.config` | Role / Action Needed |
|---|---|---|---|
| `CONFIG_DRM` | `y` | `y` | DRM core |
| `CONFIG_DRM_DISPLAY_HELPER` | `y` | `y` (auto-selected in `out/.config`) | DP/DSC/HDMI display helpers |
| `CONFIG_DRM_MSM` | `y` | `y` (`+DPU=y`, `+DSI=y`, `+DP=y`, `+KMS=y`, `+MDSS=y`) | SM8450 MDSS + DPU 8.1 + DSI 5nm PHY |
| `CONFIG_DRM_SIMPLEDRM` | `y` | `y` | Bootloader handover before/without `DRM_MSM` bind |
| `CONFIG_DRM_FBDEV_EMULATION` | implicit/y | `y` (`+DRM_CLIENT_DEFAULT_FBDEV=y`) | `/dev/fb0` / VT console on DRM |
| `CONFIG_BACKLIGHT_CLASS_DEVICE` | `y` | `y` | sysfs backlight device for panel DBV |
| `CONFIG_DRM_PANEL_SAMSUNG_S6E3HC3` | N/A (custom `s6tuum1` module) | `y` | RMX3300 Samsung S6E3HC3 panel driver |
| `CONFIG_SM_DISPCC_8450` | `y` | `y` | Display clock controller (`af00000`) |
| `CONFIG_INTERCONNECT_QCOM_SM8450` | `y` | `y` (`+INTERCONNECT_QCOM_RPMH=y`) | NOC bandwidth voting (`mmss_noc`, `mc_virt`, `config_noc`, `gem_noc`) |
| `CONFIG_QCOM_RPMHPD` | implicit/y | `y` | `RPMHPD_MMCX` + OPP power domain scaling |
| `CONFIG_ARM_SMMU` | implicit/y (`bootargs` mentions `arm-smmu.disable_bypass=0`) | `y` | `apps-smmu@15000000` needed by `msm_kms_init_vm()` |
| `CONFIG_GPIO_SHARED_PROXY` | not set | `y` | Needed if stock/shared fixed-regulator / GPIO proxy paths co-exist |
| **`CONFIG_SM_GPUCC_8450`** | **`y`** | **`# CONFIG_SM_GPUCC_8450 is not set`** (`out/.config`) | **Missing!** Required once `&gpu` (`gpu@3d00000`) is enabled for Adreno 730 3D |
| **`CONFIG_FW_LOADER_COMPRESS` + `CONFIG_FW_LOADER_COMPRESS_ZSTD`** | **`y`** | **`# CONFIG_FW_LOADER_COMPRESS is not set`** (`out/.config`) | Needed if shipping compressed `.zst` firmware (`a730_sqe.fw.zst`, `gmu_gen70000.bin.zst`, `ath11k`) from `linux-firmware` |
| `CONFIG_FW_LOADER_USER_HELPER` | `n` (`=n` to avoid 60 s udev stalls) | `y` (`CONFIG_FW_LOADER_USER_HELPER=y` at line 120!) | Watch out for 60 s firmware-load timeouts in initramfs if userspace helper is enabled without udev handler |

### Takeaway for Cont42 Next Steps
1. For **Issue #13 (Display KMS)**: kernel config (`DRM_MSM=y`, `SM_DISPCC_8450=y`, `INTERCONNECT_QCOM_SM8450=y`, `ARM_SMMU=y`, `DRM_PANEL_SAMSUNG_S6E3HC3=y`) is **already built-in**. Blockers are DT/runtime only: (a) resolve `display-panel-avdd-regulator` `gpio64` `-517` (check DTBO collision + `output-high` pinctrl), (b) isolate `apps-smmu@15000000` vs the 4 NOCs cleanly in images D/E, (c) if panel init still stalls after `avdd=0` + `DRM_MSM` probe, test clearing `MIPI_DSI_MODE_LPM` (use HS mode) in `s6e3hc3_on()` per `sm-x800`'s Lesson (b) and check `gpio90` (`vout`).
2. For **GPU (`Adreno 730`) & Issue #12 (WLAN/BT)**: enable `CONFIG_SM_GPUCC_8450=y` (plus `&gpu` + `a730_zap.mdt`), `CONFIG_FW_LOADER_COMPRESS_ZSTD=y`, and add `serial1 = &uart20;` in `sm8450-realme-gt2pro.dts` `aliases` alongside `pwrseq-qcom-wcn` + PCI pwrctl + `17cb:1103` (`board-2.bin`).

---

## 5. Optical Fingerprint HBM Illumination Path (`s6e3hc3`, Issue `#54`)

### 5.1 Stock Path (`RMX3300` CN `odm` + `dtbo_ferrari`)

- **Userspace HAL flow (`libgf_hal_G7.so` -> display):** `goodix::FingerprintCore::setHbmMode(uint32_t)` opens `/sys/kernel/oplus_display/hbm` (Oplus sysfs toggle, paired with `displaypanelfeature-service` `IDisplayPanelFeature::SetDisplayPanelHBM` / `/dev/oplus_display`), reads the current mode, and writes `1` / `0` when a state transition is needed; `setBrightness()` writes `/sys/class/backlight/panel0-backlight/brightness` (or `/sys/class/leds/lcd-backlight/brightness`).
- **Stock kernel DSI sequences (`dtbo_ferrari.dts`, `timing@fhd_sdc_120`, L10521–10531):**
  - Brightness range: `min = 1`, `default = 0x190` (`400`), `normal-max = 0x7ff` (`2047`), `max = 0xfff` (`4095`), big-endian 12-bit `0x51` (`qcom,mdss-dsi-bl-inverted-dbv`).
  - HBM transitions use `"dsi_hs_mode"` (not LPM):
    - **HBM ON (`qcom,mdss-dsi-normal-hbm-on-command` / `hbm-on-command`):** `0x53 0xe0` (`WRCTRLD` HBM bit) -> `0x51 0x0e 0xff` (`3839` DBV, 8 ms wait) -> unlock `0xf0 0x5a 0x5a` -> `0xb0 0x00 0x01 0xbd`, `0xbd 0x02` -> `0xb0 0x02 0xb9 0x65`, `0x65 0x00 0xac 0x00 0xac 0x00 0xac` -> `0xf7 0x0f` -> lock `0xf0 0xa5 0xa5` -> unlock `0xf0 0x5a 0x5a` -> `0xb0 0x00 0x0c 0x63`, `0x63 0x20` -> lock `0xf0 0xa5 0xa5`.
    - **HBM OFF (`qcom,mdss-dsi-hbm-off-command`):** `0x53 0x28` -> `0x51 <saved_hi> <saved_lo>` -> `0xf0 0x5a 0x5a`, `0xb0 0x00 0x0c 0x63`, `0x63 0x00`, `0xf0 0xa5 0xa5` -> `0xf0 0x5a 0x5a`, `0xb0 0x00 0x01 0xbd`, `0xbd 0x02`, `0xb0 0x02 0xb9 0x65`, `0x65 0x01 0x5e 0x01 0x5e 0x01 0x5e`, `0xf7 0x0f`, `0xf0 0xa5 0xa5`.

### 5.2 Mainline Implementation & `mb009` Verification (`2026-12-11`)

- Because mainline `linux-7.3` has no userspace raw `mipi_dsi` TX/RX interface and `s6e3hc3_bl_update_status()` only wrote DCS `0x51` in LPM mode (without `0x53 0xe0` or gamma/ELVSS/dly writes), `drivers/gpu/drm/panel/panel-samsung-s6e3hc3.c` now exposes:
  - `/sys/bus/mipi-dsi/devices/ae94000.dsi.0/hbm` (`0`/`1` RW): sends the 120 Hz HS-mode HBM ON/OFF sequences above while preserving and restoring `saved_brightness` (and disabling HBM automatically on panel blank/disable).
  - `/sys/bus/mipi-dsi/devices/ae94000.dsi.0/panel_state` (RO): reads live DDIC registers over DSI (`0x0a` `RDDPM`, `0x54` `RDCTRLD`, `0x52` `RDDISBV`).
- `tools/s6e3hc3_hbm.py` provides the reversible userspace hook (`status`, `on`, `off`, `pulse [--duration-ms N] [--exec ...]`, plus `HbmController` Python API).
- **Measured on `mb009` (`RMX3300`, `7.3.0-g425db4ed8302-dirty`, `2026-12-11`):**
  - Pre-HBM: `hbm=0`, `brightness=160`, `actual_brightness=160`, `rddpm=0x9f`, `rdctrld=0x28`, `rddisbv=0x00a0` (`160`).
  - During `s6e3hc3_hbm.py pulse`: `hbm=1`, `brightness=160`, `actual_brightness=3839`, `rddpm=0x9f`, `rdctrld=0xe0`, `rddisbv=0x0eff` (`3839`).
  - Restored: `hbm=0`, `brightness=160`, `actual_brightness=160`, `rddpm=0x9f`, `rdctrld=0x28`, `rddisbv=0x00a0` (`160`), with zero DSI/DPU errors in `dmesg`.

### 5.3 Optical Capture-Path Probe & TrustZone Image Boundary (`2026-12-11`)

- **Command space (`libgf_hal_G7.so` + `goodixfp` TA `gf_modules_cmd_entry_point`):**
  - Production `goodixfp` TA registers **5** target modules (and omits `1004` `GF_TARGET_DUMP` used by `HalDump::getDumpData` `0x64148` B):
    - `1000` (`GF_TARGET_BIO` / fpcore): `0=SETACTIVITY_GROUP`, `1=AUTHENTICATE`, `2=PRE_ENROLL`, `3=ENROLL`, `4=POST_ENROLL`, `5=GET_ID`, `6=REMOVE`, `7=ENUMERATE`, `8=CANCEL`, `9=SAVE_TEMPLATES`, `10=SET_HMAC_KEY`, `11=SCREEN_STATE`, `12=POST_AUTHENTICATE`, `13=INIT_FINISHED`, `14=GENERATE_CHALLENGE`, `15=REVOKE_CHALLENGE`, `16=INVALIDATE_AUTH_ID`, `17=AUTHENTICATE_END`, `18=RESET_LOCKOUT`.
    - `1001` (`GF_TARGET_ALGO`): `0=INIT`, `1=ENROLL`, `2=AUTHENTICATE`, `3=POST_AUTHENTICATE`, `4=KPI`, `14..18=ENROLL_GET_FEATURE_*`, `19=SKIN_DETECTION`, `20=GET_SKIN_THRESHOLD`, plus Delmar (`101..108`) and Customized (`201..203`) commands.
    - `1002` (`GF_TARGET_SENSOR`): `0=PRE_DETECT`, `1=DETECT_SENSOR`, `2=INIT`, `3=CAPTURE_IMG` (min `192` B, HAL `360` B), `5=GET_IRQ_TYPE` (min `184` B), `6=SET_CONFIG`, `7=GET_LOGO_TIMES`, `8=SLEEP` (`48` B), `9=WAKEUP` (`184` B), `100=DELMAR_SENSOR_BASE`, `101=DELMAR_SENSOR_READ_IMAGE` (HAL `512` B), `102=DELMAR_SENSOR_NOTIFY_RESET`, `103=DELMAR_GET_CALI_LOAD_ERROR`.
    - `1003` (`GF_TARGET_PRODUCT_TEST`): `1=PERFORMANCE_TESTING`, `2=LOCATION_CIRCLE_TESTING`, `3=SPI`, `4=RESET_INTERRUPT_PIN`, `5=OTP_FLASH`, `6=GET_SENSOR_INFO`, `7=GET_OTP_INFO`, `8=GAIN_TARGET`, `9=AGE_TEST`, `10=IMAGE_QUALITY`, `11=GET_VERSION`, `12=CAPTURE_IMAGE`, `13=MORPHOTYPE`, `14=SET_SAMPLING_CFG`.
    - `1013` (`GF_TARGET_HEARTBEAT_RATE`): `0`, `1` (`>=464` B), `2`.
- **HBM-capture sequence:** Userspace HAL (`FingerprintCore::setHbmMode(1/0)` around `DelmarSensor::captureImage` -> `getIrqEventType` -> `readImage`) drives display HBM; the TA never touches panel HBM.
- **TrustZone raw-image boundary:** Static analysis of `goodixfp` TA shows `delmar_read_image` (`1002,101`) reads the `102x108` 16-bit (`22,032` B) SPI frame into a TA-internal buffer rather than copying raw pixels into the `512` B CA `MEMREF_INOUT` buffer; none of the 5 registered modules accepts/returns a `>=4096` B frame buffer, so enrollment/matching (`1001`/`1000`) consumes frames directly inside TZ.
- **Measured on `mb009` (`RMX3300`, `7.3.0-g425db4ed8302-dirty`, `2026-12-11`) via `tools/goodix_g7_capture.py`:**
  - `sensor_pre_detect` (`1002,0`), `sensor_detect` (`1002,1`, `102x108`), `sensor_init` (`1002,2`), `sensor_wakeup` (`1002,9`): all `ret=0x0`, `errno=0`.
  - Under `tools/s6e3hc3_hbm.py pulse --wake --exec` (`rdctrld 0x28 -> 0xe0 -> 0x28`, `rddisbv 0x00a0 -> 0x0eff -> 0x00a0`):
    - `sensor_capture_img` (`1002,3`, `360` B, `mode=4` and `mode=1`): `errno=0` (`netlink_rx=[]`, `sensor_get_irq_type` `1002,5` `irq_type=0xfffffc18` with no finger down).
    - `delmar_sensor_read_image` (`1002,101`, `512` B, `sensor_id=1`): `errno=0` (only input `sensor_id=1` non-zero in REE buffer, confirming frame remains TZ-internal).
    - `pt_capture_image` (`1003,12`, `256` B): `errno=0` (`0` non-zero body bytes).
    - `dump_data_probe` (`1004,0`, `409928` B): `errno=0xdeadbeef` (target `1004` omitted in production TA).
  - `sensor_sleep` (`1002,8`): `errno=0`; clean TA unload, IRQ/power off, listener SIGTERM, zero DSI/DPU/QSEE errors in `dmesg`.

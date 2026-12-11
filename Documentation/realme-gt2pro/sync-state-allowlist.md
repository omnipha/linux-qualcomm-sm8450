# Boot `sync_state() pending` Allowlist — realme GT 2 Pro (`mb009`)

Tracked in issue `#60`. Measured on `mb009` (`RMX3300` / `RE547F`, `7.3.0-gf166856e8264-dirty`, `2026-12-11`) booting the stock-`dtb0`-based hybrid DTB (`tools/gt2pro_hybrid_dtb.py`) with `CONFIG_FW_DEVLINK_SYNC_STATE_TIMEOUT` unset (`fw_devlink.sync_state=strict`).

- **Expected cold-boot `dmesg | grep -c "sync_state() pending"`:** `108` (`82` unique consumer devices across `gcc-sm8450`, `disp_cc-sm8450`, `camcc-sm8450`, `sm8450-gpucc`, and `qnoc-sm8450`).
- **Resolved in `#60`:** `17d91000.qcom,cpufreq-hw` (`1` line removed, `109 -> 108`). `qcom-cpufreq-hw` now probes cleanly and scales all 3 SM8450 CPU clusters (`policy0` `0-3`, `policy4` `4-6`, `policy7` `7`) via `schedutil`.

## Summary by Category

| Category | Consumers | Lines | Reason |
|---|---:|---:|---|
| Active mainline GMU (`3d6a000.gmu`) | 1 | 2 | `adreno` binds `3d00000.gpu` and drives GMU via phandle; no Linux `device_driver` binds `3d6a000.gmu` itself |
| Misrouted `serial0` alias (`99c000.serial`) | 1 | 1 | `/aliases/serial0` points to stock `qcom,qup_uart@99c000`, so `qcom_geni_serial` returns `Invalid line -19` (tracked separately) |
| Stock duplicates of working `-ml` nodes | 47 | 65 | Legacy stock `dtb0` / `dtbo_ferrari` nodes left alongside active `-ml` nodes (`ufshc`/`ufsphy`, `hsphy`/`ssphy`, `pcie`, `qup`/`i2c`/`uart`, `mdss`/`dsi`/`dp`, `cam-cpas`/camera ISP/CSIPHY/CSID/IFE/IPE/BPS/JPEG) |
| Stock standalone `qcom,gdsc` & dummy clocks | 16 | 19 | Downstream `*.qcom,gdsc` (15) and `soc:clock-controller@0` (`qcom,waipio-debugcc`, 4 links); mainline models GDSCs inside `gcc`/`dispcc`/`camcc`/`videocc` |
| Downstream-only power/QoS/debug stubs | 6 | 9 | `1700000.interconnect` (`aggre2_noc`), `soc:qcom,dcvs`, `soc:qcom,ddr-cdev`, `634000.cx_sdpm`, `636000.mx_sdpm`, `88e0000.qcom,msm-eud` |
| Unimplemented / out-of-scope blocks | 11 | 12 | `4080000.remoteproc-mss` (modem), `aaf0000.clock-controller` (`videocc`), `aa00000.qcom,vidc`, `ab00000.qcom,cvp`, `3e00000.qcom,ipa`, `b0000000.qcom,cnss-qca6490` (stock CNSS node; WLAN uses `ath11k_pci`) |
| **Total** | **82** | **108** | |

## Full Allowlist (108 lines)

| Consumer | Count | Supplier(s) | Reason |
|---|---:|---|---|
| `3d6a000.gmu` | 2 | `gcc-sm8450`, `sm8450-gpucc` | Active mainline GMU driven by `3d00000.gpu` without a separate platform driver |
| `99c000.serial` | 1 | `gcc-sm8450` | `qcom_geni_serial` fails with `Invalid line -19` because `/aliases/serial0` targets stock `qcom,qup_uart@99c000` |
| `aaf0000.clock-controller` | 1 | `gcc-sm8450` | Downstream `qcom,waipio-videocc` (`videocc` driver not enabled/wired) |
| `aa00000.qcom,vidc` | 4 | `gcc-sm8450`, `qnoc` (`1740000`, `soc:interconnect@1`, `19100000`) | Downstream Venus/Iris video codec node (video decode not yet brought up) |
| `ab00000.qcom,cvp` | 1 | `gcc-sm8450` | Downstream Computer Vision Processor stub (no mainline driver) |
| `soc:clock-controller@0` | 4 | `sm8450-gpucc`, `camcc-sm8450`, `disp_cc-sm8450`, `gcc-sm8450` | Downstream `qcom,waipio-debugcc` debug clock mux (no mainline driver) |
| `adf0004.qcom,gdsc` .. `adf31dc.qcom,gdsc` (9 nodes) | 9 | `gcc-sm8450` | Downstream standalone camera GDSC nodes; handled inside `camcc-sm8450` in mainline |
| `af09000.qcom,gdsc`, `af0b000.qcom,gdsc` (2 nodes) | 2 | `gcc-sm8450` | Downstream standalone display GDSC nodes; handled inside `disp_cc-sm8450` in mainline |
| `aaf804c.qcom,gdsc`, `aaf8074.qcom,gdsc`, `aaf809c.qcom,gdsc`, `aaf80c0.qcom,gdsc` (4 nodes) | 4 | `gcc-sm8450` | Downstream standalone video GDSC nodes |
| `88e0000.qcom,msm-eud` | 1 | `gcc-sm8450` | Downstream Embedded USB Debugger stub (not enabled) |
| `4080000.remoteproc-mss` | 1 | `qnoc` (`soc:interconnect@1`) | Modem PAS remoteproc (`dtbo_ferrari` sets `ok`; modem bring-up out of current scope) |
| `1700000.interconnect` | 1 | `gcc-sm8450` | Downstream `qcom,waipio-aggre2_noc` node (mainline `aggre2_noc` is wired under `qnoc-sm8450`) |
| `1d87000.ufsphy_mem` | 1 | `gcc-sm8450` | Stock UFS PHY re-enabled by `dtbo_ferrari`; active mainline node is `phy-ml@1d87000` |
| `1d84000.ufshc` | 3 | `qnoc` (`19100000`, `16e0000`), `gcc-sm8450` | Stock UFS HC (`compatible = "qcom,ufshc-disabled"`); active mainline node is `ufshc-ml@1d84000` |
| `soc:qcom,dcvs` | 2 | `qnoc` (`soc:interconnect@1`, `19100000`) | Downstream DCVS stub (no mainline driver) |
| `soc:qcom,ddr-cdev` | 1 | `qnoc` (`soc:interconnect@1`) | Downstream DDR cooling device stub (no mainline driver) |
| `b0000000.qcom,cnss-qca6490` | 2 | `qnoc` (`19100000`, `16c0000`) | Downstream CNSS WLAN platform stub; mainline uses `ath11k_pci` over PCIe0 |
| `3e00000.qcom,ipa` | 2 | `qnoc` (`soc:interconnect@1`, `19100000`) | Downstream IPA stub (modem/IPA not brought up) |
| `99c000.qcom,qup_uart`, `894000.qcom,qup_uart` | 2 | `gcc-sm8450` | Stock QUP UART stubs; mainline uses `geniqup-ml` |
| `990000.i2c`, `994000.i2c`, `a84000.i2c`, `a94000.i2c`, `a98000.i2c` | 5 | `gcc-sm8450` | Stock QUP I2C stubs (`dtbo_ferrari` sets `ok` on 4); active mainline I2C buses are `i2c-ml@*` |
| `8c0000.qcom,qupv3_2_geni_se` | 2 | `qnoc` (`1680000`, `soc:interconnect@0`) | Stock QUPv3 wrapper; active mainline wrapper is `geniqup-ml@8c0000` |
| `88e3000.hsphy`, `88e8000.ssphy` | 2 | `gcc-sm8450` | Stock USB PHY stubs; active mainline HS PHY is `phy-ml@88e3000` |
| `1c00000.qcom,pcie`, `1c08000.qcom,pcie` | 4 | `gcc-sm8450`, `qnoc` (`16c0000`) | Stock `qcom,pci-msm` stubs; active mainline PCIe0 is `pcie-ml@1c00000` |
| `634000.cx_sdpm`, `636000.mx_sdpm` | 4 | `gcc-sm8450`, `camcc-sm8450`, `disp_cc-sm8450` | Downstream `qcom,sdpm` clock-rate monitors (no mainline driver) |
| `ae00000.qcom,mdss_mdp` | 5 | `disp_cc-sm8450`, `gcc-sm8450`, `qnoc` (`19100000`, `soc:interconnect@1`, `1740000`) | Stock display MDP stub; active mainline display is `display-subsystem-ml@ae00000` |
| `ae94000.qcom,mdss_dsi_ctrl0`, `ae96000.qcom,mdss_dsi_ctrl1` | 2 | `disp_cc-sm8450` | Stock DSI controller stubs; active mainline DSI is `dsi@ae94000` |
| `ae90000.qcom,dp_display` | 2 | `gcc-sm8450`, `disp_cc-sm8450` | Stock DisplayPort stub (not wired on phone) |
| `af20000.qcom,sde_rscc` | 2 | `disp_cc-sm8450`, `qnoc` (`1740000`) | Stock SDE RSCC stub (`qcom,sde-rsc`) |
| `soc:qcom,dsi-display-primary`, `soc:qcom,dsi-display-secondary` | 2 | `disp_cc-sm8450` | Downstream display panel wrapper nodes injected by `dtbo_ferrari` |
| `ac13000.qcom,cam-cpas` | 4 | `camcc-sm8450`, `gcc-sm8450`, `qnoc` (`19100000`, `1740000`) | Stock camera CPAS node; active mainline camera pipeline uses `camss-ml` |
| `ace4000`..`acee000.qcom,csiphy0..5` (6 nodes) | 6 | `camcc-sm8450` | Stock camera CSIPHY nodes; active mainline uses `camss-ml` |
| `ac01000`, `ac24000`..`acf8000` camera ISP/CDM/IFE/IPE/BPS/JPEG/TPG (20 devices) | 20 | `camcc-sm8450` | Stock camera ISP/CDM/CSID/IFE/SFE/IPE/BPS/JPEG/TPG nodes; active mainline uses `camss-ml` |

## Why `sync_state()` Is Deferred Today

Because `gcc-sm8450`, `disp_cc-sm8450`, `camcc-sm8450`, `sm8450-gpucc`, and `qnoc-sm8450` all retain at least one unbound consumer above (including `dtbo_ferrari`-injected/re-enabled nodes and `3d6a000.gmu`), `fw_devlink` keeps `dev_state_synced(sup) == false` (`fw_devlink.sync_state=strict` by default) and `icc_sync_state()` / `of_genpd_sync_state()` do not drop boot-time floor votes. Reaching `0` `sync_state() pending` lines requires resolving `99c000.serial` (alias), decoupling `3d6a000.gmu`, and either replacing `dtbo_ferrari`/stock-`dtb0` with a standalone mainline DTB or disabling unused stock nodes not touched by `dtbo_ferrari`.

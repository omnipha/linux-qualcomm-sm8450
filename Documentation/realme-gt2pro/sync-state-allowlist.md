# Boot `sync_state() pending` Allowlist — realme GT 2 Pro (`mb009`)

Tracked in issues `#60`, `#61`, and `#63`. Measured on `mb009` (`RMX3300` / `RE547F`, `7.3.0-gd12a2bc12ff3-dirty`, `2026-12-11`) booting the stock-`dtb0`-based hybrid DTB (`tools/gt2pro_hybrid_dtb.py`) with `CONFIG_FW_DEVLINK_SYNC_STATE_TIMEOUT` unset (`fw_devlink.sync_state=strict`).

- **Expected cold-boot `dmesg | grep -c "sync_state() pending"`:** `0` (`0` pending consumer devices).
- **Supplier `state_synced` on `mb009`:** `1` for all `15` sync-state suppliers:
  - `gcc-sm8450` (`100000.clock-controller`): `1`
  - `sm8450-gpucc` (`3d90000.clock-controller`): `1`
  - `camcc-sm8450` (`ade0000.clock-controller`): `1`
  - `disp_cc-sm8450` (`af00000.clock-controller`): `1`
  - `qcom-rpmhpd` (`17a00000.rsc:power-controller`): `1`
  - `qnoc-sm8450` (`1500000.interconnect`, `1680000.interconnect`, `16c0000.interconnect`, `16e0000.interconnect`, `1740000.interconnect`, `19100000.interconnect`, `320c0000.interconnect`, `3c40000.interconnect`, `soc:interconnect@0`, `soc:interconnect@1`): all `1`

## Resolution History (`109 -> 108 -> 107 -> 0`)

- **Resolved in `#60`:** `17d91000.qcom,cpufreq-hw` (`1` line removed, `109 -> 108`). `qcom-cpufreq-hw` probes `0` and scales all 3 SM8450 CPU clusters (`policy0` `0-3`, `policy4` `4-6`, `policy7` `7`) via `schedutil`.
- **Resolved in `#61`:** `99c000.serial` (`1` line removed, `108 -> 107`). `/aliases/serial0` points to `/soc/geniqup-ml@9c0000/serial@99c000`, so `qcom_geni_serial` probes `0` and registers `/dev/ttyMSM0`.
- **Resolved in `#63`:** `107 -> 0` (`81` unique consumers across `107` lines):
  1. `3d6a000.gmu` (`2` lines: `gcc-sm8450`, `sm8450-gpucc`): `drivers/gpu/drm/msm/adreno/` now registers `adreno_gmu_driver` (`qcom,adreno-gmu`, `qcom,adreno-gmu-wrapper`, `qcom,adreno-rgmu`) with `driver_managed_dma = true` and `suppress_bind_attrs = true`, and `a6xx_gmu_init()` / `a6xx_gmu_wrapper_init()` defer until `device_is_bound(&pdev->dev)`.
  2. `72` unused stock `dtb0` consumer stubs in `tools/gt2pro_hybrid_dtb.py` (`patch_disable_stock_stubs()`): set `status = "disabled"` while preserving phandles and paths (`interconnect@1700000`, `qcom,pcie@1c00000/1c08000`, `qcom,ipa@3e00000`, `remoteproc-mss@04080000`, `cx_sdpm`/`mx_sdpm`, `qcom,msm-eud`, `hsphy`/`ssphy`, `qcom,qup_uart@894000/99c000`, `qcom,qupv3_2_geni_se@8c0000`, `i2c@994000`, `qcom,vidc`, `clock-controller@aaf0000`, `qcom,cvp`, `qcom,gdsc@*` (15 nodes), `qcom,cam-*`/`csiphy*`/`csid*`/`ife*`/`sfe*`/`ipe0`/`bps`/`jpeg*`/`tpg*`/`lx7` (27 nodes), `qcom,mdss_mdp`, `qcom,dp_display`, `qcom,mdss_dsi_ctrl0/1`, `qcom,sde_rscc`, `qcom,cnss-qca6490`, `clock-controller@0`, `qcom,dcvs`, `qcom,ddr-cdev`).
  3. `8` `dtbo_ferrari`-touched consumers (`ufshc@1d84000`, `ufsphy_mem@1d87000`, `i2c@990000/a84000/a94000/a98000`, and `soc:qcom,dsi-display-primary`/`secondary`): disabled the stock nodes and redirected `ufshc_mem`, `ufsphy_mem`, `qupv3_se{4,9,13,14}_i2c`, and `clock_dispcc` in `/__symbols__` to harmless nodes under a compatible-less `/dtbo-stubs` container in `tools/gt2pro_hybrid_dtb.py`.

## Active Allowlist (`0` lines)

| Category | Consumers | Lines |
|---|---:|---:|
| Active mainline GMU (`3d6a000.gmu`) | 0 | 0 |
| Stock duplicates of working `-ml` nodes | 0 | 0 |
| Stock standalone `qcom,gdsc` & dummy clocks | 0 | 0 |
| Downstream-only power/QoS/debug stubs | 0 | 0 |
| Unimplemented / out-of-scope blocks | 0 | 0 |
| **Total** | **0** | **0** |

## Verification Summary (`mb009`, `2026-12-11`)

- `icc_sync_state()` and `of_genpd_sync_state()` now run for all `gcc`, `disp_cc`, `camcc`, `gpucc`, and `qnoc` suppliers, releasing boot-time interconnect floor votes (`/sys/kernel/debug/interconnect/interconnect_summary` shows idle paths at `avg 0`; `mdss_int2_gdsc`, `gpu_cx_gdsc`, and `gpu_gx_gdsc` collapse to `off-0` when idle while `mdss_gdsc` stays `on`).
- Zero regressions on `mb009`: `0` `adreno_request_fw`/DRM/subsystem errors, `card1-DSI-1` `connected`/`enabled`, `keel`/`deck`/`rudder` running, `0` failed systemd units, `hbm` roundtrip `0 -> 1 -> 0` OK, CPUfreq `schedutil` scaling across all 3 clusters (`policy0` `1785600`, `policy4` `2496000`, `policy7` `2841600` kHz under load), UFS `/dev/sde13`/`/dev/sde24`, `wlp1s0` WLAN, `usb0` gadget, and `50` camera V4L nodes active.

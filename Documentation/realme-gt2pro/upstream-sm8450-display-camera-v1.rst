.. SPDX-License-Identifier: GPL-2.0

===========================================================================
Cover Letter: SM8450 Display (S6E3HC3) + Camera/CAMSS v1 (Upstream Prep)
===========================================================================

:Branch: ``upstream/sm8450-display-camera-v1``
:Base: Vanilla Linux ``v7.3`` (commit ``7bce4cd95062``, kernel.org ``v7.3`` import)
:Status: **Preparation only — NOT sent upstream**

.. note::
   Superseded for ``gc02m1`` Bayer phase by
   ``Documentation/realme-gt2pro/upstream-sm8450-display-camera-v2.rst`` on
   branch ``upstream/sm8450-display-camera-v2`` (follow-up patches ``8fb43b4c7``
   and ``79d8833dd``).

Scope
=====

This series prepares the display and camera kernel stack used on Qualcomm
SM8450 (``taro``) / realme GT 2 Pro (``RMX3300``/``RMX3301``, device ``RE547F``)
for upstream review:

1. **Display stack (patches 1–3):**
   - DT binding schema for the Samsung S6E3HC3 (AMB670YF07) 1080x2412 10-bpc
     DSC 1.2 command-mode AMOLED MIPI DSI panel.
   - ``drm/msm`` DSI/DPU fixes: ``DRM_DSC_1_2_444`` rate-control parameter
     selection preserving panel-supplied ``first_line_bpg_offset``, zeroing
     ``INTF_CONFIG2`` on command-mode setup so stale bootloader bits do not
     corrupt framing, CRTC CRC array initialization, and ``global_state``
     teardown guard.
   - ``panel-samsung-s6e3hc3`` DRM panel driver with backlight control and
     reversible ``hbm`` / ``panel_state`` sysfs attributes for optical
     under-display fingerprint illumination.

2. **SM8450 CAMCC & CAMSS (patches 4–7):**
   - ``camcc-sm8450``: switch RCG2 clocks to ``clk_rcg2_shared_ops`` for
     BI_TCXO/SLEEP_CLK parking, enable ``RETAIN_FF_ENABLE`` and matched wait
     counts across all 9 GDSCs, and mark ``CAM_CC_SLEEP_CLK`` critical.
   - ``qcom,sm8450-camss`` DT binding, SM8450 CAMSS driver support (6 CSIPHYs,
     3 CSID + 2 CSID-lite, 3 VFE + 2 VFE-lite, CSIPHY v2.1.0 2-phase D-PHY and
     3-phase C-PHY sequences, CSID680 ``PHY_TYPE_SEL`` propagation, clean
     stream-off ``need_vc_update`` re-arming), and the ``sm8450.dtsi`` CAMSS
     SoC node.

3. **Camera sensors & VCM (patches 8–16):**
   - ``s5kjn1`` 19.2 MHz MCLK support with PFD-safe (6.4 MHz >= 6 MHz)
     ``vt_pre_pll_div = 3`` / ``op_pre_pll_div = 3`` PLL tables.
   - ``ak7375`` binding & driver extension for 12-bit ``asahi-kasei,ak7377``
     VCM.
   - DT bindings and V4L2 subdev drivers for Sony IMX615 (32 MP D-PHY),
     Sony IMX766 (50 MP C-PHY), and GalaxyCore GC02M1/GC02M1B (2 MP D-PHY).

4. **Reference board DTS (patch 17, Not-for-upstream):**
   - ``sm8450-realme-gt2pro.dts`` wiring for ``mdss_dsi0`` + S6E3HC3 panel,
     CAMSS with 0-based CSI-2 lane indices, all 4 camera sensors, AT24 EEPROMs,
     AK7377 VCM, PM8010I regulators, and MCLK1–4 pinctrl.

Defconfig fragments (such as ``arch/arm64/configs/omnipha_sm8450_defconfig``
enabling ``CONFIG_DRM_MSM=y``, ``CONFIG_DRM_PANEL_SAMSUNG_S6E3HC3=y``,
``CONFIG_SM_CAMCC_8450=m``, ``CONFIG_VIDEO_QCOM_CAMSS=m``,
``CONFIG_VIDEO_AK7375=m``, ``CONFIG_VIDEO_S5KJN1=m``,
``CONFIG_VIDEO_IMX615=m``, ``CONFIG_VIDEO_IMX766=m``, and
``CONFIG_VIDEO_GC02M1=m``) and userspace helper tools
(``tools/s6e3hc3_hbm.py``, ``tools/gt2pro_hybrid_dtb.py``) are intentionally
kept **out-of-tree** and are not part of this patch series.

Patch Order and Dependencies
============================

Patches must be applied in the following dependency order:

1. ``dt-bindings: display: panel: add Samsung S6E3HC3`` (``97d6f9d26``)
   Adds ``Documentation/devicetree/bindings/display/panel/samsung,s6e3hc3.yaml``
   and ``MAINTAINERS`` entry.

2. ``drm/msm: dsi/dpu1: support DSC 1.2 444 RC params and clear CMD INTF_CONFIG2``
   (``e8614916f``)
   Independent ``drm/msm`` DSI/DPU fixes required for DSC 1.2 4:4:4 panels on
   SM8450.

3. ``drm/panel: s6e3hc3: add Samsung S6E3HC3 DSC command-mode panel driver``
   (``d6a2fe761``)
   Depends on patch 1 (binding) and patch 2 (DSC 1.2 444 + CMD INTF_CONFIG2).
   Adds ``drivers/gpu/drm/panel/panel-samsung-s6e3hc3.c`` and updates
   ``MAINTAINERS``.

4. ``clk: qcom: camcc-sm8450: park RCGs on XO and fix GDSC retention``
   (``0df9e22bb``)
   Independent clock/GDSC stability prerequisite for SM8450 CAMSS streaming.

5. ``dt-bindings: media: qcom: add SM8450 CAMSS binding`` (``275805aef``)
   Adds ``Documentation/devicetree/bindings/media/qcom,sm8450-camss.yaml`` and
   updates ``MAINTAINERS``.

6. ``media: qcom: camss: add SM8450 D-PHY and C-PHY support`` (``fc4981fa9``)
   Depends on patch 5 (binding). Adds ``CAMSS_8450`` support, C-PHY endpoint
   parsing, CSIPHY v2.1.0 D-/C-PHY sequences, and CSID680 fixes.

7. ``arm64: dts: qcom: sm8450: add CAMSS node`` (``1eace7d98``)
   Depends on patch 5 (binding) and patch 6 (driver). Adds ``camss: isp@acb7000``
   to ``arch/arm64/boot/dts/qcom/sm8450.dtsi``.

8. ``media: i2c: s5kjn1: support 19.2 MHz MCLK with PFD-safe PLL dividers``
   (``b2129bbe2``)
   Independent sensor update for 19.2 MHz MCLK boards.

9. ``dt-bindings: media: i2c: ak7375: add asahi-kasei,ak7377`` (``284cb3082``)
   Adds ``asahi-kasei,ak7377`` compatible string to ``asahi-kasei,ak7375.yaml``.

10. ``media: i2c: ak7375: add AK7377 VCM support`` (``bc66ea34d``)
    Depends on patch 9 (binding). Adds 12-bit AK7377 support in ``ak7375.c``.

11. ``dt-bindings: media: i2c: add Sony IMX615 CMOS image sensor``
    (``37ce11ab9``)
    Adds ``Documentation/devicetree/bindings/media/i2c/sony,imx615.yaml`` and
    ``MAINTAINERS`` entry.

12. ``media: i2c: imx615: add Sony IMX615 CMOS image sensor driver``
    (``072538517``)
    Depends on patch 11 (binding). Adds ``drivers/media/i2c/imx615.c`` and
    updates ``MAINTAINERS``.

13. ``dt-bindings: media: i2c: add Sony IMX766 CMOS image sensor``
    (``19b14a448``)
    Adds ``Documentation/devicetree/bindings/media/i2c/sony,imx766.yaml`` and
    ``MAINTAINERS`` entry.

14. ``media: i2c: imx766: add Sony IMX766 CMOS image sensor driver``
    (``ea4cadd46``)
    Depends on patch 13 (binding). Adds ``drivers/media/i2c/imx766.c`` and
    updates ``MAINTAINERS``.

15. ``dt-bindings: media: i2c: add GalaxyCore GC02M1/GC02M1B image sensor``
    (``ac40ed648``)
    Adds ``Documentation/devicetree/bindings/media/i2c/galaxycore,gc02m1.yaml``
    and ``MAINTAINERS`` entry.

16. ``media: i2c: gc02m1: add GalaxyCore GC02M1/GC02M1B sensor driver``
    (``780e0ed50``)
    Depends on patch 15 (binding). Adds ``drivers/media/i2c/gc02m1.c`` and
    updates ``MAINTAINERS``.

17. ``arm64: dts: qcom: sm8450-realme-gt2pro: wire display and camera stack``
    (``3bea78187``) **[Reference / Not-for-upstream]**
    Depends on patches 1–16 and out-of-tree ``sm8450-realme-gt2pro.dts``. Does
    not apply to vanilla ``v7.3`` and is included strictly as a reference patch.

Build and Style Verification
============================

- **Checkpatch:** ``scripts/checkpatch.pl --strict`` run across all 17
  exported patches: **0 errors, 0 warnings, 0 checks**.
- **Vanilla ``v7.3`` step-by-step build test:** Patches 1–16 were applied
  sequentially via ``git am`` onto vanilla ``v7.3`` (``7bce4cd95062``) in a
  detached worktree and built at every single step using
  ``ARCH=arm64 LLVM=1`` (Ubuntu Clang 21.1.8 / LLD 21.1.8) with out-of-tree
  ``omnipha_sm8450_defconfig`` (``Image modules dtbs``) plus ``W=1`` on the
  modified/added driver objects — **0 errors, 0 warnings** across all 16 steps:

  - Step 1 (patch 1): ``Image modules dtbs`` — PASS
  - Step 2 (patch 2): ``Image modules dtbs`` + ``W=1`` on ``dpu_crtc.o``,
    ``dpu_hw_intf.o``, ``dpu_kms.o``, ``dsi_host.o`` — PASS
  - Step 3 (patch 3): ``Image modules dtbs`` + ``W=1 panel-samsung-s6e3hc3.o`` — PASS
  - Step 4 (patch 4): ``Image modules dtbs`` + ``W=1 camcc-sm8450.o`` — PASS
  - Step 5 (patch 5): ``Image modules dtbs`` — PASS
  - Step 6 (patch 6): ``Image modules dtbs`` + ``W=1`` on ``camss.o``,
    ``camss-csid.o``, ``camss-csid-680.o``, ``camss-csiphy-3ph-1-0.o``,
    ``camss-vfe.o`` — PASS
  - Step 7 (patch 7): ``Image modules dtbs`` — PASS
  - Step 8 (patch 8): ``Image modules dtbs`` + ``W=1 s5kjn1.o`` — PASS
  - Step 9 (patch 9): ``Image modules dtbs`` — PASS
  - Step 10 (patch 10): ``Image modules dtbs`` + ``W=1 ak7375.o`` — PASS
  - Step 11 (patch 11): ``Image modules dtbs`` — PASS
  - Step 12 (patch 12): ``Image modules dtbs`` + ``W=1 imx615.o`` — PASS
  - Step 13 (patch 13): ``Image modules dtbs`` — PASS
  - Step 14 (patch 14): ``Image modules dtbs`` + ``W=1 imx766.o`` — PASS
  - Step 15 (patch 15): ``Image modules dtbs`` — PASS
  - Step 16 (patch 16): ``Image modules dtbs`` + ``W=1 gc02m1.o`` — PASS

- **Full branch build (including patch 17):** Built ``Image``, ``modules``,
  ``qcom/sm8450-realme-gt2pro.dtb``, and ``qcom/sm8450-qrd.dtb`` on
  ``upstream/sm8450-display-camera-v1`` with ``omnipha_sm8450_defconfig``
  (``ARCH=arm64 LLVM=1``) — PASS.

Tested-on (Hardware Runtime)
============================

- **Device:** realme GT 2 Pro (``RMX3300``, device ``RE547F``, Qualcomm
  ``SM8450`` / ``taro``, test unit ``mb009``)
- **Kernels measured on device (pre-cleanup ``main`` stack):**
  - Display & reversible HBM hook: ``7.3.0-g425db4ed8302-dirty``
    (``2026-12-11``) and ``7.3.0-gefce0ec0d060`` (``2026-12-11``).
  - CAMSS / CAMCC / all 4 sensors / AK7377 VCM: ``7.3.0-g312611530206``
    (``2026-12-10``) and ``7.3.0-gefce0ec0d060`` (``2026-12-11``).
  - This upstream-prep branch differs from ``main`` only in separating DT
    bindings from driver patches, adding ``MAINTAINERS`` entries, adding
    ``samsung,s6e3hc3.yaml``, and minor style/comment cleanups (no functional
    changes).
- **Verified functionality on hardware:**
  - **Display:** ``card1-DSI-1`` (``1080x2412``, 10-bpc DSC 1.2 RC matched,
    ``ae94000.dsi.0`` backlight) active under ``deck`` / ``keel`` / ``rudder``;
    reversible HBM pulse (``rdctrld=0x28 -> 0xe0 -> 0x28``,
    ``rddisbv=0x00a0 -> 0x0eff -> 0x00a0``) verified via ``hbm`` /
    ``panel_state`` sysfs.
  - **Cameras & VCM:** All 4 sensors capture 2 frames cleanly via normal
    V4L2/CAMSS runtime PM (``IMX766`` ``msm_csiphy1`` C-PHY ``4096x3072``
    ``pRAA`` ``31,457,280`` B; ``S5KJN1`` ``msm_csiphy3`` D-PHY ``4080x3072``
    ``pgAA`` ``31,358,976`` B; ``GC02M1`` ``msm_csiphy5`` D-PHY ``1600x1200``
    ``Y10P`` ``4,800,000`` B; ``IMX615`` ``msm_csiphy4`` D-PHY ``3280x2464``
    ``pRAA`` ``20,263,936`` B), including 2 back-to-back rounds (8 captures) on
    shared ``msm_csid0`` / ``msm_vfe0_rdi0`` (``/dev/video0``) with 0 dmesg
    errors; rear main VCM ``ak7377 9-000c`` (``focus_absolute 0..4095``,
    readback ``0x1230`` at ``291``) verified.

Known Gaps and Out-of-Scope Items
=================================

- **ROHM BU63169 OIS (issue #53):** Blocked — ``BU63169`` requires proprietary
  DSP firmware blobs (``.prog``/``.coeff``) and an upstream Linux OIS subsystem
  / V4L2 OIS API does not exist (``linux-next`` checked ``2026-12-10``).
- **Upstream SM8450 CAMSS gap (issue #25):** ``linux-next`` still lacks
  ``qcom,sm8450-camss`` support (upstream ``linux-media`` has only an unmerged
  ``changes-requested`` v1 Waipio series as of ``2026-12-10``); patches 5–7
  supply a self-contained SM8450 CAMSS D-PHY and C-PHY implementation verified
  on ``mb009``.
- **``s6e3hc3`` HBM sysfs ABI:** The custom ``hbm`` and ``panel_state`` sysfs
  attributes are opt-in controls for under-display optical fingerprint
  illumination and should be treated as an RFC point for upstream DRM review.
- **Out-of-tree dependencies / companions:** ``omnipha_sm8450_defconfig``,
  ``tools/s6e3hc3_hbm.py``, ``tools/gt2pro_hybrid_dtb.py``, and
  ``arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts`` stay out-of-tree.

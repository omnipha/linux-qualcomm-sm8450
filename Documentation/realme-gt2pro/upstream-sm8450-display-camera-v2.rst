.. SPDX-License-Identifier: GPL-2.0

===========================================================================
Cover Letter: SM8450 Display (S6E3HC3) + Camera/CAMSS v2 (Upstream Prep)
===========================================================================

:Branch: ``upstream/sm8450-display-camera-v2`` (follow-up on ``upstream/sm8450-display-camera-v1`` ``524abe457``)
:Base: Vanilla Linux ``v7.3`` (commit ``7bce4cd95062``, kernel.org ``v7.3`` import)
:Status: **Preparation only — NOT sent upstream**

Scope
=====

This branch refreshes the SM8450 display and camera upstream-preparation
series (originally assembled on ``upstream/sm8450-display-camera-v1``) to
incorporate the measured ``gc02m1`` Bayer CFA correction from issue ``#111``
without rewriting the existing remote ``v1`` history:

1. **Unchanged base series (patches 1–16 + reference patch 17):**
   - Display stack (``samsung,s6e3hc3.yaml``, ``drm/msm`` DSC 1.2 444 + CMD
     ``INTF_CONFIG2``, ``panel-samsung-s6e3hc3``), ``camcc-sm8450`` XO parking /
     GDSC retention, ``qcom,sm8450-camss`` binding + driver + ``sm8450.dtsi``
     node, ``s5kjn1`` 19.2 MHz PLLs, ``ak7377`` VCM, ``imx615``, ``imx766``,
     ``galaxycore,gc02m1.yaml`` + ``gc02m1.c``, and reference
     ``sm8450-realme-gt2pro.dts`` wiring (patch 17, ``3bea78187``,
     Not-for-upstream).

2. **``gc02m1`` Bayer follow-up (patch 18, ``8fb43b4c7``, upstreamable):**
   - Updates ``gc02m1_bayer.code`` in ``drivers/media/i2c/gc02m1.c`` from
     ``MEDIA_BUS_FMT_SBGGR10_1X10`` to ``MEDIA_BUS_FMT_SRGGB10_1X10`` to match
     the hardcoded Page 0 reg ``0x17=0x83`` (H-mirror + V-flip) and even
     Page 0/1 window offsets (``0x07..0x0e``, ``0x90..0x98``).
   - Retains ``gc02m1_mono`` (``MEDIA_BUS_FMT_Y10_1X10``) unchanged.

3. **Reference board DTS follow-up (patch 19, ``79d8833dd``, Not-for-upstream):**
   - Switches ``cci1_i2c0`` ``camera@37`` in ``sm8450-realme-gt2pro.dts`` from
     ``galaxycore,gc02m1b`` (``gc02m1b_ep``) to ``galaxycore,gc02m1``
     (``gc02m1_ep``).
   - **Source DTS vs ``vendor_boot_a``:** This source DTS update targets clean
     standalone DTBs. On the measured device (``mb009``), ``vendor_boot_a``
     still carries the legacy hybrid DTB (handled downstream on ``main`` by the
     out-of-series ``boot_a`` overlay ``drivers/soc/qcom/gt2pro_gc02m1.c`` /
     ``CONFIG_QCOM_GT2PRO_GC02M1_FIXUP``, intentionally excluded here).

Out-of-tree companions (``omnipha_sm8450_defconfig``, ``tools/s6e3hc3_hbm.py``,
``tools/gt2pro_hybrid_dtb.py``, ``drivers/soc/qcom/gt2pro_gc02m1*``, and
``arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts``) are not part of the
upstream-submittable patch set.

Follow-up Patch Order and Dependencies
======================================

On top of patches 1–17 from ``upstream/sm8450-display-camera-v1`` (see
``Documentation/realme-gt2pro/upstream-sm8450-display-camera-v1.rst``):

- **Patch 18 (upstreamable, applies directly after patch 16 on vanilla ``v7.3``):**
  ``media: i2c: gc02m1: report SRGGB10_1X10 for Bayer 0x17=0x83 flip``
  (``8fb43b4c7``) — modifies only ``drivers/media/i2c/gc02m1.c``.
- **Patch 19 (Reference / Not-for-upstream, applies after patch 17):**
  ``arm64: dts: qcom: sm8450-realme-gt2pro: switch macro camera@37 to gc02m1``
  (``79d8833dd``) — modifies only ``arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts``.

Verification (2026-12-16)
=========================

- **Vanilla ``v7.3`` ``git am`` application:** Patches 1–16 (``d35754c48..780e0ed50``)
  plus patch 18 (``8fb43b4c7``) applied sequentially via ``git am`` onto vanilla
  ``v7.3`` (``7bce4cd95062``) in a detached worktree with **0 conflicts**.
- **Checkpatch:** ``scripts/checkpatch.pl --strict`` passed with **0 errors,
  0 warnings, 0 checks** on both follow-up patches (``8fb43b4c7``,
  ``79d8833dd``) and across all 17 exported upstreamable patches. Exception: on
  older patches adding new SPDX-tagged files, ``scripts/spdxcheck.py`` raised
  ``ModuleNotFoundError: No module named 'ply'`` (neither follow-up patch adds
  new SPDX headers).
- **Isolated arm64 compile (``ARCH=arm64 LLVM=1 PAHOLE=0 W=1`` with out-of-tree
  ``omnipha_sm8450_defconfig``):**
  - On ``v7.3`` + 17 upstreamable patches: ``drivers/media/i2c/gc02m1.o``
    compiled cleanly (**0 errors, 0 warnings**).
  - On ``upstream/sm8450-display-camera-v2``: ``drivers/media/i2c/gc02m1.o``
    (**0 errors, 0 warnings**), ``qcom/sm8450-realme-gt2pro.dtb``, and
    ``qcom/sm8450-qrd.dtb`` compiled cleanly.
- **Mono/Bayer regression tests (``tools/testing/gt2pro/test_gc02m1_bayer_phase.py``):**
  - Full suite on ``main`` ``./out``: **5/5 passed**.
  - Isolated ELF check (``test_compiled_gc02m1_bayer_and_mono_variants``) on
    ``gc02m1.o`` from ``v7.3`` + 17 upstreamable patches: **1/1 passed**
    (``gc02m1_bayer == MEDIA_BUS_FMT_SRGGB10_1X10``, ``gc02m1_mono ==
    MEDIA_BUS_FMT_Y10_1X10``, ``gc02m1_of_match`` intact).
  - Isolated ELF + DTB checks on ``upstream/sm8450-display-camera-v2``:
    **2/2 passed** (confirming ``sm8450-realme-gt2pro.dtb`` binds
    ``galaxycore,gc02m1`` without ``gc02m1b``).

Hardware Runtime and Scope Limitations
======================================

- **Measured unit (``mb009``, realme GT 2 Pro ``RMX3300``, device ``RE547F``):**
  On ``main`` kernel ``7.3.0-ga33e29d63d03`` (``a33e29d63``, ``2026-12-16``),
  ``#111`` verified ``gc02m1 10-0037 -> msm_csiphy5 -> msm_csid0 ->
  msm_vfe0_rdi0`` streaming ``SRGGB10_1X10`` / ``/dev/video0`` ``pRAA``,
  unsaturated black-level-subtracted optical phase (``2.13x`` ``B/R`` shift
  under ``white:flash=64`` vs room bulb at identical ``1/38`` s, ISO ``156``),
  4/4 ``dng_validate rc=0`` DNGs (Macro ``CFAPattern2=0 1 1 2`` ``RGGB``,
  ``BlackLevel=64``), and 4-camera regression (revalidated by supervisor on
  ``2026-12-16``; ``#111`` closed).
- **Non-generalizability limitation:** Physical optical phase was measured on
  one ``RMX3300`` unit with this driver's hardcoded ``0x17=0x83`` + even Page
  0/1 window offsets. Effects on other GC02M1 boards/modules, ``RMX3301``, or
  genuine monochrome ``gc02m1b`` hardware are not automatically proven;
  ``gc02m1_mono`` (``Y10_1X10``) is retained unchanged, and any future upstream
  addition of ``V4L2_CID_HFLIP``/``V4L2_CID_VFLIP`` or alternate crop tables
  must derive the media bus format per flip/offset state.

Known Gaps and Remaining Review
===============================

- ``#25`` remains open (``BU63169`` OIS ``#53`` and upstream SM8450 CAMSS gap).
- ``#107`` (owner visual photo check), ``#115`` (real ``.dcp`` colour
  calibration including Macro), ``#116`` (userspace camera packaging/upstream),
  ``#124`` (owner review), and external upstream maintainer review remain open.

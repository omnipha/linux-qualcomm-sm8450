.. SPDX-License-Identifier: GPL-2.0

===========================================================================
Cover Letter: Goodix TEE-mode Fingerprint + QSEECOM TEE v1 (Upstream Prep)
===========================================================================

:Branch: ``upstream/goodix-qseecom-v1``
:Base: Vanilla Linux ``v7.3`` (commit ``7bce4cd95062``, kernel.org ``v7.3`` import)
:Status: **Preparation only — NOT sent upstream**

Scope
=====

This series prepares the kernel stack required to drive TrustZone-owned
Goodix SPI fingerprint sensors (such as the Goodix optical G7 on Qualcomm
SM8450 / realme GT 2 Pro) through the Linux TEE subsystem and a minimal
normal-world power/reset/IRQ platform driver:

1. Contiguous ELF32/ELF64 MDT image assembly helpers in ``qcom_mdt_loader``.
2. QSEECOM application load/shutdown and listener registration/servicing
   hooks in ``qcom_scm``, plus the ``qcom,sm8450`` and ``realme,gt2pro``
   machine allowlist entries.
3. Userspace QSEECOM TEE backend (``drivers/tee/qseecom/``,
   ``TEE_IMPL_ID_QSEECOM=5``) exposing ``/dev/teeX`` and ``/dev/teeprivX``.
4. DT binding schema for TEE-mode Goodix fingerprint sensors.
5. ``goodix_fp_spi`` platform driver managing sensor supply, reset GPIO,
   and wake-capable interrupt with ``/dev/goodix_fp`` ioctl/netlink ABI.
6. Reference board DTS wiring for ``sm8450-realme-gt2pro.dts`` (marked
   **Not-for-upstream** because the board DTS itself is out-of-tree).

Defconfig fragments (such as ``arch/arm64/configs/omnipha_sm8450_defconfig``
enabling ``CONFIG_QCOM_MDT_LOADER=y``, ``CONFIG_QCOM_QSEECOM=y``,
``CONFIG_TEE=y``, ``CONFIG_TEE_QSEECOM=y``, and
``CONFIG_INPUT_GOODIX_FP_SPI=y``) are intentionally kept **out-of-tree** and
are not part of this patch series.

Patch Order and Dependencies
============================

Patches must be applied in the following dependency order:

1. ``soc: qcom: mdt_loader: add contiguous image helpers with ELF64 support``
   (``34b0fa22b``)

   Adds ``qcom_mdt_get_image_size()`` and ``qcom_mdt_read_image()`` with
   ``ELFCLASS32``/``ELFCLASS64`` support and makes ``CONFIG_QCOM_MDT_LOADER``
   user-selectable.

2. ``firmware: qcom: scm: add QSEECOM app load/shutdown and listener hooks``
   (``181414324``)

   Adds ``qcom_scm_qseecom_app_load()``, ``qcom_scm_qseecom_app_shutdown()``,
   ``qcom_scm_qseecom_listener_register()`` / ``unregister()``, inline listener
   servicing inside ``qcom_scm_qseecom_call()``, ``qcom_qseecom_tee``
   platform device registration, and ``qcom,sm8450`` / ``realme,gt2pro``
   allowlist entries.

3. ``tee: qcom: add QSEECOM TEE userspace ABI driver``
   (``aa51965bd``)

   Depends on patches 1 and 2. Adds ``drivers/tee/qseecom/``,
   ``Documentation/tee/qseecom.rst``, and the ``QUALCOMM QSEECOM TEE DRIVER``
   ``MAINTAINERS`` entry.

4. ``dt-bindings: input: add Goodix fingerprint sensor``
   (``1445500c0``)

   Adds ``Documentation/devicetree/bindings/input/goodix-fingerprint.yaml`` and
   the ``GOODIX FINGERPRINT SENSOR DRIVER`` ``MAINTAINERS`` entry.

5. ``input: misc: add Goodix SPI fingerprint sensor driver``
   (``a92144fbd``)

   Depends on patch 4 (binding). Adds ``drivers/input/misc/goodix_fp_spi.c``,
   ``Documentation/input/devices/goodix-fp-spi.rst``, and updates
   ``MAINTAINERS``.

6. ``arm64: dts: qcom: sm8450-realme-gt2pro: wire Goodix fingerprint sensor``
   (``681be912b``) **[Reference / Not-for-upstream]**

   Depends on patch 4 and out-of-tree ``sm8450-realme-gt2pro.dts``. Does not
   apply to vanilla ``v7.3`` and is included strictly as a reference patch.

Build and Style Verification
============================

- **Checkpatch:** ``scripts/checkpatch.pl --strict`` run across all 6
  exported patches after adding ``MAINTAINERS`` entries to patches 3–5:
  **0 errors, 0 warnings, 0 checks**.
- **Vanilla ``v7.3`` ``git am`` re-check:** Patches 1–5 re-verified with
  ``git am`` onto vanilla ``v7.3`` (``7bce4cd95062``) in a scratch worktree
  after the ``MAINTAINERS`` additions (clean apply; no full rebuild needed
  for ``MAINTAINERS``-only updates).
- **Vanilla ``v7.3`` step-by-step build test:** Patches 1–5 were applied
  sequentially via ``git am`` onto vanilla ``v7.3`` (``7bce4cd95062``) in a
  detached worktree and built at every single step using
  ``ARCH=arm64 LLVM=1`` (Ubuntu Clang 21.1.8 / LLD 21.1.8) with
  ``omnipha_sm8450_defconfig`` (``CONFIG_TEE_QSEECOM=y`` enabled from patch 3,
  ``CONFIG_INPUT_GOODIX_FP_SPI=y`` enabled from patch 5) plus ``W=1`` on the
  modified/added driver objects (0 warnings, 0 errors):

  - Step 1 (patch 1): ``Image`` + ``modules`` + ``W=1 mdt_loader.o`` — PASS
  - Step 2 (patch 2): ``Image`` + ``modules`` + ``W=1 qcom_scm.o`` — PASS
  - Step 3 (patch 3): ``Image`` + ``modules`` + ``W=1 core.o qcom_scm.o`` — PASS
  - Step 4 (patch 4): ``dtbs`` — PASS
  - Step 5 (patch 5): ``Image`` + ``modules`` + ``W=1 goodix_fp_spi.o`` — PASS

- **Full branch build (including patch 6):** Built ``Image``, ``modules``, and
  ``qcom/sm8450-realme-gt2pro.dtb`` on ``upstream/goodix-qseecom-v1`` with
  ``omnipha_sm8450_defconfig`` (``ARCH=arm64 LLVM=1``) — PASS.

Tested-on (Hardware Runtime)
============================

- **Device:** realme GT 2 Pro (``RMX3300``, device ``RE547F``, Qualcomm
  ``SM8450`` / ``taro``, test unit ``mb009``)
- **Kernel measured on device:** ``7.3.0-gefce0ec0d060`` /
  ``7.3.0-g425db4ed8302-dirty`` (``2026-12-11``, pre-cleanup ``main`` stack;
  this v1 prep branch differs only in style cleanups, Kconfig hunk placement,
  documentation trimming, and adding ``qcom,sm8450`` to the QSEECOM allowlist)
- **Verified functionality on hardware:**
  - ``qcom_scm`` QSEECOM version ``0x1402000``, ``/dev/tee0`` (``impl_id=5``)
    and ``/dev/teepriv0`` (``gen_caps=0x2``) registration.
  - ELF64 ``goodixfp.mdt`` load/invoke/unload and QSEE FS (``0xa``) / GPFS
    (``0x7000``) / read-only RPMB (``0x2000``) listener roundtrips.
  - ``goodix_fp_spi`` probe (``irq=178``, ``pm8350c_l11`` 3.0 V, ``gpio41``
    reset, ``gpio40`` IRQ), ``GF_NETLINK_PROTO`` 25 IRQ delivery, and
    ``uinput-goodix`` key events.
  - Oplus G7 TA init, optical HBM capture, read-only zero-template
    authenticate path (up to ``1001,2`` ``GF_ERROR_BAD_PARAMS``), and
    ``keymaster64`` ``(517,2)`` -> ``goodixfp`` ``(1000,10)`` HMAC key
    provisioning.

Known Gaps and Out-of-Scope Items
=================================

- **Gatekeeper / HAT minting (``blocked-at-0x21001``, issue #58):**
  ``keymaster_a`` hardcodes physical RPMB storage (listener ``0x2000`` over
  UFS WLUN ``0xC4``) with no non-RPMB fallback backend. Hardware RPMB writes
  (``0x103``) stay disabled without an explicit owner policy decision, so
  ``GK_ENROLL_TEE`` (``0x21001``) stops at ``0x103`` and Hardware Auth Token
  (HAT) minting remains disabled.
- **Enrollment and template persistence:** Out of scope for this series; no
  fingerprint templates are created or persisted.
- **Out-of-tree dependencies / companions:** Userspace QSEE storage listeners,
  TA HAL tooling, and the ``panel-samsung-s6e3hc3`` HBM sysfs helper remain
  out-of-tree and are not included in this series.
- **Upstream ABI open questions:** As documented in
  ``Documentation/tee/qseecom.rst`` and
  ``Documentation/input/devices/goodix-fp-spi.rst``, the ``TEE_IOC_OPEN_SESSION``
  application-name memref convention (zero UUID) and the inherited
  ``/dev/goodix_fp`` ioctl / netlink protocol 25 ABI are noted as unsettled
  RFC points for upstream review.

# Camera Userspace Debian & Upstream Integration Gaps (`#116`) — realme GT 2 Pro (`mb009`)

Upstream tracking document and patch series for [issue #116](https://github.com/omnipha/linux-qualcomm-sm8450/issues/116) on `mb009` (`RMX3300`, SM8450).

## Measured Package Baseline (`mb009`, `2026-12-14`)

- **Kernel:** `7.3.0-g152c42579f3e` (commit `89630982c`)
- **Debian `forky/main arm64` packages (unmodified binaries; `dpkg -V` clean):**
  - `megapixels` `2.1.0-1` (source `megapixels` `2.1.0-1`, no `debian/patches/`, upstream `https://gitlab.com/megapixels-org/Megapixels`, tag `2.1.0` commit `5fb1f24f1aeef80ea18224ab5829fda85653a4e8`, upstream `master` `578b1474e1c58829874c1a2c06844d34c9c82c56`)
  - `libmegapixels1` `0.2.3-1+b1` (source `libmegapixels` `0.2.3-1`, no `debian/patches/`, upstream `https://gitlab.com/megapixels-org/libmegapixels`, tag `0.2.3` commit `d50bf166972df4252d127f72f90986892f3cd901`, upstream `master` `1f86f248a835bd1cf92752a1a7cac471d65a403e`)
  - `libdng1` `0.2.2-1` (source `libdng` `0.2.2-1`, no `debian/patches/`, upstream `https://gitlab.com/megapixels-org/libdng`, tag `0.2.2` / `master` commit `438df53ee06d9f21202e0398c90a9c3bf9e86591`)
- **Active local `LD_PRELOAD` workarounds (kept installed in `/usr/local/lib` via [`gt2pro-rootfs-sync`](gt2pro-rootfs-sync) and `/usr/local/bin/megapixels`):**
  - [`gt2pro-megapixels-quit-fix.c`](gt2pro-megapixels-quit-fix.c) (`/usr/local/lib/gt2pro-megapixels-quit-fix.so`)
  - [`gt2pro-megapixels-stride-fix.c`](gt2pro-megapixels-stride-fix.c) (`/usr/local/lib/gt2pro-megapixels-stride-fix.so`)
  - [`gt2pro-megapixels-mono-fix.c`](gt2pro-megapixels-mono-fix.c) (`/usr/local/lib/gt2pro-megapixels-mono-fix.so`)
  - [`gt2pro-megapixels-flash-fix.c`](gt2pro-megapixels-flash-fix.c) (`/usr/local/lib/gt2pro-megapixels-flash-fix.so`) + [`82-gt2pro-camera-flash.rules`](82-gt2pro-camera-flash.rules)
  - [`gt2pro-megapixels-dcp-fix.c`](gt2pro-megapixels-dcp-fix.c) (`/usr/local/lib/gt2pro-megapixels-dcp-fix.so`)

## Upstream Patch Series

Apply in dependency order (`libdng` -> `libmegapixels` -> `megapixels`).

### 1. `libdng` (base: tag `0.2.2` / `master` `438df53ee06d9f21202e0398c90a9c3bf9e86591`, Debian `libdng 0.2.2-1`)

1. [patches/libdng/0001-libdng-use-packed-row-stride-when-writing-repacked-D.patch](patches/libdng/0001-libdng-use-packed-row-stride-when-writing-repacked-D.patch) (Gap 2)
   - Uses tightly packed row stride (`(width * bit_depth + 7) / 8`) when writing `raw_frame` after `libdng_repack()` (or when `dng->stride == 0`), allocates `packed_stride * height`, frees `raw_frame` on early error paths, and adds `write_repacked_with_stride` in `tests/check_dng.c`.
2. [patches/libdng/0002-libdng-add-monochrome-Y10P-and-PHOTOMETRIC_LINEARRAW.patch](patches/libdng/0002-libdng-add-monochrome-Y10P-and-PHOTOMETRIC_LINEARRAW.patch) (Gap 3)
   - Adds `V4L2_PIX_FMT_Y10P` (`CFA_NONE`, 10-bit `repack=true`) to `pixelformat_lut[]`, emits `PHOTOMETRIC_LINEARRAW` (`34892`) without `CFARepeatPatternDim`/`CFAPattern` when `cfapattern` is all zero, and adds `write_monochrome_y10p_dng` in `tests/check_dng.c`.

### 2. `libmegapixels` (base: tag `0.2.3` `d50bf166972df4252d127f72f90986892f3cd901` and `master` `1f86f248a835bd1cf92752a1a7cac471d65a403e`, Debian `libmegapixels 0.2.3-1`)

1. [patches/libmegapixels/0001-mode-add-monochrome-Y10P-MEDIA_BUS_FMT_Y10_1X10-form.patch](patches/libmegapixels/0001-mode-add-monochrome-Y10P-MEDIA_BUS_FMT_Y10_1X10-form.patch) (Gap 3)
   - Adds `Y10P` (`V4L2_PIX_FMT_Y10P`, `MEDIA_BUS_FMT_Y10_1X10`, `LIBMEGAPIXELS_CFA_NONE`, 10 bpp) to `mode_lut[]` and `libmegapixels_mode_is_packed()`, plus `bytesused_for_y10p` in `tests/check_mode.c`.
2. [patches/libmegapixels/0002-flash-implement-sysfs-flash_off-multi-LED-FlashPath-.patch](patches/libmegapixels/0002-flash-implement-sysfs-flash_off-multi-LED-FlashPath-.patch) (Gap 4)
   - Writes `0\n` to primary and auxiliary `flash_strobe` nodes in `libmegapixels_flash_off()` and `libmegapixels_close()` and restores active torch `brightness` after strobe_set(false); extends `FlashPath` parsing in `src/parse.c` to accept a single path or a list/array of LED paths; exports `libmegapixels_flash_led_count()`, `libmegapixels_flash_set/get_mode()`, `libmegapixels_torch_supported()`, and `libmegapixels_torch_set/get()`.

### 3. `megapixels` (base: `master` `578b1474e1c58829874c1a2c06844d34c9c82c56`, Debian `megapixels 2.1.0-1` at tag `2.1.0` `5fb1f24f1aeef80ea18224ab5829fda85653a4e8`)

1. [patches/megapixels/0001-pipeline-enable-ordered-teardown-in-release-builds.patch](patches/megapixels/0001-pipeline-enable-ordered-teardown-in-release-builds.patch) (Gap 1)
   - Runs `shutdown()` cleanup unconditionally in release builds, stops/syncs `capture_source` on `megapixels-io` and joins `megapixels-pr`/`megapixels-zb` (releasing GL resources on the PR thread) before closing the camera and freeing `io_pipeline`, avoiding Mesa FD730/LLVM exit races and `io_pipeline` use-after-free.
2. [patches/megapixels/0002-camera-use-driver-reported-mode-stride-instead-of-8-.patch](patches/megapixels/0002-camera-use-driver-reported-mode-stride-instead-of-8-.patch) (Gap 2)
   - Uses `mode->stride` (`VIDIOC_G_FMT` `bytesperline`) when `>= row_bytes` (with `libmegapixels_mode_width_to_padding()` fallback when unset) in `camera.c`, `process_pipeline.c`, `gles2_debayer.c`, and `zbar_pipeline.c`, matching 16-byte `qcom-camss` RDI alignment without breaking 8-byte drivers.
3. [patches/megapixels/0003-debayer-zbar-add-monochrome-Y10P-support.patch](patches/megapixels/0003-debayer-zbar-add-monochrome-Y10P-support.patch) (Gap 3)
   - Handles `V4L2_PIX_FMT_Y10P` in `gles2_debayer.c` (`SHADER_DEBAYER_PACKED`, `PRECISION_HIGH`, `NULL` CFA -> `CFA_NONE`), `data/debayer_packed.frag` (`#if defined(FMT_Y10P)` grayscale luminance + gamma), and `zbar_pipeline.c`.
4. [patches/megapixels/0004-flash-add-torch-toggle-and-multi-LED-flash-mode-cont.patch](patches/megapixels/0004-flash-add-torch-toggle-and-multi-LED-flash-mode-cont.patch) (Gap 4)
   - Adds `app.torch` and `app.flash-mode` GActions, `torch-controls-button` and `flash-mode-button` in `data/camera.ui`, `.torch-on` / `.dual-flash-on` styles in `data/camera.css`, and state propagation across `main.c`, `io_pipeline.c`, `process_pipeline.c`, and `state.h`.
5. [patches/megapixels/0005-dcp-fix-calibration-search-path-loop-leak-and-file-c.patch](patches/megapixels/0005-dcp-fix-calibration-search-path-loop-leak-and-file-c.patch) (Gap 5)
   - Fixes `find_calibration_by_model()` pointer iteration (`const char **fmt = paths; *fmt; fmt++`), adds `stat()`/`S_ISREG()`/`R_OK` and `snprintf()` bounds checks, frees `config_home` on miss, guards unset `HOME`, and guards zero-length tone curves in `parse_calibration_file()`.
   - *Debian `2.1.0-1` backport note:* Debian `2.1.0-1` is at tag `2.1.0` (`5fb1f24`), which precedes upstream commits `1ea4030` (touching `src/process_pipeline.c` near `0002` hunk 4) and `f76ec99` (`dcp: fix file name loaded from home directory`, required alongside `0005` on `2.1.0`).

## `patch --dry-run` Verification (`2026-12-14`)

Verified sequentially with strict zero fuzz (`patch --dry-run -F0 -p1`) against clean upstream checkouts:

- **`libdng` @ tag `0.2.2` / `master` (`438df53`):**
  - `0001-libdng-use-packed-row-stride-when-writing-repacked-D.patch`: clean (`src/libdng.c`, `tests/check_dng.c`)
  - `0002-libdng-add-monochrome-Y10P-and-PHOTOMETRIC_LINEARRAW.patch`: clean (`src/dng.h`, `src/libdng.c`, `src/mode.c`, `tests/check_dng.c`)
- **`libmegapixels` @ tag `0.2.3` (`d50bf16`) and `master` (`1f86f24`):**
  - `0001-mode-add-monochrome-Y10P-MEDIA_BUS_FMT_Y10_1X10-form.patch`: clean on both `0.2.3` and `master` (`src/mode.c`, `tests/check_mode.c`)
  - `0002-flash-implement-sysfs-flash_off-multi-LED-FlashPath-.patch`: clean on both `0.2.3` and `master` (`include/libmegapixels.h`, `src/flash.c`, `src/flash.h`, `src/parse.c`, `src/pipeline.c`)
- **`megapixels` @ `master` (`578b147`):**
  - `0001-pipeline-enable-ordered-teardown-in-release-builds.patch`: clean (`src/flash.c`, `src/io_pipeline.c`, `src/main.c`, `src/pipeline.c`, `src/process_pipeline.c`, `src/rotation.c`, `src/zbar_pipeline.c`)
  - `0002-camera-use-driver-reported-mode-stride-instead-of-8-.patch`: clean (`src/camera.c`, `src/gles2_debayer.c`, `src/gles2_debayer.h`, `src/process_pipeline.c`, `src/zbar_pipeline.c`, `src/zbar_pipeline.h`)
  - `0003-debayer-zbar-add-monochrome-Y10P-support.patch`: clean (`data/debayer_packed.frag`, `src/gles2_debayer.c`, `src/zbar_pipeline.c`)
  - `0004-flash-add-torch-toggle-and-multi-LED-flash-mode-cont.patch`: clean (`data/camera.css`, `data/camera.ui`, `src/io_pipeline.c`, `src/main.c`, `src/process_pipeline.c`, `src/state.h`)
  - `0005-dcp-fix-calibration-search-path-loop-leak-and-file-c.patch`: clean (`src/dcp.c`)

*Syntax check (`gcc -fsyntax-only -Wall`):* `libdng` (`src/mode.c`, `src/repack.c`) and `libmegapixels` (`src/mode.c`, `src/flash.c`, `src/pipeline.c`) passed on `mb009`; full `meson` builds and runtime verification against unmodified distro packages remain pending upstream/distro integration.

## Acceptance Criteria Before Retiring Local `LD_PRELOAD` Fixes

Keep all five `/usr/local/lib/gt2pro-megapixels-*.so` libraries and `/usr/local/bin/megapixels` in place until Debian `forky/main arm64` packages ship all five fixes and each item is re-measured on `mb009` with `dpkg -V megapixels libmegapixels1 libdng1` clean and `LD_PRELOAD` unset:

1. `megapixels` exits cleanly (`0` SIGSEGV in `libgallium`/`libLLVM` across repeated launches/quits) without `gt2pro-megapixels-quit-fix.so`.
2. `imx615` (`3280x2464`, `6560x4928`) and `s5kjn1` (`4080x3072`) preview, DNG, and JPEG output are unskewed without `gt2pro-megapixels-stride-fix.so`.
3. `gc02m1` (`1600x1200` `Y10P`) previews in grayscale and writes `PHOTOMETRIC_LINEARRAW` (`34892`) DNGs without `gt2pro-megapixels-mono-fix.so`.
4. `white:flash` + `amber:flash` dual (`2x`) / single (`1x`) strobe and torch (`brightness`) work and deterministically reset `flash_strobe=0` before hardware timeout without `gt2pro-megapixels-flash-fix.so`.
5. `.dcp` calibration discovery searches `/proc/device-tree/compatible` entries across standard config directories without `gt2pro-megapixels-dcp-fix.so`.

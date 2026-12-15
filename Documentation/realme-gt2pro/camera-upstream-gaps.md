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
   - Adds `V4L2_PIX_FMT_Y10P` (`CFA_NONE`, 10-bit `repack=true`) to `pixelformat_lut[]`, emits `PHOTOMETRIC_LINEARRAW` (`34892`) without `CFARepeatPatternDim`/`CFAPattern` in the raw SubIFD when `cfapattern` is all zero, omits color-image IFD0 tags (`ColorMatrix1/2`, `ForwardMatrix1/2`, `AsShotNeutral`, `AnalogBalance`) for monochrome so DNG readers infer `fColorPlanes == 1` matching `SamplesPerPixel == 1`, clears `cfapattern` in `libdng_read()` on `PHOTOMETRIC_LINEARRAW`, updates `write_monochrome_y10p_dng` in `tests/check_dng.c`, and adds `Y10P.dng` to `tests/test_dng_validate.sh`.
3. [patches/libdng/0003-meson-do-not-overwrite-makedng-target-with-dumpdng.patch](patches/libdng/0003-meson-do-not-overwrite-makedng-target-with-dumpdng.patch)
   - Assigns `dumpdng` to its own Meson variable in `meson.build` instead of overwriting `makedng`, so `meson test --suite adobe` runs `tests/test_dng_validate.sh` with `build/makedng` rather than `build/dumpdng`.
4. [patches/libdng/0004-libdng-emit-and-read-CalibrationIlluminant1-2-tags.patch](patches/libdng/0004-libdng-emit-and-read-CalibrationIlluminant1-2-tags.patch) (`#117`)
   - Adds `libdng_set_calibration_illuminant_1/2()`, initializes `illuminant_1/2` to `LIBDNG_ILLUMINANT_UNKNOWN` in `libdng_new()`, emits `DNGTAG_CALIBRATIONILLUMINANT1/2` in `libdng_write_with_thumbnail()` when `!is_monochrome` alongside non-empty `ColorMatrix1/2` (when non-unknown), reads them back in `libdng_read()`, and covers dual-illuminant output in `tests/check_dng.c` and `tests/test_dng_validate.sh`.
5. [patches/libdng/0005-dcp-validate-DCP-bounds-require-ColorMatrix1-and-fre.patch](patches/libdng/0005-dcp-validate-DCP-bounds-require-ColorMatrix1-and-fre.patch) (`#117`)
   - Validates DCP file size, `IFD0` offset/tag count, tag payload bounds, and SRATIONAL denominators in `libdng_load_calibration_file()`, fixes `get_int32()`/`get_int16()` signed-shift UB, requires `ColorMatrix1`, parses atomically without mutating caller state on failure, frees temporary buffers, frees calibration arrays in `libdng_free()`, and adds `reject_corrupt_dcp` in `tests/check_dcp.c`.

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
   - Adds `app.torch` and `app.flash-mode` GActions, `torch-controls-button` and `flash-mode-button` in `data/camera.ui`, `.torch-on` / `.dual-flash-on` styles in `data/camera.css`, and state propagation across `main.c`, `io_pipeline.c`, `process_pipeline.c`, and `state.h`; disables flash immediately when `captures_remaining` reaches `0` (before `mp_process_pipeline_sync()` DNG writes and preview mode switch) so sysfs `flash_strobe` resets before hardware safety timeouts; and guards `burst_length` against `0`/in-flight overwrites from `main.c` while forcing `pipeline_changed = true` in `capture()`.
5. [patches/megapixels/0005-dcp-fix-calibration-search-path-loop-leak-and-file-c.patch](patches/megapixels/0005-dcp-fix-calibration-search-path-loop-leak-and-file-c.patch) (Gap 5)
   - Fixes `find_calibration_by_model()` pointer iteration (`const char **fmt = paths; *fmt; fmt++`), adds `stat()`/`S_ISREG()`/`R_OK` and `snprintf()` bounds checks, frees `config_home` on miss, guards unset `HOME`, and guards zero-length tone curves in `parse_calibration_file()`.
   - *Debian `2.1.0-1` backport note:* Debian `2.1.0-1` is at tag `2.1.0` (`5fb1f24`), which precedes upstream commits `1ea4030` (touching `src/process_pipeline.c` near `0002` hunk 4) and `f76ec99` (`dcp: fix file name loaded from home directory`, required alongside `0005` on `2.1.0`).
6. [patches/megapixels/0006-movie-add-VP8-VP9-Theora-GStreamer-fallbacks-and-fix.patch](patches/megapixels/0006-movie-add-VP8-VP9-Theora-GStreamer-fallbacks-and-fix.patch) (Movie recording without `ffmpeg` / `x264` / `openh264`)
   - Replaces `Gst.Registry.get().find_plugin("x264")` / unconditional `openh264enc ! h264parse` fallback in `mpegize.py` (`pipeline_264enc()`) with `Gst.ElementFactory.find()` selection across `x264enc` -> `openh264enc` + `h264parse` -> `vp8enc` (`deadline=1 target-bitrate=3145728 threads=4`) -> `vp9enc` -> `theoraenc`, raising `RuntimeError` if none is present.
   - Fixes `sa_read()` audio caps in `mpegize.py` from `U16LE` and integer `channel-mask=3` to `S16LE` and `channel-mask=(bitmask)0x3` matching `movie_audio_rec.c` (`PA_SAMPLE_S16LE`), handles `message::error` on the GStreamer bus, ensures the destination parent directory exists in `movie.sh.in`, and propagates `mpegize.py` exit codes out of `movie.sh`.
7. [patches/megapixels/0007-dng-omit-uncalibrated-ForwardMatrix1-and-ColorMatrix2.patch](patches/megapixels/0007-dng-omit-uncalibrated-ForwardMatrix1-and-ColorMatrix2.patch) (Uncalibrated CFA DNG metadata conformance)
   - Tracks `has_calibration` in `src/process_pipeline.c` (`update_state()`) and clears `state_proc.calibration` before filling preview/AAA fallbacks when `find_calibration()` returns `false`.
   - Gates `libdng_set_color_matrix_1/2()` and `libdng_set_forward_matrix_1/2()` in `save_dng()` on `has_calibration`, so uncalibrated captures retain `libdng_new()`'s `IDENTITY` `ColorMatrix1` and omit `ColorMatrix2` (which lacks `CalibrationIlluminant1/2`) and `ForwardMatrix1` (`sRGB_to_XYZD65`, which fails Adobe DNG SDK's XYZ D50 check).
8. [patches/megapixels/0008-dcp-dng-propagate-CalibrationIlluminant1-2-into-save.patch](patches/megapixels/0008-dcp-dng-propagate-CalibrationIlluminant1-2-into-save.patch) (`#117`)
   - Zero-initializes `MPCameraCalibration` in `parse_calibration_file()`, copies `illuminant_1/2` from `libdng_load_calibration_file()`, frees the temporary `libdng_info`, and passes `CalibrationIlluminant1/2` in `save_dng()` when `has_calibration` is `true`.
9. [patches/megapixels/0009-dcp-reject-corrupt-calibrations-and-free-tone_curve-.patch](patches/megapixels/0009-dcp-reject-corrupt-calibrations-and-free-tone_curve-.patch) (`#117`)
   - Adds `valid` and `free_calibration()` to `MPCameraCalibration`, rejects failed `libdng_load_calibration_file()` calls in `parse_calibration_file()`, frees prior `tone_curve`/calibration buffers in `update_state()` and `cleanup_gl()` so `tone_curve` neither leaks nor carries over across camera switches, falls back to the uncalibrated preview/AAA and DNG path when a `.dcp` fails to parse, and bounds-guards `tone_curve` indexing in `gles2_debayer_configure()`.

## `patch --dry-run` Verification (`2026-12-14`)

Verified sequentially with strict zero fuzz (`patch --dry-run -F0 -p1`) against clean upstream checkouts:

- **`libdng` @ tag `0.2.2` / `master` (`438df53`):**
  - `0001-libdng-use-packed-row-stride-when-writing-repacked-D.patch`: clean (`src/libdng.c`, `tests/check_dng.c`)
  - `0002-libdng-add-monochrome-Y10P-and-PHOTOMETRIC_LINEARRAW.patch`: clean (`src/dng.h`, `src/libdng.c`, `src/mode.c`, `tests/check_dng.c`, `tests/test_dng_validate.sh`; re-verified `2026-12-15`)
  - `0003-meson-do-not-overwrite-makedng-target-with-dumpdng.patch`: clean (`meson.build`; verified `2026-12-15`)
- **`libmegapixels` @ tag `0.2.3` (`d50bf16`) and `master` (`1f86f24`):**
  - `0001-mode-add-monochrome-Y10P-MEDIA_BUS_FMT_Y10_1X10-form.patch`: clean on both `0.2.3` and `master` (`src/mode.c`, `tests/check_mode.c`)
  - `0002-flash-implement-sysfs-flash_off-multi-LED-FlashPath-.patch`: clean on both `0.2.3` and `master` (`include/libmegapixels.h`, `src/flash.c`, `src/flash.h`, `src/parse.c`, `src/pipeline.c`)
- **`megapixels` @ `master` (`578b147`):**
  - `0001-pipeline-enable-ordered-teardown-in-release-builds.patch`: clean (`src/flash.c`, `src/io_pipeline.c`, `src/main.c`, `src/pipeline.c`, `src/process_pipeline.c`, `src/rotation.c`, `src/zbar_pipeline.c`)
  - `0002-camera-use-driver-reported-mode-stride-instead-of-8-.patch`: clean (`src/camera.c`, `src/gles2_debayer.c`, `src/gles2_debayer.h`, `src/process_pipeline.c`, `src/zbar_pipeline.c`, `src/zbar_pipeline.h`)
  - `0003-debayer-zbar-add-monochrome-Y10P-support.patch`: clean (`data/debayer_packed.frag`, `src/gles2_debayer.c`, `src/zbar_pipeline.c`)
  - `0004-flash-add-torch-toggle-and-multi-LED-flash-mode-cont.patch`: clean (`data/camera.css`, `data/camera.ui`, `src/io_pipeline.c`, `src/main.c`, `src/process_pipeline.c`, `src/state.h`)
  - `0005-dcp-fix-calibration-search-path-loop-leak-and-file-c.patch`: clean (`src/dcp.c`)
  - `0006-movie-add-VP8-VP9-Theora-GStreamer-fallbacks-and-fix.patch`: clean (`movie.sh.in`, `mpegize.py`; verified `2026-12-15`)

*Syntax check (`gcc -fsyntax-only -Wall`):* `libdng` (`src/mode.c`, `src/repack.c`) and `libmegapixels` (`src/mode.c`, `src/flash.c`, `src/pipeline.c`) passed on `mb009`.

## Isolated Meson Build & Test Verification (`2026-12-14`)

Verified full sequential `git am` + `meson setup` / `meson compile` / `meson test` / `meson install` in dependency order (`libdng` -> `libmegapixels` -> `megapixels`) into an isolated user-owned prefix (`~/sm8450-116-env/prefix`) using unpacked Debian `forky/main arm64` build dependencies (`meson 1.12.1`, `ninja 1.13.2`, `pkgconf 2.5.1`, `gcc 16.2.0`) without modifying installed system packages (`dpkg -V libdng1 libmegapixels1 megapixels` clean) or local `LD_PRELOAD` workarounds:

- **`libdng` `0.2.2` (base `438df53`):**
  - *Defect fixed during test verification:* Initial `meson test` failed `libdng:check_dng` on the two newly added tests (`write_repacked_with_stride` and `write_monochrome_y10p_dng`) with `MissingRequired: TIFF directory is missing required "StripOffsets" field.` because `8x4` (< `16x16`) caused `libdng_write_with_thumbnail()`'s `width >> 4` / `height >> 4` auto-thumbnail calculation to emit a `0x0` IFD0 with zero scanlines. Updated both test cases in `0001` (`16x16`, stride `32`, `20*16` repacked bytes) and `0002` (`16x16` `Y10P`) to use valid `>= 16x16` dimensions.
  - *Build & install:* `meson setup build --prefix="$PREFIX" --libdir=lib -Dman-pages=disabled && meson compile -C build && meson install -C build` (`libdng.so.1.2.0`, `makedng`, `dumpdng`, `libdng.pc`).
  - *Tests:* `meson test -C build --print-errorlogs`: `4/4` passed (`check_mode`: 3 tests / 72 assertions, `check_dng`: 4 tests / 127 assertions, `check_dcp`: 1 test / 28 assertions, `check_repack`: 2 tests / 2 assertions). `dng_validate` was absent during the `2026-12-14` run; see the `2026-12-15` Adobe `dng_validate` verification below.
- **`libmegapixels` `0.2.3` (bases `1f86f24` `master` and `d50bf16` tag `0.2.3`):**
  - *Build & install:* `meson setup build --prefix="$PREFIX" --libdir=lib && meson compile -C build && meson install -C build` (`libmegapixels.so.1.1.0`, `megapixels-{findconfig,getframe,configlint,sensorprofile}`, `libmegapixels.pc`).
  - *Tests:* `meson test -C build --print-errorlogs` passed `1/1` on both `master` (`1f86f24`) and tag `0.2.3` (`d50bf16`) (`check_mode`: 4 tests / 15 assertions, including `bytesused_for_y10p`). `megapixels-configlint Documentation/realme-gt2pro/realme,gt2pro.conf` exited `0`.
- **`megapixels` `2.1.0` (base `578b147` `master`):**
  - *Defects fixed during flash runtime verification:*
    1. In `src/io_pipeline.c` (`on_frame()`), `mp_flash_disable()` ran after `mp_process_pipeline_sync()` (waiting for up to 11 × 16 MB DNG writes + GL thumbnail readback) and `mp_camera_stop_capture()` / `libmegapixels_select_mode()` / `mp_camera_start_capture()`, causing an 11-frame dual-LED capture to hold `flash_strobe=1` for `1671.7 ms` and trip `flash-timeout-exceeded` at `t=1558.8 ms` (`1239.9 ms` elapsed vs `1.28 s` PM8350C `flash_timeout`). Moved `mp_flash_disable()` to immediately on `captures_remaining == 0` in `0004`.
    2. `app.torch` / `app.flash-mode` call `update_io_pipeline()` with `state.burst_length == 0`, overwriting `state_io.burst_length = 0` and clearing `pipeline_changed = false`, so a subsequent `capture()` left `state_proc.burst_length == 0` (`0` DNGs written) whenever `pipeline_changed` was `false`. Guarded `state_io.burst_length` against `0`/in-flight updates in `update_state()` and forced `pipeline_changed = true` before `update_process_pipeline()` in `capture()` in `0004`.
  - *Build & install:* `meson setup build --prefix="$PREFIX" --libdir=lib --buildtype=release && meson compile -C build && meson install -C build` (rebuilt cleanly into `~/sm8450-116-env/prefix` after `0004` and `0006`, linked against isolated `libmegapixels 1.1.0` and `libdng 1.2.0`, `0` warnings in patched files); `meson setup build-debug --prefix="$PREFIX" --libdir=lib --buildtype=debug && meson compile -C build-debug` also compiled cleanly.
  - *Tests:* `meson test -C build --print-errorlogs` reported `No tests defined.` (`0` upstream automated tests).
- *Untested / still open:* Upstream patch acceptance and verification against unmodified Debian `forky/main arm64` packages remain open/not known (`libdng` monochrome `LinearRaw` conformance and `meson.build` `adobe` suite fixes were verified in the `2026-12-15` post-fix run below).

## Isolated Runtime Verification (`mb009`, `2026-12-14`)

Verified the isolated patched builds (`~/sm8450-116-env/prefix/bin/megapixels`, `libmegapixels.so.1.1.0`, `libdng.so.1.2.0`, `dumpdng`) live against `mb009` (`RMX3300`, kernel `7.3.0-g152c42579f3e`, commit `5838591a2`) on the active `deck`/`keel` Wayland session (`tty7`, `session 3`, `seat0`) with `LD_PRELOAD` unset, `LD_LIBRARY_PATH=/home/user/sm8450-116-env/prefix/lib`, and `XDG_CONFIG_HOME` staging `qcom,waipio-mtp.conf -> /etc/megapixels/config/realme,gt2pro.conf` (required because the isolated Meson build omitted `--sysconfdir=/etc`, leaving `SYSCONFDIR` relative as `etc`):

- **Process link & startup:** `/proc/<pid>/maps` confirmed `/home/user/sm8450-116-env/prefix/lib/libmegapixels.so.1.1.0` and `/home/user/sm8450-116-env/prefix/lib/libdng.so.1.2.0` loaded with zero `gt2pro-megapixels-*.so`. Startup logged `Initialized OpenGL ES 3.2`, `Found postprocessor script at /home/user/sm8450-116-env/prefix/share/megapixels/movie.sh`, `Using shader /org/postmarketos/Megapixels/debayer.vert and /org/postmarketos/Megapixels/debayer_packed.frag`, and `org.gtk.Actions.List` exposed `torch` and `flash-mode`. Non-blocking pre-existing/uncalibrated messages: `Could not open /dev/media` (4x), upstream `GtkDropDown:factory` `Gtk-CRITICAL` (2x), `No calibration for <camera>` (expected without `.dcp` files), and `MPCamera: VIDIOC_QBUF error 22, Invalid argument` during burst/switch streamoff.
- **All 4 sensors (`media-ctl`, `v4l2-ctl`, GUI `grim`, `app.capture`, isolated `dumpdng`):**
  - `Rear` (`imx766 10-0010` -> `msm_csiphy1` -> `msm_csid0` -> `msm_vfe0_rdi0`): `SRGGB10_1X10` / `pRAA` `4096x3072`, `bytesperline=5120`, `sizeimage=15728640`; DNG `15877632` B (`CFA 0 1 1 2`), `dumpdng` `15728640` B (`rc=0`), postprocessed JPEG `3072x4096` (3 components).
  - `Ultrawide` (`s5kjn1 11-0010` -> `msm_csiphy3` -> `msm_csid0` -> `msm_vfe0_rdi0`): `SGRBG10_1X10` / `pgAA` `4080x3072`, `bytesperline=5104` (16-byte padded), `sizeimage=15679488`; DNG `15815616` B (`CFA 1 0 2 1`), `dumpdng` `15667200` B (`rc=0`, unpadded), postprocessed JPEG `3072x4080` (3 components).
  - `Front` (`imx615 9-0010` -> `msm_csiphy4` -> `msm_csid0` -> `msm_vfe0_rdi0`): `SRGGB10_1X10` / `pRAA` `6560x4928`, `bytesperline=8208` (16-byte padded), `sizeimage=40449024`; DNG `40789976` B (`CFA 0 1 1 2`), `dumpdng` `40409600` B (`rc=0`, unpadded).
  - `Macro` (`gc02m1 8-0037` -> `msm_csiphy5` -> `msm_csid0` -> `msm_vfe0_rdi0`): `Y10_1X10` / `Y10P` `1600x1200`, `bytesperline=2000`, `sizeimage=2400000`; DNG `2424012` B (`Photometric Interpretation: Linear Raw`, no `CFAPattern`), `dumpdng` `2400000` B (`rc=0`), postprocessed JPEG `1200x1600` (1 component).
- **Torch, multi-LED flash mode, `.dcp` lookup, & teardown:**
  - `app.torch` on `Rear` toggled `/sys/class/leds/white:flash/brightness` `0 -> 255 -> 0`; `torch-controls-button` appeared on `Rear` and hid on `Ultrawide`/`Front`/`Macro`.
  - With a temporary dual-LED `FlashPath: ("/sys/class/leds/white:flash", "/sys/class/leds/amber:flash")` config, `flash-mode-button` displayed `2x` and `app.flash-mode` toggled `2x -> 1x`.
  - With a temporary `qcom,mtp,Rear.dcp` symlink under `$XDG_CONFIG_HOME/megapixels/config/` (matching the 3rd string of `/proc/device-tree/compatible`), `megapixels` logged `Found calibration file at .../qcom,mtp,Rear.dcp`.
  - `app.quit` exited with status `0` across all isolated GUI launches (`5` initial runs + post-fix flash verification run) with `0` crashes or camera/LED kernel errors (`dmesg`).
- **On-capture `flash_strobe` reset & brightness restoration (`mb009`, `2026-12-14`, ~10 ms sysfs polling):**
  - With `LD_PRELOAD` unset, `LD_LIBRARY_PATH=/home/user/sm8450-116-env/prefix/lib`, temporary `XDG_CONFIG_HOME` staging `FlashPath: ("/sys/class/leds/white:flash", "/sys/class/leds/amber:flash")`, and `FLASH` toggled `on` via `/dev/input/event3` (`(305, 110)`):
  - *Pre-fix failure (dark-room `11`-frame burst `0.dng..10.dng`, `2x` dual-LED, torch off):* both `white:flash/flash_strobe` and `amber:flash/flash_strobe` transitioned `0 -> 1` at `t=318.9 ms`, tripped `flash_fault=flash-timeout-exceeded` at `t=1558.8 ms` (`1239.9 ms` elapsed vs `1280000` us `flash_timeout`), and cleared to `0` only at `t=1990.6 ms` (`1671.7 ms` elapsed).
  - *Post-fix `2x` dual-LED (torch off, `3`-frame burst):* both `white:flash` and `amber:flash` `flash_strobe` transitioned `0 -> 1` at `t=340.3 ms` -> `0` at `t=470.4 ms` (`130.1 ms` elapsed, `< 1.28 s`, `0` faults), `brightness=0`, producing `IMG20261214222527.dng` (`15877632` B) + `.jpg` (`2182250` B).
  - *Post-fix `2x` dual-LED with torch active (`app.torch`, `11`-frame burst `0.dng..10.dng`):* `white:flash` held `brightness=255` (`flash_strobe=1`), `amber:flash/flash_strobe` transitioned `0 -> 1` at `t=299.3 ms` -> `0` at `t=706.9 ms` (`407.6 ms` elapsed, `< 1.28 s`, `0` faults), `white:flash/brightness=255` was restored post-strobe (`0` faults), producing `IMG20261214222533.dng` (`15877632` B; `dumpdng` `Got 4096x3072 image of 15728640 bytes`, `rc=0`) + `.jpg` (`2452049` B); `app.torch` off returned `white:flash` to `brightness=0, flash_strobe=0`.
  - *Post-fix `1x` single-LED (`app.flash-mode`, `11`-frame burst `0.dng..10.dng`):* `white:flash/flash_strobe` transitioned `0 -> 1` at `t=312.7 ms` -> `0` at `t=709.1 ms` (`396.4 ms` elapsed, `< 1.28 s`, `0` faults) while `amber:flash` remained `brightness=0, flash_strobe=0`, producing `IMG20261214222539.dng` (`15877632` B).
- **`movie.sh` / `mpegize.py` GStreamer video recording without `ffmpeg` (`mb009`, `2026-12-15`):**
  - Environment: `LD_PRELOAD` unset, `source /home/user/sm8450-116-env/env.sh`, temporary `XDG_CONFIG_HOME` (`/tmp/sm8450-116-movie-test/xdg`), `ffmpeg` absent, installed GStreamer plugins `base` + `good` `1.28.9` (`vp8enc`/`vp9enc`/`theoraenc`/`vorbisenc`/`matroskamux`; `x264enc`/`openh264enc`/`h264parse` absent).
  - *Pre-fix failure (live GUI `movie` button tap at `(724, 2307)` on `/dev/input/event3`, `1.25 s` interval on `Rear`):* `megapixels` captured `6` `4096x3072` DNGs (`15877632` B each) + `37` `.48000-s16le-stereo.sa` audio chunks (`6292` B each); `dcraw_emu` + `convert` produced `6` `3072x4096` JPEGs, then `mpegize.py` crashed in `gst_convert()` -> `pipeline_both()` with `gi.repository.GLib.GError: gst_parse_error: no element "openh264enc" (1)`, leaving `out/Videos` empty and `/tmp/megapixels.R0CIAD/sm` uncleaned (`movie.sh` masked the non-zero exit because `echo Message: Rec` followed unconditionally).
  - *Post-fix live GUI recording (`0006` applied & rebuilt in `~/sm8450-116-env/prefix`, `Rear`, `1.25 s` tap interval, `app.quit` exit `0`):* `movie.sh` (`start` -> `stop`) + `movie_audio_rec` + `mpegize.py` converted `10` `4096x3072` DNGs and muxed via GStreamer (`vp8enc` + `vorbisenc` + `matroskamux`, no `ffmpeg`) into `/tmp/sm8450-116-movie-test/out/Videos/VID20261215063452.mkv` (`723112` B, `1.266 s` / `1266000000 ns`, `10` decoded `VP8` `3072x4096` `I420` frames, `53` decoded `Vorbis` `48000 Hz` `2`-ch `channel-mask=0x3` frames) and removed temporary staging `/tmp/megapixels.6Hzg1X`.
- **System preservation:** `dpkg -V libdng1 libmegapixels1 megapixels` remained clean and all five `/usr/local/lib/gt2pro-megapixels-*.so` libraries plus `/usr/local/bin/megapixels` remained byte-identical.

## Adobe `dng_validate` Verification (`2026-12-15`)

Built Adobe DNG SDK `1.4` (`dng_sdk_1_4.zip`) + XMP Toolkit SDK `CC-201306` (`XMP-Toolkit-SDK-CC-201306.zip`) strictly under user-owned `/home/user/sm8450-116-env/sdk` (`g++ 16.2.0` on `aarch64`, static `libXMPCore.a` + `libXMPFiles.a`, linking `deps` `libjpeg`/`libexpat`/`zlib`, installed only to `/home/user/sm8450-116-env/prefix/bin/dng_validate`, `dng_validate, version 1.4 (64-bit)`), with zero `/usr`, `/usr/local`, or package modifications:

- **Isolated patched `libdng` `0.2.2` (`438df53` + `0001` + `0002`):**
  - `meson setup build --prefix="$PREFIX" --libdir=lib -Dman-pages=disabled` detected `dng_validate` (`YES`) and exposed the `adobe` test suite (`1` test: `adobe - libdng:dng_validate`).
  - `meson test -C build --suite adobe --print-errorlogs`: **0/1 passed, 1/1 failed** (`rc=1`). Upstream `libdng` `meson.build` line `61` reassigns `makedng = executable('dumpdng', ...)`, so Meson executes `tests/test_dng_validate.sh .../build/dumpdng` instead of `makedng` (`TIFFOpen: -w: No such file or directory.`). Running the full `meson test -C build --print-errorlogs` passed `4/5` (`check_mode`, `check_dng`, `check_repack`, `check_dcp`) and failed `1/5` (`adobe - libdng:dng_validate`, `rc=1`).
  - Direct `tests/test_dng_validate.sh /home/user/sm8450-116-env/prefix/bin/makedng` (and `build/makedng`): **7/7 passed** (`rc=0`; `RGGB.dng`, `GRBG.dng`, `GBRG.dng`, `BGGR.dng`, `RG10.dng`, `SRGGB10P.dng`, `fields.dng`; each emitted 4 standard CFA edge-padding warnings).
  - `dng_validate` on `check_dng` generated fixtures: `test.dng` (`rc=0`), `test_stride.dng` (`0001`, `rc=0`), `test_y10p.dng` (`0002` monochrome `Y10P` `Linear Raw`, `rc=106`: `*** Error: Missing or invalid SamplesPerPixel (SubIFD 1) ***`).
- **Existing captured DNGs (`/home/user/Pictures/*.dng`, `89` files):**
  - **82/89 passed** (`rc=0`, `Validation complete`, 4 CFA edge-padding warnings): `61` `imx766` (`4096x3072` CFA), `8` `s5kjn1` (`4080x3072` CFA), `2` `imx615` (`6560x4928` CFA), `4` `imx615` (`3280x2464` CFA), `7` `imx615` (`1920x1080` CFA).
  - **7/89 failed** (`rc=106`, `*** Error: Missing or invalid SamplesPerPixel (SubIFD 1) ***`): all `7` `gc02m1` (`1600x1200` `Y10P`, `2423676` B, `PhotometricInterpretation = Linear Raw`, `SamplesPerPixel = 1`). Adobe DNG SDK `1.4` (`dng_ifd.cpp` `piLinearRaw`) requires `SamplesPerPixel == fColorPlanes`; `libdng_new()` initializes a 3×3 `ColorMatrix1` (`1 0 0 0 1 0 0 0 1`), `AnalogBalance` (`1 1 1`), and `AsShotNeutral` (`1 1 1`) in `IFD0`, setting `fColorPlanes = 3` and rejecting `SamplesPerPixel = 1` on the `Linear Raw` SubIFD.
- **Post-fix isolated `libdng` `0.2.2` (`438df53` + `0001` + `0002` + `0003`, `2026-12-15`):**
  - Rebuilt and installed only into `/home/user/sm8450-116-env/prefix` (`meson setup build --prefix="$PREFIX" --libdir=lib -Dman-pages=disabled && meson compile -C build && meson install -C build`).
  - `meson test -C build --print-errorlogs`: **5/5 passed** (`rc=0`; `check_mode`, `check_dng` 4 tests / 137 assertions, `check_dcp`, `check_repack`, `adobe - libdng:dng_validate`).
  - `meson test -C build --suite adobe --print-errorlogs -v` and direct `tests/test_dng_validate.sh /home/user/sm8450-116-env/prefix/bin/makedng`: **1/1 passed** (`rc=0`), **8/8 fixtures passed** (`RGGB.dng`, `GRBG.dng`, `GBRG.dng`, `BGGR.dng`, `RG10.dng`, `SRGGB10P.dng`, `fields.dng` with 4 standard CFA edge-padding warnings each; `Y10P.dng` with `0` errors and `0` warnings).
  - `dng_validate` on `check_dng` generated fixtures: **3/3 passed** (`test.dng` `rc=0`, `test_stride.dng` `rc=0` byte-identical sha256 `eaed24d1ac20b4cc758bf7d8c2332d954bab506252d33b550f3def0ae53ef0ce`, `test_y10p.dng` `rc=0` with `0` errors and `0` warnings).
  - CFA Bayer byte-identity (`cmp -s` between pre-fix `438df53+0001+0002` `makedng` and post-fix `prefix/bin/makedng` on fixed `data.rgb`): `7/7` (`RGGB.dng`, `GRBG.dng`, `GBRG.dng`, `BGGR.dng`, `RG10.dng`, `SRGGB10P.dng`, `fields.dng`) byte-identical (`rc=0`).
  - `7` `gc02m1` captures in `/home/user/Pictures/*.dng` (`1600x1200` `Y10P`, `2423676` B): unmodified pre-fix originals remain `0/7` (`rc=106`); extracting the `2400000` B raw frames via `dumpdng` and re-emitting through the rebuilt `prefix/lib/libdng.so.1.2.0` (`2423351` B, byte-identical `dumpdng` raw payload `cmp -s` `rc=0`) and `prefix/bin/makedng -w 1600 -h 1200 -p Y10P` passed **7/7** (`rc=0`, `Validation complete`, `0` errors, `0` warnings) on both paths.
- **Preservation:** `dpkg -V megapixels libmegapixels1 libdng1` exited `0` (`clean`); `/usr/local/bin/megapixels` and all five `/usr/local/lib/gt2pro-megapixels-*.so` libraries remain untouched.

## Isolated Debian `forky/main` Source Packages (`2026-12-15`)

Fetched the three unmodified Debian `forky/main` source packages into user-owned `/home/user/sm8450-116-env/srcpkg/` via an isolated APT configuration (`/home/user/sm8450-116-env/apt/`), applied the matching patch series as `3.0 (quilt)` `debian/patches/`, and generated source-only package artifacts with `dpkg-source -b` (`1.23.12`) without installing/removing/replacing any system package or modifying `/usr`, `/etc`, `/usr/local`, or `/home/user/sm8450-116-env/prefix`.

1. **`libdng`** (`0.2.2-1` -> `0.2.2-1+sm8450.1`):
   - **Patch order (`debian/patches/series`, `patch -F0 -p1` clean):**
     1. `0001-libdng-use-packed-row-stride-when-writing-repacked-D.patch`
     2. `0002-libdng-add-monochrome-Y10P-and-PHOTOMETRIC_LINEARRAW.patch`
     3. `0003-meson-do-not-overwrite-makedng-target-with-dumpdng.patch`
   - **`dpkg-source -b` exit code:** `0` (`dpkg-source -x` re-extraction exit code `0`, `meson compile` + `meson test` `5/5` passed including `adobe - libdng:dng_validate`).
   - **Artifact SHA-256:**
     - `libdng_0.2.2-1+sm8450.1.dsc` (`1248` B): `9041625064de813fee26da7b52a5b9fa7b0f0c1e7bf40775d254012041640774`
     - `libdng_0.2.2-1+sm8450.1.debian.tar.xz` (`7524` B): `eaff9012b1be7fc655dc50658bbc9ef8b0405901a3f7290245f903a8fcf395b4`
     - `libdng_0.2.2.orig.tar.bz2` (`959677` B): `07e211d7bb71b1cc59969d840e43daaef114025bb9a0d7d9f885ab0f860dc3be`

2. **`libmegapixels`** (`0.2.3-1` -> `0.2.3-1+sm8450.1`):
   - **Patch order (`debian/patches/series`, `patch -F0 -p1` clean):**
     1. `0001-mode-add-monochrome-Y10P-MEDIA_BUS_FMT_Y10_1X10-form.patch`
     2. `0002-flash-implement-sysfs-flash_off-multi-LED-FlashPath-.patch`
   - **Packaging metadata:** Added the 9 new `libmegapixels.so.1` symbols from `0002` to `debian/libmegapixels1.symbols` at `0.2.3-1+sm8450.1`.
   - **`dpkg-source -b` exit code:** `0` (`dpkg-source -x` re-extraction exit code `0`, `meson compile` + `meson test` `1/1` passed).
   - **Artifact SHA-256:**
     - `libmegapixels_0.2.3-1+sm8450.1.dsc` (`1353` B): `eb02d8f1b44d853e2cf3157cc20595d6a7421022c442d8a9bbc79133c440b940`
     - `libmegapixels_0.2.3-1+sm8450.1.debian.tar.xz` (`7592` B): `525f318707994a123d72011c0f613f77803735a6f35cf89f28753641f4f11ed8`
     - `libmegapixels_0.2.3.orig.tar.bz2` (`48612` B): `7afc02cb681b83ce984e15dc22dcdc1ddd125f5fba68fa248c263e38ca22f563`

3. **`megapixels`** (`2.1.0-1` -> `2.1.0-1+sm8450.1`):
   - **Patch order (`debian/patches/series`, `patch -F0 -p1` clean after `2.1.0-1` rebase of `0001`, `0002`, `0005`):**
     1. `0001-pipeline-enable-ordered-teardown-in-release-builds.patch` (rebased `src/main.c` hunk 2 trailing context `static bool` -> `bool` at `2.1.0` lines 1517-1542)
     2. `0002-camera-use-driver-reported-mode-stride-instead-of-8-.patch` (rebased `src/process_pipeline.c` hunk 4 `rotation` -> `state_proc.camera_rotation` pre-`1ea4030`)
     3. `0003-debayer-zbar-add-monochrome-Y10P-support.patch`
     4. `0004-flash-add-torch-toggle-and-multi-LED-flash-mode-cont.patch`
     5. `0005-dcp-fix-calibration-search-path-loop-leak-and-file-c.patch` (rebased `src/dcp.c` hunk 2 with upstream `f76ec99` `%s.conf` -> `%s,%s.dcp` user config lookup)
     6. `0006-movie-add-VP8-VP9-Theora-GStreamer-fallbacks-and-fix.patch`
   - **`dpkg-source -b` exit code:** `0` (`dpkg-source -x` re-extraction exit code `0`, `meson compile` `21/21` targets clean, `meson test` `No tests defined.`).
   - **Artifact SHA-256:**
     - `megapixels_2.1.0-1+sm8450.1.dsc` (`1335` B): `4e71a4ff42259ae372a5d23383198b4f0bb9bfefb560728c183e842caf1b59d9`
     - `megapixels_2.1.0-1+sm8450.1.debian.tar.xz` (`16436` B): `1f565ba6edd484e74a0856b40dfd3ae66d2c8f431ae5628284a780bd5fb98304`
     - `megapixels_2.1.0.orig.tar.gz` (`1794289` B): `8f00d44f9e03fe108d29fcb60f67cfc8bb846994f96d3712116b6b3ad62535e3`

## Isolated Debian Binary Package Rebuild & Comparison (`2026-12-15`)

Rebuilt all three staged `.dsc` packages sequentially in dependency order (`libdng` -> `libmegapixels` -> `megapixels`) into local `.deb` artifacts strictly under `/home/user/sm8450-116-env/debbuild/` using `dpkg-buildpackage -us -uc -b -d` with unpacked `forky/main arm64` build tools (`debhelper 14.5`, `scdoc 1.11.5`, `dwz 0.17-1`, `meson 1.12.1`, `ninja 1.13.2`, `pkgconf 2.5.1`, `gcc 16.2.0`), isolated sysroot staging of newly built `-dev`/runtime packages, and `-S` `dpkg-shlibdeps` staging for `libdng1` and `libmegapixels1`. Installed system packages (`dpkg -V megapixels libmegapixels1 libdng1` clean), `/usr`, `/etc`, `/usr/local`, `/home/user/sm8450-116-env/prefix`, and `/home/user/sm8450-116-env/srcpkg/*.dsc` remain untouched.

### Build Exit Codes & Output Artifacts

1. **`libdng`** (`0.2.2-1+sm8450.1`, `dpkg-buildpackage` exit code `0`, `meson test` `4/4` passed):
   - `libdng1_0.2.2-1+sm8450.1_arm64.deb` (`libdng1`, `0.2.2-1+sm8450.1`, `arm64`, `12472` B): `e5eb51afca4b3991af922f87d25dd2bff6736006f192a131f90401648a51b116`
   - `libdng1-dbgsym_0.2.2-1+sm8450.1_arm64.deb` (`libdng1-dbgsym`, `0.2.2-1+sm8450.1`, `arm64`, `22860` B): `858bb38edb144c4e598059081916f16185fe891488197073b34ce75146bb605f`
   - `libdng-dev_0.2.2-1+sm8450.1_arm64.deb` (`libdng-dev`, `0.2.2-1+sm8450.1`, `arm64`, `4516` B): `e66f49566d36dd11e79699c1c328aeceae968a708f420187e88d60c3db266aac`
   - `libdng-utils_0.2.2-1+sm8450.1_arm64.deb` (`libdng-utils`, `0.2.2-1+sm8450.1`, `arm64`, `10420` B): `9ba9d85e94d2c672d1f36a22662fc67a8347aa5cee034d2472ba375519dc8248`
   - `libdng-utils-dbgsym_0.2.2-1+sm8450.1_arm64.deb` (`libdng-utils-dbgsym`, `0.2.2-1+sm8450.1`, `arm64`, `15424` B): `67218986fa2e34bdc6b2661de8a909c947bb82289529842232d79c96abadb948`
2. **`libmegapixels`** (`0.2.3-1+sm8450.1`, `dpkg-buildpackage` exit code `0`, `meson test` `1/1` passed, `DPKG_GENSYMBOLS_CHECK_LEVEL=4` clean):
   - `libmegapixels1_0.2.3-1+sm8450.1_arm64.deb` (`libmegapixels1`, `0.2.3-1+sm8450.1`, `arm64`, `20840` B): `756f7abc02a5c9869b725ed253b7f6cbf098fd5f05886fea236378df3a135d06`
   - `libmegapixels1-dbgsym_0.2.3-1+sm8450.1_arm64.deb` (`libmegapixels1-dbgsym`, `0.2.3-1+sm8450.1`, `arm64`, `39684` B): `894448b86e2aad21c51cc52c492a0bb8d5e7fc99031654580775c1eb9eea7888`
   - `libmegapixels-dev_0.2.3-1+sm8450.1_arm64.deb` (`libmegapixels-dev`, `0.2.3-1+sm8450.1`, `arm64`, `4472` B): `539cc636685ee81dcf86e18b4ca32d39ffc44a4b43aad9def9aad82cc299ce0c`
   - `libmegapixels-utils_0.2.3-1+sm8450.1_arm64.deb` (`libmegapixels-utils`, `0.2.3-1+sm8450.1`, `arm64`, `13284` B): `19dd2ddf1c1edc60dc9309ff1f33c2d52f56e6d275c8031f7b914cf6afa75921`
   - `libmegapixels-utils-dbgsym_0.2.3-1+sm8450.1_arm64.deb` (`libmegapixels-utils-dbgsym`, `0.2.3-1+sm8450.1`, `arm64`, `41944` B): `5ddd246c08d05a47e00d54a07a353ed8e8703a1a4a322ab0852ed966ae10f526`
3. **`megapixels`** (`2.1.0-1+sm8450.1`, `dpkg-buildpackage` exit code `0`, `meson test` `No tests defined.`):
   - `megapixels_2.1.0-1+sm8450.1_arm64.deb` (`megapixels`, `2.1.0-1+sm8450.1`, `arm64`, `1396668` B): `dd2ce4d81ce06eb1bfcb0abd82555ca1ad33594389ce421d3095136b07b7c9fb`
   - `megapixels-dbgsym_2.1.0-1+sm8450.1_arm64.deb` (`megapixels-dbgsym`, `2.1.0-1+sm8450.1`, `arm64`, `152308` B): `ce1bee3a6ab798fb84b158add464fe455a41b4e9c18403b0a710a9ba4bb4b052`

### `dpkg-deb --info` & `dpkg-deb --contents` Comparison vs Installed Packages

Compared against the unmodified installed Debian `forky/main arm64` `.deb`s (`libdng1_0.2.2-1_arm64.deb` sha256 `ca004975a3975494d6f32a4bc62e5802050ad8fde9012a9bb2d12216e49674bb`, `libmegapixels1_0.2.3-1+b1_arm64.deb` sha256 `59eddf98cdedab22374a43fb1b01ebb0c48b531e0f002ef8af38a3e25ecc9911`, `megapixels_2.1.0-1_arm64.deb` sha256 `b8480c08e9d02d8e968d56672051fffb877d856b7df7d8f2a66fb66500c142c2`):

- **`libdng1` (`0.2.2-1` vs `0.2.2-1+sm8450.1`):**
  - `dpkg-deb --info`: `Version` `0.2.2-1` -> `0.2.2-1+sm8450.1`, `Installed-Size` `83` -> `84` KB, `.deb` size `12064` -> `12472` B; `Depends: libc6 (>= 2.17), libtiff6 (>= 4.5.0~rc1)` unchanged.
  - `dpkg-deb --contents` / file diff: identical `9`-entry tree; changed files are `./usr/lib/aarch64-linux-gnu/libdng.so.1.2.0` (`67512` B `27c2aabc...` -> `67632` B `da39237c...`, zero `RPATH`/`RUNPATH`) and `./usr/share/doc/libdng1/changelog.Debian.gz` (`367` -> `605` B); `copyright` (`2231` B) and `libdng.so.1` symlink target unchanged.
- **`libmegapixels1` (`0.2.3-1+b1` vs `0.2.3-1+sm8450.1`):**
  - `dpkg-deb --info`: `Source: libmegapixels (0.2.3-1)` + `Version: 0.2.3-1+b1` -> `Source: libmegapixels` + `Version: 0.2.3-1+sm8450.1`, `.deb` size `19116` -> `20840` B, `symbols` `52` lines (`1877` B) -> `61` lines (`2358` B, adding the `9` `0002` flash/torch symbols at `0.2.3-1+sm8450.1`); `Installed-Size: 117` and `Depends: libc6 (>= 2.38), libconfig15 (>= 1.8.2+ds)` unchanged.
  - `dpkg-deb --contents` / file diff: `22` entries vs `21` entries (binNMU `./usr/share/doc/libmegapixels1/changelog.Debian.arm64.gz` `224` B absent in source build); changed files are `./usr/lib/aarch64-linux-gnu/libmegapixels.so.1.1.0` (`67680` B in both, `030a7718...` -> `75f4be64...`, zero `RPATH`/`RUNPATH`) and `./usr/share/doc/libmegapixels1/changelog.Debian.gz` (`384` -> `602` B); `copyright` (`1975` B) and all `13` `/usr/share/megapixels/config/*.conf` files byte-identical.
- **`megapixels` (`2.1.0-1` vs `2.1.0-1+sm8450.1`):**
  - `dpkg-deb --info`: `Version` `2.1.0-1` -> `2.1.0-1+sm8450.1`, `.deb` size `1396868` -> `1396668` B, `Installed-Size: 2490` unchanged; `Depends` updated `libc6 (>= 2.38)` -> `libc6 (>= 2.43)` and `libmegapixels1 (>= 0.2.0)` -> `libmegapixels1 (>= 0.2.3-1+sm8450.1)`.
  - `dpkg-deb --contents` / file diff: identical `29`-entry tree; changed files are `./usr/bin/megapixels` (`266560` B `1c81f468...` -> `266600` B `c71c4e91...`, zero `RPATH`/`RUNPATH`), `./usr/libexec/megapixels/movie_audio_rec` (`67888` B in both, `ad9a107e...` -> `4473c8fb...`, recompiled), `./usr/libexec/megapixels/mpegize.py` (`16589` B `2fa63509...` -> `17463` B `86d9b42d...`, patch `0006`), `./usr/share/megapixels/movie.sh` (`777` B `16a2b4a9...` -> `835` B `9564a4cf...`, patch `0006`), and `./usr/share/doc/megapixels/changelog.Debian.gz` (`2051` -> `1480` B, `2.1.0-1+sm8450.1` entry prepended + `debhelper 14.5` pre-`2023` changelog trimming); all `18` remaining data/config/copyright files byte-identical.

### Uncalibrated CFA DNG Metadata Fix & Isolated Verification (`2026-12-15`)

- **`megapixels`** (`2.1.0-1+sm8450.1` -> `2.1.0-1+sm8450.2`, rebuilt in `/home/user/sm8450-116-env/debbuild-cfa/` adding `0007` only; `dpkg-source -b` `rc=0`, `dpkg-source -x` `rc=0`, `dpkg-buildpackage -us -uc -b -d` `rc=0`):
  - `megapixels_2.1.0-1+sm8450.2.dsc` (`1335` B): `4e987621152a0bc43a15ea99c6ebeb0e08040409b7b305fc48e1cac83a5b102e`
  - `megapixels_2.1.0-1+sm8450.2.debian.tar.xz` (`17408` B): `b7f608e0e3c693c2b33e01b252869bfbbce86e7b429a526a9b5db60bff7ba2f9`
  - `megapixels_2.1.0-1+sm8450.2_arm64.deb` (`1399736` B): `8e1a7bee1a0799506b6d68b043e220ff0fec7e40bb4a08a2e8ca38d98b530155`
  - `megapixels-dbgsym_2.1.0-1+sm8450.2_arm64.deb` (`152672` B): `f191b8fac2f9c04aeb8bd69276a1a05fbfa9ec7fdb6715af66cfda6e35bb7b29`
- **Isolated runtime verification (`mb009`, `LD_PRELOAD` unset, `/home/user/sm8450-116-env/debbuild-cfa/debroot` with existing `libdng1` `0.2.2-1+sm8450.1` & `libmegapixels1` `0.2.3-1+sm8450.1`):**
  - `Rear` (`imx766`) capture `/home/user/sm8450-116-env/debbuild-cfa/captures/IMG20261215083523.dng` (`15877296` B, SHA-256 `94a59f761de33c6245c26b51204c413dd89c195a034cc4aaaa09816133bb7264`; JPEG `718700` B, SHA-256 `542a2706e315e9297e76c0540023e1a66f87f81b1f48ff3684e6fca53ef1309f`): `dumpdng` `4096x3072` `15728640` B `rc=0`, `dng_validate` `rc=0` (`Validation complete`, 4 standard CFA edge-padding warnings, `0` errors; vs `rc=106` on baseline `IMG20261215075812.dng`), `app.quit` `rc=0`, `white:flash`/`amber:flash` `brightness=0`, `flash_strobe=0`, `flash_fault=""`.
  - Remaining 3 sensors in one isolated run (PID `51318`, `LD_PRELOAD` unset, `app.quit` `rc=0`):
    - `Ultrawide` (`s5kjn1`): `/home/user/sm8450-116-env/debbuild-cfa/captures/IMG20261215084356.dng` (`15815280` B, SHA-256 `ac28ccdd09c973e09c1249877bbfb07c211ea50437e730e12d22e8c94d60cd93`; JPEG `1101611` B, SHA-256 `6fe4cead5a87080a6ba65e341f9fa8014a3a4ac0e06f8c5af24b1493816cbb94`), `dumpdng` `4080x3072` `15667200` B `rc=0`, `dng_validate` `rc=0` (4 standard CFA edge-padding warnings, `0` errors; vs `rc=106` on `/home/user/sm8450-116-env/debroot-captures/IMG20261215075821.dng`, `15815616` B).
    - `Front` (`imx615`): `/home/user/sm8450-116-env/debbuild-cfa/captures/IMG20261215084406.dng` (`40789640` B, SHA-256 `a5a7c8b834812d1a50556275acc7a752144d36dd7d6ef7c6448ee3bc9511293c`; JPEG `2544285` B, SHA-256 `05a8c78eff7960f7be28f60510e783d5db95419c27bf7e59923a97335a2f8bb5`), `dumpdng` `6560x4928` `40409600` B `rc=0`, `dng_validate` `rc=0` (4 standard CFA edge-padding warnings, `0` errors; vs `rc=106` on `/home/user/sm8450-116-env/debroot-captures/IMG20261215075831.dng`, `40789976` B).
    - `Macro` (`gc02m1`): `/home/user/sm8450-116-env/debbuild-cfa/captures/IMG20261215084420.dng` (`2423364` B, SHA-256 `6d9219208de01f71634f0d8980c6317f70e8a1cc04cb29cbfab20120826434a2`; JPEG `311911` B, SHA-256 `bf2f5ed9d093c4ef41228cbed578924aa31f56b02fc326980b55bb7e54916a14`), `dumpdng` `1600x1200` `2400000` B `rc=0`, `dng_validate` `rc=0` (`0` warnings, `0` errors; matching `rc=0` on `/home/user/sm8450-116-env/debroot-captures/IMG20261215075846.dng`, `2423364` B).
  - Installed Debian packages (`dpkg -V` `rc=0`), `/usr/local`, `/home/user/sm8450-116-env/prefix`, `/home/user/sm8450-116-env/debbuild`, `/home/user/sm8450-116-env/debroot`, `/home/user/sm8450-116-env/debroot-captures`, `/home/user/sm8450-116-env/srcpkg`, and `/home/user/sm8450-116-env/debbuild-cfa/debroot` remain untouched.

### Patch `0007` Calibrated, Uncalibrated, and Transition Verification (`2026-12-15`)

Verified `Documentation/realme-gt2pro/patches/megapixels/0007-dng-omit-uncalibrated-ForwardMatrix1-and-ColorMatrix2.patch` (SHA-256 `7858f9b824841d12094814efc8394a0fce6b6a364f8e81e6367c3630949b1539`, byte-identical to `debbuild-cfa/megapixels-2.1.0/debian/patches/0007-...`) by source inspection and isolated runtime regression tests under `/home/user/sm8450-116-env/dcp-verify/` using `megapixels 2.1.0-1+sm8450.2` (`debbuild-cfa/debroot/usr/bin/megapixels`, `LD_PRELOAD` unset). Non-device PinePhone `.dcp` files and a synthetic single-illuminant `.dcp` file were staged solely inside isolated `XDG_CONFIG_HOME` directories for regression testing; no real GT 2 Pro `.dcp` calibration was produced or claimed (`#115` remains open).

- **Source conclusions (`src/process_pipeline.c`, `src/dcp.c`, `libdng/src/libdng.c`):**
  - `has_calibration` is read/written exclusively on the `megapixels-pr` pipeline thread (`update_state()` and `save_dng()` via `process_image()`).
  - Calibrated path (`has_calibration = true`): executes the exact pre-`0007` `libdng_set_color_matrix_1/2()` and `libdng_set_forward_matrix_1/2()` calls from `state_proc.calibration`.
  - Calibrated-to-uncalibrated transition (`camera_changed && !find_calibration()`): sets `has_calibration = false` and calls `memset(&state_proc.calibration, 0, sizeof(state_proc.calibration))` (clearing prior `forward_matrix_2`, `tone_curve_length`, and `tone_curve`) before setting preview/AAA fallbacks (`sRGB_to_XYZD65` in `forward_matrix_1`, `IDENTITY` in `color_matrix_1/2`); `save_dng()` omits `ColorMatrix2`, `ForwardMatrix1`, and `ForwardMatrix2` while keeping `libdng_new()`'s `IDENTITY` `ColorMatrix1`, `AnalogBalance`, `AsShotNeutral`, CFA, and EXIF tags.
  - Pre-existing non-`0007` upstream limits noted: (1) `libdng_write_with_thumbnail()` and `parse_calibration_file()` never emit `CalibrationIlluminant1/2` (`50778/50779`), so dual-illuminant DCPs with non-zero `ColorMatrix2` elicit `dng_validate` `Warning: Invalid CalibrationIlluminant pair` (`rc=0`); (2) `parse_calibration_file()` ignores a `0` return from `libdng_load_calibration_file()` on corrupt `.dcp` files (setting `has_calibration = true` with `forward_matrix_1 = 0` for GL preview, though DNG output remains valid `ColorMatrix1 = IDENTITY`) and leaks `tone_curve` across camera switches.
- **Run 1 (`/home/user/sm8450-116-env/dcp-verify/run_test1.py`, `PID 53012`, `app.quit` `rc=0`, staged `qcom,mtp,Rear.dcp` from `pine64,pinephone,rear.dcp` SHA-256 `25001a1b...` and `qcom,mtp,Front.dcp` from `pine64,pinephone,front.dcp` SHA-256 `e0f7be03...`, no `.dcp` for `Ultrawide`/`Macro`):**
  1. `Rear` (calibrated, `IMG20261215085946.dng`, `15877800` B, SHA-256 `8d4206fd246cad6bce0463eb334a218af5bb4a974f3eb5817fd4fedcf339e518`): `exiftool` confirmed PinePhone Rear `ColorMatrix1/2` and `ForwardMatrix1/2` verbatim; `dumpdng` `4096x3072` `15728640` B `rc=0`; `dng_validate` `rc=0` (`Invalid CalibrationIlluminant pair` + 4 CFA edge-padding warnings, `0` errors).
  2. `Ultrawide` (calibrated -> uncalibrated CFA transition, `IMG20261215085955.dng`, `15815280` B, SHA-256 `e59110ed00901b2ad1e5040edb0693fa4098d4c5a7aafddfee2c35abd97ff233`): `ColorMatrix1` `1 0 0 0 1 0 0 0 1`, `ColorMatrix2`/`ForwardMatrix1/2` omitted, `AsShotNeutral` (`1.9584 1 0.8256`), `AnalogBalance` (`1 1 1`), `CFAPattern2` (`1 0 2 1`) preserved; `dumpdng` `rc=0`; `dng_validate` `rc=0` (4 CFA edge-padding warnings, `0` illuminant warnings, `0` errors).
  3. `Front` (uncalibrated -> calibrated transition, `IMG20261215090006.dng`, `40790144` B, SHA-256 `a3b12860c2e0c396f3d9cf7b63f9a348489a8575d7eb06ac447a0b964acc62e7`): PinePhone Front `ColorMatrix1/2` and `ForwardMatrix1/2` preserved; `dumpdng` `rc=0`; `dng_validate` `rc=0` (`Invalid CalibrationIlluminant pair` + 4 CFA edge-padding warnings).
  4. `Macro` (calibrated -> uncalibrated `Linear Raw` transition, `IMG20261215090022.dng`, `2423364` B, SHA-256 `d381930b7b990a68222cff63c1ddfcef28ad79c48b72bf106232250c57203ca9`): `PhotometricInterpretation = Linear Raw`, zero `ColorMatrix*`/`ForwardMatrix*`/`AnalogBalance`/`AsShotNeutral`/`CFA*` tags; `dumpdng` `rc=0`; `dng_validate` `rc=0` (`0` warnings, `0` errors).
  5. `Rear` (uncalibrated -> calibrated transition, `IMG20261215090027.dng`, `15877800` B, SHA-256 `dc406bf6a1726f76096afc4ede1b0c4c8b1959ef75cd07fb9cfac577773a1833`): PinePhone Rear `ColorMatrix1/2` and `ForwardMatrix1/2` restored; `dumpdng` `rc=0`; `dng_validate` `rc=0`.
- **Run 2 (`/home/user/sm8450-116-env/dcp-verify/run_test2.py`, `PID 53875`, `app.quit` `rc=0`, negative + synthetic + calibrated-monochrome cases):**
  1. `Rear` (corrupt non-DCP `qcom,mtp,Rear.dcp` `"NOT_A_VALID_DCP_FILE\n"`, SHA-256 `3eb793bc...`, `IMG20261215090227.dng`, `15877296` B, SHA-256 `c608155b0fd40a8e46cb156215693a87d28285adb7a1d725832cb510a2191e96`): `libdng_load_calibration_file` logged `Magic for DCP file incorrect`; DNG emitted `ColorMatrix1 = 1 0 0 0 1 0 0 0 1` with `ColorMatrix2`/`ForwardMatrix1/2` omitted, `dumpdng` `rc=0`, `dng_validate` `rc=0`.
  2. `Ultrawide` (uncalibrated transition, `IMG20261215090236.dng`, `15815280` B, SHA-256 `9655b3cae13826166e10abc9dab971e27a6a2d4385b6dac813ef2ec2db888a32`): `ColorMatrix1 = 1 0 0 0 1 0 0 0 1`, `ColorMatrix2`/`ForwardMatrix1/2` omitted, `dumpdng` `rc=0`, `dng_validate` `rc=0`.
  3. `Front` (synthetic minimal single-illuminant `qcom,mtp,Front.dcp` with `ColorMatrix1` + D50 `ForwardMatrix1` only, SHA-256 `25a3cc06...`, `IMG20261215090246.dng`, `40789808` B, SHA-256 `62ee46ec7aee81c186be1059979b1a0c535ffd2f2942a2b46552589c50e35bcf`): synthetic `ColorMatrix1` and `ForwardMatrix1` preserved verbatim, `ColorMatrix2`/`ForwardMatrix2` omitted, `dumpdng` `rc=0`, `dng_validate` `rc=0` (`0` illuminant warnings, 4 CFA edge-padding warnings, `0` errors).
  4. `Macro` (`qcom,mtp,Macro.dcp` copied from `pine64,pinephone,rear.dcp`, `IMG20261215090301.dng`, `2423364` B, SHA-256 `119d219c25fe714ca72ea73ffdcffbd3c6011cb0fee39463e11decda30fb70d5`): `Found calibration file` logged; `libdng` `is_monochrome` still omitted all color/CFA tags (`Linear Raw`), `dumpdng` `rc=0`, `dng_validate` `rc=0` (`0` warnings, `0` errors).

### Issue `#117` `CalibrationIlluminant1/2`, Corrupt `.dcp`, and `tone_curve` Fix Verification (`2026-12-15`)

Fixed and verified in a separate user-owned environment (`/home/user/sm8450-117-env/`) while preserving system packages (`dpkg -V megapixels libmegapixels1 libdng1` `rc=0`), `/usr/local`, flash LEDs (`0`/`0`), and `/home/user/sm8450-116-env/`. Non-device PinePhone `.dcp` files and synthetic/corrupt fixtures were staged solely inside isolated `XDG_CONFIG_HOME` directories; no real GT 2 Pro `.dcp` calibration was produced or claimed (`#115` remains open).

- **Baseline defect reproduction (pre-fix `libdng` `0.2.2-1+sm8450.1`, `/home/user/sm8450-117-env/baseline-repro/repro`):**
  - Loading `pinephone.dcp` yielded `load_rc=1 ill1=17 ill2=21 cm2[0]=1.7604`, but `libdng_write()` wrote `/home/user/sm8450-117-env/baseline-repro/baseline_dual.dng` (`1688` B, SHA-256 `1bfcc2e7a237c217faa7b6cbfef9479e7dac3368640be9be5caebe765e33791f`) with `has_ill1=0 has_ill2=0` and `dng_validate` `rc=0` emitting `*** Warning: Invalid CalibrationIlluminant pair ***`.
  - A 10-byte `II\x52\x43` header-only DCP with `tag_count=0` (`header_only.dcp`, SHA-256 `264d6427d4b68067c8aa90d670511b29cff3b26f522a3cd91c243dbcdb779192`) returned `load_rc=1`.
- **Staged patches (`patch -F0 -p1` clean on `0.2.2` + `0001..0003` and `2.1.0` + `0001..0007`):**
  - `libdng/0004-libdng-emit-and-read-CalibrationIlluminant1-2-tags.patch` (SHA-256 `d75704f9367d02e63c6188446f72cc06a5c19e941fbaac5b93b2527253ec26e7`)
  - `libdng/0005-dcp-validate-DCP-bounds-require-ColorMatrix1-and-fre.patch` (SHA-256 `bf249cedc303c6e524b423a3cd236c09e351c403ea2c78d143a009a524bf5f87`)
  - `megapixels/0008-dcp-dng-propagate-CalibrationIlluminant1-2-into-save.patch` (SHA-256 `7d47d9db9cb9c115981ff27a9eb38897fb3add1f3ddc71c22db018f8dc7b2f52`)
  - `megapixels/0009-dcp-reject-corrupt-calibrations-and-free-tone_curve-.patch` (SHA-256 `33379be7915d2b38c8ae26fa13b4859dde0602dd0490641e1973835089a1013c`)
- **Isolated `.dsc`/`.deb` builds and unit/leak checks (`2026-12-15`):**
  - `libdng` `0.2.2-1+sm8450.2` (`dpkg-source -b`/`-x` `rc=0`, `dpkg-buildpackage -us -uc -b -d` `rc=0`, `DPKG_GENSYMBOLS_CHECK_LEVEL=4` clean, `meson test` `5/5` passed including `adobe - libdng:dng_validate` and `reject_corrupt_dcp`):
    - `libdng_0.2.2-1+sm8450.2.dsc` (`1251` B): `e973d3185d3e5ced3d2b33c958ff009d562d686b21204742b14ee106b6df9464`
    - `libdng_0.2.2-1+sm8450.2.debian.tar.xz` (`11312` B): `dd158a71a047fdb7234e5dd90f58719857ab122e7408be8a55f0e05c2d44d33d`
    - `libdng1_0.2.2-1+sm8450.2_arm64.deb` (`13652` B): `d7d823bbd854fa2e10693b7ad63b06065faad73ba6dd5fef04e61652b243d314`
  - `megapixels` `2.1.0-1+sm8450.3` (`dpkg-source -b`/`-x` `rc=0`, `dpkg-buildpackage -us -uc -b -d` `rc=0`, `Depends: ... libdng1 (>= 0.2.2-1+sm8450.2), ... libmegapixels1 (>= 0.2.3-1+sm8450.1)`):
    - `megapixels_2.1.0-1+sm8450.3.dsc` (`1335` B): `ac1b7c4763efe11005a99539afc8d32fdb221846e1635cda686e70bfbb401e52`
    - `megapixels_2.1.0-1+sm8450.3.debian.tar.xz` (`18728` B): `124b1518891f29f00446274bd958697e0a9add2304bccb6a8275a43321677763`
    - `megapixels_2.1.0-1+sm8450.3_arm64.deb` (`1398880` B): `4233813f7d0acde0ad58a39c85ef4491a8d32d5fe26733c6b7298e1522c4c619`
  - `test_dcp_mtrace` (`-fsanitize=undefined -fno-sanitize-recover=all` across 500 cycles of valid `pine64,pinephone,rear.dcp` -> corrupt non-DCP / header-only / OOB matrix DCP switches via `free_calibration()` + `parse_calibration_file()`): `MALLINFO2 uordblks before=75056 after=75056 diff=0`, `cal.valid=false`, `cal.tone_curve=NULL`, `cal.tone_curve_length=0`, `rc=0`.
- **Live isolated `debroot` runtime verification (`/home/user/sm8450-117-env/verify/run_live_tests.py`, `LD_PRELOAD` unset, `LD_LIBRARY_PATH=/home/user/sm8450-117-env/debroot/usr/lib/aarch64-linux-gnu`):**
  - **Run 1 (`PID 59556`, `quit` `rc=0`, `qcom,mtp,Rear.dcp` SHA-256 `25001a1b...` & `qcom,mtp,Front.dcp` SHA-256 `e0f7be03...`, no `.dcp` for `Ultrawide`/`Macro`):**
    1. `Rear` (`IMG20261215092747.dng`, `15877848` B, SHA-256 `1920eaa66a23f527d9a66e7f3bf3abb4902de94d2c09a49379371a7f429a42b2`): `CalibrationIlluminant1: Standard Light A`, `CalibrationIlluminant2: D65`, `ColorMatrix1/2` & `ForwardMatrix1/2` preserved; `dumpdng` `rc=0`; `dng_validate` `rc=0` (**0** illuminant warnings, 4 standard CFA edge-padding warnings).
    2. `Ultrawide` (calibrated -> uncalibrated CFA, `IMG20261215092801.dng`, `15815280` B, SHA-256 `a25cfc93f2ca31b256d9a8d7f2035ee0daea86140b394ba4cc8062b853c777d2`): `ColorMatrix1 = 1 0 0 0 1 0 0 0 1`, `CM2`/`FM1/2`/`CalibrationIlluminant1/2` omitted; `dumpdng` `rc=0`; `dng_validate` `rc=0`.
    3. `Front` (uncalibrated -> dual-illuminant calibrated, `IMG20261215092810.dng`, `40790192` B, SHA-256 `ad49184c4ec029203e61c71abf24e8bc2c3e973a94da3fbdf8ea187e2f0e7063`): `CalibrationIlluminant1: Standard Light A`, `CalibrationIlluminant2: D65`, `ColorMatrix1/2` & `ForwardMatrix1/2` preserved; `dumpdng` `rc=0`; `dng_validate` `rc=0` (**0** illuminant warnings).
    4. `Macro` (calibrated -> uncalibrated `Linear Raw`, `IMG20261215092826.dng`, `2423364` B, SHA-256 `20ea51bf0ec0ce04d9dfb1028bda81d889e4be95a2bd493e4af6abe7a0ab2569`): `Linear Raw`, 0 color/illuminant/CFA tags; `dumpdng` `rc=0`; `dng_validate` `rc=0` (`0` warnings).
    5. `Rear` (`IMG20261215092831.dng`, `15877848` B, SHA-256 `4832f6fe1520d9650e1dfee170d710b46871f4cd24cbaafe2c256cd08872e28c`): dual-illuminant calibration restored; `dumpdng` `rc=0`; `dng_validate` `rc=0` (**0** illuminant warnings).
  - **Run 2 (`PID 60212`, `quit` `rc=0`, valid `tone_curve` -> corrupt non-DCP -> synthetic single-matrix -> monochrome):**
    1. `Rear` (`IMG20261215092910.dng`, `15877848` B, SHA-256 `7eba34fc96598c00af6477e84de858ad5a51f9e2b27100267ad6e4afc095a46b`): dual-illuminant `Standard Light A` / `D65` preserved, `dng_validate` `rc=0` (**0** illuminant warnings).
    2. `Ultrawide` (corrupt `"NOT_A_VALID_DCP_FILE\n"` SHA-256 `3eb793bc...` after valid `tone_curve`, `IMG20261215092920.dng`, `15815280` B, SHA-256 `8737dba083c92e26c6b20f1c6e2555b0412a44ae7311263d1cde7e68aa1229f0`): logged `Magic for DCP file incorrect` + `Invalid calibration file .../qcom,mtp,Ultrawide.dcp for Ultrawide`; emitted `ColorMatrix1 = 1 0 0 0 1 0 0 0 1` with `CM2`/`FM1/2`/`CalibrationIlluminant1/2` omitted; `dumpdng` `rc=0`; `dng_validate` `rc=0`.
    3. `Front` (synthetic single-matrix `CM1` + `FM1` only SHA-256 `25a3cc06...`, `IMG20261215092932.dng`, `40789808` B, SHA-256 `929fb4cfb4a55161fb50f50e4f5ae4ad26727e95a06c4159d8efc7c83b22fceb`): synthetic `CM1` + `FM1` preserved, `CalibrationIlluminant1/2` omitted; `dumpdng` `rc=0`; `dng_validate` `rc=0`.
    4. `Macro` (`qcom,mtp,Macro.dcp` <- `pine64,pinephone,rear.dcp`, `IMG20261215092948.dng`, `2423364` B, SHA-256 `ffc69d33f5b2d990fe4ee9170b7588074e3118336ffbdd4e2b12dd8ea26f79a3`): `Linear Raw`, 0 color/illuminant/CFA tags; `dumpdng` `rc=0`; `dng_validate` `rc=0` (`0` warnings).
  - **Run 3 (`PID 60786`, `quit` `rc=0`, header-only corrupt DCP, synthetic D65 single-illuminant DCP, and mid-parse OOB matrix DCP):**
    1. `Rear` (10-byte `II\x52\x43` `tag_count=0`, `IMG20261215092955.dng`, `15877296` B, SHA-256 `1b80a4e5291583baf538e5157c09dcd4c9e33d1b31576d442b402c3797f0d0e5`): logged `Invalid DCP IFD0 tag count` + `Invalid calibration file .../qcom,mtp,Rear.dcp for Rear`; uncalibrated `ColorMatrix1 = 1 0 0 0 1 0 0 0 1`; `dng_validate` `rc=0`, `dumpdng` `rc=0`.
    2. `Ultrawide` (synthetic `CM1 + FM1 + CalibrationIlluminant1=21` SHA-256 `3bfe239a...`, `IMG20261215093005.dng`, `15815472` B, SHA-256 `4e218505550dafefe70ee827b85910d85edd9adc707d1129fcc996867ed8f8b1`): `CalibrationIlluminant1: D65`, `CM1`, `FM1` preserved, `CM2`/`FM2`/`CalibrationIlluminant2` omitted; `dng_validate` `rc=0`, `dumpdng` `rc=0`.
    3. `Front` (mid-parse corrupt DCP with valid `CM1` + OOB `CM2` offset `0x10000` SHA-256 `4b1126b1...`, `IMG20261215093014.dng`, `40789640` B, SHA-256 `0e28b00e802a455180c28e40b50dad8bd0f8b622c7e7205e14135141bab30032`): logged `Invalid DCP matrix tag 50722` + `Invalid calibration file .../qcom,mtp,Front.dcp for Front`; rejected atomically with `ColorMatrix1 = 1 0 0 0 1 0 0 0 1` (`CM1` did not leak); `dng_validate` `rc=0`, `dumpdng` `rc=0`.
- **Live GL preview framebuffer & uniform readback verification (`2026-12-15`, `/home/user/sm8450-117-env/debroot/usr/bin/megapixels` `2.1.0-1+sm8450.3`, `/home/user/sm8450-117-env/verify/fb-probe/`):**
  - Fixtures: synthetic valid `qcom,mtp,Rear.dcp` (`230` B, SHA-256 `d687576f0e2a93e34461074d98564869aae456f7f58caa70b8da5a474957793f`, containing `ColorMatrix1`, `CalibrationIlluminant1=21`, red-skewed `ForwardMatrix1=diag(1.6, 0.15, 0.15)`, and non-empty `ProfileToneCurve=[0.0, 0.0, 0.25, 0.85, 1.0, 1.0]` yielding `inv_gamma=0.294118`), corrupt `qcom,mtp,Ultrawide.dcp` (`21` B `"NOT_A_VALID_DCP_FILE\n"`, SHA-256 `3eb793bc9b75f9663df881e658291757dbc4501f8b7ab8156d9ff8d84841a290`), and a valid `Ultrawide` control copy (`d687576f...`).
  - **Pass 1 — Wayland preview framebuffer (`grim`, `LD_PRELOAD` unset, `run_grim_probe.py`, `quit` `rc=0`, preview crop `600x800+240+600`):**
    1. Case A (no `.dcp` uncalibrated baseline, `PID 62765`): `ultrawide_preview.png` (`1320765` B, SHA-256 `fbe5b6fe0319bd0be7cf892960dc6fb6a6611f7e737fdaea2f8a3f32859f8201`, `grim` `rc=0`): `mean_rgb=[15.818, 18.552, 22.031]`, `ratio_rb=0.717`, `ratio_rg=0.851`; `IMG20261215094413.dng` (`15815280` B, SHA-256 `db141f6a49d0c2872e12828d43ccd7eb2ed530b00b9ccff8d2bdb7e76b27ece4`, `ColorMatrix1 = IDENTITY`, `dng_validate` `rc=0`).
    2. Case B (calibrated `Rear` -> corrupt `Ultrawide`, `PID 63184`): `rear_preview.png` (`1509080` B, SHA-256 `98c625a9adf18da2b596d7efd8b2f4a9460b352e0b487ed8e270b537b62ac092`, `grim` `rc=0`) showed the lifted/red-skewed calibration (`mean_rgb=[69.814, 62.181, 59.868]`, `ratio_rb=1.166`, `ratio_rg=1.122`), while after switching to corrupt `Ultrawide`, `ultrawide_preview.png` (`551807` B, SHA-256 `63e457c71d9281e1ae2c53f9427e2f19f9c5e8bd1080cbe40a44751409feb2b3`, `grim` `rc=0`) dropped back to uncalibrated neutral (`mean_rgb=[12.191, 12.781, 15.741]`, `ratio_rb=0.773`, `ratio_rg=0.952`); logged `Magic for DCP file incorrect` + `Invalid calibration file .../qcom,mtp,Ultrawide.dcp for Ultrawide`; `IMG20261215094429.dng` (`15815280` B, SHA-256 `edc1fdac1ac83a1ca789e86dbed095725d7841a4ab8fb20ab8071a3a798da322`, `ColorMatrix1 = IDENTITY`, `dng_validate` `rc=0`).
    3. Case C (calibrated `Rear` -> valid synthetic `Ultrawide` control, `PID 63590`): `ultrawide_preview.png` (`927532` B, SHA-256 `76375a6a731c0a28df05229ccb0f8621d8601ffb31fbaf1136db69b26bf1f943`, `grim` `rc=0`) showed the bright red-skewed + tone-curve-lifted preview (`mean_rgb=[92.885, 62.062, 67.235]`, `ratio_rb=1.381`, `ratio_rg=1.496`) and `IMG20261215094445.dng` (`15815472` B, SHA-256 `a4ebddf6442534a71a6a4480d95e7d1ad9fa41c57759ddd5c07f2245d7cd46ff`, `dng_validate` `rc=106` from synthetic `ForwardMatrix1`).
  - **Pass 2 — Direct GLES2 FBO `glReadPixels` & shader uniform `glGetUniformfv` readback (`gl_fb_probe.so`, `run_fbo_probe.py`, `quit` `rc=0`, `1536x2040` FBO `fbo=2` `prog=21`):**
    1. Case A (`PID 63995`, `Ultrawide` epoch 2 frame 1): `inv_gamma=1.000000`, `color_matrix=[0.929764,0.003128,0.110982,-0.090802,1.034806,0.069562,0.060077,-0.111306,1.330606]` (max abs diff vs `sRGB_to_XYZD65 * XYZD50_to_D65 * XYZD65_to_sRGB` = `5.145e-07`, vs `IDENTITY` = `3.306e-01`), FBO `epoch_2_frame_1.ppm` (`9400337` B, SHA-256 `d08b4f97e23dd28dae129d40930b5cc5ffdc509db3905c357ee38a9ddc013819`, `mean_rgb=[21.134, 24.534, 29.279]`).
    2. Case B (`PID 64156`, `Rear` epoch 1 -> corrupt `Ultrawide` epoch 2): `Rear` frame 1 read `inv_gamma=0.294118`, `color_matrix=[4.995972,-2.440024,-0.657028,-0.160356,0.290047,0.011733,0.020066,-0.049294,0.209810]` (diff vs synthetic `FM1` = `4.290e-07`), FBO `epoch_1_frame_1.ppm` (`9437201` B, SHA-256 `f5991810e4d85cc0eeaa42f73333e959fd9057cd1c1692b3c0a5041ee88d955d`, `mean_rgb=[139.324, 69.797, 69.766]`); switching to corrupt `Ultrawide` reset epoch 2 frame 1 to `inv_gamma=1.000000` and `color_matrix=[0.929764,0.003128,0.110982,-0.090802,1.034806,0.069562,0.060077,-0.111306,1.330606]` (max abs diff vs `sRGB_to_XYZD65` fallback = **`5.145e-07`**, vs `IDENTITY` = `3.306e-01`, vs prior `Rear` `FM1` = `4.066`), FBO `epoch_2_frame_1.ppm` (`9400337` B, SHA-256 `9caad1abff4902b9c180ed7660ce227e673fc504e285b9493f530261d4a0d084`, `mean_rgb=[17.757, 17.702, 22.053]`), and frame 15 (`epoch_2_frame_15.ppm`, `9400337` B, SHA-256 `4bbef4d18d9235f5accf22279303f31f5a886ba2a42a9289cefbc4beaf097062`, `mean_rgb=[19.878, 23.364, 27.743]`).
    3. Case C (`PID 64312`, `Ultrawide` valid control epoch 2 frame 1): `inv_gamma=0.294118`, `color_matrix=[4.995972,-2.440024,-0.657028,-0.160356,0.290047,0.011733,0.020066,-0.049294,0.209810]` (diff vs synthetic `FM1` = `4.290e-07`), FBO `epoch_2_frame_1.ppm` (`9400337` B, SHA-256 `99292ffed381bf2f52d22176334ca89f128b82e036ebbf1e820e3154425a1be4`, `mean_rgb=[133.649, 65.984, 69.282]`).
  - This proves via live framebuffer pixel capture and GPU uniform readback that switching from a valid calibration with a non-empty `tone_curve` to a camera with a corrupt `.dcp` uses the uncalibrated `sRGB_to_XYZD65` matrix and `inv_gamma=1.0` fallback rather than retaining the prior calibration or falling back to `IDENTITY`.
- **Limits / unknown:** Real GT 2 Pro `.dcp` color accuracy (`#115`), upstream acceptance, and unmodified Debian `forky/main arm64` package verification (`#116`) remain open.

## Acceptance Criteria Before Retiring Local `LD_PRELOAD` Fixes

Keep all five `/usr/local/lib/gt2pro-megapixels-*.so` libraries and `/usr/local/bin/megapixels` in place until Debian `forky/main arm64` packages ship all five fixes and each item is re-measured on `mb009` with `dpkg -V megapixels libmegapixels1 libdng1` clean and `LD_PRELOAD` unset:

1. `megapixels` exits cleanly (`0` SIGSEGV in `libgallium`/`libLLVM` across repeated launches/quits) without `gt2pro-megapixels-quit-fix.so`.
2. `imx615` (`3280x2464`, `6560x4928`) and `s5kjn1` (`4080x3072`) preview, DNG, and JPEG output are unskewed without `gt2pro-megapixels-stride-fix.so`.
3. `gc02m1` (`1600x1200` `Y10P`) previews in grayscale and writes `PHOTOMETRIC_LINEARRAW` (`34892`) DNGs without `gt2pro-megapixels-mono-fix.so`.
4. `white:flash` + `amber:flash` dual (`2x`) / single (`1x`) strobe and torch (`brightness`) work and deterministically reset `flash_strobe=0` before hardware timeout without `gt2pro-megapixels-flash-fix.so`.
5. `.dcp` calibration discovery searches `/proc/device-tree/compatible` entries across standard config directories without `gt2pro-megapixels-dcp-fix.so`.

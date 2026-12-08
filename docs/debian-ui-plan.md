# Debian Wayland Mobile UI Plan (`SM8450` / `realme GT 2 Pro`)

This document defines the target Debian `trixie` (`arm64`) mobile UI stack (`phosh`/`phoc`/`squeekboard` compatibility path migrating to Omnipha's `deck`/`keel`/`rudder`), its kernel/DRM/GPU dependencies on `SM8450` (`Adreno 730` + Samsung DSI command-mode panel), and exact session launch configuration. **Status in `cont37`: planning only; no UI build or flash attempted.**

---

## 1. Omnipha UI Repositories vs Debian `trixie` Compatibility Stack

Checked against `omnipha/deck`, `omnipha/keel`, `omnipha/rudder` on GitHub (`main` branch, 2026-12-08):

| Component | Omnipha Fork | Upstream Base | Packaging Status in `omnipha` | Debian `trixie` (`arm64`) Compatibility Package |
|---|---|---|---|---|
| Mobile Shell | `omnipha/deck` (`69fee97`) | Phosh `v0.59.0` (`e8119d6`) | Upstream `debian/` dir present (`libphosh-0.45-0`), no published `.deb`/APT repo yet | **`phosh`** (available in Debian `trixie` `arm64`) |
| Wayland Compositor | `omnipha/keel` (`2534f5d`) | Phoc `v0.59.0` (`e7f2a58`) | Upstream `debian/` dir present (`libwlroots-0.20-dev`), no published `.deb`/APT repo yet | **`phoc`** (available in Debian `trixie` `arm64`) |
| On-Screen Keyboard | `omnipha/rudder` (`cf8f22a`) | Stevia `v0.59.0` (`b5981fc`) | Upstream `debian/` dir present (`phosh-osk-stevia`), not in Debian `trixie` yet | **`squeekboard`** (available in Debian `trixie` `arm64`, drop-in compatibility OSK until `rudder` `.deb`s exist) |

**Migration path:** Bootstrap UI bring-up immediately with Debian `trixie`'s `phosh`, `phoc`, and `squeekboard` packages; once `deck`, `keel`, and `rudder` `.deb` packages are built and served from an Omnipha APT repo (following the `debian/` packaging already present in each fork), swap them in cleanly without changing session/KMS/seat architecture.

---

## 2. Rootfs Build Inclusion List (`mmdebstrap`)

To upgrade the minimal headless rootfs (`ca-certificates`, `systemd-sysv`, `openssh-server`, `python3`, `sudo`, `systemd-networkd`) to a Wayland UI rootfs on Debian `trixie` (`arm64`):

```sh
mmdebstrap --mode=unshare --arch=arm64 --variant=minbase \
  --include=ca-certificates,systemd-sysv,openssh-server,python3,sudo,dbus-user-session,seatd,phosh,phoc,squeekboard,gnome-session-bin,libgl1-mesa-dri,mesa-vulkan-drivers,libegl-mesa0,libgles2,libinput-bin,udev,kbd,fonts-dejavu-core,locales \
  trixie out/debian-rootfs/debian-ui-trixie-arm64.tar.xz http://deb.debian.org/debian
```

Notes:
- **Seat management:** `seatd` (lightweight seat daemon usable even without full `systemd-logind` multi-seat quirks) or `systemd-logind` (`libseat` supports both `seatd` and `logind`).
- **Size impact:** Expect rootfs image growth from ~406 MB used (`debian-rootfs-arm64.img`) to ~900–1300 MB (`ext4` image >= 2.5–3.0 GB if running from RAM, or UFS partition Path A in `docs/debian-rootfs.md`).

---

## 3. Compositor Backends (`phoc 0.59` / `wlroots 0.20`) & Kernel Display Options

Inspected directly in `omnipha/keel` (`meson.build`, `debian/control`, `src/server.c`, `data/phosh-session.in`, `data/phoc.ini`):
- `phoc` `0.59.0` builds against `wlroots-0.20`, `libdrm`, `libgbm`, `libegl1-mesa-dev`, `libgles2-mesa-dev`, `libinput`, `libseat`, `libudev`, and initializes `wlr_backend_autocreate()` (with `WLR_BACKENDS=drm,libinput` default in `phosh-session.in`).
- **`fbdev` option (Option C — NOT supported):** `wlroots 0.20` and `phoc 0.59` **have no legacy `/dev/fb0` (`fbdev`) backend**. Only **`drm`** (real KMS `/dev/dri/card*`), **`headless`**, `wayland`, and `x11` exist.

| Backend Option | Kernel / DT Status in `linux-7.3` | Compositor Viability | Verdict |
|---|---|---|---|
| **(A) `DRM_MSM` (DPU + DSI) + Adreno 730 (`KGSL`/`MSM` DRM)** | `CONFIG_DRM_MSM=y`, `CONFIG_DRM_MSM_DPU=y`, `CONFIG_DRM_MSM_DSI=y` are `[present]` in `out/.config`. **Missing:** `&dispcc` is disabled, MDSS/DPU/DSI/GPU DT nodes remain disabled in `sm8450-realme-gt2pro.dts`, and no Samsung `1440x3216` DSC command-mode panel driver (`oplus21631_samsung_1440_3216_dsc_cmd_t0`) is enabled in `out/.config`. | Full hardware scanout + touch (`libinput`) + hardware GLES2 (`freedreno` `a730`). | **Target path for real panel UI** |
| **(B) `WLR_BACKENDS=headless` (`[output:HEADLESS-1]`)** | Works immediately on current `test20`/`cont36` kernel (already verified: `data/phoc.ini` defines `[output:HEADLESS-1]` `720x1440`, `scale = 2`). | **Smoke-test only** — renders offscreen in RAM; cannot drive the physical panel (could only be inspected via VNC/`wayvnc` over `usb0` or screenshots). | **Useful for CI/DBus/Phosh startup smoke tests before DSI works** |
| **(C) Legacy `fbdev` vs `DRM_SIMPLEDRM`** | Pure `/dev/fb0` (`fbdev`) is **unsupported by `phoc` `0.59`/`wlroots-0.20`**. `CONFIG_DRM_SIMPLEDRM=y` IS enabled in `out/.config`, which could create `/dev/dri/card0` over `0xb8000000` (`simple-framebuffer`) **if** DT clock/power-domain barriers (`simple-framebuffer` currently fails `-110` while `&dispcc` is off) were lifted + Mesa `llvmpipe` (`libgl1-mesa-dri` software GLES) were installed — still requires `CON`/panel refresh quirk since `cont_splash` is ABL-initialized command-mode. | `fbdev`: impossible. `simpledrm` + `llvmpipe`: possible KMS stopgap without GPU/DPU, CPU-rendered, zero hardware accel. | **`fbdev` = No; `simpledrm` = optional pre-DPU KMS stopgap only** |

---

## 4. Adreno 730 (`a730` / Freedreno) Status

- **Kernel (`linux-7.3`):** Upstream `drivers/gpu/drm/msm/adreno/a6xx_catalog.c` (`L1484–1496`) and `adreno_gpu.h` (`L51`, `L545`) already include **`Adreno 730` (`ADRENO_7XX_GEN1`, `adreno_is_a730()`, `a730_sqe.fw` / `a730_zap.mdt`)** under `CONFIG_DRM_MSM=y`. Device-tree wiring (`gpu`, `gmu`, `kgsl-smmu`, `zap-shader` firmware extracted from phone/OTA) is still disabled in `sm8450-realme-gt2pro.dts`.
- **Userspace (Debian `trixie` `arm64`):**
  - Debian `trixie` ships **Mesa `25.x`** (`libgl1-mesa-dri`, `mesa-vulkan-drivers`, `libegl-mesa0`, `libgles2`), which includes upstream **`freedreno`** (OpenGL/GLES for `a7xx`/`a730`, landed in Mesa `24.3+`) and **`turnip`** (Vulkan).
  - Software fallback (`llvmpipe` inside `libgl1-mesa-dri`) works for headless or `simpledrm` testing before GPU `a730_sqe.fw` + GMU DT nodes are enabled.

---

## 5. Session Startup Environment & Services

When launching `phoc` + `phosh` from systemd / seatd on Debian `trixie` (modeled on `omnipha/deck` `data/phosh.service` & `data/phosh-session.in`):

1. **Seat & udev permissions:**
   - Run `systemd-udevd` (creates `/dev/dri/card*` and `/dev/input/event*`) and `seatd` (`systemctl enable seatd`), adding the UI user (uid `1000`, e.g. `omnipha`) to `video`, `input`, `render`, and `seat` groups.
2. **Environment variables:**
   ```sh
   export XDG_RUNTIME_DIR="/run/user/$(id -u)"
   export XDG_CURRENT_DESKTOP="Phosh:GNOME"
   export XDG_SESSION_DESKTOP="phosh"
   export XDG_SESSION_TYPE="wayland"
   export WLR_BACKENDS="drm,libinput"          # or "headless" for cont37-style no-DRM smoke test
   # Stopgap when Adreno 730 DRM GPU is disabled (e.g. headless or simpledrm test):
   # export LIBGL_ALWAYS_SOFTWARE=1
   ```
3. **Launch commands:**
   - **Real panel / KMS once `DRM_MSM` + panel driver probe `/dev/dri/card0`:**
     `phosh-session` (runs `dbus-run-session -- /usr/bin/phoc -v -S -C /etc/phosh/phoc.ini -E "gnome-session --session=phosh"`), or via `systemctl enable phosh` (on `/dev/tty7` + `ConditionPathExists=/dev/tty0`).
   - **Headless smoke test (today's kernel, no KMS required):**
     `WLR_BACKENDS=headless LIBGL_ALWAYS_SOFTWARE=1 dbus-run-session -- phoc -C /usr/share/phosh/phoc.ini -E "phosh"` (verifies compositor + Wayland socket + Phosh startup cleanly over `/dev/ttyACM0` / SSH without panel KMS).

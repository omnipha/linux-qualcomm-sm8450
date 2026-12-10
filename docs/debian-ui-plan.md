# Debian Wayland Mobile UI Plan (`SM8450` / `realme GT 2 Pro`)

This document defines the target Debian `trixie` (`arm64`) mobile UI stack (Omnipha `deck`/`keel`/`rudder`), its kernel/DRM/GPU dependencies on `SM8450` (`Adreno 730` + Samsung DSI command-mode panel), and exact session launch configuration. 

**Naming:** the UI stack is `deck` (shell), `keel` (compositor), `rudder` (keyboard). Do not use `phosh`, `phoc`, `stevia`, `squeekboard` as product names. Upstream names appear only for upstream origin, kept ABI IDs (`mobi.phosh.*`, `sm.puri.OSK0`, `XDG_CURRENT_DESKTOP=Phosh:GNOME`), and historical measurements below taken with pre-rename builds of the same forks (`0.59.0`, deb names `phosh`/`phoc`/`phosh-osk-stevia`). Current deb names: `deck`, `keel`, `rudder` (`0.59.0-1omnipha7`).

---

## 1. Omnipha UI Repositories (`deck`, `keel`, `rudder`)

Checked against `omnipha/deck`, `omnipha/keel`, `omnipha/rudder` on GitHub (`main` branch, 2026-12-10):

| Component | Omnipha Fork | Upstream Origin | Package (`debian/`) |
|---|---|---|---|
| Mobile Shell | `omnipha/deck` (`06dc1b1`) | phosh `v0.59.0` | `deck`, `deck-common`, `deck-plugins`, `deck-mobile-tweaks`, `libdeck-0.45-0` (Provides/Replaces/Conflicts upstream names) |
| Wayland Compositor | `omnipha/keel` (`ac00b88`) | phoc `v0.59.0` | `keel` |
| On-Screen Keyboard | `omnipha/rudder` (`082f617`) | stevia `v0.59.0` | `rudder`, `rudder-common`, `rudder-uim` |

**Rule:** install `deck`, `keel`, `rudder` only. Do not install Debian `phosh`, `phoc`, `squeekboard` (the forks `Conflicts` with them). Device (`mb009`) measured `2026-12-10` on `7.3.0-g8b48ba391f77`: runs `deck` `0.59.0-1omnipha8`, `keel` `0.59.0-1omnipha7`, and `rudder` `0.59.0-1omnipha8` (`673aff6`) under `deck.service` as `user` (`uid 1000`); historical sections `§6`–`§10` below keep the original package names observed during earlier pre-rename test runs.

---

## 2. Rootfs Build Inclusion List (`mmdebstrap`)

To upgrade the minimal headless rootfs (`ca-certificates`, `systemd-sysv`, `openssh-server`, `python3`, `sudo`, `systemd-networkd`) to a Wayland UI rootfs on Debian `trixie` (`arm64`):

```sh
mmdebstrap --mode=unshare --arch=arm64 --variant=minbase \
  --include=ca-certificates,systemd-sysv,systemd-timesyncd,openssh-server,python3,sudo,dbus-user-session,seatd,deck,keel,rudder,gnome-session-bin,libgl1-mesa-dri,mesa-vulkan-drivers,libegl-mesa0,libgles2,libinput-bin,udev,kbd,fonts-dejavu-core,locales \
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

---

## 6. Measured UI Rootfs Build & `phoc` Headless Smoke Result (`cont38`, 2026-12-08)

- **Artifact Built (`vmware007`, rootless `mmdebstrap --mode=unshare` + `mke2fs -t ext4 -d -`, zero loop mounts):**
  - File: `out/dist/debian-rootfs-ui-arm64.img` (`2,726,297,600` B / `2.6 GB` ext4, UUID `31f70bc2-b4ad-4e4b-9b42-f3a2cede812c`, `756M` used / `1.6G` free inside `2.5G` mounted `/`!).
  - SHA-256: `75de8266d3622d65508dae142130e2c2d446699d4ae3a31c1cd3ac5a7de077d8` (`out/dist/debian-rootfs-ui-arm64.img.sha256`).
  - Untouched baseline preserved: `out/dist/debian-rootfs-arm64.img` (`db1a6a7eb07a0429db877ab0f4cbdb636f9a28f4396f20431346e9685195572c`).
  - Reproducible `mmdebstrap` command (`close_fds=True` in launcher to avoid Ubuntu `dash` multi-digit `>&10` fd error):
    ```sh
    mmdebstrap --mode=unshare --arch=arm64 --variant=minbase --format=tar \
      --aptopt='APT::Install-Recommends "false"' \
      --include=systemd-sysv,udev,kmod,openssh-server,python3,iproute2,ifupdown,ca-certificates,sudo,busybox-static,procps,dbus-user-session,phosh,phoc,squeekboard,seatd,pipewire,wireplumber,polkitd,fonts-dejavu,gsettings-desktop-schemas,dconf-gsettings-backend,adwaita-icon-theme,gnome-settings-daemon-common,libgl1-mesa-dri,libegl-mesa0,libgles2 \
      trixie /tmp/debian-rootfs-ui-arm64.tar http://deb.debian.org/debian
    truncate -s 2600M out/dist/debian-rootfs-ui-arm64.img
    /sbin/mke2fs -t ext4 -b 4096 -L debian-ui -F -d - out/dist/debian-rootfs-ui-arm64.img < /tmp/debian-rootfs-ui-arm64.tar
    ```
- **Boot Verification on `RE547F` / `b45e5986` (`2026-12-08T19:39:56Z`, `Dev 090` -> `Dev 091`, [`out/dist/flash-test-cont38.log`](../out/dist/flash-test-cont38.log)):**
  - Reused `out/dist/debian-boot/boot.img` (`2a99f912398ad1d3e4e41536ea267709cee465014f204592bdc4d78e2cbe20a2`) and `vendor_boot_a` unchanged (`slot-retry-count:a=7`, `slot-unbootable:a=no`, no re-flash needed); served `debian-rootfs-ui-arm64.img` on host `172.16.42.2:8081`.
  - `T+7 s`: `enx020000845002` up; `[  129.852609]` downloaded `2726297600 B` -> `loop0` mounted -> `[  129.866520] switch_root /mnt /init` -> **`[  129.932027] DEBIAN-ROOTFS-PID1-START`** (`hostname: debian`, `Debian GNU/Linux 13 (trixie)`, `Mem: 11153 total, 8401 available`, `usb0 = 172.16.42.1/24`, `/run/pstore/live-dmesg.txt` `132,732 B`).
- **Measured Packages Inside Debian (`dpkg -l | grep -c '^ii'` = `377`):**
  - `phosh` `0.46.0-3+deb13u1`, `phosh-common` `0.46.0-3+deb13u1`, `phoc` `0.46.0-1`, `squeekboard` `1.43.1-1`, `seatd` `0.9.1-1`
  - `pipewire` `1.4.2-1`, `wireplumber` `0.5.8-2`, `polkitd` `126-2`
  - `fonts-dejavu` `2.37-8` (+ `-core`, `-mono`, `-extra`), `gsettings-desktop-schemas` `48.0-1`, `dconf-gsettings-backend` `0.40.0-5`, `adwaita-icon-theme` `48.1-1`, `gnome-settings-daemon-common` `48.1-1`, `libgl1-mesa-dri` `25.0.7-2+deb13u1`
  - Core retained: `systemd-sysv` `257.13-1~deb13u1`, `openssh-server` `1:10.0p1-7+deb13u4`, `python3` `3.13.5-1`.
- **Measured `phoc` Headless Smoke Test (No `phosh` Full Session Attempted):**
  - Without `XDG_RUNTIME_DIR` (`WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 timeout 20 phoc -S`): fails cleanly at socket creation with `Unable to open wayland socket: No such file or directory` followed by `Segmentation fault`.
  - With `XDG_RUNTIME_DIR=/tmp/xdg` and software renderer (`WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 WLR_RENDERER=pixman timeout 3 phoc -S`, `exit=124` = timed out cleanly while running):
    ```text
    Running compositor on wayland display 'wayland-0'
    phoc-output-Message: 02:16:29.474: Output 'HEADLESS-1' has invalid physical size, using default scale
    phoc-output-Message: 02:16:29.485: Output 'HEADLESS-1' added ('(null)'/'(null)'/'(null)'), 0mm x 0mm
    phoc-server-Message: 02:16:29.485: Enabling shell mode
    (phoc:4069): phoc-idle-inhibit-WARNING **: 02:16:29.485: Failed to get screensaver session proxy: Cannot spawn a message bus without a machine-id: Invalid machine ID in /var/lib/dbus/machine-id or /etc/machine-id
    ```
    Note: ensure `/etc/machine-id` and `$XDG_RUNTIME_DIR` exist when running `phoc` / `phosh` later.

---

## 7. Measured `phoc` Real DRM (`/dev/dri/card1`) Bring-Up (`cont56`, 2026-12-09)

- **Rebuilt UI Rootfs (`out/dist/debian-rootfs-ui-arm64.img`, `2,726,297,600` B / `2.6 GB`, `sha256: c46ce9c4cc06aec54e2eb95e555c057447d93441318bff4b5f35472e8ba07cb2`):**
  - Added `dbus-daemon`, `grim`, and `libdrm-tests` to the `cont38` `mmdebstrap` package set (`trixie` `arm64`, `phosh 0.46.0-3+deb13u1`, `phoc 0.46.0-1`, `squeekboard 1.43.1-1`, `seatd 0.9.1-1`), preserving `/usr/local/sbin/gt2pro-reboot-fastboot`.
  - Baked `/usr/local/bin/phoc` wrapper + `/usr/local/bin/gt2pro-phoc-start` + `/etc/phosh/phoc.ini` (`[output:DSI-1] scale = 2`) into the rootfs to eliminate the `phoc -S` segfault (`XDG_RUNTIME_DIR=/run/user/0` created `0700` before launch), default to `WLR_RENDERER=pixman` when no Adreno/kgsl GPU is bound, detect `/dev/dri/card1` (`DSI-1`) via `WLR_DRM_DEVICES=/dev/dri/card1` + `WLR_BACKENDS=drm,libinput` + `WLR_LIBINPUT_NO_DEVICES=1`, and initialize `systemd-udevd` + `libseat`.
- **Boot & Live Verification (`out/dist/cont56/boot-debian-ui.img` + `out/dist/cont52/vendor_boot-k.img`):**
  - Pitch-fixed `7.3.0-g82cbf1d0a478-dirty` kernel (`msm_gem_dumb_create()` `pitch_align = 0` without GPU -> `4320` B stride) + `vendor_boot-k.img` booted via HTTP RAM loop (`172.16.42.2:8081`) at `16:08:44Z`: `TRANSFER_DONE` at `t=122.9 s`, Debian PID 1 at `t=134.8 s`.
  - `phoc` (`PID 302`) opened `/dev/dri/card1 (msm)` (`Found 2 DRM CRTCs`, `Found 8 DRM planes`, `Creating pixman renderer`, `Running compositor on wayland display 'wayland-0'`, `Found connector 'DSI-1'`, `1080x2412 @ 120.000 Hz (preferred)`, `Output 'DSI-1' added ... 70mm x 155mm`, `Enabling shell mode`).
  - DebugFS `/sys/kernel/debug/dri/1/framebuffer` confirmed `phoc` framebuffers (`94`, `95`, `96`) at `1080x2412 XR24`, `pitch[0]=4320`, `SSPP_SRC_YSTRIDE0 = 0x10e0` (`4320`), and `grim` captured `out/dist/cont56/partB-phoc-screenshot.png` (`1080x2412` PNG, `9,655` B) after mounting `tmpfs` on `/dev/shm`.
- **Remaining Gaps Before Full `keel`/`deck` Session:**
  1. Mount `tmpfs` on `/dev/shm` in `/init` (needed for `wlr_keyboard` keymap and `wl_shm` clients like `grim`/`phosh`/`deck`) and invoke `seatd -u root -g root` (or boot `systemd` PID 1 with `seatd.service` / `systemd-logind`).
  2. Start `phosh` / `deck` + `squeekboard` / `rudder` client inside the Wayland session (`phosh-session` / `-E "phosh"`).
  3. Enable touchscreen panel digitizer in DT (`event0..2` currently only PMIC keys/gpio-keys).
  4. Enable Adreno 730 GPU (`a730_sqe.fw` / `kgsl` DT + `freedreno` Mesa) for hardware GLES/dmabuf instead of `pixman`, and publish `omnipha/keel`, `omnipha/deck`, `omnipha/rudder` `.deb` packages.

---

## 8. Measured `phosh` + `squeekboard` Full UI Session & Right-Slice DSC/INTF Fixes (`cont57`, 2026-12-09)

- **Kernel Fixes Applied (`out/dist/cont57/boot-debian-ui.img`, `sha256: 5499943c08acd23f7bbfbc22c4f4b691bcabe8ed993ee6d0c025d069b9cfaadf`):**
  - Synchronized Samsung `S6E3HC3` panel `0x9e` PPS (`first_line_bpg_offset = 14`, `initial_dec_delay = 571`, `scale_increment_interval = 821`, `nfl_bpg_offset = 820`) with DPU `dce_0_0_enc` / `dce_0_1_enc` via `panel-samsung-s6e3hc3.c` + `dsi_host.c`.
  - Cleared stale bootloader bits in `INTF_CONFIG2` (`dpu_hw_intf.c`: `0x00001001` instead of `0x00001111` with stale `DATA_HCTL_EN` / `BIT(8)`).
  - Zero-initialized `crcs[CRTC_DUAL_MIXERS]` in `dpu_crtc_get_lm_crc()` (`dpu_crtc.c`).
- **Updated UI Rootfs (`out/dist/debian-rootfs-ui-arm64.img`, `2,726,297,600` B, `sha256: 50c8cafb0ac7bbdc02abe09eb8ba13e76f0e8770f7df25b4f93ce7b232210825`):**
  - Updated `/init` with a respawn loop around `/bin/sh`, `tmpfs` mount on `/dev/shm` (`mode=1777`), `/etc/machine-id` generation via `dbus-uuidgen`, `dbus-daemon --system --fork --nopidfile`, and `seatd -u root -g root` (also fixed in `/usr/local/bin/phoc`).
  - Added `/usr/local/bin/gt2pro-phosh-child` and updated `/usr/local/bin/gt2pro-phoc-start` to run `phoc 0.46` (`WLR_RENDERER=pixman`, `/dev/dri/card1`) spawning `/usr/libexec/phosh` (`0.46.0-3+deb13u1`, `LIBGL_ALWAYS_SOFTWARE=1`, `GSK_RENDERER=cairo`) and `squeekboard` (`1.43.1-1`) as compatibility runtime for `keel`/`deck`/`rudder` until native `v0.59.0` `.deb`s (`keel#3`, `deck#3`, `rudder#3`) are published (`Host` lacks `wlroots-0.20` and Debian forky/sid GNOME 49 schemas on trixie).
- **Live Device Verification (`b45e5986`, booted `16:39:03Z` / `17:39:03 CET`):**
  - `phosh` (`PID 321`, `Phosh ready after 0.31s`) and `squeekboard` (`PID 324`) running inside `phoc` (`PID 304`) over `seatd` (`seat0`) on `card1-DSI-1` (`1080x2412@120Hz`); `out/dist/cont57/ui-screenshot.png` (`1080x2412` RGB, `29,254` B) captures the Phosh lockscreen.
  - Hardware MISR/CRC on live UI: `lm` CRCs `0xf2e54134` (`lm_0`) and `0xb0bdca23` (`lm_1`), `encoder` (`INTF_1` post-DSC) CRC `0x817bb2f7` — all constant across `8/8` measured consecutive frames.
- **Remaining Gaps for Interactive Native `deck`/`keel`/`rudder`:** (1) touchscreen input driver/DT (`event0..2` are still PMIC/GPIO keys only), (2) Adreno 730 GPU DT/firmware (`a730_sqe.fw` / `kgsl` + `freedreno`), and (3) `omnipha/keel`, `omnipha/deck`, `omnipha/rudder` `.deb` packages.

---

## 9. Native `keel`/`deck`/`rudder` `0.59.0` (Debian `forky`) & SSH-over-USB-C (`cont58` Run 2, Issues #13 / #14, 2026-12-09)

- **Native `arm64` `.deb` Packaging (`~/github_repos/{keel,rudder,deck}` `v0.59.0`):**
  - `trixie` lacks `libwlroots-0.20-dev`, `gsettings-desktop-schemas >= 49`, `gnome-shell-common >= 49`, and `libgnome-desktop-3 >= 51`. Built all three packages natively in an unprivileged `mmdebstrap --mode=unshare` + `bwrap` Debian `forky` `arm64` environment (`qemu-user-binfmt`); preserved unmodified source repos (`keel`/`deck`/`rudder` clean) and archived runtime + debug `.deb` artifacts under `out/dist/cont58/debs/`.
  - `keel` (`phoc_0.59.0_arm64.deb`): built with `DEB_BUILD_PROFILES="nodoc nocheck pkg.phoc.embedwlroots"` (`-Dembed-wlroots=enabled --default-library=static`) so Phoc's 5 bundled `wlroots 0.20.2` patches (`text-input-v2` + `layer-shell`) are compiled statically into `/usr/bin/phoc`.
  - `rudder` (`phosh-osk-stevia_0.59.0_arm64.deb`, `-common`, `-uim`): built with `DEB_BUILD_PROFILES="nodoc nocheck"` (`/usr/bin/phosh-osk-stevia`).
  - `deck` (`phosh_0.59.0_arm64.deb`, `libphosh-0.45-0`, `phosh-common`, `phosh-plugins`, `phosh-mobile-tweaks`): built with `DEB_BUILD_PROFILES="nodoc nocheck"` (including `phosh-pin-tool` via Cargo and `/usr/libexec/phosh`).
- **Trixie Fallback Preserved:** `out/dist/debian-rootfs-ui-trixie-fallback-arm64.img` (`2,726,297,600` B, `sha256: 50c8cafb0ac7bbdc02abe09eb8ba13e76f0e8770f7df25b4f93ce7b232210825`, Debian `trixie` `0.46`/`1.43.1`).
- **Debian `forky` UI + SSH Rootfs (`out/dist/debian-rootfs-ui-arm64.img`, `2,147,483,648` B / `2.0 GiB`, `sha256: 080723086b9a7157a3a7d68ac5b721b828c8b0d065821db85468358251a28e6a`):**
  - Built via `mmdebstrap --mode=unshare --arch=arm64 --variant=minbase --format=tar` + `/sbin/mke2fs -t ext4 -d -` (`e2fsck -fn`: `26284` files, `297760/524288` blocks), installing the native `.deb`s + `gnome-settings-daemon-common 51.0-2` + `openssh-server 1:10.6p2-1`.
  - **`/init` & Permissions Fix:** mounts `proc`, `sysfs`, `debugfs` (`/sys/kernel/debug`), `devtmpfs`, `devpts`, `/dev/shm` (`tmpfs`), starts `systemd-udevd`, `dbus-daemon --system`, `/usr/sbin/sshd -E /run/sshd.log`, `seatd -u root -g root`, and `/usr/local/bin/gt2pro-phoc-start` (`gt2pro-phosh-child` launches `/usr/bin/phosh-osk-stevia` + `/usr/libexec/phosh`). Directory permissions hardened explicitly (`0755 root:root` on `/`, `/etc`, `/usr` so `glycin`'s `bwrap --unshare-all` SVG icon loaders succeed; `0700 root:root` on `/root`, `/root/.ssh`; `0600` on `/root/.ssh/authorized_keys`).
  - **SSH-over-USB-C (`usb0`, Issue #14):** `/etc/ssh/sshd_config.d/99-gt2pro-usb0.conf` sets `ListenAddress 172.16.42.1`, `PermitRootLogin prohibit-password`, `PasswordAuthentication no`, `PubkeyAuthentication yes` with owner public key `vmware007-flash` (`ed25519`) in `/root/.ssh/authorized_keys`.
- **Channel Matrix (mb009, measured 2026-12-09):**
  - `fastboot` (`18d1:d00d`, `-s b45e5986`): `boot_a` / `vendor_boot_a` flash & slot recovery only.
  - `/dev/ttyACM0` (`1d6b:0104` CDC ACM): initramfs + `/bin/sh` rescue console.
  - HTTP `http://172.16.42.1:8080`: read-only live dmesg & `/run/pstore/` artifacts.
  - **SSH `root@172.16.42.1:22` (`usb0` <-> `172.16.42.2`): primary read/write userspace iteration channel** (`ssh`/`scp`, no reflash).
- **Live Verification (`RE547F`/`b45e5986`, `boot-dsc12-rc.img` + `vendor_boot-k.img`, booted `19:17:10Z`):**
  - `SSH round-trip PASS` on Attempt 1 (`t=109.8s`, `out/dist/cont58/ssh-roundtrip.txt`): `Linux debian-gt2pro 7.3.0-g53c791c8082c-dirty #8 SMP PREEMPT`, `uid=0`, `/root/.probe` rw verified, `/debian.img (deleted) on / type ext4 (rw,relatime)`. Live `scp` + `gt2pro-phoc-start` iteration verified without reboot.
  - Native stack running on `/dev/dri/card1` (`DSI-1` `1080x2412@120Hz`, `pitch[0]=4320`, `pixman`): `Phoc 0.59.0` (`PID 296`), `Phosh 0.59.0` (`PID 314`, `Phosh ready after 1.05s`), `Stevia 0.59.0` (`PID 317`), `sshd` (`PID 285`), `seatd` (`PID 286`).
  - `CRC_LM` (`10/10` frames `0xff440ce0 0xe4337e44`), `CRC_ENCODER` (`10/10` frames `0x0f89626f`), `ui-native-screenshot.png` (`27K` PNG), zero DPU/DSI/IOMMU/underrun errors in `dmesg-native.txt`, stable > `215 s`.
- **Remaining Gaps:** (1) touchscreen input driver/DT (`event0..2` remain PMIC/GPIO keys only), (2) Adreno 730 GPU DT/firmware (`a730_sqe.fw` / `kgsl` + `freedreno`), (3) repository package rename `#1` (`keel`/`deck`/`rudder`) and Omnipha APT repo publishing, (4) persistent `userdata` partition mount (`rw`) vs RAM loop (`debian.img` on `/dev/loop0`).

---

## 10. Verified `cont59` SSH Round-Trip & Live `scp` Userspace Iteration Loop (2026-12-09)

- **SSH Round-Trip (`out/dist/cont59/ssh-roundtrip.txt`, uptime `369 s`–`409 s`, no reboot):**
  - `ssh -i /home/gregor/.ssh/id_ed25519 root@172.16.42.1`:
    - `uname -a`: `Linux debian-gt2pro 7.3.0-g53c791c8082c-dirty #8 SMP PREEMPT Wed Dec 9 17:56:41 CET 2026 aarch64 GNU/Linux`
    - Write + read `/root/.cont59-probe`: `cont59-probe-ok`
    - `cat /proc/partitions`: `7 0 2097152 loop0` (RAM loop; `userdata` not mounted — `mount | grep userdata` empty, root is `/debian.img (deleted) on / type ext4 (rw,relatime)`)
- **Live Userspace Iteration Example (`out/dist/cont59/userspace-loop.txt`, `out/dist/cont59/ui-scale1.png`):**
  1. Initial live stack: `phoc` (`PID 296`), `phosh` (`PID 314`), `phosh-osk-stevia` (`PID 317`) running with `/etc/phosh/phoc.ini` (`scale = 2`).
  2. Pushed `scale = 1` `/etc/phosh/phoc.ini` over `scp` (`48` B) and restarted the compositor live via `/usr/local/bin/gt2pro-phoc-start`: `phoc` respawned cleanly (`PID 13307`, `phosh PID 13578`, `stevia PID 13590`), and `grim` captured `1x` scaled UI (`out/dist/cont59/ui-scale1.png`, `16K`).
  3. Restored `scale = 2` via `scp` and restarted live (`phoc PID 16252`, `phosh PID 16640`, `stevia PID 16654`, `grim` `26K`) at uptime `409.18 s` — zero reflash, zero reboot.





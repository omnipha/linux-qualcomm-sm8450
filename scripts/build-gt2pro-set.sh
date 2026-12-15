#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# Repeatable full image-set builder for realme GT 2 Pro (mb009 / SM8450):
# builds Image, modules, hybrid DTB, boot.img, vendor_boot.img, and syncs
# modules + init/WLAN/BT/capture helpers into the Debian UI rootfs image.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="${OUT_DIR:-${REPO_ROOT}/out}"
DIST_DIR_ENV="${DIST_DIR:-}"
ROOTFS_IMG_ENV="${ROOTFS_IMG:-}"
PASSTHROUGH_ARGS=()
SHOW_HELP=0
UPDATE_CAMERA_SHA256=0
UPDATE_SSC_SHA256=0
UPDATE_ROOTFS_SYNC=0
while [ "$#" -gt 0 ]; do
	case "$1" in
		--out-dir)
			OUT_DIR="$2"
			shift 2
			;;
		--dist-dir)
			DIST_DIR_ENV="$2"
			shift 2
			;;
		--rootfs-img)
			ROOTFS_IMG_ENV="$2"
			shift 2
			;;
		--update-camera-sha256)
			UPDATE_CAMERA_SHA256=1
			shift
			;;
		--update-ssc-sha256)
			UPDATE_SSC_SHA256=1
			shift
			;;
		--update-rootfs-sync)
			UPDATE_ROOTFS_SYNC=1
			shift
			;;
		-h|--help)
			SHOW_HELP=1
			PASSTHROUGH_ARGS+=("$1")
			shift
			;;
		*)
			PASSTHROUGH_ARGS+=("$1")
			shift
			;;
	esac
done

DIST_DIR="${DIST_DIR_ENV:-${OUT_DIR}/dist}"
ROOTFS_IMG="${ROOTFS_IMG_ENV:-${DIST_DIR}/debian-rootfs-ui-arm64.img}"
DEBIAN_URL="${DEBIAN_URL:-http://172.16.42.2:8081/$(basename "${ROOTFS_IMG}")}"
DEFAULT_CMDLINE="earlycon=tty0,115200n8 console=ttyGS0 console=ttyMSM0,115200n8 console=tty0 ignore_loglevel loglevel=8 initcall_debug clk_ignore_unused pd_ignore_unused nokaslr printk.time=1 printk.devkmsg=on panic_on_no_udc=1 oops=panic panic=120 reboot=cold no_autorender root=PARTLABEL=linux rootfstype=ext4 rw rootwait debian_url=${DEBIAN_URL}"
CMDLINE="${CMDLINE:-${DEFAULT_CMDLINE}}"

update_dist_sha256() {
	local fname="$1"
	if [ -f "${DIST_DIR}/SHA256SUMS" ]; then
		grep -v "  ${fname//./\\.}\$" "${DIST_DIR}/SHA256SUMS" > "${DIST_DIR}/SHA256SUMS.tmp" || true
		(cd "${DIST_DIR}" && sha256sum "${fname}" >> SHA256SUMS.tmp)
		mv -f "${DIST_DIR}/SHA256SUMS.tmp" "${DIST_DIR}/SHA256SUMS"
	fi
}

record_camera_debs_sha256() {
	local cam_dir="${CAMERA_DEBS_DIR:-${OUT_DIR}/camera-debs}"
	[ -d "${cam_dir}" ] || return 0
	mkdir -p "${DIST_DIR}"
	[ -f "${DIST_DIR}/SHA256SUMS" ] || : > "${DIST_DIR}/SHA256SUMS"
	local f rel_f
	shopt -s nullglob
	for f in "${cam_dir}"/*+sm8450.*.deb "${cam_dir}"/*+sm8450.*.dsc "${cam_dir}"/*+sm8450.*.debian.tar.xz "${cam_dir}/VERSIONS" "${cam_dir}/SHA256SUMS"; do
		[ -f "${f}" ] || continue
		rel_f="$(realpath --relative-to="${DIST_DIR}" "${f}")"
		update_dist_sha256 "${rel_f}"
	done
	shopt -u nullglob
}

if [ "${UPDATE_CAMERA_SHA256}" -eq 1 ]; then
	record_camera_debs_sha256
	if [ -f "${DIST_DIR}/SHA256SUMS" ]; then
		(cd "${DIST_DIR}" && sha256sum -c SHA256SUMS >/dev/null)
	fi
	exit 0
fi

record_ssc_debs_sha256() {
	local ssc_dir="${SSC_DEBS_DIR:-${OUT_DIR}/ssc-debs}"
	[ -d "${ssc_dir}" ] || return 0
	mkdir -p "${DIST_DIR}"
	[ -f "${DIST_DIR}/SHA256SUMS" ] || : > "${DIST_DIR}/SHA256SUMS"
	local f rel_f
	shopt -s nullglob
	for f in "${ssc_dir}"/*+sm8450.*.deb "${ssc_dir}"/*+sm8450.*.dsc "${ssc_dir}"/*+sm8450.*.debian.tar.xz "${ssc_dir}/VERSIONS" "${ssc_dir}/SHA256SUMS"; do
		[ -f "${f}" ] || continue
		rel_f="$(realpath --relative-to="${DIST_DIR}" "${f}")"
		update_dist_sha256 "${rel_f}"
	done
	shopt -u nullglob
}

if [ "${UPDATE_SSC_SHA256}" -eq 1 ]; then
	record_ssc_debs_sha256
	if [ -f "${DIST_DIR}/SHA256SUMS" ]; then
		(cd "${DIST_DIR}" && sha256sum -c SHA256SUMS >/dev/null)
	fi
	exit 0
fi

package_rootfs_sync() {
	local rootfs_sync_stage
	mkdir -p "${DIST_DIR}"
	[ -f "${DIST_DIR}/SHA256SUMS" ] || : > "${DIST_DIR}/SHA256SUMS"
	rootfs_sync_stage="$(mktemp -d "${TMPDIR:-/tmp}/gt2pro-rootfs-sync-pkg.XXXXXX")"
	chmod 0755 "${rootfs_sync_stage}"
	local f mf
	for f in \
		gt2pro-bt-init \
		gt2pro-wifi-init \
		gt2pro-udhcpc-hook \
		gt2pro-wifi-connect \
		gt2pro-reboot-fastboot \
		gt2pro-kernel-update \
		gt2pro-live-dmesg \
		gt2pro-pstore-archive \
		gt2pro-screenshot \
		gt2pro-ufs-verify \
		gt2pro-sensors-init \
		gt2pro-deb-bundle \
		gt2pro-rootfs-sync \
		gt2pro-tap-capture.py \
		gt2pro-tap-capture-start; do
		if [ -f "${REPO_ROOT}/Documentation/realme-gt2pro/${f}" ]; then
			install -m 0755 "${REPO_ROOT}/Documentation/realme-gt2pro/${f}" "${rootfs_sync_stage}/${f}"
		fi
	done
	if [ -d "${REPO_ROOT}/Documentation/realme-gt2pro/bundles" ]; then
		install -d -m 0755 "${rootfs_sync_stage}/bundles"
		for mf in "${REPO_ROOT}/Documentation/realme-gt2pro/bundles"/*.manifest; do
			[ -f "${mf}" ] || continue
			install -m 0644 "${mf}" "${rootfs_sync_stage}/bundles/$(basename "${mf}")"
		done
	fi
	tar -C "${rootfs_sync_stage}" --sort=name --owner=0 --group=0 --numeric-owner \
		-cf - . | gzip -n -9 > "${DIST_DIR}/rootfs-sync.tar.gz.tmp"
	mv -f "${DIST_DIR}/rootfs-sync.tar.gz.tmp" "${DIST_DIR}/rootfs-sync.tar.gz"
	rm -rf "${rootfs_sync_stage}"
	update_dist_sha256 "rootfs-sync.tar.gz"
}

if [ "${UPDATE_ROOTFS_SYNC}" -eq 1 ]; then
	package_rootfs_sync
	if [ -f "${DIST_DIR}/SHA256SUMS" ]; then
		(cd "${DIST_DIR}" && sha256sum -c SHA256SUMS >/dev/null)
	fi
	exit 0
fi

stage_deb_bundle() {
	local mnt="$1"
	local name="$2"
	shift 2
	local manifest="${REPO_ROOT}/Documentation/realme-gt2pro/bundles/${name}.manifest"
	local args=(
		stage
		--sudo
		--mode chroot
		--allow-no-dpkg
		--root "${mnt}"
		--name "${name}"
		--src "${OUT_DIR}/${name}"
	)
	if [ -f "${manifest}" ]; then
		args+=(--manifest "${manifest}")
	elif [ "${name}" = "camera-debs" ] || [ "${name}" = "ssc-debs" ]; then
		args+=(--require-versions)
	fi
	local check
	for check in "$@"; do
		args+=(--check "${check}")
	done
	"${REPO_ROOT}/Documentation/realme-gt2pro/gt2pro-deb-bundle" "${args[@]}"
}

sync_rootfs_helpers() {
	local img="$1"
	local mnt
	mnt="$(mktemp -d "${TMPDIR:-/tmp}/gt2pro-rootfs.XXXXXX")"
	trap 'sudo umount "'"${mnt}"'" 2>/dev/null || true; rmdir "'"${mnt}"'" 2>/dev/null || true' RETURN

	sudo mount -o loop "${img}" "${mnt}"

	if command -v nmcli >/dev/null 2>&1; then
		python3 - "${mnt}/etc/wpa_supplicant/gt2pro-mindstorms.conf" <<'PY' || true
import hashlib, os, subprocess, sys

out_path = sys.argv[1]
r = subprocess.run(
    ["sudo", "nmcli", "-s", "-g", "802-11-wireless-security.psk", "connection", "show", "netplan-wlan0-MINDSTORMS"],
    capture_output=True, text=True, check=False,
)
psk = r.stdout.rstrip("\r\n")
if r.returncode == 0 and (8 <= len(psk) <= 63 or (len(psk) == 64 and all(c in "0123456789abcdefABCDEF" for c in psk))):
    pmk = psk.lower() if len(psk) == 64 else hashlib.pbkdf2_hmac("sha1", psk.encode("utf-8"), b"MINDSTORMS", 4096, 32).hex()
    cfg = (
        "ctrl_interface=/run/wpa_supplicant\n"
        "update_config=0\n\n"
        "network={\n"
        "\tssid=\"MINDSTORMS\"\n"
        f"\tpsk={pmk}\n"
        "}\n"
    )
    subprocess.run(["sudo", "mkdir", "-p", os.path.dirname(out_path)], check=True)
    subprocess.run(["sudo", "tee", out_path], input=cfg, text=True, stdout=subprocess.DEVNULL, check=True)
    subprocess.run(["sudo", "chmod", "0600", out_path], check=True)
PY
	fi
	if [ -d "${mnt}/usr/share/glib-2.0/schemas" ]; then
		if [ -f "${mnt}/usr/share/glib-2.0/schemas/00_mobi.Phosh.gschema.override" ]; then
			sudo python3 - "${mnt}/usr/share/glib-2.0/schemas/00_mobi.Phosh.gschema.override" <<'PY'
import sys

p = sys.argv[1]
lines = open(p, "r", encoding="utf-8").read().splitlines()

def upsert_kv(lines_in, section, key, val):
    header = f"[{section}]"
    out = []
    in_sec = False
    found_sec = False
    wrote_key = False
    for line in lines_in:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            if in_sec and not wrote_key:
                out.append(f"{key}={val}")
                wrote_key = True
            in_sec = (s == header)
            if in_sec:
                found_sec = True
            out.append(line)
            continue
        if in_sec and s.split("=", 1)[0].strip() == key:
            if not wrote_key:
                out.append(f"{key}={val}")
                wrote_key = True
            continue
        out.append(line)
    if in_sec and not wrote_key:
        out.append(f"{key}={val}")
        wrote_key = True
    if not found_sec:
        if out and out[-1] != "":
            out.append("")
        out.append(header)
        out.append(f"{key}={val}")
    return out

lines = upsert_kv(lines, "org.gnome.desktop.screensaver:Phosh", "lock-enabled", "false")
lines = upsert_kv(lines, "org.gnome.desktop.session:Phosh", "idle-delay", "300")
lines = upsert_kv(lines, "mobi.phosh.shell.lockscreen:Phosh", "require-unlock", "false")
lines = upsert_kv(lines, "org.gnome.settings-daemon.plugins.power:Phosh", "sleep-inactive-ac-type", "'nothing'")
lines = upsert_kv(lines, "org.gnome.settings-daemon.plugins.power:Phosh", "sleep-inactive-battery-type", "'nothing'")
open(p, "w", encoding="utf-8").write("\n".join(lines) + "\n")
PY
			sudo chmod 0644 "${mnt}/usr/share/glib-2.0/schemas/00_mobi.Phosh.gschema.override"
		fi
		sudo tee "${mnt}/usr/share/glib-2.0/schemas/99_gt2pro_lockscreen.gschema.override" >/dev/null <<'EOF'
[org.gnome.desktop.interface]
show-battery-percentage=true

[org.gnome.desktop.interface:Phosh]
show-battery-percentage=true

[org.gnome.desktop.screensaver]
lock-enabled=false

[org.gnome.desktop.session]
idle-delay=300

[org.gnome.settings-daemon.plugins.power]
sleep-inactive-ac-type='nothing'
sleep-inactive-battery-type='nothing'

[org.gnome.desktop.session:Phosh]
idle-delay=300

[mobi.phosh.shell.lockscreen]
require-unlock=false
EOF
		sudo chmod 0644 "${mnt}/usr/share/glib-2.0/schemas/99_gt2pro_lockscreen.gschema.override"
		if command -v glib-compile-schemas >/dev/null 2>&1; then
			sudo glib-compile-schemas "${mnt}/usr/share/glib-2.0/schemas"
		fi
	fi

	sudo install -d -m 0755 "${mnt}/usr/local/sbin"
	if [ -f /lib/firmware/qcom/sm8450/SM8450-HDK-tplg.bin.zst ]; then
		zstd -dc /lib/firmware/qcom/sm8450/SM8450-HDK-tplg.bin.zst | sudo tee "${mnt}/lib/firmware/qcom/sm8450/SM8450-HDK-tplg.bin" >/dev/null
		sudo chmod 0644 "${mnt}/lib/firmware/qcom/sm8450/SM8450-HDK-tplg.bin"
	fi

	if [ -d "${OUT_DIR}/firmware/qcom" ]; then
		sudo mkdir -p "${mnt}/lib/firmware/qcom"
		sudo cp -a "${OUT_DIR}/firmware/qcom/." "${mnt}/lib/firmware/qcom/"
		sudo chown -R root:root "${mnt}/lib/firmware/qcom"
		sudo chmod -R a+rX "${mnt}/lib/firmware/qcom"
	fi
	stage_deb_bundle "${mnt}" "ssc-debs" hexagonrpcd libhexagonrpc0.4 iio-sensor-proxy
	stage_deb_bundle "${mnt}" "ui-debs" upower "file:/usr/share/backgrounds/gnome/blobs-d.svg" gnome-console gnome-system-monitor
	stage_deb_bundle "${mnt}" "audio-debs" alsa-ucm-conf
	stage_deb_bundle "${mnt}" "camera-debs" megapixels imagemagick libimage-exiftool-perl
	stage_deb_bundle "${mnt}" "modem-debs" rmtfs libqmi-utils
	stage_deb_bundle "${mnt}" "gps-debs" gpsd gpsd-tools
	if [ -d "${OUT_DIR}/sensors-config/sensors" ]; then
		sudo mkdir -p "${mnt}/var/lib/droid-juicer/sensors/sensors"
		sudo cp -a "${OUT_DIR}/sensors-config/sensors/." "${mnt}/var/lib/droid-juicer/sensors/sensors/"
		sudo chown -R root:root "${mnt}/var/lib/droid-juicer"
		sudo chmod -R a+rX "${mnt}/var/lib/droid-juicer"
	fi

	if [ -f "${mnt}/usr/local/bin/keel" ]; then
		sudo python3 - "${mnt}/usr/local/bin/keel" <<'PY'
import sys
p = sys.argv[1]
s = open(p, "r", encoding="utf-8").read()
old = """has_gpu=0
for drv in /sys/class/drm/card*/device/driver; do
    [ -e "$drv" ] || continue
    target="$(readlink -f "$drv" 2>/dev/null || true)"
    case "$target" in
        *adreno*|*kgsl*) has_gpu=1 ;;
    esac
done
if [ "$has_gpu" -eq 0 ] && ! grep -qiE 'adreno.*initialized|kgsl-3d0.*bound' /run/pstore/live-dmesg.txt 2>/dev/null; then
    export WLR_RENDERER="${WLR_RENDERER:-pixman}"
fi"""
new = """has_gpu=0
for drv in /sys/class/drm/card*/device/driver /sys/bus/platform/drivers/adreno/*.gpu; do
    [ -e "$drv" ] || continue
    target="$(readlink -f "$drv" 2>/dev/null || true)"
    case "$target" in
        *adreno*|*kgsl*|*/3d00000.gpu)
            [ -c /dev/dri/renderD128 ] && has_gpu=1
            ;;
    esac
done
if [ "$has_gpu" -eq 0 ] && ! grep -qiE 'adreno.*initialized|kgsl-3d0.*bound' /run/pstore/live-dmesg.txt 2>/dev/null; then
    export WLR_RENDERER="${WLR_RENDERER:-pixman}"
elif [ "$has_gpu" -eq 1 ]; then
    export WLR_RENDERER="${WLR_RENDERER:-gles2}"
fi"""
if old in s:
    open(p, "w", encoding="utf-8").write(s.replace(old, new, 1))
PY
		sudo chmod 0755 "${mnt}/usr/local/bin/keel"
	fi

	if [ -f "${mnt}/usr/local/bin/gt2pro-deck-child" ]; then
		sudo python3 - "${mnt}/usr/local/bin/gt2pro-deck-child" <<'PY'
import sys
p = sys.argv[1]
s = open(p, "r", encoding="utf-8").read()
old = "export LIBGL_ALWAYS_SOFTWARE=1"
new = """if [ ! -c /dev/dri/renderD128 ] || [ ! -e /sys/bus/platform/drivers/adreno/3d00000.gpu ]; then
    export LIBGL_ALWAYS_SOFTWARE=1
fi"""
if old in s and new not in s:
    s = s.replace(old, new, 1)

lock_block = """if command -v gsettings >/dev/null 2>&1; then
    gsettings set org.gnome.desktop.screensaver lock-enabled false 2>/dev/null || true
    gsettings set org.gnome.desktop.session idle-delay 300 2>/dev/null || true
    gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 'nothing' 2>/dev/null || true
    gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-battery-type 'nothing' 2>/dev/null || true
    gsettings set mobi.phosh.shell.lockscreen require-unlock false 2>/dev/null || true
fi
if [ -x /usr/libexec/deck ]; then"""
if "gsettings set org.gnome.desktop.screensaver lock-enabled false" not in s:
    s = s.replace("if [ -x /usr/libexec/deck ]; then", lock_block, 1)
s = s.replace("exec /usr/libexec/deck >/run/deck.log 2>&1", "exec /usr/libexec/deck --unlocked >/run/deck.log 2>&1")
open(p, "w", encoding="utf-8").write(s)
PY
		sudo chmod 0755 "${mnt}/usr/local/bin/gt2pro-deck-child"
	fi

	# Boot systemd (/sbin/init -> /lib/systemd/systemd) instead of a /bin/sh /init loop.
	sudo rm -f "${mnt}/init"

	if [ ! -s "${mnt}/etc/machine-id" ]; then
		if command -v dbus-uuidgen >/dev/null 2>&1; then
			dbus-uuidgen | sudo tee "${mnt}/etc/machine-id" >/dev/null
		else
			tr -d '-' < /proc/sys/kernel/random/uuid | sudo tee "${mnt}/etc/machine-id" >/dev/null
		fi
		sudo chmod 0444 "${mnt}/etc/machine-id"
	fi

	sudo "${REPO_ROOT}/Documentation/realme-gt2pro/gt2pro-rootfs-sync" \
		--root "${mnt}" \
		--src "${REPO_ROOT}/Documentation/realme-gt2pro"

	sync
	sudo umount "${mnt}"
	rmdir "${mnt}"
	trap - RETURN
}

export CMDLINE
EXTRA_ARGS=(
	--sync-defconfig
	--with-modules
	--hybrid-dtb
	--out-dir "${OUT_DIR}"
	--dist-dir "${DIST_DIR}"
)
if [ -f "${ROOTFS_IMG}" ]; then
	sync_rootfs_helpers "${ROOTFS_IMG}"
	EXTRA_ARGS+=(--rootfs-img "${ROOTFS_IMG}")
fi

"${REPO_ROOT}/build-gt2pro.sh" "${EXTRA_ARGS[@]}" "${PASSTHROUGH_ARGS[@]}"
if [ "${SHOW_HELP}" -eq 1 ]; then
	exit 0
fi

boot_payload_dir="${DIST_DIR}/boot-payload"
mkdir -p "${boot_payload_dir}"
cp -f "${DIST_DIR}/boot.img" "${boot_payload_dir}/boot.img"
cp -f "${DIST_DIR}/vendor_boot.img" "${boot_payload_dir}/vendor_boot.img"
cp -f "${DIST_DIR}/Image" "${boot_payload_dir}/Image"
cp -f "${DIST_DIR}/initramfs.cpio.lz4" "${boot_payload_dir}/initramfs.cpio.lz4"
cp -f "${DIST_DIR}/sm8450-realme-gt2pro.dtb" "${boot_payload_dir}/sm8450-realme-gt2pro.dtb"
(
	cd "${boot_payload_dir}"
	sha256sum boot.img vendor_boot.img Image initramfs.cpio.lz4 sm8450-realme-gt2pro.dtb > SHA256SUMS
	sha256sum -c SHA256SUMS >/dev/null
)

package_rootfs_sync

krel_file="${OUT_DIR}/include/config/kernel.release"
if [ -r "${krel_file}" ]; then
	krel="$(cat "${krel_file}")"
else
	krel="$(make -s -C "${REPO_ROOT}" O="${OUT_DIR}" ARCH=arm64 LLVM=1 kernelrelease)"
fi

depmod_bin="$(command -v depmod || true)"
if [ -z "${depmod_bin}" ]; then
	for cand in /usr/sbin/depmod /sbin/depmod; do
		if [ -x "${cand}" ]; then
			depmod_bin="${cand}"
			break
		fi
	done
fi
[ -n "${depmod_bin}" ] || { echo "ERROR: depmod not found (install kmod)" >&2; exit 1; }

if [ -f "${ROOTFS_IMG}" ]; then
	mnt_sync="$(mktemp -d "${TMPDIR:-/tmp}/gt2pro-postsync.XXXXXX")"
	trap 'sudo umount "'"${mnt_sync}"'" 2>/dev/null || true; rmdir "'"${mnt_sync}"'" 2>/dev/null || true' EXIT
	sudo mount -o loop "${ROOTFS_IMG}" "${mnt_sync}"

	sudo install -d -m 0755 "${mnt_sync}/boot"
	for f in boot.img vendor_boot.img Image initramfs.cpio.lz4 sm8450-realme-gt2pro.dtb SHA256SUMS; do
		sudo install -m 0644 "${boot_payload_dir}/${f}" "${mnt_sync}/boot/${f}"
	done

	if [ -n "${krel}" ] && [ -d "${mnt_sync}/lib/modules/${krel}" ]; then
		tar -C "${mnt_sync}/lib/modules" --sort=name --owner=0 --group=0 --numeric-owner \
			-cf - "${krel}" | gzip -n -9 > "${DIST_DIR}/modules.tar.gz"
		update_dist_sha256 "modules.tar.gz"
	fi

	sync
	sudo umount "${mnt_sync}"
	rmdir "${mnt_sync}"
	trap - EXIT

	(
		cd "$(dirname "${ROOTFS_IMG}")"
		sha256sum "$(basename "${ROOTFS_IMG}")" > "$(basename "${ROOTFS_IMG}").sha256"
		sha256sum -c "$(basename "${ROOTFS_IMG}").sha256" >/dev/null
	)
else
	mod_stage="$(mktemp -d "${TMPDIR:-/tmp}/gt2pro-modules-stage.XXXXXX")"
	trap 'rm -rf "'"${mod_stage}"'"' EXIT
	make -j"${JOBS:-$(nproc)}" -C "${REPO_ROOT}" O="${OUT_DIR}" ARCH=arm64 LLVM=1 \
		INSTALL_MOD_PATH="${mod_stage}" INSTALL_MOD_STRIP=1 modules_install
	chmod -R a+rX "${mod_stage}/lib/modules/${krel}"
	"${depmod_bin}" -a -b "${mod_stage}" "${krel}"
	chmod -R a+rX "${mod_stage}/lib/modules/${krel}"
	tar -C "${mod_stage}/lib/modules" --sort=name --owner=0 --group=0 --numeric-owner \
		-cf - "${krel}" | gzip -n -9 > "${DIST_DIR}/modules.tar.gz"
	rm -rf "${mod_stage}"
	trap - EXIT
	update_dist_sha256 "modules.tar.gz"
fi

record_camera_debs_sha256

if [ -f "${DIST_DIR}/SHA256SUMS" ]; then
	(cd "${DIST_DIR}" && sha256sum -c SHA256SUMS >/dev/null)
fi

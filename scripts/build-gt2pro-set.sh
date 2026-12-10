#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# Repeatable full image-set builder for realme GT 2 Pro (mb009 / SM8450):
# builds Image, modules, hybrid DTB, boot.img, vendor_boot.img, and syncs
# modules + init/WLAN/BT/capture helpers into the Debian UI rootfs image.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="${OUT_DIR:-${REPO_ROOT}/out}"
DIST_DIR="${DIST_DIR:-${OUT_DIR}/dist}"
ROOTFS_IMG="${ROOTFS_IMG:-${DIST_DIR}/debian-rootfs-ui-arm64.img}"
DEBIAN_URL="${DEBIAN_URL:-http://172.16.42.2:8081/$(basename "${ROOTFS_IMG}")}"
DEFAULT_CMDLINE="earlycon=tty0,115200n8 console=tty0 console=ttyMSM0,115200n8 console=ttyGS0 ignore_loglevel loglevel=8 initcall_debug clk_ignore_unused pd_ignore_unused nokaslr printk.time=1 printk.devkmsg=on panic_on_no_udc=1 oops=panic panic=600 no_autorender root=PARTLABEL=linux rootfstype=ext4 rw rootwait debian_url=${DEBIAN_URL}"
CMDLINE="${CMDLINE:-${DEFAULT_CMDLINE}}"

sync_rootfs_helpers() {
	local img="$1"
	local mnt
	mnt="$(mktemp -d "${TMPDIR:-/tmp}/gt2pro-rootfs.XXXXXX")"
	trap 'sudo umount "'"${mnt}"'" 2>/dev/null || true; rmdir "'"${mnt}"'" 2>/dev/null || true' RETURN

	sudo mount -o loop "${img}" "${mnt}"

	sudo install -m 0755 "${REPO_ROOT}/Documentation/realme-gt2pro/gt2pro-bt-init" \
		"${mnt}/usr/local/sbin/gt2pro-bt-init"
	sudo install -m 0755 "${REPO_ROOT}/Documentation/realme-gt2pro/gt2pro-wifi-init" \
		"${mnt}/usr/local/sbin/gt2pro-wifi-init"
	sudo install -m 0755 "${REPO_ROOT}/Documentation/realme-gt2pro/gt2pro-udhcpc-hook" \
		"${mnt}/usr/local/sbin/gt2pro-udhcpc-hook"
	sudo install -m 0755 "${REPO_ROOT}/Documentation/realme-gt2pro/gt2pro-wifi-connect" \
		"${mnt}/usr/local/bin/gt2pro-wifi-connect"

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
	sudo install -m 0755 "${REPO_ROOT}/Documentation/realme-gt2pro/gt2pro-reboot-fastboot" \
		"${mnt}/usr/local/sbin/gt2pro-reboot-fastboot"
	sudo install -m 0755 "${REPO_ROOT}/Documentation/realme-gt2pro/gt2pro-kernel-update" \
		"${mnt}/usr/local/sbin/gt2pro-kernel-update"
	sudo install -m 0755 "${REPO_ROOT}/Documentation/realme-gt2pro/gt2pro-live-dmesg" \
		"${mnt}/usr/local/sbin/gt2pro-live-dmesg"
	sudo install -m 0755 "${REPO_ROOT}/Documentation/realme-gt2pro/gt2pro-tap-capture.py" \
		"${mnt}/usr/local/bin/gt2pro-tap-capture.py"
	sudo install -m 0755 "${REPO_ROOT}/Documentation/realme-gt2pro/gt2pro-tap-capture-start" \
		"${mnt}/usr/local/bin/gt2pro-tap-capture-start"

	sudo mkdir -p "${mnt}/etc/modules-load.d"
	printf 'pci-pwrctrl-pwrseq\nath11k_pci\nhci_uart\n' | sudo tee "${mnt}/etc/modules-load.d/gt2pro-wifi-bt.conf" >/dev/null
	sudo chmod 0644 "${mnt}/etc/modules-load.d/gt2pro-wifi-bt.conf"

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
lines = upsert_kv(lines, "org.gnome.desktop.session:Phosh", "idle-delay", "0")
lines = upsert_kv(lines, "mobi.phosh.shell.lockscreen:Phosh", "require-unlock", "false")
open(p, "w", encoding="utf-8").write("\n".join(lines) + "\n")
PY
			sudo chmod 0644 "${mnt}/usr/share/glib-2.0/schemas/00_mobi.Phosh.gschema.override"
		fi
		sudo tee "${mnt}/usr/share/glib-2.0/schemas/99_gt2pro_lockscreen.gschema.override" >/dev/null <<'EOF'
[org.gnome.desktop.screensaver]
lock-enabled=false

[org.gnome.desktop.session]
idle-delay=0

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
	sudo tee "${mnt}/usr/local/sbin/gt2pro-adsp-power.py" >/dev/null <<'EOF'
#!/usr/bin/env python3
import fcntl
import os
import struct
import subprocess
import time

WDT_PATH = "/dev/watchdog0"
WDIOC_SETTIMEOUT = 0xC0045706


def wr(path, val):
    with open(path, "w", encoding="utf-8") as f:
        f.write(val)


def main():
    if not any(
        os.path.exists(f"/proc/device-tree/soc/{node}/status")
        and open(f"/proc/device-tree/soc/{node}/status", "rb").read().rstrip(b"\x00") == b"okay"
        for node in ("remoteproc-adsp@03000000", "remoteproc-cdsp@32300000", "remoteproc-slpi@02400000")
    ):
        print("ADSP_REMOTEPROC_DISABLED")
        return

    if os.path.exists("/sys/class/remoteproc/remoteproc0/state"):
        with open("/sys/class/remoteproc/remoteproc0/state", encoding="utf-8") as f:
            if f.read().strip() == "running":
                return

    subprocess.run(["modprobe", "gunyah_wdt"], check=False)
    fd = None
    if os.path.exists(WDT_PATH):
        fd = os.open(WDT_PATH, os.O_RDWR)
        t = bytearray(struct.pack("i", 32))
        fcntl.ioctl(fd, WDIOC_SETTIMEOUT, t)

    try:
        subprocess.run(["modprobe", "qcom_battmgr"], check=False)
        subprocess.run(["modprobe", "qcom_q6v5_pas"], check=False)

        # Let ADSP charger_pd + PM8350B APSD finish before resetting HS USB PHY.
        time.sleep(7.0)
        if fd is not None:
            os.write(fd, b"\x00")

        wr("/sys/bus/platform/drivers/dwc3-qcom/unbind", "a600000.usb-ml")
        wr("/sys/bus/platform/drivers/qcom-snps-hs-femto-v2-phy/unbind", "88e3000.phy-ml")
        time.sleep(0.5)
        wr("/sys/bus/platform/drivers/qcom-snps-hs-femto-v2-phy/bind", "88e3000.phy-ml")
        time.sleep(0.5)
        if not os.path.exists("/sys/bus/platform/drivers/dwc3-qcom/a600000.usb-ml"):
            try:
                wr("/sys/bus/platform/drivers/dwc3-qcom/bind", "a600000.usb-ml")
            except OSError:
                pass
        time.sleep(0.5)
        subprocess.run(["ip", "addr", "replace", "172.16.42.1/24", "dev", "usb0"], check=False)
        subprocess.run(["ip", "link", "set", "usb0", "up"], check=False)
        subprocess.run([
            "modprobe", "-a",
            "pinctrl_sm8450_lpass_lpi",
            "q6prm", "q6prm_clocks",
            "snd_q6apm", "q6apm_lpass_dais", "q6apm_dai",
            "snd_soc_lpass_va_macro", "snd_soc_lpass_rx_macro", "snd_soc_lpass_tx_macro",
            "soundwire_qcom", "snd_soc_wcd938x_sdw", "snd_soc_wcd938x",
            "snd_soc_sc8280xp", "fastrpc",
            "leds_qcom_flash", "leds_qcom_lpg", "nxp_nci_i2c",
            "camcc_sm8450", "i2c_qcom_cci",
        ], check=False)
        print("ADSP_POWER_READY")
    finally:
        if fd is not None:
            os.write(fd, b"V")
            os.close(fd)


if __name__ == "__main__":
    main()
EOF
	sudo chmod 0755 "${mnt}/usr/local/sbin/gt2pro-adsp-power.py"

	if [ -d "${mnt}/etc/systemd/system" ]; then
		sudo tee "${mnt}/etc/systemd/system/gt2pro-adsp-power.service" >/dev/null <<'EOF'
[Unit]
Description=realme GT 2 Pro ADSP and PMIC GLINK power supply bring-up
After=network.target ssh.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/gt2pro-adsp-power.py

[Install]
WantedBy=multi-user.target
EOF
		sudo chmod 0644 "${mnt}/etc/systemd/system/gt2pro-adsp-power.service"
		sudo mkdir -p "${mnt}/etc/systemd/system/multi-user.target.wants"
		sudo rm -f "${mnt}/etc/systemd/system/multi-user.target.wants/gt2pro-adsp-power.service"
	fi

	if [ -d "${OUT_DIR}/firmware/qcom" ]; then
		sudo mkdir -p "${mnt}/lib/firmware/qcom"
		sudo cp -a "${OUT_DIR}/firmware/qcom/." "${mnt}/lib/firmware/qcom/"
		sudo chown -R root:root "${mnt}/lib/firmware/qcom"
		sudo chmod -R a+rX "${mnt}/lib/firmware/qcom"
	fi

	if [ -f "${mnt}/usr/local/bin/phoc" ]; then
		sudo python3 - "${mnt}/usr/local/bin/phoc" <<'PY'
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
		sudo chmod 0755 "${mnt}/usr/local/bin/phoc"
	fi

	if [ -f "${mnt}/usr/local/bin/gt2pro-phosh-child" ]; then
		sudo python3 - "${mnt}/usr/local/bin/gt2pro-phosh-child" <<'PY'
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
    gsettings set org.gnome.desktop.session idle-delay 0 2>/dev/null || true
    gsettings set mobi.phosh.shell.lockscreen require-unlock false 2>/dev/null || true
fi
if [ -x /usr/libexec/phosh ]; then"""
if "gsettings set org.gnome.desktop.screensaver lock-enabled false" not in s:
    s = s.replace("if [ -x /usr/libexec/phosh ]; then", lock_block, 1)
s = s.replace("exec /usr/libexec/phosh >/run/phosh.log 2>&1", "exec /usr/libexec/phosh --unlocked >/run/phosh.log 2>&1")
open(p, "w", encoding="utf-8").write(s)
PY
		sudo chmod 0755 "${mnt}/usr/local/bin/gt2pro-phosh-child"
	fi

	sudo tee "${mnt}/init" >/dev/null <<'EOF'
#!/bin/sh
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
/bin/mount -t proc proc /proc 2>/dev/null || true
/bin/mount -t sysfs sysfs /sys 2>/dev/null || true
/bin/mount -t debugfs none /sys/kernel/debug 2>/dev/null || true
/bin/mount -t devtmpfs devtmpfs /dev 2>/dev/null || true
/bin/mkdir -p /dev/pts /dev/shm /run/user/0 /run/pstore /run/dbus /run/sshd
/bin/chmod 0700 /run/user/0
/bin/chmod 0755 /run/sshd
/bin/mount -t devpts devpts /dev/pts 2>/dev/null || true
/bin/mount -t tmpfs -o mode=1777 tmpfs /dev/shm 2>/dev/null || true
if [ -r /etc/hostname ] && command -v hostname >/dev/null 2>&1; then
    hostname -F /etc/hostname 2>/dev/null || true
fi
if [ ! -s /etc/machine-id ] && command -v dbus-uuidgen >/dev/null 2>&1; then
    dbus-uuidgen > /etc/machine-id 2>/dev/null || true
fi
echo "DEBIAN-ROOTFS-PID1-START" > /dev/kmsg
echo "=== debian rootfs pid1 ==="
echo "hostname: $(cat /etc/hostname 2>/dev/null)"
/bin/cat /etc/os-release 2>/dev/null || true
/bin/ip addr 2>/dev/null | grep -E "^[0-9]|inet" | head -20 || true
if [ -d /opt/wifi-debs ] && ! command -v iw >/dev/null 2>&1; then
    dpkg -i --force-confold /opt/wifi-debs/*.deb >/run/wifi-debs-dpkg.log 2>&1 || true
fi
if command -v depmod >/dev/null 2>&1 && [ -d "/lib/modules/$(uname -r)" ] && [ ! -f "/lib/modules/$(uname -r)/modules.dep" ]; then
    depmod -a >/run/depmod.log 2>&1 || true
fi
if [ -x /lib/systemd/systemd-udevd ]; then
    /lib/systemd/systemd-udevd --daemon >/run/udevd.log 2>&1 || true
    udevadm trigger --subsystem-match=block --subsystem-match=drm --subsystem-match=input --subsystem-match=pci --subsystem-match=serial --subsystem-match=platform --subsystem-match=spmi --subsystem-match=i2c >/dev/null 2>&1 || true
    udevadm settle --timeout=3 >/dev/null 2>&1 || true
fi
for mod in pci-pwrctrl-pwrseq ath11k_pci hci_uart; do
    modprobe "${mod}" >/dev/null 2>&1 || true
done
if [ -x /usr/local/sbin/gt2pro-live-dmesg ]; then
    /usr/local/sbin/gt2pro-live-dmesg >/run/live-dmesg-svc.log 2>&1 &
fi
if [ -x /usr/local/sbin/gt2pro-bt-init ]; then
    /usr/local/sbin/gt2pro-bt-init &
fi
if [ -x /usr/local/sbin/gt2pro-wifi-init ]; then
    /usr/local/sbin/gt2pro-wifi-init &
fi
if [ -x /usr/bin/dbus-daemon ]; then
    /usr/bin/dbus-daemon --system --fork --nopidfile >/run/dbus-system.log 2>&1 || true
fi
if [ -x /usr/sbin/sshd ]; then
    if [ ! -f /etc/ssh/ssh_host_ed25519_key ] && command -v ssh-keygen >/dev/null 2>&1; then
        ssh-keygen -A >/run/ssh-keygen.log 2>&1 || true
    fi
    /usr/sbin/sshd -E /run/sshd.log || true
fi
if command -v seatd >/dev/null 2>&1; then
    seatd -u root -g root >/run/seatd.log 2>&1 &
    w=0
    while [ ! -S /run/seatd.sock ] && [ "$w" -lt 20 ]; do
        sleep 0.1
        w=$((w + 1))
    done
fi
if [ -x /usr/local/bin/gt2pro-phoc-start ] && ! grep -q "no_phoc" /proc/cmdline 2>/dev/null; then
    /usr/local/bin/gt2pro-phoc-start >/run/phoc-start.log 2>&1 || true
fi
if [ -x /usr/local/bin/gt2pro-tap-capture-start ]; then
    /usr/local/bin/gt2pro-tap-capture-start >/run/tap-capture-start.log 2>&1 || true
fi
echo "=== shell ready ==="
while true; do
    /bin/sh
    sleep 1
done
EOF
	sudo chmod 0755 "${mnt}/init"

	sudo mkdir -p "${mnt}/etc/ssh/sshd_config.d"
	sudo tee "${mnt}/etc/ssh/sshd_config.d/99-gt2pro-usb0.conf" >/dev/null <<'EOF'
ListenAddress 0.0.0.0
PermitRootLogin prohibit-password
PasswordAuthentication no
PubkeyAuthentication yes
EOF
	sudo chmod 0644 "${mnt}/etc/ssh/sshd_config.d/99-gt2pro-usb0.conf"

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

"${REPO_ROOT}/build-gt2pro.sh" "${EXTRA_ARGS[@]}" "$@"

krel_file="${OUT_DIR}/include/config/kernel.release"
if [ -r "${krel_file}" ] && [ -f "${ROOTFS_IMG}" ]; then
	krel="$(cat "${krel_file}")"
	mnt_mod="$(mktemp -d "${TMPDIR:-/tmp}/gt2pro-modtar.XXXXXX")"
	if sudo mount -o loop,ro "${ROOTFS_IMG}" "${mnt_mod}" 2>/dev/null; then
		if [ -d "${mnt_mod}/lib/modules/${krel}" ]; then
			tar -C "${mnt_mod}/lib/modules" -czf "${DIST_DIR}/modules.tar.gz" "${krel}"
			if [ -f "${DIST_DIR}/SHA256SUMS" ]; then
				grep -v '  modules\.tar\.gz$' "${DIST_DIR}/SHA256SUMS" > "${DIST_DIR}/SHA256SUMS.tmp" || true
				(cd "${DIST_DIR}" && sha256sum modules.tar.gz >> SHA256SUMS.tmp)
				mv -f "${DIST_DIR}/SHA256SUMS.tmp" "${DIST_DIR}/SHA256SUMS"
			fi
		fi
		sudo umount "${mnt_mod}" 2>/dev/null || true
	fi
	rmdir "${mnt_mod}" 2>/dev/null || true
fi

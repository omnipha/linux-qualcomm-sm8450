#!/bin/sh
# SPDX-License-Identifier: BSD-3-Clause
#
# Bring-up USB-C composite gadget setup for realme GT 2 Pro (SM8450 / taro).
#
# Exposes:
#   - CDC-ACM serial function (acm.usb0 -> /dev/ttyGS0 kernel console + tty)
#   - USB Ethernet function (rndis.usb0 by default, or ecm.usb0 / ncm.usb0 -> usb0)
#
# Requires built-in (or loaded) kernel options from omnipha_sm8450_defconfig:
#   CONFIG_CONFIGFS_FS, CONFIG_USB_CONFIGFS, CONFIG_USB_CONFIGFS_ACM,
#   CONFIG_USB_CONFIGFS_RNDIS / _ECM / _NCM, CONFIG_U_SERIAL_CONSOLE,
#   CONFIG_USB_DWC3_QCOM, CONFIG_PHY_QCOM_USB_SNPS_FEMTO_V2.
#
# Overrides (in order of precedence: CLI arg, env var, /proc/cmdline, default):
#   $1 / GADGET_NET / gadget_net=<rndis|ecm|ncm>   (default: rndis)
#   GADGET_IP / gadget_ip=<cidr|none>             (default: 172.16.42.1/24)
#   GADGET_UDC                                    (default: a600000.usb)

set -eu

# Ensure essential pseudo-filesystems are mounted when run from early initramfs.
mount_if_needed() {
	fstype="$1"
	target="$2"
	[ -d "$target" ] || mkdir -p "$target"
	if [ -r /proc/mounts ]; then
		if grep -q " $target " /proc/mounts; then
			return 0
		fi
	fi
	mount -t "$fstype" "$fstype" "$target"
}

mount_if_needed proc /proc
mount_if_needed sysfs /sys
mount_if_needed devtmpfs /dev || true
mount_if_needed configfs /sys/kernel/config

# Parse optional kernel cmdline overrides (gadget_net=..., gadget_ip=...).
CMDLINE_NET=""
CMDLINE_IP=""
if [ -r /proc/cmdline ]; then
	for arg in $(cat /proc/cmdline); do
		case "$arg" in
			gadget_net=*) CMDLINE_NET="${arg#gadget_net=}" ;;
			gadget_ip=*)  CMDLINE_IP="${arg#gadget_ip=}" ;;
		esac
	done
fi

NET_FUNC="${1:-${GADGET_NET:-${CMDLINE_NET:-rndis}}}"
GADGET_IP="${GADGET_IP:-${CMDLINE_IP:-172.16.42.1/24}}"
PREFERRED_UDC="${GADGET_UDC:-a600000.usb}"
GADGET_NAME="${GADGET_NAME:-gt2pro}"
DEV_MAC="${GADGET_DEV_MAC:-02:00:00:84:50:01}"
HOST_MAC="${GADGET_HOST_MAC:-02:00:00:84:50:02}"
UDC_TIMEOUT_S="${UDC_TIMEOUT_S:-5}"

case "$NET_FUNC" in
	rndis|ecm|ncm) ;;
	*)
		echo "gadget-setup: unsupported network function '$NET_FUNC' (use rndis, ecm, or ncm)" >&2
		exit 1
		;;
esac

CONFIGFS_GADGET="/sys/kernel/config/usb_gadget"
if [ ! -d "$CONFIGFS_GADGET" ]; then
	echo "gadget-setup: $CONFIGFS_GADGET missing (CONFIG_USB_CONFIGFS / configfs unavailable)" >&2
	exit 1
fi

# Wait briefly for DWC3/PHY probe to register the UDC during early boot.
UDC=""
waited=0
while [ "$waited" -le "$UDC_TIMEOUT_S" ]; do
	if [ -e "/sys/class/udc/$PREFERRED_UDC" ]; then
		UDC="$PREFERRED_UDC"
		break
	fi
	for entry in /sys/class/udc/*; do
		if [ -e "$entry" ]; then
			UDC="${entry##*/}"
			break 2
		fi
	done
	if [ "$waited" -lt "$UDC_TIMEOUT_S" ]; then
		sleep 1
	fi
	waited=$((waited + 1))
done

if [ -z "$UDC" ]; then
	echo "gadget-setup: no UDC appeared under /sys/class/udc within ${UDC_TIMEOUT_S}s" >&2
	exit 1
fi

GADGET_DIR="$CONFIGFS_GADGET/$GADGET_NAME"
mkdir -p "$GADGET_DIR"

# Do not unbind an already active gadget (preserves live ttyGS0 console).
if [ -s "$GADGET_DIR/UDC" ]; then
	CURRENT_UDC="$(cat "$GADGET_DIR/UDC" 2>/dev/null || true)"
	if [ -n "$CURRENT_UDC" ]; then
		echo "gadget-setup: $GADGET_NAME already bound to $CURRENT_UDC"
		exit 0
	fi
fi

# Multifunction Composite Gadget (IAD class 0xEF/0x02/0x01 for ACM + RNDIS/ECM).
echo 0x1d6b > "$GADGET_DIR/idVendor"
echo 0x0104 > "$GADGET_DIR/idProduct"
echo 0x0100 > "$GADGET_DIR/bcdDevice"
echo 0x0200 > "$GADGET_DIR/bcdUSB"
echo 0xef > "$GADGET_DIR/bDeviceClass"
echo 0x02 > "$GADGET_DIR/bDeviceSubClass"
echo 0x01 > "$GADGET_DIR/bDeviceProtocol"

SERIAL="RE547F-0001"
if [ -r /sys/devices/soc0/serial_number ]; then
	SOC_SERIAL="$(cat /sys/devices/soc0/serial_number 2>/dev/null || true)"
	if [ -n "$SOC_SERIAL" ]; then
		SERIAL="$SOC_SERIAL"
	fi
fi

mkdir -p "$GADGET_DIR/strings/0x409"
echo "$SERIAL" > "$GADGET_DIR/strings/0x409/serialnumber"
echo "Omnipha" > "$GADGET_DIR/strings/0x409/manufacturer"
echo "realme GT 2 Pro (SM8450)" > "$GADGET_DIR/strings/0x409/product"

# 1) USB Ethernet function (rndis.usb0 / ecm.usb0 / ncm.usb0).
NET_DIR="$GADGET_DIR/functions/${NET_FUNC}.usb0"
mkdir -p "$NET_DIR"
if [ -w "$NET_DIR/dev_addr" ]; then
	echo "$DEV_MAC" > "$NET_DIR/dev_addr"
fi
if [ -w "$NET_DIR/host_addr" ]; then
	echo "$HOST_MAC" > "$NET_DIR/host_addr"
fi

# 2) CDC-ACM serial function (allocates ttyGS0 and registers ttyGS console).
ACM_DIR="$GADGET_DIR/functions/acm.usb0"
mkdir -p "$ACM_DIR"
if [ -w "$ACM_DIR/console" ]; then
	echo 1 > "$ACM_DIR/console"
fi

# Configuration c.1.
CFG_DIR="$GADGET_DIR/configs/c.1"
mkdir -p "$CFG_DIR/strings/0x409"
echo "ACM + $NET_FUNC" > "$CFG_DIR/strings/0x409/configuration"
echo 500 > "$CFG_DIR/MaxPower"

# Link network function before ACM so Windows RNDIS / OS descriptors bind interface 0.
[ -L "$CFG_DIR/${NET_FUNC}.usb0" ] || ln -s "$NET_DIR" "$CFG_DIR/${NET_FUNC}.usb0"
[ -L "$CFG_DIR/acm.usb0" ] || ln -s "$ACM_DIR" "$CFG_DIR/acm.usb0"

if [ "$NET_FUNC" = "rndis" ]; then
	echo 1 > "$GADGET_DIR/os_desc/use"
	echo 0xcd > "$GADGET_DIR/os_desc/b_vendor_code"
	echo "MSFT100" > "$GADGET_DIR/os_desc/qw_sign"
	echo "RNDIS" > "$NET_DIR/os_desc/interface.rndis/compatible_id"
	echo "5162001" > "$NET_DIR/os_desc/interface.rndis/sub_compatible_id"
	[ -L "$GADGET_DIR/os_desc/c.1" ] || ln -s "$CFG_DIR" "$GADGET_DIR/os_desc/c.1"
fi

# Bind composite gadget to UDC (replays printk CON_PRINTBUFFER over ttyGS0).
echo "$UDC" > "$GADGET_DIR/UDC"

# Bring up the gadget network interface if userspace tools are present.
IFACE="usb0"
if [ -r "$NET_DIR/ifname" ]; then
	READ_IFACE="$(cat "$NET_DIR/ifname" 2>/dev/null || true)"
	if [ -n "$READ_IFACE" ]; then
		IFACE="$READ_IFACE"
	fi
fi

if [ "$GADGET_IP" != "none" ]; then
	if command -v ip >/dev/null 2>&1; then
		ip link set "$IFACE" up || true
		ip addr replace "$GADGET_IP" dev "$IFACE" || true
	elif command -v ifconfig >/dev/null 2>&1; then
		IP_ONLY="${GADGET_IP%/*}"
		ifconfig "$IFACE" "$IP_ONLY" netmask 255.255.255.0 up || true
	else
		echo "gadget-setup: neither 'ip' nor 'ifconfig' found; leaving $IFACE unconfigured" >&2
	fi
fi

echo "gadget-setup: bound $GADGET_NAME ($NET_FUNC + acm) to $UDC ($IFACE=$GADGET_IP)"

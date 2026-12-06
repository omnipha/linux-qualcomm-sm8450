#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
#
# Autonomous slot-b flash & boot-measurement helper for realme GT 2 Pro (SM8450 / taro).
#
# Guardrails (enforced):
#   - ONLY flashes boot_b and vendor_boot_b (slot a remains untouched Stock fallback).
#   - NEVER touches vbmeta, dtbo, radio, efs, persist, modem, devinfo, xbl, abl, etc.
#   - NEVER runs fastboot flashing lock.
#   - NEVER modifies /home/gregor/mb009-build/rescue/stock-partitions/.
#
# Reports structured status:
#   BOOTED_ADB                (slot _b booted and reachable via adb)
#   BOOTED_MAINLINE_TTYACM    (mainline USB gadget ttyACM console appeared)
#   BOOTED_FASTBOOT_FALLBACK  (bootloader returned to fastboot instead of booting)
#   DEAD                      (fell back to slot _a, timed out, or crashdump/EDL)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

BOOT_IMG=""
VENDOR_BOOT_IMG=""
TIMEOUT=90
LABEL="test"
LOG_FILE="${REPO_ROOT}/out/dist/flash-test.log"
RESTORE_A=0
RESTORE_ONLY=0
SERIAL="${ANDROID_SERIAL:-}"

usage() {
	cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Flashes boot_b and vendor_boot_b, activates slot b, reboots, waits up to TIMEOUT
seconds for ADB/fastboot/ttyACM, and logs structured result to LOG_FILE.

Options:
  --boot PATH          Path to boot.img to flash to boot_b (required unless --restore-only)
  --vendor-boot PATH   Path to vendor_boot.img to flash to vendor_boot_b (required unless --restore-only)
  --timeout N          Seconds to wait after reboot (default: ${TIMEOUT})
  --label TEXT         Label for this test iteration (default: ${LABEL})
  --log PATH           Log file path (default: ${LOG_FILE})
  --serial ID          Optional adb/fastboot device serial
  --restore-a          After test, ensure active slot is restored to a (reboots if in ADB _b)
  --restore-only       Do not flash; just set active slot to a and reboot to Android a
  -h, --help           Show this help
EOF
}

while [ "$#" -gt 0 ]; do
	case "$1" in
		--boot)
			BOOT_IMG="$2"
			shift 2
			;;
		--vendor-boot)
			VENDOR_BOOT_IMG="$2"
			shift 2
			;;
		--timeout)
			TIMEOUT="$2"
			shift 2
			;;
		--label)
			LABEL="$2"
			shift 2
			;;
		--log)
			LOG_FILE="$2"
			shift 2
			;;
		--serial)
			SERIAL="$2"
			shift 2
			;;
		--restore-a)
			RESTORE_A=1
			shift
			;;
		--restore-only)
			RESTORE_ONLY=1
			shift
			;;
		-h|--help)
			usage
			exit 0
			;;
		*)
			echo "ERROR: unknown option: $1" >&2
			usage >&2
			exit 1
			;;
	esac
done

for tool in adb fastboot sha256sum date lsusb; do
	if ! command -v "${tool}" >/dev/null 2>&1; then
		echo "ERROR: required tool not found: ${tool}" >&2
		exit 1
	fi
done

adb_cmd() {
	if [ -n "${SERIAL}" ]; then
		adb -s "${SERIAL}" "$@"
	else
		adb "$@"
	fi
}

fb_cmd() {
	if [ -n "${SERIAL}" ]; then
		fastboot -s "${SERIAL}" "$@"
	else
		fastboot "$@"
	fi
}

have_adb_device() {
	local out
	out="$(adb devices | awk 'NR>1 && $2=="device" {print $1}')"
	if [ -n "${SERIAL}" ]; then
		echo "${out}" | grep -qx "${SERIAL}"
	else
		[ -n "${out}" ]
	fi
}

have_fb_device() {
	local out
	out="$(fastboot devices | awk '{print $1}')"
	if [ -n "${SERIAL}" ]; then
		echo "${out}" | grep -qx "${SERIAL}"
	else
		[ -n "${out}" ]
	fi
}

getvar_val() {
	local var="$1"
	fb_cmd getvar "${var}" 2>&1 | awk -F': ' -v v="${var}" '$1==v {print $2; exit}'
}

ensure_fastboot() {
	if have_fb_device; then
		return 0
	fi
	if have_adb_device; then
		echo "Device in ADB; rebooting to bootloader..." >&2
		adb_cmd reboot bootloader
		local waited=0
		while [ "${waited}" -lt 30 ]; do
			if have_fb_device; then
				return 0
			fi
			sleep 1
			waited=$((waited + 1))
		done
	fi
	echo "NO_USB_DEVICE: neither fastboot nor adb reachable. lsusb:" >&2
	lsusb >&2 || true
	return 2
}

verify_fastboot_target() {
	local is_userspace product unlocked
	is_userspace="$(getvar_val is-userspace)"
	product="$(getvar_val product)"
	unlocked="$(getvar_val unlocked)"

	if [ "${is_userspace}" != "no" ]; then
		echo "ERROR: expected is-userspace=no, got '${is_userspace}'" >&2
		exit 1
	fi
	if [ "${product}" != "taro" ]; then
		echo "ERROR: expected product=taro, got '${product}'" >&2
		exit 1
	fi
	if [ "${unlocked}" != "yes" ]; then
		echo "ERROR: expected unlocked=yes, got '${unlocked}'" >&2
		exit 1
	fi
}

mkdir -p "$(dirname "${LOG_FILE}")"

if [ "${RESTORE_ONLY}" -eq 1 ]; then
	ensure_fastboot
	verify_fastboot_target
	fb_cmd set_active a
	fb_cmd reboot
	waited=0
	while [ "${waited}" -lt "${TIMEOUT}" ]; do
		if have_adb_device; then
			slot="$(adb_cmd shell getprop ro.boot.slot_suffix 2>/dev/null | tr -d '\r' || true)"
			if [ "${slot}" = "_a" ]; then
				echo "RESTORED_SLOT_A: adb ready on _a after ${waited}s"
				exit 0
			fi
		fi
		sleep 1
		waited=$((waited + 1))
	done
	echo "WARN: rebooted to slot a, adb not yet seen within ${TIMEOUT}s" >&2
	exit 1
fi

if [ -z "${BOOT_IMG}" ] || [ -z "${VENDOR_BOOT_IMG}" ]; then
	echo "ERROR: --boot and --vendor-boot are required" >&2
	usage >&2
	exit 1
fi

[ -f "${BOOT_IMG}" ] || { echo "ERROR: missing boot image: ${BOOT_IMG}" >&2; exit 1; }
[ -f "${VENDOR_BOOT_IMG}" ] || { echo "ERROR: missing vendor_boot image: ${VENDOR_BOOT_IMG}" >&2; exit 1; }

BOOT_SHA="$(sha256sum "${BOOT_IMG}" | awk '{print $1}')"
VBOOT_SHA="$(sha256sum "${VENDOR_BOOT_IMG}" | awk '{print $1}')"
BOOT_SIZE="$(stat -c %s "${BOOT_IMG}")"
VBOOT_SIZE="$(stat -c %s "${VENDOR_BOOT_IMG}")"

ensure_fastboot
verify_fastboot_target

PRE_SLOT="$(getvar_val current-slot)"
PRE_A_OK="$(getvar_val slot-successful:a)"
PRE_B_RETRY="$(getvar_val slot-retry-count:b)"

echo "Flashing slot b (boot_b=${BOOT_IMG}, vendor_boot_b=${VENDOR_BOOT_IMG})..." >&2
fb_cmd flash boot_b "${BOOT_IMG}"
fb_cmd flash vendor_boot_b "${VENDOR_BOOT_IMG}"
fb_cmd set_active b

POST_FLASH_SLOT="$(getvar_val current-slot)"
if [ "${POST_FLASH_SLOT}" != "b" ]; then
	echo "ERROR: failed to set active slot to b (got '${POST_FLASH_SLOT}')" >&2
	exit 1
fi

START_TS="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
START_EPOCH="$(date +%s)"
fb_cmd reboot

# Allow USB stack to drop out of fastboot before polling.
sleep 4

RESULT="DEAD"
DETAIL="timeout_${TIMEOUT}s"
ELAPSED=0
DETECTED_SLOT=""
DTB_IDX=""
DTBO_IDX=""
KERNEL_VER=""
FB_SLOT_AFTER=""
FB_RETRY_B=""
FB_UNBOOT_B=""
USB_SNAPSHOT=""

while true; do
	NOW_EPOCH="$(date +%s)"
	ELAPSED=$((NOW_EPOCH - START_EPOCH))
	if [ "${ELAPSED}" -ge "${TIMEOUT}" ]; then
		USB_SNAPSHOT="$(lsusb | tr '\n' ';')"
		break
	fi

	if have_fb_device; then
		RESULT="BOOTED_FASTBOOT_FALLBACK"
		FB_SLOT_AFTER="$(getvar_val current-slot || true)"
		FB_RETRY_B="$(getvar_val slot-retry-count:b || true)"
		FB_UNBOOT_B="$(getvar_val slot-unbootable:b || true)"
		DETAIL="fastboot_after_${ELAPSED}s(slot=${FB_SLOT_AFTER},retry_b=${FB_RETRY_B},unbootable_b=${FB_UNBOOT_B})"
		# Safety: restore active slot to a immediately while in fastboot
		fb_cmd set_active a >/dev/null 2>&1 || true
		break
	fi

	if have_adb_device; then
		# Wait briefly for init/props if adbd just came up
		for _ in 1 2 3 4 5; do
			DETECTED_SLOT="$(adb_cmd shell getprop ro.boot.slot_suffix 2>/dev/null | tr -d '\r' || true)"
			[ -n "${DETECTED_SLOT}" ] && break
			sleep 1
		done
		DTB_IDX="$(adb_cmd shell getprop ro.boot.dtb_idx 2>/dev/null | tr -d '\r' || true)"
		DTBO_IDX="$(adb_cmd shell getprop ro.boot.dtbo_idx 2>/dev/null | tr -d '\r' || true)"
		KERNEL_VER="$(adb_cmd shell uname -r 2>/dev/null | tr -d '\r' || true)"
		if [ "${DETECTED_SLOT}" = "_b" ]; then
			RESULT="BOOTED_ADB"
			DETAIL="adb_slot_b_after_${ELAPSED}s(dtb_idx=${DTB_IDX},dtbo_idx=${DTBO_IDX},uname=${KERNEL_VER})"
			if [ "${RESTORE_A}" -eq 1 ]; then
				adb_cmd reboot bootloader || true
				for _ in $(seq 1 25); do
					if have_fb_device; then
						fb_cmd set_active a >/dev/null 2>&1 || true
						fb_cmd reboot >/dev/null 2>&1 || true
						break
					fi
					sleep 1
				done
			fi
		else
			RESULT="DEAD"
			DETAIL="fell_back_to_slot_${DETECTED_SLOT}_after_${ELAPSED}s(dtb_idx=${DTB_IDX},dtbo_idx=${DTBO_IDX},uname=${KERNEL_VER})"
		fi
		break
	fi

	if ls /dev/ttyACM* >/dev/null 2>&1 || lsusb | grep -q "1d6b:0104"; then
		RESULT="BOOTED_MAINLINE_TTYACM"
		DETAIL="gadget_detected_after_${ELAPSED}s($(ls /dev/ttyACM* 2>/dev/null | tr '\n' ' '))"
		break
	fi

	if lsusb | grep -qiE "05c6:900e|05c6:9008"; then
		RESULT="DEAD"
		USB_SNAPSHOT="$(lsusb | grep -iE '05c6:900e|05c6:9008' | tr '\n' ';')"
		DETAIL="qcom_edl_or_crashdump_after_${ELAPSED}s(${USB_SNAPSHOT})"
		break
	fi

	sleep 1
done

END_TS="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"

{
	echo "=== FLASH_TEST ${START_TS} label=${LABEL} ==="
	echo "RESULT=${RESULT}"
	echo "DETAIL=${DETAIL}"
	echo "ELAPSED_S=${ELAPSED}"
	echo "PRE_SLOT=${PRE_SLOT} PRE_A_OK=${PRE_A_OK} PRE_B_RETRY=${PRE_B_RETRY}"
	echo "BOOT_IMG=${BOOT_IMG} size=${BOOT_SIZE} sha256=${BOOT_SHA}"
	echo "VENDOR_BOOT_IMG=${VENDOR_BOOT_IMG} size=${VBOOT_SIZE} sha256=${VBOOT_SHA}"
	if [ -n "${USB_SNAPSHOT}" ]; then
		echo "USB_SNAPSHOT=${USB_SNAPSHOT}"
	fi
	echo ""
} | tee -a "${LOG_FILE}"

echo "RESULT=${RESULT} DETAIL=${DETAIL}"
if [ "${RESULT}" = "BOOTED_ADB" ] || [ "${RESULT}" = "BOOTED_MAINLINE_TTYACM" ]; then
	exit 0
fi
exit 10

#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
#
# Reproducible kernel, DTB, and Android Boot Image v4 packaging script for the
# realme GT 2 Pro (RMX3300 CN / RMX3301 global, device RE547F, SM8450 / taro).
#
# Produces in OUT_DIR (default: ./out) and packages into DIST_DIR (default: ./out/dist):
#   - Image                          (uncompressed arm64 Linux kernel packed into boot.img)
#   - Image.gz                       (gzip-compressed arm64 kernel, kept for reference)
#   - sm8450-realme-gt2pro.dtb       (device tree blob packed into vendor_boot.img)
#   - initramfs.cpio.gz              (generic ramdisk packed into boot.img)
#   - initramfs-minimal.cpio.gz      (Test-D minimal sh-only ramdisk, no gadget-setup.sh)
#   - vendor_ramdisk.cpio.gz         (vendor ramdisk packed into vendor_boot.img)
#   - boot.img                       (Android Boot Image header v4)
#   - boot-minimal.img               (Test-D Android Boot Image header v4 with minimal initramfs)
#   - boot-e1.img                    (E1 bisect: new Image + initramfs.cpio.gz for stock vendor_boot)
#   - vendor_boot.img                (Android Vendor Boot Image header v4)
#   - vendor_boot-e2.img             (E2 bisect: stock vendor_boot with only DTB swapped; when stock image available)
#   - vendor_boot-e2.abgleich.txt    (E2 field-by-field and byte-level verification vs stock)
#   - SHA256SUMS                     (reproducible SHA-256 manifest)
#
# Derived mkbootimg parameters and reference-tree sources:
#   All offsets and header fields below were derived from the read-only reference trees:
#   - --header_version 4:
#       * lineageos-realmegt2pro/source/patches/lineage-23.2/0001-remove-stale-vintf-conflict.patch
#         (device/oneplus/sm8450-common/BoardConfigCommon.mk: BOARD_BOOT_HEADER_VERSION := 4,
#         included by android_device_realme_ferrari/BoardConfig.mk)
#       * lineageos-realmegt2pro/release.json & INSTALL.md (split boot.img + vendor_boot.img)
#       * lineageos-realmegt2pro/source/lineage-24.0/tools/tests/test_bootimg.py (header_version = 4)
#   - --pagesize 4096:
#       * lineageos-realmegt2pro/source/lineage-24.0/tools/bootimg/bootimage.py
#         (BOOT_IMAGE_HEADER_V3_PAGESIZE = 4096; v3/v4 use fixed 4 KiB pages)
#       * lineageos-realmegt2pro/source/lineage-24.0/tools/tests/test_bootimg.py (page = 4096)
#       * pmaports-mirror/device/testing/device-oneplus-instantnoodlep/deviceinfo
#         (deviceinfo_flash_pagesize="4096", analogous OnePlus/Oplus Qualcomm tree)
#   - --base 0x00000000:
#       * lineageos-realmegt2pro/source/lineage-24.0/tools/tests/test_bootimg.py
#         (build_vendor_boot_v4 writes unshifted addresses: 0x8000, 0x1000000, 0x100, 0x1F00000)
#       * pmaports-mirror/device/testing/device-oneplus-instantnoodlep/deviceinfo
#         (deviceinfo_flash_offset_base="0x00000000"; explicit --base is required because AOSP
#         mkbootimg defaults --base to 0x10000000)
#   - --kernel_offset 0x00008000:
#       * lineageos-realmegt2pro/source/lineage-24.0/tools/tests/test_bootimg.py (kernel_addr = 0x8000)
#       * pmaports-mirror/device/testing/device-oneplus-instantnoodlep/deviceinfo
#         (deviceinfo_flash_offset_kernel="0x00008000")
#   - --ramdisk_offset 0x01000000:
#       * lineageos-realmegt2pro/source/lineage-24.0/tools/tests/test_bootimg.py (ramdisk_addr = 0x1000000)
#       * pmaports-mirror/device/testing/device-oneplus-instantnoodlep/deviceinfo
#         (deviceinfo_flash_offset_ramdisk="0x01000000")
#   - --tags_offset 0x00000100:
#       * lineageos-realmegt2pro/source/lineage-24.0/tools/tests/test_bootimg.py (tags_addr = 0x100)
#       * pmaports-mirror/device/testing/device-oneplus-instantnoodlep/deviceinfo
#         (deviceinfo_flash_offset_tags="0x00000100")
#   - --dtb <sm8450-realme-gt2pro.dtb> & --dtb_offset 0x01f00000 (in vendor_boot.img):
#       * Boot header v4 (bootimage.py) places the DTB in vendor_boot.img (VNDRBOOT), not boot.img
#       * lineageos-realmegt2pro/source/lineage-24.0/tools/tests/test_bootimg.py (dtb_addr = 0x1F00000)
#       * pmaports-mirror/device/testing/device-oneplus-instantnoodlep/deviceinfo
#         (deviceinfo_flash_offset_dtb="0x01f00000")
#   - Image (uncompressed) in boot.img:
#       * Verified against stock boot_a_A12.img (Linux kernel ARM64 boot executable Image,
#         little-endian, 4K pages; header v4 expects uncompressed Image, not Image.gz)
#   - --cmdline / --vendor_cmdline:
#       * earlycon=tty0 console=ttyMSM0,115200n8 console=ttyGS0 console=tty0 clk_ignore_unused pd_ignore_unused
#       * arch/arm64/configs/omnipha_sm8450_defconfig (CONFIG_CMDLINE)
#       * arch/arm64/boot/dts/qcom/sm8450-realme-gt2pro.dts (/chosen/bootargs)
#       * Documentation/realme-gt2pro/BUILD.md
#
# Owner-only flash and recovery path (NEVER invoked by this script):
#   Target: realme GT 2 Pro (RMX3300/RMX3301, RE547F), A/B slots, current slot _a,
#   bootloader already unlocked. Real bootloader fastboot is reachable via Deep Testing
#   on Android 12 (USB 18d1:d00d, is-userspace: no, product: taro).
#
#   Why both boot and vendor_boot must be flashed:
#     On SM8450 / Android Boot Image v4, the DTB lives in vendor_boot.img and the
#     bootloader loads the DTB from vendor_boot. A plain `fastboot boot boot.img`
#     would pair the mainline kernel with the stock vendor_boot DTB and cannot boot.
#
#   1. Verify unlocked bootloader & active slot before any write:
#        adb reboot bootloader
#        fastboot getvar is-userspace    # expect: no
#        fastboot getvar product         # expect: taro
#        fastboot getvar unlocked        # expect: yes
#        fastboot getvar current-slot    # expect: a (or b -> use _b)
#
#   2. Flash packaged images to the active slot (bootloader itself untouched):
#        fastboot flash boot out/dist/boot.img
#        fastboot flash vendor_boot out/dist/vendor_boot.img
#        fastboot reboot
#      (Or explicitly `boot_a`/`vendor_boot_a` per `fastboot getvar current-slot`.)
#
#   3. Recovery path (restore stock boot/vendor_boot from untouched OTA in ~/mb009-build/cn/):
#        payload_dumper --partitions boot,vendor_boot --out /tmp/stock-boot ~/mb009-build/cn/payload.bin
#        # (or unzip -p ~/mb009-build/cn/RMX3300_11_A_OTA_0250_all_CN.zip payload.bin first)
#        fastboot flash boot /tmp/stock-boot/boot.img
#        fastboot flash vendor_boot /tmp/stock-boot/vendor_boot.img
#        fastboot reboot
#      Because xbl, xbl_config, abl, devcfg, modem*, efs, fsc, fsg, persist, and vbmeta
#      are never modified or relocked, bootloader fastboot stays intact and recoverable.
#
#   4. Guarded partitions — NEVER flash or relock:
#        xbl, xbl_config, abl, devcfg, modem*, efs, fsc, fsg, persist, vbmeta
#        (vbmeta --disable-verification only if AVB blocks boot; NEVER fastboot flashing lock)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="${SCRIPT_DIR}"

DEFCONFIG="omnipha_sm8450_defconfig"
DTB_REL="qcom/sm8450-realme-gt2pro.dtb"
DTB_BASENAME="sm8450-realme-gt2pro.dtb"

OUT_DIR="${OUT_DIR:-${REPO_ROOT}/out}"
DIST_DIR="${DIST_DIR:-}"
JOBS="${JOBS:-$(nproc)}"
INITRAMFS="${INITRAMFS:-}"
VENDOR_RAMDISK="${VENDOR_RAMDISK:-}"
STOCK_VENDOR_BOOT="${STOCK_VENDOR_BOOT:-${HOME}/mb009-build/rescue/stock-partitions/vendor_boot_a_A12.img}"
STOCK_DTB="${STOCK_DTB:-}"
BASE_VENDOR_BOOT="${BASE_VENDOR_BOOT:-}"
KERNEL_IMAGE="${KERNEL_IMAGE:-Image}"
BUSYBOX="${BUSYBOX:-}"
DEFAULT_CMDLINE="earlycon=tty0,115200n8 console=tty0 console=ttyMSM0,115200n8 console=ttyGS0 ignore_loglevel loglevel=8 initcall_debug printk.time=1 clk_ignore_unused pd_ignore_unused nokaslr panic=5 oops=panic"
CMDLINE="${CMDLINE:-${DEFAULT_CMDLINE}}"
VENDOR_CMDLINE="${VENDOR_CMDLINE:-${DEFAULT_CMDLINE}}"

CLEAN_BUILD=0
SKIP_KERNEL=0
WITH_MODULES=0
SYNC_DEFCONFIG=0
HYBRID_DTB=0
ALLOW_STUB_VENDOR_BOOT=0
ROOTFS_IMG="${ROOTFS_IMG:-}"
MINIMAL_INITRAMFS="${MINIMAL_INITRAMFS:-0}"

# Derived SM8450 / taro (realme GT 2 Pro, ferrari) mkbootimg constants (header v4).
BOOT_HEADER_VERSION=4
BOOT_PAGE_SIZE=4096
BOOT_BASE="0x00000000"
BOOT_KERNEL_OFFSET="0x00008000"
BOOT_RAMDISK_OFFSET="0x01000000"
BOOT_TAGS_OFFSET="0x00000100"
BOOT_DTB_OFFSET="0x01f00000"

usage() {
	cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Builds Image, Image.gz, ${DTB_BASENAME}, boot.img, and vendor_boot.img for
the realme GT 2 Pro (RE547F, SM8450 / taro) reproducibly into DIST_DIR.

Options:
  --clean                  Remove OUT_DIR and DIST_DIR before building
  --skip-kernel            Skip kernel/DTB make step (repackage existing OUT_DIR outputs)
  --sync-defconfig         Force re-applying DEFCONFIG before building kernel
  --with-modules           Also build kernel modules (Image.gz modules ${DTB_REL})
  --hybrid-dtb             Generate stock-dtb0-based hybrid DTB via tools/gt2pro_hybrid_dtb.py
  --rootfs-img PATH        Install matching stripped /lib/modules/<ver> into ext4 rootfs image PATH (implies --with-modules)
  --initramfs PATH         Use custom gzipped cpio initramfs for boot.img
  --minimal-initramfs      Build boot.img with Test-D minimal /init (sh only, no gadget-setup.sh)
  --vendor-ramdisk PATH    Use custom gzipped cpio vendor ramdisk for vendor_boot.img
  --stock-vendor-boot PATH Stock vendor_boot.img for in-place DTB0 swap (default: ~/mb009-build/rescue/stock-partitions/vendor_boot_a_A12.img)
  --stock-dtb PATH         Raw stock dtb0 blob for --hybrid-dtb when STOCK_VENDOR_BOOT is absent
  --base-vendor-boot PATH  Verified 4-DTB vendor_boot.img fallback when STOCK_VENDOR_BOOT is absent (default: auto-probe /boot/vendor_boot.img)
  --allow-stub-vendor-boot Allow building an unbootable single-DTB stub vendor_boot.img when STOCK_VENDOR_BOOT and 4-DTB base are absent
  --kernel NAME            Kernel image name to pack into boot.img: Image (default for v4) or Image.gz
  --kernel-uncompressed    Pack uncompressed Image into boot.img (default for header v4)
  --busybox PATH           Use an explicit aarch64 static busybox binary (default: auto-fetch busybox-static:arm64)
  --out-dir PATH           Kbuild O= directory (default: ${REPO_ROOT}/out)
  --dist-dir PATH          Artifact output directory (default: <out-dir>/dist)
  -j, --jobs N             Parallel make jobs (default: nproc=${JOBS})
  -h, --help               Show this help and exit

Environment overrides:
  OUT_DIR, DIST_DIR, JOBS, INITRAMFS, MINIMAL_INITRAMFS, VENDOR_RAMDISK,
  STOCK_VENDOR_BOOT, BUSYBOX, CMDLINE, VENDOR_CMDLINE, SOURCE_DATE_EPOCH,
  KBUILD_BUILD_TIMESTAMP, KBUILD_BUILD_VERSION, KBUILD_BUILD_USER, KBUILD_BUILD_HOST

Owner flash commands (never executed by this script; bootloader untouched):
  fastboot flash boot <dist-dir>/boot.img
  fastboot flash vendor_boot <dist-dir>/vendor_boot.img
  fastboot reboot

Recovery path (extract stock boot/vendor_boot from ~/mb009-build/cn/payload.bin):
  payload_dumper --partitions boot,vendor_boot --out /tmp/stock-boot ~/mb009-build/cn/payload.bin
  fastboot flash boot /tmp/stock-boot/boot.img
  fastboot flash vendor_boot /tmp/stock-boot/vendor_boot.img
  fastboot reboot
EOF
}

while [ "$#" -gt 0 ]; do
	case "$1" in
		--clean)
			CLEAN_BUILD=1
			shift
			;;
		--skip-kernel)
			SKIP_KERNEL=1
			shift
			;;
		--sync-defconfig)
			SYNC_DEFCONFIG=1
			shift
			;;
		--with-modules)
			WITH_MODULES=1
			shift
			;;
		--hybrid-dtb)
			HYBRID_DTB=1
			shift
			;;
		--rootfs-img)
			ROOTFS_IMG="$2"
			WITH_MODULES=1
			shift 2
			;;
		--initramfs)
			INITRAMFS="$2"
			shift 2
			;;
		--minimal-initramfs)
			MINIMAL_INITRAMFS=1
			shift
			;;
		--vendor-ramdisk)
			VENDOR_RAMDISK="$2"
			shift 2
			;;
		--stock-vendor-boot)
			STOCK_VENDOR_BOOT="$2"
			shift 2
			;;
		--stock-dtb)
			STOCK_DTB="$2"
			shift 2
			;;
		--base-vendor-boot)
			BASE_VENDOR_BOOT="$2"
			shift 2
			;;
		--allow-stub-vendor-boot)
			ALLOW_STUB_VENDOR_BOOT=1
			shift
			;;
		--kernel)
			KERNEL_IMAGE="$2"
			shift 2
			;;
		--kernel-uncompressed)
			KERNEL_IMAGE="Image"
			shift
			;;
		--busybox)
			BUSYBOX="$2"
			shift 2
			;;
		--out-dir)
			OUT_DIR="$2"
			shift 2
			;;
		--dist-dir)
			DIST_DIR="$2"
			shift 2
			;;
		-j|--jobs)
			JOBS="$2"
			shift 2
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

if [ -z "${DIST_DIR}" ]; then
	DIST_DIR="${OUT_DIR}/dist"
fi

validate_4dtb_vendor_boot() {
	local vboot_path="$1"
	[ -r "${vboot_path}" ] || return 1
	python3 - "${REPO_ROOT}/tools/mkvendorboot_dtb_inplace.py" "${vboot_path}" <<'PYEOF'
import importlib.util
import sys

mod_path, img_path = sys.argv[1], sys.argv[2]
spec = importlib.util.spec_from_file_location("mkvb", mod_path)
mkvb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mkvb)

raw = open(img_path, "rb").read()
info = mkvb.parse_vendor_boot_v4(raw)
if info["page_size"] != 4096:
    raise SystemExit(1)
if info["vendor_ramdisk_size"] <= 0:
    raise SystemExit(1)
if info["dtb_size"] != 1972836:
    raise SystemExit(1)
blobs = mkvb.split_fdts(info["dtb_region"])
if len(blobs) != 4:
    raise SystemExit(1)
PYEOF
}

resolve_base_vendor_boot() {
	if [ -n "${BASE_VENDOR_BOOT}" ]; then
		if validate_4dtb_vendor_boot "${BASE_VENDOR_BOOT}" 2>/dev/null; then
			printf '%s\n' "${BASE_VENDOR_BOOT}"
			return 0
		fi
		echo "ERROR: --base-vendor-boot is missing, unreadable, or not a valid 4-DTB v4 vendor_boot.img: ${BASE_VENDOR_BOOT}" >&2
		return 1
	fi

	local cand
	for cand in \
		/boot/vendor_boot.img \
		"${OUT_DIR}/stock/vendor_boot.img" \
		/boot/backup/prev-*/vendor_boot.img \
		"${HOME}"/rescue/*/vendor_boot.img; do
		if [ -r "${cand}" ] && validate_4dtb_vendor_boot "${cand}" 2>/dev/null; then
			printf '%s\n' "${cand}"
			return 0
		fi
	done
	return 1
}

extract_dtb0_from_4dtb_vendor_boot() {
	local vboot_path="$1"
	local out_dtb="$2"
	local expected_cmdline="$3"
	python3 - "${REPO_ROOT}/tools/gt2pro_hybrid_dtb.py" "${vboot_path}" "${out_dtb}" "${expected_cmdline}" <<'PYEOF'
import importlib.util
import subprocess
import sys
import tempfile

mod_path, vboot_path, out_dtb, expected_cmdline = sys.argv[1:5]
spec = importlib.util.spec_from_file_location("gthyb", mod_path)
gthyb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gthyb)

dtb0 = gthyb.extract_dtb0_from_vendor_boot(vboot_path)
with open(out_dtb, "wb") as f:
    f.write(dtb0)

with tempfile.NamedTemporaryFile(suffix=".dts") as tf:
    subprocess.run(["dtc", "-q", "-I", "dtb", "-O", "dts", "-o", tf.name, out_dtb], check=True)
    dts_txt = open(tf.name, "r", encoding="utf-8", errors="replace").read()
import re
m = re.search(r'(?m)^\t\tbootargs\s*=\s*"([^"]*)";', dts_txt)
if m and m.group(1) != expected_cmdline:
    print(
        f"WARNING: reused dtb#0 from {vboot_path} has /chosen/bootargs differing from CMDLINE; "
        "boot.img --cmdline will still be passed by ABL.",
        file=sys.stderr,
    )
PYEOF
}

require_tools() {
	local missing=0
	for tool in make clang ld.lld llvm-objcopy mkbootimg unpack_bootimg dtc python3 cpio gzip lz4 file sha256sum find sort; do
		if ! command -v "${tool}" >/dev/null 2>&1; then
			echo "ERROR: required tool not found in PATH: ${tool}" >&2
			missing=1
		fi
	done
	if [ "${missing}" -ne 0 ]; then
		exit 1
	fi
}

setup_reproducibility_env() {
	export LC_ALL=C
	export TZ=UTC0

	if [ -z "${SOURCE_DATE_EPOCH:-}" ]; then
		# Pin the epoch to the last commit that touched the build inputs
		# (defconfig, device tree, initramfs sources) instead of HEAD. A
		# HEAD-derived epoch shifts the cpio mtimes with every commit, which
		# changes the gzip compressor state and makes initramfs/boot.img sizes
		# (and hashes) drift by a few bytes per commit — breaking
		# bit-reproducibility of the published bisect artifacts (E1
		# ramdisk_size 1034649 -> 1034652 -> 1034650).
		#
		# The pinned value below is the commit that last changed the kernel
		# config and the build inputs for the issue #9 bisect images
		# (1f5d8c4cd, 2026-12-06 11:52:05 +0100). It is kept as an explicit
		# constant so the published artifact hashes stay stable even when
		# unrelated commits land on top of it.
		SOURCE_DATE_EPOCH=1796554325
	fi
	export SOURCE_DATE_EPOCH

	if [ -z "${KBUILD_BUILD_TIMESTAMP:-}" ]; then
		KBUILD_BUILD_TIMESTAMP="$(date -u -d "@${SOURCE_DATE_EPOCH}" '+%a %b %d %H:%M:%S UTC %Y')"
	fi
	export KBUILD_BUILD_TIMESTAMP
	export KBUILD_BUILD_VERSION="${KBUILD_BUILD_VERSION:-1}"
	export KBUILD_BUILD_USER="${KBUILD_BUILD_USER:-omnipha}"
	export KBUILD_BUILD_HOST="${KBUILD_BUILD_HOST:-sm8450}"
}

build_deterministic_cpio() {
	local src_dir="$1"
	local out_file="$2"
	local include_root="$3"
	local comp="${4:-lz4}"

	# Normalize timestamps before packing so cpio outputs are byte-identical across runs.
	# Use legacy LZ4 frames (-l, magic 0x184c2102) when packing boot initramfs so Linux's
	# unlz4() seamlessly concatenates it after stock vendor_boot's LZ4 vendor_ramdisk.
	find "${src_dir}" -exec touch -h -d "@${SOURCE_DATE_EPOCH}" {} +
	if [ "${include_root}" = "1" ]; then
		(
			cd "${src_dir}"
			find . -print0 | LC_ALL=C sort -z | \
				cpio --null --reproducible -o -H newc --owner=0:0 --quiet
		)
	else
		(
			cd "${src_dir}"
			find . -mindepth 1 -print0 | LC_ALL=C sort -z | \
				cpio --null --reproducible -o -H newc --owner=0:0 --quiet
		)
	fi | case "${comp}" in
		lz4) lz4 -l -9 -c > "${out_file}" ;;
		gzip) gzip -n -9 > "${out_file}" ;;
		*) echo "ERROR: unsupported cpio compressor: ${comp}" >&2; return 1 ;;
	esac
}

verify_busybox_aarch64() {
	local bb_path="$1"
	[ -f "${bb_path}" ] || { echo "ERROR: BUSYBOX not found: ${bb_path}" >&2; exit 1; }
	if command -v file >/dev/null 2>&1; then
		local bb_desc
		bb_desc="$(file -b "${bb_path}")"
		case "${bb_desc}" in
			*aarch64*|*ARM\ aarch64*) ;;
			*)
				echo "ERROR: BUSYBOX does not appear to be an aarch64 binary: ${bb_desc}" >&2
				exit 1
				;;
		esac
		case "${bb_desc}" in
			*statically\ linked*) ;;
			*)
				echo "ERROR: BUSYBOX must be statically linked for initramfs: ${bb_desc}" >&2
				exit 1
				;;
		esac
	fi
}

resolve_busybox_aarch64() {
	if [ -n "${BUSYBOX}" ]; then
		verify_busybox_aarch64 "${BUSYBOX}"
		printf '%s\n' "${BUSYBOX}"
		return 0
	fi

	local cached_bb="${OUT_DIR}/tools/busybox-aarch64"
	if [ -x "${cached_bb}" ]; then
		verify_busybox_aarch64 "${cached_bb}"
		printf '%s\n' "${cached_bb}"
		return 0
	fi

	for tool in apt-get ar tar; do
		if ! command -v "${tool}" >/dev/null 2>&1; then
			echo "ERROR: ${tool} is required to fetch busybox-static:arm64 (or pass --busybox PATH)" >&2
			exit 1
		fi
	done

	local fetch_dir="${TMP_DIR}/busybox-fetch"
	mkdir -p "${fetch_dir}" "${OUT_DIR}/tools"
	echo "Fetching busybox-static:arm64 via apt-get download..." >&2
	(
		cd "${fetch_dir}"
		apt-get download busybox-static:arm64 >/dev/null
		local deb_file
		deb_file="$(find . -maxdepth 1 -name 'busybox-static_*_arm64.deb' | head -n 1)"
		[ -n "${deb_file}" ] || { echo "ERROR: busybox-static arm64 .deb not downloaded" >&2; exit 1; }
		ar x "${deb_file}"
		local data_tar
		data_tar="$(find . -maxdepth 1 -name 'data.tar.*' | head -n 1)"
		[ -n "${data_tar}" ] || { echo "ERROR: data.tar.* missing from ${deb_file}" >&2; exit 1; }
		tar -xf "${data_tar}" ./usr/bin/busybox
	)

	local extracted_bb="${fetch_dir}/usr/bin/busybox"
	verify_busybox_aarch64 "${extracted_bb}"
	install -m 0755 "${extracted_bb}" "${cached_bb}"
	printf '%s\n' "${cached_bb}"
}

prepare_initramfs() {
	local out_cpio_gz="$1"
	if [ -n "${INITRAMFS}" ]; then
		[ -f "${INITRAMFS}" ] || { echo "ERROR: INITRAMFS not found: ${INITRAMFS}" >&2; exit 1; }
		cp "${INITRAMFS}" "${out_cpio_gz}"
		return 0
	fi

	local busybox_bin
	busybox_bin="$(resolve_busybox_aarch64)"

	local stage="${TMP_DIR}/initramfs_root"
	mkdir -p "${stage}/bin" "${stage}/sbin" "${stage}/dev" "${stage}/dev/pts" \
		"${stage}/etc" "${stage}/proc" "${stage}/root" "${stage}/run" \
		"${stage}/sys" "${stage}/tmp"
	chmod 0755 "${stage}" "${stage}/bin" "${stage}/sbin" "${stage}/dev" \
		"${stage}/dev/pts" "${stage}/etc" "${stage}/proc" "${stage}/root" \
		"${stage}/run" "${stage}/sys"
	chmod 1777 "${stage}/tmp"

	local gadget_src="${REPO_ROOT}/Documentation/realme-gt2pro/gadget-setup.sh"
	[ -f "${gadget_src}" ] || { echo "ERROR: missing ${gadget_src}" >&2; exit 1; }

	install -m 0755 "${gadget_src}" "${stage}/sbin/gadget-setup.sh"

	cat <<'EOF' > "${stage}/sbin/reboot-bootloader"
#!/bin/sh
# SPDX-License-Identifier: BSD-3-Clause
#
# Autonomous reboot into bootloader fastboot (18d1:d00d) via nvmem-reboot-mode.
# Note: plain SysRq 'b' calls emergency_restart() without invoking reboot/panic
# notifiers; SysRq 'c' enters panic(), invoking nvmem_reboot_mode_panic() to
# program SDAM reboot_reason = 0x02 (bootloader) before resetting after delay.
set -eu

delay="${1:-2}"
case "${delay}" in
	''|*[!0-9]*)
		echo "usage: reboot-bootloader [panic_delay_seconds]" >&2
		exit 2
		;;
esac

echo "initramfs: reboot-bootloader (${delay}s panic timeout -> nvmem-reboot-mode 0x02)" > /dev/kmsg 2>/dev/null || true
dmesg > /run/pstore/live-dmesg.txt 2>/dev/null || true
sync
if [ -w /proc/sys/kernel/panic ]; then
	echo "${delay}" > /proc/sys/kernel/panic 2>/dev/null || true
fi
if [ -w /proc/sys/kernel/sysrq ]; then
	echo 1 > /proc/sys/kernel/sysrq 2>/dev/null || true
fi
echo c > /proc/sysrq-trigger
EOF
	chmod 0755 "${stage}/sbin/reboot-bootloader"

	cat <<'EOF' > "${stage}/init"
#!/bin/sh
# SPDX-License-Identifier: BSD-3-Clause
#
# Runnable BusyBox initramfs /init for realme GT 2 Pro (SM8450 / taro).

export PATH=/sbin:/bin:/usr/sbin:/usr/bin
export HOME=/root
export TERM=vt100

mkdir -p /proc /sys /dev /dev/pts /run /tmp /root
mount -t proc proc /proc 2>/dev/null || true
mount -t sysfs sysfs /sys 2>/dev/null || true
mount -t devtmpfs devtmpfs /dev 2>/dev/null || true
mkdir -p /dev/pts /sys/fs/pstore
mount -t devpts devpts /dev/pts 2>/dev/null || true
mount -t pstore pstore /sys/fs/pstore 2>/dev/null || true
mount -t tmpfs tmpfs /run 2>/dev/null || true

log_msg() {
	echo "$*" > /dev/kmsg 2>/dev/null || true
	if [ -c /dev/tty0 ]; then
		echo "$*" > /dev/tty0 2>/dev/null || true
	fi
}

log_msg "initramfs: mounted /proc /sys /dev /dev/pts"

# Default to PSCI SYSTEM_RESET cold reset; warm SYSTEM_RESET2 is forbidden until proven safe.
if [ -w /sys/kernel/reboot/mode ]; then
	echo cold > /sys/kernel/reboot/mode 2>/dev/null || true
fi

# Preserve any persistent pstore crash/console logs before gadget setup.
mkdir -p /run/pstore
pstore_count=0
for f in /sys/fs/pstore/*; do
	[ -e "$f" ] || continue
	cp "$f" /run/pstore/ 2>/dev/null || true
	sz=$(wc -c < "$f" 2>/dev/null || echo 0)
	log_msg "initramfs: pstore file ${f##*/} (${sz} B)"
	pstore_count=$((pstore_count + 1))
done
if [ "$pstore_count" -eq 0 ]; then
	log_msg "initramfs: /sys/fs/pstore empty"
fi

# Configure and bind USB-C composite gadget (ttyGS0 console + usb0 RNDIS/ECM).
if /sbin/gadget-setup.sh; then
	log_msg "initramfs: usb gadget bound OK"
else
	log_msg "initramfs: gadget-setup failed (no UDC or configfs error)"
	if grep -q "panic_on_no_udc=1" /proc/cmdline 2>/dev/null; then
		log_msg "initramfs: panic_on_no_udc=1 set; triggering sysrq crash for fastboot recovery"
		dmesg > /run/pstore/live-dmesg.txt 2>/dev/null || true
		sync
		sleep 3
		echo c > /proc/sysrq-trigger 2>/dev/null || true
	fi
fi

dmesg > /run/pstore/live-dmesg.txt 2>/dev/null || true
if command -v httpd >/dev/null 2>&1; then
	( cd /run/pstore && exec httpd -p 172.16.42.1:8080 -h . ) 2>/dev/null || true
fi
: > /run/.pre_switch_root
live_dmesg_pid=""
(
	export PATH="/usr/bin:/bin:/usr/sbin:/sbin"
	cd /run/pstore 2>/dev/null || exit 0
	while [ -e /run/.pre_switch_root ] && [ -x /bin/sleep ]; do
		sleep 5 || exit 0
		[ -e /run/.pre_switch_root ] || exit 0
		if dmesg > .live-dmesg.tmp 2>/dev/null; then
			mv .live-dmesg.tmp live-dmesg.txt 2>/dev/null || true
		fi
	done
) &
live_dmesg_pid=$!

# Optional magic cmdline timers for unattended return to fastboot:
#   - gt2pro_autoreboot=<seconds>: bounded pre-switch_root timer (0 = disabled, default)
#   - reboot_bootloader_after=<seconds>: unconditional timer
for arg in $(cat /proc/cmdline 2>/dev/null || true); do
	case "${arg}" in
		gt2pro_autoreboot=*)
			ar_delay="${arg#gt2pro_autoreboot=}"
			case "${ar_delay}" in
				''|*[!0-9]*|0) ;;
				*)
					log_msg "initramfs: scheduling pre-switch_root gt2pro_autoreboot in ${ar_delay}s"
					(
						sleep "${ar_delay}"
						if [ -e /run/.pre_switch_root ]; then
							log_msg "initramfs: gt2pro_autoreboot=${ar_delay}s expired before switch_root"
							exec /sbin/reboot-bootloader 2
						fi
					) &
					;;
			esac
			;;
		reboot_bootloader_after=*)
			rb_delay="${arg#reboot_bootloader_after=}"
			case "${rb_delay}" in
				''|*[!0-9]*|0) ;;
				*)
					log_msg "initramfs: scheduling autonomous bootloader reboot in ${rb_delay}s"
					(
						sleep "${rb_delay}"
						exec /sbin/reboot-bootloader 2
					) &
					;;
			esac
			;;
	esac
done

# Optional: start an SSH daemon if dropbear is installed in a custom initramfs.
if command -v dropbear >/dev/null 2>&1; then
	mkdir -p /etc/dropbear
	dropbear -R -B -p 172.16.42.1:22 || true
fi

# Wait briefly for /dev/ttyGS0 if UDC binding completed asynchronously.
waited=0
while [ ! -c /dev/ttyGS0 ] && [ "${waited}" -lt 5 ]; do
	sleep 1
	waited=$((waited + 1))
done

# Parse root=..., rootfstype=..., rootwait, and fallback debian_url=... from /proc/cmdline.
root_spec=""
root_fstype="ext4"
root_wait=0
debian_url=""
for arg in $(cat /proc/cmdline 2>/dev/null || true); do
	case "${arg}" in
		root=*) root_spec="${arg#root=}" ;;
		rootfstype=*) root_fstype="${arg#rootfstype=}" ;;
		rootwait) root_wait=1 ;;
		debian_url=*) debian_url="${arg#debian_url=}" ;;
	esac
done

switch_to_mnt() {
	target_init=""
	if [ -x /mnt/sbin/init ]; then
		target_init="/sbin/init"
	elif [ -x /mnt/init ]; then
		target_init="/init"
	fi
	if [ -z "${target_init}" ]; then
		log_msg "initramfs: /mnt mounted but neither /mnt/sbin/init nor /mnt/init is executable"
		return 1
	fi
	rm -f /run/.pre_switch_root
	if [ -n "${live_dmesg_pid}" ]; then
		kill "${live_dmesg_pid}" 2>/dev/null || true
		wait "${live_dmesg_pid}" 2>/dev/null || true
		live_dmesg_pid=""
	fi
	# Persist any captured pstore files to rootfs before switch_root in case early userspace fails.
	early_pstore_saved=0
	for pf in /sys/fs/pstore/*; do
		[ -f "${pf}" ] || continue
		if [ "${early_pstore_saved}" -eq 0 ]; then
			mkdir -p /mnt/var/lib/pstore-archive/initramfs-early 2>/dev/null || true
			early_pstore_saved=1
		fi
		cp -f "${pf}" "/mnt/var/lib/pstore-archive/initramfs-early/${pf##*/}" 2>/dev/null || true
	done
	[ "${early_pstore_saved}" -eq 1 ] && sync || true
	log_msg "initramfs: switching root to /mnt ${target_init}"
	dmesg > /run/pstore/live-dmesg.txt 2>/dev/null || true
	mkdir -p /mnt/proc /mnt/sys /mnt/dev /mnt/run
	mount --move /run /mnt/run 2>/dev/null || true
	mount --move /proc /mnt/proc 2>/dev/null || true
	mount --move /sys /mnt/sys 2>/dev/null || true
	mount --move /dev /mnt/dev 2>/dev/null || true
	if [ "${target_init}" = "/sbin/init" ]; then
		exec switch_root /mnt "${target_init}" || true
	elif [ -c /mnt/dev/ttyGS0 ] && [ -c /mnt/dev/kmsg ]; then
		exec switch_root /mnt "${target_init}" </mnt/dev/ttyGS0 >/mnt/dev/kmsg 2>&1 || true
	elif [ -c /mnt/dev/ttyGS0 ] && [ -c /mnt/dev/tty0 ]; then
		exec switch_root /mnt "${target_init}" </mnt/dev/ttyGS0 >/mnt/dev/tty0 2>&1 || true
	elif [ -c /mnt/dev/tty0 ]; then
		exec switch_root /mnt "${target_init}" </mnt/dev/tty0 >/mnt/dev/tty0 2>&1 || true
	else
		exec switch_root /mnt "${target_init}" || true
	fi
	mount --move /mnt/run /run 2>/dev/null || true
	mount --move /mnt/proc /proc 2>/dev/null || true
	mount --move /mnt/sys /sys 2>/dev/null || true
	mount --move /mnt/dev /dev 2>/dev/null || true
	return 1
}

if [ -n "${root_spec}" ]; then
	log_msg "initramfs: mounting persistent root ${root_spec} (${root_fstype})"
	mkdir -p /mnt
	root_tries=10
	[ "${root_wait}" -eq 1 ] && root_tries=30
	r_i=0
	root_dev=""
	while [ "${r_i}" -lt "${root_tries}" ]; do
		case "${root_spec}" in
			PARTLABEL=*)
				lbl="${root_spec#PARTLABEL=}"
				for uev in /sys/class/block/*/uevent; do
					[ -r "${uev}" ] || continue
					if grep -qx "PARTNAME=${lbl}" "${uev}" 2>/dev/null; then
						cand="/dev/${uev#/sys/class/block/}"
						cand="${cand%/uevent}"
						if [ -b "${cand}" ]; then
							root_dev="${cand}"
							break
						fi
					fi
				done
				;;
			/dev/*)
				[ -b "${root_spec}" ] && root_dev="${root_spec}"
				;;
		esac
		[ -n "${root_dev}" ] && break
		usleep 500000 2>/dev/null || sleep 1
		r_i=$((r_i + 1))
	done
	if [ -n "${root_dev}" ]; then
		if mount -t "${root_fstype}" -o rw "${root_dev}" /mnt 2>/run/pstore/root-mount.log; then
			log_msg "initramfs: mounted ${root_dev} rw"
			switch_to_mnt || log_msg "initramfs: switch_to_mnt failed on ${root_dev}"
			umount /mnt 2>/dev/null || true
		else
			log_msg "initramfs: failed mounting ${root_dev}: $(cat /run/pstore/root-mount.log 2>/dev/null || true)"
		fi
	else
		log_msg "initramfs: root ${root_spec} not found, trying fallback"
	fi
fi

if [ -n "${debian_url}" ]; then
	log_msg "initramfs: fetching Debian rootfs from ${debian_url}"
	dl_ok=0
	dl_try=0
	while [ "${dl_try}" -lt 30 ]; do
		if wget -q -T 15 -O /debian.img "${debian_url}" 2>/run/pstore/debian-wget.log; then
			if [ -s /debian.img ]; then
				dl_ok=1
				break
			fi
		fi
		dl_try=$((dl_try + 1))
		log_msg "initramfs: wget attempt ${dl_try}/30 waiting for ${debian_url}"
		sleep 2
	done

	if [ "${dl_ok}" -eq 1 ]; then
		img_sz=$(wc -c < /debian.img 2>/dev/null || echo 0)
		log_msg "initramfs: downloaded /debian.img (${img_sz} B); mounting ext4"
		mkdir -p /mnt
		mnt_ok=0
		if mount -t ext4 -o rw /debian.img /mnt 2>/run/pstore/debian-mount.log; then
			mnt_ok=1
		elif losetup /dev/loop0 /debian.img 2>>/run/pstore/debian-mount.log && mount -t ext4 -o rw /dev/loop0 /mnt 2>>/run/pstore/debian-mount.log; then
			mnt_ok=1
		fi

		if [ "${mnt_ok}" -eq 1 ]; then
			switch_to_mnt || log_msg "initramfs: switch_to_mnt failed on loopback"
			umount /mnt 2>/dev/null || true
		else
			log_msg "initramfs: failed to mount /debian.img: $(cat /run/pstore/debian-mount.log 2>/dev/null || true)"
		fi
	else
		log_msg "initramfs: wget failed after 30 attempts: $(cat /run/pstore/debian-wget.log 2>/dev/null || true)"
	fi
fi

# Drop to an interactive shell on /dev/ttyGS0 if available, else keep display/console alive.
if [ -c /dev/ttyGS0 ]; then
	log_msg "initramfs: starting shell on /dev/ttyGS0"
	while :; do
		setsid /bin/sh -c 'exec /bin/sh </dev/ttyGS0 >/dev/ttyGS0 2>&1' || sleep 1
	done
fi

log_msg "initramfs: /dev/ttyGS0 unavailable; falling back to /dev/tty0 shell"
if [ -c /dev/tty0 ]; then
	while :; do
		setsid /bin/sh -c 'exec /bin/sh </dev/tty0 >/dev/tty0 2>&1' || sleep 5
	done
fi

# Never exit PID 1 (prevents 'Attempted to kill init!' panic).
while :; do
	sleep 60
done
EOF
	chmod 0755 "${stage}/init"

	install -m 0755 "${busybox_bin}" "${stage}/bin/busybox"
	for applet in \
		sh ash \
		mount umount mountpoint mkdir rmdir mdev switch_root chroot losetup \
		setsid cttyhack stty tty \
		cat ls cp mv rm ln chmod chown touch stat readlink realpath \
		grep sed awk cut tr sort uniq head tail tee wc find xargs \
		echo printf true false test '[' \
		sleep usleep date uname id env pwd basename dirname seq \
		dmesg ps top kill df du free sync hexdump strings vi less more \
		ip ifconfig ping route netstat httpd wget \
		tar gzip gunzip zcat reboot poweroff halt
	do
		ln -s busybox "${stage}/bin/${applet}"
	done

	build_deterministic_cpio "${stage}" "${out_cpio_gz}" 1 lz4
}

prepare_minimal_initramfs() {
	local out_cpio_gz="$1"
	local busybox_bin
	busybox_bin="$(resolve_busybox_aarch64)"

	local stage="${TMP_DIR}/initramfs_minimal_root"
	mkdir -p "${stage}/bin" "${stage}/dev" "${stage}/proc" "${stage}/sys" "${stage}/tmp"
	chmod 0755 "${stage}" "${stage}/bin" "${stage}/dev" "${stage}/proc" "${stage}/sys"
	chmod 1777 "${stage}/tmp"

	cat <<'EOF' > "${stage}/init"
#!/bin/sh
# SPDX-License-Identifier: BSD-3-Clause
#
# Test-D minimal BusyBox initramfs /init (sh only, no gadget-setup.sh).

export PATH=/bin
export TERM=vt100

mkdir -p /proc /sys /dev /sys/fs/pstore
mount -t proc proc /proc 2>/dev/null || true
mount -t sysfs sysfs /sys 2>/dev/null || true
mount -t devtmpfs devtmpfs /dev 2>/dev/null || true
mkdir -p /sys/fs/pstore
mount -t pstore pstore /sys/fs/pstore 2>/dev/null || true

echo "initramfs-minimal: PID 1 /init reached (Test D)" > /dev/kmsg 2>/dev/null || true
if [ -c /dev/tty0 ]; then
	echo "initramfs-minimal: PID 1 /init reached (Test D)" > /dev/tty0 2>/dev/null || true
	while :; do
		/bin/sh </dev/tty0 >/dev/tty0 2>&1 || sleep 5
	done
fi

while :; do
	sleep 60
done
EOF
	chmod 0755 "${stage}/init"

	install -m 0755 "${busybox_bin}" "${stage}/bin/busybox"
	for applet in sh mount mkdir cat echo sleep dmesg ls; do
		ln -s busybox "${stage}/bin/${applet}"
	done

	build_deterministic_cpio "${stage}" "${out_cpio_gz}" 1 lz4
}

prepare_vendor_ramdisk() {
	local out_cpio_gz="$1"
	if [ -n "${VENDOR_RAMDISK}" ]; then
		[ -f "${VENDOR_RAMDISK}" ] || { echo "ERROR: VENDOR_RAMDISK not found: ${VENDOR_RAMDISK}" >&2; exit 1; }
		cp "${VENDOR_RAMDISK}" "${out_cpio_gz}"
		return 0
	fi

	local stage="${TMP_DIR}/vendor_ramdisk_root"
	mkdir -p "${stage}"
	build_deterministic_cpio "${stage}" "${out_cpio_gz}" 0 lz4
}

verify_images() {
	local boot_img="$1"
	local vendor_boot_img="$2"
	local expected_kernel="$3"
	local expected_dtb="$4"
	local inplace_vboot="${5:-0}"

	local v_boot="${TMP_DIR}/verify_boot"
	local v_vboot="${TMP_DIR}/verify_vendor_boot"
	mkdir -p "${v_boot}" "${v_vboot}"

	unpack_bootimg --boot_img "${boot_img}" --out "${v_boot}" > "${v_boot}/info.txt"
	grep -qx "boot magic: ANDROID!" "${v_boot}/info.txt" || {
		echo "ERROR: boot.img missing ANDROID! magic" >&2; exit 1;
	}
	grep -qx "boot image header version: ${BOOT_HEADER_VERSION}" "${v_boot}/info.txt" || {
		echo "ERROR: boot.img header version is not ${BOOT_HEADER_VERSION}" >&2; exit 1;
	}
	for tok in earlycon=tty0 console=ttyMSM0,115200n8 console=ttyGS0 console=tty0 clk_ignore_unused pd_ignore_unused; do
		grep -q "command line args: .*${tok}" "${v_boot}/info.txt" || {
			echo "ERROR: boot.img cmdline missing ${tok}" >&2; exit 1;
		}
	done
	cmp -s "${expected_kernel}" "${v_boot}/kernel" || {
		echo "ERROR: unpacked boot.img kernel does not match ${expected_kernel}" >&2; exit 1;
	}
	if [ -z "${INITRAMFS}" ] && [ "${MINIMAL_INITRAMFS}" -eq 0 ]; then
		local ramdisk_list="${v_boot}/ramdisk.list"
		local ramdisk_dir="${v_boot}/ramdisk_root"
		mkdir -p "${ramdisk_dir}"
		lz4 -dc "${v_boot}/ramdisk" | cpio -t --quiet > "${ramdisk_list}"
		for req in init sbin/gadget-setup.sh bin/busybox bin/sh bin/mount bin/setsid bin/cat bin/ls bin/mkdir bin/grep bin/ln bin/sleep bin/ip; do
			grep -qx "${req}" "${ramdisk_list}" || {
				echo "ERROR: unpacked boot.img ramdisk missing ${req}" >&2; exit 1;
			}
		done
		(
			cd "${ramdisk_dir}"
			lz4 -dc "${v_boot}/ramdisk" | cpio -idmu --quiet bin/busybox init sbin/gadget-setup.sh
		)
		verify_busybox_aarch64 "${ramdisk_dir}/bin/busybox"
		if command -v busybox >/dev/null 2>&1; then
			busybox sh -n "${ramdisk_dir}/init"
			busybox sh -n "${ramdisk_dir}/sbin/gadget-setup.sh"
		fi
	elif [ -z "${INITRAMFS}" ] && [ "${MINIMAL_INITRAMFS}" -eq 1 ]; then
		local ramdisk_list="${v_boot}/ramdisk.list"
		local ramdisk_dir="${v_boot}/ramdisk_root"
		mkdir -p "${ramdisk_dir}"
		lz4 -dc "${v_boot}/ramdisk" | cpio -t --quiet > "${ramdisk_list}"
		for req in init bin/busybox bin/sh bin/mount bin/sleep; do
			grep -qx "${req}" "${ramdisk_list}" || {
				echo "ERROR: unpacked minimal boot.img ramdisk missing ${req}" >&2; exit 1;
			}
		done
		(
			cd "${ramdisk_dir}"
			lz4 -dc "${v_boot}/ramdisk" | cpio -idmu --quiet bin/busybox init
		)
		verify_busybox_aarch64 "${ramdisk_dir}/bin/busybox"
		if command -v busybox >/dev/null 2>&1; then
			busybox sh -n "${ramdisk_dir}/init"
		fi
	fi

	unpack_bootimg --boot_img "${vendor_boot_img}" --out "${v_vboot}" > "${v_vboot}/info.txt"
	grep -qx "boot magic: VNDRBOOT" "${v_vboot}/info.txt" || {
		echo "ERROR: vendor_boot.img missing VNDRBOOT magic" >&2; exit 1;
	}
	grep -qx "vendor boot image header version: ${BOOT_HEADER_VERSION}" "${v_vboot}/info.txt" || {
		echo "ERROR: vendor_boot.img header version is not ${BOOT_HEADER_VERSION}" >&2; exit 1;
	}
	grep -qx "page size: 0x00001000" "${v_vboot}/info.txt" || {
		echo "ERROR: vendor_boot.img page size is not 4096 (0x00001000)" >&2; exit 1;
	}
	grep -qx "kernel load address: ${BOOT_KERNEL_OFFSET}" "${v_vboot}/info.txt" || {
		echo "ERROR: vendor_boot.img kernel load address mismatch" >&2; exit 1;
	}
	grep -qx "ramdisk load address: ${BOOT_RAMDISK_OFFSET}" "${v_vboot}/info.txt" || {
		echo "ERROR: vendor_boot.img ramdisk load address mismatch" >&2; exit 1;
	}
	grep -qx "kernel tags load address: ${BOOT_TAGS_OFFSET}" "${v_vboot}/info.txt" || {
		echo "ERROR: vendor_boot.img tags load address mismatch" >&2; exit 1;
	}
	grep -qx "dtb address: 0x0000000001f00000" "${v_vboot}/info.txt" || {
		echo "ERROR: vendor_boot.img dtb load address mismatch" >&2; exit 1;
	}
	if [ "${inplace_vboot}" -eq 1 ]; then
		grep -qx "dtb size: 1972836" "${v_vboot}/info.txt" || {
			echo "ERROR: in-place vendor_boot.img dtb size is not 1972836" >&2; exit 1;
		}
		python3 - "${v_vboot}/dtb" "${expected_dtb}" <<'PYEOF'
import struct, sys
region = open(sys.argv[1], "rb").read()
expected = open(sys.argv[2], "rb").read()
off, count = 0, 0
while off + 8 <= len(region):
    if region[off:off+4] == b"\xd0\x0d\xfe\xed":
        sz = struct.unpack(">I", region[off+4:off+8])[0]
        assert sz >= 8 and off + sz <= len(region), f"corrupt FDT at {off}"
        count += 1
        off += sz
    elif region[off] == 0:
        off += 1
    else:
        raise AssertionError(f"unexpected byte at {off}")
assert count == 4, f"expected 4 FDTs, got {count}"
assert region[8:len(expected)] == expected[8:], "dtb#0 payload mismatch"
PYEOF
	else
		for tok in earlycon=tty0 console=ttyMSM0,115200n8 console=ttyGS0 console=tty0 clk_ignore_unused pd_ignore_unused; do
			grep -q "vendor command line args: .*${tok}" "${v_vboot}/info.txt" || {
				echo "ERROR: vendor_boot.img vendor_cmdline missing ${tok}" >&2; exit 1;
			}
		done
		cmp -s "${expected_dtb}" "${v_vboot}/dtb" || {
			echo "ERROR: unpacked vendor_boot.img dtb does not match ${expected_dtb}" >&2; exit 1;
		}
	fi
}

validate_4dtb_vendor_boot() {
	local vboot_path="$1"
	[ -r "${vboot_path}" ] || return 1
	python3 - "${REPO_ROOT}/tools/mkvendorboot_dtb_inplace.py" "${vboot_path}" <<'PYEOF'
import importlib.util
import sys

mod_path, img_path = sys.argv[1], sys.argv[2]
spec = importlib.util.spec_from_file_location("mkvb", mod_path)
mkvb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mkvb)

raw = open(img_path, "rb").read()
info = mkvb.parse_vendor_boot_v4(raw)
if info["page_size"] != 4096:
    raise SystemExit(1)
if info["vendor_ramdisk_size"] <= 0:
    raise SystemExit(1)
if info["dtb_size"] != 1972836:
    raise SystemExit(1)
blobs = mkvb.split_fdts(info["dtb_region"])
if len(blobs) != 4:
    raise SystemExit(1)
PYEOF
}

resolve_base_vendor_boot() {
	if [ -n "${BASE_VENDOR_BOOT}" ]; then
		if validate_4dtb_vendor_boot "${BASE_VENDOR_BOOT}" 2>/dev/null; then
			printf '%s\n' "${BASE_VENDOR_BOOT}"
			return 0
		fi
		echo "ERROR: --base-vendor-boot is missing, unreadable, or not a valid 4-DTB v4 vendor_boot.img: ${BASE_VENDOR_BOOT}" >&2
		return 1
	fi

	local cand
	for cand in \
		/boot/vendor_boot.img \
		"${OUT_DIR}/stock/vendor_boot.img" \
		/boot/backup/prev-*/vendor_boot.img \
		"${HOME}"/rescue/*/vendor_boot.img; do
		if [ -r "${cand}" ] && validate_4dtb_vendor_boot "${cand}" 2>/dev/null; then
			printf '%s\n' "${cand}"
			return 0
		fi
	done
	return 1
}

extract_dtb0_from_4dtb_vendor_boot() {
	local vboot_path="$1"
	local out_dtb="$2"
	local expected_cmdline="$3"
	python3 - "${REPO_ROOT}/tools/gt2pro_hybrid_dtb.py" "${vboot_path}" "${out_dtb}" "${expected_cmdline}" <<'PYEOF'
import importlib.util
import subprocess
import sys
import tempfile

mod_path, vboot_path, out_dtb, expected_cmdline = sys.argv[1:5]
spec = importlib.util.spec_from_file_location("gthyb", mod_path)
gthyb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gthyb)

dtb0 = gthyb.extract_dtb0_from_vendor_boot(vboot_path)
with open(out_dtb, "wb") as f:
    f.write(dtb0)

with tempfile.NamedTemporaryFile(suffix=".dts") as tf:
    subprocess.run(["dtc", "-q", "-I", "dtb", "-O", "dts", "-o", tf.name, out_dtb], check=True)
    dts_txt = open(tf.name, "r", encoding="utf-8", errors="replace").read()
import re
m = re.search(r'(?m)^\t\tbootargs\s*=\s*"([^"]*)";', dts_txt)
if m and m.group(1) != expected_cmdline:
    print(
        f"WARNING: reused dtb#0 from {vboot_path} has /chosen/bootargs differing from CMDLINE; "
        "boot.img --cmdline will still be passed by ABL.",
        file=sys.stderr,
    )
PYEOF
}

require_tools
setup_reproducibility_env

TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/build-gt2pro.XXXXXX")"
trap 'rm -rf "${TMP_DIR}"' EXIT

if [ "${CLEAN_BUILD}" -eq 1 ]; then
	rm -rf "${OUT_DIR}" "${DIST_DIR}"
fi

if [ "${SKIP_KERNEL}" -eq 0 ]; then
	defconfig_path="${REPO_ROOT}/arch/arm64/configs/${DEFCONFIG}"
	defconfig_sha="$(sha256sum "${defconfig_path}" | awk '{print $1}')"
	stamp_file="${OUT_DIR}/.${DEFCONFIG}.sha256"

	if [ "${SYNC_DEFCONFIG}" -eq 1 ] || [ ! -f "${OUT_DIR}/.config" ] || [ ! -f "${stamp_file}" ] || [ "$(cat "${stamp_file}")" != "${defconfig_sha}" ]; then
		make -j"${JOBS}" -C "${REPO_ROOT}" O="${OUT_DIR}" ARCH=arm64 LLVM=1 "${DEFCONFIG}"
		make -C "${REPO_ROOT}" O="${OUT_DIR}" ARCH=arm64 LLVM=1 olddefconfig
		printf '%s\n' "${defconfig_sha}" > "${stamp_file}"
	fi

	targets=(Image Image.gz "${DTB_REL}")
	if [ "${WITH_MODULES}" -eq 1 ]; then
		targets+=(modules)
	fi
	make -j"${JOBS}" -C "${REPO_ROOT}" O="${OUT_DIR}" ARCH=arm64 LLVM=1 "${targets[@]}"
fi

IMAGE_RAW="${OUT_DIR}/arch/arm64/boot/Image"
IMAGE_GZ="${OUT_DIR}/arch/arm64/boot/Image.gz"
DTB_IMG="${OUT_DIR}/arch/arm64/boot/dts/${DTB_REL}"

for f in "${IMAGE_RAW}" "${IMAGE_GZ}" "${DTB_IMG}"; do
	[ -f "${f}" ] || { echo "ERROR: expected build output missing: ${f}" >&2; exit 1; }
done

mkdir -p "${DIST_DIR}"

cp "${IMAGE_RAW}" "${DIST_DIR}/Image"
cp "${IMAGE_GZ}" "${DIST_DIR}/Image.gz"
if [ ! -f "${STOCK_VENDOR_BOOT}" ]; then
	for cand_stock in "${OUT_DIR}/stock/vendor_boot_a_A12.img" /boot/stock/vendor_boot_a_A12.img; do
		if [ -r "${cand_stock}" ]; then
			STOCK_VENDOR_BOOT="${cand_stock}"
			break
		fi
	done
fi
if [ -z "${STOCK_DTB}" ]; then
	for cand_dtb in "${OUT_DIR}/stock/stock-dtb0.dtb" /boot/stock/stock-dtb0.dtb; do
		if [ -r "${cand_dtb}" ]; then
			STOCK_DTB="${cand_dtb}"
			break
		fi
	done
fi

INPLACE_SOURCE=""
if [ -f "${STOCK_VENDOR_BOOT}" ]; then
	INPLACE_SOURCE="${STOCK_VENDOR_BOOT}"
	if [ "${HYBRID_DTB}" -eq 1 ]; then
		python3 "${REPO_ROOT}/tools/gt2pro_hybrid_dtb.py" \
			--stock-vendor-boot "${STOCK_VENDOR_BOOT}" \
			--bootargs "${CMDLINE}" \
			--out-dtb "${DIST_DIR}/${DTB_BASENAME}" \
			--out-dts "${DIST_DIR}/sm8450-realme-gt2pro-hybrid.dts"
	else
		cp "${DTB_IMG}" "${DIST_DIR}/${DTB_BASENAME}"
	fi
elif [ -n "${STOCK_DTB}" ] && [ -f "${STOCK_DTB}" ]; then
	if ! INPLACE_SOURCE="$(resolve_base_vendor_boot)"; then
		echo "ERROR: STOCK_DTB (${STOCK_DTB}) requires a readable 4-DTB BASE_VENDOR_BOOT (e.g. /boot/vendor_boot.img)" >&2
		exit 1
	fi
	if [ "${HYBRID_DTB}" -eq 1 ]; then
		python3 "${REPO_ROOT}/tools/gt2pro_hybrid_dtb.py" \
			--stock-dtb "${STOCK_DTB}" \
			--bootargs "${CMDLINE}" \
			--out-dtb "${DIST_DIR}/${DTB_BASENAME}" \
			--out-dts "${DIST_DIR}/sm8450-realme-gt2pro-hybrid.dts"
	else
		cp "${DTB_IMG}" "${DIST_DIR}/${DTB_BASENAME}"
	fi
elif [ "${HYBRID_DTB}" -eq 1 ]; then
	if ! INPLACE_SOURCE="$(resolve_base_vendor_boot)"; then
		echo "ERROR: --hybrid-dtb requires STOCK_VENDOR_BOOT (${STOCK_VENDOR_BOOT}), STOCK_DTB + BASE_VENDOR_BOOT, or a readable 4-DTB /boot/vendor_boot.img" >&2
		exit 1
	fi
	echo "NOTE: STOCK_VENDOR_BOOT not found at ${STOCK_VENDOR_BOOT}; reusing verified 4-DTB hybrid DTB#0 and vendor_ramdisk from ${INPLACE_SOURCE} (gt2pro_hybrid_dtb.py not re-run)." >&2
	extract_dtb0_from_4dtb_vendor_boot "${INPLACE_SOURCE}" "${DIST_DIR}/${DTB_BASENAME}" "${CMDLINE}"
else
	cp "${DTB_IMG}" "${DIST_DIR}/${DTB_BASENAME}"
fi

if [ -n "${ROOTFS_IMG}" ]; then
	[ -f "${ROOTFS_IMG}" ] || { echo "ERROR: --rootfs-img not found: ${ROOTFS_IMG}" >&2; exit 1; }
	if [ "${SKIP_KERNEL}" -eq 1 ] && [ -r "${OUT_DIR}/include/config/kernel.release" ]; then
		krel="$(cat "${OUT_DIR}/include/config/kernel.release")"
	else
		krel="$(make -s -C "${REPO_ROOT}" O="${OUT_DIR}" ARCH=arm64 LLVM=1 kernelrelease)"
	fi
	rootfs_mnt="${TMP_DIR}/rootfs_mnt"
	mkdir -p "${rootfs_mnt}"
	sudo mount -o loop "${ROOTFS_IMG}" "${rootfs_mnt}"
	trap 'sudo umount "${rootfs_mnt}" 2>/dev/null || true; rm -rf "${TMP_DIR}"' EXIT
	for old_mod in "${rootfs_mnt}/lib/modules/"*; do
		[ -d "${old_mod}" ] || continue
		if [ "$(basename "${old_mod}")" != "${krel}" ]; then
			sudo rm -rf "${old_mod}"
		fi
	done
	sudo make -j"${JOBS}" -C "${REPO_ROOT}" O="${OUT_DIR}" ARCH=arm64 LLVM=1 \
		INSTALL_MOD_PATH="${rootfs_mnt}" INSTALL_MOD_STRIP=1 modules_install
	sudo depmod -a -b "${rootfs_mnt}" "${krel}"
	sudo chmod -R a+rX "${rootfs_mnt}/lib/modules/${krel}"
	sync
	sudo umount "${rootfs_mnt}"
	trap 'rm -rf "${TMP_DIR}"' EXIT
	echo "Installed kernel modules for ${krel} into ${ROOTFS_IMG}"
fi

if [ "${MINIMAL_INITRAMFS}" -eq 1 ] && [ -z "${INITRAMFS}" ]; then
	prepare_minimal_initramfs "${DIST_DIR}/initramfs.cpio.lz4"
else
	prepare_initramfs "${DIST_DIR}/initramfs.cpio.lz4"
fi
prepare_vendor_ramdisk "${DIST_DIR}/vendor_ramdisk.cpio.lz4"

case "${KERNEL_IMAGE}" in
	Image|Image.gz) ;;
	*)
		echo "ERROR: --kernel must be 'Image' or 'Image.gz' (got '${KERNEL_IMAGE}')" >&2
		exit 1
		;;
esac

mkbootimg \
	--header_version "${BOOT_HEADER_VERSION}" \
	--kernel "${DIST_DIR}/${KERNEL_IMAGE}" \
	--ramdisk "${DIST_DIR}/initramfs.cpio.lz4" \
	--cmdline "${CMDLINE}" \
	--output "${DIST_DIR}/boot.img"

INPLACE_VBOOT=0
if [ -n "${INPLACE_SOURCE}" ]; then
	python3 "${REPO_ROOT}/tools/mkvendorboot_dtb_inplace.py" \
		--stock "${INPLACE_SOURCE}" \
		--dtb "${DIST_DIR}/${DTB_BASENAME}" \
		--out "${DIST_DIR}/vendor_boot.img" \
		--report "${DIST_DIR}/vendor_boot.abgleich.txt"
	INPLACE_VBOOT=1
elif [ "${ALLOW_STUB_VENDOR_BOOT}" -eq 1 ]; then
	echo "WARNING: building unbootable single-DTB stub vendor_boot.img (--allow-stub-vendor-boot)" >&2
	mkbootimg \
		--header_version "${BOOT_HEADER_VERSION}" \
		--pagesize "${BOOT_PAGE_SIZE}" \
		--base "${BOOT_BASE}" \
		--kernel_offset "${BOOT_KERNEL_OFFSET}" \
		--ramdisk_offset "${BOOT_RAMDISK_OFFSET}" \
		--tags_offset "${BOOT_TAGS_OFFSET}" \
		--dtb_offset "${BOOT_DTB_OFFSET}" \
		--dtb "${DIST_DIR}/${DTB_BASENAME}" \
		--vendor_cmdline "${VENDOR_CMDLINE}" \
		--vendor_ramdisk "${DIST_DIR}/vendor_ramdisk.cpio.lz4" \
		--vendor_boot "${DIST_DIR}/vendor_boot.img"
else
	echo "ERROR: STOCK_VENDOR_BOOT (${STOCK_VENDOR_BOOT}) not found; refusing to silently build an unbootable single-DTB vendor_boot.img (pass --hybrid-dtb with /boot/vendor_boot.img, supply --stock-vendor-boot, or pass --allow-stub-vendor-boot for non-device CI builds)." >&2
	exit 1
fi

verify_images "${DIST_DIR}/boot.img" "${DIST_DIR}/vendor_boot.img" \
	"${DIST_DIR}/${KERNEL_IMAGE}" "${DIST_DIR}/${DTB_BASENAME}" "${INPLACE_VBOOT}"

MANIFEST_FILES=(
	Image
	Image.gz
	"${DTB_BASENAME}"
	initramfs.cpio.lz4
	vendor_ramdisk.cpio.lz4
	boot.img
	vendor_boot.img
)

if [ -z "${INITRAMFS}" ] && [ "${MINIMAL_INITRAMFS}" -eq 0 ]; then
	prepare_minimal_initramfs "${DIST_DIR}/initramfs-minimal.cpio.lz4"
	mkbootimg \
		--header_version "${BOOT_HEADER_VERSION}" \
		--kernel "${DIST_DIR}/${KERNEL_IMAGE}" \
		--ramdisk "${DIST_DIR}/initramfs-minimal.cpio.lz4" \
		--cmdline "${CMDLINE}" \
		--output "${DIST_DIR}/boot-minimal.img"

	v_min="${TMP_DIR}/verify_boot_minimal"
	mkdir -p "${v_min}"
	unpack_bootimg --boot_img "${DIST_DIR}/boot-minimal.img" --out "${v_min}" > "${v_min}/info.txt"
	cmp -s "${DIST_DIR}/${KERNEL_IMAGE}" "${v_min}/kernel" || {
		echo "ERROR: unpacked boot-minimal.img kernel mismatch" >&2; exit 1;
	}
	lz4 -dc "${v_min}/ramdisk" | cpio -t --quiet > "${v_min}/ramdisk.list"
	for req in init bin/busybox bin/sh bin/mount bin/sleep; do
		grep -qx "${req}" "${v_min}/ramdisk.list" || {
			echo "ERROR: unpacked boot-minimal.img ramdisk missing ${req}" >&2; exit 1;
		}
	done
	MANIFEST_FILES+=(initramfs-minimal.cpio.lz4 boot-minimal.img)

	mkbootimg \
		--header_version "${BOOT_HEADER_VERSION}" \
		--kernel "${DIST_DIR}/${KERNEL_IMAGE}" \
		--ramdisk "${DIST_DIR}/initramfs.cpio.lz4" \
		--cmdline "${CMDLINE}" \
		--output "${DIST_DIR}/boot-e1.img"

	v_e1="${TMP_DIR}/verify_boot_e1"
	mkdir -p "${v_e1}"
	unpack_bootimg --boot_img "${DIST_DIR}/boot-e1.img" --out "${v_e1}" > "${v_e1}/info.txt"
	cmp -s "${DIST_DIR}/${KERNEL_IMAGE}" "${v_e1}/kernel" || {
		echo "ERROR: unpacked boot-e1.img kernel mismatch" >&2; exit 1;
	}
	cmp -s "${DIST_DIR}/initramfs.cpio.lz4" "${v_e1}/ramdisk" || {
		echo "ERROR: unpacked boot-e1.img ramdisk mismatch" >&2; exit 1;
	}
	python3 - "${DIST_DIR}/boot-e1.img" <<'PYEOF'
import struct, sys
with open(sys.argv[1], "rb") as f:
    hdr = f.read(44)
magic = hdr[:8]
k_sz, r_sz, os_ver, hdr_sz, _r0, _r1, _r2, _r3, hdr_ver = struct.unpack("<9I", hdr[8:44])
assert magic == b"ANDROID!", f"bad magic: {magic!r}"
assert os_ver == 0, f"expected os_version=0, got {os_ver}"
assert hdr_sz == 1584, f"expected header_size=1584, got {hdr_sz}"
assert hdr_ver == 4, f"expected header_version=4, got {hdr_ver}"
PYEOF
	MANIFEST_FILES+=(boot-e1.img)
fi

if [ -f "${STOCK_VENDOR_BOOT}" ]; then
	python3 "${REPO_ROOT}/tools/mkvendorboot_dtb_swap.py" \
		--stock "${STOCK_VENDOR_BOOT}" \
		--dtb "${DIST_DIR}/${DTB_BASENAME}" \
		--dtb-addr "${BOOT_DTB_OFFSET}" \
		--output "${DIST_DIR}/vendor_boot-e2.img" \
		--report "${DIST_DIR}/vendor_boot-e2.abgleich.txt"
	MANIFEST_FILES+=(vendor_boot-e2.img)
else
	echo "NOTE: stock vendor_boot not found at ${STOCK_VENDOR_BOOT}; skipping vendor_boot-e2.img" >&2
fi

(
	cd "${DIST_DIR}"
	sha256sum "${MANIFEST_FILES[@]}" > SHA256SUMS
	sha256sum -c SHA256SUMS >/dev/null
)

echo "Build and Boot Image v4 verification succeeded."
echo "Artifacts in: ${DIST_DIR}"
cat "${DIST_DIR}/SHA256SUMS"
echo ""
echo "Owner flash commands (bootloader untouched; NEVER run by agent):"
echo "  fastboot flash boot ${DIST_DIR}/boot.img"
echo "  fastboot flash vendor_boot ${DIST_DIR}/vendor_boot.img"
echo "  fastboot reboot"
echo ""
echo "Recovery path (extract stock boot/vendor_boot from ~/mb009-build/cn/payload.bin):"
echo "  payload_dumper --partitions boot,vendor_boot --out /tmp/stock-boot ~/mb009-build/cn/payload.bin"
echo "  fastboot flash boot /tmp/stock-boot/boot.img"
echo "  fastboot flash vendor_boot /tmp/stock-boot/vendor_boot.img"
echo "  fastboot reboot"

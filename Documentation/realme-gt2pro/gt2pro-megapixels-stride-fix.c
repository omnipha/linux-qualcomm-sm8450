/* SPDX-License-Identifier: BSD-3-Clause */
/*
 * Runtime LD_PRELOAD stride/DNG-scanline fix for megapixels 2.1.0-1 +
 * libmegapixels1 0.2.3-1+b1 + libdng1 0.2.2-1 on realme GT 2 Pro (SM8450, #107):
 *
 * 1. qcom-camss RDI DMA aligns bytesperline to 16 bytes (vfe_bpl_align_rdi()
 *    in drivers/media/platform/qcom/camss/camss-vfe.c), whereas
 *    libmegapixels1 (src/mode.c:327-338) hardcodes 8-byte alignment in
 *    libmegapixels_mode_width_to_padding(). For imx615 3280x2464 RGGB10P
 *    (4100 B active row), CAMSS sets bytesperline=4112 (sizeimage=10131968),
 *    while libmegapixels computes 4100 + 4 = 4104 (10112256), triggering
 *    megapixels src/camera.c:400 assert(bytesused == ...). Aligning non-8-bpp
 *    row bytes to 16 bytes matches CAMSS across all modes (4096->5120,
 *    4080->5104, 3280->4112, 6560->8208, 1920->2400) without touching Debian
 *    binaries.
 *
 * 2. libdng1 0.2.2-1 (src/libdng.c:416-419, 537-540) calls libdng_repack()
 *    to pack padded 10/12-bit rows into unpadded raw_frame (length =
 *    packed_row_bytes * height), then passes raw_frame + (row * dng->stride)
 *    to TIFFWriteScanline(). Whenever dng->stride > packed_row_bytes (e.g.
 *    imx615 3280x2464: 4112 vs 4100; s5kjn1 4080x3072: 5104 vs 5100), each
 *    scanline shifts and reads past raw_frame. Rewriting the scanline pointer
 *    back to the unpadded repacked row offset keeps both DNG and JPEG clean.
 */

#define _GNU_SOURCE
#include <dlfcn.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>

typedef uint32_t (*bpp_fn)(int format);
typedef uint32_t (*w2b_fn)(int index, uint32_t width);
typedef uint32_t (*w2p_fn)(int index, uint32_t width);
typedef void (*libdng_repack_fn)(const uint8_t *src_buf, uint8_t *dst_buf,
				 uint32_t width, uint32_t height,
				 int bitdepth, unsigned int stride);
typedef int (*tiff_write_scanline_fn)(void *tif, void *buf, uint32_t row,
				      uint16_t sample);

struct repack_ctx {
	const uint8_t *dst_buf;
	size_t src_stride;
	size_t dst_stride;
	uint32_t height;
};

static __thread struct repack_ctx tls_repack;

static int is_megapixels(void)
{
	static int cached = -1;
	char exe[512];
	const char *base;
	ssize_t n;

	if (cached >= 0)
		return cached;

	n = readlink("/proc/self/exe", exe, sizeof(exe) - 1);
	if (n <= 0) {
		cached = 0;
		return cached;
	}
	exe[n] = '\0';
	base = strrchr(exe, '/');
	base = base ? (base + 1) : exe;
	cached = (strcmp(base, "megapixels") == 0) ? 1 : 0;
	return cached;
}

uint32_t libmegapixels_mode_width_to_padding(int index, uint32_t width)
{
	static bpp_fn p_bpp;
	static w2b_fn p_w2b;
	static w2p_fn real_w2p;

	if (!p_bpp)
		p_bpp = (bpp_fn)dlsym(RTLD_NEXT, "libmegapixels_format_bits_per_pixel");
	if (!p_w2b)
		p_w2b = (w2b_fn)dlsym(RTLD_NEXT, "libmegapixels_mode_width_to_bytes");
	if (!real_w2p)
		real_w2p = (w2p_fn)dlsym(RTLD_NEXT, "libmegapixels_mode_width_to_padding");

	if (!is_megapixels() || !p_bpp || !p_w2b)
		return real_w2p ? real_w2p(index, width) : 0;

	if (p_bpp(index) == 8)
		return 0;

	uint64_t bytes = p_w2b(index, width);
	uint64_t rem = bytes % 16;
	return rem ? (uint32_t)(16 - rem) : 0;
}

void libdng_repack(const uint8_t *src_buf, uint8_t *dst_buf, uint32_t width,
		   uint32_t height, int bitdepth, unsigned int stride)
{
	static libdng_repack_fn real_repack;

	if (!real_repack)
		real_repack = (libdng_repack_fn)dlsym(RTLD_NEXT, "libdng_repack");
	if (!real_repack)
		return;

	real_repack(src_buf, dst_buf, width, height, bitdepth, stride);

	if (is_megapixels() && bitdepth > 0 && stride > 0) {
		size_t packed_stride = ((size_t)width * (size_t)bitdepth + 7) / 8;
		if ((size_t)stride > packed_stride) {
			tls_repack.dst_buf = dst_buf;
			tls_repack.src_stride = (size_t)stride;
			tls_repack.dst_stride = packed_stride;
			tls_repack.height = height;
			return;
		}
	}
	tls_repack.dst_buf = NULL;
}

int TIFFWriteScanline(void *tif, void *buf, uint32_t row, uint16_t sample)
{
	static tiff_write_scanline_fn real_write_scanline;

	if (!real_write_scanline)
		real_write_scanline = (tiff_write_scanline_fn)dlsym(RTLD_NEXT, "TIFFWriteScanline");
	if (!real_write_scanline)
		return -1;

	if (is_megapixels() && tls_repack.dst_buf && row < tls_repack.height) {
		const uint8_t *expected =
			tls_repack.dst_buf + (size_t)row * tls_repack.src_stride;
		if ((const uint8_t *)buf == expected) {
			buf = (void *)(tls_repack.dst_buf +
				       (size_t)row * tls_repack.dst_stride);
			if (row + 1 == tls_repack.height)
				tls_repack.dst_buf = NULL;
		}
	}

	return real_write_scanline(tif, buf, row, sample);
}

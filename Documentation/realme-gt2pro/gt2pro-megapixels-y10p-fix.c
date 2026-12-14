/* SPDX-License-Identifier: BSD-3-Clause */
/*
 * Runtime LD_PRELOAD Bayer Y10P support for megapixels 2.1.0-1 +
 * libmegapixels1 0.2.3-1+b1 + libdng1 0.2.2-1 on realme GT 2 Pro (SM8450,
 * gc02m1 10-0037 rear macro, #107):
 *
 * Without kernel/DT changes, gc02m1 10-0037 exports MEDIA_BUS_FMT_Y10_1X10
 * (V4L2_PIX_FMT_Y10P), even though the RMX3300 sensor has a physical Bayer CFA
 * outputting RGGB (R=(0,0), Gr=(0,1), Gb=(1,0), B=(1,1)) with GC02M1_FLIP=0x83:
 *
 * 1. libmegapixels1 0.2.3-1+b1 lacks V4L2_PIX_FMT_Y10P / MEDIA_BUS_FMT_Y10_1X10
 *    in its format table (mode_lut[0..24]). Expose synthetic format index 25
 *    ("Y10P", 10 bpp packed, CFA="RGGB", pattern {0, 1, 1, 2}) for config
 *    loading, mode selection, byte/padding sizing, and mode_snprintf() without
 *    out-of-bounds table reads.
 * 2. Keep V4L2_PIX_FMT_Y10P + MEDIA_BUS_FMT_Y10_1X10 when called from
 *    libmegapixels1 so CAMSS media-ctl/VIDIOC_S_FMT validation succeeds, while
 *    returning V4L2_PIX_FMT_SRGGB10P ('pRAA') when called directly from the
 *    megapixels executable so GLES2 debayer_packed.frag (CFA_RGGB), zbar, and
 *    libdng1 treat the 10-bit packed stream as Bayer RGGB.
 * 3. Map V4L2_PIX_FMT_Y10P -> V4L2_PIX_FMT_SRGGB10P in
 *    libdng_set_mode_from_pixfmt() as a fallback if Y10P is ever passed
 *    directly, so libdng1 writes PHOTOMETRIC_CFA + CFAPattern={0,1,1,2}.
 */

#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>

#define V4L2_FOURCC_DEF(a, b, c, d) \
	((uint32_t)(a) | ((uint32_t)(b) << 8) | ((uint32_t)(c) << 16) | ((uint32_t)(d) << 24))

#define PIXFMT_Y10P      V4L2_FOURCC_DEF('Y', '1', '0', 'P')
#define PIXFMT_SRGGB10P  V4L2_FOURCC_DEF('p', 'R', 'A', 'A')
#define MBUS_Y10_1X10    0x200aU

#define SYNTHETIC_Y10P_INDEX 25

struct lmp_mode_head {
	int width;
	int height;
	int rate;
	int format;
};

typedef int (*fmt_name_to_idx_fn)(const char *name);
typedef int (*v4l_to_idx_fn)(uint32_t pixfmt);
typedef char *(*v4l_to_str_fn)(uint32_t pixfmt);
typedef char *(*fmt_name_fn)(int index);
typedef uint32_t (*idx_to_u32_fn)(int index);
typedef const char *(*fmt_cfa_fn)(int index);
typedef int (*mode_is_packed_fn)(int index);
typedef uint32_t (*w2b_fn)(int index, uint32_t width);
typedef uint32_t (*w2p_fn)(int index, uint32_t width);
typedef int (*mode_snprintf_fn)(char *buf, size_t maxlen, const void *mode);

typedef int (*dng_mode_from_pixfmt_fn)(uint32_t pixfmt);
typedef int (*libdng_set_mode_from_pixfmt_fn)(void *dng, uint32_t pixfmt);

static const char y10p_rggb_pattern[4] = { 0, 1, 1, 2 };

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

static int y10p_index(void)
{
	static int cached = -1;
	fmt_name_to_idx_fn real_fn;

	if (cached >= 0)
		return cached;

	real_fn = (fmt_name_to_idx_fn)dlsym(RTLD_NEXT, "libmegapixels_format_name_to_index");
	if (real_fn) {
		int native = real_fn("Y10P");
		if (native > 0) {
			cached = native;
			return cached;
		}
	}
	cached = SYNTHETIC_Y10P_INDEX;
	return cached;
}

static int is_synthetic_y10p(int index)
{
	return is_megapixels() && index == SYNTHETIC_Y10P_INDEX && y10p_index() == SYNTHETIC_Y10P_INDEX;
}

static int caller_is_megapixels_exe(void *ret_addr)
{
	Dl_info info;
	const char *base;

	if (!ret_addr || !dladdr(ret_addr, &info) || !info.dli_fname)
		return 0;
	base = strrchr(info.dli_fname, '/');
	base = base ? (base + 1) : info.dli_fname;
	return strcmp(base, "megapixels") == 0;
}

int libmegapixels_format_name_to_index(const char *name)
{
	static fmt_name_to_idx_fn real_fn;
	int rc;

	if (!real_fn)
		real_fn = (fmt_name_to_idx_fn)dlsym(RTLD_NEXT, "libmegapixels_format_name_to_index");

	rc = real_fn ? real_fn(name) : 0;
	if (rc == 0 && is_megapixels() && name && strcasecmp(name, "Y10P") == 0)
		return SYNTHETIC_Y10P_INDEX;
	return rc;
}

int libmegapixels_v4l_pixfmt_to_index(uint32_t pixfmt)
{
	static v4l_to_idx_fn real_fn;
	int rc;

	if (!real_fn)
		real_fn = (v4l_to_idx_fn)dlsym(RTLD_NEXT, "libmegapixels_v4l_pixfmt_to_index");

	rc = real_fn ? real_fn(pixfmt) : 0;
	if (rc == 0 && is_megapixels() && pixfmt == PIXFMT_Y10P)
		return SYNTHETIC_Y10P_INDEX;
	return rc;
}

char *libmegapixels_v4l_pixfmt_to_string(uint32_t pixfmt)
{
	static v4l_to_str_fn real_fn;

	if (!real_fn)
		real_fn = (v4l_to_str_fn)dlsym(RTLD_NEXT, "libmegapixels_v4l_pixfmt_to_string");

	if (is_megapixels() && pixfmt == PIXFMT_Y10P && y10p_index() == SYNTHETIC_Y10P_INDEX)
		return "Y10P";
	return real_fn ? real_fn(pixfmt) : "unknown";
}

char *libmegapixels_format_name(int index)
{
	static fmt_name_fn real_fn;

	if (!real_fn)
		real_fn = (fmt_name_fn)dlsym(RTLD_NEXT, "libmegapixels_format_name");

	if (is_synthetic_y10p(index))
		return "Y10P";
	return real_fn ? real_fn(index) : "unknown";
}

uint32_t libmegapixels_format_to_v4l_pixfmt(int index)
{
	static idx_to_u32_fn real_fn;

	if (!real_fn)
		real_fn = (idx_to_u32_fn)dlsym(RTLD_NEXT, "libmegapixels_format_to_v4l_pixfmt");

	if (is_megapixels() && index == y10p_index()) {
		if (caller_is_megapixels_exe(__builtin_return_address(0)))
			return PIXFMT_SRGGB10P;
		if (index == SYNTHETIC_Y10P_INDEX)
			return PIXFMT_Y10P;
	}
	return real_fn ? real_fn(index) : 0;
}

uint32_t libmegapixels_format_to_media_busfmt(int index)
{
	static idx_to_u32_fn real_fn;

	if (!real_fn)
		real_fn = (idx_to_u32_fn)dlsym(RTLD_NEXT, "libmegapixels_format_to_media_busfmt");

	if (is_synthetic_y10p(index))
		return MBUS_Y10_1X10;
	return real_fn ? real_fn(index) : 0;
}

uint32_t libmegapixels_format_bits_per_pixel(int index)
{
	static idx_to_u32_fn real_fn;

	if (!real_fn)
		real_fn = (idx_to_u32_fn)dlsym(RTLD_NEXT, "libmegapixels_format_bits_per_pixel");

	if (is_synthetic_y10p(index))
		return 10;
	return real_fn ? real_fn(index) : 0;
}

const char *libmegapixels_format_cfa(int index)
{
	static fmt_cfa_fn real_fn;

	if (!real_fn)
		real_fn = (fmt_cfa_fn)dlsym(RTLD_NEXT, "libmegapixels_format_cfa");

	if (is_megapixels() && index == y10p_index())
		return "RGGB";
	return real_fn ? real_fn(index) : NULL;
}

const char *libmegapixels_format_cfa_pattern(int index)
{
	static fmt_cfa_fn real_fn;

	if (!real_fn)
		real_fn = (fmt_cfa_fn)dlsym(RTLD_NEXT, "libmegapixels_format_cfa_pattern");

	if (is_megapixels() && index == y10p_index())
		return y10p_rggb_pattern;
	return real_fn ? real_fn(index) : NULL;
}

int libmegapixels_mode_is_packed(int index)
{
	static mode_is_packed_fn real_fn;

	if (!real_fn)
		real_fn = (mode_is_packed_fn)dlsym(RTLD_NEXT, "libmegapixels_mode_is_packed");

	if (is_synthetic_y10p(index))
		return 1;
	return real_fn ? real_fn(index) : 0;
}

uint32_t libmegapixels_mode_width_to_bytes(int index, uint32_t width)
{
	static w2b_fn real_fn;

	if (!real_fn)
		real_fn = (w2b_fn)dlsym(RTLD_NEXT, "libmegapixels_mode_width_to_bytes");

	if (is_synthetic_y10p(index)) {
		uint64_t bits = (uint64_t)width * 10ULL;
		return (uint32_t)((bits + 7ULL) / 8ULL);
	}
	return real_fn ? real_fn(index, width) : 0;
}

uint32_t libmegapixels_mode_width_to_padding(int index, uint32_t width)
{
	static w2p_fn real_fn;

	if (!real_fn)
		real_fn = (w2p_fn)dlsym(RTLD_NEXT, "libmegapixels_mode_width_to_padding");

	if (is_synthetic_y10p(index)) {
		uint64_t bytes = ((uint64_t)width * 10ULL + 7ULL) / 8ULL;
		uint64_t rem = bytes % 16ULL;
		return rem ? (uint32_t)(16ULL - rem) : 0;
	}
	return real_fn ? real_fn(index, width) : 0;
}

int mode_snprintf(char *buf, size_t maxlen, const void *mode_ptr)
{
	static mode_snprintf_fn real_fn;
	const struct lmp_mode_head *m = (const struct lmp_mode_head *)mode_ptr;

	if (!real_fn)
		real_fn = (mode_snprintf_fn)dlsym(RTLD_NEXT, "mode_snprintf");

	if (m && is_synthetic_y10p(m->format))
		return snprintf(buf, maxlen, "%dx%d@%d Y10P", m->width, m->height, m->rate);
	return real_fn ? real_fn(buf, maxlen, mode_ptr) : 0;
}

int libdng_set_mode_from_pixfmt(void *dng, uint32_t pixfmt)
{
	static libdng_set_mode_from_pixfmt_fn real_fn;
	static dng_mode_from_pixfmt_fn p_mode_from_pixfmt;

	if (!real_fn)
		real_fn = (libdng_set_mode_from_pixfmt_fn)dlsym(RTLD_NEXT, "libdng_set_mode_from_pixfmt");
	if (!p_mode_from_pixfmt)
		p_mode_from_pixfmt = (dng_mode_from_pixfmt_fn)dlsym(RTLD_NEXT, "dng_mode_from_pixfmt");

	if (is_megapixels() && pixfmt == PIXFMT_Y10P) {
		if (p_mode_from_pixfmt && p_mode_from_pixfmt(PIXFMT_Y10P) > 0)
			return real_fn ? real_fn(dng, PIXFMT_Y10P) : 0;
		return real_fn ? real_fn(dng, PIXFMT_SRGGB10P) : 0;
	}

	return real_fn ? real_fn(dng, pixfmt) : 0;
}

/* SPDX-License-Identifier: BSD-3-Clause */
/*
 * Runtime LD_PRELOAD monochrome Y10P support for megapixels 2.1.0-1 +
 * libmegapixels1 0.2.3-1+b1 + libdng1 0.2.2-1 on realme GT 2 Pro (SM8450,
 * gc02m1 10-0037 rear macro, #107):
 *
 * 1. libmegapixels1 0.2.3-1+b1 lacks V4L2_PIX_FMT_Y10P / MEDIA_BUS_FMT_Y10_1X10
 *    in its format table (mode_lut[0..24]). Expose synthetic format index 25
 *    ("Y10P", 10 bpp packed, CFA=NONE) for config loading, mode selection,
 *    byte/padding sizing, and mode_snprintf() without out-of-bounds table
 *    reads.
 * 2. megapixels 2.1.0-1 (gles2_debayer_new + zbar_pipeline) only switches on
 *    Bayer 8/10/10P/12 and YUV fourccs. When called directly from the
 *    megapixels executable for Y10P, present V4L2_PIX_FMT_SRGGB10P so GLES2
 *    selects SHADER_DEBAYER_PACKED + TEXTURE_BAYER + PRECISION_HIGH (and zbar
 *    decodes 10-bit packed luminance), while splicing a monochrome FMT_Y10P
 *    branch into debayer_packed.frag via g_resources_lookup_data().
 * 3. libdng1 0.2.2-1 lacks V4L2_PIX_FMT_Y10P and hardcodes PHOTOMETRIC_CFA
 *    (32803) + CFARepeatPatternDim + CFAPattern plus IFD0 color-image tags.
 *    Map Y10P to 10-bit repacking (same MIPI RAW10 4-pixel/5-byte packing),
 *    rewrite the Raw SubIFD tags to PHOTOMETRIC_LINEARRAW (34892) without CFA
 *    tags, and omit ColorMatrix1/2, ForwardMatrix1/2, AnalogBalance, and
 *    AsShotNeutral so DNG 1.4 infers fColorPlanes == 1 for valid monochrome DNG.
 */

#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>

#define V4L2_FOURCC_DEF(a, b, c, d) \
	((uint32_t)(a) | ((uint32_t)(b) << 8) | ((uint32_t)(c) << 16) | ((uint32_t)(d) << 24))

#define PIXFMT_Y10P      V4L2_FOURCC_DEF('Y', '1', '0', 'P')
#define PIXFMT_SRGGB10P  V4L2_FOURCC_DEF('p', 'R', 'A', 'A')
#define MBUS_Y10_1X10    0x200aU

#define TIFF_TAG_PHOTOMETRIC        262U
#define DNG_TAG_CFAREPEATPATTERNDIM 33421U
#define DNG_TAG_CFAPATTERN          33422U
#define DNG_TAG_COLORMATRIX1        50721U
#define DNG_TAG_COLORMATRIX2        50722U
#define DNG_TAG_ANALOGBALANCE       50727U
#define DNG_TAG_ASSHOTNEUTRAL       50728U
#define DNG_TAG_FORWARDMATRIX1      50964U
#define DNG_TAG_FORWARDMATRIX2      50965U
#define TIFF_PHOTOMETRIC_CFA        32803U
#define TIFF_PHOTOMETRIC_LINEARRAW  34892U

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

typedef void *(*g_resources_lookup_data_fn)(const char *path, int flags, void **error);
typedef void *(*g_bytes_new_take_fn)(void *data, size_t size);
typedef const void *(*g_bytes_get_data_fn)(void *bytes, size_t *size);
typedef void (*g_bytes_unref_fn)(void *bytes);

typedef int (*dng_mode_from_pixfmt_fn)(uint32_t pixfmt);
typedef int (*libdng_set_mode_from_pixfmt_fn)(void *dng, uint32_t pixfmt);
typedef void (*libdng_free_fn)(void *dng);
typedef int (*libdng_write_with_thumb_fn)(void *dng, const char *path,
					 unsigned int w, unsigned int h,
					 const uint8_t *data, size_t len,
					 unsigned int tw, unsigned int th,
					 const uint8_t *thumb, size_t tlen);
typedef int (*tiff_set_field_fn)(void *tif, uint32_t tag, ...);
typedef int (*tiff_vset_field_fn)(void *tif, uint32_t tag, va_list ap);

static __thread void *tls_mono_dng;
static __thread int tls_writing_mono;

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
		return "NONE";
	return real_fn ? real_fn(index) : NULL;
}

const char *libmegapixels_format_cfa_pattern(int index)
{
	static fmt_cfa_fn real_fn;

	if (!real_fn)
		real_fn = (fmt_cfa_fn)dlsym(RTLD_NEXT, "libmegapixels_format_cfa_pattern");

	if (is_synthetic_y10p(index))
		return NULL;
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

void *g_resources_lookup_data(const char *path, int flags, void **error)
{
	static g_resources_lookup_data_fn real_fn;
	static g_bytes_get_data_fn p_get_data;
	static g_bytes_new_take_fn p_new_take;
	static g_bytes_unref_fn p_unref;
	void *bytes;

	if (!real_fn)
		real_fn = (g_resources_lookup_data_fn)dlsym(RTLD_NEXT, "g_resources_lookup_data");
	if (!p_get_data)
		p_get_data = (g_bytes_get_data_fn)dlsym(RTLD_NEXT, "g_bytes_get_data");
	if (!p_new_take)
		p_new_take = (g_bytes_new_take_fn)dlsym(RTLD_NEXT, "g_bytes_new_take");
	if (!p_unref)
		p_unref = (g_bytes_unref_fn)dlsym(RTLD_NEXT, "g_bytes_unref");

	bytes = real_fn ? real_fn(path, flags, error) : NULL;
	if (!bytes || !is_megapixels() || !path ||
	    strcmp(path, "/org/postmarketos/Megapixels/debayer_packed.frag") != 0 ||
	    !p_get_data || !p_new_take || !p_unref) {
		return bytes;
	}

	size_t orig_len = 0;
	const char *orig = (const char *)p_get_data(bytes, &orig_len);
	if (!orig || orig_len == 0)
		return bytes;

	char *src = (char *)malloc(orig_len + 1);
	if (!src)
		return bytes;
	memcpy(src, orig, orig_len);
	src[orig_len] = '\0';

	if (strstr(src, "FMT_Y10P")) {
		free(src);
		return bytes;
	}

	const char *cfa_anchor = "#if defined(CFA_BGGR)";
	const char *end_anchor = "gl_FragColor = vec4(gamma_color, 1);";
	char *p_cfa = strstr(src, cfa_anchor);
	char *p_end = p_cfa ? strstr(p_cfa, end_anchor) : NULL;
	if (!p_cfa || !p_end) {
		free(src);
		return bytes;
	}
	p_end += strlen(end_anchor);

	static const char mono_head[] =
		"#if defined(FMT_Y10P)\n"
		"    float lum = max(0.0, (samples.x + samples.y + samples.z + samples.w) * 0.25 - blacklevel);\n"
		"    float gamma_y = lum > 0.0 ? pow(lum, inv_gamma) : 0.0;\n"
		"    gl_FragColor = vec4(vec3(gamma_y), 1);\n"
		"#else\n";
	static const char mono_tail[] = "\n#endif\n";

	size_t head_len = (size_t)(p_cfa - src);
	size_t mid_len = (size_t)(p_end - p_cfa);
	size_t tail_len = strlen(p_end);
	size_t total = head_len + sizeof(mono_head) - 1 + mid_len + sizeof(mono_tail) - 1 + tail_len;

	char *patched = (char *)malloc(total + 1);
	if (!patched) {
		free(src);
		return bytes;
	}

	char *out = patched;
	memcpy(out, src, head_len);
	out += head_len;
	memcpy(out, mono_head, sizeof(mono_head) - 1);
	out += sizeof(mono_head) - 1;
	memcpy(out, p_cfa, mid_len);
	out += mid_len;
	memcpy(out, mono_tail, sizeof(mono_tail) - 1);
	out += sizeof(mono_tail) - 1;
	memcpy(out, p_end, tail_len);
	out += tail_len;
	*out = '\0';

	free(src);
	p_unref(bytes);
	return p_new_take(patched, total);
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
		if (p_mode_from_pixfmt && p_mode_from_pixfmt(PIXFMT_Y10P) > 0) {
			if (tls_mono_dng == dng)
				tls_mono_dng = NULL;
			return real_fn ? real_fn(dng, PIXFMT_Y10P) : 0;
		}
		if (real_fn && real_fn(dng, PIXFMT_SRGGB10P)) {
			tls_mono_dng = dng;
			return 1;
		}
		return 0;
	}

	if (tls_mono_dng == dng)
		tls_mono_dng = NULL;
	return real_fn ? real_fn(dng, pixfmt) : 0;
}

void libdng_free(void *dng)
{
	static libdng_free_fn real_fn;

	if (!real_fn)
		real_fn = (libdng_free_fn)dlsym(RTLD_NEXT, "libdng_free");

	if (tls_mono_dng == dng)
		tls_mono_dng = NULL;
	if (real_fn)
		real_fn(dng);
}

int libdng_write_with_thumbnail(void *dng, const char *path,
				unsigned int width, unsigned int height,
				const uint8_t *data, size_t length,
				unsigned int thumb_width, unsigned int thumb_height,
				const uint8_t *thumb, size_t thumb_length)
{
	static libdng_write_with_thumb_fn real_fn;
	int prev_mono;
	int rc;

	if (!real_fn)
		real_fn = (libdng_write_with_thumb_fn)dlsym(RTLD_NEXT, "libdng_write_with_thumbnail");
	if (!real_fn)
		return 0;

	prev_mono = tls_writing_mono;
	if (is_megapixels() && dng && dng == tls_mono_dng)
		tls_writing_mono = 1;

	rc = real_fn(dng, path, width, height, data, length,
		     thumb_width, thumb_height, thumb, thumb_length);
	tls_writing_mono = prev_mono;
	return rc;
}

int TIFFSetField(void *tif, uint32_t tag, ...)
{
	static tiff_set_field_fn real_set;
	static tiff_vset_field_fn real_vset;
	va_list ap;
	int rc;

	if (!real_set) {
		real_set = (tiff_set_field_fn)dlsym(RTLD_NEXT, "TIFFSetField");
		if (!real_set) {
			void *h = dlopen("libtiff.so.6", RTLD_LAZY | RTLD_NOLOAD);
			if (h)
				real_set = (tiff_set_field_fn)dlsym(h, "TIFFSetField");
		}
	}
	if (!real_vset) {
		real_vset = (tiff_vset_field_fn)dlsym(RTLD_NEXT, "TIFFVSetField");
		if (!real_vset) {
			void *h = dlopen("libtiff.so.6", RTLD_LAZY | RTLD_NOLOAD);
			if (h)
				real_vset = (tiff_vset_field_fn)dlsym(h, "TIFFVSetField");
		}
	}
	if (!real_set || !real_vset)
		return 0;

	if (is_megapixels() && tls_writing_mono) {
		switch (tag) {
		case DNG_TAG_CFAREPEATPATTERNDIM:
		case DNG_TAG_CFAPATTERN:
		case DNG_TAG_COLORMATRIX1:
		case DNG_TAG_COLORMATRIX2:
		case DNG_TAG_ANALOGBALANCE:
		case DNG_TAG_ASSHOTNEUTRAL:
		case DNG_TAG_FORWARDMATRIX1:
		case DNG_TAG_FORWARDMATRIX2:
			return 1;
		case TIFF_TAG_PHOTOMETRIC: {
			uint32_t val;
			va_start(ap, tag);
			val = va_arg(ap, uint32_t);
			va_end(ap);
			if (val == TIFF_PHOTOMETRIC_CFA)
				val = TIFF_PHOTOMETRIC_LINEARRAW;
			return real_set(tif, tag, val);
		}
		default:
			break;
		}
	}

	va_start(ap, tag);
	rc = real_vset(tif, tag, ap);
	va_end(ap);
	return rc;
}

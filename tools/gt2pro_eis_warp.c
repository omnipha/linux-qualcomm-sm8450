// SPDX-License-Identifier: GPL-2.0-only
/*
 * Fast C helpers for Route 2 user-space gyro EIS prototype (realme GT 2 Pro).
 *
 * Provides:
 *  - Shared CNTVCT_EL0 + POSIX clock_gettime() snapshots (aarch64)
 *  - Packed 10-bit Bayer RGGB (V4L2 pRAA) -> 2x2-binned RGB24 unpacking
 *  - Center-referenced affine crop/rotate/scale warp (bilinear, clamped)
 *  - Coarse-to-fine luminance SAD inter-frame translation estimator
 */

#define _GNU_SOURCE
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

struct eis_clock_snapshot {
	uint64_t cntfrq;
	uint64_t cntvct_before;
	uint64_t cntvct_after;
	int64_t mono_ns;
	int64_t mono_raw_ns;
	int64_t boottime_ns;
	int64_t realtime_ns;
};

static inline int64_t ts_to_ns(const struct timespec *ts)
{
	return (int64_t)ts->tv_sec * 1000000000LL + (int64_t)ts->tv_nsec;
}

int eis_read_clock_snapshot(struct eis_clock_snapshot *out)
{
	struct timespec ts_mono, ts_raw, ts_boot, ts_real;
	uint64_t freq = 0, c0 = 0, c1 = 0;

	if (!out)
		return -1;

#if defined(__aarch64__)
	__asm__ volatile("mrs %0, cntfrq_el0" : "=r"(freq));
	__asm__ volatile("isb; mrs %0, cntvct_el0" : "=r"(c0));
#endif
	clock_gettime(CLOCK_MONOTONIC, &ts_mono);
	clock_gettime(CLOCK_MONOTONIC_RAW, &ts_raw);
	clock_gettime(CLOCK_BOOTTIME, &ts_boot);
	clock_gettime(CLOCK_REALTIME, &ts_real);
#if defined(__aarch64__)
	__asm__ volatile("isb; mrs %0, cntvct_el0" : "=r"(c1));
#endif

	out->cntfrq = freq;
	out->cntvct_before = c0;
	out->cntvct_after = c1;
	out->mono_ns = ts_to_ns(&ts_mono);
	out->mono_raw_ns = ts_to_ns(&ts_raw);
	out->boottime_ns = ts_to_ns(&ts_boot);
	out->realtime_ns = ts_to_ns(&ts_real);
	return 0;
}

static inline uint8_t clamp_u8_int(int v)
{
	if (v < 0)
		return 0;
	if (v > 255)
		return 255;
	return (uint8_t)v;
}

/*
 * Unpack V4L2_PIX_FMT_SRGGB10P ('pRAA', 5 bytes per 4 pixels) by 2x2 binning
 * into half-resolution RGB24 (width/2 x height/2).
 *
 * Uses the 8 MSBs of each 10-bit pixel (offset 0..3 of every 5-byte group) with
 * black-level subtraction and uniform gain, which is fast and exact to 1 LSB
 * of 8-bit output.
 */
int eis_unpack_praa_to_rgb24_2x2(const uint8_t *raw,
				 int width,
				 int height,
				 int stride,
				 uint8_t *rgb_out,
				 int black_level_8b,
				 float gain)
{
	int out_w = width / 2;
	int out_h = height / 2;

	if (!raw || !rgb_out || width <= 0 || height <= 0 || (width & 3) != 0 ||
	    (height & 1) != 0 || stride < (width * 5) / 4)
		return -1;

	/* Simple sRGB-ish gamma LUT on [0..255] after black-level + gain */
	uint8_t lut[256];
	for (int i = 0; i < 256; i++) {
		float lin = ((float)(i - black_level_8b)) / (255.0f - (float)black_level_8b);
		if (lin < 0.0f)
			lin = 0.0f;
		lin *= gain;
		if (lin > 1.0f)
			lin = 1.0f;
		float gam = powf(lin, 1.0f / 2.2f);
		int q = (int)(gam * 255.0f + 0.5f);
		lut[i] = clamp_u8_int(q);
	}

	for (int oy = 0; oy < out_h; oy++) {
		const uint8_t *r0 = raw + (size_t)(oy * 2) * (size_t)stride;
		const uint8_t *r1 = r0 + stride;
		uint8_t *dst = rgb_out + (size_t)oy * (size_t)out_w * 3;

		for (int ox = 0; ox < out_w; ox += 2) {
			int grp = (ox / 2) * 5;
			/* Row 0 (RG): p0=R0, p1=G0, p2=R1, p3=G1 */
			uint8_t r_0 = r0[grp + 0];
			uint8_t g1_0 = r0[grp + 1];
			uint8_t r_1 = r0[grp + 2];
			uint8_t g1_1 = r0[grp + 3];
			/* Row 1 (GB): p0=G0, p1=B0, p2=G1, p3=B1 */
			uint8_t g2_0 = r1[grp + 0];
			uint8_t b_0 = r1[grp + 1];
			uint8_t g2_1 = r1[grp + 2];
			uint8_t b_1 = r1[grp + 3];

			dst[0] = lut[r_0];
			dst[1] = lut[(g1_0 + g2_0 + 1) >> 1];
			dst[2] = lut[b_0];

			dst[3] = lut[r_1];
			dst[4] = lut[(g1_1 + g2_1 + 1) >> 1];
			dst[5] = lut[b_1];

			dst += 6;
		}
	}

	return 0;
}

/*
 * Center-referenced 2D similarity/rigid warp from RGB24 src to RGB24 dst.
 *
 * For output pixel (ox, oy) relative to dst center:
 *   ux = (ox - dst_cx) * inv_scale
 *   uy = (oy - dst_cy) * inv_scale
 *   sx = src_cx + dx + ux * cos(theta) - uy * sin(theta)
 *   sy = src_cy + dy + ux * sin(theta) + uy * cos(theta)
 *
 * Out-of-bounds coordinates clamp cleanly to src border pixels.
 */
int eis_warp_rgb24_affine(const uint8_t *src,
			  int src_w,
			  int src_h,
			  uint8_t *dst,
			  int dst_w,
			  int dst_h,
			  double dx,
			  double dy,
			  double theta_rad,
			  double inv_scale)
{
	if (!src || !dst || src_w < 2 || src_h < 2 || dst_w < 1 || dst_h < 1)
		return -1;

	const double src_cx = 0.5 * (double)(src_w - 1);
	const double src_cy = 0.5 * (double)(src_h - 1);
	const double dst_cx = 0.5 * (double)(dst_w - 1);
	const double dst_cy = 0.5 * (double)(dst_h - 1);

	const double c = cos(theta_rad) * inv_scale;
	const double s = sin(theta_rad) * inv_scale;
	const int src_stride = src_w * 3;
	const int max_x = src_w - 1;
	const int max_y = src_h - 1;

	for (int oy = 0; oy < dst_h; oy++) {
		double uy = (double)oy - dst_cy;
		double row_x = src_cx + dx - s * uy;
		double row_y = src_cy + dy + c * uy;
		uint8_t *out = dst + (size_t)oy * (size_t)dst_w * 3;

		for (int ox = 0; ox < dst_w; ox++) {
			double ux = (double)ox - dst_cx;
			double sx = row_x + c * ux;
			double sy = row_y + s * ux;

			if (sx < 0.0)
				sx = 0.0;
			else if (sx > (double)max_x)
				sx = (double)max_x;

			if (sy < 0.0)
				sy = 0.0;
			else if (sy > (double)max_y)
				sy = (double)max_y;

			int x0 = (int)sx;
			int y0 = (int)sy;
			int x1 = (x0 < max_x) ? (x0 + 1) : max_x;
			int y1 = (y0 < max_y) ? (y0 + 1) : max_y;

			double fx = sx - (double)x0;
			double fy = sy - (double)y0;
			double w00 = (1.0 - fx) * (1.0 - fy);
			double w10 = fx * (1.0 - fy);
			double w01 = (1.0 - fx) * fy;
			double w11 = fx * fy;

			const uint8_t *p00 = src + (size_t)y0 * (size_t)src_stride + (size_t)x0 * 3;
			const uint8_t *p10 = src + (size_t)y0 * (size_t)src_stride + (size_t)x1 * 3;
			const uint8_t *p01 = src + (size_t)y1 * (size_t)src_stride + (size_t)x0 * 3;
			const uint8_t *p11 = src + (size_t)y1 * (size_t)src_stride + (size_t)x1 * 3;

			for (int ch = 0; ch < 3; ch++) {
				double val = w00 * p00[ch] + w10 * p10[ch] +
					     w01 * p01[ch] + w11 * p11[ch];
				int iv = (int)(val + 0.5);
				out[ch] = clamp_u8_int(iv);
			}
			out += 3;
		}
	}

	return 0;
}

static uint64_t roi_sad_stride2(const uint8_t *lum_a,
				const uint8_t *lum_b,
				int w,
				int x0,
				int y0,
				int x1,
				int y1,
				int dx,
				int dy,
				int *count_out)
{
	uint64_t sum = 0;
	int cnt = 0;

	for (int y = y0; y < y1; y += 2) {
		const uint8_t *ra = lum_a + (size_t)y * (size_t)w;
		const uint8_t *rb = lum_b + (size_t)(y + dy) * (size_t)w + dx;
		for (int x = x0; x < x1; x += 2) {
			int d = (int)ra[x] - (int)rb[x];
			sum += (uint64_t)(d < 0 ? -d : d);
			cnt++;
		}
	}
	if (count_out)
		*count_out = cnt;
	return sum;
}

/*
 * Estimate optical inter-frame translation (dx, dy) such that
 * curr(x + dx, y + dy) ~= prev(x, y) over a centered ROI.
 *
 * Uses a 2x downsampled luminance pyramid for fast coarse search followed by
 * a local +/-2 px fine search and parabolic subpixel refinement.
 */
int eis_estimate_interframe_shift(const uint8_t *prev_rgb,
				  const uint8_t *curr_rgb,
				  int w,
				  int h,
				  int search_r,
				  double *out_dx,
				  double *out_dy,
				  double *out_mad_zero,
				  double *out_mad_best)
{
	if (!prev_rgb || !curr_rgb || w < 64 || h < 64 || search_r < 2)
		return -1;

	size_t n_px = (size_t)w * (size_t)h;
	uint8_t *la = malloc(n_px);
	uint8_t *lb = malloc(n_px);
	if (!la || !lb) {
		free(la);
		free(lb);
		return -1;
	}

	for (size_t i = 0; i < n_px; i++) {
		const uint8_t *pa = prev_rgb + i * 3;
		const uint8_t *pb = curr_rgb + i * 3;
		la[i] = (uint8_t)((pa[0] + (pa[1] << 1) + pa[2]) >> 2);
		lb[i] = (uint8_t)((pb[0] + (pb[1] << 1) + pb[2]) >> 2);
	}

	int cw = w / 2;
	int ch = h / 2;
	uint8_t *ca = malloc((size_t)cw * (size_t)ch);
	uint8_t *cb = malloc((size_t)cw * (size_t)ch);
	if (!ca || !cb) {
		free(la);
		free(lb);
		free(ca);
		free(cb);
		return -1;
	}

	for (int y = 0; y < ch; y++) {
		const uint8_t *ra0 = la + (size_t)(y * 2) * (size_t)w;
		const uint8_t *ra1 = ra0 + w;
		const uint8_t *rb0 = lb + (size_t)(y * 2) * (size_t)w;
		const uint8_t *rb1 = rb0 + w;
		uint8_t *da = ca + (size_t)y * (size_t)cw;
		uint8_t *db = cb + (size_t)y * (size_t)cw;
		for (int x = 0; x < cw; x++) {
			int x2 = x * 2;
			da[x] = (uint8_t)((ra0[x2] + ra0[x2 + 1] + ra1[x2] + ra1[x2 + 1] + 2) >> 2);
			db[x] = (uint8_t)((rb0[x2] + rb0[x2 + 1] + rb1[x2] + rb1[x2 + 1] + 2) >> 2);
		}
	}

	int c_r = (search_r + 1) / 2;
	int cx0 = c_r + cw / 8;
	int cx1 = cw - c_r - cw / 8;
	int cy0 = c_r + ch / 8;
	int cy1 = ch - c_r - ch / 8;

	int best_cdx = 0, best_cdy = 0;
	uint64_t best_csad = UINT64_MAX;
	for (int dy = -c_r; dy <= c_r; dy++) {
		for (int dx = -c_r; dx <= c_r; dx++) {
			uint64_t s = roi_sad_stride2(ca, cb, cw, cx0, cy0, cx1, cy1, dx, dy, NULL);
			if (s < best_csad) {
				best_csad = s;
				best_cdx = dx;
				best_cdy = dy;
			}
		}
	}

	int fx0 = search_r + w / 8;
	int fx1 = w - search_r - w / 8;
	int fy0 = search_r + h / 8;
	int fy1 = h - search_r - h / 8;

	int fdx_c = best_cdx * 2;
	int fdy_c = best_cdy * 2;
	int best_dx = fdx_c;
	int best_dy = fdy_c;
	uint64_t best_sad = UINT64_MAX;
	int cnt = 1;

	for (int dy = fdy_c - 2; dy <= fdy_c + 2; dy++) {
		if (dy < -search_r || dy > search_r)
			continue;
		for (int dx = fdx_c - 2; dx <= fdx_c + 2; dx++) {
			if (dx < -search_r || dx > search_r)
				continue;
			uint64_t s = roi_sad_stride2(la, lb, w, fx0, fy0, fx1, fy1, dx, dy, &cnt);
			if (s < best_sad) {
				best_sad = s;
				best_dx = dx;
				best_dy = dy;
			}
		}
	}

	int z_cnt = 1;
	uint64_t zero_sad = roi_sad_stride2(la, lb, w, fx0, fy0, fx1, fy1, 0, 0, &z_cnt);

	double sub_dx = (double)best_dx;
	double sub_dy = (double)best_dy;
	if (best_dx > -search_r && best_dx < search_r) {
		double s_m = (double)roi_sad_stride2(la, lb, w, fx0, fy0, fx1, fy1, best_dx - 1, best_dy, NULL);
		double s_0 = (double)best_sad;
		double s_p = (double)roi_sad_stride2(la, lb, w, fx0, fy0, fx1, fy1, best_dx + 1, best_dy, NULL);
		double denom = 2.0 * (s_m - 2.0 * s_0 + s_p);
		if (denom > 1e-6) {
			double off = (s_m - s_p) / denom;
			if (off > -0.5 && off < 0.5)
				sub_dx += off;
		}
	}
	if (best_dy > -search_r && best_dy < search_r) {
		double s_m = (double)roi_sad_stride2(la, lb, w, fx0, fy0, fx1, fy1, best_dx, best_dy - 1, NULL);
		double s_0 = (double)best_sad;
		double s_p = (double)roi_sad_stride2(la, lb, w, fx0, fy0, fx1, fy1, best_dx, best_dy + 1, NULL);
		double denom = 2.0 * (s_m - 2.0 * s_0 + s_p);
		if (denom > 1e-6) {
			double off = (s_m - s_p) / denom;
			if (off > -0.5 && off < 0.5)
				sub_dy += off;
		}
	}

	if (out_dx)
		*out_dx = sub_dx;
	if (out_dy)
		*out_dy = sub_dy;
	if (out_mad_zero)
		*out_mad_zero = (double)zero_sad / (double)(z_cnt > 0 ? z_cnt : 1);
	if (out_mad_best)
		*out_mad_best = (double)best_sad / (double)(cnt > 0 ? cnt : 1);

	free(la);
	free(lb);
	free(ca);
	free(cb);
	return 0;
}

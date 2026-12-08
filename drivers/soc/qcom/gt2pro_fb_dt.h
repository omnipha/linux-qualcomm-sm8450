/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _GT2PRO_FB_DT_H
#define _GT2PRO_FB_DT_H

#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/string.h>
#include <linux/types.h>

#define GT2PRO_FB_PHYS_DEFAULT		0xb8000000ULL
#define GT2PRO_FB_WIDTH_DEFAULT		1080U
#define GT2PRO_FB_HEIGHT_DEFAULT	2412U
#define GT2PRO_FB_STRIDE_DEFAULT	(GT2PRO_FB_WIDTH_DEFAULT * 4U)
#define GT2PRO_FB_MAX_ROW_PX		2048U
#define GT2PRO_FB_MAX_HEIGHT		4096U

struct gt2pro_fb_geom {
	phys_addr_t phys;
	u32 width;
	u32 height;
	u32 stride;
	u32 row_pixels;
	size_t size;
	char format[32];
	bool from_dt;
};

static inline void __init gt2pro_fb_read_geom(struct gt2pro_fb_geom *g)
{
	struct device_node *np;
	struct resource res;
	const char *fmt = NULL;
	u32 w = 0, h = 0, s = 0;

	g->phys = GT2PRO_FB_PHYS_DEFAULT;
	g->width = GT2PRO_FB_WIDTH_DEFAULT;
	g->height = GT2PRO_FB_HEIGHT_DEFAULT;
	g->stride = GT2PRO_FB_STRIDE_DEFAULT;
	strscpy(g->format, "a8r8g8b8", sizeof(g->format));
	g->from_dt = false;

	np = of_find_node_by_path("/chosen/framebuffer@b8000000");
	if (!np)
		np = of_find_compatible_node(NULL, NULL, "simple-framebuffer");

	if (np) {
		g->from_dt = true;
		if (!of_address_to_resource(np, 0, &res) && res.start)
			g->phys = res.start;
		if (!of_property_read_u32(np, "width", &w) && w >= 64U && w <= GT2PRO_FB_MAX_ROW_PX)
			g->width = w;
		if (!of_property_read_u32(np, "height", &h) && h >= 64U && h <= GT2PRO_FB_MAX_HEIGHT)
			g->height = h;
		if (!of_property_read_u32(np, "stride", &s) && s >= 256U && (s % 4U) == 0 &&
		    (s / 4U) <= GT2PRO_FB_MAX_ROW_PX)
			g->stride = s;
		else
			g->stride = g->width * 4U;
		if (!of_property_read_string(np, "format", &fmt) && fmt && fmt[0])
			strscpy(g->format, fmt, sizeof(g->format));
		of_node_put(np);
	}

	g->row_pixels = g->stride / 4U;
	if (g->row_pixels < g->width)
		g->row_pixels = g->width;
	g->size = (size_t)g->stride * g->height;
}

#endif /* _GT2PRO_FB_DT_H */

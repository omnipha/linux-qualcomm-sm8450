// SPDX-License-Identifier: GPL-2.0-only
/*
 * Diagnostic early-initcall framebuffer pattern writer for SM8450 / realme GT 2 Pro.
 *
 * Writes a raw a8r8g8b8 test pattern into the ABL cont_splash physical buffer
 * at 0xb8000000 (1080x2412, stride 4320) without DRM or fbcon dependencies,
 * to determine whether the DSI command-mode panel refreshes from memory.
 */

#define pr_fmt(fmt) "gt2pro_fbpattern: " fmt

#include <linux/init.h>
#include <linux/io.h>
#include <linux/kernel.h>
#include <linux/slab.h>
#include <linux/string.h>

#include "gt2pro_fb_dt.h"

#define GT2PRO_ARGB_RED		0xffff0000U
#define GT2PRO_ARGB_GREEN	0xff00ff00U
#define GT2PRO_ARGB_WHITE	0xffffffffU
#define GT2PRO_ARGB_BLACK	0xff000000U

static void fill_checker_row(u32 *row, u32 width, bool phase)
{
	u32 x;

	for (x = 0; x < width; x++)
		row[x] = (((x >> 6) & 1) ^ phase) ? GT2PRO_ARGB_WHITE : GT2PRO_ARGB_BLACK;
}

static int __init gt2pro_fbpattern_init(void)
{
	struct gt2pro_fb_geom g;
	void __iomem *fb;
	u32 *row;
	u32 y, band1, band2;

	gt2pro_fb_read_geom(&g);
	band1 = g.height / 3U;
	band2 = (g.height * 2U) / 3U;

	row = kmalloc(g.stride, GFP_KERNEL);
	if (!row)
		return -ENOMEM;

	fb = ioremap_wc(g.phys, g.size);
	if (!fb) {
		pr_err("ioremap_wc failed for 0x%llx (%zu bytes)\n",
		       (unsigned long long)g.phys, g.size);
		kfree(row);
		return -ENOMEM;
	}

	memset32(row, GT2PRO_ARGB_RED, g.row_pixels);
	for (y = 0; y < band1; y++)
		__iowrite32_copy(fb + (size_t)y * g.stride, row, g.row_pixels);

	for (y = band1; y < band2; y++) {
		if (y == band1 || (y & 63) == 0)
			fill_checker_row(row, g.row_pixels, (y >> 6) & 1);
		__iowrite32_copy(fb + (size_t)y * g.stride, row, g.row_pixels);
	}

	memset32(row, GT2PRO_ARGB_GREEN, g.row_pixels);
	for (y = band2; y < g.height; y++)
		__iowrite32_copy(fb + (size_t)y * g.stride, row, g.row_pixels);

	wmb();
	iounmap(fb);
	kfree(row);

	pr_info("wrote %zu bytes pattern at 0x%llx (%ux%u stride=%u dt=%d)\n",
		g.size, (unsigned long long)g.phys,
		g.width, g.height, g.stride, g.from_dt);
	return 0;
}
early_initcall(gt2pro_fbpattern_init);

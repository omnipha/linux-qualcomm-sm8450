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

#define GT2PRO_FB_PHYS		0xb8000000ULL
#define GT2PRO_FB_WIDTH		1080U
#define GT2PRO_FB_HEIGHT	2412U
#define GT2PRO_FB_STRIDE	(GT2PRO_FB_WIDTH * 4U)
#define GT2PRO_FB_SIZE		(GT2PRO_FB_STRIDE * GT2PRO_FB_HEIGHT)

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
	void __iomem *fb;
	u32 *row;
	u32 y;

	row = kmalloc(GT2PRO_FB_STRIDE, GFP_KERNEL);
	if (!row)
		return -ENOMEM;

	fb = ioremap_wc(GT2PRO_FB_PHYS, GT2PRO_FB_SIZE);
	if (!fb) {
		pr_err("ioremap_wc failed for 0x%llx (%u bytes)\n",
		       GT2PRO_FB_PHYS, GT2PRO_FB_SIZE);
		kfree(row);
		return -ENOMEM;
	}

	memset32(row, GT2PRO_ARGB_RED, GT2PRO_FB_WIDTH);
	for (y = 0; y < 804; y++)
		__iowrite32_copy(fb + y * GT2PRO_FB_STRIDE, row, GT2PRO_FB_WIDTH);

	for (y = 804; y < 1608; y++) {
		if (y == 804 || (y & 63) == 0)
			fill_checker_row(row, GT2PRO_FB_WIDTH, (y >> 6) & 1);
		__iowrite32_copy(fb + y * GT2PRO_FB_STRIDE, row, GT2PRO_FB_WIDTH);
	}

	memset32(row, GT2PRO_ARGB_GREEN, GT2PRO_FB_WIDTH);
	for (y = 1608; y < GT2PRO_FB_HEIGHT; y++)
		__iowrite32_copy(fb + y * GT2PRO_FB_STRIDE, row, GT2PRO_FB_WIDTH);

	wmb();
	iounmap(fb);
	kfree(row);

	pr_info("wrote %u bytes pattern at 0x%llx (%ux%u stride=%u)\n",
		GT2PRO_FB_SIZE, GT2PRO_FB_PHYS,
		GT2PRO_FB_WIDTH, GT2PRO_FB_HEIGHT, GT2PRO_FB_STRIDE);
	return 0;
}
early_initcall(gt2pro_fbpattern_init);

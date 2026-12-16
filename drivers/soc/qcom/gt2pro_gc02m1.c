// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2026 Omnipha
 *
 * Boot-time DT overlay fixup for realme GT 2 Pro (SM8450 / RE547F) so a boot_a
 * kernel image can switch /soc/cci-ml@ac16000/i2c-bus@0/camera@37 from
 * monochrome "galaxycore,gc02m1b" to Bayer "galaxycore,gc02m1" even when
 * vendor_boot_a still carries a legacy hybrid DTB.
 *
 * Runs at arch_initcall (before arch_initcall_sync of_platform_default_populate_init)
 * and becomes a no-op on non-GT-2-Pro boards, when camera@37 is already
 * "galaxycore,gc02m1", or when gt2pro_gc02m1=0 is set.
 */

#define pr_fmt(fmt) "gt2pro_gc02m1: " fmt

#include <linux/init.h>
#include <linux/kernel.h>
#include <linux/kstrtox.h>
#include <linux/of.h>
#include <linux/of_device.h>
#include <linux/string.h>

extern uint8_t __dtbo_gt2pro_gc02m1_overlay_begin[];
extern uint8_t __dtbo_gt2pro_gc02m1_overlay_end[];

static bool gt2pro_gc02m1_enabled = true;

static int __init gt2pro_gc02m1_setup(char *str)
{
	if (!str)
		return 0;

	if (kstrtobool(str, &gt2pro_gc02m1_enabled))
		pr_warn("invalid gt2pro_gc02m1 value '%s', keeping %s\n",
			str, gt2pro_gc02m1_enabled ? "enabled" : "disabled");

	return 1;
}
__setup("gt2pro_gc02m1=", gt2pro_gc02m1_setup);

static bool __init gt2pro_gc02m1_is_target_board(void)
{
	struct device_node *root __free(device_node) = NULL;
	struct device_node *oplus_np __free(device_node) = NULL;
	const char *model = NULL;

	if (of_machine_is_compatible("realme,gt2pro"))
		return true;

	if (!of_machine_is_compatible("qcom,waipio-mtp"))
		return false;

	root = of_find_node_by_path("/");
	if (!root || of_property_read_string(root, "model", &model) ||
	    !strstr(model, "ferrari"))
		return false;

	oplus_np = of_find_node_by_path("/soc/oplus_sensor");
	if (!oplus_np)
		return false;

	return true;
}

static bool __init gt2pro_gc02m1_needs_fixup(void)
{
	struct device_node *cam_np __free(device_node) = NULL;
	struct device_node *eep_np __free(device_node) = NULL;
	u32 reg = 0;
	u32 rotation = 0;
	u32 orientation = 0;

	if (!gt2pro_gc02m1_is_target_board())
		return false;

	cam_np = of_find_node_by_path("/soc/cci-ml@ac16000/i2c-bus@0/camera@37");
	if (!cam_np || !of_device_is_available(cam_np))
		return false;

	if (!of_device_is_compatible(cam_np, "galaxycore,gc02m1b") ||
	    of_device_is_compatible(cam_np, "galaxycore,gc02m1"))
		return false;

	if (of_property_read_u32(cam_np, "reg", &reg) || reg != 0x37)
		return false;

	if (of_property_read_u32(cam_np, "rotation", &rotation) ||
	    rotation != 270)
		return false;

	if (of_property_read_u32(cam_np, "orientation", &orientation) ||
	    orientation != 1)
		return false;

	eep_np = of_find_node_by_path("/soc/cci-ml@ac16000/i2c-bus@0/eeprom@52");
	if (!eep_np || !of_device_is_compatible(eep_np, "atmel,24c64") ||
	    of_property_read_u32(eep_np, "reg", &reg) || reg != 0x52)
		return false;

	return true;
}

static int __init gt2pro_gc02m1_init(void)
{
	size_t size;
	int ovcs_id = 0;
	int ret;

	if (!gt2pro_gc02m1_enabled) {
		pr_info("disabled by gt2pro_gc02m1=0\n");
		return 0;
	}

	if (!gt2pro_gc02m1_needs_fixup())
		return 0;

	size = __dtbo_gt2pro_gc02m1_overlay_end -
	       __dtbo_gt2pro_gc02m1_overlay_begin;
	if (!size) {
		pr_warn("embedded GC02M1 overlay is empty\n");
		return 0;
	}

	ret = of_overlay_fdt_apply(__dtbo_gt2pro_gc02m1_overlay_begin, size,
				   &ovcs_id, NULL);
	if (ret) {
		pr_warn("failed to apply GC02M1 overlay: %d\n", ret);
		return 0;
	}

	pr_info("bound macro camera@37 to galaxycore,gc02m1 (ovcs=%d)\n",
		ovcs_id);
	return 0;
}
arch_initcall(gt2pro_gc02m1_init);

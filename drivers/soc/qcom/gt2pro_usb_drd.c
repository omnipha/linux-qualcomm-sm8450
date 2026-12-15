// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2026 Omnipha
 *
 * Boot-time DT overlay fixup for realme GT 2 Pro (SM8450 / RE547F) so a boot_a
 * kernel image can enable DWC3 OTG role switching and link PMIC-GLINK UCSI to
 * usb-ml@a600000 even when vendor_boot_a still carries the initial
 * dr_mode = "peripheral" hybrid DTB.
 *
 * Runs at arch_initcall (before arch_initcall_sync of_platform_default_populate_init)
 * and becomes a no-op if the DTB is already wired or gt2pro_usb_drd=0 is set.
 */

#define pr_fmt(fmt) "gt2pro_usb_drd: " fmt

#include <linux/init.h>
#include <linux/kernel.h>
#include <linux/kstrtox.h>
#include <linux/of.h>
#include <linux/of_device.h>
#include <linux/string.h>

extern uint8_t __dtbo_gt2pro_usb_drd_overlay_begin[];
extern uint8_t __dtbo_gt2pro_usb_drd_overlay_end[];

static bool gt2pro_usb_drd_enabled = true;

static int __init gt2pro_usb_drd_setup(char *str)
{
	if (!str)
		return 0;

	if (kstrtobool(str, &gt2pro_usb_drd_enabled))
		pr_warn("invalid gt2pro_usb_drd value '%s', keeping %s\n",
			str, gt2pro_usb_drd_enabled ? "enabled" : "disabled");

	return 1;
}
__setup("gt2pro_usb_drd=", gt2pro_usb_drd_setup);

static bool gt2pro_usb_drd_needs_fixup(void)
{
	struct device_node *usb_np __free(device_node) = NULL;
	struct device_node *conn_np __free(device_node) = NULL;
	struct device_node *usb_ports __free(device_node) = NULL;
	struct device_node *conn_ports __free(device_node) = NULL;
	const char *dr_mode = NULL;
	const char *data_role = NULL;
	const char *power_role = NULL;

	if (!of_machine_is_compatible("qcom,waipio-mtp") &&
	    !of_machine_is_compatible("realme,gt2pro"))
		return false;

	usb_np = of_find_node_by_path("/soc/usb-ml@a600000");
	if (!usb_np || !of_device_is_available(usb_np) ||
	    !of_device_is_compatible(usb_np, "qcom,sm8450-dwc3"))
		return false;

	if (of_property_read_string(usb_np, "dr_mode", &dr_mode) ||
	    strcmp(dr_mode, "peripheral") != 0)
		return false;

	if (of_property_present(usb_np, "usb-role-switch"))
		return false;

	usb_ports = of_get_child_by_name(usb_np, "ports");
	if (usb_ports)
		return false;

	conn_np = of_find_node_by_path("/soc/qcom,pmic_glink/connector@0");
	if (!conn_np || !of_device_is_compatible(conn_np, "usb-c-connector"))
		return false;

	if (of_property_read_string(conn_np, "data-role", &data_role) ||
	    strcmp(data_role, "dual") != 0)
		return false;

	if (of_property_read_string(conn_np, "power-role", &power_role) ||
	    strcmp(power_role, "dual") != 0)
		return false;

	conn_ports = of_get_child_by_name(conn_np, "ports");
	if (conn_ports)
		return false;

	return true;
}

static int __init gt2pro_usb_drd_init(void)
{
	size_t size;
	int ovcs_id = 0;
	int ret;

	if (!gt2pro_usb_drd_enabled) {
		pr_info("disabled by gt2pro_usb_drd=0\n");
		return 0;
	}

	if (!gt2pro_usb_drd_needs_fixup())
		return 0;

	size = __dtbo_gt2pro_usb_drd_overlay_end - __dtbo_gt2pro_usb_drd_overlay_begin;
	if (!size) {
		pr_warn("embedded USB DRD overlay is empty\n");
		return 0;
	}

	ret = of_overlay_fdt_apply(__dtbo_gt2pro_usb_drd_overlay_begin, size,
				   &ovcs_id, NULL);
	if (ret) {
		pr_warn("failed to apply USB DRD overlay: %d\n", ret);
		return 0;
	}

	pr_info("enabled DWC3 OTG role switch and PMIC-GLINK connector graph (ovcs=%d)\n",
		ovcs_id);
	return 0;
}
arch_initcall(gt2pro_usb_drd_init);

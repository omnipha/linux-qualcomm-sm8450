// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2026 Omnipha
 *
 * Boot-time DT overlay fixup for realme GT 2 Pro (SM8450 / RE547F) so a boot_a
 * kernel image can migrate /soc/interconnect@1700000 (aggre2_noc) and add
 * /soc/ipa@3f40000 even when vendor_boot_a still carries a pre-IPA hybrid DTB.
 *
 * Runs at arch_initcall (before arch_initcall_sync of_platform_default_populate_init)
 * and becomes a no-op if /soc/ipa@3f40000 is already present or gt2pro_ipa=0 is set.
 */

#define pr_fmt(fmt) "gt2pro_ipa: " fmt

#include <linux/array_size.h>
#include <linux/init.h>
#include <linux/kernel.h>
#include <linux/kstrtox.h>
#include <linux/of.h>
#include <linux/of_device.h>
#include <linux/string.h>

extern uint8_t __dtbo_gt2pro_ipa_overlay_begin[];
extern uint8_t __dtbo_gt2pro_ipa_overlay_end[];

static bool gt2pro_ipa_enabled = true;

static int __init gt2pro_ipa_setup(char *str)
{
	if (!str)
		return 0;

	if (kstrtobool(str, &gt2pro_ipa_enabled))
		pr_warn("invalid gt2pro_ipa value '%s', keeping %s\n",
			str, gt2pro_ipa_enabled ? "enabled" : "disabled");

	return 1;
}
__setup("gt2pro_ipa=", gt2pro_ipa_setup);

static const char * const gt2pro_ipa_required_symbols[] __initconst = {
	"intc",
	"apps_smmu",
	"clock_gcc",
	"clock_rpmh",
	"aggre2_noc",
	"mc_virt",
	"gem_noc",
	"config_noc",
	"aoss_qmp",
	"smp2p_ipa_1_in",
	"smp2p_ipa_1_out",
	"ipa_fw_mem",
};

static bool __init gt2pro_ipa_has_symbols(void)
{
	struct device_node *symbols __free(device_node) = NULL;
	size_t i;

	symbols = of_find_node_by_path("/__symbols__");
	if (!symbols)
		return false;

	for (i = 0; i < ARRAY_SIZE(gt2pro_ipa_required_symbols); i++) {
		if (!of_property_present(symbols, gt2pro_ipa_required_symbols[i]))
			return false;
	}

	return true;
}

static bool __init gt2pro_ipa_needs_fixup(void)
{
	struct device_node *ipa_np __free(device_node) = NULL;
	struct device_node *legacy_ipa_np __free(device_node) = NULL;
	struct device_node *noc_np __free(device_node) = NULL;

	if (!of_machine_is_compatible("qcom,waipio-mtp") &&
	    !of_machine_is_compatible("realme,gt2pro"))
		return false;

	ipa_np = of_find_node_by_path("/soc/ipa@3f40000");
	if (ipa_np)
		return false;

	legacy_ipa_np = of_find_node_by_path("/soc/qcom,ipa@3e00000");
	if (!legacy_ipa_np || of_device_is_available(legacy_ipa_np))
		return false;

	noc_np = of_find_node_by_path("/soc/interconnect@1700000");
	if (!noc_np || of_device_is_available(noc_np) ||
	    !of_device_is_compatible(noc_np, "qcom,waipio-aggre2_noc"))
		return false;

	return gt2pro_ipa_has_symbols();
}

static int __init gt2pro_ipa_init(void)
{
	size_t size;
	int ovcs_id = 0;
	int ret;

	if (!gt2pro_ipa_enabled) {
		pr_info("disabled by gt2pro_ipa=0\n");
		return 0;
	}

	if (!gt2pro_ipa_needs_fixup())
		return 0;

	size = __dtbo_gt2pro_ipa_overlay_end - __dtbo_gt2pro_ipa_overlay_begin;
	if (!size) {
		pr_warn("embedded IPA overlay is empty\n");
		return 0;
	}

	ret = of_overlay_fdt_apply(__dtbo_gt2pro_ipa_overlay_begin, size,
				   &ovcs_id, NULL);
	if (ret) {
		pr_warn("failed to apply IPA overlay: %d\n", ret);
		return 0;
	}

	pr_info("enabled aggre2_noc and IPA v5.1 DT overlay (ovcs=%d)\n",
		ovcs_id);
	return 0;
}
arch_initcall(gt2pro_ipa_init);

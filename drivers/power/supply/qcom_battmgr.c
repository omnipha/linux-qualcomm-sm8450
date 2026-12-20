// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2019-2020, The Linux Foundation. All rights reserved.
 * Copyright (c) 2022, Linaro Ltd
 * Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
 */
#include <linux/auxiliary_bus.h>
#include <linux/delay.h>
#include <linux/devm-helpers.h>
#include <linux/iio/consumer.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/notifier.h>
#include <linux/nvmem-consumer.h>
#include <linux/of.h>
#include <linux/of_device.h>
#include <linux/power_supply.h>
#include <linux/property.h>
#include <linux/soc/qcom/pdr.h>
#include <linux/soc/qcom/pmic_glink.h>
#include <linux/spinlock.h>
#include <linux/string.h>
#include <linux/thermal.h>
#include <linux/math.h>
#include <linux/units.h>

#define BATTMGR_CHEMISTRY_LEN	4
#define BATTMGR_STRING_LEN	128
#define BATTMGR_VBAT_PRESENT_MIN_UV	2000000
#define BATTMGR_VBAT_FULL_EST_UV	4350000
#define BATTMGR_USBIN_ONLINE_MIN_UV	3500000
#define BATTMGR_FALLBACK_LOG_DELAY	(10 * HZ)

enum qcom_battmgr_variant {
	QCOM_BATTMGR_SC8280XP,
	QCOM_BATTMGR_SM8350,
	QCOM_BATTMGR_SM8550,
	QCOM_BATTMGR_X1E80100,
};

#define BATTMGR_BAT_STATUS		0x1

#define BATTMGR_REQUEST_NOTIFICATION	0x4

#define BATTMGR_NOTIFICATION		0x7
#define NOTIF_BAT_PROPERTY		0x30
#define NOTIF_USB_PROPERTY		0x32
#define NOTIF_WLS_PROPERTY		0x34
/*
 * Emitted by Oplus/realme SM8450 ADSP
 * (battmngr_plat_scpqchg2s_extfg_r1_enable_usb_otg and
 * PmicTccPlatform_Schg_PDPhy_R1_CCStChgIrq_Cb) on USB OTG enable/disable
 * and Type-C CC-state change IRQs.
 */
#define NOTIF_OPLUS_USB_OTG_ENABLE	0x50
#define NOTIF_OPLUS_USB_OTG_DISABLE	0x51
#define NOTIF_OPLUS_CC_STATE		0x55
#define NOTIF_BAT_STATUS		0x80
#define NOTIF_BAT_INFO			0x81
#define NOTIF_BAT_CHARGING_STATE	0x83

#define BATTMGR_BAT_INFO		0x9

#define BATTMGR_BAT_DISCHARGE_TIME	0xc

#define BATTMGR_BAT_CHARGE_TIME		0xd

#define BATTMGR_BAT_PROPERTY_GET	0x30
#define BATTMGR_BAT_PROPERTY_SET	0x31
#define BATT_STATUS			0
#define BATT_HEALTH			1
#define BATT_PRESENT			2
#define BATT_CHG_TYPE			3
#define BATT_CAPACITY			4
#define BATT_SOH			5
#define BATT_VOLT_OCV			6
#define BATT_VOLT_NOW			7
#define BATT_VOLT_MAX			8
#define BATT_CURR_NOW			9
#define BATT_CHG_CTRL_LIM		10
#define BATT_CHG_CTRL_LIM_MAX		11
#define BATT_TEMP			12
#define BATT_TECHNOLOGY			13
#define BATT_CHG_COUNTER		14
#define BATT_CYCLE_COUNT		15
#define BATT_CHG_FULL_DESIGN		16
#define BATT_CHG_FULL			17
#define BATT_MODEL_NAME			18
#define BATT_TTF_AVG			19
#define BATT_TTE_AVG			20
#define BATT_RESISTANCE			21
#define BATT_POWER_NOW			22
#define BATT_POWER_AVG			23
#define BATT_CHG_CTRL_EN		24
#define BATT_CHG_CTRL_START_THR		25
#define BATT_CHG_CTRL_END_THR		26
#define BATT_OPLUS_SET_PDO		25
#define BATT_OPLUS_PDO_9V_MV		9000
#define BATT_OPLUS_FCC			33
#define BATT_OPLUS_DEFAULT_FCC_MA	1000
#define BATT_OPLUS_PD_FCC_MA		2000
#define BATT_OPLUS_PD_WARM_FCC_MA	700
#define BATT_OPLUS_PD_ICL_UA		2000000
#define BATT_OPLUS_AICL_9V_UV		7600000
#define BATT_OPLUS_COOL_TEMP_TENTHS_C	50
#define BATT_OPLUS_WARM_TEMP_TENTHS_C	450
#define BATT_OPLUS_PD_CURR_MIN_UA	500000
#define BATT_OPLUS_PD_SETTLE_DELAY	msecs_to_jiffies(1000)
#define BATT_OPLUS_PD_SETTLE_RETRIES	30
#define BATT_OPLUS_PD_FAIL_BACKOFF	msecs_to_jiffies(10000)
#define BATT_OPLUS_PD_MAX_ATTEMPTS	3

#define BATTMGR_USB_PROPERTY_GET	0x32
#define BATTMGR_USB_PROPERTY_SET	0x33
#define USB_ONLINE			0
#define USB_VOLT_NOW			1
#define USB_VOLT_MAX			2
#define USB_CURR_NOW			3
#define USB_CURR_MAX			4
#define USB_INPUT_CURR_LIMIT		5
#define USB_TYPE			6
#define USB_ADAP_TYPE			7
#define USB_MOISTURE_DET_EN		8
#define USB_MOISTURE_DET_STS		9
#define USB_OPLUS_AP_OTG_ENABLE		14
#define USB_OPLUS_OTG_SWITCH		15
#define USB_OPLUS_OTG_VBUS_ENABLE	21

#define BATTMGR_WLS_PROPERTY_GET	0x34
#define BATTMGR_WLS_PROPERTY_SET	0x35
#define WLS_ONLINE			0
#define WLS_VOLT_NOW			1
#define WLS_VOLT_MAX			2
#define WLS_CURR_NOW			3
#define WLS_CURR_MAX			4
#define WLS_TYPE			5
#define WLS_BOOST_EN			6

#define BATTMGR_CHG_CTRL_LIMIT_EN	0x48
#define CHARGE_CTRL_START_THR_MIN	50
#define CHARGE_CTRL_START_THR_MAX	95
#define CHARGE_CTRL_END_THR_MIN		55
#define CHARGE_CTRL_END_THR_MAX		100
#define CHARGE_CTRL_DELTA_SOC		5

struct qcom_battmgr_enable_request {
	struct pmic_glink_hdr hdr;
	__le32 battery_id;
	__le32 power_state;
	__le32 low_capacity;
	__le32 high_capacity;
};

struct qcom_battmgr_property_request {
	struct pmic_glink_hdr hdr;
	__le32 battery;
	__le32 property;
	__le32 value;
};

struct qcom_battmgr_update_request {
	struct pmic_glink_hdr hdr;
	__le32 battery_id;
};

struct qcom_battmgr_charge_time_request {
	struct pmic_glink_hdr hdr;
	__le32 battery_id;
	__le32 percent;
	__le32 reserved;
};

struct qcom_battmgr_discharge_time_request {
	struct pmic_glink_hdr hdr;
	__le32 battery_id;
	__le32 rate; /* 0 for current rate */
	__le32 reserved;
};

struct qcom_battmgr_charge_ctrl_request {
	struct pmic_glink_hdr hdr;
	__le32 enable;
	__le32 target_soc;
	__le32 delta_soc;
};

struct qcom_battmgr_message {
	struct pmic_glink_hdr hdr;
	union {
		struct {
			__le32 property;
			__le32 value;
			__le32 result;
		} intval;
		struct {
			__le32 property;
			char model[BATTMGR_STRING_LEN];
		} strval;
		struct {
			/*
			 * 0: mWh
			 * 1: mAh
			 */
			__le32 power_unit;
			__le32 design_capacity;
			__le32 last_full_capacity;
			/*
			 * 0 nonrechargable
			 * 1 rechargable
			 */
			__le32 battery_tech;
			__le32 design_voltage; /* mV */
			__le32 capacity_low;
			__le32 capacity_warning;
			__le32 cycle_count;
			/* thousandth of percent */
			__le32 accuracy;
			__le32 max_sample_time_ms;
			__le32 min_sample_time_ms;
			__le32 max_average_interval_ms;
			__le32 min_average_interval_ms;
			/* granularity between low and warning */
			__le32 capacity_granularity1;
			/* granularity between warning and full */
			__le32 capacity_granularity2;
			/*
			 * 0: no
			 * 1: cold
			 * 2: hot
			 */
			__le32 swappable;
			__le32 capabilities;
			char model_number[BATTMGR_STRING_LEN];
			char serial_number[BATTMGR_STRING_LEN];
			char battery_type[BATTMGR_STRING_LEN];
			char oem_info[BATTMGR_STRING_LEN];
			char battery_chemistry[BATTMGR_CHEMISTRY_LEN];
			char uid[BATTMGR_STRING_LEN];
			__le32 critical_bias;
			u8 day;
			u8 month;
			__le16 year;
			__le32 battery_id;
		} info;
		struct {
			/*
			 * BIT(0) discharging
			 * BIT(1) charging
			 * BIT(2) critical low
			 */
			__le32 battery_state;
			/* mWh or mAh, based on info->power_unit */
			__le32 capacity;
			__le32 rate;
			/* mv */
			__le32 battery_voltage;
			/*
			 * BIT(0) power online
			 * BIT(1) discharging
			 * BIT(2) charging
			 * BIT(3) battery critical
			 */
			__le32 power_state;
			/*
			 * 1: AC
			 * 2: USB
			 * 3: Wireless
			 */
			__le32 charging_source;
			__le32 temperature;
		} status;
		__le32 time;
		__le32 notification;
	};
};

#define BATTMGR_CHARGING_SOURCE_AC	1
#define BATTMGR_CHARGING_SOURCE_USB	2
#define BATTMGR_CHARGING_SOURCE_WIRELESS 3

enum qcom_battmgr_unit {
	QCOM_BATTMGR_UNIT_mWh = 0,
	QCOM_BATTMGR_UNIT_mAh = 1
};

struct qcom_battmgr_info {
	bool valid;

	bool present;
	unsigned int charge_type;
	unsigned int design_capacity;
	unsigned int last_full_capacity;
	unsigned int voltage_max_design;
	unsigned int voltage_max;
	unsigned int capacity_low;
	unsigned int capacity_warning;
	unsigned int cycle_count;
	unsigned int charge_count;
	unsigned int charge_ctrl_start;
	unsigned int charge_ctrl_end;
	char model_number[BATTMGR_STRING_LEN];
	char serial_number[BATTMGR_STRING_LEN];
	char oem_info[BATTMGR_STRING_LEN];
	unsigned char technology;
	unsigned char day;
	unsigned char month;
	unsigned short year;
};

struct qcom_battmgr_status {
	unsigned int status;
	unsigned int health;
	unsigned int capacity;
	unsigned int percent;
	int current_now;
	int power_now;
	unsigned int voltage_now;
	unsigned int voltage_ocv;
	unsigned int temperature;
	unsigned int resistance;
	unsigned int soh_percent;

	unsigned int discharge_time;
	unsigned int charge_time;
};

struct qcom_battmgr_ac {
	bool online;
};

struct qcom_battmgr_usb {
	bool online;
	unsigned int voltage_now;
	unsigned int voltage_max;
	unsigned int current_now;
	unsigned int current_max;
	unsigned int current_limit;
	unsigned int usb_type;
};

struct qcom_battmgr_wireless {
	bool online;
	unsigned int voltage_now;
	unsigned int voltage_max;
	unsigned int current_now;
	unsigned int current_max;
};

struct qcom_battmgr_ucsi_contract {
	bool valid;
	int usb_type;
	int voltage_min;
	int voltage_max;
	int voltage_now;
	int current_max;
	int current_now;
};

struct qcom_battmgr {
	struct device *dev;
	struct pmic_glink_client *client;

	enum qcom_battmgr_variant variant;

	struct power_supply_desc bat_psy_desc;
	struct power_supply *ac_psy;
	struct power_supply *bat_psy;
	struct power_supply *usb_psy;
	struct power_supply *wls_psy;
	struct thermal_zone_device *bat_tzd;

	enum qcom_battmgr_unit unit;

	int error;
	struct completion ack;

	bool service_up;
	bool has_oplus_chg_ctl;
	unsigned int batt_cell_count;

	struct iio_channel *vbat_chan;
	struct iio_channel *usbin_v_chan;

	struct qcom_battmgr_info info;
	struct qcom_battmgr_status status;
	struct qcom_battmgr_ac ac;
	struct qcom_battmgr_usb usb;
	struct qcom_battmgr_wireless wireless;

	struct work_struct enable_work;
	struct work_struct otg_vbus_work;
	struct delayed_work pd_retry_work;
	struct delayed_work fallback_log_work;

	struct notifier_block psy_nb;
	spinlock_t otg_lock;
	char ucsi_psy_name[64];
	bool otg_vbus_enabled;
	bool pd_9v_confirmed;
	bool pd_9v_wait_curr;
	u8 pd_9v_attempts;
	u8 pd_9v_curr_retries;
	unsigned long pd_9v_retry_after;
	struct qcom_battmgr_ucsi_contract ucsi_contract;

	/*
	 * @lock is used to prevent concurrent power supply requests to the
	 * firmware, as it then stops responding.
	 */
	struct mutex lock;
};

static int qcom_battmgr_request(struct qcom_battmgr *battmgr, void *data, size_t len)
{
	unsigned long left;
	int ret;

	reinit_completion(&battmgr->ack);

	battmgr->error = 0;

	ret = pmic_glink_send(battmgr->client, data, len);
	if (ret < 0)
		return ret;

	left = wait_for_completion_timeout(&battmgr->ack, HZ);
	if (!left)
		return -ETIMEDOUT;

	return battmgr->error;
}

static int qcom_battmgr_request_property(struct qcom_battmgr *battmgr, int opcode,
					 int property, u32 value)
{
	struct qcom_battmgr_property_request request = {
		.hdr.owner = cpu_to_le32(PMIC_GLINK_OWNER_BATTMGR),
		.hdr.type = cpu_to_le32(PMIC_GLINK_REQ_RESP),
		.hdr.opcode = cpu_to_le32(opcode),
		.battery = cpu_to_le32(0),
		.property = cpu_to_le32(property),
		.value = cpu_to_le32(value),
	};

	return qcom_battmgr_request(battmgr, &request, sizeof(request));
}

static int qcom_battmgr_update_status(struct qcom_battmgr *battmgr)
{
	struct qcom_battmgr_update_request request = {
		.hdr.owner = cpu_to_le32(PMIC_GLINK_OWNER_BATTMGR),
		.hdr.type = cpu_to_le32(PMIC_GLINK_REQ_RESP),
		.hdr.opcode = cpu_to_le32(BATTMGR_BAT_STATUS),
		.battery_id = cpu_to_le32(0),
	};

	return qcom_battmgr_request(battmgr, &request, sizeof(request));
}

static int qcom_battmgr_update_info(struct qcom_battmgr *battmgr)
{
	struct qcom_battmgr_update_request request = {
		.hdr.owner = cpu_to_le32(PMIC_GLINK_OWNER_BATTMGR),
		.hdr.type = cpu_to_le32(PMIC_GLINK_REQ_RESP),
		.hdr.opcode = cpu_to_le32(BATTMGR_BAT_INFO),
		.battery_id = cpu_to_le32(0),
	};

	return qcom_battmgr_request(battmgr, &request, sizeof(request));
}

static int qcom_battmgr_update_charge_time(struct qcom_battmgr *battmgr)
{
	struct qcom_battmgr_charge_time_request request = {
		.hdr.owner = cpu_to_le32(PMIC_GLINK_OWNER_BATTMGR),
		.hdr.type = cpu_to_le32(PMIC_GLINK_REQ_RESP),
		.hdr.opcode = cpu_to_le32(BATTMGR_BAT_CHARGE_TIME),
		.battery_id = cpu_to_le32(0),
		.percent = cpu_to_le32(100),
	};

	return qcom_battmgr_request(battmgr, &request, sizeof(request));
}

static int qcom_battmgr_update_discharge_time(struct qcom_battmgr *battmgr)
{
	struct qcom_battmgr_discharge_time_request request = {
		.hdr.owner = cpu_to_le32(PMIC_GLINK_OWNER_BATTMGR),
		.hdr.type = cpu_to_le32(PMIC_GLINK_REQ_RESP),
		.hdr.opcode = cpu_to_le32(BATTMGR_BAT_DISCHARGE_TIME),
		.battery_id = cpu_to_le32(0),
		.rate = cpu_to_le32(0),
	};

	return qcom_battmgr_request(battmgr, &request, sizeof(request));
}

static const u8 sm8350_bat_prop_map[] = {
	[POWER_SUPPLY_PROP_STATUS] = BATT_STATUS,
	[POWER_SUPPLY_PROP_HEALTH] = BATT_HEALTH,
	[POWER_SUPPLY_PROP_PRESENT] = BATT_PRESENT,
	[POWER_SUPPLY_PROP_CHARGE_TYPE] = BATT_CHG_TYPE,
	[POWER_SUPPLY_PROP_CAPACITY] = BATT_CAPACITY,
	[POWER_SUPPLY_PROP_VOLTAGE_OCV] = BATT_VOLT_OCV,
	[POWER_SUPPLY_PROP_VOLTAGE_NOW] = BATT_VOLT_NOW,
	[POWER_SUPPLY_PROP_VOLTAGE_MAX] = BATT_VOLT_MAX,
	[POWER_SUPPLY_PROP_CURRENT_NOW] = BATT_CURR_NOW,
	[POWER_SUPPLY_PROP_TEMP] = BATT_TEMP,
	[POWER_SUPPLY_PROP_TECHNOLOGY] = BATT_TECHNOLOGY,
	[POWER_SUPPLY_PROP_CHARGE_COUNTER] =  BATT_CHG_COUNTER,
	[POWER_SUPPLY_PROP_CYCLE_COUNT] = BATT_CYCLE_COUNT,
	[POWER_SUPPLY_PROP_CHARGE_FULL_DESIGN] =  BATT_CHG_FULL_DESIGN,
	[POWER_SUPPLY_PROP_CHARGE_FULL] = BATT_CHG_FULL,
	[POWER_SUPPLY_PROP_MODEL_NAME] = BATT_MODEL_NAME,
	[POWER_SUPPLY_PROP_TIME_TO_FULL_AVG] = BATT_TTF_AVG,
	[POWER_SUPPLY_PROP_TIME_TO_EMPTY_AVG] = BATT_TTE_AVG,
	[POWER_SUPPLY_PROP_INTERNAL_RESISTANCE] = BATT_RESISTANCE,
	[POWER_SUPPLY_PROP_STATE_OF_HEALTH] = BATT_SOH,
	[POWER_SUPPLY_PROP_POWER_NOW] = BATT_POWER_NOW,
	[POWER_SUPPLY_PROP_CHARGE_CONTROL_START_THRESHOLD] = BATT_CHG_CTRL_START_THR,
	[POWER_SUPPLY_PROP_CHARGE_CONTROL_END_THRESHOLD] = BATT_CHG_CTRL_END_THR,
};

static unsigned int qcom_battmgr_oplus_resolve_status(unsigned int raw_status,
						      int current_now,
						      bool any_online,
						      bool all_offline)
{
	if (any_online && current_now > 0) {
		if (raw_status == POWER_SUPPLY_STATUS_FULL)
			return raw_status;
		return POWER_SUPPLY_STATUS_CHARGING;
	}

	if (all_offline && current_now < 0 &&
	    raw_status == POWER_SUPPLY_STATUS_CHARGING)
		return POWER_SUPPLY_STATUS_DISCHARGING;

	return raw_status;
}

static int qcom_battmgr_oplus_update_status(struct qcom_battmgr *battmgr)
{
	unsigned int raw_status;
	unsigned int resolved;
	bool usb_ok, wls_ok;
	bool any_online, all_offline;
	int ret;

	ret = qcom_battmgr_request_property(battmgr, BATTMGR_BAT_PROPERTY_GET,
					    BATT_STATUS, 0);
	if (ret)
		return ret;

	raw_status = battmgr->status.status;

	/*
	 * Oplus SM8450 ADSP firmware can report stale or contradictory
	 * BATT_STATUS (e.g. Discharging with positive charging current while
	 * USB/wireless is online, or Charging while offline and draining).
	 * Reconcile against live current_now and supply online state.
	 */
	if (qcom_battmgr_request_property(battmgr, BATTMGR_BAT_PROPERTY_GET,
					  BATT_CURR_NOW, 0))
		return 0;

	usb_ok = !qcom_battmgr_request_property(battmgr,
						BATTMGR_USB_PROPERTY_GET,
						USB_ONLINE, 0);
	wls_ok = !qcom_battmgr_request_property(battmgr,
						BATTMGR_WLS_PROPERTY_GET,
						WLS_ONLINE, 0);
	any_online = (usb_ok && battmgr->usb.online) ||
		     (wls_ok && battmgr->wireless.online);
	all_offline = usb_ok && wls_ok &&
		      !battmgr->usb.online && !battmgr->wireless.online;

	resolved = qcom_battmgr_oplus_resolve_status(raw_status,
						     battmgr->status.current_now,
						     any_online, all_offline);
	if (resolved != raw_status) {
		dev_info_once(battmgr->dev,
			      "Oplus ADSP BATT_STATUS=%u contradicts current_now=%d uA (usb=%d wls=%d); reporting %u\n",
			      raw_status, battmgr->status.current_now,
			      usb_ok ? battmgr->usb.online : -1,
			      wls_ok ? battmgr->wireless.online : -1,
			      resolved);
		battmgr->status.status = resolved;
	}

	return 0;
}

static int qcom_battmgr_bat_sm8350_update(struct qcom_battmgr *battmgr,
					  enum power_supply_property psp)
{
	unsigned int prop;
	int ret;

	if (psp >= ARRAY_SIZE(sm8350_bat_prop_map))
		return -EINVAL;

	prop = sm8350_bat_prop_map[psp];

	mutex_lock(&battmgr->lock);
	if (psp == POWER_SUPPLY_PROP_POWER_NOW && battmgr->has_oplus_chg_ctl) {
		/*
		 * Oplus SM8450 ADSP firmware reports -(Vbat_mV)^2 for
		 * BATT_POWER_NOW; derive power_now from live voltage and current.
		 */
		ret = qcom_battmgr_request_property(battmgr, BATTMGR_BAT_PROPERTY_GET,
						    BATT_VOLT_NOW, 0);
		if (!ret)
			ret = qcom_battmgr_request_property(battmgr, BATTMGR_BAT_PROPERTY_GET,
							    BATT_CURR_NOW, 0);
		if (!ret)
			battmgr->status.power_now = div_s64((s64)battmgr->status.voltage_now *
							    battmgr->status.current_now,
							    MICRO);
	} else if (psp == POWER_SUPPLY_PROP_STATUS && battmgr->has_oplus_chg_ctl) {
		ret = qcom_battmgr_oplus_update_status(battmgr);
	} else {
		ret = qcom_battmgr_request_property(battmgr, BATTMGR_BAT_PROPERTY_GET, prop, 0);
	}
	mutex_unlock(&battmgr->lock);

	return ret;
}

static int qcom_battmgr_bat_sc8280xp_update(struct qcom_battmgr *battmgr,
					    enum power_supply_property psp)
{
	int ret;

	mutex_lock(&battmgr->lock);

	if (!battmgr->info.valid) {
		ret = qcom_battmgr_update_info(battmgr);
		if (ret < 0)
			goto out_unlock;
		battmgr->info.valid = true;
	}

	ret = qcom_battmgr_update_status(battmgr);
	if (ret < 0)
		goto out_unlock;

	if (psp == POWER_SUPPLY_PROP_TIME_TO_FULL_AVG) {
		ret = qcom_battmgr_update_charge_time(battmgr);
		if (ret < 0) {
			ret = -ENODATA;
			goto out_unlock;
		}
	}

	if (psp == POWER_SUPPLY_PROP_TIME_TO_EMPTY_AVG) {
		ret = qcom_battmgr_update_discharge_time(battmgr);
		if (ret < 0) {
			ret = -ENODATA;
			goto out_unlock;
		}
	}

out_unlock:
	mutex_unlock(&battmgr->lock);
	return ret;
}

#if IS_ENABLED(CONFIG_IIO)
static struct iio_channel *qcom_battmgr_get_iio_channel(struct device *dev,
							const char *name)
{
	struct iio_channel *chan;
	int ret;

	chan = devm_iio_channel_get(dev, name);
	if (IS_ERR(chan)) {
		ret = PTR_ERR(chan);
		if (ret == -EPROBE_DEFER)
			return chan;
		if (ret != -ENODEV && ret != -ENOENT)
			dev_warn(dev, "failed to get %s IIO channel: %d\n",
				 name, ret);
		return NULL;
	}

	return chan;
}

static int qcom_battmgr_read_iio_channel(struct iio_channel *chan, int *val)
{
	if (!chan)
		return -ENODATA;

	return iio_read_channel_processed(chan, val);
}
#else
static struct iio_channel *qcom_battmgr_get_iio_channel(struct device *dev,
							const char *name)
{
	return NULL;
}

static int qcom_battmgr_read_iio_channel(struct iio_channel *chan, int *val)
{
	return -ENODATA;
}
#endif

static void qcom_battmgr_log_unavailable(struct qcom_battmgr *battmgr)
{
	dev_info_once(battmgr->dev,
		      "pmic_glink charger service offline; using VADC fallback estimate for voltage/capacity (status Not charging on USB-in without ibat) and returning -ENODATA for firmware-backed properties\n");
}

static void qcom_battmgr_fallback_log_worker(struct work_struct *work)
{
	struct qcom_battmgr *battmgr = container_of(work, struct qcom_battmgr,
						    fallback_log_work.work);

	if (!battmgr->service_up)
		qcom_battmgr_log_unavailable(battmgr);
}

static void qcom_battmgr_schedule_unavailable_log(struct qcom_battmgr *battmgr)
{
	schedule_delayed_work(&battmgr->fallback_log_work,
			      BATTMGR_FALLBACK_LOG_DELAY);
}

static int qcom_battmgr_vbat_to_capacity(int uv)
{
	static const struct {
		int uv;
		int pct;
	} table[] = {
		{ BATTMGR_VBAT_FULL_EST_UV, 100 },
		{ 4250000, 90 },
		{ 4150000, 80 },
		{ 4050000, 70 },
		{ 3960000, 60 },
		{ 3880000, 50 },
		{ 3820000, 40 },
		{ 3770000, 30 },
		{ 3730000, 20 },
		{ 3680000, 10 },
		{ 3550000, 5 },
		{ 3400000, 0 },
	};
	unsigned int i;

	if (uv >= table[0].uv)
		return table[0].pct;

	for (i = 1; i < ARRAY_SIZE(table); i++) {
		if (uv >= table[i].uv) {
			int duv = table[i - 1].uv - table[i].uv;
			int dpct = table[i - 1].pct - table[i].pct;

			return table[i].pct +
			       ((uv - table[i].uv) * dpct) / duv;
		}
	}

	return 0;
}

static int qcom_battmgr_bat_fallback_read_vbat(struct qcom_battmgr *battmgr,
						 int *uv)
{
	int ret;

	ret = qcom_battmgr_read_iio_channel(battmgr->vbat_chan, uv);
	if (ret < 0)
		return ret;
	if (*uv < BATTMGR_VBAT_PRESENT_MIN_UV)
		return -ENODATA;

	return 0;
}

static int qcom_battmgr_bat_fallback_get(struct qcom_battmgr *battmgr,
					 enum power_supply_property psp,
					 union power_supply_propval *val)
{
	int usbin_uv;
	int uv;
	int ret;

	qcom_battmgr_schedule_unavailable_log(battmgr);

	switch (psp) {
	case POWER_SUPPLY_PROP_VOLTAGE_NOW:
		return qcom_battmgr_read_iio_channel(battmgr->vbat_chan,
						     &val->intval);
	case POWER_SUPPLY_PROP_PRESENT:
		ret = qcom_battmgr_bat_fallback_read_vbat(battmgr, &uv);
		if (ret < 0)
			return ret;
		val->intval = 1;
		return 0;
	case POWER_SUPPLY_PROP_CAPACITY:
		ret = qcom_battmgr_bat_fallback_read_vbat(battmgr, &uv);
		if (ret < 0)
			return ret;
		val->intval = qcom_battmgr_vbat_to_capacity(uv);
		return 0;
	case POWER_SUPPLY_PROP_STATUS:
		ret = qcom_battmgr_bat_fallback_read_vbat(battmgr, &uv);
		if (ret < 0)
			return ret;
		ret = qcom_battmgr_read_iio_channel(battmgr->usbin_v_chan,
						    &usbin_uv);
		if (ret < 0)
			val->intval = POWER_SUPPLY_STATUS_UNKNOWN;
		else if (usbin_uv >= BATTMGR_USBIN_ONLINE_MIN_UV)
			val->intval = uv >= BATTMGR_VBAT_FULL_EST_UV ?
				      POWER_SUPPLY_STATUS_FULL :
				      POWER_SUPPLY_STATUS_NOT_CHARGING;
		else
			val->intval = POWER_SUPPLY_STATUS_DISCHARGING;
		return 0;
	case POWER_SUPPLY_PROP_MODEL_NAME:
		val->strval = "VADC-fallback estimate (no ADSP)";
		return 0;
	default:
		return -ENODATA;
	}
}

static int qcom_battmgr_usb_fallback_get(struct qcom_battmgr *battmgr,
					 enum power_supply_property psp,
					 union power_supply_propval *val)
{
	int uv;
	int ret;

	qcom_battmgr_schedule_unavailable_log(battmgr);

	switch (psp) {
	case POWER_SUPPLY_PROP_VOLTAGE_NOW:
		return qcom_battmgr_read_iio_channel(battmgr->usbin_v_chan,
						     &val->intval);
	case POWER_SUPPLY_PROP_ONLINE:
		ret = qcom_battmgr_read_iio_channel(battmgr->usbin_v_chan, &uv);
		if (ret < 0)
			return ret;
		val->intval = uv >= BATTMGR_USBIN_ONLINE_MIN_UV;
		return 0;
	default:
		return -ENODATA;
	}
}

static int qcom_battmgr_bat_get_property(struct power_supply *psy,
					 enum power_supply_property psp,
					 union power_supply_propval *val)
{
	struct qcom_battmgr *battmgr = power_supply_get_drvdata(psy);
	enum qcom_battmgr_unit unit = battmgr->unit;
	int ret;

	if (!battmgr->service_up)
		return qcom_battmgr_bat_fallback_get(battmgr, psp, val);

	if (battmgr->variant == QCOM_BATTMGR_SC8280XP ||
	    battmgr->variant == QCOM_BATTMGR_X1E80100)
		ret = qcom_battmgr_bat_sc8280xp_update(battmgr, psp);
	else
		ret = qcom_battmgr_bat_sm8350_update(battmgr, psp);
	if (ret < 0)
		return ret;

	switch (psp) {
	case POWER_SUPPLY_PROP_STATUS:
		val->intval = battmgr->status.status;
		break;
	case POWER_SUPPLY_PROP_CHARGE_TYPE:
		val->intval = battmgr->info.charge_type;
		break;
	case POWER_SUPPLY_PROP_HEALTH:
		val->intval = battmgr->status.health;
		break;
	case POWER_SUPPLY_PROP_PRESENT:
		val->intval = battmgr->info.present;
		break;
	case POWER_SUPPLY_PROP_TECHNOLOGY:
		val->intval = battmgr->info.technology;
		break;
	case POWER_SUPPLY_PROP_CYCLE_COUNT:
		val->intval = battmgr->info.cycle_count;
		break;
	case POWER_SUPPLY_PROP_VOLTAGE_MAX_DESIGN:
		val->intval = battmgr->info.voltage_max_design;
		break;
	case POWER_SUPPLY_PROP_VOLTAGE_MAX:
		val->intval = battmgr->info.voltage_max;
		break;
	case POWER_SUPPLY_PROP_VOLTAGE_NOW:
		val->intval = battmgr->status.voltage_now;
		break;
	case POWER_SUPPLY_PROP_VOLTAGE_OCV:
		val->intval = battmgr->status.voltage_ocv;
		break;
	case POWER_SUPPLY_PROP_CURRENT_NOW:
		val->intval = battmgr->status.current_now;
		break;
	case POWER_SUPPLY_PROP_POWER_NOW:
		val->intval = battmgr->status.power_now;
		break;
	case POWER_SUPPLY_PROP_CHARGE_FULL_DESIGN:
		if (unit != QCOM_BATTMGR_UNIT_mAh)
			return -ENODATA;
		val->intval = battmgr->info.design_capacity;
		break;
	case POWER_SUPPLY_PROP_CHARGE_FULL:
		if (unit != QCOM_BATTMGR_UNIT_mAh)
			return -ENODATA;
		val->intval = battmgr->info.last_full_capacity;
		break;
	case POWER_SUPPLY_PROP_CHARGE_EMPTY:
		if (unit != QCOM_BATTMGR_UNIT_mAh)
			return -ENODATA;
		val->intval = battmgr->info.capacity_low;
		break;
	case POWER_SUPPLY_PROP_CHARGE_NOW:
		if (unit != QCOM_BATTMGR_UNIT_mAh)
			return -ENODATA;
		val->intval = battmgr->status.capacity;
		break;
	case POWER_SUPPLY_PROP_CHARGE_COUNTER:
		val->intval = battmgr->info.charge_count;
		break;
	case POWER_SUPPLY_PROP_ENERGY_FULL_DESIGN:
		if (unit != QCOM_BATTMGR_UNIT_mWh)
			return -ENODATA;
		val->intval = battmgr->info.design_capacity;
		break;
	case POWER_SUPPLY_PROP_ENERGY_FULL:
		if (unit != QCOM_BATTMGR_UNIT_mWh)
			return -ENODATA;
		val->intval = battmgr->info.last_full_capacity;
		break;
	case POWER_SUPPLY_PROP_ENERGY_EMPTY:
		if (unit != QCOM_BATTMGR_UNIT_mWh)
			return -ENODATA;
		val->intval = battmgr->info.capacity_low;
		break;
	case POWER_SUPPLY_PROP_ENERGY_NOW:
		if (unit != QCOM_BATTMGR_UNIT_mWh)
			return -ENODATA;
		val->intval = battmgr->status.capacity;
		break;
	case POWER_SUPPLY_PROP_CAPACITY:
		if (battmgr->status.percent == (unsigned int)-1)
			return -ENODATA;
		val->intval = battmgr->status.percent;
		break;
	case POWER_SUPPLY_PROP_TEMP:
		val->intval = battmgr->status.temperature;
		break;
	case POWER_SUPPLY_PROP_INTERNAL_RESISTANCE:
		val->intval = battmgr->status.resistance;
		break;
	case POWER_SUPPLY_PROP_STATE_OF_HEALTH:
		val->intval = battmgr->status.soh_percent;
		break;
	case POWER_SUPPLY_PROP_TIME_TO_EMPTY_AVG:
		val->intval = battmgr->status.discharge_time;
		break;
	case POWER_SUPPLY_PROP_TIME_TO_FULL_AVG:
		val->intval = battmgr->status.charge_time;
		break;
	case POWER_SUPPLY_PROP_CHARGE_CONTROL_START_THRESHOLD:
		val->intval = battmgr->info.charge_ctrl_start;
		break;
	case POWER_SUPPLY_PROP_CHARGE_CONTROL_END_THRESHOLD:
		val->intval = battmgr->info.charge_ctrl_end;
		break;
	case POWER_SUPPLY_PROP_MANUFACTURE_YEAR:
		val->intval = battmgr->info.year;
		break;
	case POWER_SUPPLY_PROP_MANUFACTURE_MONTH:
		val->intval = battmgr->info.month;
		break;
	case POWER_SUPPLY_PROP_MANUFACTURE_DAY:
		val->intval = battmgr->info.day;
		break;
	case POWER_SUPPLY_PROP_MODEL_NAME:
		val->strval = battmgr->info.model_number;
		break;
	case POWER_SUPPLY_PROP_MANUFACTURER:
		val->strval = battmgr->info.oem_info;
		break;
	case POWER_SUPPLY_PROP_SERIAL_NUMBER:
		val->strval = battmgr->info.serial_number;
		break;
	default:
		return -EINVAL;
	}

	return 0;
}

static int qcom_battmgr_set_charge_control(struct qcom_battmgr *battmgr,
					   u32 target_soc, u32 delta_soc)
{
	struct qcom_battmgr_charge_ctrl_request request = {
		.hdr.owner = cpu_to_le32(PMIC_GLINK_OWNER_BATTMGR),
		.hdr.type = cpu_to_le32(PMIC_GLINK_REQ_RESP),
		.hdr.opcode = cpu_to_le32(BATTMGR_CHG_CTRL_LIMIT_EN),
		.enable = cpu_to_le32(1),
		.target_soc = cpu_to_le32(target_soc),
		.delta_soc = cpu_to_le32(delta_soc),
	};

	return qcom_battmgr_request(battmgr, &request, sizeof(request));
}

static int qcom_battmgr_set_charge_start_threshold(struct qcom_battmgr *battmgr, int start_soc)
{
	u32 target_soc, delta_soc;
	int ret;

	start_soc = clamp(start_soc, CHARGE_CTRL_START_THR_MIN, CHARGE_CTRL_START_THR_MAX);

	/*
	 * If the new start threshold is larger than the old end threshold,
	 * move the end threshold one step (DELTA_SOC) after the new start
	 * threshold.
	 */
	if (start_soc > battmgr->info.charge_ctrl_end) {
		target_soc = start_soc + CHARGE_CTRL_DELTA_SOC;
		target_soc = min_t(u32, target_soc, CHARGE_CTRL_END_THR_MAX);
		delta_soc = target_soc - start_soc;
		delta_soc = min_t(u32, delta_soc, CHARGE_CTRL_DELTA_SOC);
	} else {
		target_soc =  battmgr->info.charge_ctrl_end;
		delta_soc = battmgr->info.charge_ctrl_end - start_soc;
	}

	mutex_lock(&battmgr->lock);
	ret = qcom_battmgr_set_charge_control(battmgr, target_soc, delta_soc);
	mutex_unlock(&battmgr->lock);
	if (!ret) {
		battmgr->info.charge_ctrl_start = start_soc;
		battmgr->info.charge_ctrl_end = target_soc;
	}

	return 0;
}

static int qcom_battmgr_set_charge_end_threshold(struct qcom_battmgr *battmgr, int end_soc)
{
	u32 delta_soc = CHARGE_CTRL_DELTA_SOC;
	int ret;

	end_soc = clamp(end_soc, CHARGE_CTRL_END_THR_MIN, CHARGE_CTRL_END_THR_MAX);

	if (battmgr->info.charge_ctrl_start && end_soc > battmgr->info.charge_ctrl_start)
		delta_soc = end_soc - battmgr->info.charge_ctrl_start;

	mutex_lock(&battmgr->lock);
	ret = qcom_battmgr_set_charge_control(battmgr, end_soc, delta_soc);
	mutex_unlock(&battmgr->lock);
	if (!ret) {
		battmgr->info.charge_ctrl_start = end_soc - delta_soc;
		battmgr->info.charge_ctrl_end = end_soc;
	}

	return 0;
}

static int qcom_battmgr_charge_control_thresholds_init(struct qcom_battmgr *battmgr)
{
	int ret;
	u8 en, end_soc, start_soc, delta_soc;

	ret = nvmem_cell_read_u8(battmgr->dev->parent, "charge_limit_en", &en);
	if (!ret && en != 0) {
		ret = nvmem_cell_read_u8(battmgr->dev->parent, "charge_limit_end", &end_soc);
		if (ret < 0)
			return ret;

		ret = nvmem_cell_read_u8(battmgr->dev->parent, "charge_limit_delta", &delta_soc);
		if (ret < 0)
			return ret;

		if (delta_soc >= end_soc)
			return -EINVAL;

		start_soc = end_soc - delta_soc;
		end_soc = clamp(end_soc, CHARGE_CTRL_END_THR_MIN, CHARGE_CTRL_END_THR_MAX);
		start_soc = clamp(start_soc, CHARGE_CTRL_START_THR_MIN, CHARGE_CTRL_START_THR_MAX);

		battmgr->info.charge_ctrl_start = start_soc;
		battmgr->info.charge_ctrl_end = end_soc;
	}

	return 0;
}

static int qcom_battmgr_bat_is_writeable(struct power_supply *psy,
					 enum power_supply_property psp)
{
	switch (psp) {
	case POWER_SUPPLY_PROP_CHARGE_CONTROL_START_THRESHOLD:
	case POWER_SUPPLY_PROP_CHARGE_CONTROL_END_THRESHOLD:
		return 1;
	default:
		return 0;
	}

	return 0;
}

static int qcom_battmgr_bat_set_property(struct power_supply *psy,
					 enum power_supply_property psp,
					 const union power_supply_propval *pval)
{
	struct qcom_battmgr *battmgr = power_supply_get_drvdata(psy);

	if (!battmgr->service_up) {
		qcom_battmgr_schedule_unavailable_log(battmgr);
		return -ENODEV;
	}

	switch (psp) {
	case POWER_SUPPLY_PROP_CHARGE_CONTROL_START_THRESHOLD:
		return qcom_battmgr_set_charge_start_threshold(battmgr, pval->intval);
	case POWER_SUPPLY_PROP_CHARGE_CONTROL_END_THRESHOLD:
		return qcom_battmgr_set_charge_end_threshold(battmgr, pval->intval);
	default:
		return -EINVAL;
	}

	return 0;
}

static const enum power_supply_property sc8280xp_bat_props[] = {
	POWER_SUPPLY_PROP_STATUS,
	POWER_SUPPLY_PROP_PRESENT,
	POWER_SUPPLY_PROP_TECHNOLOGY,
	POWER_SUPPLY_PROP_CAPACITY,
	POWER_SUPPLY_PROP_CYCLE_COUNT,
	POWER_SUPPLY_PROP_VOLTAGE_MAX_DESIGN,
	POWER_SUPPLY_PROP_VOLTAGE_NOW,
	POWER_SUPPLY_PROP_POWER_NOW,
	POWER_SUPPLY_PROP_CHARGE_FULL_DESIGN,
	POWER_SUPPLY_PROP_CHARGE_FULL,
	POWER_SUPPLY_PROP_CHARGE_EMPTY,
	POWER_SUPPLY_PROP_CHARGE_NOW,
	POWER_SUPPLY_PROP_ENERGY_FULL_DESIGN,
	POWER_SUPPLY_PROP_ENERGY_FULL,
	POWER_SUPPLY_PROP_ENERGY_EMPTY,
	POWER_SUPPLY_PROP_ENERGY_NOW,
	POWER_SUPPLY_PROP_TEMP,
	POWER_SUPPLY_PROP_MANUFACTURE_YEAR,
	POWER_SUPPLY_PROP_MANUFACTURE_MONTH,
	POWER_SUPPLY_PROP_MANUFACTURE_DAY,
	POWER_SUPPLY_PROP_MODEL_NAME,
	POWER_SUPPLY_PROP_MANUFACTURER,
	POWER_SUPPLY_PROP_SERIAL_NUMBER,
};

static const struct power_supply_desc sc8280xp_bat_psy_desc = {
	.name = "qcom-battmgr-bat",
	.type = POWER_SUPPLY_TYPE_BATTERY,
	.properties = sc8280xp_bat_props,
	.num_properties = ARRAY_SIZE(sc8280xp_bat_props),
	.get_property = qcom_battmgr_bat_get_property,
};

static const enum power_supply_property x1e80100_bat_props[] = {
	POWER_SUPPLY_PROP_STATUS,
	POWER_SUPPLY_PROP_PRESENT,
	POWER_SUPPLY_PROP_TECHNOLOGY,
	POWER_SUPPLY_PROP_CYCLE_COUNT,
	POWER_SUPPLY_PROP_VOLTAGE_MAX_DESIGN,
	POWER_SUPPLY_PROP_VOLTAGE_NOW,
	POWER_SUPPLY_PROP_POWER_NOW,
	POWER_SUPPLY_PROP_CHARGE_FULL_DESIGN,
	POWER_SUPPLY_PROP_CHARGE_FULL,
	POWER_SUPPLY_PROP_CHARGE_EMPTY,
	POWER_SUPPLY_PROP_CHARGE_NOW,
	POWER_SUPPLY_PROP_ENERGY_FULL_DESIGN,
	POWER_SUPPLY_PROP_ENERGY_FULL,
	POWER_SUPPLY_PROP_ENERGY_EMPTY,
	POWER_SUPPLY_PROP_ENERGY_NOW,
	POWER_SUPPLY_PROP_TEMP,
	POWER_SUPPLY_PROP_MANUFACTURE_YEAR,
	POWER_SUPPLY_PROP_MANUFACTURE_MONTH,
	POWER_SUPPLY_PROP_MANUFACTURE_DAY,
	POWER_SUPPLY_PROP_MODEL_NAME,
	POWER_SUPPLY_PROP_MANUFACTURER,
	POWER_SUPPLY_PROP_SERIAL_NUMBER,
	POWER_SUPPLY_PROP_CHARGE_CONTROL_START_THRESHOLD,
	POWER_SUPPLY_PROP_CHARGE_CONTROL_END_THRESHOLD,
};

static const struct power_supply_desc x1e80100_bat_psy_desc = {
	.name = "qcom-battmgr-bat",
	.type = POWER_SUPPLY_TYPE_BATTERY,
	.properties = x1e80100_bat_props,
	.num_properties = ARRAY_SIZE(x1e80100_bat_props),
	.get_property = qcom_battmgr_bat_get_property,
	.set_property = qcom_battmgr_bat_set_property,
	.property_is_writeable = qcom_battmgr_bat_is_writeable,
};

static const enum power_supply_property sm8350_bat_props[] = {
	POWER_SUPPLY_PROP_STATUS,
	POWER_SUPPLY_PROP_HEALTH,
	POWER_SUPPLY_PROP_PRESENT,
	POWER_SUPPLY_PROP_CHARGE_TYPE,
	POWER_SUPPLY_PROP_CAPACITY,
	POWER_SUPPLY_PROP_VOLTAGE_OCV,
	POWER_SUPPLY_PROP_VOLTAGE_NOW,
	POWER_SUPPLY_PROP_VOLTAGE_MAX,
	POWER_SUPPLY_PROP_CURRENT_NOW,
	POWER_SUPPLY_PROP_TEMP,
	POWER_SUPPLY_PROP_TECHNOLOGY,
	POWER_SUPPLY_PROP_CHARGE_COUNTER,
	POWER_SUPPLY_PROP_CYCLE_COUNT,
	POWER_SUPPLY_PROP_CHARGE_FULL_DESIGN,
	POWER_SUPPLY_PROP_CHARGE_FULL,
	POWER_SUPPLY_PROP_MODEL_NAME,
	POWER_SUPPLY_PROP_TIME_TO_FULL_AVG,
	POWER_SUPPLY_PROP_TIME_TO_EMPTY_AVG,
	POWER_SUPPLY_PROP_INTERNAL_RESISTANCE,
	POWER_SUPPLY_PROP_STATE_OF_HEALTH,
	POWER_SUPPLY_PROP_POWER_NOW,
};

static const struct power_supply_desc sm8350_bat_psy_desc = {
	.name = "qcom-battmgr-bat",
	.type = POWER_SUPPLY_TYPE_BATTERY,
	.properties = sm8350_bat_props,
	.num_properties = ARRAY_SIZE(sm8350_bat_props),
	.get_property = qcom_battmgr_bat_get_property,
};

static const enum power_supply_property sm8550_bat_props[] = {
	POWER_SUPPLY_PROP_STATUS,
	POWER_SUPPLY_PROP_HEALTH,
	POWER_SUPPLY_PROP_PRESENT,
	POWER_SUPPLY_PROP_CHARGE_TYPE,
	POWER_SUPPLY_PROP_CAPACITY,
	POWER_SUPPLY_PROP_VOLTAGE_OCV,
	POWER_SUPPLY_PROP_VOLTAGE_NOW,
	POWER_SUPPLY_PROP_VOLTAGE_MAX,
	POWER_SUPPLY_PROP_CURRENT_NOW,
	POWER_SUPPLY_PROP_TEMP,
	POWER_SUPPLY_PROP_TECHNOLOGY,
	POWER_SUPPLY_PROP_CHARGE_COUNTER,
	POWER_SUPPLY_PROP_CYCLE_COUNT,
	POWER_SUPPLY_PROP_CHARGE_FULL_DESIGN,
	POWER_SUPPLY_PROP_CHARGE_FULL,
	POWER_SUPPLY_PROP_MODEL_NAME,
	POWER_SUPPLY_PROP_TIME_TO_FULL_AVG,
	POWER_SUPPLY_PROP_TIME_TO_EMPTY_AVG,
	POWER_SUPPLY_PROP_INTERNAL_RESISTANCE,
	POWER_SUPPLY_PROP_STATE_OF_HEALTH,
	POWER_SUPPLY_PROP_POWER_NOW,
	POWER_SUPPLY_PROP_CHARGE_CONTROL_START_THRESHOLD,
	POWER_SUPPLY_PROP_CHARGE_CONTROL_END_THRESHOLD,
};

static const struct power_supply_desc sm8550_bat_psy_desc = {
	.name = "qcom-battmgr-bat",
	.type = POWER_SUPPLY_TYPE_BATTERY,
	.properties = sm8550_bat_props,
	.num_properties = ARRAY_SIZE(sm8550_bat_props),
	.get_property = qcom_battmgr_bat_get_property,
	.set_property = qcom_battmgr_bat_set_property,
	.property_is_writeable = qcom_battmgr_bat_is_writeable,
};

static int qcom_battmgr_ac_get_property(struct power_supply *psy,
					enum power_supply_property psp,
					union power_supply_propval *val)
{
	struct qcom_battmgr *battmgr = power_supply_get_drvdata(psy);
	int ret;

	if (!battmgr->service_up) {
		qcom_battmgr_schedule_unavailable_log(battmgr);
		return -ENODATA;
	}

	ret = qcom_battmgr_bat_sc8280xp_update(battmgr, psp);
	if (ret)
		return ret;

	switch (psp) {
	case POWER_SUPPLY_PROP_ONLINE:
		val->intval = battmgr->ac.online;
		break;
	default:
		return -EINVAL;
	}

	return 0;
}

static const enum power_supply_property sc8280xp_ac_props[] = {
	POWER_SUPPLY_PROP_ONLINE,
};

static const struct power_supply_desc sc8280xp_ac_psy_desc = {
	.name = "qcom-battmgr-ac",
	.type = POWER_SUPPLY_TYPE_MAINS,
	.properties = sc8280xp_ac_props,
	.num_properties = ARRAY_SIZE(sc8280xp_ac_props),
	.get_property = qcom_battmgr_ac_get_property,
};

static const u8 sm8350_usb_prop_map[] = {
	[POWER_SUPPLY_PROP_ONLINE] = USB_ONLINE,
	[POWER_SUPPLY_PROP_VOLTAGE_NOW] = USB_VOLT_NOW,
	[POWER_SUPPLY_PROP_VOLTAGE_MAX] = USB_VOLT_MAX,
	[POWER_SUPPLY_PROP_CURRENT_NOW] = USB_CURR_NOW,
	[POWER_SUPPLY_PROP_CURRENT_MAX] = USB_CURR_MAX,
	[POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT] = USB_INPUT_CURR_LIMIT,
	[POWER_SUPPLY_PROP_USB_TYPE] = USB_TYPE,
};

static int qcom_battmgr_usb_sm8350_update(struct qcom_battmgr *battmgr,
					  enum power_supply_property psp)
{
	unsigned int prop;
	int ret;

	if (psp >= ARRAY_SIZE(sm8350_usb_prop_map))
		return -EINVAL;

	prop = sm8350_usb_prop_map[psp];
	if (battmgr->has_oplus_chg_ctl && psp == POWER_SUPPLY_PROP_USB_TYPE)
		prop = USB_ADAP_TYPE;

	mutex_lock(&battmgr->lock);
	ret = qcom_battmgr_request_property(battmgr, BATTMGR_USB_PROPERTY_GET, prop, 0);
	mutex_unlock(&battmgr->lock);

	return ret;
}

static int qcom_battmgr_usb_get_property(struct power_supply *psy,
					 enum power_supply_property psp,
					 union power_supply_propval *val)
{
	struct qcom_battmgr *battmgr = power_supply_get_drvdata(psy);
	int ret;

	if (!battmgr->service_up)
		return qcom_battmgr_usb_fallback_get(battmgr, psp, val);

	if (battmgr->variant == QCOM_BATTMGR_SC8280XP ||
	    battmgr->variant == QCOM_BATTMGR_X1E80100)
		ret = qcom_battmgr_bat_sc8280xp_update(battmgr, psp);
	else
		ret = qcom_battmgr_usb_sm8350_update(battmgr, psp);
	if (ret)
		return ret;

	switch (psp) {
	case POWER_SUPPLY_PROP_ONLINE:
		val->intval = battmgr->usb.online;
		break;
	case POWER_SUPPLY_PROP_VOLTAGE_NOW:
		val->intval = battmgr->usb.voltage_now;
		break;
	case POWER_SUPPLY_PROP_VOLTAGE_MAX:
		val->intval = battmgr->usb.voltage_max;
		break;
	case POWER_SUPPLY_PROP_CURRENT_NOW:
		val->intval = battmgr->usb.current_now;
		break;
	case POWER_SUPPLY_PROP_CURRENT_MAX:
		val->intval = battmgr->usb.current_max;
		break;
	case POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT:
		val->intval = battmgr->usb.current_limit;
		break;
	case POWER_SUPPLY_PROP_USB_TYPE:
		val->intval = battmgr->usb.usb_type;
		break;
	default:
		return -EINVAL;
	}

	return 0;
}

static const enum power_supply_property sc8280xp_usb_props[] = {
	POWER_SUPPLY_PROP_ONLINE,
};

static const struct power_supply_desc sc8280xp_usb_psy_desc = {
	.name = "qcom-battmgr-usb",
	.type = POWER_SUPPLY_TYPE_USB,
	.properties = sc8280xp_usb_props,
	.num_properties = ARRAY_SIZE(sc8280xp_usb_props),
	.get_property = qcom_battmgr_usb_get_property,
	.usb_types = BIT(POWER_SUPPLY_USB_TYPE_UNKNOWN) |
		     BIT(POWER_SUPPLY_USB_TYPE_SDP)     |
		     BIT(POWER_SUPPLY_USB_TYPE_DCP)     |
		     BIT(POWER_SUPPLY_USB_TYPE_CDP)     |
		     BIT(POWER_SUPPLY_USB_TYPE_ACA)     |
		     BIT(POWER_SUPPLY_USB_TYPE_C)       |
		     BIT(POWER_SUPPLY_USB_TYPE_PD)      |
		     BIT(POWER_SUPPLY_USB_TYPE_PD_DRP)  |
		     BIT(POWER_SUPPLY_USB_TYPE_PD_PPS)  |
		     BIT(POWER_SUPPLY_USB_TYPE_APPLE_BRICK_ID),
};

static const enum power_supply_property sm8350_usb_props[] = {
	POWER_SUPPLY_PROP_ONLINE,
	POWER_SUPPLY_PROP_VOLTAGE_NOW,
	POWER_SUPPLY_PROP_VOLTAGE_MAX,
	POWER_SUPPLY_PROP_CURRENT_NOW,
	POWER_SUPPLY_PROP_CURRENT_MAX,
	POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,
	POWER_SUPPLY_PROP_USB_TYPE,
};

static const struct power_supply_desc sm8350_usb_psy_desc = {
	.name = "qcom-battmgr-usb",
	.type = POWER_SUPPLY_TYPE_USB,
	.properties = sm8350_usb_props,
	.num_properties = ARRAY_SIZE(sm8350_usb_props),
	.get_property = qcom_battmgr_usb_get_property,
	.usb_types = BIT(POWER_SUPPLY_USB_TYPE_UNKNOWN) |
		     BIT(POWER_SUPPLY_USB_TYPE_SDP)     |
		     BIT(POWER_SUPPLY_USB_TYPE_DCP)     |
		     BIT(POWER_SUPPLY_USB_TYPE_CDP)     |
		     BIT(POWER_SUPPLY_USB_TYPE_ACA)     |
		     BIT(POWER_SUPPLY_USB_TYPE_C)       |
		     BIT(POWER_SUPPLY_USB_TYPE_PD)      |
		     BIT(POWER_SUPPLY_USB_TYPE_PD_DRP)  |
		     BIT(POWER_SUPPLY_USB_TYPE_PD_PPS)  |
		     BIT(POWER_SUPPLY_USB_TYPE_APPLE_BRICK_ID),
};

static const u8 sm8350_wls_prop_map[] = {
	[POWER_SUPPLY_PROP_ONLINE] = WLS_ONLINE,
	[POWER_SUPPLY_PROP_VOLTAGE_NOW] = WLS_VOLT_NOW,
	[POWER_SUPPLY_PROP_VOLTAGE_MAX] = WLS_VOLT_MAX,
	[POWER_SUPPLY_PROP_CURRENT_NOW] = WLS_CURR_NOW,
	[POWER_SUPPLY_PROP_CURRENT_MAX] = WLS_CURR_MAX,
};

static int qcom_battmgr_wls_sm8350_update(struct qcom_battmgr *battmgr,
					  enum power_supply_property psp)
{
	unsigned int prop;
	int ret;

	if (psp >= ARRAY_SIZE(sm8350_wls_prop_map))
		return -EINVAL;

	prop = sm8350_wls_prop_map[psp];

	mutex_lock(&battmgr->lock);
	ret = qcom_battmgr_request_property(battmgr, BATTMGR_WLS_PROPERTY_GET, prop, 0);
	mutex_unlock(&battmgr->lock);

	return ret;
}

static int qcom_battmgr_wls_get_property(struct power_supply *psy,
					 enum power_supply_property psp,
					 union power_supply_propval *val)
{
	struct qcom_battmgr *battmgr = power_supply_get_drvdata(psy);
	int ret;

	if (!battmgr->service_up) {
		qcom_battmgr_schedule_unavailable_log(battmgr);
		return -ENODATA;
	}

	if (battmgr->variant == QCOM_BATTMGR_SC8280XP ||
	    battmgr->variant == QCOM_BATTMGR_X1E80100)
		ret = qcom_battmgr_bat_sc8280xp_update(battmgr, psp);
	else
		ret = qcom_battmgr_wls_sm8350_update(battmgr, psp);
	if (ret < 0)
		return ret;

	switch (psp) {
	case POWER_SUPPLY_PROP_ONLINE:
		val->intval = battmgr->wireless.online;
		break;
	case POWER_SUPPLY_PROP_VOLTAGE_NOW:
		val->intval = battmgr->wireless.voltage_now;
		break;
	case POWER_SUPPLY_PROP_VOLTAGE_MAX:
		val->intval = battmgr->wireless.voltage_max;
		break;
	case POWER_SUPPLY_PROP_CURRENT_NOW:
		val->intval = battmgr->wireless.current_now;
		break;
	case POWER_SUPPLY_PROP_CURRENT_MAX:
		val->intval = battmgr->wireless.current_max;
		break;
	default:
		return -EINVAL;
	}

	return 0;
}

static const enum power_supply_property sc8280xp_wls_props[] = {
	POWER_SUPPLY_PROP_ONLINE,
};

static const struct power_supply_desc sc8280xp_wls_psy_desc = {
	.name = "qcom-battmgr-wls",
	.type = POWER_SUPPLY_TYPE_WIRELESS,
	.properties = sc8280xp_wls_props,
	.num_properties = ARRAY_SIZE(sc8280xp_wls_props),
	.get_property = qcom_battmgr_wls_get_property,
};

static const enum power_supply_property sm8350_wls_props[] = {
	POWER_SUPPLY_PROP_ONLINE,
	POWER_SUPPLY_PROP_VOLTAGE_NOW,
	POWER_SUPPLY_PROP_VOLTAGE_MAX,
	POWER_SUPPLY_PROP_CURRENT_NOW,
	POWER_SUPPLY_PROP_CURRENT_MAX,
};

static const struct power_supply_desc sm8350_wls_psy_desc = {
	.name = "qcom-battmgr-wls",
	.type = POWER_SUPPLY_TYPE_WIRELESS,
	.properties = sm8350_wls_props,
	.num_properties = ARRAY_SIZE(sm8350_wls_props),
	.get_property = qcom_battmgr_wls_get_property,
};

static void qcom_battmgr_notification(struct qcom_battmgr *battmgr,
				      const struct qcom_battmgr_message *msg,
				      int len)
{
	size_t payload_len = len - sizeof(struct pmic_glink_hdr);
	unsigned int notification;

	if (payload_len != sizeof(msg->notification)) {
		dev_warn(battmgr->dev, "ignoring notification with invalid length\n");
		return;
	}

	notification = le32_to_cpu(msg->notification);
	notification &= 0xff;
	switch (notification) {
	case NOTIF_BAT_INFO:
		battmgr->info.valid = false;
		fallthrough;
	case NOTIF_BAT_STATUS:
	case NOTIF_BAT_PROPERTY:
	case NOTIF_BAT_CHARGING_STATE:
		power_supply_changed(battmgr->bat_psy);
		break;
	case NOTIF_USB_PROPERTY:
	case NOTIF_OPLUS_USB_OTG_ENABLE:
	case NOTIF_OPLUS_USB_OTG_DISABLE:
	case NOTIF_OPLUS_CC_STATE:
		if (battmgr->has_oplus_chg_ctl)
			schedule_work(&battmgr->otg_vbus_work);
		power_supply_changed(battmgr->usb_psy);
		break;
	case NOTIF_WLS_PROPERTY:
		power_supply_changed(battmgr->wls_psy);
		break;
	default:
		if (battmgr->has_oplus_chg_ctl)
			dev_info_once(battmgr->dev,
				      "ignoring unknown Oplus notification: %#x\n",
				      notification);
		else
			dev_err(battmgr->dev, "unknown notification: %#x\n",
				notification);
		break;
	}
}

static void qcom_battmgr_sc8280xp_strcpy(char *dest, const char *src)
{
	size_t len = src[0];

	/* Some firmware versions return Pascal-style strings */
	if (len < BATTMGR_STRING_LEN && len == strnlen(src + 1, BATTMGR_STRING_LEN - 1)) {
		memcpy(dest, src + 1, len);
		dest[len] = '\0';
	} else {
		strscpy(dest, src, BATTMGR_STRING_LEN);
	}
}

static unsigned int qcom_battmgr_sc8280xp_parse_technology(const char *chemistry)
{
	if ((!strncmp(chemistry, "LIO", 3)) ||
	    (!strncmp(chemistry, "OOI", 3)))
		return POWER_SUPPLY_TECHNOLOGY_LION;
	if (!strncmp(chemistry, "LIP", 3) ||
	    !strncmp(chemistry, "LiP", 3))
		return POWER_SUPPLY_TECHNOLOGY_LIPO;

	pr_err("Unknown battery technology '%s'\n", chemistry);
	return POWER_SUPPLY_TECHNOLOGY_UNKNOWN;
}

static unsigned int qcom_battmgr_sc8280xp_convert_temp(unsigned int temperature)
{
	return DIV_ROUND_CLOSEST(temperature, 10);
}

static void qcom_battmgr_sc8280xp_callback(struct qcom_battmgr *battmgr,
					   const struct qcom_battmgr_message *resp,
					   size_t len)
{
	unsigned int opcode = le32_to_cpu(resp->hdr.opcode);
	unsigned int source;
	unsigned int state;
	size_t payload_len = len - sizeof(struct pmic_glink_hdr);

	if (payload_len < sizeof(__le32)) {
		dev_warn(battmgr->dev, "invalid payload length for %#x: %zd\n",
			 opcode, len);
		return;
	}

	switch (opcode) {
	case BATTMGR_REQUEST_NOTIFICATION:
		battmgr->error = 0;
		break;
	case BATTMGR_BAT_INFO:
		/* some firmware versions report an extra __le32 at the end of the payload */
		if (payload_len != sizeof(resp->info) &&
		    payload_len != (sizeof(resp->info) + sizeof(__le32))) {
			dev_warn(battmgr->dev,
				 "invalid payload length for battery information request: %zd\n",
				 payload_len);
			battmgr->error = -ENODATA;
			return;
		}

		battmgr->unit = le32_to_cpu(resp->info.power_unit);

		battmgr->info.present = true;
		battmgr->info.design_capacity = le32_to_cpu(resp->info.design_capacity) * 1000;
		battmgr->info.last_full_capacity = le32_to_cpu(resp->info.last_full_capacity) * 1000;
		battmgr->info.voltage_max_design = le32_to_cpu(resp->info.design_voltage) * 1000;
		battmgr->info.capacity_low = le32_to_cpu(resp->info.capacity_low) * 1000;
		battmgr->info.cycle_count = le32_to_cpu(resp->info.cycle_count);
		qcom_battmgr_sc8280xp_strcpy(battmgr->info.model_number, resp->info.model_number);
		qcom_battmgr_sc8280xp_strcpy(battmgr->info.serial_number, resp->info.serial_number);
		battmgr->info.technology = qcom_battmgr_sc8280xp_parse_technology(resp->info.battery_chemistry);
		qcom_battmgr_sc8280xp_strcpy(battmgr->info.oem_info, resp->info.oem_info);
		battmgr->info.day = resp->info.day;
		battmgr->info.month = resp->info.month;
		battmgr->info.year = le16_to_cpu(resp->info.year);
		break;
	case BATTMGR_BAT_STATUS:
		if (payload_len != sizeof(resp->status)) {
			dev_warn(battmgr->dev,
				 "invalid payload length for battery status request: %zd\n",
				 payload_len);
			battmgr->error = -ENODATA;
			return;
		}

		state = le32_to_cpu(resp->status.battery_state);
		if (state & BIT(0))
			battmgr->status.status = POWER_SUPPLY_STATUS_DISCHARGING;
		else if (state & BIT(1))
			battmgr->status.status = POWER_SUPPLY_STATUS_CHARGING;
		else
			battmgr->status.status = POWER_SUPPLY_STATUS_NOT_CHARGING;

		battmgr->status.capacity = le32_to_cpu(resp->status.capacity) * 1000;
		battmgr->status.power_now = le32_to_cpu(resp->status.rate) * 1000;
		battmgr->status.voltage_now = le32_to_cpu(resp->status.battery_voltage) * 1000;
		battmgr->status.temperature = qcom_battmgr_sc8280xp_convert_temp(le32_to_cpu(resp->status.temperature));

		source = le32_to_cpu(resp->status.charging_source);
		battmgr->ac.online = source == BATTMGR_CHARGING_SOURCE_AC;
		battmgr->usb.online = source == BATTMGR_CHARGING_SOURCE_USB;
		battmgr->wireless.online = source == BATTMGR_CHARGING_SOURCE_WIRELESS;
		if (battmgr->info.last_full_capacity != 0) {
			/*
			 * 100 * battmgr->status.capacity can overflow a 32bit
			 * unsigned integer. FW readings are in m{W/A}h, which
			 * are multiplied by 1000 converting them to u{W/A}h,
			 * the format the power_supply API expects.
			 * To avoid overflow use the original value for dividend
			 * and convert the divider back to m{W/A}h, which can be
			 * done without any loss of precision.
			 */
			battmgr->status.percent =
				(100 * le32_to_cpu(resp->status.capacity)) /
				(battmgr->info.last_full_capacity / 1000);
		} else {
			/*
			 * Let the sysfs handler know no data is available at
			 * this time.
			 */
			battmgr->status.percent = (unsigned int)-1;
		}
		break;
	case BATTMGR_BAT_DISCHARGE_TIME:
		battmgr->status.discharge_time = le32_to_cpu(resp->time);
		break;
	case BATTMGR_BAT_CHARGE_TIME:
		battmgr->status.charge_time = le32_to_cpu(resp->time);
		break;
	case BATTMGR_CHG_CTRL_LIMIT_EN:
		battmgr->error = 0;
		break;
	default:
		dev_warn(battmgr->dev, "unknown message %#x\n", opcode);
		break;
	}

	complete(&battmgr->ack);
}

static void qcom_battmgr_sm8350_callback(struct qcom_battmgr *battmgr,
					 const struct qcom_battmgr_message *resp,
					 size_t len)
{
	unsigned int property;
	unsigned int opcode = le32_to_cpu(resp->hdr.opcode);
	size_t payload_len = len - sizeof(struct pmic_glink_hdr);
	unsigned int val;

	if (payload_len < sizeof(__le32)) {
		dev_warn(battmgr->dev, "invalid payload length for %#x: %zd\n",
			 opcode, len);
		return;
	}

	switch (opcode) {
	case BATTMGR_BAT_PROPERTY_GET:
		property = le32_to_cpu(resp->intval.property);
		if (property == BATT_MODEL_NAME) {
			if (payload_len != sizeof(resp->strval)) {
				dev_warn(battmgr->dev,
					 "invalid payload length for BATT_MODEL_NAME request: %zd\n",
					 payload_len);
				battmgr->error = -ENODATA;
				return;
			}
		} else {
			if (payload_len != sizeof(resp->intval)) {
				dev_warn(battmgr->dev,
					 "invalid payload length for %#x request: %zd\n",
					 property, payload_len);
				battmgr->error = -ENODATA;
				return;
			}

			battmgr->error = le32_to_cpu(resp->intval.result);
			if (battmgr->error)
				goto out_complete;
		}

		switch (property) {
		case BATT_STATUS:
			battmgr->status.status = le32_to_cpu(resp->intval.value);
			break;
		case BATT_HEALTH:
			battmgr->status.health = le32_to_cpu(resp->intval.value);
			break;
		case BATT_PRESENT:
			battmgr->info.present = le32_to_cpu(resp->intval.value);
			break;
		case BATT_CHG_TYPE:
			battmgr->info.charge_type = le32_to_cpu(resp->intval.value);
			break;
		case BATT_CAPACITY:
			battmgr->status.percent = le32_to_cpu(resp->intval.value) / 100;
			break;
		case BATT_SOH:
			battmgr->status.soh_percent = le32_to_cpu(resp->intval.value);
			break;
		case BATT_VOLT_OCV:
			battmgr->status.voltage_ocv =
				le32_to_cpu(resp->intval.value) * battmgr->batt_cell_count;
			break;
		case BATT_VOLT_NOW:
			battmgr->status.voltage_now =
				le32_to_cpu(resp->intval.value) * battmgr->batt_cell_count;
			break;
		case BATT_VOLT_MAX:
			battmgr->info.voltage_max = le32_to_cpu(resp->intval.value);
			break;
		case BATT_CURR_NOW:
			battmgr->status.current_now = le32_to_cpu(resp->intval.value);
			if (battmgr->has_oplus_chg_ctl)
				/*
				 * Oplus bq27541/charger_pd reports negative current
				 * when charging; invert to Linux power_supply sign.
				 */
				battmgr->status.current_now = -battmgr->status.current_now;
			break;
		case BATT_TEMP:
			val = le32_to_cpu(resp->intval.value);
			battmgr->status.temperature = DIV_ROUND_CLOSEST(val, 10);
			break;
		case BATT_TECHNOLOGY:
			battmgr->info.technology = le32_to_cpu(resp->intval.value);
			break;
		case BATT_CHG_COUNTER:
			battmgr->info.charge_count = le32_to_cpu(resp->intval.value);
			break;
		case BATT_CYCLE_COUNT:
			battmgr->info.cycle_count = le32_to_cpu(resp->intval.value);
			break;
		case BATT_CHG_FULL_DESIGN:
			battmgr->info.design_capacity = le32_to_cpu(resp->intval.value);
			break;
		case BATT_CHG_FULL:
			battmgr->info.last_full_capacity = le32_to_cpu(resp->intval.value);
			break;
		case BATT_MODEL_NAME:
			strscpy(battmgr->info.model_number, resp->strval.model, BATTMGR_STRING_LEN);
			break;
		case BATT_TTF_AVG:
			battmgr->status.charge_time = le32_to_cpu(resp->intval.value);
			break;
		case BATT_TTE_AVG:
			battmgr->status.discharge_time = le32_to_cpu(resp->intval.value);
			break;
		case BATT_RESISTANCE:
			battmgr->status.resistance = le32_to_cpu(resp->intval.value);
			break;
		case BATT_POWER_NOW:
			battmgr->status.power_now = le32_to_cpu(resp->intval.value);
			break;
		case BATT_CHG_CTRL_START_THR:
			battmgr->info.charge_ctrl_start = le32_to_cpu(resp->intval.value);
			break;
		case BATT_CHG_CTRL_END_THR:
			battmgr->info.charge_ctrl_end = le32_to_cpu(resp->intval.value);
			break;
		default:
			dev_warn(battmgr->dev, "unknown property %#x\n", property);
			break;
		}
		break;
	case BATTMGR_BAT_PROPERTY_SET:
	case BATTMGR_USB_PROPERTY_SET:
		property = le32_to_cpu(resp->intval.property);
		if (payload_len != sizeof(resp->intval)) {
			dev_warn(battmgr->dev,
				 "invalid payload length for %#x set: %zd\n",
				 property, payload_len);
			battmgr->error = -ENODATA;
			return;
		}

		battmgr->error = le32_to_cpu(resp->intval.result);
		break;
	case BATTMGR_USB_PROPERTY_GET:
		property = le32_to_cpu(resp->intval.property);
		if (payload_len != sizeof(resp->intval)) {
			dev_warn(battmgr->dev,
				 "invalid payload length for %#x request: %zd\n",
				 property, payload_len);
			battmgr->error = -ENODATA;
			return;
		}

		battmgr->error = le32_to_cpu(resp->intval.result);
		if (battmgr->error)
			goto out_complete;

		switch (property) {
		case USB_ONLINE:
			battmgr->usb.online = le32_to_cpu(resp->intval.value);
			break;
		case USB_VOLT_NOW:
			battmgr->usb.voltage_now = le32_to_cpu(resp->intval.value);
			break;
		case USB_VOLT_MAX:
			battmgr->usb.voltage_max = le32_to_cpu(resp->intval.value);
			break;
		case USB_CURR_NOW:
			battmgr->usb.current_now = le32_to_cpu(resp->intval.value);
			break;
		case USB_CURR_MAX:
			battmgr->usb.current_max = le32_to_cpu(resp->intval.value);
			break;
		case USB_INPUT_CURR_LIMIT:
			battmgr->usb.current_limit = le32_to_cpu(resp->intval.value);
			break;
		case USB_TYPE:
			battmgr->usb.usb_type = le32_to_cpu(resp->intval.value);
			break;
		case USB_ADAP_TYPE: {
			u32 adap_type = le32_to_cpu(resp->intval.value);

			if (adap_type <= POWER_SUPPLY_USB_TYPE_PD_PPS)
				battmgr->usb.usb_type = adap_type;
			else if (adap_type == 9)
				battmgr->usb.usb_type = POWER_SUPPLY_USB_TYPE_APPLE_BRICK_ID;
			else if (adap_type >= 10 && adap_type <= 12)
				battmgr->usb.usb_type = POWER_SUPPLY_USB_TYPE_DCP;
			else if (adap_type == 13)
				battmgr->usb.usb_type = POWER_SUPPLY_USB_TYPE_SDP;
			else
				battmgr->usb.usb_type = POWER_SUPPLY_USB_TYPE_UNKNOWN;
			break;
		}
		default:
			dev_warn(battmgr->dev, "unknown property %#x\n", property);
			break;
		}
		break;
	case BATTMGR_WLS_PROPERTY_GET:
		property = le32_to_cpu(resp->intval.property);
		if (payload_len != sizeof(resp->intval)) {
			dev_warn(battmgr->dev,
				 "invalid payload length for %#x request: %zd\n",
				 property, payload_len);
			battmgr->error = -ENODATA;
			return;
		}

		battmgr->error = le32_to_cpu(resp->intval.result);
		if (battmgr->error)
			goto out_complete;

		switch (property) {
		case WLS_ONLINE:
			battmgr->wireless.online = le32_to_cpu(resp->intval.value);
			break;
		case WLS_VOLT_NOW:
			battmgr->wireless.voltage_now = le32_to_cpu(resp->intval.value);
			break;
		case WLS_VOLT_MAX:
			battmgr->wireless.voltage_max = le32_to_cpu(resp->intval.value);
			break;
		case WLS_CURR_NOW:
			battmgr->wireless.current_now = le32_to_cpu(resp->intval.value);
			break;
		case WLS_CURR_MAX:
			battmgr->wireless.current_max = le32_to_cpu(resp->intval.value);
			break;
		default:
			dev_warn(battmgr->dev, "unknown property %#x\n", property);
			break;
		}
		break;
	case BATTMGR_REQUEST_NOTIFICATION:
	case BATTMGR_CHG_CTRL_LIMIT_EN:
		battmgr->error = 0;
		break;
	default:
		dev_warn(battmgr->dev, "unknown message %#x\n", opcode);
		break;
	}

out_complete:
	complete(&battmgr->ack);
}

static void qcom_battmgr_callback(const void *data, size_t len, void *priv)
{
	const struct pmic_glink_hdr *hdr = data;
	struct qcom_battmgr *battmgr = priv;
	unsigned int opcode = le32_to_cpu(hdr->opcode);

	if (opcode == BATTMGR_NOTIFICATION)
		qcom_battmgr_notification(battmgr, data, len);
	else if (battmgr->variant == QCOM_BATTMGR_SC8280XP ||
		 battmgr->variant == QCOM_BATTMGR_X1E80100)
		qcom_battmgr_sc8280xp_callback(battmgr, data, len);
	else
		qcom_battmgr_sm8350_callback(battmgr, data, len);
}

#ifdef CONFIG_THERMAL
static int qcom_battmgr_read_temp(struct thermal_zone_device *tzd, int *temp)
{
	struct qcom_battmgr *battmgr = thermal_zone_device_priv(tzd);
	union power_supply_propval val;
	int ret;

	ret = power_supply_get_property(battmgr->bat_psy,
					POWER_SUPPLY_PROP_TEMP, &val);
	if (ret)
		return ret;

	/* Convert tenths of degree Celsius to millidegree Celsius. */
	*temp = val.intval * 100;

	return 0;
}

static const struct thermal_zone_device_ops qcom_battmgr_tzd_ops = {
	.get_temp = qcom_battmgr_read_temp,
};

static void qcom_battmgr_register_thermal(struct qcom_battmgr *battmgr)
{
	struct thermal_zone_params tzp = {
		.no_hwmon = IS_ENABLED(CONFIG_POWER_SUPPLY_HWMON),
	};
	struct thermal_zone_device *tzd;
	int ret;

	if (battmgr->bat_tzd)
		return;

	tzd = thermal_tripless_zone_device_register(battmgr->bat_psy->desc->name,
						    battmgr,
						    &qcom_battmgr_tzd_ops,
						    &tzp);
	if (IS_ERR(tzd)) {
		dev_warn(battmgr->dev,
			 "failed to register battery thermal zone: %ld\n",
			 PTR_ERR(tzd));
		return;
	}

	ret = thermal_zone_device_enable(tzd);
	if (ret) {
		dev_warn(battmgr->dev,
			 "failed to enable battery thermal zone: %d\n", ret);
		thermal_zone_device_unregister(tzd);
		return;
	}

	battmgr->bat_tzd = tzd;
}

static void qcom_battmgr_unregister_thermal(void *data)
{
	struct qcom_battmgr *battmgr = data;

	if (!battmgr->bat_tzd)
		return;

	thermal_zone_device_unregister(battmgr->bat_tzd);
	battmgr->bat_tzd = NULL;
}
#else
static void qcom_battmgr_register_thermal(struct qcom_battmgr *battmgr)
{
}

static void qcom_battmgr_unregister_thermal(void *data)
{
}
#endif

static struct power_supply *qcom_battmgr_find_ucsi_psy(struct qcom_battmgr *battmgr)
{
	char name[64];
	unsigned long flags;

	spin_lock_irqsave(&battmgr->otg_lock, flags);
	strscpy(name, battmgr->ucsi_psy_name[0] ?
		battmgr->ucsi_psy_name : "ucsi-source-psy-pmic_glink.ucsi.01",
		sizeof(name));
	spin_unlock_irqrestore(&battmgr->otg_lock, flags);

	return power_supply_get_by_name(name);
}

static int qcom_battmgr_oplus_set_pd_icl(struct qcom_battmgr *battmgr,
				       u32 target_icl_ua, u32 aicl_uv)
{
	static const u32 icl_steps_ua[] = {
		500000, 900000, 1200000, 1350000, 1500000, 1750000, 2000000,
	};
	u32 prev_ua = 0;
	int ret = 0;
	size_t i;

	for (i = 0; i < ARRAY_SIZE(icl_steps_ua); i++) {
		u32 step_ua = icl_steps_ua[i];

		if (step_ua > target_icl_ua)
			break;

		ret = qcom_battmgr_request_property(battmgr,
						    BATTMGR_USB_PROPERTY_SET,
						    USB_INPUT_CURR_LIMIT,
						    step_ua);
		if (ret)
			return ret;

		mutex_unlock(&battmgr->lock);
		usleep_range(50000, 55000);
		mutex_lock(&battmgr->lock);
		if (!battmgr->service_up)
			return -ENODEV;

		ret = qcom_battmgr_request_property(battmgr,
						    BATTMGR_USB_PROPERTY_GET,
						    USB_VOLT_NOW, 0);
		if (ret)
			return ret;

		if (battmgr->usb.voltage_now < aicl_uv) {
			if (prev_ua)
				qcom_battmgr_request_property(battmgr,
							      BATTMGR_USB_PROPERTY_SET,
							      USB_INPUT_CURR_LIMIT,
							      prev_ua);
			break;
		}
		prev_ua = step_ua;
	}

	return 0;
}

static void qcom_battmgr_oplus_reset_pd_attempts(struct qcom_battmgr *battmgr)
{
	cancel_delayed_work(&battmgr->pd_retry_work);
	battmgr->pd_9v_attempts = 0;
	battmgr->pd_9v_curr_retries = 0;
	battmgr->pd_9v_wait_curr = false;
	battmgr->pd_9v_retry_after = 0;
}

static bool qcom_battmgr_ucsi_contract_changed(
	const struct qcom_battmgr_ucsi_contract *old_c,
	const struct qcom_battmgr_ucsi_contract *new_c)
{
	if (!new_c->valid)
		return false;
	if (!old_c->valid)
		return true;

	return old_c->usb_type != new_c->usb_type ||
	       old_c->voltage_min != new_c->voltage_min ||
	       old_c->voltage_max != new_c->voltage_max ||
	       old_c->voltage_now != new_c->voltage_now ||
	       old_c->current_max != new_c->current_max ||
	       old_c->current_now != new_c->current_now;
}

static void qcom_battmgr_oplus_read_ucsi_contract(
	struct power_supply *psy, struct qcom_battmgr_ucsi_contract *c)
{
	union power_supply_propval val;

	memset(c, 0, sizeof(*c));
	if (!psy)
		return;

	if (!power_supply_get_property(psy, POWER_SUPPLY_PROP_USB_TYPE, &val))
		c->usb_type = val.intval;
	else
		return;

	if (!power_supply_get_property(psy, POWER_SUPPLY_PROP_VOLTAGE_MIN, &val))
		c->voltage_min = val.intval;
	if (!power_supply_get_property(psy, POWER_SUPPLY_PROP_VOLTAGE_MAX, &val))
		c->voltage_max = val.intval;
	if (!power_supply_get_property(psy, POWER_SUPPLY_PROP_VOLTAGE_NOW, &val))
		c->voltage_now = val.intval;
	if (!power_supply_get_property(psy, POWER_SUPPLY_PROP_CURRENT_MAX, &val))
		c->current_max = val.intval;
	if (!power_supply_get_property(psy, POWER_SUPPLY_PROP_CURRENT_NOW, &val))
		c->current_now = val.intval;

	c->valid = true;
}

static void qcom_battmgr_oplus_defer_pd_curr(struct qcom_battmgr *battmgr,
					     int ret)
{
	if (battmgr->pd_9v_curr_retries >= BATT_OPLUS_PD_SETTLE_RETRIES) {
		battmgr->pd_9v_wait_curr = false;
		battmgr->pd_9v_attempts = BATT_OPLUS_PD_MAX_ATTEMPTS;
		battmgr->pd_9v_retry_after = 0;
		dev_info(battmgr->dev,
			 "Oplus PD current_max unavailable (%u uA, ret=%d); keeping default FCC/ICL\n",
			 battmgr->usb.current_max, ret);
		return;
	}

	if (!battmgr->pd_9v_curr_retries)
		dev_info(battmgr->dev,
			 "Oplus PD current_max settling (%u uA); retrying 9V setup\n",
			 battmgr->usb.current_max);

	battmgr->pd_9v_wait_curr = true;
	battmgr->pd_9v_curr_retries++;
	schedule_delayed_work(&battmgr->pd_retry_work,
			      BATT_OPLUS_PD_SETTLE_DELAY);
}

static void qcom_battmgr_oplus_configure_pd(struct qcom_battmgr *battmgr,
					    bool is_pd)
{
	u32 target_icl_ua = BATT_OPLUS_PD_ICL_UA;
	u32 fcc_ma = BATT_OPLUS_PD_FCC_MA;
	bool was_waiting = false;
	int attempt;
	int ret;

	if (!is_pd) {
		if (battmgr->pd_9v_confirmed)
			qcom_battmgr_request_property(battmgr,
						      BATTMGR_BAT_PROPERTY_SET,
						      BATT_OPLUS_FCC,
						      BATT_OPLUS_DEFAULT_FCC_MA);
		qcom_battmgr_oplus_reset_pd_attempts(battmgr);
		battmgr->pd_9v_confirmed = false;
		battmgr->ucsi_contract.valid = false;
		return;
	}

	if (battmgr->pd_9v_confirmed) {
		ret = qcom_battmgr_request_property(battmgr,
						    BATTMGR_USB_PROPERTY_GET,
						    USB_VOLT_NOW, 0);
		if (!ret && battmgr->usb.voltage_now >= BATT_OPLUS_AICL_9V_UV)
			return;

		dev_info(battmgr->dev,
			 "Oplus PD 9V lost (vbus=%u uV, ret=%d); restoring default FCC/ICL\n",
			 battmgr->usb.voltage_now, ret);
		qcom_battmgr_request_property(battmgr, BATTMGR_BAT_PROPERTY_SET,
					      BATT_OPLUS_FCC,
					      BATT_OPLUS_DEFAULT_FCC_MA);
		qcom_battmgr_request_property(battmgr, BATTMGR_USB_PROPERTY_SET,
					      USB_INPUT_CURR_LIMIT,
					      BATT_OPLUS_DEFAULT_FCC_MA * 1000);
		battmgr->pd_9v_confirmed = false;
		if (!battmgr->service_up ||
		    battmgr->pd_9v_attempts >= BATT_OPLUS_PD_MAX_ATTEMPTS)
			return;
	} else {
		if (battmgr->pd_9v_retry_after &&
		    time_before(jiffies, battmgr->pd_9v_retry_after))
			return;
		battmgr->pd_9v_retry_after = 0;

		was_waiting = battmgr->pd_9v_wait_curr;
		if (was_waiting) {
			ret = qcom_battmgr_request_property(battmgr,
							    BATTMGR_USB_PROPERTY_GET,
							    USB_CURR_MAX, 0);
			if (!ret &&
			    battmgr->usb.current_max < BATT_OPLUS_PD_CURR_MIN_UA) {
				if (!delayed_work_pending(&battmgr->pd_retry_work))
					qcom_battmgr_oplus_defer_pd_curr(battmgr,
									 ret);
				return;
			}
			battmgr->pd_9v_wait_curr = false;
			cancel_delayed_work(&battmgr->pd_retry_work);
		}
		if (battmgr->pd_9v_attempts >= BATT_OPLUS_PD_MAX_ATTEMPTS)
			return;
	}

	battmgr->pd_9v_attempts++;
	ret = qcom_battmgr_request_property(battmgr, BATTMGR_BAT_PROPERTY_SET,
					    BATT_OPLUS_SET_PDO,
					    BATT_OPLUS_PDO_9V_MV);
	if (ret) {
		if (battmgr->pd_9v_attempts < BATT_OPLUS_PD_MAX_ATTEMPTS) {
			battmgr->pd_9v_retry_after =
				jiffies + BATT_OPLUS_PD_FAIL_BACKOFF;
			mod_delayed_work(system_percpu_wq,
					 &battmgr->pd_retry_work,
					 BATT_OPLUS_PD_FAIL_BACKOFF);
			dev_warn(battmgr->dev,
				 "failed to request Oplus PD 9V: %d (attempt %u/%u; backoff %u ms)\n",
				 ret, battmgr->pd_9v_attempts,
				 BATT_OPLUS_PD_MAX_ATTEMPTS,
				 jiffies_to_msecs(BATT_OPLUS_PD_FAIL_BACKOFF));
		} else {
			battmgr->pd_9v_retry_after = 0;
			cancel_delayed_work(&battmgr->pd_retry_work);
			dev_warn(battmgr->dev,
				 "failed to request Oplus PD 9V: %d (attempt %u/%u; waiting for UCSI contract change)\n",
				 ret, battmgr->pd_9v_attempts,
				 BATT_OPLUS_PD_MAX_ATTEMPTS);
		}
		return;
	}

	ret = qcom_battmgr_request_property(battmgr, BATTMGR_USB_PROPERTY_GET,
					    USB_VOLT_NOW, 0);
	for (attempt = 0; attempt < 2; attempt++) {
		if (!ret && battmgr->usb.voltage_now >= BATT_OPLUS_AICL_9V_UV)
			break;

		mutex_unlock(&battmgr->lock);
		msleep(300);
		mutex_lock(&battmgr->lock);
		if (!battmgr->service_up)
			return;

		ret = qcom_battmgr_request_property(battmgr,
						    BATTMGR_USB_PROPERTY_GET,
						    USB_VOLT_NOW, 0);
	}

	if (ret || battmgr->usb.voltage_now < BATT_OPLUS_AICL_9V_UV) {
		dev_info(battmgr->dev,
			 "Oplus PD 9V contract not confirmed (vbus=%u uV, ret=%d); keeping default FCC/ICL\n",
			 battmgr->usb.voltage_now, ret);
		return;
	}

	ret = qcom_battmgr_request_property(battmgr, BATTMGR_USB_PROPERTY_GET,
					    USB_CURR_MAX, 0);
	if (!ret && battmgr->usb.current_max < BATT_OPLUS_PD_CURR_MIN_UA) {
		if (battmgr->pd_9v_attempts)
			battmgr->pd_9v_attempts--;
		qcom_battmgr_oplus_defer_pd_curr(battmgr, ret);
		return;
	}
	if (ret) {
		dev_info(battmgr->dev,
			 "Oplus PD current_max unavailable (%u uA, ret=%d); keeping default FCC/ICL\n",
			 battmgr->usb.current_max, ret);
		return;
	}
	target_icl_ua = min_t(u32, target_icl_ua, battmgr->usb.current_max);

	ret = qcom_battmgr_request_property(battmgr, BATTMGR_BAT_PROPERTY_GET,
					    BATT_TEMP, 0);
	if (ret) {
		dev_warn(battmgr->dev,
			 "failed to read battery temp (%d); keeping default FCC/ICL\n",
			 ret);
		return;
	}
	if (battmgr->status.temperature >= BATT_OPLUS_WARM_TEMP_TENTHS_C)
		fcc_ma = BATT_OPLUS_PD_WARM_FCC_MA;
	else if (battmgr->status.temperature < BATT_OPLUS_COOL_TEMP_TENTHS_C)
		fcc_ma = BATT_OPLUS_DEFAULT_FCC_MA;

	ret = qcom_battmgr_request_property(battmgr, BATTMGR_BAT_PROPERTY_SET,
					    BATT_OPLUS_FCC, fcc_ma);
	if (ret) {
		dev_warn(battmgr->dev, "failed to set Oplus PD FCC (%u mA): %d\n",
			 fcc_ma, ret);
		return;
	}
	battmgr->pd_9v_confirmed = true;
	battmgr->pd_9v_curr_retries = 0;
	battmgr->pd_9v_wait_curr = false;

	ret = qcom_battmgr_oplus_set_pd_icl(battmgr, target_icl_ua,
					    BATT_OPLUS_AICL_9V_UV);
	if (ret)
		dev_warn(battmgr->dev, "failed to set Oplus PD ICL (%u uA): %d\n",
			 target_icl_ua, ret);
	else
		dev_info(battmgr->dev,
			 "Oplus PD 9V confirmed (vbus=%u uV, fcc=%u mA, icl=%u uA)\n",
			 battmgr->usb.voltage_now, fcc_ma, target_icl_ua);
}

static void qcom_battmgr_otg_vbus_worker(struct work_struct *work)
{
	struct qcom_battmgr *battmgr =
		container_of(work, struct qcom_battmgr, otg_vbus_work);
	struct power_supply *psy;
	struct qcom_battmgr_ucsi_contract contract = {};
	union power_supply_propval val;
	bool want_vbus = false;
	bool ucsi_pd = false;
	bool is_pd = false;
	bool changed = false;
	int ret;

	if (!battmgr->service_up || !battmgr->has_oplus_chg_ctl)
		return;

	psy = qcom_battmgr_find_ucsi_psy(battmgr);
	if (psy) {
		ret = power_supply_get_property(psy, POWER_SUPPLY_PROP_STATUS,
						&val);
		if (!ret)
			want_vbus = (val.intval == POWER_SUPPLY_STATUS_DISCHARGING);
		if (!want_vbus) {
			qcom_battmgr_oplus_read_ucsi_contract(psy, &contract);
			if (contract.valid)
				ucsi_pd = contract.usb_type == POWER_SUPPLY_USB_TYPE_PD ||
					  contract.usb_type == POWER_SUPPLY_USB_TYPE_PD_DRP ||
					  contract.usb_type == POWER_SUPPLY_USB_TYPE_PD_PPS;
		}
		power_supply_put(psy);
	}

	mutex_lock(&battmgr->lock);
	if (battmgr->service_up && want_vbus != battmgr->otg_vbus_enabled) {
		ret = qcom_battmgr_request_property(battmgr,
						    BATTMGR_USB_PROPERTY_SET,
						    USB_OPLUS_OTG_VBUS_ENABLE,
						    want_vbus ? 1 : 0);
		if (ret)
			dev_warn(battmgr->dev,
				 "failed to set Oplus OTG VBUS (%d): %d\n",
				 want_vbus, ret);
		else
			battmgr->otg_vbus_enabled = want_vbus;
	}
	if (contract.valid &&
	    qcom_battmgr_ucsi_contract_changed(&battmgr->ucsi_contract,
					       &contract)) {
		bool had_prev = battmgr->ucsi_contract.valid;

		battmgr->ucsi_contract = contract;
		if (had_prev && !battmgr->pd_9v_confirmed &&
		    (battmgr->pd_9v_attempts || battmgr->pd_9v_retry_after ||
		     battmgr->pd_9v_wait_curr)) {
			dev_info(battmgr->dev,
				 "UCSI contract changed (type=%d vmin=%d vmax=%d vnow=%d cmax=%d cnow=%d); re-arming Oplus PD 9V\n",
				 contract.usb_type, contract.voltage_min,
				 contract.voltage_max, contract.voltage_now,
				 contract.current_max, contract.current_now);
			qcom_battmgr_oplus_reset_pd_attempts(battmgr);
		}
	} else if (want_vbus) {
		battmgr->ucsi_contract.valid = false;
	}
	if (battmgr->service_up && !want_vbus) {
		ret = qcom_battmgr_request_property(battmgr,
						    BATTMGR_USB_PROPERTY_GET,
						    USB_ONLINE, 0);
		if (!ret && battmgr->usb.online) {
			ret = qcom_battmgr_request_property(battmgr,
							    BATTMGR_USB_PROPERTY_GET,
							    USB_ADAP_TYPE, 0);
			if (!ret)
				is_pd = battmgr->usb.usb_type == POWER_SUPPLY_USB_TYPE_PD ||
					battmgr->usb.usb_type == POWER_SUPPLY_USB_TYPE_PD_DRP ||
					battmgr->usb.usb_type == POWER_SUPPLY_USB_TYPE_PD_PPS;
			if (!is_pd && ucsi_pd) {
				if (!battmgr->pd_9v_confirmed &&
				    !battmgr->pd_9v_attempts &&
				    !battmgr->pd_9v_retry_after)
					dev_info(battmgr->dev,
						 "Oplus usb_type=%u while UCSI reports PD\n",
						 battmgr->usb.usb_type);
				is_pd = true;
			}
		}
	}
	if (battmgr->service_up) {
		bool was_confirmed = battmgr->pd_9v_confirmed;

		qcom_battmgr_oplus_configure_pd(battmgr, is_pd);
		changed = (was_confirmed != battmgr->pd_9v_confirmed);
	}
	mutex_unlock(&battmgr->lock);

	if (changed) {
		power_supply_changed(battmgr->usb_psy);
		power_supply_changed(battmgr->bat_psy);
	}
}

static int qcom_battmgr_psy_notifier(struct notifier_block *nb,
				     unsigned long event, void *data)
{
	struct qcom_battmgr *battmgr =
		container_of(nb, struct qcom_battmgr, psy_nb);
	struct power_supply *psy = data;
	unsigned long flags;

	if (event != PSY_EVENT_PROP_CHANGED || !psy || !psy->desc ||
	    !psy->desc->name)
		return NOTIFY_OK;

	if (strncmp(psy->desc->name, "ucsi-source-psy-", 16))
		return NOTIFY_OK;

	spin_lock_irqsave(&battmgr->otg_lock, flags);
	strscpy(battmgr->ucsi_psy_name, psy->desc->name,
		sizeof(battmgr->ucsi_psy_name));
	spin_unlock_irqrestore(&battmgr->otg_lock, flags);

	schedule_work(&battmgr->otg_vbus_work);
	return NOTIFY_OK;
}

static void qcom_battmgr_pd_retry_worker(struct work_struct *work)
{
	struct qcom_battmgr *battmgr =
		container_of(work, struct qcom_battmgr, pd_retry_work.work);

	if (!battmgr->service_up || !battmgr->has_oplus_chg_ctl)
		return;

	schedule_work(&battmgr->otg_vbus_work);
}

static void qcom_battmgr_unreg_otg_vbus(void *data)
{
	struct qcom_battmgr *battmgr = data;

	power_supply_unreg_notifier(&battmgr->psy_nb);
	cancel_delayed_work_sync(&battmgr->pd_retry_work);
	cancel_work_sync(&battmgr->otg_vbus_work);

	mutex_lock(&battmgr->lock);
	if (battmgr->service_up && battmgr->has_oplus_chg_ctl &&
	    battmgr->otg_vbus_enabled) {
		qcom_battmgr_request_property(battmgr, BATTMGR_USB_PROPERTY_SET,
					      USB_OPLUS_OTG_VBUS_ENABLE, 0);
		battmgr->otg_vbus_enabled = false;
	}
	battmgr->service_up = false;
	mutex_unlock(&battmgr->lock);

	cancel_delayed_work_sync(&battmgr->pd_retry_work);
	cancel_work_sync(&battmgr->otg_vbus_work);
}

static void qcom_battmgr_enable_worker(struct work_struct *work)
{
	struct qcom_battmgr *battmgr = container_of(work, struct qcom_battmgr, enable_work);
	struct qcom_battmgr_enable_request req = {
		.hdr.owner = cpu_to_le32(PMIC_GLINK_OWNER_BATTMGR),
		.hdr.type = cpu_to_le32(PMIC_GLINK_NOTIFY),
		.hdr.opcode = cpu_to_le32(BATTMGR_REQUEST_NOTIFICATION),
	};
	int ret;

	mutex_lock(&battmgr->lock);
	ret = qcom_battmgr_request(battmgr, &req, sizeof(req));
	if (!ret && battmgr->has_oplus_chg_ctl) {
		int fcc_ret;
		int otg_ret;

		/*
		 * Stock Oplus SM8450 ADSP firmware boots with oplus_chg_ctl FCC
		 * latched at 0 mA until HLOS votes via BATT_OPLUS_FCC.
		 */
		fcc_ret = qcom_battmgr_request_property(battmgr,
							BATTMGR_BAT_PROPERTY_SET,
							BATT_OPLUS_FCC,
							BATT_OPLUS_DEFAULT_FCC_MA);
		if (fcc_ret)
			dev_warn(battmgr->dev, "failed to set default FCC: %d\n",
				 fcc_ret);

		/*
		 * Stock Oplus SM8450 ADSP firmware boots in Type-C sink_only
		 * mode. USB_OPLUS_OTG_SWITCH returns early when a plug/CID is
		 * already present at boot, so also set USB_OPLUS_AP_OTG_ENABLE
		 * to keep DRP enabled and enable OTG VBUS only while UCSI
		 * reports sourcing power.
		 */
		otg_ret = qcom_battmgr_request_property(battmgr,
							BATTMGR_USB_PROPERTY_SET,
							USB_OPLUS_AP_OTG_ENABLE,
							1);
		if (otg_ret)
			dev_warn(battmgr->dev,
				 "failed to enable AP OTG state: %d\n", otg_ret);

		otg_ret = qcom_battmgr_request_property(battmgr,
							BATTMGR_USB_PROPERTY_SET,
							USB_OPLUS_OTG_SWITCH,
							1);
		if (otg_ret)
			dev_warn(battmgr->dev,
				 "failed to enable Oplus OTG switch: %d\n",
				 otg_ret);
	}
	mutex_unlock(&battmgr->lock);
	if (ret) {
		dev_err(battmgr->dev, "failed to request power notifications\n");
		return;
	}

	if (battmgr->has_oplus_chg_ctl)
		schedule_work(&battmgr->otg_vbus_work);

	qcom_battmgr_register_thermal(battmgr);
	power_supply_changed(battmgr->bat_psy);
	power_supply_changed(battmgr->usb_psy);
	power_supply_changed(battmgr->wls_psy);
	if (battmgr->ac_psy)
		power_supply_changed(battmgr->ac_psy);
}

static void qcom_battmgr_pdr_notify(void *priv, int state)
{
	struct qcom_battmgr *battmgr = priv;

	if (state == SERVREG_SERVICE_STATE_UP) {
		battmgr->service_up = true;
		cancel_delayed_work(&battmgr->fallback_log_work);
		schedule_work(&battmgr->enable_work);
	} else {
		battmgr->service_up = false;
		battmgr->otg_vbus_enabled = false;
		qcom_battmgr_oplus_reset_pd_attempts(battmgr);
		battmgr->pd_9v_confirmed = false;
		battmgr->ucsi_contract.valid = false;
	}
}

static const struct of_device_id qcom_battmgr_of_variants[] = {
	{ .compatible = "qcom,glymur-pmic-glink", .data = (void *)QCOM_BATTMGR_X1E80100 },
	{ .compatible = "qcom,kaanapali-pmic-glink", .data = (void *)QCOM_BATTMGR_SM8550 },
	{ .compatible = "qcom,sc8180x-pmic-glink", .data = (void *)QCOM_BATTMGR_SC8280XP },
	{ .compatible = "qcom,sc8280xp-pmic-glink", .data = (void *)QCOM_BATTMGR_SC8280XP },
	{ .compatible = "qcom,sm8550-pmic-glink", .data = (void *)QCOM_BATTMGR_SM8550 },
	{ .compatible = "qcom,x1e80100-pmic-glink", .data = (void *)QCOM_BATTMGR_X1E80100 },
	/* Unmatched devices falls back to QCOM_BATTMGR_SM8350 */
	{}
};

static bool qcom_battmgr_has_oplus_chg_ctl(void)
{
	struct device_node *np;
	bool found = false;

	if (of_machine_is_compatible("realme,gt2pro"))
		return true;

	np = of_find_compatible_node(NULL, NULL, "oplus,common-charge");
	if (np) {
		found = of_device_is_available(np);
		of_node_put(np);
	}

	return found;
}

static unsigned int qcom_battmgr_oplus_cell_count(bool has_oplus_chg_ctl,
						  bool has_dt_cell_count,
						  u32 dt_cell_count,
						  u32 dt_vbatt_num)
{
	u32 cells;

	if (!has_oplus_chg_ctl)
		return 1;

	/*
	 * Prefer explicit qcom,battery-cell-count on the pmic-glink DT node;
	 * fall back to stock/hybrid qcom,battery_charger qcom,vbatt_num only
	 * when the standard node property is absent.
	 */
	cells = has_dt_cell_count ? dt_cell_count : dt_vbatt_num;
	if (cells == 2)
		return 2;

	return 1;
}

static unsigned int qcom_battmgr_get_cell_count(struct device *dev,
						bool has_oplus_chg_ctl)
{
	struct device_node *np;
	bool has_dt_cell_count = false;
	u32 dt_cell_count = 0;
	u32 vbatt_num = 0;

	if (!has_oplus_chg_ctl)
		return 1;

	if (dev->parent && dev->parent->of_node &&
	    !of_property_read_u32(dev->parent->of_node,
				  "qcom,battery-cell-count", &dt_cell_count)) {
		has_dt_cell_count = true;
	} else {
		np = of_find_node_by_name(NULL, "qcom,battery_charger");
		if (np) {
			if (of_property_read_u32(np, "qcom,vbatt_num", &vbatt_num))
				vbatt_num = 0;
			of_node_put(np);
		}
	}

	return qcom_battmgr_oplus_cell_count(has_oplus_chg_ctl,
					     has_dt_cell_count,
					     dt_cell_count,
					     vbatt_num);
}

static char *qcom_battmgr_battery[] = { "battery" };

static int qcom_battmgr_probe(struct auxiliary_device *adev,
			      const struct auxiliary_device_id *id)
{
	const struct power_supply_desc *psy_desc;
	struct power_supply_config psy_cfg_supply = {};
	struct power_supply_config psy_cfg = {};
	const struct of_device_id *match;
	struct qcom_battmgr *battmgr;
	struct device *dev = &adev->dev;
	int ret;

	battmgr = devm_kzalloc(dev, sizeof(*battmgr), GFP_KERNEL);
	if (!battmgr)
		return -ENOMEM;

	battmgr->dev = dev;

	psy_cfg.drv_data = battmgr;
	psy_cfg.fwnode = dev_fwnode(&adev->dev);

	psy_cfg_supply.drv_data = battmgr;
	psy_cfg_supply.fwnode = dev_fwnode(&adev->dev);
	psy_cfg_supply.supplied_to = qcom_battmgr_battery;
	psy_cfg_supply.num_supplicants = 1;

	mutex_init(&battmgr->lock);
	spin_lock_init(&battmgr->otg_lock);
	init_completion(&battmgr->ack);
	INIT_WORK(&battmgr->otg_vbus_work, qcom_battmgr_otg_vbus_worker);
	INIT_DELAYED_WORK(&battmgr->pd_retry_work, qcom_battmgr_pd_retry_worker);
	battmgr->psy_nb.notifier_call = qcom_battmgr_psy_notifier;

	match = of_match_device(qcom_battmgr_of_variants, dev->parent);
	if (match)
		battmgr->variant = (unsigned long)match->data;
	else
		battmgr->variant = QCOM_BATTMGR_SM8350;

	battmgr->has_oplus_chg_ctl = qcom_battmgr_has_oplus_chg_ctl();
	battmgr->batt_cell_count =
		qcom_battmgr_get_cell_count(dev, battmgr->has_oplus_chg_ctl);
	if (battmgr->batt_cell_count > 1)
		dev_info(dev,
			 "Oplus %uS battery pack: scaling voltage_now/voltage_ocv by %u\n",
			 battmgr->batt_cell_count, battmgr->batt_cell_count);

	ret = devm_delayed_work_autocancel(dev, &battmgr->fallback_log_work,
					   qcom_battmgr_fallback_log_worker);
	if (ret)
		return ret;

	ret = qcom_battmgr_charge_control_thresholds_init(battmgr);
	if (ret < 0)
		return dev_err_probe(dev, ret,
				     "failed to init battery charge control thresholds\n");

	battmgr->vbat_chan = qcom_battmgr_get_iio_channel(dev, "vbat");
	if (IS_ERR(battmgr->vbat_chan))
		return PTR_ERR(battmgr->vbat_chan);

	battmgr->usbin_v_chan = qcom_battmgr_get_iio_channel(dev, "usbin_v");
	if (IS_ERR(battmgr->usbin_v_chan))
		return PTR_ERR(battmgr->usbin_v_chan);

	if (battmgr->variant == QCOM_BATTMGR_X1E80100)
		psy_desc = &x1e80100_bat_psy_desc;
	else if (battmgr->variant == QCOM_BATTMGR_SC8280XP)
		psy_desc = &sc8280xp_bat_psy_desc;
	else if (battmgr->variant == QCOM_BATTMGR_SM8550) {
		battmgr->unit = QCOM_BATTMGR_UNIT_mAh;
		psy_desc = &sm8550_bat_psy_desc;
	} else {
		battmgr->unit = QCOM_BATTMGR_UNIT_mAh;
		psy_desc = &sm8350_bat_psy_desc;
	}

	/*
	 * Defer thermal zone registration until the pmic_glink charger service
	 * comes online so thermal_core does not poll and disable an offline zone
	 * while ADSP stays deferred.
	 */
	battmgr->bat_psy_desc = *psy_desc;
	battmgr->bat_psy_desc.no_thermal = true;

	battmgr->bat_psy = devm_power_supply_register(dev, &battmgr->bat_psy_desc, &psy_cfg);
	if (IS_ERR(battmgr->bat_psy))
		return dev_err_probe(dev, PTR_ERR(battmgr->bat_psy),
				     "failed to register battery power supply\n");

	if (battmgr->variant == QCOM_BATTMGR_SC8280XP ||
	    battmgr->variant == QCOM_BATTMGR_X1E80100) {
		battmgr->ac_psy = devm_power_supply_register(dev, &sc8280xp_ac_psy_desc, &psy_cfg_supply);
		if (IS_ERR(battmgr->ac_psy))
			return dev_err_probe(dev, PTR_ERR(battmgr->ac_psy),
					     "failed to register AC power supply\n");

		battmgr->usb_psy = devm_power_supply_register(dev, &sc8280xp_usb_psy_desc, &psy_cfg_supply);
		if (IS_ERR(battmgr->usb_psy))
			return dev_err_probe(dev, PTR_ERR(battmgr->usb_psy),
					     "failed to register USB power supply\n");

		battmgr->wls_psy = devm_power_supply_register(dev, &sc8280xp_wls_psy_desc, &psy_cfg_supply);
		if (IS_ERR(battmgr->wls_psy))
			return dev_err_probe(dev, PTR_ERR(battmgr->wls_psy),
					     "failed to register wireless charing power supply\n");
	} else {
		battmgr->usb_psy = devm_power_supply_register(dev, &sm8350_usb_psy_desc, &psy_cfg_supply);
		if (IS_ERR(battmgr->usb_psy))
			return dev_err_probe(dev, PTR_ERR(battmgr->usb_psy),
					     "failed to register USB power supply\n");

		battmgr->wls_psy = devm_power_supply_register(dev, &sm8350_wls_psy_desc, &psy_cfg_supply);
		if (IS_ERR(battmgr->wls_psy))
			return dev_err_probe(dev, PTR_ERR(battmgr->wls_psy),
					     "failed to register wireless charing power supply\n");
	}

	ret = devm_add_action_or_reset(dev, qcom_battmgr_unregister_thermal,
				       battmgr);
	if (ret)
		return ret;

	ret = devm_work_autocancel(dev, &battmgr->enable_work,
				   qcom_battmgr_enable_worker);
	if (ret)
		return ret;

	battmgr->client = devm_pmic_glink_client_alloc(dev, PMIC_GLINK_OWNER_BATTMGR,
						       qcom_battmgr_callback,
						       qcom_battmgr_pdr_notify,
						       battmgr);
	if (IS_ERR(battmgr->client))
		return PTR_ERR(battmgr->client);

	if (battmgr->has_oplus_chg_ctl) {
		ret = power_supply_reg_notifier(&battmgr->psy_nb);
		if (ret)
			return ret;

		ret = devm_add_action_or_reset(dev, qcom_battmgr_unreg_otg_vbus,
					       battmgr);
		if (ret)
			return ret;
	}

	pmic_glink_client_register(battmgr->client);

	return 0;
}

static const struct auxiliary_device_id qcom_battmgr_id_table[] = {
	{ .name = "pmic_glink.power-supply", },
	{},
};
MODULE_DEVICE_TABLE(auxiliary, qcom_battmgr_id_table);

static struct auxiliary_driver qcom_battmgr_driver = {
	.name = "pmic_glink_power_supply",
	.probe = qcom_battmgr_probe,
	.id_table = qcom_battmgr_id_table,
};

module_auxiliary_driver(qcom_battmgr_driver);

MODULE_DESCRIPTION("Qualcomm PMIC GLINK battery manager driver");
MODULE_IMPORT_NS("IIO_CONSUMER");
MODULE_LICENSE("GPL");

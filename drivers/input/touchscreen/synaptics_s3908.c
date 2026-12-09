// SPDX-License-Identifier: GPL-2.0-only
/*
 * Driver for Synaptics TCM Oncell Touchscreens (e.g. S3908)
 *
 * Copyright (c) 2024 Frieder Hannenheim <frieder.hannenheim@proton.me>
 * Copyright (c) 2024 Casey Connolly <kcxt@postmarketos.org>
 */

#include <linux/delay.h>
#include <linux/gpio/consumer.h>
#include <linux/i2c.h>
#include <linux/input.h>
#include <linux/input/mt.h>
#include <linux/input/touchscreen.h>
#include <linux/interrupt.h>
#include <linux/irq.h>
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/property.h>
#include <linux/regulator/consumer.h>
#include <linux/unaligned.h>

#define TCM_IDENTIFY				0x02
#define TCM_ENABLE_REPORT			0x05
#define TCM_DISABLE_REPORT			0x06
#define TCM_RUN_APPLICATION_FIRMWARE		0x14
#define TCM_GET_APPLICATION_INFO		0x20
#define TCM_GET_TOUCH_REPORT_CONFIG		0x25

#define MODE_APPLICATION			0x01

#define APP_STATUS_OK				0x00
#define APP_STATUS_BOOTING			0x01
#define APP_STATUS_UPDATING			0x02

/* status codes */
#define REPORT_IDLE				0x00
#define REPORT_OK				0x01
#define REPORT_BUSY				0x02
#define REPORT_CONTINUED_READ			0x03
#define REPORT_RECEIVE_BUFFER_OVERFLOW		0x0c
#define REPORT_PREVIOUS_COMMAND_PENDING		0x0d
#define REPORT_NOT_IMPLEMENTED			0x0e
#define REPORT_ERROR				0x0f

/* report types */
#define REPORT_IDENTIFY				0x10
#define REPORT_TOUCH				0x11
#define REPORT_DELTA				0x12
#define REPORT_RAW				0x13
#define REPORT_DEBUG				0x14
#define REPORT_LOG				0x1d
#define REPORT_TOUCH_HOLD			0x20
#define REPORT_INVALID				0xff

struct tcm_message_header {
	u8 marker;
	u8 code;
	__le16 length;
} __packed;

struct tcm_cmd {
	u8 cmd;
	__le16 length;
	u8 data[];
} __packed;

struct tcm_identification {
	struct tcm_message_header header;
	u8 version;
	u8 mode;
	char part_number[16];
	u8 build_id[4];
	u8 max_write_size[2];
} __packed;

struct tcm_app_info {
	struct tcm_message_header header;
	u8 version[2];
	__le16 status;
	u8 static_config_size[2];
	u8 dynamic_config_size[2];
	u8 app_config_start_write_block[2];
	u8 app_config_size[2];
	u8 max_touch_report_config_size[2];
	u8 max_touch_report_payload_size[2];
	char customer_config_id[16];
	__le16 max_x;
	__le16 max_y;
	u8 max_objects[2];
	u8 num_of_buttons[2];
	u8 num_of_image_rows[2];
	u8 num_of_image_cols[2];
	u8 has_hybrid_data[2];
} __packed;

#define TCM_TOUCH_END				0x00
#define TCM_TOUCH_FOREACH_ACTIVE_OBJECT		0x01
#define TCM_TOUCH_FOREACH_OBJECT		0x02
#define TCM_TOUCH_FOREACH_END			0x03
#define TCM_TOUCH_PAD_TO_NEXT_BYTE		0x04
#define TCM_TOUCH_OBJECT_N_INDEX		0x06
#define TCM_TOUCH_OBJECT_N_CLASSIFICATION	0x07
#define TCM_TOUCH_OBJECT_N_X_POSITION		0x08
#define TCM_TOUCH_OBJECT_N_Y_POSITION		0x09
#define TCM_TOUCH_OBJECT_N_Z			0x0a
#define TCM_TOUCH_OBJECT_N_X_WIDTH		0x0b
#define TCM_TOUCH_OBJECT_N_Y_WIDTH		0x0c

struct tcm_report_field {
	u16 bit_offset;
	u8 nbits;
};

struct tcm_report_layout {
	u16 pre_bits;
	u16 obj_bits;
	struct tcm_report_field idx;
	struct tcm_report_field cls;
	struct tcm_report_field x;
	struct tcm_report_field y;
	struct tcm_report_field z;
	struct tcm_report_field wx;
	struct tcm_report_field wy;
};

struct tcm_data {
	struct i2c_client *client;
	struct input_dev *input;
	struct gpio_desc *reset_gpio;
	struct gpio_desc *enable_gpio;
	struct completion response;
	struct touchscreen_properties props;
	struct regulator_bulk_data supplies[2];

	u16 max_x;
	u16 max_y;
	struct tcm_report_layout layout;
	u16 buf_size;
	char buf[256];
};

static int tcm_send_cmd(struct tcm_data *tcm, struct tcm_cmd *cmd)
{
	struct i2c_client *client = tcm->client;
	struct i2c_msg msg;
	int ret;

	dev_dbg(&client->dev, "sending command %#x\n", cmd->cmd);

	msg.addr = client->addr;
	msg.flags = 0;
	msg.len = cmd->length ? sizeof(*cmd) + le16_to_cpu(cmd->length) : 1;
	msg.buf = (u8 *)cmd;

	ret = i2c_transfer(client->adapter, &msg, 1);
	if (ret == 1)
		return 0;
	else if (ret < 0)
		return ret;
	else
		return -EIO;
}

static int tcm_send_cmd_noargs(struct tcm_data *tcm, u8 cmd)
{
	struct tcm_cmd c = {
		.cmd = cmd,
		.length = 0,
	};

	return tcm_send_cmd(tcm, &c);
}

static int tcm_recv_report(struct tcm_data *tcm,
			   void *buf, size_t length)
{
	struct i2c_client *client = tcm->client;
	struct i2c_msg msg;
	int ret;

	msg.addr = client->addr;
	msg.flags = I2C_M_RD;
	msg.len = length;
	msg.buf = buf;

	ret = i2c_transfer(client->adapter, &msg, 1);
	if (ret == 1)
		return 0;
	else if (ret < 0)
		return ret;
	else
		return -EIO;
}

static int tcm_read_message(struct tcm_data *tcm, u8 cmd, void *buf, size_t length)
{
	int ret;

	reinit_completion(&tcm->response);
	ret = tcm_send_cmd_noargs(tcm, cmd);
	if (ret)
		return ret;

	ret = wait_for_completion_timeout(&tcm->response, msecs_to_jiffies(1000));
	if (ret == 0)
		return -ETIMEDOUT;

	if (buf) {
		if (length > tcm->buf_size) {
			dev_warn(&tcm->client->dev, "expected %zu bytes, got %u\n",
				 length, tcm->buf_size);
		}
		length = min(tcm->buf_size, length);
		memcpy(buf, tcm->buf, length);
	}

	return 0;
}

static void tcm_power_off(void *data)
{
	struct tcm_data *tcm = data;

	disable_irq(tcm->client->irq);
	regulator_bulk_disable(ARRAY_SIZE(tcm->supplies), tcm->supplies);
}

static int tcm_write_message(struct tcm_data *tcm, u8 cmd, const u8 *data, u16 len)
{
	struct tcm_message_header *hdr;
	u8 tx_buf[16];
	struct i2c_msg msg;
	int ret;

	if (sizeof(struct tcm_cmd) + len > sizeof(tx_buf))
		return -EINVAL;

	tx_buf[0] = cmd;
	tx_buf[1] = len & 0xff;
	tx_buf[2] = (len >> 8) & 0xff;
	if (len && data)
		memcpy(&tx_buf[3], data, len);

	msg.addr = tcm->client->addr;
	msg.flags = 0;
	msg.len = len ? sizeof(struct tcm_cmd) + len : 1;
	msg.buf = tx_buf;

	reinit_completion(&tcm->response);
	ret = i2c_transfer(tcm->client->adapter, &msg, 1);
	if (ret != 1)
		return ret < 0 ? ret : -EIO;

	ret = wait_for_completion_timeout(&tcm->response, msecs_to_jiffies(1000));
	if (ret == 0)
		return -ETIMEDOUT;

	hdr = (struct tcm_message_header *)tcm->buf;
	if (hdr->code != REPORT_OK) {
		dev_err(&tcm->client->dev, "cmd %#x failed with status %#x\n",
			cmd, hdr->code);
		return -EIO;
	}

	return 0;
}

static int tcm_input_open(struct input_dev *dev)
{
	struct tcm_data *tcm = input_get_drvdata(dev);
	u8 report = REPORT_TOUCH;
	int ret;

	ret = tcm_write_message(tcm, TCM_ENABLE_REPORT, &report, 1);
	dev_info(&tcm->client->dev, "enable REPORT_TOUCH -> %d\n", ret);
	return ret;
}

static void tcm_input_close(struct input_dev *dev)
{
	struct tcm_data *tcm = input_get_drvdata(dev);
	u8 report = REPORT_TOUCH;
	int ret;

	ret = tcm_write_message(tcm, TCM_DISABLE_REPORT, &report, 1);
	if (ret)
		dev_err(&tcm->client->dev, "failed to turn off sensing: %d\n", ret);
}

static u32 tcm_get_bits(const u8 *buf, u16 bit_offset, u8 nbits)
{
	u32 val = 0;
	u8 got = 0;

	while (got < nbits) {
		u16 byte_idx = bit_offset >> 3;
		u8 bit_in_byte = bit_offset & 7;
		u8 take = min_t(u8, nbits - got, 8 - bit_in_byte);
		u8 mask = (1U << take) - 1;

		val |= ((u32)((buf[byte_idx] >> bit_in_byte) & mask)) << got;
		bit_offset += take;
		got += take;
	}

	return val;
}

static void tcm_set_default_layout(struct tcm_report_layout *layout)
{
	*layout = (struct tcm_report_layout) {
		.pre_bits = 8,
		.obj_bits = 88,
		.idx = { .bit_offset = 0, .nbits = 4 },
		.cls = { .bit_offset = 4, .nbits = 4 },
		.x = { .bit_offset = 8, .nbits = 12 },
		.y = { .bit_offset = 20, .nbits = 12 },
		.z = { .bit_offset = 32, .nbits = 8 },
		.wx = { .bit_offset = 40, .nbits = 8 },
		.wy = { .bit_offset = 48, .nbits = 8 },
	};
}

static bool tcm_parse_touch_report_config(struct tcm_report_layout *layout,
					  const u8 *cfg, u16 cfg_len)
{
	struct tcm_report_layout parsed = {};
	bool in_loop = false;
	bool after_loop = false;
	u16 bits = 0;
	u16 i = 0;

	while (i < cfg_len) {
		u8 code = cfg[i++];
		u8 nbits;

		if (code == TCM_TOUCH_END)
			break;

		switch (code) {
		case TCM_TOUCH_FOREACH_ACTIVE_OBJECT:
		case TCM_TOUCH_FOREACH_OBJECT:
			parsed.pre_bits = bits;
			bits = 0;
			in_loop = true;
			continue;
		case TCM_TOUCH_FOREACH_END:
			parsed.obj_bits = bits;
			bits = 0;
			in_loop = false;
			after_loop = true;
			continue;
		case TCM_TOUCH_PAD_TO_NEXT_BYTE:
			bits = round_up(bits, 8);
			continue;
		default:
			if (i >= cfg_len)
				return false;
			nbits = cfg[i++];
			break;
		}

		if (in_loop && !after_loop && nbits > 0 && nbits <= 32) {
			struct tcm_report_field f = { .bit_offset = bits, .nbits = nbits };

			switch (code) {
			case TCM_TOUCH_OBJECT_N_INDEX:
				parsed.idx = f;
				break;
			case TCM_TOUCH_OBJECT_N_CLASSIFICATION:
				parsed.cls = f;
				break;
			case TCM_TOUCH_OBJECT_N_X_POSITION:
				parsed.x = f;
				break;
			case TCM_TOUCH_OBJECT_N_Y_POSITION:
				parsed.y = f;
				break;
			case TCM_TOUCH_OBJECT_N_Z:
				parsed.z = f;
				break;
			case TCM_TOUCH_OBJECT_N_X_WIDTH:
				parsed.wx = f;
				break;
			case TCM_TOUCH_OBJECT_N_Y_WIDTH:
				parsed.wy = f;
				break;
			default:
				break;
			}
		}

		bits += nbits;
	}

	if (!parsed.obj_bits || !parsed.x.nbits || !parsed.y.nbits ||
	    parsed.x.nbits > 32 || parsed.y.nbits > 32)
		return false;

	*layout = parsed;
	return true;
}

static int tcm_handle_touch_report(struct tcm_data *tcm, const char *buf, size_t len)
{
	const struct tcm_report_layout *layout = &tcm->layout;
	const u8 *payload;
	size_t total_bits;
	u16 bit_pos;

	if (!tcm->input)
		return 0;

	buf += sizeof(struct tcm_message_header);
	len -= sizeof(struct tcm_message_header);
	payload = (const u8 *)buf;
	total_bits = len * 8;

	dev_dbg(&tcm->client->dev, "touch report len %zu\n", len);

	if (!layout->obj_bits || total_bits < layout->pre_bits)
		return 0;

	for (bit_pos = layout->pre_bits;
	     bit_pos + layout->obj_bits <= total_bits;
	     bit_pos += layout->obj_bits) {
		u32 idx = layout->idx.nbits ?
			tcm_get_bits(payload, bit_pos + layout->idx.bit_offset, layout->idx.nbits) : 0;
		u32 cls = layout->cls.nbits ?
			tcm_get_bits(payload, bit_pos + layout->cls.bit_offset, layout->cls.nbits) : 1;
		u32 x = tcm_get_bits(payload, bit_pos + layout->x.bit_offset, layout->x.nbits);
		u32 y = tcm_get_bits(payload, bit_pos + layout->y.bit_offset, layout->y.nbits);
		u32 z = layout->z.nbits ?
			tcm_get_bits(payload, bit_pos + layout->z.bit_offset, layout->z.nbits) : 64;
		u32 wx = layout->wx.nbits ?
			tcm_get_bits(payload, bit_pos + layout->wx.bit_offset, layout->wx.nbits) : 0;
		u32 wy = layout->wy.nbits ?
			tcm_get_bits(payload, bit_pos + layout->wy.bit_offset, layout->wy.nbits) : 0;
		u8 major_width = min_t(u32, wy, 255);
		u8 minor_width = min_t(u32, wx, 255);

		if (cls == 0 || idx >= 10)
			continue;

		if (minor_width > major_width)
			swap(major_width, minor_width);

		if (x > tcm->max_x || y > tcm->max_y)
			dev_warn_once(&tcm->client->dev,
				      "touch coords out of range: idx=%u x=%u y=%u (max %ux%u)\n",
				      idx, x, y, tcm->max_x, tcm->max_y);

		dev_dbg(&tcm->client->dev, "touch report: idx %u cls %u x %u y %u\n",
			idx, cls, x, y);

		input_mt_slot(tcm->input, idx);
		input_mt_report_slot_state(tcm->input, MT_TOOL_FINGER, true);

		touchscreen_report_pos(tcm->input, &tcm->props, x, y, true);

		input_report_abs(tcm->input, ABS_MT_TOUCH_MAJOR, major_width);
		input_report_abs(tcm->input, ABS_MT_TOUCH_MINOR, minor_width);
		input_report_abs(tcm->input, ABS_MT_PRESSURE, min_t(u32, z, 255));
	}

	input_mt_sync_frame(tcm->input);
	input_sync(tcm->input);

	return 0;
}

static irqreturn_t tcm_report_irq(int irq, void *data)
{
	struct tcm_data *tcm = data;
	struct tcm_message_header *header;
	char buf[256];
	u16 len;
	int ret;

	header = (struct tcm_message_header *)buf;
	ret = tcm_recv_report(tcm, buf, sizeof(buf));
	if (ret) {
		dev_err_ratelimited(&tcm->client->dev,
				    "failed to read report (len=%zu): %d\n",
				    sizeof(buf), ret);
		return IRQ_HANDLED;
	}

	switch (header->code) {
	case REPORT_OK:
	case REPORT_IDENTIFY:
	case REPORT_TOUCH:
	case REPORT_DELTA:
	case REPORT_RAW:
	case REPORT_DEBUG:
	case REPORT_TOUCH_HOLD:
		break;
	default:
		dev_dbg(&tcm->client->dev, "Ignoring report %#x\n", header->code);
		return IRQ_HANDLED;
	}

	len = le16_to_cpu(header->length);

	dev_dbg(&tcm->client->dev, "report %#x len %u\n", header->code, len);

	if (len > sizeof(buf) - sizeof(*header)) {
		dev_err(&tcm->client->dev, "report too long: %u\n", len);
		return IRQ_HANDLED;
	}

	if (header->code == REPORT_TOUCH) {
		tcm_handle_touch_report(tcm, buf, len + sizeof(*header));
		return IRQ_HANDLED;
	}

	tcm->buf_size = len + sizeof(*header);
	memcpy(tcm->buf, buf, len + sizeof(*header));
	complete(&tcm->response);

	return IRQ_HANDLED;
}

static int tcm_hw_init(struct tcm_data *tcm, u16 *max_x, u16 *max_y)
{
	int ret;
	struct tcm_identification id = { 0 };
	struct tcm_app_info app_info = { 0 };
	u8 cfg_buf[256] = { 0 };
	u16 cfg_len, status;

	ret = tcm_read_message(tcm, TCM_RUN_APPLICATION_FIRMWARE, &id, sizeof(id));
	if (ret) {
		dev_err(&tcm->client->dev, "failed to identify device: %d\n", ret);
		return ret;
	}

	dev_info(&tcm->client->dev, "Synaptics TCM %.16s v%d mode %d\n",
		 id.part_number, id.version, id.mode);
	if (id.mode != MODE_APPLICATION) {
		dev_err(&tcm->client->dev, "Device is not in application mode\n");
		return -ENODEV;
	}

	do {
		msleep(20);
		ret = tcm_read_message(tcm, TCM_GET_APPLICATION_INFO, &app_info, sizeof(app_info));
		if (ret) {
			dev_err(&tcm->client->dev, "failed to get application info: %d\n", ret);
			return ret;
		}
		status = le16_to_cpu(app_info.status);
	} while (status == APP_STATUS_BOOTING || status == APP_STATUS_UPDATING);

	*max_x = le16_to_cpu(app_info.max_x);
	*max_y = le16_to_cpu(app_info.max_y);

	dev_info(&tcm->client->dev,
		 "App fw v%d.%d (%.16s) status %d max %ux%u objs=%u cfg=%u payload=%u\n",
		 app_info.version[0], app_info.version[1],
		 app_info.customer_config_id, status, *max_x, *max_y,
		 get_unaligned_le16(app_info.max_objects),
		 get_unaligned_le16(app_info.max_touch_report_config_size),
		 get_unaligned_le16(app_info.max_touch_report_payload_size));

	tcm_set_default_layout(&tcm->layout);
	ret = tcm_read_message(tcm, TCM_GET_TOUCH_REPORT_CONFIG, cfg_buf, sizeof(cfg_buf));
	if (!ret) {
		struct tcm_message_header *hdr = (struct tcm_message_header *)cfg_buf;
		bool parsed_ok;

		cfg_len = min_t(u16, le16_to_cpu(hdr->length),
				sizeof(cfg_buf) - sizeof(*hdr));
		parsed_ok = (hdr->code == REPORT_OK) &&
			    tcm_parse_touch_report_config(&tcm->layout,
							  cfg_buf + sizeof(*hdr),
							  cfg_len);
		dev_info(&tcm->client->dev,
			 "touch report config (code %#x len %u parsed=%d pre=%u obj=%u x=%u:%u y=%u:%u): %*ph\n",
			 hdr->code, cfg_len, parsed_ok,
			 tcm->layout.pre_bits, tcm->layout.obj_bits,
			 tcm->layout.x.bit_offset, tcm->layout.x.nbits,
			 tcm->layout.y.bit_offset, tcm->layout.y.nbits,
			 min_t(u16, cfg_len, 32), cfg_buf + sizeof(*hdr));
	} else {
		dev_warn(&tcm->client->dev, "failed to read touch report config: %d\n", ret);
	}

	tcm->max_x = *max_x;
	tcm->max_y = *max_y;

	return 0;
}

static int tcm_power_on(struct tcm_data *tcm)
{
	int ret;

	ret = regulator_bulk_enable(ARRAY_SIZE(tcm->supplies), tcm->supplies);
	if (ret)
		return ret;

	if (tcm->enable_gpio) {
		gpiod_set_value_cansleep(tcm->enable_gpio, 1);
		usleep_range(5000, 6000);
	}

	gpiod_set_value_cansleep(tcm->reset_gpio, 1);
	usleep_range(10000, 11000);
	gpiod_set_value_cansleep(tcm->reset_gpio, 0);
	usleep_range(80000, 81000);

	return 0;
}

static int tcm_probe(struct i2c_client *client)
{
	struct tcm_data *tcm;
	u16 max_x, max_y;
	int ret;

	if (!i2c_check_functionality(client->adapter, I2C_FUNC_I2C |
						I2C_FUNC_SMBUS_BYTE_DATA |
						I2C_FUNC_SMBUS_I2C_BLOCK))
		return -ENODEV;

	tcm = devm_kzalloc(&client->dev, sizeof(*tcm), GFP_KERNEL);
	if (!tcm)
		return -ENOMEM;

	i2c_set_clientdata(client, tcm);
	tcm->client = client;

	init_completion(&tcm->response);

	tcm->supplies[0].supply = "vdd";
	tcm->supplies[1].supply = "vcc";
	ret = devm_regulator_bulk_get(&client->dev, ARRAY_SIZE(tcm->supplies),
				      tcm->supplies);
	if (ret)
		return dev_err_probe(&client->dev, ret, "failed to get regulators\n");

	tcm->reset_gpio = devm_gpiod_get(&client->dev, "reset", GPIOD_OUT_LOW);
	if (IS_ERR(tcm->reset_gpio))
		return dev_err_probe(&client->dev, PTR_ERR(tcm->reset_gpio),
				     "failed to get reset gpio\n");

	tcm->enable_gpio = devm_gpiod_get_optional(&client->dev, "enable", GPIOD_OUT_LOW);
	if (IS_ERR(tcm->enable_gpio))
		return dev_err_probe(&client->dev, PTR_ERR(tcm->enable_gpio),
				     "failed to get enable gpio\n");

	ret = devm_add_action_or_reset(&client->dev, tcm_power_off, tcm);
	if (ret)
		return ret;

	ret = tcm_power_on(tcm);
	if (ret)
		return ret;

	ret = devm_request_threaded_irq(&client->dev, client->irq, NULL,
					tcm_report_irq,
					IRQF_ONESHOT,
					"synaptics_tcm_report", tcm);
	if (ret < 0)
		return ret;

	ret = tcm_hw_init(tcm, &max_x, &max_y);
	if (ret)
		return dev_err_probe(&client->dev, ret, "failed to initialize hardware\n");

	tcm->input = devm_input_allocate_device(&client->dev);
	if (!tcm->input)
		return -ENOMEM;

	tcm->input->name = "Synaptics TCM Oncell Touchscreen";
	tcm->input->id.bustype = BUS_I2C;
	tcm->input->open = tcm_input_open;
	tcm->input->close = tcm_input_close;

	input_set_abs_params(tcm->input, ABS_MT_POSITION_X, 0, max_x, 0, 0);
	input_set_abs_params(tcm->input, ABS_MT_POSITION_Y, 0, max_y, 0, 0);
	input_set_abs_params(tcm->input, ABS_MT_TOUCH_MAJOR, 0, 255, 0, 0);
	input_set_abs_params(tcm->input, ABS_MT_TOUCH_MINOR, 0, 255, 0, 0);
	input_set_abs_params(tcm->input, ABS_MT_PRESSURE, 0, 255, 0, 0);

	touchscreen_parse_properties(tcm->input, true, &tcm->props);

	ret = input_mt_init_slots(tcm->input, 10, INPUT_MT_DIRECT | INPUT_MT_DROP_UNUSED);
	if (ret)
		return ret;

	input_set_drvdata(tcm->input, tcm);

	ret = input_register_device(tcm->input);
	if (ret)
		return ret;

	return 0;
}

static const struct of_device_id syna_driver_ids[] = {
	{ .compatible = "syna,s3908" },
	{}
};
MODULE_DEVICE_TABLE(of, syna_driver_ids);

static const struct i2c_device_id syna_i2c_ids[] = {
	{ "synaptics-tcm", 0 },
	{}
};
MODULE_DEVICE_TABLE(i2c, syna_i2c_ids);

static struct i2c_driver syna_i2c_driver = {
	.probe		= tcm_probe,
	.id_table	= syna_i2c_ids,
	.driver		= {
		.name		= "synaptics-tcm",
		.of_match_table	= syna_driver_ids,
	},
};

module_i2c_driver(syna_i2c_driver);

MODULE_LICENSE("GPL");
MODULE_AUTHOR("Frieder Hannenheim <frieder.hannenheim@proton.me>");
MODULE_AUTHOR("Caleb Connolly <caleb@postmarketos.org>");
MODULE_DESCRIPTION("Synaptics TCM Oncell Touchscreen driver");

/* SPDX-License-Identifier: BSD-3-Clause */
/*
 * Runtime LD_PRELOAD dual-flash, deterministic flash-off, and torch UI helper
 * for megapixels 2.1.0-1 + libmegapixels1 0.2.3-1+b1 on realme GT 2 Pro
 * (SM8450, #107):
 *
 * 1. libmegapixels1 0.2.3-1+b1 only supports a single FlashPath and leaves
 *    libmegapixels_flash_off() as an empty no-op, causing sysfs LED FlashPath
 *    (flash_type == 2) to stay latched at flash_strobe=1 until the 1.28 s
 *    hardware safety timeout triggers flash-timeout-exceeded.
 *    Hook libmegapixels_flash_on(), libmegapixels_flash_off(), and
 *    libmegapixels_close() for sysfs LED cameras:
 *      - Default to dual-LED strobe (white:flash + amber:flash, 1000 mA each
 *        within the PM8350C 2 A total limit), while preserving single white
 *        flash (and optional amber-only via GT2PRO_FLASH_MODE=amber).
 *      - Deterministically write "0\n" to both white:flash/flash_strobe and
 *        amber:flash/flash_strobe in libmegapixels_flash_off() and
 *        libmegapixels_close() before the 1.28 s hardware timeout.
 * 2. Add a Flash Mode toggle button ("2x" dual <-> "1x" single white) and an
 *    "app.flash-mode" GAction next to flash-controls-button, plus the existing
 *    Torch toggle button and "app.torch" GAction driving
 *    /sys/class/leds/white:flash/brightness (0..255), restoring active torch
 *    after strobe captures and resetting all flash/torch sysfs nodes to 0 on
 *    app exit.
 */

#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>

#define FLASH_TYPE_SYSFS_LED 2
#define GTK_ALIGN_START_VAL  1
#define GTK_STYLE_PROVIDER_PRIORITY_APPLICATION_VAL 600
#define DEFAULT_TORCH_BRIGHTNESS 255

#define LED_SYSFS_PREFIX      "/sys/class/leds/"
#define WHITE_STROBE_PATH     "/sys/class/leds/white:flash/flash_strobe"
#define WHITE_BRIGHTNESS_PATH "/sys/class/leds/white:flash/brightness"
#define AMBER_STROBE_PATH     "/sys/class/leds/amber:flash/flash_strobe"
#define AMBER_BRIGHTNESS_PATH "/sys/class/leds/amber:flash/brightness"

enum gt2pro_flash_mode {
	FLASH_MODE_DUAL = 0,
	FLASH_MODE_WHITE = 1,
	FLASH_MODE_AMBER = 2,
};

/* Matches libmegapixels1 0.2.3-1+b1 struct libmegapixels_camera layout. */
struct lmp_camera_abi {
	int id;
	char *name;
	char *sensor_driver;
	char *bridge_driver;
	char *media_dev;
	char *video_dev;
	char *sensor_dev;
	char *flash_path;
	char *lens_dev;
	int flash_type;
	int media_fd;
	int video_fd;
	int sensor_fd;
	int flash_fd;
};

typedef void (*lmp_flash_fn)(void *camera);
typedef void (*lmp_close_fn)(void *camera);
typedef void *(*gtk_builder_get_object_fn)(void *builder, const char *name);
typedef void (*gtk_application_add_window_fn)(void *app, void *window);
typedef void (*g_application_quit_fn)(void *app);
typedef int (*g_application_run_fn)(void *app, int argc, char **argv);

typedef void *(*gtk_button_new_from_icon_name_fn)(const char *icon_name);
typedef void *(*gtk_button_new_with_label_fn)(const char *label);
typedef void (*gtk_button_set_label_fn)(void *button, const char *label);
typedef void *(*gtk_widget_get_parent_fn)(void *widget);
typedef void (*gtk_box_insert_child_after_fn)(void *box, void *child, void *sibling);
typedef void (*gtk_widget_set_valign_fn)(void *widget, int align);
typedef void (*gtk_widget_add_css_class_fn)(void *widget, const char *css_class);
typedef void (*gtk_widget_remove_css_class_fn)(void *widget, const char *css_class);
typedef void (*gtk_widget_set_sensitive_fn)(void *widget, int sensitive);
typedef void (*gtk_widget_set_tooltip_text_fn)(void *widget, const char *text);
typedef void *(*gtk_widget_get_display_fn)(void *widget);
typedef void *(*gtk_css_provider_new_fn)(void);
typedef void (*gtk_css_provider_load_from_string_fn)(void *provider, const char *str);
typedef void (*gtk_style_context_add_provider_for_display_fn)(void *display,
							      void *provider,
							      unsigned int priority);
typedef void *(*g_simple_action_new_fn)(const char *name, const void *param_type);
typedef void (*g_action_map_add_action_fn)(void *action_map, void *action);
typedef void (*g_object_unref_fn)(void *obj);
typedef unsigned long (*g_signal_connect_data_fn)(void *instance,
						  const char *detailed_signal,
						  void *c_handler, void *data,
						  void *destroy_data,
						  int connect_flags);

static pthread_once_t syms_once = PTHREAD_ONCE_INIT;
static pthread_mutex_t torch_mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t flash_mu = PTHREAD_MUTEX_INITIALIZER;

static void *torch_button;
static void *flash_mode_button;
static int torch_active;
static int torch_brightness = DEFAULT_TORCH_BRIGHTNESS;
static int flash_mode = FLASH_MODE_DUAL;
static int amber_flash_fd = -1;
static int amber_writable;
static int css_installed;
static int actions_installed;

static lmp_flash_fn real_flash_on;
static lmp_flash_fn real_flash_off;
static lmp_close_fn real_close;
static gtk_builder_get_object_fn real_gtk_builder_get_object;
static gtk_application_add_window_fn real_gtk_application_add_window;
static g_application_quit_fn real_g_application_quit;
static g_application_run_fn real_g_application_run;

static gtk_button_new_from_icon_name_fn p_gtk_button_new_from_icon_name;
static gtk_button_new_with_label_fn p_gtk_button_new_with_label;
static gtk_button_set_label_fn p_gtk_button_set_label;
static gtk_widget_get_parent_fn p_gtk_widget_get_parent;
static gtk_box_insert_child_after_fn p_gtk_box_insert_child_after;
static gtk_widget_set_valign_fn p_gtk_widget_set_valign;
static gtk_widget_add_css_class_fn p_gtk_widget_add_css_class;
static gtk_widget_remove_css_class_fn p_gtk_widget_remove_css_class;
static gtk_widget_set_sensitive_fn p_gtk_widget_set_sensitive;
static gtk_widget_set_tooltip_text_fn p_gtk_widget_set_tooltip_text;
static gtk_widget_get_display_fn p_gtk_widget_get_display;
static gtk_css_provider_new_fn p_gtk_css_provider_new;
static gtk_css_provider_load_from_string_fn p_gtk_css_provider_load_from_string;
static gtk_style_context_add_provider_for_display_fn p_gtk_style_context_add_provider_for_display;
static g_simple_action_new_fn p_g_simple_action_new;
static g_action_map_add_action_fn p_g_action_map_add_action;
static g_object_unref_fn p_g_object_unref;
static g_signal_connect_data_fn p_g_signal_connect_data;

static void resolve_syms(void)
{
	const char *env = getenv("GT2PRO_TORCH_BRIGHTNESS");
	const char *mode_env = getenv("GT2PRO_FLASH_MODE");

	if (env && env[0]) {
		long v = strtol(env, NULL, 10);
		if (v >= 1 && v <= 255)
			torch_brightness = (int)v;
	}

	amber_writable = (access(AMBER_STROBE_PATH, W_OK) == 0) ? 1 : 0;

	if (mode_env && mode_env[0]) {
		if (strcasecmp(mode_env, "white") == 0 ||
		    strcasecmp(mode_env, "single") == 0) {
			flash_mode = FLASH_MODE_WHITE;
		} else if (strcasecmp(mode_env, "amber") == 0 && amber_writable) {
			flash_mode = FLASH_MODE_AMBER;
		} else if (strcasecmp(mode_env, "dual") == 0 && amber_writable) {
			flash_mode = FLASH_MODE_DUAL;
		} else if (!amber_writable) {
			flash_mode = FLASH_MODE_WHITE;
		}
	} else if (!amber_writable) {
		flash_mode = FLASH_MODE_WHITE;
	}

	real_flash_on = (lmp_flash_fn)dlsym(RTLD_NEXT, "libmegapixels_flash_on");
	real_flash_off = (lmp_flash_fn)dlsym(RTLD_NEXT, "libmegapixels_flash_off");
	real_close = (lmp_close_fn)dlsym(RTLD_NEXT, "libmegapixels_close");
	real_gtk_builder_get_object =
		(gtk_builder_get_object_fn)dlsym(RTLD_NEXT, "gtk_builder_get_object");
	real_gtk_application_add_window =
		(gtk_application_add_window_fn)dlsym(RTLD_NEXT, "gtk_application_add_window");
	real_g_application_quit =
		(g_application_quit_fn)dlsym(RTLD_NEXT, "g_application_quit");
	real_g_application_run =
		(g_application_run_fn)dlsym(RTLD_NEXT, "g_application_run");

	p_gtk_button_new_from_icon_name =
		(gtk_button_new_from_icon_name_fn)dlsym(RTLD_NEXT, "gtk_button_new_from_icon_name");
	p_gtk_button_new_with_label =
		(gtk_button_new_with_label_fn)dlsym(RTLD_NEXT, "gtk_button_new_with_label");
	p_gtk_button_set_label =
		(gtk_button_set_label_fn)dlsym(RTLD_NEXT, "gtk_button_set_label");
	p_gtk_widget_get_parent =
		(gtk_widget_get_parent_fn)dlsym(RTLD_NEXT, "gtk_widget_get_parent");
	p_gtk_box_insert_child_after =
		(gtk_box_insert_child_after_fn)dlsym(RTLD_NEXT, "gtk_box_insert_child_after");
	p_gtk_widget_set_valign =
		(gtk_widget_set_valign_fn)dlsym(RTLD_NEXT, "gtk_widget_set_valign");
	p_gtk_widget_add_css_class =
		(gtk_widget_add_css_class_fn)dlsym(RTLD_NEXT, "gtk_widget_add_css_class");
	p_gtk_widget_remove_css_class =
		(gtk_widget_remove_css_class_fn)dlsym(RTLD_NEXT, "gtk_widget_remove_css_class");
	p_gtk_widget_set_sensitive =
		(gtk_widget_set_sensitive_fn)dlsym(RTLD_NEXT, "gtk_widget_set_sensitive");
	p_gtk_widget_set_tooltip_text =
		(gtk_widget_set_tooltip_text_fn)dlsym(RTLD_NEXT, "gtk_widget_set_tooltip_text");
	p_gtk_widget_get_display =
		(gtk_widget_get_display_fn)dlsym(RTLD_NEXT, "gtk_widget_get_display");
	p_gtk_css_provider_new =
		(gtk_css_provider_new_fn)dlsym(RTLD_NEXT, "gtk_css_provider_new");
	p_gtk_css_provider_load_from_string =
		(gtk_css_provider_load_from_string_fn)dlsym(RTLD_NEXT, "gtk_css_provider_load_from_string");
	p_gtk_style_context_add_provider_for_display =
		(gtk_style_context_add_provider_for_display_fn)dlsym(RTLD_NEXT, "gtk_style_context_add_provider_for_display");
	p_g_simple_action_new =
		(g_simple_action_new_fn)dlsym(RTLD_NEXT, "g_simple_action_new");
	p_g_action_map_add_action =
		(g_action_map_add_action_fn)dlsym(RTLD_NEXT, "g_action_map_add_action");
	p_g_object_unref =
		(g_object_unref_fn)dlsym(RTLD_NEXT, "g_object_unref");
	p_g_signal_connect_data =
		(g_signal_connect_data_fn)dlsym(RTLD_NEXT, "g_signal_connect_data");
}

static void ensure_syms(void)
{
	pthread_once(&syms_once, resolve_syms);
}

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

static int write_all_fd(int fd, const char *buf, size_t len)
{
	size_t off = 0;

	while (off < len) {
		ssize_t rc = write(fd, buf + off, len - off);
		if (rc < 0) {
			if (errno == EINTR)
				continue;
			return -1;
		}
		off += (size_t)rc;
	}
	return 0;
}

static int write_sysfs_int(const char *path, int value)
{
	char buf[32];
	int fd, len, rc;

	fd = open(path, O_WRONLY | O_CLOEXEC);
	if (fd < 0)
		return -1;

	len = snprintf(buf, sizeof(buf), "%d\n", value);
	rc = (len > 0) ? write_all_fd(fd, buf, (size_t)len) : -1;
	close(fd);
	return rc;
}

static void reset_sysfs_if_nonzero(const char *path)
{
	char buf[32];
	ssize_t n;
	int fd;

	fd = open(path, O_RDWR | O_CLOEXEC);
	if (fd < 0)
		return;

	n = read(fd, buf, sizeof(buf) - 1);
	if (n > 0) {
		buf[n] = '\0';
		if (buf[0] != '0' || (n > 1 && buf[1] != '\n' && buf[1] != '\0')) {
			if (lseek(fd, 0, SEEK_SET) >= 0)
				(void)write_all_fd(fd, "0\n", 2);
		}
	}
	close(fd);
}

static int is_sysfs_flash_camera(const struct lmp_camera_abi *cam)
{
	if (!cam || cam->flash_type != FLASH_TYPE_SYSFS_LED)
		return 0;
	if (!cam->flash_path || strncmp(cam->flash_path, LED_SYSFS_PREFIX,
					strlen(LED_SYSFS_PREFIX)) != 0)
		return 0;
	if (cam->flash_fd <= 2)
		return 0;
	return 1;
}

static int write_strobe_fd(int fd, const char *val)
{
	if (fd <= 2)
		return -1;
	if (lseek(fd, 0, SEEK_SET) < 0)
		return -1;
	return write_all_fd(fd, val, 2);
}

static int ensure_amber_flash_fd_locked(void)
{
	if (amber_flash_fd > 2)
		return amber_flash_fd;
	amber_flash_fd = open(AMBER_STROBE_PATH, O_RDWR | O_CLOEXEC);
	return amber_flash_fd;
}

static void close_amber_flash_fd_locked(void)
{
	if (amber_flash_fd > 2) {
		(void)write_strobe_fd(amber_flash_fd, "0\n");
		close(amber_flash_fd);
		amber_flash_fd = -1;
	}
}

static void update_torch_button_ui(int active)
{
	if (!torch_button || !p_gtk_widget_add_css_class ||
	    !p_gtk_widget_remove_css_class)
		return;

	if (active) {
		p_gtk_widget_remove_css_class(torch_button, "flat");
		p_gtk_widget_add_css_class(torch_button, "torch-on");
	} else {
		p_gtk_widget_remove_css_class(torch_button, "torch-on");
		p_gtk_widget_add_css_class(torch_button, "flat");
	}
}

static void update_flash_mode_button_ui(int mode)
{
	const char *label = "2x";
	const char *tip = "Flash LEDs: Dual (white + amber)";

	if (!flash_mode_button)
		return;

	if (mode == FLASH_MODE_WHITE) {
		label = "1x";
		tip = "Flash LEDs: Single (white only)";
	} else if (mode == FLASH_MODE_AMBER) {
		label = "A";
		tip = "Flash LEDs: Single (amber only)";
	}

	if (p_gtk_button_set_label)
		p_gtk_button_set_label(flash_mode_button, label);
	if (p_gtk_widget_set_tooltip_text)
		p_gtk_widget_set_tooltip_text(flash_mode_button, tip);

	if (p_gtk_widget_add_css_class && p_gtk_widget_remove_css_class) {
		if (mode == FLASH_MODE_DUAL || mode == FLASH_MODE_AMBER) {
			p_gtk_widget_remove_css_class(flash_mode_button, "flat");
			p_gtk_widget_add_css_class(flash_mode_button, "dual-flash-on");
		} else {
			p_gtk_widget_remove_css_class(flash_mode_button, "dual-flash-on");
			p_gtk_widget_add_css_class(flash_mode_button, "flat");
		}
	}
}

static void set_torch_state(int enable)
{
	int target = enable ? torch_brightness : 0;
	int rc;

	pthread_mutex_lock(&torch_mu);
	rc = write_sysfs_int(WHITE_BRIGHTNESS_PATH, target);
	if (rc == 0)
		torch_active = enable ? 1 : 0;
	else if (!enable)
		torch_active = 0;
	pthread_mutex_unlock(&torch_mu);

	update_torch_button_ui(torch_active);
}

static void toggle_torch(void)
{
	int next;

	pthread_mutex_lock(&torch_mu);
	next = !torch_active;
	pthread_mutex_unlock(&torch_mu);

	set_torch_state(next);
}

static void toggle_flash_mode(void)
{
	int next;

	pthread_mutex_lock(&flash_mu);
	if (!amber_writable)
		next = FLASH_MODE_WHITE;
	else if (flash_mode == FLASH_MODE_DUAL)
		next = FLASH_MODE_WHITE;
	else
		next = FLASH_MODE_DUAL;
	flash_mode = next;
	pthread_mutex_unlock(&flash_mu);

	update_flash_mode_button_ui(next);
}

static void reset_all_leds_on_exit(void)
{
	set_torch_state(0);

	pthread_mutex_lock(&flash_mu);
	close_amber_flash_fd_locked();
	pthread_mutex_unlock(&flash_mu);

	reset_sysfs_if_nonzero(WHITE_STROBE_PATH);
	reset_sysfs_if_nonzero(AMBER_STROBE_PATH);
	reset_sysfs_if_nonzero(AMBER_BRIGHTNESS_PATH);
}

static void on_torch_clicked(void *button, void *user_data)
{
	(void)button;
	(void)user_data;
	toggle_torch();
}

static void on_torch_action(void *action, void *parameter, void *user_data)
{
	(void)action;
	(void)parameter;
	(void)user_data;
	toggle_torch();
}

static void on_flash_mode_clicked(void *button, void *user_data)
{
	(void)button;
	(void)user_data;
	toggle_flash_mode();
}

static void on_flash_mode_action(void *action, void *parameter, void *user_data)
{
	(void)action;
	(void)parameter;
	(void)user_data;
	toggle_flash_mode();
}

static int on_window_close_request(void *window, void *user_data)
{
	(void)window;
	(void)user_data;
	reset_all_leds_on_exit();
	return 0;
}

void libmegapixels_flash_on(void *camera)
{
	const struct lmp_camera_abi *cam = (const struct lmp_camera_abi *)camera;
	int mode, afd;
	int amber_ok = 0;

	ensure_syms();
	if (is_megapixels() && is_sysfs_flash_camera(cam)) {
		pthread_mutex_lock(&flash_mu);
		mode = flash_mode;

		if (mode == FLASH_MODE_DUAL || mode == FLASH_MODE_AMBER) {
			afd = ensure_amber_flash_fd_locked();
			if (afd > 2) {
				if (write_strobe_fd(afd, "1\n") == 0) {
					amber_ok = 1;
				} else {
					close(amber_flash_fd);
					amber_flash_fd = -1;
				}
			}
		}

		if (mode == FLASH_MODE_DUAL || mode == FLASH_MODE_WHITE ||
		    (mode == FLASH_MODE_AMBER && !amber_ok)) {
			if (real_flash_on)
				real_flash_on(camera);
			else
				(void)write_strobe_fd(cam->flash_fd, "1\n");
		}
		pthread_mutex_unlock(&flash_mu);
		return;
	}

	if (real_flash_on)
		real_flash_on(camera);
}

void libmegapixels_flash_off(void *camera)
{
	const struct lmp_camera_abi *cam = (const struct lmp_camera_abi *)camera;
	int restore_torch = 0;

	ensure_syms();
	if (is_megapixels() && is_sysfs_flash_camera(cam)) {
		pthread_mutex_lock(&flash_mu);
		(void)write_strobe_fd(cam->flash_fd, "0\n");
		if (amber_flash_fd > 2)
			(void)write_strobe_fd(amber_flash_fd, "0\n");
		pthread_mutex_unlock(&flash_mu);

		if (real_flash_off)
			real_flash_off(camera);

		/*
		 * leds-qcom-flash strobe_set(false) disables the LED's channel
		 * module even if brightness was previously non-zero; re-apply
		 * active torch brightness after resetting both strobe nodes.
		 */
		pthread_mutex_lock(&torch_mu);
		restore_torch = torch_active;
		if (restore_torch)
			(void)write_sysfs_int(WHITE_BRIGHTNESS_PATH, torch_brightness);
		pthread_mutex_unlock(&torch_mu);
		return;
	}

	if (real_flash_off)
		real_flash_off(camera);
}

void libmegapixels_close(void *camera)
{
	const struct lmp_camera_abi *cam = (const struct lmp_camera_abi *)camera;

	ensure_syms();
	if (is_megapixels() && is_sysfs_flash_camera(cam)) {
		pthread_mutex_lock(&flash_mu);
		(void)write_strobe_fd(cam->flash_fd, "0\n");
		close_amber_flash_fd_locked();
		pthread_mutex_unlock(&flash_mu);
	}

	if (real_close)
		real_close(camera);
}

void *gtk_builder_get_object(void *builder, const char *name)
{
	void *obj;

	ensure_syms();
	obj = real_gtk_builder_get_object ?
		real_gtk_builder_get_object(builder, name) : NULL;

	if (obj && !torch_button && is_megapixels() && name &&
	    strcmp(name, "flash-controls-button") == 0 &&
	    p_gtk_button_new_from_icon_name && p_gtk_widget_get_parent &&
	    p_gtk_box_insert_child_after && p_gtk_widget_set_valign &&
	    p_gtk_widget_add_css_class && p_g_signal_connect_data) {
		void *parent = p_gtk_widget_get_parent(obj);
		void *anchor = obj;

		if (parent && p_gtk_button_new_with_label) {
			void *mode_btn = p_gtk_button_new_with_label("2x");
			if (mode_btn) {
				p_gtk_widget_set_valign(mode_btn, GTK_ALIGN_START_VAL);
				p_gtk_widget_add_css_class(mode_btn, "flat");
				p_gtk_widget_add_css_class(mode_btn, "control");
				if (p_gtk_widget_set_sensitive && !amber_writable)
					p_gtk_widget_set_sensitive(mode_btn, 0);

				p_gtk_box_insert_child_after(parent, mode_btn, anchor);
				p_g_signal_connect_data(mode_btn, "clicked",
							(void *)on_flash_mode_clicked,
							NULL, NULL, 0);
				flash_mode_button = mode_btn;
				update_flash_mode_button_ui(flash_mode);
				anchor = mode_btn;
			}
		}

		void *btn = p_gtk_button_new_from_icon_name("display-brightness-symbolic");
		if (parent && btn) {
			p_gtk_widget_set_valign(btn, GTK_ALIGN_START_VAL);
			p_gtk_widget_add_css_class(btn, "flat");
			p_gtk_widget_add_css_class(btn, "control");
			if (p_gtk_widget_set_tooltip_text)
				p_gtk_widget_set_tooltip_text(btn, "Torch");
			if (p_gtk_widget_set_sensitive &&
			    access(WHITE_BRIGHTNESS_PATH, W_OK) != 0)
				p_gtk_widget_set_sensitive(btn, 0);

			p_gtk_box_insert_child_after(parent, btn, anchor);
			p_g_signal_connect_data(btn, "clicked",
						(void *)on_torch_clicked,
						NULL, NULL, 0);
			torch_button = btn;
		}
	}

	return obj;
}

void gtk_application_add_window(void *app, void *window)
{
	ensure_syms();
	if (real_gtk_application_add_window)
		real_gtk_application_add_window(app, window);

	if (!is_megapixels())
		return;

	if (!css_installed && window && p_gtk_widget_get_display &&
	    p_gtk_css_provider_new && p_gtk_css_provider_load_from_string &&
	    p_gtk_style_context_add_provider_for_display) {
		void *display = p_gtk_widget_get_display(window);
		void *provider = p_gtk_css_provider_new();

		if (display && provider) {
			p_gtk_css_provider_load_from_string(
				provider,
				"button.torch-on { background-image: none; background-color: #f5c211; color: #111111; border-radius: 6px; }\n"
				"button.dual-flash-on { background-image: none; background-color: #ffbe6f; color: #111111; border-radius: 6px; font-weight: bold; }");
			p_gtk_style_context_add_provider_for_display(
				display, provider,
				GTK_STYLE_PROVIDER_PRIORITY_APPLICATION_VAL);
			if (p_g_object_unref)
				p_g_object_unref(provider);
			css_installed = 1;
		}
	}

	if (!actions_installed && app && p_g_simple_action_new &&
	    p_g_action_map_add_action && p_g_signal_connect_data) {
		void *torch_act = p_g_simple_action_new("torch", NULL);
		if (torch_act) {
			p_g_signal_connect_data(torch_act, "activate",
						(void *)on_torch_action,
						NULL, NULL, 0);
			p_g_action_map_add_action(app, torch_act);
			if (p_g_object_unref)
				p_g_object_unref(torch_act);
		}

		void *mode_act = p_g_simple_action_new("flash-mode", NULL);
		if (mode_act) {
			p_g_signal_connect_data(mode_act, "activate",
						(void *)on_flash_mode_action,
						NULL, NULL, 0);
			p_g_action_map_add_action(app, mode_act);
			if (p_g_object_unref)
				p_g_object_unref(mode_act);
		}

		actions_installed = 1;
	}

	if (window && p_g_signal_connect_data) {
		p_g_signal_connect_data(window, "close-request",
					(void *)on_window_close_request,
					NULL, NULL, 0);
	}
}

void g_application_quit(void *app)
{
	ensure_syms();
	if (is_megapixels())
		reset_all_leds_on_exit();
	if (real_g_application_quit)
		real_g_application_quit(app);
}

int g_application_run(void *app, int argc, char **argv)
{
	int rc;

	ensure_syms();
	rc = real_g_application_run ?
		real_g_application_run(app, argc, argv) : 1;
	if (is_megapixels())
		reset_all_leds_on_exit();
	return rc;
}

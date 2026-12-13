/* SPDX-License-Identifier: BSD-3-Clause */
/*
 * Runtime LD_PRELOAD helper for iio-sensor-proxy 3.9 on realme GT 2 Pro (SM8450):
 *
 * 1. Fixes the startup PropertiesChanged race (#73 / #102):
 *    iio-sensor-proxy acquires net.hadess.SensorProxy before find_sensors()
 *    finishes synchronous libssc discovery, and send_dbus_event() only emits
 *    PropertiesChanged to clients that have already called Claim*(). Already-
 *    running clients (deck, gsd-power, gsd-media-keys) therefore read
 *    HasAccelerometer=false on NameOwnerChanged and never receive an update.
 *    This hook broadcasts PropertiesChanged for the main and compass objects
 *    immediately after name_acquired_handler finishes find_sensors().
 *
 * 2. Provides a non-blocking test-source override on SSCSensorAccelerometer
 *    ("measurement" signal): when /run/gt2pro-accel-sim exists and contains
 *    three floats "X Y Z" (m/s^2), substitutes those values into the real
 *    iio-sensor-proxy callback. When the file is absent, real SLPI samples
 *    flow through untouched.
 *
 * 3. Corrects the SLPI accelerometer axes (#104). Measured on mb009
 *    (2026-12-13, device held upright by the owner): the SLPI sample is
 *    X=+0.8, Y=+9.7, Z=+2.6 m/s^2 and iio-sensor-proxy reports
 *    AccelerometerOrientation=bottom-up, so the UI is upside down. The same
 *    proxy maps a simulated Y=-9.81 to "normal" and Y=+9.81 to "bottom-up"
 *    (X=+9.81 -> left-up, X=-9.81 -> right-up). The sensor's X and Y are
 *    therefore both inverted relative to what the proxy expects. Negate both
 *    before handing the sample to the proxy. The simulation file is applied
 *    first and is not negated, so the #102 test vectors keep their meaning.
 */

#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define SIM_PATH "/run/gt2pro-accel-sim"
#define SENSOR_PROXY_NAME "net.hadess.SensorProxy"
#define SENSOR_PROXY_PATH "/net/hadess/SensorProxy"
#define SENSOR_PROXY_COMPASS_PATH "/net/hadess/SensorProxy/Compass"
#define SENSOR_PROXY_COMPASS_IFACE "net.hadess.SensorProxy.Compass"

typedef void (*bus_acquired_fn)(void *conn, const char *name, void *user_data);
typedef void (*name_acquired_fn)(void *conn, const char *name, void *user_data);
typedef void (*name_lost_fn)(void *conn, const char *name, void *user_data);
typedef void (*free_fn)(void *data);

typedef struct {
	void *method_call;
	void *(*get_property)(void *conn, const char *sender, const char *obj_path,
			      const char *iface_name, const char *prop_name,
			      void **error, void *user_data);
	void *set_property;
	void *padding[8];
} gdbus_vtable_t;

typedef void (*accel_cb_t)(void *sensor, float x, float y, float z, void *user_data);

static name_acquired_fn real_name_acquired;
static const gdbus_vtable_t *main_vtable;
static void *main_user_data;
static const gdbus_vtable_t *compass_vtable;
static void *compass_user_data;
static accel_cb_t real_accel_cb;

static int is_iio_sensor_proxy(void)
{
	static int cached = -1;
	char exe[512];
	ssize_t n;

	if (cached >= 0)
		return cached;

	n = readlink("/proc/self/exe", exe, sizeof(exe) - 1);
	if (n <= 0) {
		cached = 0;
		return cached;
	}
	exe[n] = '\0';
	cached = (strstr(exe, "iio-sensor-proxy") != NULL) ? 1 : 0;
	return cached;
}

static void broadcast_properties(void *conn,
				 const char *obj_path,
				 const char *iface_name,
				 const gdbus_vtable_t *vtable,
				 void *user_data,
				 const char *const *props,
				 size_t n_props)
{
	typedef void *(*vt_new_fn)(const char *);
	typedef void (*vt_free_fn)(void *);
	typedef void *(*vb_new_fn)(void *);
	typedef void (*vb_add_val_fn)(void *, void *);
	typedef void *(*vb_end_fn)(void *);
	typedef void (*vb_unref_fn)(void *);
	typedef void *(*v_new_str_fn)(const char *);
	typedef void *(*v_new_var_fn)(void *);
	typedef void *(*v_new_de_fn)(void *, void *);
	typedef void *(*v_new_strv_fn)(const char *const *, ssize_t);
	typedef void *(*v_new_fn)(const char *, ...);
	typedef int (*emit_sig_fn)(void *, const char *, const char *,
				   const char *, const char *, void *, void **);

	static vt_new_fn p_vt_new;
	static vt_free_fn p_vt_free;
	static vb_new_fn p_vb_new;
	static vb_add_val_fn p_vb_add_val;
	static vb_end_fn p_vb_end;
	static vb_unref_fn p_vb_unref;
	static v_new_str_fn p_v_new_str;
	static v_new_var_fn p_v_new_var;
	static v_new_de_fn p_v_new_de;
	static v_new_strv_fn p_v_new_strv;
	static v_new_fn p_v_new;
	static emit_sig_fn p_emit_sig;

	void *dict_type;
	void *builder;
	void *dict_val;
	void *inv_val;
	void *payload;
	size_t i;
	size_t added = 0;

	if (!conn || !vtable || !vtable->get_property)
		return;

	if (!p_emit_sig) {
		p_vt_new = (vt_new_fn)dlsym(RTLD_DEFAULT, "g_variant_type_new");
		p_vt_free = (vt_free_fn)dlsym(RTLD_DEFAULT, "g_variant_type_free");
		p_vb_new = (vb_new_fn)dlsym(RTLD_DEFAULT, "g_variant_builder_new");
		p_vb_add_val = (vb_add_val_fn)dlsym(RTLD_DEFAULT, "g_variant_builder_add_value");
		p_vb_end = (vb_end_fn)dlsym(RTLD_DEFAULT, "g_variant_builder_end");
		p_vb_unref = (vb_unref_fn)dlsym(RTLD_DEFAULT, "g_variant_builder_unref");
		p_v_new_str = (v_new_str_fn)dlsym(RTLD_DEFAULT, "g_variant_new_string");
		p_v_new_var = (v_new_var_fn)dlsym(RTLD_DEFAULT, "g_variant_new_variant");
		p_v_new_de = (v_new_de_fn)dlsym(RTLD_DEFAULT, "g_variant_new_dict_entry");
		p_v_new_strv = (v_new_strv_fn)dlsym(RTLD_DEFAULT, "g_variant_new_strv");
		p_v_new = (v_new_fn)dlsym(RTLD_DEFAULT, "g_variant_new");
		p_emit_sig = (emit_sig_fn)dlsym(RTLD_DEFAULT, "g_dbus_connection_emit_signal");
	}

	if (!p_vt_new || !p_vt_free || !p_vb_new || !p_vb_add_val ||
	    !p_vb_end || !p_vb_unref || !p_v_new_str || !p_v_new_var ||
	    !p_v_new_de || !p_v_new_strv || !p_v_new || !p_emit_sig)
		return;

	dict_type = p_vt_new("a{sv}");
	builder = p_vb_new(dict_type);
	p_vt_free(dict_type);

	for (i = 0; i < n_props; i++) {
		void *err = NULL;
		void *val = vtable->get_property(conn, NULL, obj_path, iface_name,
						 props[i], &err, user_data);
		if (val) {
			void *entry = p_v_new_de(p_v_new_str(props[i]),
						 p_v_new_var(val));
			p_vb_add_val(builder, entry);
			added++;
		}
	}

	dict_val = p_vb_end(builder);
	p_vb_unref(builder);

	if (added == 0) {
		typedef void (*v_unref_fn)(void *);
		typedef void *(*v_ref_sink_fn)(void *);
		v_ref_sink_fn p_ref_sink = (v_ref_sink_fn)dlsym(RTLD_DEFAULT, "g_variant_ref_sink");
		v_unref_fn p_unref = (v_unref_fn)dlsym(RTLD_DEFAULT, "g_variant_unref");
		if (p_ref_sink && p_unref)
			p_unref(p_ref_sink(dict_val));
		return;
	}

	inv_val = p_v_new_strv(NULL, 0);
	payload = p_v_new("(s@a{sv}@as)", iface_name, dict_val, inv_val);
	p_emit_sig(conn, NULL, obj_path, "org.freedesktop.DBus.Properties",
		   "PropertiesChanged", payload, NULL);
}

static void wrapped_name_acquired(void *conn, const char *name, void *user_data)
{
	static const char *const main_props[] = {
		"HasAccelerometer",
		"AccelerometerOrientation",
		"AccelerometerTilt",
		"HasAmbientLight",
		"LightLevelUnit",
		"LightLevel",
		"HasProximity",
		"ProximityNear",
	};
	static const char *const compass_props[] = {
		"HasCompass",
		"CompassHeading",
	};

	if (real_name_acquired)
		real_name_acquired(conn, name, user_data);

	broadcast_properties(conn, SENSOR_PROXY_PATH, SENSOR_PROXY_NAME,
			     main_vtable, main_user_data,
			     main_props, sizeof(main_props) / sizeof(main_props[0]));
	broadcast_properties(conn, SENSOR_PROXY_COMPASS_PATH, SENSOR_PROXY_COMPASS_IFACE,
			     compass_vtable, compass_user_data,
			     compass_props, sizeof(compass_props) / sizeof(compass_props[0]));
}

unsigned int g_bus_own_name(int bus_type,
			    const char *name,
			    int flags,
			    bus_acquired_fn bus_acquired_handler,
			    name_acquired_fn name_acquired_handler,
			    name_lost_fn name_lost_handler,
			    void *user_data,
			    free_fn user_data_free_func)
{
	typedef unsigned int (*orig_fn)(int, const char *, int,
					bus_acquired_fn, name_acquired_fn,
					name_lost_fn, void *, free_fn);
	static orig_fn orig;

	if (!orig)
		orig = (orig_fn)dlsym(RTLD_NEXT, "g_bus_own_name");

	if (is_iio_sensor_proxy() && name && strcmp(name, SENSOR_PROXY_NAME) == 0 &&
	    name_acquired_handler) {
		real_name_acquired = name_acquired_handler;
		name_acquired_handler = wrapped_name_acquired;
	}

	return orig(bus_type, name, flags, bus_acquired_handler,
		    name_acquired_handler, name_lost_handler,
		    user_data, user_data_free_func);
}

unsigned int g_dbus_connection_register_object(void *conn,
					       const char *object_path,
					       void *interface_info,
					       const void *vtable,
					       void *user_data,
					       free_fn user_data_free_func,
					       void **error)
{
	typedef unsigned int (*orig_fn)(void *, const char *, void *,
					const void *, void *, free_fn, void **);
	static orig_fn orig;

	if (!orig)
		orig = (orig_fn)dlsym(RTLD_NEXT, "g_dbus_connection_register_object");

	if (is_iio_sensor_proxy() && object_path && vtable) {
		if (strcmp(object_path, SENSOR_PROXY_PATH) == 0) {
			main_vtable = (const gdbus_vtable_t *)vtable;
			main_user_data = user_data;
		} else if (strcmp(object_path, SENSOR_PROXY_COMPASS_PATH) == 0) {
			compass_vtable = (const gdbus_vtable_t *)vtable;
			compass_user_data = user_data;
		}
	}

	return orig(conn, object_path, interface_info, vtable, user_data,
		    user_data_free_func, error);
}

static void wrapped_accel_cb(void *sensor, float x, float y, float z, void *user_data)
{
	FILE *f = fopen(SIM_PATH, "r");

	if (f) {
		float sx, sy, sz;
		if (fscanf(f, "%f %f %f", &sx, &sy, &sz) == 3) {
			x = sx;
			y = sy;
			z = sz;
		}
		fclose(f);
	}

	/* #104: SLPI reports X and Y with the opposite sign of what
	 * iio-sensor-proxy's orientation mapping expects. A simulated
	 * vector (file present and parsed) is already in proxy space.
	 */
	if (!f) {
		x = -x;
		y = -y;
	}

	if (real_accel_cb)
		real_accel_cb(sensor, x, y, z, user_data);
}

unsigned long g_signal_connect_data(void *instance,
				    const char *detailed_signal,
				    void *c_handler,
				    void *data,
				    void *destroy_data,
				    int connect_flags)
{
	typedef unsigned long (*orig_fn)(void *, const char *, void *,
					 void *, void *, int);
	typedef const char *(*type_name_fn)(void *);
	static orig_fn orig;
	static type_name_fn p_type_name;

	if (!orig) {
		orig = (orig_fn)dlsym(RTLD_NEXT, "g_signal_connect_data");
		p_type_name = (type_name_fn)dlsym(RTLD_DEFAULT, "g_type_name_from_instance");
	}

	if (is_iio_sensor_proxy() && instance && detailed_signal && c_handler &&
	    strcmp(detailed_signal, "measurement") == 0 && p_type_name) {
		const char *tname = p_type_name(instance);
		if (tname && strcmp(tname, "SSCSensorAccelerometer") == 0) {
			real_accel_cb = (accel_cb_t)c_handler;
			c_handler = (void *)wrapped_accel_cb;
		}
	}

	return orig(instance, detailed_signal, c_handler, data,
		    destroy_data, connect_flags);
}

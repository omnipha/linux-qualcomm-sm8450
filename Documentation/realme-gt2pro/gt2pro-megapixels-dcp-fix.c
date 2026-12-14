/* SPDX-License-Identifier: BSD-3-Clause */
/*
 * Runtime LD_PRELOAD .dcp calibration discovery fix for megapixels 2.1.0-1 on
 * realme GT 2 Pro (SM8450, #107):
 *
 * In megapixels 2.1.0-1, find_calibration_by_model() has two defects:
 *   1. It loops over a `char *` format pointer with `fmt++` instead of an array
 *      of format strings (`config/%s,%s.dcp`), walking into adjacent `.rodata`
 *      strings (`XDG_CONFIG_HOME`, `%s/.config`, etc.) until `access(".config")`
 *      succeeds when `$PWD` contains `.config`.
 *   2. find_calibration() only tests the first NUL-terminated string in
 *      `/proc/device-tree/compatible` and ignores the return value of
 *      find_calibration_by_model() (always returning true), so
 *      libdng_load_calibration_file() is called on `".config"` (or garbage),
 *      fails, and leaves libdng_new()'s identity ColorMatrix1.
 *
 * This helper intercepts the `access("config/<model>,<sensor>.dcp", F_OK)`
 * probe from the megapixels binary, searches standard config directories across
 * all NUL-separated compatible strings in `/proc/device-tree/compatible`:
 *   1. $XDG_CONFIG_HOME/megapixels/config/<compat>,<sensor>.dcp
 *      (or $HOME/.config/megapixels/config/<compat>,<sensor>.dcp)
 *   2. /etc/megapixels/config/<compat>,<sensor>.dcp
 *   3. /usr/share/megapixels/config/<compat>,<sensor>.dcp
 *   4. config/<compat>,<sensor>.dcp
 * If found, it redirects libdng_load_calibration_file() to that .dcp file.
 * If not found, it terminates the broken `fmt++` loop on the immediate
 * `"onfig/..."` probe and skips loading `".config"` / `"onfig/..."`, leaving
 * the uncalibrated default cleanly intact.
 */

#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

enum dcp_lookup_state {
	DCP_STATE_NONE = 0,
	DCP_STATE_FOUND = 1,
	DCP_STATE_NOT_FOUND = 2,
};

typedef int (*access_fn)(const char *pathname, int mode);
typedef int (*libdng_load_calibration_file_fn)(void *dng, const char *path);

static __thread int tls_dcp_state;
static __thread char tls_dcp_path[PATH_MAX];
static __thread char tls_dcp_sensor[128];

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

static int caller_is_megapixels_exe(void *ret_addr)
{
	Dl_info info;
	const char *base;

	if (!ret_addr || !dladdr(ret_addr, &info) || !info.dli_fname)
		return 0;
	base = strrchr(info.dli_fname, '/');
	base = base ? (base + 1) : info.dli_fname;
	return strcmp(base, "megapixels") == 0;
}

static int is_regular_readable_file(access_fn real_access, const char *path)
{
	struct stat st;

	if (!path || !path[0])
		return 0;
	if (stat(path, &st) != 0 || !S_ISREG(st.st_mode))
		return 0;
	return real_access(path, R_OK) == 0;
}

static int find_dcp_for_compat(access_fn real_access, const char *compat,
			       const char *sensor, char *out, size_t out_len)
{
	const char *xdg = getenv("XDG_CONFIG_HOME");
	const char *home = getenv("HOME");
	char user_cfg[PATH_MAX];
	int n;

	if (!compat || !compat[0] || !sensor || !sensor[0])
		return 0;

	if (xdg && xdg[0]) {
		n = snprintf(out, out_len, "%s/megapixels/config/%s,%s.dcp",
			     xdg, compat, sensor);
		if (n > 0 && (size_t)n < out_len &&
		    is_regular_readable_file(real_access, out))
			return 1;
	} else if (home && home[0]) {
		n = snprintf(user_cfg, sizeof(user_cfg), "%s/.config", home);
		if (n > 0 && (size_t)n < sizeof(user_cfg)) {
			n = snprintf(out, out_len, "%s/megapixels/config/%s,%s.dcp",
				     user_cfg, compat, sensor);
			if (n > 0 && (size_t)n < out_len &&
			    is_regular_readable_file(real_access, out))
				return 1;
		}
	}

	n = snprintf(out, out_len, "/etc/megapixels/config/%s,%s.dcp",
		     compat, sensor);
	if (n > 0 && (size_t)n < out_len &&
	    is_regular_readable_file(real_access, out))
		return 1;

	n = snprintf(out, out_len, "/usr/share/megapixels/config/%s,%s.dcp",
		     compat, sensor);
	if (n > 0 && (size_t)n < out_len &&
	    is_regular_readable_file(real_access, out))
		return 1;

	n = snprintf(out, out_len, "config/%s,%s.dcp", compat, sensor);
	if (n > 0 && (size_t)n < out_len &&
	    is_regular_readable_file(real_access, out))
		return 1;

	return 0;
}

static int resolve_dcp_across_compatibles(access_fn real_access,
					  const char *fallback_model,
					  const char *sensor,
					  char *out, size_t out_len)
{
	char dt_buf[512];
	int fd;
	ssize_t n;

	fd = open("/proc/device-tree/compatible", O_RDONLY | O_CLOEXEC);
	if (fd >= 0) {
		n = read(fd, dt_buf, sizeof(dt_buf) - 1);
		close(fd);
		if (n > 0) {
			size_t pos = 0;
			dt_buf[n] = '\0';
			while (pos < (size_t)n) {
				const char *compat = dt_buf + pos;
				size_t len = strlen(compat);
				if (len > 0 &&
				    find_dcp_for_compat(real_access, compat,
							sensor, out, out_len))
					return 1;
				pos += len + 1;
			}
		}
	}

	return find_dcp_for_compat(real_access, fallback_model, sensor,
				   out, out_len);
}

static int parse_config_dcp_probe(const char *pathname, char *model,
				  size_t model_len, char *sensor,
				  size_t sensor_len)
{
	const char *rest;
	const char *comma;
	const char *dot;
	size_t mlen, slen;

	if (!pathname || strncmp(pathname, "config/", 7) != 0)
		return 0;

	rest = pathname + 7;
	comma = strrchr(rest, ',');
	if (!comma || comma == rest)
		return 0;

	dot = strstr(comma + 1, ".dcp");
	if (!dot || dot[4] != '\0' || dot == comma + 1)
		return 0;

	mlen = (size_t)(comma - rest);
	slen = (size_t)(dot - (comma + 1));
	if (mlen >= model_len || slen >= sensor_len)
		return 0;

	memcpy(model, rest, mlen);
	model[mlen] = '\0';
	memcpy(sensor, comma + 1, slen);
	sensor[slen] = '\0';
	return 1;
}

int access(const char *pathname, int mode)
{
	static access_fn real_access;

	if (!real_access)
		real_access = (access_fn)dlsym(RTLD_NEXT, "access");
	if (!real_access)
		return -1;

	if (is_megapixels() && mode == F_OK &&
	    caller_is_megapixels_exe(__builtin_return_address(0))) {
		char model[256];
		char sensor[128];

		if (parse_config_dcp_probe(pathname, model, sizeof(model),
					   sensor, sizeof(sensor))) {
			tls_dcp_path[0] = '\0';
			snprintf(tls_dcp_sensor, sizeof(tls_dcp_sensor), "%s",
				 sensor);

			if (resolve_dcp_across_compatibles(real_access, model,
							   sensor, tls_dcp_path,
							   sizeof(tls_dcp_path))) {
				tls_dcp_state = DCP_STATE_FOUND;
				return 0;
			}

			tls_dcp_state = DCP_STATE_NOT_FOUND;
			errno = ENOENT;
			return -1;
		}

		/*
		 * Immediately terminate find_calibration_by_model()'s broken
		 * `fmt++` loop on its second iteration ("onfig/...") when no
		 * .dcp exists, before it reads adjacent .rodata or ".config".
		 */
		if (tls_dcp_state == DCP_STATE_NOT_FOUND &&
		    strncmp(pathname, "onfig/", 6) == 0)
			return 0;
	}

	return real_access(pathname, mode);
}

int libdng_load_calibration_file(void *dng, const char *path)
{
	static libdng_load_calibration_file_fn real_fn;

	if (!real_fn)
		real_fn = (libdng_load_calibration_file_fn)dlsym(
			RTLD_NEXT, "libdng_load_calibration_file");

	if (is_megapixels() &&
	    caller_is_megapixels_exe(__builtin_return_address(0))) {
		if (tls_dcp_state == DCP_STATE_FOUND && tls_dcp_path[0]) {
			int rc;
			char resolved[PATH_MAX];

			snprintf(resolved, sizeof(resolved), "%s", tls_dcp_path);
			tls_dcp_state = DCP_STATE_NONE;
			tls_dcp_path[0] = '\0';
			tls_dcp_sensor[0] = '\0';

			rc = real_fn ? real_fn(dng, resolved) : 0;
			fprintf(stderr,
				"gt2pro-megapixels-dcp-fix: loaded %s (rc=%d)\n",
				resolved, rc);
			return rc;
		}

		if (tls_dcp_state == DCP_STATE_NOT_FOUND) {
			char sensor[128];

			snprintf(sensor, sizeof(sensor), "%s",
				 tls_dcp_sensor[0] ? tls_dcp_sensor : "unknown");
			tls_dcp_state = DCP_STATE_NONE;
			tls_dcp_path[0] = '\0';
			tls_dcp_sensor[0] = '\0';

			fprintf(stderr,
				"gt2pro-megapixels-dcp-fix: no calibration .dcp for %s; using uncalibrated default\n",
				sensor);
			return 0;
		}
	}

	return real_fn ? real_fn(dng, path) : 0;
}

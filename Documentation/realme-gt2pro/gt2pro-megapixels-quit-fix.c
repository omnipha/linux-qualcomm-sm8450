/* SPDX-License-Identifier: BSD-3-Clause */
/*
 * Runtime LD_PRELOAD teardown fix for megapixels 2.1.0-1 on realme GT 2 Pro
 * (SM8450 / freedreno FD730, #107):
 *
 * Upstream megapixels (2.1.0 tag 5fb1f24 and master 578b147, as well as Debian
 * 2.1.0-1) guards shutdown() in src/main.c behind #ifdef DEBUG, so release
 * builds compile shutdown() to a no-op and return from main() / exit(0) while
 * megapixels-io, megapixels-pr, and megapixels-zb are still running. During
 * exit(0), libLLVM.so.22.1 / Mesa global destructors race with active
 * process_image_for_preview() glTexImage2D / glReadPixels calls on FD730 and
 * intermittently SIGSEGV in libgallium. Furthermore, upstream
 * mp_io_pipeline_stop() in src/io_pipeline.c frees io_pipeline before calling
 * mp_process_pipeline_stop(), which races/deadlocks when megapixels-pr calls
 * mp_io_pipeline_release_buffer().
 *
 * This wrapper tracks the three MPPipeline contexts/threads (megapixels-io,
 * megapixels-pr, megapixels-zb) and the active capture GSource via public GLib
 * and prctl(PR_SET_NAME) hooks (no binary offsets or GLib headers required),
 * and runs ordered teardown before g_application_quit(), window close-request,
 * or g_application_run() return:
 *   1. g_source_destroy(capture_source)
 *   2. sync io_pipeline (drain in-flight on_frame / update_state)
 *   3. stop & pthread_join megapixels-pr (while io_pipeline can still release buffers)
 *   4. stop & pthread_join megapixels-zb
 *   5. stop & pthread_join megapixels-io
 */

#define _GNU_SOURCE
#include <dlfcn.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdint.h>
#include <string.h>
#include <sys/prctl.h>
#include <unistd.h>

#define G_PRIORITY_LOW_VAL 300

enum {
	SLOT_IO = 0,
	SLOT_PR = 1,
	SLOT_ZB = 2,
	SLOT_COUNT = 3,
};

struct pipeline_slot {
	pthread_t tid;
	void *loop;
	void *ctx;
	int active;
};

struct sync_waiter {
	pthread_mutex_t mu;
	pthread_cond_t cond;
	int done;
};

typedef void (*g_main_loop_run_fn)(void *loop);
typedef void *(*g_main_loop_get_context_fn)(void *loop);
typedef void (*g_main_loop_quit_fn)(void *loop);
typedef void (*g_main_context_wakeup_fn)(void *ctx);
typedef void (*g_main_context_invoke_full_fn)(void *ctx, int priority,
					      int (*fn)(void *), void *data,
					      void (*notify)(void *));
typedef void *(*g_unix_fd_source_new_fn)(int fd, unsigned int condition);
typedef unsigned int (*g_source_attach_fn)(void *source, void *ctx);
typedef void (*g_source_destroy_fn)(void *source);
typedef void *(*g_source_ref_fn)(void *source);
typedef void (*g_source_unref_fn)(void *source);
typedef void (*g_application_quit_fn)(void *app);
typedef int (*g_application_run_fn)(void *app, int argc, char **argv);
typedef void (*gtk_application_add_window_fn)(void *app, void *window);
typedef unsigned long (*g_signal_connect_data_fn)(void *instance,
						  const char *detailed_signal,
						  void *c_handler, void *data,
						  void *destroy_data,
						  int connect_flags);
typedef int (*prctl_fn)(int option, unsigned long arg2, unsigned long arg3,
			unsigned long arg4, unsigned long arg5);

static pthread_once_t syms_once = PTHREAD_ONCE_INIT;
static pthread_mutex_t state_mu = PTHREAD_MUTEX_INITIALIZER;

static struct pipeline_slot slots[SLOT_COUNT];
static void *capture_source;
static int torn_down;

static __thread void *tls_loop;
static __thread void *tls_ctx;
static __thread void *tls_last_fd_source;

static g_main_loop_run_fn real_g_main_loop_run;
static g_main_loop_get_context_fn p_g_main_loop_get_context;
static g_main_loop_quit_fn p_g_main_loop_quit;
static g_main_context_wakeup_fn p_g_main_context_wakeup;
static g_main_context_invoke_full_fn p_g_main_context_invoke_full;
static g_unix_fd_source_new_fn real_g_unix_fd_source_new;
static g_source_attach_fn real_g_source_attach;
static g_source_destroy_fn real_g_source_destroy;
static g_source_ref_fn p_g_source_ref;
static g_source_unref_fn p_g_source_unref;
static g_application_quit_fn real_g_application_quit;
static g_application_run_fn real_g_application_run;
static gtk_application_add_window_fn real_gtk_application_add_window;
static g_signal_connect_data_fn p_g_signal_connect_data;
static prctl_fn real_prctl;

static void resolve_syms(void)
{
	real_g_main_loop_run =
		(g_main_loop_run_fn)dlsym(RTLD_NEXT, "g_main_loop_run");
	p_g_main_loop_get_context =
		(g_main_loop_get_context_fn)dlsym(RTLD_NEXT, "g_main_loop_get_context");
	p_g_main_loop_quit =
		(g_main_loop_quit_fn)dlsym(RTLD_NEXT, "g_main_loop_quit");
	p_g_main_context_wakeup =
		(g_main_context_wakeup_fn)dlsym(RTLD_NEXT, "g_main_context_wakeup");
	p_g_main_context_invoke_full =
		(g_main_context_invoke_full_fn)dlsym(RTLD_NEXT, "g_main_context_invoke_full");
	real_g_unix_fd_source_new =
		(g_unix_fd_source_new_fn)dlsym(RTLD_NEXT, "g_unix_fd_source_new");
	real_g_source_attach =
		(g_source_attach_fn)dlsym(RTLD_NEXT, "g_source_attach");
	real_g_source_destroy =
		(g_source_destroy_fn)dlsym(RTLD_NEXT, "g_source_destroy");
	p_g_source_ref =
		(g_source_ref_fn)dlsym(RTLD_NEXT, "g_source_ref");
	p_g_source_unref =
		(g_source_unref_fn)dlsym(RTLD_NEXT, "g_source_unref");
	real_g_application_quit =
		(g_application_quit_fn)dlsym(RTLD_NEXT, "g_application_quit");
	real_g_application_run =
		(g_application_run_fn)dlsym(RTLD_NEXT, "g_application_run");
	real_gtk_application_add_window =
		(gtk_application_add_window_fn)dlsym(RTLD_NEXT, "gtk_application_add_window");
	p_g_signal_connect_data =
		(g_signal_connect_data_fn)dlsym(RTLD_NEXT, "g_signal_connect_data");
	real_prctl = (prctl_fn)dlsym(RTLD_NEXT, "prctl");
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

static int sync_unlock_cb(void *user_data)
{
	struct sync_waiter *w = (struct sync_waiter *)user_data;

	pthread_mutex_lock(&w->mu);
	w->done = 1;
	pthread_cond_signal(&w->cond);
	pthread_mutex_unlock(&w->mu);
	return 0;
}

static void sync_pipeline_ctx(void *ctx)
{
	struct sync_waiter w;

	if (!ctx || !p_g_main_context_invoke_full)
		return;

	pthread_mutex_init(&w.mu, NULL);
	pthread_cond_init(&w.cond, NULL);
	w.done = 0;

	p_g_main_context_invoke_full(ctx, G_PRIORITY_LOW_VAL,
				     sync_unlock_cb, &w, NULL);

	pthread_mutex_lock(&w.mu);
	while (!w.done)
		pthread_cond_wait(&w.cond, &w.mu);
	pthread_mutex_unlock(&w.mu);

	pthread_cond_destroy(&w.cond);
	pthread_mutex_destroy(&w.mu);
}

static void stop_slot(const struct pipeline_slot *slot)
{
	if (!slot->tid || pthread_equal(pthread_self(), slot->tid))
		return;
	if (slot->loop && p_g_main_loop_quit)
		p_g_main_loop_quit(slot->loop);
	if (slot->ctx && p_g_main_context_wakeup)
		p_g_main_context_wakeup(slot->ctx);
	pthread_join(slot->tid, NULL);
}

static void ordered_teardown(void)
{
	struct pipeline_slot io_slot, pr_slot, zb_slot;
	void *src;

	if (!is_megapixels())
		return;
	ensure_syms();

	pthread_mutex_lock(&state_mu);
	if (torn_down) {
		pthread_mutex_unlock(&state_mu);
		return;
	}
	torn_down = 1;
	src = capture_source;
	capture_source = NULL;
	io_slot = slots[SLOT_IO];
	pr_slot = slots[SLOT_PR];
	zb_slot = slots[SLOT_ZB];
	slots[SLOT_IO].tid = 0;
	slots[SLOT_PR].tid = 0;
	slots[SLOT_ZB].tid = 0;
	pthread_mutex_unlock(&state_mu);

	if (src) {
		if (real_g_source_destroy)
			real_g_source_destroy(src);
		if (p_g_source_unref)
			p_g_source_unref(src);
	}

	if (io_slot.active && io_slot.ctx &&
	    !pthread_equal(pthread_self(), io_slot.tid)) {
		sync_pipeline_ctx(io_slot.ctx);

		pthread_mutex_lock(&state_mu);
		src = capture_source;
		capture_source = NULL;
		pthread_mutex_unlock(&state_mu);
		if (src) {
			if (real_g_source_destroy)
				real_g_source_destroy(src);
			if (p_g_source_unref)
				p_g_source_unref(src);
			sync_pipeline_ctx(io_slot.ctx);
		}
	}

	stop_slot(&pr_slot);
	stop_slot(&zb_slot);
	stop_slot(&io_slot);
}

static int on_window_close_request(void *window, void *user_data)
{
	(void)window;
	(void)user_data;
	ordered_teardown();
	return 0;
}

void g_main_loop_run(void *loop)
{
	void *ctx;
	int i;

	ensure_syms();
	if (!real_g_main_loop_run)
		return;

	if (!is_megapixels()) {
		real_g_main_loop_run(loop);
		return;
	}

	ctx = p_g_main_loop_get_context ? p_g_main_loop_get_context(loop) : NULL;
	tls_loop = loop;
	tls_ctx = ctx;

	real_g_main_loop_run(loop);

	pthread_mutex_lock(&state_mu);
	for (i = 0; i < SLOT_COUNT; i++) {
		if (slots[i].loop == loop)
			slots[i].active = 0;
	}
	pthread_mutex_unlock(&state_mu);

	tls_loop = NULL;
	tls_ctx = NULL;
}

int prctl(int option, ...)
{
	va_list ap;
	unsigned long a2, a3, a4, a5;
	int rc;

	ensure_syms();
	va_start(ap, option);
	a2 = va_arg(ap, unsigned long);
	a3 = va_arg(ap, unsigned long);
	a4 = va_arg(ap, unsigned long);
	a5 = va_arg(ap, unsigned long);
	va_end(ap);

	rc = real_prctl ? real_prctl(option, a2, a3, a4, a5) : -1;
	if (rc == 0 && option == PR_SET_NAME && a2 != 0 && is_megapixels() &&
	    tls_loop && tls_ctx) {
		const char *name = (const char *)(uintptr_t)a2;
		int slot = -1;

		if (strcmp(name, "megapixels-io") == 0)
			slot = SLOT_IO;
		else if (strcmp(name, "megapixels-pr") == 0)
			slot = SLOT_PR;
		else if (strcmp(name, "megapixels-zb") == 0)
			slot = SLOT_ZB;

		if (slot >= 0) {
			pthread_mutex_lock(&state_mu);
			if (!torn_down) {
				slots[slot].tid = pthread_self();
				slots[slot].loop = tls_loop;
				slots[slot].ctx = tls_ctx;
				slots[slot].active = 1;
			}
			pthread_mutex_unlock(&state_mu);
		}
	}

	return rc;
}

void *g_unix_fd_source_new(int fd, unsigned int condition)
{
	void *src;

	ensure_syms();
	src = real_g_unix_fd_source_new ?
		real_g_unix_fd_source_new(fd, condition) : NULL;
	if (src && is_megapixels())
		tls_last_fd_source = src;
	return src;
}

unsigned int g_source_attach(void *source, void *context)
{
	void *old = NULL;

	ensure_syms();
	if (is_megapixels() && source && source == tls_last_fd_source) {
		tls_last_fd_source = NULL;
		pthread_mutex_lock(&state_mu);
		if (!torn_down) {
			old = capture_source;
			capture_source = p_g_source_ref ?
				p_g_source_ref(source) : source;
		}
		pthread_mutex_unlock(&state_mu);
		if (old && p_g_source_unref)
			p_g_source_unref(old);
	}

	return real_g_source_attach ? real_g_source_attach(source, context) : 0;
}

void g_source_destroy(void *source)
{
	void *old = NULL;

	ensure_syms();
	if (is_megapixels() && source) {
		pthread_mutex_lock(&state_mu);
		if (source == capture_source) {
			old = capture_source;
			capture_source = NULL;
		}
		pthread_mutex_unlock(&state_mu);
	}

	if (real_g_source_destroy)
		real_g_source_destroy(source);
	if (old && p_g_source_unref)
		p_g_source_unref(old);
}

void gtk_application_add_window(void *app, void *window)
{
	ensure_syms();
	if (real_gtk_application_add_window)
		real_gtk_application_add_window(app, window);
	if (is_megapixels() && window && p_g_signal_connect_data) {
		p_g_signal_connect_data(window, "close-request",
					(void *)on_window_close_request,
					NULL, NULL, 0);
	}
}

void g_application_quit(void *app)
{
	ensure_syms();
	ordered_teardown();
	if (real_g_application_quit)
		real_g_application_quit(app);
}

int g_application_run(void *app, int argc, char **argv)
{
	int rc;

	ensure_syms();
	rc = real_g_application_run ?
		real_g_application_run(app, argc, argv) : 1;
	ordered_teardown();
	return rc;
}

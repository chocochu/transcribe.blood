// Adapter for the pinned transcribe.cpp C API. No audio buffering or scheduling here.
#include <transcribe.h>
#include <transcribe/parakeet.h>
#include "../../../shared/platform.h"
#include <limits.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    struct transcribe_session *session;
    atomic_bool abort;
} decoder;

static bool interrupted(void *user) {
    return atomic_load(&((decoder *)user)->abort);
}

static void diagnostic(transcribe_log_level level, const char *msg, void *user) {
    (void)level;
    (void)user;
    if (strncmp(msg, "gpu_interval ", 13) == 0) fprintf(stderr, "%s\n", msg);
}

void tb_quiet(void) {
    transcribe_log_set(getenv("PHASE0_METAL") ? diagnostic : NULL, NULL);
}

typedef struct {
    uint64_t handle, max_samples, languages;
    bool streaming, detect;
} info;

int tb_load(const char *path, info *out) {
    struct transcribe_model_load_params params;
    transcribe_model_load_params_init(&params);
    struct transcribe_model *m = NULL;
    int rc = load_backends();
    // Never fall back to the CPU unless TRANSCRIBE_BACKENDS=cpu asks for it.
    bool cpu = transcribe_allowed_backends() == TRANSCRIBE_BACKEND_MASK_CPU;
    params.backend = cpu ? TRANSCRIBE_BACKEND_CPU : GPU_BACKEND;
    if (!rc) rc = transcribe_model_load_file(path, &params, &m);
    if (rc) return rc;
    struct transcribe_capabilities c;
    transcribe_capabilities_init(&c);
    rc = transcribe_model_get_capabilities(m, &c);
    struct transcribe_device_info device;
    transcribe_device_info_init(&device);
    if (!rc) rc = transcribe_device_get_info(transcribe_model_device(m), &device);
    if (!rc && (!device.kind || strcmp(device.kind, cpu ? "cpu" : GPU_KIND))) rc = TRANSCRIBE_ERR_BACKEND;
    if (!rc && c.native_sample_rate != 16000) rc = TRANSCRIBE_ERR_SAMPLE_RATE;
    if (rc) {
        transcribe_model_free(m);
        return rc;
    }
    *out = (info){
        .handle = (uintptr_t)m,
        .max_samples = c.max_audio_ms > 0 && c.max_audio_ms < INT_MAX / 16 ? c.max_audio_ms * 16 : INT_MAX,
        .languages = c.n_languages,
        .streaming = c.supports_streaming &&
            transcribe_model_accepts_ext_kind(m, TRANSCRIBE_EXT_SLOT_STREAM,
                                              TRANSCRIBE_EXT_KIND_PARAKEET_BUFFERED_STREAM),
        .detect = c.supports_language_detect,
    };
    return TRANSCRIBE_OK;
}

const char *tb_language(const struct transcribe_model *m, uint64_t index) {
    struct transcribe_capabilities c;
    transcribe_capabilities_init(&c);
    if (transcribe_model_get_capabilities(m, &c) || index >= (uint64_t)c.n_languages) return NULL;
    return c.languages[index];
}

int tb_open(struct transcribe_model *m, uint64_t *out) {
    decoder *d = calloc(1, sizeof(*d));
    if (!d) return TRANSCRIBE_ERR_OOM;
    atomic_init(&d->abort, false);
    int rc = transcribe_session_init(m, NULL, &d->session);
    if (rc) {
        free(d);
        return rc;
    }
    transcribe_set_abort_callback(d->session, interrupted, d);
    *out = (uintptr_t)d;
    return TRANSCRIBE_OK;
}

void tb_close(decoder *d) {
    transcribe_session_free(d->session);
    free(d);
}

static struct transcribe_run_params options(const char *language) {
    struct transcribe_run_params p;
    transcribe_run_params_init(&p);
    p.language = *language ? language : NULL;
    p.timestamps = TRANSCRIBE_TIMESTAMPS_NONE;
    return p;
}

int tb_run(decoder *d, const float *pcm, size_t n, const char *language) {
    if (n > INT_MAX) return TRANSCRIBE_ERR_INVALID_ARG;
    transcribe_stream_reset(d->session);
    struct transcribe_run_params p = options(language);
    return transcribe_run(d->session, pcm, (int)n, &p);
}

void tb_interrupt(decoder *d, bool stop) { atomic_store(&d->abort, stop); }

int tb_begin(decoder *d, const char *language, int chunk_ms) {
    transcribe_stream_reset(d->session);
    struct transcribe_run_params p = options(language);
    struct transcribe_parakeet_buffered_stream_ext ext;
    transcribe_parakeet_buffered_stream_ext_init(&ext);
    ext.left_ms = 5600;
    ext.chunk_ms = ext.right_ms = chunk_ms;
    struct transcribe_stream_params sp;
    transcribe_stream_params_init(&sp);
    sp.family = &ext.ext;
    return transcribe_stream_begin(d->session, &p, &sp);
}

int tb_feed(decoder *d, const float *pcm, size_t n) {
    if (n > INT_MAX) return TRANSCRIBE_ERR_INVALID_ARG;
    return transcribe_stream_feed(d->session, pcm, (int)n, NULL);
}

int tb_flush(decoder *d) { return transcribe_stream_finalize(d->session, NULL); }
const char *tb_text(decoder *d) { return transcribe_full_text(d->session); }
const char *tb_detected(decoder *d) { return transcribe_detected_language(d->session); }

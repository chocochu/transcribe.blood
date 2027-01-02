#include "internal.h"

#include <limits.h>

// Shared Blood boxes take an exclusive lease even for a read. Ordinary
// callers wait, but a callback must never wait on a second model. Concurrent
// callbacks could each be holding the other's lease. C metadata is lock-free.
static _Thread_local unsigned lease_depth;

bool acquire_model(const Model *m) {
    tb_mutex_t *lock = (tb_mutex_t *)&m->lease;
    if (lease_depth) {
        if (!tb_mutex_trylock(lock)) return false;
    } else {
        if (!tb_mutex_lock(lock)) return false;
    }
    if (blood_thread_enter()) {
        tb_mutex_unlock(lock);
        return false;
    }
    lease_depth++;
    return true;
}

void release_model(const Model *m) {
    lease_depth--;
    blood_thread_leave();
    tb_mutex_unlock((tb_mutex_t *)&m->lease);
}

void drop_handle(uint64_t handle, void (*destroy)(uint64_t)) {
    if (!handle) return;
    blood_thread_enter();
    destroy(handle);
    checked_call(0);
    blood_thread_leave();
}

// The string table and capability pointers become immutable at publication.
static void tb_metadata(uint64_t address, const uint8_t *key, size_t nk, const uint8_t *value, size_t nv) {
    Model *m = (Model *)address;
    if (m->oom) return;
    struct Metadata *items = realloc(m->metadata, (m->n_metadata + 1) * sizeof *items);
    if (!items) {
        m->oom = true;
        return;
    }
    m->metadata = items;
    struct Metadata *entry = &items[m->n_metadata++];
    entry->key = copy_text(key, nk);
    entry->value = copy_text(value, nv);
    m->oom = !entry->key || !entry->value;
}

static void tb_language(uint64_t address, const uint8_t *code, size_t length) {
    Model *m = (Model *)address;
    if (m->oom) return;
    char **languages = realloc(m->languages, ((size_t)m->caps.n_languages + 1) * sizeof *languages);
    if (!languages) {
        m->oom = true;
        return;
    }
    m->languages = languages;
    char *lang = copy_text(code, length);
    if (lang) languages[m->caps.n_languages++] = lang;
    else m->oom = true;
}

static int64_t max_audio_ms(const Model *m, int32_t context) {
    // v0.6.0's advertised Qwen limit reserves 48 prompt and 256 output tokens.
    return context > 304 ? (int64_t)(context - 304) * m->ms_per_token : 0;
}

static void tb_qwen(uint64_t address, bool detect, uint32_t context, uint64_t kv_elements, uint32_t hop) {
    Model *m = (Model *)address;
    m->family = QWEN;
    m->context = context;
    m->kv_elements = kv_elements;
    m->ms_per_token = (int32_t)(8ULL * hop * 1000 / 16000);
    m->caps.supports_language_detect = detect;
    m->caps.supports_streaming = true;
    m->caps.max_audio_ms = max_audio_ms(m, m->context);
}

static void tb_parakeet(uint64_t address, bool streaming, bool detect, bool long_form) {
    Model *m = (Model *)address;
    m->family = PARAKEET;
    m->caps.max_timestamp_kind = TRANSCRIBE_TIMESTAMPS_TOKEN;
    m->caps.supports_streaming = streaming;
    m->long_form = long_form;
    m->caps.supports_language_detect = detect;
}

static void tb_tiny(uint64_t address) {
    Model *m = (Model *)address;
    m->family = TINYASR;
    m->caps.supports_streaming = true;
    m->caps.max_timestamp_kind = TRANSCRIBE_TIMESTAMPS_WORD;
    m->long_form = true;
}

static void tb_cohere(uint64_t address) {
    Model *m = (Model *)address;
    m->family = COHERE;
    m->caps.supports_language_detect = true;
    m->caps.max_timestamp_kind = TRANSCRIBE_TIMESTAMPS_SEGMENT;
    m->long_form = true;
}

// Silero and TinyASR never use the GPU.
static bool on_cpu(const Model *m) { return m->family == SILERO || m->family == TINYASR; }

static void tb_vad_model(uint64_t address, uint64_t handle) {
    Model *m = (Model *)address;
    m->family = SILERO;
    m->handle = handle;
}

static void tb_whisper(uint64_t address, bool detect, bool translate, bool timestamps) {
    static const char *const targets[] = {"en"};
    Model *m = (Model *)address;
    m->family = WHISPER;
    m->caps.supports_language_detect = detect;
    m->caps.max_timestamp_kind = timestamps ? TRANSCRIBE_TIMESTAMPS_SEGMENT : TRANSCRIBE_TIMESTAMPS_NONE;
    m->caps.supports_translate = translate;
    if (translate) {
        // Whisper's translation task always decodes English.
        m->caps.n_translate_target_languages = 1;
        m->caps.translate_target_languages = targets;
    }
}

const char *transcribe_model_meta_val_str(const Model *m, const char *key) {
    if (m && key) {
        for (size_t i = 0; i < m->n_metadata; ++i) {
            if (!strcmp(m->metadata[i].key, key)) return m->metadata[i].value;
        }
    }
    return "";
}

const char *transcribe_model_arch_string(const Model *m) {
    return transcribe_model_meta_val_str(m, "general.architecture");
}

const char *transcribe_model_variant_string(const Model *m) {
    return transcribe_model_meta_val_str(m, "stt.variant");
}

uint32_t transcribe_model_roles(const Model *m) {
    if (!m) return 0;
    return m->family == SILERO ? TRANSCRIBE_ROLE_VAD : TRANSCRIBE_ROLE_ASR;
}

const char *transcribe_model_backend(const Model *m) {
    if (!m || !m->handle) return "";
    return device_backend_name(m->device);
}

transcribe_device_t transcribe_model_device(const Model *m) {
    if (!m || !m->handle) return NULL;
    return m->device;
}

Status transcribe_model_get_capabilities(const Model *m, struct transcribe_capabilities *out) {
    if (!m) return TRANSCRIBE_ERR_INVALID_ARG;
    CHECK(out, supports_streaming);
    if (m->family == SILERO) return TRANSCRIBE_ERR_UNSUPPORTED_ROLE;
    struct transcribe_capabilities caps = m->caps;
    WRITE(out, caps);
    return TRANSCRIBE_OK;
}

bool transcribe_model_accepts_ext_kind(const Model *m, transcribe_ext_slot slot, uint32_t kind) {
    if (!m) return false;
    if (slot == TRANSCRIBE_EXT_SLOT_RUN)
        return m->family == WHISPER && kind == TRANSCRIBE_EXT_KIND_WHISPER_RUN;
    return slot == TRANSCRIBE_EXT_SLOT_STREAM && m->family == PARAKEET && m->caps.supports_streaming
        && kind == TRANSCRIBE_EXT_KIND_PARAKEET_BUFFERED_STREAM;
}

bool transcribe_model_supports(const Model *m, transcribe_feature feature) {
    if (!m) return false;
    if (m->family == SILERO) return feature == TRANSCRIBE_FEATURE_CANCELLATION;
    switch (feature) {
        case TRANSCRIBE_FEATURE_CANCELLATION:
            return true;
        case TRANSCRIBE_FEATURE_VOCABULARY:
            return m->family != TINYASR && m->family != COHERE;
        case TRANSCRIBE_FEATURE_CONTEXT_PROMPT:
            return m->family == QWEN || m->family == WHISPER;
        case TRANSCRIBE_FEATURE_INITIAL_PROMPT:
        case TRANSCRIBE_FEATURE_TEMPERATURE_FALLBACK:
        case TRANSCRIBE_FEATURE_TRANSCRIPT_PREFIX:
            return m->family == WHISPER;
        case TRANSCRIBE_FEATURE_LONG_FORM:
            return m->family == WHISPER || m->long_form;
        default:
            return false;
    }
}

void transcribe_model_free(Model *m) {
    if (!m) return;
    drop_handle(m->handle, m->family == SILERO ? tb_free_vad_model : tb_unload);
    drop_handle(m->tokenizer, tb_free_tokenizer);
    for (size_t i = 0; i < m->n_metadata; ++i) {
        free(m->metadata[i].key);
        free(m->metadata[i].value);
    }
    for (int i = 0; i < m->caps.n_languages; ++i) free(m->languages[i]);
    free(m->languages);
    free(m->metadata);
    tb_mutex_destroy(&m->lease);
    free(m);
}

static transcribe_ffi_Callbacks model_callbacks(void) {
    return (transcribe_ffi_Callbacks){
        .log_error = TB_FN(tb_log_error),
        .metadata = TB_FN(tb_metadata),
        .language = TB_FN(tb_language),
        .qwen = TB_FN(tb_qwen),
        .parakeet = TB_FN(tb_parakeet),
        .vad_model = TB_FN(tb_vad_model),
        .whisper = TB_FN(tb_whisper),
        .tiny = TB_FN(tb_tiny),
        .cohere = TB_FN(tb_cohere),
    };
}

static Status inspect(Model *m, const char *path, bool metadata_only) {
    transcribe_ffi_Callbacks cb = model_callbacks();
    Status status = checked_call(tb_inspect(&cb, (uintptr_t)m, (const uint8_t *)path, strlen(path), metadata_only, &m->tokenizer));
    return m->oom ? TRANSCRIBE_ERR_OOM : status;
}

static Status load(Model *m, const char *path, const struct transcribe_model_load_params *p) {
    Status status = inspect(m, path, p->metadata_only);
    if (status != TRANSCRIBE_OK) return status;
    if (!p->metadata_only) {
        if (on_cpu(m)) {
            bool cpu = p->backend == TRANSCRIBE_BACKEND_AUTO || p->backend == TRANSCRIBE_BACKEND_CPU
                || p->backend == TRANSCRIBE_BACKEND_CPU_ACCEL;
            // Reject incompatible backend requests before calling cpu_device() so the process mask stays unfrozen.
            if (!cpu) return p->device ? TRANSCRIBE_ERR_INVALID_ARG : TRANSCRIBE_ERR_BACKEND;
            transcribe_device_t device = cpu_device();
            if (p->device && p->device != device) return TRANSCRIBE_ERR_INVALID_ARG;
            m->device = device;
        } else {
            status = select_gpu_device(p->backend, p->device, &m->device);
            if (status != TRANSCRIBE_OK) return status;
        }
    }
    if (m->family == SILERO) return TRANSCRIBE_OK;
    if (!p->metadata_only) {
        uint64_t handle = 0;
        transcribe_ffi_Callbacks cb = model_callbacks();
        if (on_cpu(m)) {
            status = checked_call(tb_load_cpu(&cb, (uintptr_t)m, (const uint8_t *)path, strlen(path), &handle));
        } else {
            const char *env = getenv("TRANSCRIBE_NO_MMAP");
            bool no_mmap = p->no_mmap || (env && *env && *env != '0');
            status = checked_call(tb_load(&cb, (uintptr_t)m, (const uint8_t *)path, strlen(path), no_mmap, &handle));
        }
        m->handle = handle;
        if (status != TRANSCRIBE_OK) return status;
        if (m->oom) return TRANSCRIBE_ERR_OOM;
        if (!handle) return TRANSCRIBE_ERR_BACKEND;
    }
    m->caps.native_sample_rate = 16000;
    m->caps.languages = (const char *const *)m->languages;
    return TRANSCRIBE_OK;
}

Status transcribe_model_load_file(const char *path, const struct transcribe_model_load_params *params, Model **out) {
    if (!out) return TRANSCRIBE_ERR_INVALID_ARG;
    *out = NULL;
    if (!path) return TRANSCRIBE_ERR_INVALID_ARG;
    struct transcribe_model_load_params p;
    transcribe_model_load_params_init(&p);
    if (params) {
        CHECK(params, device);
        p.backend = params->backend;
        p.device = params->device;
        if (HAS(params, no_mmap)) p.no_mmap = *(const unsigned char *)&params->no_mmap != 0;
        if (HAS(params, metadata_only)) p.metadata_only = *(const unsigned char *)&params->metadata_only != 0;
    }
    if ((unsigned)p.backend > TRANSCRIBE_BACKEND_ROCM) return TRANSCRIBE_ERR_INVALID_ARG;
    Model *m = calloc(1, sizeof *m);
    if (!m) return TRANSCRIBE_ERR_OOM;
    if (!tb_mutex_init(&m->lease)) {
        free(m);
        return TRANSCRIBE_ERR_BACKEND;
    }
    if (blood_thread_enter()) {
        tb_mutex_destroy(&m->lease);
        free(m);
        return TRANSCRIBE_ERR_BACKEND;
    }
    uint64_t began = tb_now_ns();
    Status status = load(m, path, &p);
    uint64_t finished = tb_now_ns();
    blood_thread_leave();
    if (status != TRANSCRIBE_OK) {
        transcribe_model_free(m);
        return status;
    }
    m->load_ms = (float)(finished - began) / 1.0e6f;
    *out = m;
    return TRANSCRIBE_OK;
}

Status transcribe_session_init(Model *model, const struct transcribe_session_params *params, Session **out) {
    if (!out) return TRANSCRIBE_ERR_INVALID_ARG;
    *out = NULL;
    if (model && model->family == SILERO) return TRANSCRIBE_ERR_UNSUPPORTED_ROLE;
    if (!model || !model->handle) return TRANSCRIBE_ERR_INVALID_ARG;
    int32_t context = model->context, n_ctx = 0;
    if (params) {
        CHECK(params, kv_type);
        if (params->n_threads < 0 || (unsigned)params->kv_type > TRANSCRIBE_KV_TYPE_F16)
            return TRANSCRIBE_ERR_INVALID_ARG;
        if (HAS(params, n_ctx)) {
            if (params->n_ctx < 0) return TRANSCRIBE_ERR_INVALID_ARG;
            n_ctx = params->n_ctx;
            if (n_ctx && n_ctx < context) context = n_ctx;
        }
    }
    Session *s = calloc(1, sizeof *s);
    if (!s) return TRANSCRIBE_ERR_OOM;
    s->model = model;
    s->kv_type = params ? params->kv_type : TRANSCRIBE_KV_TYPE_AUTO;
    s->n_ctx = n_ctx;
    s->limits.effective_n_ctx = context;
    s->limits.effective_max_audio_ms = context ? max_audio_ms(model, context) : model->caps.max_audio_ms;
    s->limits.max_kv_bytes = context * model->kv_elements * (s->kv_type == TRANSCRIBE_KV_TYPE_F32 ? 4 : 2);
    *out = s;
    return TRANSCRIBE_OK;
}

Status transcribe_session_get_limits(const Session *s, struct transcribe_session_limits *out) {
    if (!s) return TRANSCRIBE_ERR_INVALID_ARG;
    CHECK(out, max_kv_bytes);
    struct transcribe_session_limits limits = s->limits;
    WRITE(out, limits);
    return TRANSCRIBE_OK;
}

const Model *transcribe_get_model(const Session *s) { return s ? s->model : NULL; }

void transcribe_session_free(Session *s) {
    if (!s) return;
    clear_session(s);
    free(s->chunks.rows);
    if (s->owns_model) transcribe_model_free(s->model);
    free(s);
}

Status transcribe_open(const char *path, const struct transcribe_model_load_params *load_params,
                       const struct transcribe_session_params *session_params, Session **out) {
    if (!out) return TRANSCRIBE_ERR_INVALID_ARG;
    *out = NULL;
    Model *model;
    Status status = transcribe_model_load_file(path, load_params, &model);
    if (status != TRANSCRIBE_OK) return status;
    status = transcribe_session_init(model, session_params, out);
    if (status == TRANSCRIBE_OK) (*out)->owns_model = true;
    else transcribe_model_free(model);
    return status;
}

void transcribe_close(Session *s) { transcribe_session_free(s); }

int transcribe_tokenize(const Model *m, const char *text, int32_t *tokens, size_t n_max) {
    if (!m || !text || (m->family != QWEN && m->family != WHISPER) || !acquire_model(m)) return INT_MIN;
    // The public API allows a sizing query with a null output buffer.
    int n = tb_tokenize(m->handle, m->tokenizer, text, tokens, tokens ? n_max : 0);
    if (checked_call(0) || (!tokens && n != INT_MIN && n < 0 && n_max >= (size_t)-n)) n = INT_MIN;
    release_model(m);
    return n;
}

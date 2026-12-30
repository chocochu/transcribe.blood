#include "internal.h"

#include <stdatomic.h>
#include <stdio.h>

const char *transcribe_version(void) { return TRANSCRIBE_VERSION; }
const char *transcribe_version_commit(void) { return TRANSCRIBE_COMMIT; }

const char *transcribe_status_string(int status) {
    static const char *const descriptions[] = {
        [TRANSCRIBE_OK] = "ok",
        [TRANSCRIBE_ERR_INVALID_ARG] = "invalid argument",
        [TRANSCRIBE_ERR_NOT_IMPLEMENTED] = "not implemented",
        [TRANSCRIBE_ERR_FILE_NOT_FOUND] = "file not found",
        [TRANSCRIBE_ERR_GGUF] = "gguf load error",
        [TRANSCRIBE_ERR_UNSUPPORTED_ARCH] = "unsupported architecture",
        [TRANSCRIBE_ERR_UNSUPPORTED_VARIANT] = "unsupported variant",
        [TRANSCRIBE_ERR_OOM] = "out of memory",
        [TRANSCRIBE_ERR_BACKEND] = "backend error",
        [TRANSCRIBE_ERR_SAMPLE_RATE] = "sample rate mismatch",
        [TRANSCRIBE_ERR_UNSUPPORTED_LANGUAGE] = "unsupported language",
        [TRANSCRIBE_ERR_UNSUPPORTED_TASK] = "unsupported task",
        [TRANSCRIBE_ERR_UNSUPPORTED_TIMESTAMPS] = "unsupported timestamp granularity",
        [TRANSCRIBE_ERR_ABORTED] = "aborted by callback",
        [TRANSCRIBE_ERR_BAD_STRUCT_SIZE] = "caller-owned struct missing or has bad struct_size",
        [TRANSCRIBE_ERR_UNSUPPORTED_PNC] = "model does not support runtime PNC control (reserved; not currently returned)",
        [TRANSCRIBE_ERR_UNSUPPORTED_ITN] = "model does not support runtime ITN control (reserved; not currently returned)",
        [TRANSCRIBE_ERR_INPUT_TOO_LONG] = "input audio too long for model context",
        [TRANSCRIBE_ERR_OUTPUT_TRUNCATED] = "output truncated: decode hit the context/generation cap before end-of-stream",
        [TRANSCRIBE_ERR_OUTPUT_REPETITION] = "output repetition: decode stopped when the output began repeating itself",
        [TRANSCRIBE_ERR_UNSUPPORTED_ROLE] = "model does not serve the requested role",
        [TRANSCRIBE_ERR_INPUT_TOO_SHORT] = "input audio too short",
    };
    return (unsigned)status < sizeof descriptions / sizeof *descriptions ? descriptions[status] : "unknown status";
}

static void print_log(transcribe_log_level level, const char *message, void *userdata) {
    (void)level;
    (void)userdata;
    fprintf(stderr, "%s\n", message);
}

static _Atomic(transcribe_log_callback) logger = print_log;
static _Atomic(void *) log_data;

void transcribe_log_set(transcribe_log_callback cb, void *userdata) {
    atomic_store(&log_data, userdata);
    atomic_store(&logger, cb);
}

void emit(transcribe_log_level level, const char *message) {
    transcribe_log_callback cb = atomic_load(&logger);
    if (cb) cb(level, message, atomic_load(&log_data));
}

static void log_text(transcribe_log_level level, const uint8_t *bytes, size_t size) {
    char *message = copy_text(bytes, size);
    if (message) emit(level, message);
    free(message);
}

void tb_log_error(const uint8_t *bytes, size_t size) { log_text(TRANSCRIBE_LOG_LEVEL_ERROR, bytes, size); }
void tb_log_warning(const uint8_t *bytes, size_t size) { log_text(TRANSCRIBE_LOG_LEVEL_WARN, bytes, size); }

// The Blood trap firewall returns zero on failure, which would otherwise
// look like TRANSCRIBE_OK. Read its thread-local record immediately.
Status checked_call(int status) {
    if (blood_last_trap_code()) {
        emit(TRANSCRIBE_LOG_LEVEL_ERROR, blood_last_trap_msg());
        return TRANSCRIBE_ERR_BACKEND;
    }
    return (Status)status;
}

char *copy_text(const uint8_t *bytes, size_t size) {
    if (size == SIZE_MAX) return NULL;
    char *s = malloc(size + 1);
    if (s) {
        if (size) memcpy(s, bytes, size);
        s[size] = 0;
    }
    return s;
}

#define LAYOUT(id, type) [TRANSCRIBE_ABI_##id] = {sizeof(struct transcribe_##type), _Alignof(struct transcribe_##type)}
static const struct { size_t size, alignment; } layout[] = {
    LAYOUT(MODEL_LOAD_PARAMS, model_load_params),
    LAYOUT(SESSION_PARAMS, session_params),
    LAYOUT(RUN_PARAMS, run_params),
    LAYOUT(STREAM_PARAMS, stream_params),
    LAYOUT(CAPABILITIES, capabilities),
    LAYOUT(TIMINGS, timings),
    LAYOUT(SEGMENT, segment),
    LAYOUT(WORD, word),
    LAYOUT(TOKEN, token),
    LAYOUT(STREAM_UPDATE, stream_update),
    LAYOUT(STREAM_TEXT, stream_text),
    LAYOUT(SESSION_LIMITS, session_limits),
    LAYOUT(EXT, ext),
    LAYOUT(DEVICE_INFO, device_info),
    LAYOUT(SPEAKER_SEGMENT, speaker_segment),
    LAYOUT(BACKEND_INIT_PARAMS, backend_init_params),
    LAYOUT(DIARIZE_INFO, diarize_info),
    LAYOUT(DIARIZE_SESSION_PARAMS, diarize_session_params),
    LAYOUT(DIARIZE_PARAMS, diarize_params),
    LAYOUT(LANGID_INFO, langid_info),
    LAYOUT(LANGID_SESSION_PARAMS, langid_session_params),
    LAYOUT(LANGID_PARAMS, langid_params),
    LAYOUT(LANGID_RESULT, langid_result),
    LAYOUT(LANGID_CANDIDATE, langid_candidate),
    LAYOUT(VAD_INFO, vad_info),
    LAYOUT(VAD_SESSION_PARAMS, vad_session_params),
    LAYOUT(VAD_PARAMS, vad_params),
    LAYOUT(VAD_RESULT, vad_result),
    LAYOUT(VAD_SEGMENT, vad_segment),
    LAYOUT(TURN_INFO, turn_info),
    LAYOUT(TURN_SESSION_PARAMS, turn_session_params),
    LAYOUT(TURN_PARAMS, turn_params),
    LAYOUT(TURN_RESULT, turn_result),
    LAYOUT(DIARIZE_RESULT, diarize_result),
};

size_t transcribe_abi_struct_size(transcribe_abi_struct which) {
    return (unsigned)which < sizeof layout / sizeof *layout ? layout[which].size : 0;
}

size_t transcribe_abi_struct_align(transcribe_abi_struct which) {
    return (unsigned)which < sizeof layout / sizeof *layout ? layout[which].alignment : 0;
}

#define INIT(type, ...) \
    void transcribe_##type##_init(struct transcribe_##type *p) { \
        if (!p) return; \
        memset(p, 0, sizeof *p); \
        p->struct_size = sizeof *p; \
        __VA_ARGS__ \
    }

INIT(model_load_params)
INIT(backend_init_params, p->allowed_backends = TRANSCRIBE_BACKEND_MASK_ALL;)
INIT(device_info)
INIT(session_params)
INIT(session_limits)
INIT(run_params, p->timestamps = TRANSCRIBE_TIMESTAMPS_AUTO; p->spec_k_drafts = -1;)
INIT(stream_params)
INIT(stream_update)
INIT(stream_text)
INIT(capabilities)
INIT(timings)
INIT(segment)
INIT(word)
INIT(token)
INIT(speaker_segment)
INIT(whisper_chunk_trace)
INIT(diarize_info)
INIT(diarize_params)
INIT(diarize_session_params)
INIT(diarize_result)
INIT(langid_info)
INIT(langid_params)
INIT(langid_session_params)
INIT(langid_candidate)
INIT(langid_result)
INIT(vad_info)
INIT(vad_session_params)
INIT(vad_segment)
INIT(vad_result)
INIT(vad_params,
    p->threshold = 0.5;
    p->neg_threshold = -1;
    p->min_speech_ms = 250;
    p->min_silence_ms = 100;
    p->speech_pad_ms = 30;
)
INIT(turn_info)
INIT(turn_session_params)
INIT(turn_result)
INIT(turn_params, p->threshold = -1;)

#define EXT(type, tag, ...) \
    void transcribe_##type##_ext_init(struct transcribe_##type##_ext *p) { \
        if (!p) return; \
        memset(p, 0, sizeof *p); \
        p->ext.size = sizeof *p; \
        p->ext.kind = TRANSCRIBE_EXT_KIND_##tag; \
        __VA_ARGS__ \
    }

EXT(parakeet_stream, PARAKEET_STREAM, p->att_context_right = -1;)
EXT(parakeet_buffered_stream, PARAKEET_BUFFERED_STREAM, p->left_ms = p->chunk_ms = p->right_ms = -1;)
EXT(moonshine_streaming_stream, MOONSHINE_STREAMING_STREAM, p->min_decode_interval_ms = -1;)
EXT(voxtral_realtime_stream, VOXTRAL_REALTIME_STREAM, p->num_delay_tokens = p->min_decode_interval_ms = -1;)
EXT(sortformer_diarize, SORTFORMER_DIARIZE)
EXT(nemotron3_diar_diarize, NEMOTRON3_DIAR_DIARIZE)
EXT(whisper_run, WHISPER_RUN,
    p->max_prev_context_tokens = 223;
    p->temperature_inc = 0.2f;
    p->compression_ratio_thold = 2.4f;
    p->logprob_thold = -1.0f;
    p->no_speech_thold = 0.6f;
    p->max_initial_timestamp = 1.0f;
)

Status transcribe_ext_check(const struct transcribe_ext *ext, uint32_t expected_kind, uint64_t minimum) {
    if (!ext) return TRANSCRIBE_OK;
    if (ext->size < sizeof *ext) return TRANSCRIBE_ERR_BAD_STRUCT_SIZE;
    if (ext->kind != expected_kind) return TRANSCRIBE_ERR_INVALID_ARG;
    return ext->size < minimum ? TRANSCRIBE_ERR_BAD_STRUCT_SIZE : TRANSCRIBE_OK;
}

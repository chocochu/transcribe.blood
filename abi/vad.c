#include "internal.h"

typedef struct transcribe_vad_session VadSession;
typedef struct transcribe_vad_params Params;
typedef struct transcribe_vad_segment Segment;

struct transcribe_vad_session {
    Model *model;
    uint64_t stream;
    transcribe_abort_callback abort;
    void *userdata;
    struct transcribe_vad_result result;
    float *probs;
    Segment *segments;
    size_t prob_capacity, segment_capacity;
    Timings timings;
};

Status transcribe_vad_get_info(const Model *m, struct transcribe_vad_info *out) {
    if (!m) return TRANSCRIBE_ERR_INVALID_ARG;
    CHECK(out, frame_samples);
    if (m->family != SILERO) return TRANSCRIBE_ERR_UNSUPPORTED_ROLE;
    struct transcribe_vad_info info = {.sample_rate = 16000, .frame_samples = 512};
    WRITE(out, info);
    return TRANSCRIBE_OK;
}

Status transcribe_vad_session_init(Model *m, const struct transcribe_vad_session_params *p, VadSession **out) {
    if (!out) return TRANSCRIBE_ERR_INVALID_ARG;
    *out = NULL;
    if (!m) return TRANSCRIBE_ERR_INVALID_ARG;
    if (m->family != SILERO) return TRANSCRIBE_ERR_UNSUPPORTED_ROLE;
    if (!m->handle) return TRANSCRIBE_ERR_INVALID_ARG;
    if (p) {
        CHECK(p, n_threads);
        if (p->n_threads < 0) return TRANSCRIBE_ERR_INVALID_ARG;
    }
    VadSession *s = calloc(1, sizeof *s);
    if (!s) return TRANSCRIBE_ERR_OOM;
    if (blood_thread_enter()) {
        free(s);
        return TRANSCRIBE_ERR_BACKEND;
    }
    s->model = m;
    s->stream = tb_new_vad();
    Status status = checked_call(s->stream ? TRANSCRIBE_OK : TRANSCRIBE_ERR_OOM);
    blood_thread_leave();
    if (status != TRANSCRIBE_OK) {
        free(s);
        return status;
    }
    *out = s;
    return TRANSCRIBE_OK;
}

void transcribe_vad_session_free(VadSession *s) {
    if (!s) return;
    drop_handle(s->stream, tb_free_vad);
    free(s->probs);
    free(s->segments);
    free(s);
}

void transcribe_vad_set_abort_callback(VadSession *s, transcribe_abort_callback cb, void *userdata) {
    if (s) {
        s->abort = cb;
        s->userdata = userdata;
    }
}

static bool tb_vad_aborted(uint64_t address) {
    VadSession *s = (VadSession *)address;
    return s->abort && s->abort(s->userdata);
}

// Only publish after validation and scoring. No caller can retain a pointer
// into the Blood runtime. Each session owns its last successful result.
static bool tb_vad_result(uint64_t address, uint64_t first, const float *probs, size_t n, uint64_t count,
                          uint64_t encode, uint64_t decode) {
    VadSession *s = (VadSession *)address;
    if (n > s->prob_capacity) {
        float *buf = realloc(s->probs, n * sizeof *buf);
        if (!buf) return false;
        s->probs = buf;
        s->prob_capacity = n;
    }
    if (count > s->segment_capacity) {
        Segment *buf = realloc(s->segments, count * sizeof *buf);
        if (!buf) return false;
        s->segments = buf;
        s->segment_capacity = count;
    }
    if (n) memcpy(s->probs, probs, n * sizeof *probs);
    s->result = (struct transcribe_vad_result){.first_frame = first, .n_probs = n, .n_segments = count};
    s->timings = (Timings){.encode_ms = encode / 1.0e6f, .decode_ms = decode / 1.0e6f};
    return true;
}

static void tb_vad_segment(uint64_t address, uint64_t i, uint64_t start, uint64_t end) {
    VadSession *s = (VadSession *)address;
    s->segments[i] = (Segment){.start_sample = start, .end_sample = end};
}

static Status score(VadSession *s, const float *pcm, int n, const Params *p, bool flush) {
    if (!s || n < 0 || (n && !pcm)) return TRANSCRIBE_ERR_INVALID_ARG;
    transcribe_ffi_VadParams options = {.flush = flush};
    if (p) {
        if (!n) return TRANSCRIBE_ERR_INVALID_ARG;
        CHECK(p, max_speech_ms);
        if (p->min_speech_ms < 0 || p->min_silence_ms < 0 || p->speech_pad_ms < 0 || p->max_speech_ms < 0)
            return TRANSCRIBE_ERR_INVALID_ARG;
        options = (transcribe_ffi_VadParams){
            .run = true,
            .threshold = p->threshold, .neg_threshold = p->neg_threshold,
            .min_speech_ms = p->min_speech_ms, .min_silence_ms = p->min_silence_ms,
            .speech_pad_ms = p->speech_pad_ms, .max_speech_ms = p->max_speech_ms,
        };
    }
    if (!acquire_model(s->model)) return TRANSCRIBE_ERR_BACKEND;
    transcribe_ffi_Callbacks cb = {
        .log_error = TB_FN(tb_log_error),
        .vad_aborted = TB_FN(tb_vad_aborted),
        .vad_result = TB_FN(tb_vad_result),
        .vad_segment = TB_FN(tb_vad_segment),
    };
    Status status = checked_call(tb_score_vad(&cb, s->model->handle, s->stream, (uintptr_t)s, pcm, n, &options));
    if (status != TRANSCRIBE_OK && status != TRANSCRIBE_ERR_INVALID_ARG) {
        s->result = (struct transcribe_vad_result){0};
        s->timings = (Timings){0};
        tb_reset_vad(s->stream);
        checked_call(0);
    }
    release_model(s->model);
    return status;
}

Status transcribe_vad_run(VadSession *s, const float *pcm, int n, const Params *p) {
    Params defaults;
    if (!p) transcribe_vad_params_init(&defaults);
    return score(s, pcm, n, p ? p : &defaults, false);
}

Status transcribe_vad_stream_feed(VadSession *s, const float *pcm, int n) {
    return score(s, pcm, n, NULL, false);
}

Status transcribe_vad_stream_flush(VadSession *s) { return score(s, NULL, 0, NULL, true); }

void transcribe_vad_stream_reset(VadSession *s) {
    if (s && acquire_model(s->model)) {
        tb_reset_vad(s->stream);
        checked_call(0);
        release_model(s->model);
    }
}

Status transcribe_vad_get_result(const VadSession *s, struct transcribe_vad_result *out) {
    if (!s) return TRANSCRIBE_ERR_INVALID_ARG;
    CHECK(out, n_segments);
    struct transcribe_vad_result value = s->result;
    WRITE(out, value);
    return TRANSCRIBE_OK;
}

const float *transcribe_vad_probs(const VadSession *s) {
    return s && s->result.n_probs ? s->probs : NULL;
}

Status transcribe_vad_get_segment(const VadSession *s, int index, Segment *out) {
    CHECK(out, end_sample);
    Segment value = {0};
    if (s && index >= 0 && index < s->result.n_segments) value = s->segments[index];
    WRITE(out, value);
    return TRANSCRIBE_OK;
}

Status transcribe_vad_get_timings(const VadSession *s, Timings *out) {
    if (!s) return TRANSCRIBE_ERR_INVALID_ARG;
    CHECK(out, decode_ms);
    Timings value = s->timings;
    value.load_ms = s->model->load_ms;
    WRITE(out, value);
    return TRANSCRIBE_OK;
}

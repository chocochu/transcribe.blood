#include "internal.h"
#include <limits.h>

typedef struct transcribe_stream_update Update;
typedef struct transcribe_stream_params StreamParams;
typedef struct transcribe_parakeet_buffered_stream_ext Window;

static int frames(int32_t ms, int fallback) {
    if (ms == -1) return fallback;
    return ms >= 0 && ms % 80 == 0 ? ms / 80 : -1;
}

Status transcribe_stream_begin(Session *s, const Run *run, const StreamParams *params) {
    if (!s) return TRANSCRIBE_ERR_INVALID_ARG;
    if (run) CHECK(run, spec_k_drafts);
    transcribe_stream_commit_policy policy = TRANSCRIBE_STREAM_COMMIT_AUTO;
    const Window *window = NULL;
    if (params) {
        CHECK(params, family);
        if (HAS(params, commit_policy)) policy = params->commit_policy;
        if ((unsigned)policy > TRANSCRIBE_STREAM_COMMIT_STABLE_PREFIX ||
            (HAS(params, stable_prefix_agreement_n) && params->stable_prefix_agreement_n > 32))
            return TRANSCRIBE_ERR_INVALID_ARG;
        window = (const Window *)params->family;
    }
    if (s->stream.state == TRANSCRIBE_STREAM_ACTIVE) return TRANSCRIBE_ERR_INVALID_ARG;
    if (!s->model->caps.supports_streaming) return TRANSCRIBE_ERR_NOT_IMPLEMENTED;
    Run options;
    Status status = validate_run(s, run, &options);
    if (status != TRANSCRIBE_OK) return status;
    if (window) {
        status = transcribe_ext_check(params->family, TRANSCRIBE_EXT_KIND_PARAKEET_BUFFERED_STREAM, sizeof *window);
        if (status != TRANSCRIBE_OK) return status;
    }
    int left = frames(window ? window->left_ms : -1, 70);
    int chunk = frames(window ? window->chunk_ms : -1, 13);
    int right = frames(window ? window->right_ms : -1, 13);
    if (left < 0 || chunk < 1 || right < 0 || left + chunk + right > 120000 / 80)
        return TRANSCRIBE_ERR_INVALID_ARG;

    Result *snapshot = calloc(1, sizeof *snapshot);
    if (!snapshot) return TRANSCRIBE_ERR_OOM;
    if (!acquire_model(s->model)) {
        free(snapshot);
        return TRANSCRIBE_ERR_BACKEND;
    }
    uint64_t handle = 0;
    if (options.n_vocabulary) status = validate_stream_vocabulary(s, &options);
    if (!status) {
        handle = tb_start(s->model->handle, left, chunk, right);
        status = checked_call(handle ? TRANSCRIBE_OK : TRANSCRIBE_ERR_OOM);
    }
    release_model(s->model);
    if (status != TRANSCRIBE_OK) {
        free(snapshot);
        return status;
    }
    if (options.n_vocabulary)
        emit(TRANSCRIBE_LOG_LEVEL_WARN, "Parakeet vocabulary bias is available only for offline transcription.");
    clear_session(s);
    s->stream = (Stream){
        .handle = handle, .state = TRANSCRIBE_STREAM_ACTIVE, .policy = policy,
        .chunk = chunk * 1280, .right = right * 1280, .keep_tags = options.keep_special_tags,
    };
    s->results = snapshot;
    s->count = 1;
    return TRANSCRIBE_OK;
}

void end_stream(Stream *stream) {
    drop_handle(stream->handle, tb_end);
    stream->handle = 0;
}

static Status step(Session *s, const float *pcm, int n, Result *next) {
    if (s->abort && s->abort(s->userdata)) return TRANSCRIBE_ERR_ABORTED;
    if (!acquire_model(s->model)) return TRANSCRIBE_ERR_BACKEND;
    Session *previous = activate_callback(s);
    transcribe_ffi_Callbacks cb = result_callbacks();
    Status status = checked_call(tb_feed(&cb, s->model->handle, s->stream.handle, (uintptr_t)next,
                                         pcm, n, s->stream.keep_tags));
    activate_callback(previous);
    release_model(s->model);
    return status == TRANSCRIBE_OK ? next->status : status;
}

// Project the family's committed pieces onto the normalized transcript.
// One SentencePiece word boundary at the start is implicit. Subsequent space
// folding can make the common prefix shorter than the joined token strings.
static size_t token_prefix(const Result *r) {
    size_t pos = 0;
    bool first = true;
    for (int i = 0; i < r->n_tokens; ++i) {
        const char *piece = r->tokens[i].text;
        if (!*piece) continue;
        if (first && *piece == ' ' && *r->text != ' ') ++piece;
        first = false;
        while (*piece && *piece == r->text[pos]) {
            ++piece;
            ++pos;
        }
        if (*piece) break;
    }
    while (pos && ((unsigned char)r->text[pos] & 0xc0) == 0x80) --pos;
    return pos;
}

// Buffered Unified has a native token boundary for both AUTO and
// STABLE_PREFIX. ON_FINALIZE keeps the whole transcript tentative.
static Status project_text(Session *s, const Result *next, bool final, Update *u) {
    Stream *stream = &s->stream;
    const char *old = transcribe_full_text(s);
    const char *full = next->text ? next->text : old;
    size_t size = strlen(full);
    size_t before = stream->committed_bytes;
    size_t boundary = final ? size : stream->policy == TRANSCRIBE_STREAM_COMMIT_ON_FINALIZE ? 0 : token_prefix(next);
    if (before > size || memcmp(full, old, before)) return TRANSCRIBE_ERR_BACKEND;
    if (boundary < before) boundary = before;
    char *prefix = NULL;
    if (boundary && boundary < size) {
        prefix = copy_text((const uint8_t *)full, boundary);
        if (!prefix) return TRANSCRIBE_ERR_OOM;
    }
    u->committed_changed = before != boundary;
    u->tentative_changed = strcmp(old + before, full + boundary) != 0;
    free(stream->prefix);
    stream->prefix = prefix;
    stream->committed_bytes = boundary;
    return TRANSCRIBE_OK;
}

static Status publish(Session *s, Result *next, int n, bool final, Update *u) {
    if (next->text || final) {
        Status status = project_text(s, next, final, u);
        if (status != TRANSCRIBE_OK) return status;
        u->result_changed = true;
    }
    Stream *stream = &s->stream;
    stream->received += n;
    if (final) {
        stream->committed = stream->received;
        stream->state = TRANSCRIBE_STREAM_FINISHED;
    } else if (stream->received >= stream->chunk + stream->right) {
        stream->committed = (stream->received - stream->right) / stream->chunk * stream->chunk;
    }
    s->timings.mel_ms += next->timings.mel_ms;
    s->timings.encode_ms += next->timings.encode_ms;
    s->timings.decode_ms += next->timings.decode_ms;
    bool defer = stream->policy == TRANSCRIBE_STREAM_COMMIT_ON_FINALIZE;
    if (next->text) {
        for (int i = 0; i < next->n_tokens; ++i) {
            struct transcribe_token *token = &next->tokens[i];
            token->word_index = -1;
            if (token->t1_ms > stream->received / 16) token->t1_ms = stream->received / 16;
            if (token->t0_ms > token->t1_ms) token->t0_ms = token->t1_ms;
        }
        next->kind = next->n_tokens ? TRANSCRIBE_TIMESTAMPS_TOKEN : TRANSCRIBE_TIMESTAMPS_NONE;
        free_result(s->results);
        *s->results = *next;
    }
    if (!defer || final) stream->n_tokens = s->results->n_tokens;
    if (u->result_changed && stream->revision < INT_MAX) stream->revision++;
    u->revision = stream->revision;
    u->input_received_ms = stream->received / 16;
    u->audio_committed_ms = defer && !final ? 0 : stream->committed / 16;
    u->buffered_ms = (stream->received - stream->committed) / 16;
    return TRANSCRIBE_OK;
}

static Status advance(Session *s, const float *pcm, int n, bool final, Update *out) {
    Update u = {0};
    if (out) {
        CHECK(out, buffered_ms);
        WRITE(out, u);
    }
    if (!s || s->stream.state != TRANSCRIBE_STREAM_ACTIVE) return TRANSCRIBE_ERR_INVALID_ARG;
    if (!final && (!pcm || n <= 0 || !finite_pcm(pcm, n))) return TRANSCRIBE_ERR_INVALID_ARG;
    u.is_final = final;
    Result next = {0};
    Status status = step(s, pcm, n, &next);
    if (status == TRANSCRIBE_OK) status = publish(s, &next, n, final, &u);
    if (status != TRANSCRIBE_OK) {
        free_result(&next);
        s->stream.state = TRANSCRIBE_STREAM_FAILED;
        s->stream.last_status = status;
        s->aborted = status == TRANSCRIBE_ERR_ABORTED;
    }
    if (s->stream.state != TRANSCRIBE_STREAM_ACTIVE) end_stream(&s->stream);
    if (out) WRITE(out, u);
    return status;
}

Status transcribe_stream_feed(Session *s, const float *pcm, int n, Update *out) {
    return advance(s, pcm, n, false, out);
}

Status transcribe_stream_finalize(Session *s, Update *out) { return advance(s, NULL, 0, true, out); }
void transcribe_stream_reset(Session *s) { if (s) clear_session(s); }

enum transcribe_stream_state transcribe_stream_get_state(const Session *s) {
    return s ? s->stream.state : TRANSCRIBE_STREAM_IDLE;
}
int transcribe_stream_revision(const Session *s) { return s ? s->stream.revision : 0; }
int transcribe_stream_n_committed_tokens(const Session *s) { return s ? s->stream.n_tokens : 0; }
int transcribe_stream_n_committed_words(const Session *) { return 0; }
int transcribe_stream_n_committed_segments(const Session *) { return 0; }
Status transcribe_stream_last_status(const Session *s) { return s ? s->stream.last_status : TRANSCRIBE_OK; }

Status transcribe_stream_get_text(const Session *s, struct transcribe_stream_text *out) {
    CHECK(out, raw_tentative_start_bytes);
    const char *full = transcribe_full_text(s);
    bool stream = s && s->stream.state != TRANSCRIBE_STREAM_IDLE;
    size_t size = strlen(full);
    size_t committed = stream ? s->stream.committed_bytes : 0;
    const char *prefix = !committed ? "" : s->stream.prefix ? s->stream.prefix : full;
    struct transcribe_stream_text text = {
        .full_text = full, .full_text_bytes = size,
        .committed_text = prefix, .committed_text_bytes = committed,
        .tentative_text = stream ? full + committed : "", .tentative_text_bytes = stream ? size - committed : 0,
        .raw_tentative_start_bytes = committed,
    };
    WRITE(out, text);
    return TRANSCRIBE_OK;
}

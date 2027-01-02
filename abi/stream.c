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
    uint32_t agreement = 0;  // Previews in a row that settle text. Zero waits for the final.
    const Window *window = NULL;
    if (params) {
        CHECK(params, family);
        if (HAS(params, commit_policy)) policy = params->commit_policy;
        if (HAS(params, stable_prefix_agreement_n)) agreement = params->stable_prefix_agreement_n;
        if ((unsigned)policy > TRANSCRIBE_STREAM_COMMIT_STABLE_PREFIX || agreement > 32)
            return TRANSCRIBE_ERR_INVALID_ARG;
        window = (const Window *)params->family;
    }
    if (s->stream.state == TRANSCRIBE_STREAM_ACTIVE) return TRANSCRIBE_ERR_INVALID_ARG;
    if (!s->model->caps.supports_streaming) return TRANSCRIBE_ERR_NOT_IMPLEMENTED;
    Run options;
    Status status = validate_run(s, run, &options);
    if (status != TRANSCRIBE_OK) return status;
    if (window) {
        if (params->family->size >= sizeof *params->family &&
            !transcribe_model_accepts_ext_kind(s->model, TRANSCRIBE_EXT_SLOT_STREAM, params->family->kind))
            return TRANSCRIBE_ERR_INVALID_ARG;
        status = transcribe_ext_check(params->family, TRANSCRIBE_EXT_KIND_PARAKEET_BUFFERED_STREAM, sizeof *window);
        if (status != TRANSCRIBE_OK) return status;
    }
    status = check_qwen(s);
    if (status != TRANSCRIBE_OK) return status;
    bool unified = s->model->family == PARAKEET;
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
    if (policy == TRANSCRIBE_STREAM_COMMIT_ON_FINALIZE) agreement = 0;
    else if (!agreement) agreement = 3;
    // The request keeps its own copies of the caller's strings. The stream takes it over.
    uint64_t handle = 0, request = 0;
    status = prepare(s, &options, &request);
    if (!status) {
        transcribe_ffi_Callbacks cb = result_callbacks();
        status = checked_call(tb_start(&cb, s->model->handle, request, left, chunk, right, agreement, &handle));
    }
    release_model(s->model);
    if (status != TRANSCRIBE_OK) {
        free(snapshot);
        return status;
    }
    if (unified && options.n_vocabulary)
        emit(TRANSCRIBE_LOG_LEVEL_WARN, "Parakeet vocabulary bias is available only for offline transcription.");
    clear_session(s);
    s->stream = (Stream){
        .handle = handle, .state = TRANSCRIBE_STREAM_ACTIVE, .policy = policy,
        .chunk = unified ? chunk * 1280 : 0, .right = unified ? right * 1280 : 0,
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
    Status status = checked_call(tb_feed(&cb, s->model->handle, s->stream.handle, (uintptr_t)next, pcm, n));
    activate_callback(previous);
    release_model(s->model);
    // Only a final can be incomplete. A stream reports that through transcribe_was_truncated.
    if (status == TRANSCRIBE_ERR_OUTPUT_TRUNCATED || status == TRANSCRIBE_ERR_OUTPUT_REPETITION) {
        s->truncated = true;
        emit(TRANSCRIBE_LOG_LEVEL_WARN, "The output was cut off. The transcript may be incomplete.");
        status = TRANSCRIBE_OK;
    }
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

// Unified settles whole tokens. TinyASR and Qwen report what they settled.
// ON_FINALIZE keeps everything tentative.
static Status project_text(Session *s, Result *next, bool final, Update *u) {
    Stream *stream = &s->stream;
    const char *old = transcribe_full_text(s);
    const char *full = next->text ? next->text : old;
    size_t end = next->tentative;
    if (stream->chunk) {
        end = final ? strlen(full) : stream->policy == TRANSCRIBE_STREAM_COMMIT_ON_FINALIZE ? 0 : token_prefix(next);
        if (end < stream->tentative) end = stream->tentative;
        if (end > strlen(full) || memcmp(full, old, stream->tentative)) return TRANSCRIBE_ERR_BACKEND;
        next->settled = copy_text((const uint8_t *)full, end);
        if (!next->settled) return TRANSCRIBE_ERR_OOM;
    }
    const char *before = stream->settled ? stream->settled : "";
    u->committed_changed = strcmp(before, next->settled) != 0;
    u->tentative_changed = strcmp(old + stream->tentative, full + end) != 0;
    u->result_changed = final || stream->chunk || u->committed_changed || u->tentative_changed || strcmp(old, full) ||
        (next->text && (strcmp(transcribe_raw_text(s), next->raw) || strcmp(transcribe_detected_language(s), next->language)));
    free(stream->settled);
    stream->settled = next->settled;
    next->settled = NULL;
    stream->tentative = end;
    return TRANSCRIBE_OK;
}

static Status publish(Session *s, Result *next, int n, bool final, Update *u) {
    // Nothing may fail once project_text has changed the stream.
    if (!s->stream.chunk && next->text && *next->text) {
        next->segments = calloc(1, sizeof *next->segments);
        if (!next->segments) return TRANSCRIBE_ERR_OOM;
        next->n_segments = 1;
        next->segments->text = next->text;
    }
    if (next->text || next->settled || final) {
        Status status = project_text(s, next, final, u);
        if (status != TRANSCRIBE_OK) return status;
    }
    Stream *stream = &s->stream;
    stream->received += n;
    if (final) {
        stream->committed = stream->received;
        stream->state = TRANSCRIBE_STREAM_FINISHED;
    } else if (!stream->chunk) {
        if (next->read) stream->committed = next->read;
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
int transcribe_stream_n_committed_segments(const Session *s) {
    return transcribe_stream_get_state(s) == TRANSCRIBE_STREAM_FINISHED ? transcribe_n_segments(s) : 0;
}
Status transcribe_stream_last_status(const Session *s) { return s ? s->stream.last_status : TRANSCRIBE_OK; }

Status transcribe_stream_get_text(const Session *s, struct transcribe_stream_text *out) {
    CHECK(out, raw_tentative_start_bytes);
    const char *full = transcribe_full_text(s);
    bool stream = s && s->stream.state != TRANSCRIBE_STREAM_IDLE;
    size_t size = strlen(full), start = stream ? s->stream.tentative : 0;
    const char *settled = stream && s->stream.settled ? s->stream.settled : "";
    struct transcribe_stream_text text = {
        .full_text = full, .full_text_bytes = size,
        .committed_text = settled, .committed_text_bytes = strlen(settled),
        .tentative_text = stream ? full + start : "", .tentative_text_bytes = stream ? size - start : 0,
        .raw_tentative_start_bytes = start,
    };
    WRITE(out, text);
    return TRANSCRIBE_OK;
}

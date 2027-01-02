#include "internal.h"
#include <limits.h>
#include <stdio.h>

static void tb_text(uint64_t address, const uint8_t *text, size_t nt, const uint8_t *raw, size_t nr,
             const uint8_t *language, size_t nl) {
    Result *r = (Result *)address;
    r->text = copy_text(text, nt);
    r->raw = copy_text(raw, nr);
    r->language = copy_text(language, nl);
    if (!r->text || !r->raw || !r->language) r->status = TRANSCRIBE_ERR_OOM;
}

static void tb_timings(uint64_t address, uint64_t mel, uint64_t encode, uint64_t decode) {
    Result *r = (Result *)address;
    r->timings.mel_ms = mel / 1.0e6f;
    r->timings.encode_ms = encode / 1.0e6f;
    r->timings.decode_ms = decode / 1.0e6f;
}

static void tb_progress(uint64_t address, const uint8_t *settled, size_t n, uint64_t tentative, uint64_t samples) {
    Result *r = (Result *)address;
    r->settled = copy_text(settled, n);
    if (!r->settled) r->status = TRANSCRIBE_ERR_OOM;
    r->tentative = tentative;
    r->read = (int64_t)samples;
}

// Each collection comes from one fixed-length Blood vector. Allocate once
// on its first callback. A failed allocation poisons only this result.
static void *rows(Result *r, void *storage, int used, uint64_t count, size_t width) {
    if (!r->status) {
        if (count > INT_MAX || (uint64_t)used >= count) r->status = TRANSCRIBE_ERR_BACKEND;
        else if (!storage && !(storage = calloc(count, width))) r->status = TRANSCRIBE_ERR_OOM;
    }
    return storage;
}

static void tb_segment(uint64_t address, uint64_t count, int64_t t0, int64_t t1, const uint8_t *text, size_t n) {
    Result *r = (Result *)address;
    r->segments = rows(r, r->segments, r->n_segments, count, sizeof *r->segments);
    if (r->status) return;
    struct transcribe_segment *segment = &r->segments[r->n_segments++];
    segment->t0_ms = t0;
    segment->t1_ms = t1;
    segment->text = copy_text(text, n);
    if (!segment->text) r->status = TRANSCRIBE_ERR_OOM;
}

static void tb_word(uint64_t address, uint64_t count, int64_t t0, int64_t t1, uint32_t segment, const uint8_t *text, size_t n) {
    Result *r = (Result *)address;
    r->words = rows(r, r->words, r->n_words, count, sizeof *r->words);
    if (r->status) return;
    int i = r->n_words++;
    r->words[i] = (struct transcribe_word){
        .t0_ms = t0, .t1_ms = t1, .seg_index = (int)segment, .text = copy_text(text, n),
    };
    if (!r->words[i].text) r->status = TRANSCRIBE_ERR_OOM;
    struct transcribe_segment *seg = &r->segments[segment];
    if (!seg->n_words++) seg->first_word = i;
}

static void tb_chunk(uint64_t address, uint64_t count, int64_t t0, int64_t t1, float temperature, float compression,
              float avg_logprob, float no_speech_prob, bool no_speech, int32_t fallbacks) {
    Result *r = (Result *)address;
    Chunks *c = &r->chunks;
    c->rows = rows(r, c->rows, c->count, count, sizeof *c->rows);
    if (r->status) return;
    c->rows[c->count++] = (struct transcribe_whisper_chunk_trace){
        .t0_ms = t0, .t1_ms = t1, .temperature_used = temperature, .compression_ratio = compression,
        .avg_logprob = avg_logprob, .no_speech_prob = no_speech_prob, .no_speech_triggered = no_speech,
        .n_fallbacks = fallbacks,
    };
}

// Preserve point tokens (duration zero) and independent per-token confidence.
// The first token of a long recording's next piece always starts a word.
static void tb_token(uint64_t address, uint64_t capacity, uint32_t id, float p, int64_t t0, int64_t t1,
                     uint32_t segment, bool starts, const uint8_t *piece, size_t length) {
    Result *r = (Result *)address;
    r->tokens = rows(r, r->tokens, r->n_tokens, capacity, sizeof *r->tokens);
    if (r->status) return;
    int i = r->n_tokens++;
    if (i && (uint32_t)r->tokens[i - 1].seg_index != segment) starts = true;
    r->tokens[i] = (struct transcribe_token){
        .id = (int)id, .p = p, .t0_ms = t0, .t1_ms = t1, .seg_index = (int)segment,
        .word_index = i ? r->tokens[i - 1].word_index + starts : 0,
        .text = copy_text(piece, length),
    };
    if (!r->tokens[i].text) r->status = TRANSCRIBE_ERR_OOM;
}

transcribe_ffi_Callbacks result_callbacks(void) {
    return (transcribe_ffi_Callbacks){
        .log_error = TB_FN(tb_log_error),
        .log_warning = TB_FN(tb_log_warning),
        .aborted = TB_FN(tb_aborted),
        .text = TB_FN(tb_text),
        .progress = TB_FN(tb_progress),
        .timings = TB_FN(tb_timings),
        .segment = TB_FN(tb_segment),
        .word = TB_FN(tb_word),
        .chunk = TB_FN(tb_chunk),
        .token = TB_FN(tb_token),
    };
}

static void free_tokens(Result *r) {
    for (int i = 0; i < r->n_tokens; ++i) free((void *)r->tokens[i].text);
    free(r->tokens);
    r->tokens = NULL;
    r->n_tokens = 0;
}

static void free_words(Result *r) {
    for (int i = 0; i < r->n_words; ++i) free((void *)r->words[i].text);
    free(r->words);
    r->words = NULL;
    r->n_words = 0;
}

void free_result(Result *r) {
    free_tokens(r);
    free_words(r);
    for (int i = 0; i < r->n_segments; ++i) {
        if (r->segments[i].text != r->text) free((void *)r->segments[i].text);
    }
    free(r->chunks.rows);
    free(r->segments);
    free(r->text);
    free(r->raw);
    free(r->language);
    free(r->settled);
    *r = (Result){0};
}

void clear_session(Session *s) {
    end_stream(&s->stream);
    free(s->stream.settled);
    s->stream = (Stream){0};
    for (int i = 0; i < s->count; ++i) free_result(&s->results[i]);
    free(s->results);
    s->results = NULL;
    s->count = 0;
    s->batch = false;
    s->aborted = s->truncated = false;
    s->timings = (Timings){0};
}

static Status build_words(Result *r) {
    int count = r->tokens[r->n_tokens - 1].word_index + 1;
    r->words = calloc(count, sizeof *r->words);
    if (!r->words) return TRANSCRIBE_ERR_OOM;
    int first = 0;
    while (first < r->n_tokens) {
        int end = first;
        size_t bytes = 0;
        while (end < r->n_tokens && r->tokens[end].word_index == r->n_words)
            bytes += strlen(r->tokens[end++].text);
        char *text = malloc(bytes + 1);
        if (!text) return TRANSCRIBE_ERR_OOM;
        char *dst = text;
        for (int i = first; i < end; ++i) {
            const char *part = r->tokens[i].text;
            if (i == first && *part == ' ') part++;
            size_t n = strlen(part);
            memcpy(dst, part, n);
            dst += n;
        }
        *dst = 0;
        struct transcribe_word *word = &r->words[r->n_words++];
        word->t0_ms = r->tokens[first].t0_ms;
        word->t1_ms = r->tokens[end - 1].t1_ms;
        word->text = text;
        word->seg_index = r->tokens[first].seg_index;
        if (r->kind == TRANSCRIBE_TIMESTAMPS_TOKEN) {
            word->first_token = first;
            word->n_tokens = end - first;
        }
        first = end;
    }
    return TRANSCRIBE_OK;
}

Status finish_result(Result *r, const Model *model, transcribe_timestamp_kind requested, int samples) {
    if (r->status) return r->status;
    if (!r->text) return TRANSCRIBE_ERR_BACKEND;
    if (model->family == WHISPER) {
        r->kind = requested == TRANSCRIBE_TIMESTAMPS_AUTO ? model->caps.max_timestamp_kind : requested;
        return TRANSCRIBE_OK;
    }
    if (model->family == COHERE) {
        r->kind = requested == TRANSCRIBE_TIMESTAMPS_AUTO ? model->caps.max_timestamp_kind : requested;
        // Without timestamps the whole text becomes one segment below.
        if (r->n_segments || !*r->text) return TRANSCRIBE_OK;
    }
    if (model->family == TINYASR) {
        r->kind = requested == TRANSCRIBE_TIMESTAMPS_AUTO ? model->caps.max_timestamp_kind : requested;
        if (r->kind < TRANSCRIBE_TIMESTAMPS_WORD) {
            free_words(r);
            for (int i = 0; i < r->n_segments; ++i) {
                r->segments[i].first_word = r->segments[i].n_words = 0;
                if (r->kind == TRANSCRIBE_TIMESTAMPS_NONE) r->segments[i].t0_ms = r->segments[i].t1_ms = 0;
            }
        }
        return TRANSCRIBE_OK;
    }
    if (model->family == PARAKEET && !r->n_tokens) {
        // A blank Parakeet decode has no result snapshot. Whisper silence
        // can have an empty segment table and still report a language.
        Timings elapsed = r->timings;
        free_result(r);
        r->timings = elapsed;
        return TRANSCRIBE_OK;
    }
    if (!r->n_segments) {
        r->segments = calloc(1, sizeof *r->segments);
        if (!r->segments) return TRANSCRIBE_ERR_OOM;
        r->n_segments = 1;
        r->segments->text = r->text;
    }
    struct transcribe_segment *seg = r->segments;
    if (model->family == QWEN) {
        seg->t1_ms = samples / 16;
        return TRANSCRIBE_OK;
    }
    r->kind = requested == TRANSCRIBE_TIMESTAMPS_AUTO ? model->caps.max_timestamp_kind : requested;
    if (r->kind >= TRANSCRIBE_TIMESTAMPS_WORD) {
        Status status = build_words(r);
        if (status != TRANSCRIBE_OK) return status;
    }
    for (int i = 0; i < r->n_tokens; ++i) {
        const struct transcribe_token *token = &r->tokens[i];
        seg = &r->segments[token->seg_index];
        bool first = !i || token[-1].seg_index != token->seg_index;
        if (r->kind >= TRANSCRIBE_TIMESTAMPS_SEGMENT) {
            if (first) seg->t0_ms = token->t0_ms;
            seg->t1_ms = token->t1_ms;
        }
        if (r->kind >= TRANSCRIBE_TIMESTAMPS_WORD) {
            if (first) seg->first_word = token->word_index;
            seg->n_words = token->word_index - seg->first_word + 1;
        }
        if (r->kind == TRANSCRIBE_TIMESTAMPS_TOKEN) {
            if (first) seg->first_token = i;
            seg->n_tokens++;
        }
    }
    if (r->kind != TRANSCRIBE_TIMESTAMPS_TOKEN) free_tokens(r);
    return TRANSCRIBE_OK;
}

int transcribe_batch_n_results(const Session *s) {
    if (!s || !s->count) return 0;
    return s->batch || s->results[0].text ? s->count : 0;
}

static const Result *result(const Session *s, int index) {
    if (index < 0 || index >= transcribe_batch_n_results(s)) return NULL;
    return &s->results[index];
}

Status transcribe_batch_status(const Session *s, int i) {
    const Result *r = result(s, i);
    if (!r) return TRANSCRIBE_ERR_INVALID_ARG;
    return s->batch ? r->status : TRANSCRIBE_OK;
}

#define TEXT_ACCESSORS(name, field) \
    const char *transcribe_batch_##name(const Session *s, int i) { \
        const Result *r = result(s, i); \
        return r && r->field ? r->field : ""; \
    } \
    const char *transcribe_##name(const Session *s) { return transcribe_batch_##name(s, 0); }

TEXT_ACCESSORS(full_text, text)
TEXT_ACCESSORS(raw_text, raw)
TEXT_ACCESSORS(detected_language, language)

transcribe_timestamp_kind transcribe_batch_returned_timestamp_kind(const Session *s, int i) {
    const Result *r = result(s, i);
    return r ? r->kind : TRANSCRIBE_TIMESTAMPS_NONE;
}

transcribe_timestamp_kind transcribe_returned_timestamp_kind(const Session *s) {
    return transcribe_batch_returned_timestamp_kind(s, 0);
}

#define ROW_ACCESSORS(row) \
    int transcribe_batch_n_##row##s(const Session *s, int i) { \
        const Result *r = result(s, i); \
        return r ? r->n_##row##s : 0; \
    } \
    int transcribe_n_##row##s(const Session *s) { return transcribe_batch_n_##row##s(s, 0); } \
    Status transcribe_batch_get_##row(const Session *s, int i, int j, struct transcribe_##row *out) { \
        CHECK(out, text); \
        const Result *r = result(s, i); \
        struct transcribe_##row value = {0}; \
        if (r && j >= 0 && j < r->n_##row##s) value = r->row##s[j]; \
        WRITE(out, value); \
        return TRANSCRIBE_OK; \
    } \
    Status transcribe_get_##row(const Session *s, int i, struct transcribe_##row *out) { \
        return transcribe_batch_get_##row(s, 0, i, out); \
    }

ROW_ACCESSORS(segment)
ROW_ACCESSORS(word)
ROW_ACCESSORS(token)

int transcribe_n_speaker_segments(const Session *) { return 0; }
int transcribe_batch_n_speaker_segments(const Session *, int) { return 0; }

Status transcribe_get_speaker_segment(const Session *, int, struct transcribe_speaker_segment *out) {
    CHECK(out, p);
    struct transcribe_speaker_segment empty = {0};
    WRITE(out, empty);
    return TRANSCRIBE_OK;
}

Status transcribe_batch_get_speaker_segment(const Session *s, int, int j, struct transcribe_speaker_segment *out) {
    return transcribe_get_speaker_segment(s, j, out);
}

int transcribe_get_whisper_chunk_count(const Session *s) { return s ? s->chunks.count : 0; }

Status transcribe_get_whisper_chunk_trace(const Session *s, int i, struct transcribe_whisper_chunk_trace *out) {
    CHECK(out, n_fallbacks);
    struct transcribe_whisper_chunk_trace row = {0};
    if (s && i >= 0 && i < s->chunks.count) row = s->chunks.rows[i];
    WRITE(out, row);
    return TRANSCRIBE_OK;
}

Status transcribe_get_timings(const Session *s, Timings *out) {
    if (!s) return TRANSCRIBE_ERR_INVALID_ARG;
    CHECK(out, decode_ms);
    Timings value = s->timings;
    value.load_ms = s->model->load_ms;
    WRITE(out, value);
    return TRANSCRIBE_OK;
}

Status transcribe_batch_get_timings(const Session *s, int i, Timings *out) {
    if (!s || i < 0) return TRANSCRIBE_ERR_INVALID_ARG;
    CHECK(out, decode_ms);
    if (!s->batch && i == 0) return transcribe_get_timings(s, out);
    const Result *r = result(s, i);
    if (!r) return TRANSCRIBE_ERR_INVALID_ARG;
    Timings value = r->timings;
    value.load_ms = s->model->load_ms;
    WRITE(out, value);
    return TRANSCRIBE_OK;
}

void transcribe_print_timings(const Session *s) {
    if (!s) return;
    char line[256];
    snprintf(line, sizeof line, "timings: load=%.2f ms  mel=%.2f ms  encode=%.2f ms  decode=%.2f ms",
             s->model->load_ms, s->timings.mel_ms, s->timings.encode_ms, s->timings.decode_ms);
    emit(TRANSCRIBE_LOG_LEVEL_INFO, line);
}

void transcribe_reset_timings(Session *s) {
    if (s) s->timings = (Timings){0};
}

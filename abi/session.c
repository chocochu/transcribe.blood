#include "internal.h"
#include <math.h>
#include <stdio.h>

typedef struct transcribe_whisper_run_ext WhisperRun;

void transcribe_set_abort_callback(Session *s, transcribe_abort_callback cb, void *userdata) {
    if (s) {
        s->abort = cb;
        s->userdata = userdata;
    }
}

// A callback can invoke a second, independent model on the same thread.
// Restore the outer cancellation hook when that inner call returns.
static _Thread_local Session *active_session;

bool tb_aborted(void) {
    return active_session && active_session->abort && active_session->abort(active_session->userdata);
}

Session *activate_callback(Session *s) {
    Session *previous = active_session;
    active_session = s;
    tb_set_abort_callback(TB_FN(s ? s->abort : NULL), (uint64_t)(uintptr_t)(s ? s->userdata : NULL));
    return previous;
}

bool transcribe_was_aborted(const Session *s) { return s && s->aborted; }
bool transcribe_was_truncated(const Session *s) { return s && s->truncated; }

bool finite_pcm(const float *pcm, int n) {
    for (int i = 0; i < n; ++i) if (!isfinite(pcm[i])) return false;
    return true;
}

static bool accepts(const char *language, const char *const *codes, int count) {
    if (!language || !count) return true;
    for (int i = 0; i < count; ++i)
        if (!strcmp(codes[i], language)) return true;
    return false;
}

static void warn_ignored(const char *option) {
    char message[96];
    snprintf(message, sizeof message, "Ignoring unsupported %s. Using the model default.", option);
    emit(TRANSCRIBE_LOG_LEVEL_WARN, message);
}

Status validate_run(Session *s, const Run *params, Run *p) {
    transcribe_run_params_init(p);
    if (params) {
        CHECK(params, spec_k_drafts);
        // A partially present pointer in a trailing field is not usable.
        memcpy(p, params, END_OF(Run, spec_k_drafts));
        p->keep_special_tags = *(const unsigned char *)&params->keep_special_tags != 0;
        if (HAS(params, vocabulary)) p->vocabulary = params->vocabulary;
        if (HAS(params, n_vocabulary)) p->n_vocabulary = params->n_vocabulary;
        if (HAS(params, prompt)) p->prompt = params->prompt;
        if (HAS(params, prefix)) p->prefix = params->prefix;
        if (HAS(params, transcript_style)) p->transcript_style = params->transcript_style;
    }
    if (s->stream.state == TRANSCRIBE_STREAM_ACTIVE) return TRANSCRIBE_ERR_INVALID_ARG;
    const Model *m = s->model;
    if (p->family) {
        if (p->family->size < sizeof *p->family) return TRANSCRIBE_ERR_BAD_STRUCT_SIZE;
        if (!transcribe_model_accepts_ext_kind(m, TRANSCRIBE_EXT_SLOT_RUN, p->family->kind))
            return TRANSCRIBE_ERR_INVALID_ARG;
        if (p->family->size < sizeof(WhisperRun)) return TRANSCRIBE_ERR_BAD_STRUCT_SIZE;
    }
    if ((unsigned)p->task > TRANSCRIBE_TASK_INSTRUCT || (unsigned)p->timestamps > TRANSCRIBE_TIMESTAMPS_TOKEN ||
        (unsigned)p->pnc > TRANSCRIBE_PNC_MODE_ON || (unsigned)p->itn > TRANSCRIBE_ITN_MODE_ON ||
        (unsigned)p->diarize > TRANSCRIBE_DIARIZE_MODE_ON || (unsigned)p->transcript_style > TRANSCRIBE_TRANSCRIPT_STYLE_CLEAN)
        return TRANSCRIBE_ERR_INVALID_ARG;
    if (p->timestamps != TRANSCRIBE_TIMESTAMPS_AUTO && p->timestamps > s->model->caps.max_timestamp_kind)
        return TRANSCRIBE_ERR_UNSUPPORTED_TIMESTAMPS;
    if (!accepts(p->language, m->caps.languages, m->caps.n_languages))
        return TRANSCRIBE_ERR_UNSUPPORTED_LANGUAGE;
    if (p->task == TRANSCRIBE_TASK_TRANSLATE) {
        if (!m->caps.supports_translate) return TRANSCRIBE_ERR_UNSUPPORTED_TASK;
        if (!accepts(p->target_language, m->caps.translate_target_languages, m->caps.n_translate_target_languages))
            return TRANSCRIBE_ERR_UNSUPPORTED_LANGUAGE;
    }
    if (p->n_vocabulary < 0 || (p->n_vocabulary && !p->vocabulary)) return TRANSCRIBE_ERR_INVALID_ARG;
    for (int i = 0; i < p->n_vocabulary; ++i) if (!p->vocabulary[i]) return TRANSCRIBE_ERR_INVALID_ARG;
    if (p->task == TRANSCRIBE_TASK_INSTRUCT) return TRANSCRIBE_ERR_UNSUPPORTED_TASK;
    if (p->prefix && *p->prefix) {
        if (!transcribe_model_supports(m, TRANSCRIBE_FEATURE_TRANSCRIPT_PREFIX)) return TRANSCRIBE_ERR_INVALID_ARG;
        if (p->timestamps == TRANSCRIBE_TIMESTAMPS_AUTO) p->timestamps = TRANSCRIBE_TIMESTAMPS_NONE;
    }

    // v0.6 classifies these as advisory knobs. Unsupported requests warn,
    // while validation failures above leave the previous snapshot untouched.
    if (p->pnc) warn_ignored(p->pnc == TRANSCRIBE_PNC_MODE_ON ? "pnc=ON" : "pnc=OFF");
    if (p->itn) warn_ignored(p->itn == TRANSCRIBE_ITN_MODE_ON ? "itn=ON" : "itn=OFF");
    if (p->diarize) warn_ignored(p->diarize == TRANSCRIBE_DIARIZE_MODE_ON ? "diarize=ON" : "diarize=OFF");
    if (p->transcript_style)
        warn_ignored(p->transcript_style == TRANSCRIBE_TRANSCRIPT_STYLE_CLEAN
                     ? "transcript_style=CLEAN" : "transcript_style=VERBATIM");
    if (p->n_vocabulary && !transcribe_model_supports(m, TRANSCRIBE_FEATURE_VOCABULARY)) {
        emit(TRANSCRIBE_LOG_LEVEL_WARN, "This model ignores the vocabulary.");
        p->vocabulary = NULL;
        p->n_vocabulary = 0;
    }
    if (p->prompt && *p->prompt && !transcribe_model_supports(m, TRANSCRIBE_FEATURE_CONTEXT_PROMPT)) {
        emit(TRANSCRIBE_LOG_LEVEL_WARN, "This model ignores the context prompt.");
        p->prompt = NULL;
    }
    return TRANSCRIBE_OK;
}

// A string array has no direct slice representation in Blood. Every element
// was checked in validate_run. This callback is used only inside tb_prepare.
static const char *tb_vocabulary(uint64_t address, uint32_t index) {
    return ((const char *const *)address)[index];
}

static Status prepare(const Session *s, const Run *p, uint64_t *request) {
    WhisperRun defaults;
    transcribe_whisper_run_ext_init(&defaults);
    const WhisperRun *w = p->family ? (const WhisperRun *)p->family : &defaults;
    transcribe_ffi_Parameters options = {
        .context = s->model->family == COHERE ? s->n_ctx : s->limits.effective_n_ctx,
        .keep_tags = p->keep_special_tags,
        .timestamps = p->timestamps == TRANSCRIBE_TIMESTAMPS_SEGMENT || p->timestamps == TRANSCRIBE_TIMESTAMPS_AUTO,
        .translate = p->task == TRANSCRIBE_TASK_TRANSLATE,
        .prompt_all_segments = w->prompt_condition == TRANSCRIBE_WHISPER_PROMPT_ALL_SEGMENTS,
        .condition_on_prev_tokens = *(const unsigned char *)&w->condition_on_prev_tokens != 0,
        .max_prev_context_tokens = w->max_prev_context_tokens,
        .temperature = w->temperature,
        .temperature_inc = w->temperature_inc,
        .compression_ratio_thold = w->compression_ratio_thold,
        .logprob_thold = w->logprob_thold,
        .no_speech_thold = w->no_speech_thold,
        .seed = w->seed,
        .max_initial_timestamp = w->max_initial_timestamp,
    };
    transcribe_ffi_Callbacks cb = {
        .log_error = TB_FN(tb_log_error),
        .vocabulary = TB_FN(tb_vocabulary),
    };
    return checked_call(tb_prepare(&cb, s->model->handle, &options, p->language, (uintptr_t)p->vocabulary,
                                    p->n_vocabulary, p->prompt, p->prefix, w->initial_prompt, w->prompt_tokens,
                                    w->prompt_tokens ? w->n_prompt_tokens : 0, request));
}

// v0.6.0 validates the terms before starting a Unified stream, but only
// the offline transducers use them. Keep no caller-owned strings.
Status validate_stream_vocabulary(const Session *s, const Run *params) {
    uint64_t request = 0;
    Status status = prepare(s, params, &request);
    if (status) return status;
    tb_free_request(request);
    return checked_call(0);
}

static Status recognize(Session *s, Result *r, const float *pcm, int n, uint64_t request,
                        transcribe_timestamp_kind timestamps) {
    if (!pcm || n <= 0) return TRANSCRIBE_ERR_INVALID_ARG;
    if (s->abort && s->abort(s->userdata)) return TRANSCRIBE_ERR_ABORTED;
    if (s->model->family == QWEN) {
        if (s->limits.effective_n_ctx <= 256) return TRANSCRIBE_ERR_INPUT_TOO_LONG;
        if (s->kv_type == TRANSCRIBE_KV_TYPE_F32) return TRANSCRIBE_ERR_NOT_IMPLEMENTED;
    }
    if (!acquire_model(s->model)) return TRANSCRIBE_ERR_BACKEND;
    Session *previous = activate_callback(s);
    transcribe_ffi_Callbacks cb = result_callbacks();
    Status status = checked_call(tb_decode(&cb, s->model->handle, request, (uintptr_t)r, pcm, n));
    activate_callback(previous);
    release_model(s->model);
    bool partial = status == TRANSCRIBE_ERR_OUTPUT_TRUNCATED || status == TRANSCRIBE_ERR_OUTPUT_REPETITION;
    // Cancelling keeps the windows or pieces that were already finished.
    bool finished = r->chunks.count || ((s->model->family == COHERE || s->model->family == TINYASR) && r->text && *r->text);
    if (status == TRANSCRIBE_OK || partial || (status == TRANSCRIBE_ERR_ABORTED && finished)) {
        Status saved = finish_result(r, s->model, timestamps, n);
        if (saved == TRANSCRIBE_OK) {
            if (partial) {
                s->truncated = true;
                emit(TRANSCRIBE_LOG_LEVEL_WARN, "The output was cut off. The transcript may be incomplete.");
            }
            if (s->model->family == WHISPER) {
                free(s->chunks.rows);
                s->chunks = r->chunks;
                r->chunks = (Chunks){0};
            }
            return status;
        }
        status = saved;
    }
    free_result(r);
    return status;
}

// The generic serial fallback preserves failed slots and completed utterances
// on abort. A single run shares the implementation but returns its own status.
static Status run(Session *s, const float *const *pcm, const int *counts, int n, const Run *params, bool batch) {
    if (!s || !pcm || !counts || n <= 0) return TRANSCRIBE_ERR_INVALID_ARG;
    for (int i = 0; i < n; ++i) {
        if (pcm[i] && counts[i] > 0 && !finite_pcm(pcm[i], counts[i])) return TRANSCRIBE_ERR_INVALID_ARG;
    }
    Run options;
    Status status = validate_run(s, params, &options);
    if (status != TRANSCRIBE_OK) return status;
    if (batch && options.prefix && *options.prefix) return TRANSCRIBE_ERR_INVALID_ARG;
    Result *results = calloc(n, sizeof *results);
    if (!results) return TRANSCRIBE_ERR_OOM;
    if (!acquire_model(s->model)) {
        free(results);
        return TRANSCRIBE_ERR_BACKEND;
    }
    uint64_t request = 0;
    status = prepare(s, &options, &request);
    release_model(s->model);
    if (status != TRANSCRIBE_OK) {
        free(results);
        return status;
    }
    clear_session(s);
    s->results = results;
    s->count = n;
    s->batch = batch;
    for (int i = 0; i < n; ++i) {
        Result *r = &results[i];
        r->status = s->aborted ? TRANSCRIBE_ERR_ABORTED : recognize(s, r, pcm[i], counts[i], request, options.timestamps);
        if (r->status == TRANSCRIBE_ERR_ABORTED) s->aborted = true;
    }
    drop_handle(request, tb_free_request);
    s->timings = results[0].timings;
    if (!batch) return results[0].status;
    return s->aborted ? TRANSCRIBE_ERR_ABORTED : TRANSCRIBE_OK;
}

Status transcribe_run(Session *s, const float *pcm, int n, const Run *params) {
    if (!pcm || n <= 0) return TRANSCRIBE_ERR_INVALID_ARG;
    return run(s, &pcm, &n, 1, params, false);
}

Status transcribe_run_batch(Session *s, const float *const *pcm, const int *counts, int n, const Run *params) {
    return run(s, pcm, counts, n, params, true);
}

// Real recordings exercise the typed calls below. No fixture borrows data from a binding.
#include <pthread.h>
#include <sched.h>

typedef struct transcribe_capabilities Caps;

static Caps describe(Model *m, const char *family) {
    bool qwen = same(family, "qwen"), unified = same(family, "unified"), whisper = same(family, "whisper");
    CHECK(api.model_roles(m) == TRANSCRIBE_ROLE_ASR);
    CHECK(same(api.model_arch_string(m), qwen ? "qwen3_asr" : whisper ? "whisper" : "parakeet"));
    CHECK(same(api.model_meta_val_str(m, "general.architecture"), api.model_arch_string(m)));
    CHECK(same(api.model_meta_val_str(m, NULL), "") && same(api.model_meta_val_str(m, "tokenizer.ggml.tokens"), ""));
    CHECK(same(api.model_meta_val_str(m, "general.file_type"), "") && same(api.model_meta_val_str(m, "missing"), ""));
    printf("variant %s\n", api.model_variant_string(m));
    const char *keys[] = {"general.name", "stt.variant", "general.license", "general.author", "tokenizer.ggml.model"};
    for (size_t i = 0; i < COUNT(keys); ++i) {
        const char *value = api.model_meta_val_str(m, keys[i]);
        CHECK(value);
        printf("%s %s\n", keys[i], value);
    }
    struct { Caps value; uint64_t tail; } large = {.tail = UINT64_MAX};
    api.capabilities_init(&large.value);
    large.value.struct_size = sizeof(large);
    OK(model_get_capabilities(m, &large.value));
    CHECK(large.value.struct_size == sizeof(large) && large.tail == UINT64_MAX);
    INIT(capabilities, c);
    c.struct_size = END(c, supports_streaming) - 1;
    SHORT(model_get_capabilities(m, &c));
    c.struct_size++;
    c.max_audio_ms = -1;
    OK(model_get_capabilities(m, &c));
    CHECK(c.max_audio_ms == -1 && c.native_sample_rate == 16000 && (c.supports_streaming == unified || qwen));
    api.capabilities_init(&c);
    OK(model_get_capabilities(m, &c));
    CHECK(c.native_sample_rate == 16000 && c.n_languages > 0 && c.languages);
    // Only transcribe.blood streams Qwen. abi/tests/live.c covers that.
    CHECK((c.supports_streaming == unified || qwen) && !c.supports_spec_decode && (!c.supports_translate || whisper));
    CHECK(c.max_timestamp_kind == (qwen ? TRANSCRIBE_TIMESTAMPS_NONE :
                                  whisper ? TRANSCRIBE_TIMESTAMPS_SEGMENT : TRANSCRIBE_TIMESTAMPS_TOKEN));
    printf("capabilities %d %d %d %" PRId64 "\n", c.max_timestamp_kind, unified,
           c.supports_language_detect, c.max_audio_ms);
    for (int i = 0; i < c.n_languages; ++i) {
        CHECK(c.languages[i] && *c.languages[i]);
        printf("language %s\n", c.languages[i]);
    }
    CHECK(c.n_translate_target_languages >= 0 && (c.n_translate_target_languages == 0 ||
          (whisper && c.supports_translate && c.n_translate_target_languages == 1 &&
           c.translate_target_languages && same(c.translate_target_languages[0], "en"))));
    CHECK(!api.model_supports(m, 999) && api.model_supports(m, TRANSCRIBE_FEATURE_CANCELLATION));
    for (int f = 0; f <= TRANSCRIBE_FEATURE_TRANSCRIPT_STYLE; ++f) {
        if (!api.model_supports(m, f)) continue;
        CHECK(f == TRANSCRIBE_FEATURE_CANCELLATION || f == TRANSCRIBE_FEATURE_VOCABULARY ||
              (f == TRANSCRIBE_FEATURE_CONTEXT_PROMPT && (qwen || whisper)) ||
              (whisper && (f == TRANSCRIBE_FEATURE_INITIAL_PROMPT || f == TRANSCRIBE_FEATURE_TEMPERATURE_FALLBACK ||
                          f == TRANSCRIBE_FEATURE_LONG_FORM || f == TRANSCRIBE_FEATURE_TRANSCRIPT_PREFIX)));
    }
    for (size_t i = 0; i < COUNT(kinds); ++i) {
        CHECK(api.model_accepts_ext_kind(m, TRANSCRIBE_EXT_SLOT_STREAM, kinds[i]) ==
              (unified && kinds[i] == TRANSCRIBE_EXT_KIND_PARAKEET_BUFFERED_STREAM));
        if (api.model_accepts_ext_kind(m, TRANSCRIBE_EXT_SLOT_RUN, kinds[i]))
            CHECK(whisper && kinds[i] == TRANSCRIBE_EXT_KIND_WHISPER_RUN);
        CHECK(!api.model_accepts_ext_kind(m, TRANSCRIBE_EXT_SLOT_DIARIZE_RUN, kinds[i]));
    }
    return c;
}

static void tokenize(Model *m, const char *text) {
    int32_t ids[64] = {0};
    CHECK(api.tokenize(m, NULL, ids, COUNT(ids)) == INT_MIN);
    int n = api.tokenize(m, text, NULL, 0);
    if (same(api.model_arch_string(m), "parakeet")) {
        CHECK(n == INT_MIN);
        return;
    }
    CHECK(n < 0 && n > -(int)COUNT(ids));
    n = -n;
    CHECK(api.tokenize(m, text, ids, n - 1) == -n);
    ids[n] = -777;
    CHECK(api.tokenize(m, text, ids, n) == n && ids[n] == -777);
    printf("tokenize %s", text);
    for (int i = 0; i < n; ++i) printf(" %d", ids[i]);
    putchar('\n');
    CHECK(api.tokenize(m, "", ids, COUNT(ids)) == 0);
}

static const char mixed[] = "唔緊要。 Café e\u0301 👩‍💻";

static void token_vectors(Model *m) {
    tokenize(m, "Hello, 你好! 123");
    tokenize(m, mixed);
    // Non-Latin marks affect both word boundaries and apostrophe splitting.
    tokenize(m, "สวัสดี");
    tokenize(m, "تَ");
    tokenize(m, "कि't");
}

struct Readers {
    Model *model;
    int n;
    int32_t expected[64];
    atomic_int ready, failures;
};

static void *read_ids(void *data) {
    struct Readers *r = data;
    int32_t ids[COUNT(r->expected)];
    atomic_fetch_add(&r->ready, 1);
    while (atomic_load(&r->ready) < 2) sched_yield();
    for (int i = 0; i < 64; ++i) {
        if (api.tokenize(r->model, mixed, NULL, 0) != -r->n ||
            api.tokenize(r->model, mixed, ids, COUNT(ids)) != r->n ||
            memcmp(ids, r->expected, r->n * sizeof(*ids))) atomic_fetch_add(&r->failures, 1);
    }
    return NULL;
}

// Two readers of the same model. Overlapping inference is outside the 0.x contract.
static void shared_tokenizer(Model *m) {
    struct Readers r = {.model = m};
    r.n = api.tokenize(m, mixed, r.expected, COUNT(r.expected));
    CHECK(r.n > 0 && (size_t)r.n <= COUNT(r.expected));
    pthread_t other;
    CHECK(!pthread_create(&other, NULL, read_ids, &r));
    read_ids(&r);
    CHECK(!pthread_join(other, NULL));
    if (r.failures) fprintf(stderr, "%d concurrent tokenizer reads disagreed\n", atomic_load(&r.failures));
    CHECK(!r.failures);
}

static void rows(Session *s) {
    int ns = api.n_segments(s), nw = api.n_words(s), nt = api.n_tokens(s);
    CHECK(api.batch_n_results(s) >= 1);
    OK(batch_status(s, 0));
    CHECK(same(api.full_text(s), api.batch_full_text(s, 0)) && *api.full_text(s));
    CHECK(same(api.raw_text(s), api.batch_raw_text(s, 0)) && *api.raw_text(s));
    CHECK(same(api.detected_language(s), api.batch_detected_language(s, 0)));
    CHECK(api.returned_timestamp_kind(s) == api.batch_returned_timestamp_kind(s, 0));
    CHECK(ns > 0 && ns == api.batch_n_segments(s, 0) && nw == api.batch_n_words(s, 0) &&
          nt == api.batch_n_tokens(s, 0) && !api.n_speaker_segments(s) && !api.batch_n_speaker_segments(s, 0));
    printf("result %s | %s | %s | %d %d %d %d\n", api.full_text(s), api.raw_text(s), api.detected_language(s),
           api.returned_timestamp_kind(s), ns, nw, nt);
#define PAIR(type) \
    INIT(type, a); INIT(type, b); \
    OK(get_##type(s, i, &a)); OK(batch_get_##type(s, 0, i, &b)); \
    CHECK(same(a.text, b.text) && a.t0_ms == b.t0_ms && a.t1_ms == b.t1_ms && a.t0_ms >= 0 && a.t1_ms >= a.t0_ms)
    for (int i = 0; i < ns; ++i) {
        PAIR(segment);
        CHECK(!a.speaker_id && !b.speaker_id && a.first_word == b.first_word && a.n_words == b.n_words &&
              a.first_token == b.first_token && a.n_tokens == b.n_tokens);
        printf("segment %" PRId64 " %" PRId64 " %d %d %d %d %s\n", a.t0_ms, a.t1_ms, a.first_word, a.n_words,
               a.first_token, a.n_tokens, a.text);
    }
    for (int i = 0; i < nw; ++i) {
        PAIR(word);
        CHECK(a.seg_index == b.seg_index && a.first_token == b.first_token && a.n_tokens == b.n_tokens);
        printf("word %" PRId64 " %" PRId64 " %d %d %d %s\n", a.t0_ms, a.t1_ms, a.seg_index, a.first_token, a.n_tokens, a.text);
    }
    for (int i = 0; i < nt; ++i) {
        PAIR(token);
        CHECK(a.seg_index == b.seg_index && a.word_index == b.word_index && a.id == b.id);
        CHECK((isnan(a.p) && isnan(b.p)) || (a.p == b.p && a.p >= 0 && a.p <= 1));
        printf("token %" PRId64 " %" PRId64 " %d %d %d %s\n", a.t0_ms, a.t1_ms, a.seg_index, a.word_index, a.id, a.text);
    }
#undef PAIR
    INIT(segment, small);
    small.struct_size = END(small, text);
    small.speaker_id = 123;
    OK(get_segment(s, 0, &small));
    CHECK(small.text && small.speaker_id == 123);
    small.struct_size--;
    SHORT(get_segment(s, 0, &small));
    missing_rows(s);
}

static void errors(Session *s, const float *pcm, int n, Caps caps) {
    const Model *m = api.get_model(s);
    char *text = strdup(api.full_text(s));
    CHECK(text && *text);
    const float bad[] = {0, NAN, INFINITY, -INFINITY};
    INVALID(run(s, NULL, n, NULL));
    INVALID(run(s, pcm, 0, NULL));
    INVALID(run(s, pcm, -1, NULL));
    for (size_t i = 1; i < COUNT(bad); ++i) INVALID(run(s, bad + i, 1, NULL));
    INVALID(run_batch(s, &pcm, &n, 0, NULL));
    INVALID(run_batch(s, &pcm, NULL, 1, NULL));
    INVALID(run_batch(s, NULL, &n, 1, NULL));
    INIT(parakeet_buffered_stream_ext, ext);
#define REJECT(field, value, code) do { \
    INIT(run_params, bad_params); \
    bad_params.field = (value); \
    EXPECT(run(s, pcm, n, &bad_params), TRANSCRIBE_ERR_##code); \
    EXPECT(run_batch(s, &pcm, &n, 1, &bad_params), TRANSCRIBE_ERR_##code); \
    CHECK(same(api.full_text(s), text)); \
} while (0)
    REJECT(struct_size, 0, BAD_STRUCT_SIZE);
    REJECT(struct_size, END(bad_params, spec_k_drafts) - 1, BAD_STRUCT_SIZE);
    REJECT(task, 42, INVALID_ARG);
    REJECT(timestamps, 42, INVALID_ARG);
    REJECT(pnc, 42, INVALID_ARG);
    REJECT(itn, 42, INVALID_ARG);
    REJECT(diarize, 42, INVALID_ARG);
    REJECT(transcript_style, 42, INVALID_ARG);
    REJECT(language, "zz-XX", UNSUPPORTED_LANGUAGE);
    REJECT(n_vocabulary, -1, INVALID_ARG);
    REJECT(n_vocabulary, 1, INVALID_ARG);
    REJECT(family, &ext.ext, INVALID_ARG);
    ext.ext.size = sizeof(ext.ext) - 1;
    REJECT(family, &ext.ext, BAD_STRUCT_SIZE);
    REJECT(task, TRANSCRIBE_TASK_INSTRUCT, UNSUPPORTED_TASK);
    if (!caps.supports_translate) REJECT(task, TRANSCRIBE_TASK_TRANSLATE, UNSUPPORTED_TASK);
    if (caps.max_timestamp_kind < TRANSCRIBE_TIMESTAMPS_TOKEN)
        REJECT(timestamps, TRANSCRIBE_TIMESTAMPS_TOKEN, UNSUPPORTED_TIMESTAMPS);
    if (!api.model_supports(m, TRANSCRIBE_FEATURE_TRANSCRIPT_PREFIX)) REJECT(prefix, "Hello", INVALID_ARG);
    if (api.model_supports(m, TRANSCRIBE_FEATURE_CONTEXT_PROMPT)) REJECT(prompt, "<|endoftext|>", INVALID_ARG);
#undef REJECT
    INIT(run_params, terms);
    const char *word = NULL;
    terms.vocabulary = &word;
    terms.n_vocabulary = 1;
    INVALID(run(s, pcm, n, &terms));
    if (api.model_supports(m, TRANSCRIBE_FEATURE_VOCABULARY) && !same(api.model_arch_string(m), "parakeet")) {
        word = "<|endoftext|>";
        INVALID(run(s, pcm, n, &terms));
    }
    if (!caps.supports_streaming) EXPECT(stream_begin(s, NULL, NULL), TRANSCRIBE_ERR_NOT_IMPLEMENTED);
    CHECK(api.stream_get_state(s) == TRANSCRIBE_STREAM_IDLE && same(api.full_text(s), text));
    free(text);
}

static void limits(Model *m, Session *s, Caps caps, const float *pcm, int n) {
    Session *other;
    INIT(session_limits, lim);
    INVALID(session_get_limits(s, NULL));
    lim.struct_size = 0;
    SHORT(session_get_limits(s, &lim));
    api.session_limits_init(&lim);
    OK(session_get_limits(s, &lim));
    CHECK(lim.effective_max_audio_ms == caps.max_audio_ms);
    printf("limits %d %" PRId64 " %" PRId64 "\n", lim.effective_n_ctx, lim.effective_max_audio_ms, lim.max_kv_bytes);
#define REJECT_SESSION(field, v, code) do { \
    INIT(session_params, p); p.field = (v); other = POISON; \
    EXPECT(session_init(m, &p, &other), TRANSCRIBE_ERR_##code); CHECK(!other); \
} while (0)
    REJECT_SESSION(n_ctx, -1, INVALID_ARG);
    REJECT_SESSION(n_threads, -1, INVALID_ARG);
    REJECT_SESSION(kv_type, 88, INVALID_ARG);
    REJECT_SESSION(struct_size, END(p, kv_type) - 1, BAD_STRUCT_SIZE);
#undef REJECT_SESSION
    INIT(session_params, p);
    p.kv_type = TRANSCRIBE_KV_TYPE_F32;
    p.n_ctx = 256;
    p.n_threads = 2;
    OK(session_init(m, &p, &other));
    INIT(session_limits, narrow);
    OK(session_get_limits(other, &narrow));
    if (caps.max_audio_ms) {
        CHECK(lim.effective_n_ctx > p.n_ctx && narrow.effective_n_ctx == p.n_ctx && lim.max_kv_bytes > 0);
        CHECK(narrow.effective_max_audio_ms < caps.max_audio_ms);
        CHECK(narrow.max_kv_bytes * lim.effective_n_ctx == lim.max_kv_bytes * p.n_ctx * 2);
        EXPECT(run(other, pcm, n, NULL), TRANSCRIBE_ERR_INPUT_TOO_LONG);
        CHECK(!api.was_truncated(other) && !*api.full_text(other));
    } else {
        CHECK(!narrow.effective_n_ctx && !narrow.effective_max_audio_ms && !narrow.max_kv_bytes);
    }
    api.session_free(other);
}

struct Stop { pthread_t thread; int calls; bool stop; Model *model; int needed; };

static bool cancel(void *userdata) {
    struct Stop *p = userdata;
    CHECK(p && pthread_equal(pthread_self(), p->thread));
    // A pre-armed callback can inspect the model without re-entering its active session.
    if (!p->calls && p->model) {
        INIT(capabilities, c);
        OK(model_get_capabilities(p->model, &c));
        CHECK(c.n_languages > 0 && api.model_supports(p->model, TRANSCRIBE_FEATURE_CANCELLATION));
        CHECK(api.tokenize(p->model, mixed, NULL, 0) == p->needed);
    }
    p->calls++;
    return p->stop;
}

static void timings(Session *s) {
    INIT(timings, t);
    INIT(timings, batch);
    INVALID(get_timings(s, NULL));
    t.struct_size = 0;
    SHORT(get_timings(s, &t));
    SHORT(batch_get_timings(s, 0, &t));
    api.timings_init(&t);
    OK(get_timings(s, &t));
    OK(batch_get_timings(s, 0, &batch));
    CHECK(isfinite(t.load_ms) && t.load_ms > 0 && t.load_ms == batch.load_ms);
    CHECK(t.mel_ms >= 0 && t.encode_ms >= 0 && t.decode_ms >= 0);
    int info = logs[TRANSCRIBE_LOG_LEVEL_INFO];
    api.print_timings(s);
    CHECK(logs[TRANSCRIBE_LOG_LEVEL_INFO] > info);
    api.reset_timings(s);
    OK(get_timings(s, &t));
    CHECK(t.load_ms == batch.load_ms && !t.mel_ms && !t.encode_ms && !t.decode_ms);
}

struct Work { Session *session; const float *pcm; int n; struct transcribe_run_params params; };

static void *worker(void *data) {
    struct Work *w = data;
    OK(run(w->session, w->pcm, w->n, &w->params));
    return NULL;
}

static void reuse(Model *m, Session *s, const float *pcm, int n[2], const struct transcribe_run_params *p) {
    const float *next = pcm + n[0];
    const char *borrowed = api.full_text(s), *raw = api.raw_text(s);
    INIT(segment, first);
    OK(get_segment(s, 0, &first));
    char *text = strdup(borrowed), *segment = strdup(first.text), *original = strdup(raw);
    CHECK(text && segment && original);
    struct Stop stop = {.thread = pthread_self(), .stop = true, .model = m,
                        .needed = api.tokenize(m, mixed, NULL, 0)};
    api.set_abort_callback(s, cancel, &stop);
    Session *second;
    INIT(session_params, options);
    options.n_threads = 2;
    options.n_ctx = -1;
    options.struct_size = END(options, kv_type); // Older caller. Trailing n_ctx must be ignored.
    OK(session_init(m, &options, &second));
    CHECK(second && second != s && api.get_model(second) == m);
    struct Work w = {second, next, n[1], *p};
    w.params.struct_size = END(w.params, spec_k_drafts);
    w.params.transcript_style = 88;
    pthread_t thread;
    CHECK(!pthread_create(&thread, NULL, worker, &w) && !pthread_join(thread, NULL));
    rows(second);
    INIT(segment, row);
    OK(get_segment(second, 0, &row));
    char *other_segment = strdup(row.text);
    char *other = strdup(api.full_text(second));
    CHECK(other_segment && other && !same(other, text));
    api.close(second);
    CHECK(!stop.calls && same(borrowed, text) && same(raw, original) && same(first.text, segment));
    CHECK(same(api.full_text(s), text));
    free(segment);
    free(original);

    EXPECT(run(s, pcm, n[0], p), TRANSCRIBE_ERR_ABORTED);
    CHECK(stop.calls && api.was_aborted(s) && !api.was_truncated(s) && !*api.full_text(s));
    stop.calls = 0;
    const float *pair[] = {pcm, next};
    EXPECT(run_batch(s, pair, n, 2, p), TRANSCRIBE_ERR_ABORTED);
    CHECK(stop.calls && api.was_aborted(s) && api.batch_n_results(s) == 2);
    EXPECT(batch_status(s, 0), TRANSCRIBE_ERR_ABORTED);
    EXPECT(batch_status(s, 1), TRANSCRIBE_ERR_ABORTED);
    api.set_abort_callback(s, NULL, NULL);

    const float *batch[] = {pcm, NULL, next, next};
    int sizes[] = {n[0], 1, n[1], 0};
    OK(run_batch(s, batch, sizes, 4, p));
    CHECK(!api.was_aborted(s) && !api.was_truncated(s) && api.batch_n_results(s) == 4);
    CHECK(same(api.full_text(s), text) && same(api.batch_full_text(s, 2), other));
    OK(batch_status(s, 2));
    EXPECT(batch_status(s, 1), TRANSCRIBE_ERR_INVALID_ARG);
    EXPECT(batch_status(s, 3), TRANSCRIBE_ERR_INVALID_ARG);
    CHECK(same(api.batch_full_text(s, 1), "") && !api.batch_n_segments(s, 3));
    rows(s);
    OK(batch_get_segment(s, 2, 0, &row));
    CHECK(same(row.text, other_segment) && !api.batch_n_tokens(s, 1));
    free(other_segment);
    float invalid = INFINITY;
    batch[1] = &invalid;
    INVALID(run_batch(s, batch, sizes, 4, p));
    CHECK(api.batch_n_results(s) == 4 && same(api.batch_full_text(s, 2), other));
    // An invalid item is a completed batch. Slot zero replaces the former result.
    batch[0] = NULL;
    OK(run_batch(s, batch, sizes, 1, p));
    EXPECT(batch_status(s, 0), TRANSCRIBE_ERR_INVALID_ARG);
    CHECK(api.batch_n_results(s) == 1 && !*api.full_text(s) && !api.n_segments(s));
    free(other);
    free(text);
}

static void whisper_options(Session *s, const float *pcm, int n, Caps caps) {
    const Model *m = api.get_model(s);
    INIT(whisper_chunk_trace, trace);
    CHECK(api.get_whisper_chunk_count(s) == 1);
    OK(get_whisper_chunk_trace(s, 0, &trace));
    CHECK(!trace.t0_ms && trace.t1_ms > 0 && trace.no_speech_prob >= 0 && trace.no_speech_prob <= 1);
    CHECK(!trace.no_speech_triggered && isfinite(trace.avg_logprob) && trace.compression_ratio > 0);
    INIT(run_params, p);
    p.language = "en";
    INIT(whisper_run_ext, ext);
    p.family = &ext.ext;
    if (api.model_accepts_ext_kind(m, TRANSCRIBE_EXT_SLOT_RUN, ext.ext.kind)) {
        ext.ext.size--;
        SHORT(run(s, pcm, n, &p));
        ext.ext.size++;
        ext.prompt_condition = TRANSCRIBE_WHISPER_PROMPT_ALL_SEGMENTS;
        INVALID(run(s, pcm, n, &p));
        api.whisper_run_ext_init(&ext);
        if (api.model_supports(m, TRANSCRIBE_FEATURE_INITIAL_PROMPT)) {
            ext.initial_prompt = "<|endoftext|>";
            INVALID(run(s, pcm, n, &p));
            ext.initial_prompt = "A story";
        }
        // Force a second temperature tier, so an ignored extension cannot pass.
        bool fallback = api.model_supports(m, TRANSCRIBE_FEATURE_TEMPERATURE_FALLBACK);
        ext.temperature_inc = fallback ? 1 : 0;
        ext.compression_ratio_thold = 0;
        ext.seed = 42;
        OK(run(s, pcm, n, &p));
        OK(get_whisper_chunk_trace(s, 0, &trace));
        CHECK(trace.n_fallbacks == fallback && trace.temperature_used == (float)fallback);
    } else {
        CHECK(!api.model_supports(m, TRANSCRIBE_FEATURE_INITIAL_PROMPT));
        CHECK(!api.model_supports(m, TRANSCRIBE_FEATURE_TEMPERATURE_FALLBACK));
        INVALID(run(s, pcm, n, &p));
    }
    p.family = NULL;
    if (api.model_supports(m, TRANSCRIBE_FEATURE_LONG_FORM)) {
        int window = 30 * 16000;
        float *recording = calloc(window + n, sizeof(float));
        CHECK(recording && n < window);
        memcpy(recording, pcm, n * sizeof(float));
        memcpy(recording + window, pcm, n * sizeof(float));
        OK(run(s, recording, window + n, &p));
        free(recording);
        int chunks = api.get_whisper_chunk_count(s);
        CHECK(chunks >= 2);
        OK(get_whisper_chunk_trace(s, chunks - 1, &trace));
        CHECK(trace.t0_ms > 0 && trace.t1_ms > 30000 && *api.full_text(s));
    }
    if (api.model_supports(m, TRANSCRIBE_FEATURE_TRANSCRIPT_PREFIX)) {
        p.prefix = "He tried";
        OK(run(s, pcm, n, &p));
        CHECK(strstr(api.raw_text(s), "He tried") && !strstr(api.full_text(s), "He tried"));
        p.prefix = NULL;
    }
    if (caps.supports_translate) {
        p.task = TRANSCRIBE_TASK_TRANSLATE;
        p.target_language = "zz";
        EXPECT(run(s, pcm, n, &p), TRANSCRIBE_ERR_UNSUPPORTED_LANGUAGE);
        p.target_language = "en";
        OK(run(s, pcm, n, &p));
        CHECK(*api.full_text(s));
    }
}

static void stream(Session *s, const float *pcm, int n, transcribe_stream_commit_policy policy) {
    INIT(parakeet_buffered_stream_ext, ext);
    INIT(stream_params, sp);
    INIT(run_params, rp);
    INIT(stream_update, u);
    char language[] = "en";
    rp.language = language;
    sp.family = &ext.ext;
    sp.commit_policy = policy;
    if (policy == TRANSCRIBE_STREAM_COMMIT_AUTO) {
        char *previous = strdup(api.full_text(s));
        CHECK(previous && *previous);
        rp.task = TRANSCRIBE_TASK_TRANSLATE;
        EXPECT(stream_begin(s, &rp, NULL), TRANSCRIBE_ERR_UNSUPPORTED_TASK);
        rp.task = TRANSCRIBE_TASK_TRANSCRIBE;
        sp.commit_policy = 99;
        INVALID(stream_begin(s, NULL, &sp));
        sp.commit_policy = policy;
        sp.stable_prefix_agreement_n = 33;
        INVALID(stream_begin(s, NULL, &sp));
        sp.struct_size = END(sp, family) - 1;
        SHORT(stream_begin(s, NULL, &sp));
        sp.struct_size++;
        sp.commit_policy = 99; // Not part of this prefix.
        ext.ext.size--;
        SHORT(stream_begin(s, NULL, &sp));
        ext.ext.size++;
        ext.ext.kind = TRANSCRIBE_EXT_KIND_PARAKEET_STREAM;
        INVALID(stream_begin(s, NULL, &sp));
        api.parakeet_buffered_stream_ext_init(&ext);
        int wrong[] = {-2, 0, 159, 120000};
        for (size_t i = 0; i < COUNT(wrong); ++i) {
            ext.chunk_ms = wrong[i];
            INVALID(stream_begin(s, NULL, &sp));
        }
        CHECK(api.stream_get_state(s) == TRANSCRIBE_STREAM_IDLE && same(api.full_text(s), previous));
        free(previous);
    }
    ext.left_ms = 5600;
    ext.chunk_ms = 160;
    ext.right_ms = policy == TRANSCRIBE_STREAM_COMMIT_STABLE_PREFIX ? 400 : 160;
    struct Stop stop = {.thread = pthread_self()};
    api.set_abort_callback(s, cancel, &stop);
    OK(stream_begin(s, &rp, &sp));
    // All supplied buffers can change immediately after begin returns.
    strcpy(language, "zz");
    ext.chunk_ms = 0;
    sp.commit_policy = 99;
    CHECK(api.stream_get_state(s) == TRANSCRIBE_STREAM_ACTIVE);
    empty(s);
    INVALID(stream_begin(s, NULL, NULL));
    INVALID(run(s, pcm, n, NULL));
    INVALID(run_batch(s, &pcm, &n, 1, NULL));
    u.struct_size = END(u, buffered_ms) - 1;
    SHORT(stream_feed(s, pcm, 1, &u));
    SHORT(stream_finalize(s, &u));
    u.struct_size++;
    u.tentative_changed = u.committed_changed = true;
    OK(stream_feed(s, pcm, 1, &u));
    CHECK(u.tentative_changed && u.committed_changed && !u.is_final);
    api.stream_update_init(&u);
    int revision = 0, tokens = 0;
    bool partial = false;
    char committed[512] = "", tentative[512] = "";
    for (int pos = 1;;) {
        bool final = pos == n;
        if (!final) {
            int count = n - pos < 6413 ? n - pos : 6413;
            OK(stream_feed(s, pcm + pos, count, &u));
            pos += count;
        } else if (policy == TRANSCRIBE_STREAM_COMMIT_STABLE_PREFIX) {
            char *saved = strdup(api.full_text(s));
            CHECK(saved && *saved);
            stop.stop = true;
            EXPECT(stream_feed(s, pcm, 1, NULL), TRANSCRIBE_ERR_ABORTED);
            CHECK(api.was_aborted(s) && api.stream_get_state(s) == TRANSCRIBE_STREAM_FAILED);
            INVALID(stream_finalize(s, NULL));
            CHECK(api.stream_last_status(s) == TRANSCRIBE_ERR_ABORTED && same(api.full_text(s), saved));
            free(saved);
            break;
        } else {
            OK(stream_finalize(s, &u));
        }
        INIT(stream_text, t);
        OK(stream_get_text(s, &t));
        CHECK(same(t.full_text, api.full_text(s)) && t.full_text_bytes == strlen(t.full_text));
        CHECK(t.committed_text && t.committed_text_bytes == strlen(t.committed_text));
        CHECK(t.tentative_text && t.tentative_text_bytes == strlen(t.tentative_text));
        CHECK(t.raw_tentative_start_bytes <= t.full_text_bytes &&
              same(t.tentative_text, t.full_text + t.raw_tentative_start_bytes));
        CHECK(!strncmp(t.committed_text, committed, strlen(committed)));
        CHECK(u.committed_changed == !same(t.committed_text, committed));
        CHECK(u.tentative_changed == !same(t.tentative_text, tentative));
        CHECK(t.committed_text_bytes < sizeof(committed) && t.tentative_text_bytes < sizeof(tentative));
        strcpy(committed, t.committed_text);
        strcpy(tentative, t.tentative_text);
        CHECK(u.is_final == final && u.input_received_ms == pos / 16);
        CHECK(u.revision == api.stream_revision(s) && u.revision >= revision);
        CHECK(u.result_changed == (u.revision > revision) && api.stream_n_committed_tokens(s) >= tokens);
        revision = u.revision;
        tokens = api.stream_n_committed_tokens(s);
        // Buffered Unified publishes token rows only, including at finalization.
        CHECK(!api.n_segments(s) && !api.n_words(s));
        CHECK(!api.stream_n_committed_segments(s) && !api.stream_n_committed_words(s));
        int nt = api.n_tokens(s);
        CHECK(api.returned_timestamp_kind(s) == (nt ? TRANSCRIBE_TIMESTAMPS_TOKEN : TRANSCRIBE_TIMESTAMPS_NONE));
        for (int i = 0; i < nt; ++i) {
            INIT(token, row);
            OK(get_token(s, i, &row));
            CHECK(row.text && row.word_index == -1 && row.seg_index == 0 && row.t1_ms > row.t0_ms);
            printf("live %d %" PRId64 " %" PRId64 " %s\n", row.id, row.t0_ms, row.t1_ms, row.text);
        }
        printf("stream %d %d %d %d %d %" PRId64 " %" PRId64 " %s | %s | %s\n", policy, pos, final, revision,
               tokens, u.audio_committed_ms, u.buffered_ms, t.full_text, committed, tentative);
        if (final) {
            CHECK(api.stream_get_state(s) == TRANSCRIBE_STREAM_FINISHED && !api.was_truncated(s));
            CHECK(u.result_changed && !u.buffered_ms && u.audio_committed_ms == n / 16);
            CHECK(*committed && !*tentative && same(committed, t.full_text));
            CHECK(tokens > 0 && tokens == api.n_tokens(s));
            INVALID(stream_finalize(s, NULL));
            INVALID(stream_feed(s, pcm, 1, NULL));
            break;
        }
        if (policy == TRANSCRIBE_STREAM_COMMIT_ON_FINALIZE)
            CHECK(!*committed && !tokens && !u.audio_committed_ms && same(tentative, t.full_text));
        if (*t.full_text && !partial) {
            partial = true;
            float bad = NAN;
            INVALID(stream_feed(s, &bad, 1, &u));
            INVALID(stream_feed(s, pcm, 0, NULL));
            CHECK(!u.revision && !u.input_received_ms && !u.result_changed);
            CHECK(api.stream_get_state(s) == TRANSCRIBE_STREAM_ACTIVE && api.stream_revision(s) == revision);
        }
    }
    CHECK(partial && stop.calls);
    api.set_abort_callback(s, NULL, NULL);
}

static void model_tests(const char *family, const char *path, const char *backend) {
    printf("backend %s\n", backend);
    INIT(model_load_params, load);
    load.metadata_only = true;
    Model *m = NULL;
    Session *s = POISON;
    OK(model_load_file(path, &load, &m));
    CHECK(m && !api.model_device(m) && same(api.model_backend(m), ""));
    INVALID(session_init(m, NULL, &s));
    CHECK(!s);
    s = POISON;
    INVALID(open(path, &load, NULL, &s));
    CHECK(!s);
    describe(m, family);
    if (same(backend, "metadata")) {
        token_vectors(m);
        if (!same(api.model_arch_string(m), "parakeet")) shared_tokenizer(m);
    }
    api.model_free(m);
    if (same(backend, "metadata")) {
        CHECK(!api.backend_available(GPU_BACKEND));
        api.model_load_params_init(&load);
        load.backend = GPU_BACKEND;
        reject_load(path, &load, TRANSCRIBE_ERR_BACKEND);
        if (!api.backend_available(TRANSCRIBE_BACKEND_CPU)) {
            load.backend = TRANSCRIBE_BACKEND_CPU;
            reject_load(path, &load, TRANSCRIBE_ERR_BACKEND);
        }
        return;
    }

    int n[2];
    CHECK(fread(n, sizeof(int), 2, stdin) == 2);
    float *pcm = malloc((n[0] + n[1]) * sizeof(float));
    CHECK(pcm && fread(pcm, sizeof(float), n[0] + n[1], stdin) == (size_t)(n[0] + n[1]));
    OK(init_backends_ex(NULL));
    api.model_load_params_init(&load);
    load.backend = same(backend, GPU_KIND) ? GPU_BACKEND : TRANSCRIBE_BACKEND_CPU;
    CHECK(api.backend_available(load.backend));
    for (int i = 0; i < api.device_count(); ++i) {
        INIT(device_info, d);
        OK(device_get_info(api.device_get(i), &d));
        if (same(d.kind, backend)) load.device = api.device_get(i);
    }
    CHECK(load.device);
    if (same(family, "unified")) {
        INIT(model_load_params, bad);
        bad.backend = OTHER_BACKEND;
        reject_load(path, &bad, TRANSCRIBE_ERR_BACKEND);
        bad.device = load.device;
        reject_load(path, &bad, TRANSCRIBE_ERR_INVALID_ARG);
    }
    OK(model_load_file(path, &load, &m));
    CHECK(m && api.model_device(m) == load.device);
    INIT(device_info, device);
    OK(device_get_info(load.device, &device));
    CHECK(same(api.model_backend(m), device.name) || same(api.model_backend(m), device.kind));
    roles(m);
    Caps caps = describe(m, family);
    token_vectors(m);

    INIT(session_params, params);
    params.n_threads = 2;
    OK(session_init(m, &params, &s));
    CHECK(s && api.get_model(s) == m);
    empty(s);
    limits(m, s, caps, pcm, n[0]);
    INIT(run_params, p);
    p.language = same(family, "qwen") ? "yue" : "en";
    OK(run(s, pcm, n[0], &p));
    CHECK(same(api.detected_language(s), "") && api.returned_timestamp_kind(s) == caps.max_timestamp_kind);
    rows(s);
    timings(s);
    errors(s, pcm, n[0], caps);
    reuse(m, s, pcm, n, &p);
    if (caps.max_timestamp_kind == TRANSCRIBE_TIMESTAMPS_TOKEN) {
        p.timestamps = TRANSCRIBE_TIMESTAMPS_WORD;
        OK(run(s, pcm, n[0], &p));
        CHECK(api.returned_timestamp_kind(s) == TRANSCRIBE_TIMESTAMPS_WORD && api.n_words(s) && !api.n_tokens(s));
        rows(s);
    }
    p.language = NULL;
    p.timestamps = TRANSCRIBE_TIMESTAMPS_NONE;
    p.pnc = TRANSCRIBE_PNC_MODE_OFF;
    p.itn = TRANSCRIBE_ITN_MODE_ON;
    p.diarize = TRANSCRIBE_DIARIZE_MODE_ON;
    p.transcript_style = TRANSCRIBE_TRANSCRIPT_STYLE_CLEAN;
    int warnings = COUNT(requested);
    if (!api.model_supports(m, TRANSCRIBE_FEATURE_CONTEXT_PROMPT)) {
        p.prompt = "Spoken prose";
        warnings++;
    }
    // An unencodable Parakeet term must be skipped with a warning.
    const char *term = "🦥";
    if (same(api.model_arch_string(m), "parakeet") || !api.model_supports(m, TRANSCRIBE_FEATURE_VOCABULARY)) {
        p.vocabulary = &term;
        p.n_vocabulary = 1;
        warnings++;
    }
    const int before = logs[TRANSCRIBE_LOG_LEVEL_WARN];
    for (size_t i = 0; i < COUNT(requested); ++i) warned[i] = false;
    OK(run(s, pcm, n[0], &p));
    CHECK(logs[TRANSCRIBE_LOG_LEVEL_WARN] >= before + warnings);
    for (size_t i = 0; i < COUNT(requested); ++i) CHECK(warned[i]);
    CHECK(api.batch_n_results(s) == 1 && api.returned_timestamp_kind(s) == TRANSCRIBE_TIMESTAMPS_NONE);
    CHECK(!api.n_words(s) && !api.n_tokens(s));
    rows(s);
    if (same(family, "whisper")) whisper_options(s, pcm, n[0], caps);
    if (same(family, "unified")) {
        stream(s, pcm, n[0], TRANSCRIBE_STREAM_COMMIT_AUTO);
        stream(s, pcm, n[0], TRANSCRIBE_STREAM_COMMIT_STABLE_PREFIX);
        stream(s, pcm, n[0], TRANSCRIBE_STREAM_COMMIT_ON_FINALIZE);
        api.stream_reset(s);
        CHECK(api.stream_get_state(s) == TRANSCRIBE_STREAM_IDLE);
        empty(s);
        OK(stream_begin(s, NULL, NULL));
        OK(stream_feed(s, pcm, 32, NULL));
        api.stream_reset(s);
        empty(s);
    }
    api.session_free(s);
    api.model_free(m);
    if (same(family, "whisper")) {
        load.no_mmap = true;
    } else {
        load.struct_size = END(load, device);
        load.metadata_only = true;
    }
    OK(open(path, &load, NULL, &s));
    CHECK(s && api.get_model(s) && api.model_device(api.get_model(s)) == load.device);
    api.close(s);
    free(pcm);
}

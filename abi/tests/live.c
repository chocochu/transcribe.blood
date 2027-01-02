// Dictate a recording to a real Qwen or TinyASR model.
// live <model> <language, or "" to detect it> <16 kHz mono PCM16 WAV>
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <transcribe/extensions.h>

#define FRAME 320
#define OK(call) do { \
    transcribe_status status_ = transcribe_##call; \
    if (status_) { fprintf(stderr, "%s: %s\n", #call, transcribe_status_string(status_)); exit(1); } \
} while (0)

typedef struct transcribe_session Session;
typedef struct { int calls, limit; } Stop;

static bool stop(void *data) {
    Stop *s = data;
    return ++s->calls > s->limit;
}

static struct transcribe_stream_text view(const Session *s) {
    struct transcribe_stream_text t;
    transcribe_stream_text_init(&t);
    OK(stream_get_text(s, &t));
    assert(!strcmp(t.full_text, transcribe_full_text(s)));
    assert(strlen(t.committed_text) == t.committed_text_bytes && strlen(t.tentative_text) == t.tentative_text_bytes);
    return t;
}

static float *read_wav(const char *path, int *n) {
    FILE *f = fopen(path, "rb");
    assert(f && !fseek(f, 0, SEEK_END));
    long size = ftell(f);
    assert(size > 44 && !fseek(f, 0, SEEK_SET));
    unsigned char *bytes = malloc(size);
    assert(bytes && fread(bytes, 1, size, f) == (size_t)size && !memcmp(bytes, "RIFF", 4));
    fclose(f);
    // Mono PCM16 at 16 kHz, with the format chunk first.
    assert(!memcmp(bytes + 20, "\1\0\1\0\x80\x3e\0", 7) && bytes[34] == 16);
    long at = 12;
    while (at + 8 <= size && memcmp(bytes + at, "data", 4))
        at += 8 + (bytes[at + 4] | bytes[at + 5] << 8 | bytes[at + 6] << 16);
    at += 8;
    assert(at < size);
    *n = (int)((size - at) / 2);
    float *pcm = malloc(*n * sizeof *pcm);
    assert(pcm);
    for (int i = 0; i < *n; ++i) pcm[i] = (short)(bytes[at + 2 * i] | bytes[at + 2 * i + 1] << 8) / 32768.0f;
    free(bytes);
    return pcm;
}

static void begin(Session *s, const char *language, transcribe_stream_commit_policy policy) {
    // Nothing handed to begin has to outlive it.
    char *copy = strdup(language);
    struct transcribe_run_params run;
    transcribe_run_params_init(&run);
    run.language = *copy ? copy : NULL;
    struct transcribe_stream_params params;
    transcribe_stream_params_init(&params);
    params.commit_policy = policy;
    OK(stream_begin(s, &run, &params));
    memset(copy, '?', strlen(copy));
    free(copy);
}

static char *dictate(Session *s, const char *language, const float *pcm, int n, int frame, transcribe_stream_commit_policy policy) {
    begin(s, language, policy);
    char *settled = strdup("");
    int previews = 0, revision = 0;
    for (int pos = 0;;) {
        int count = n - pos < frame ? n - pos : frame;
        char *before = strdup(transcribe_full_text(s));
        struct transcribe_stream_update u;
        transcribe_stream_update_init(&u);
        if (count) OK(stream_feed(s, pcm + pos, count, &u));
        else OK(stream_finalize(s, &u));
        pos += count;
        struct transcribe_stream_text t = view(s);
        assert(u.input_received_ms == pos / 16 && u.audio_committed_ms <= u.input_received_ms);
        assert(u.revision == revision + u.result_changed && u.revision == transcribe_stream_revision(s));
        assert(u.result_changed || (!strcmp(before, t.full_text) && !u.committed_changed && !u.tentative_changed));
        revision = u.revision;
        // Settled text only ever grows.
        assert(!strncmp(t.committed_text, settled, strlen(settled)));
        assert(u.committed_changed == (strlen(settled) != t.committed_text_bytes));
        free(settled);
        free(before);
        settled = strdup(t.committed_text);
        if (!count) {
            assert(u.is_final && !u.buffered_ms && !*t.tentative_text);
            break;
        }
        if (policy == TRANSCRIBE_STREAM_COMMIT_ON_FINALIZE) assert(!*t.committed_text);
        assert(!transcribe_stream_n_committed_segments(s));
        previews += u.result_changed;
    }
    assert(transcribe_stream_get_state(s) == TRANSCRIBE_STREAM_FINISHED && !transcribe_was_truncated(s));
    assert(transcribe_stream_n_committed_segments(s) == transcribe_n_segments(s));
    if (frame == FRAME) assert(previews);
    char *text = strdup(transcribe_full_text(s));
    // Every settled word is there, even if the model revised one.
    assert(!*text == !*settled && strlen(settled) + 16 > strlen(text));
    if (policy == TRANSCRIBE_STREAM_COMMIT_ON_FINALIZE) assert(!strcmp(settled, text));
    printf("%d previews: %s\n", previews, text);
    free(settled);
    return text;
}

int main(int argc, char **argv) {
    assert(argc == 4);
    const char *language = argv[2];
    int n;
    float *pcm = read_wav(argv[3], &n);
    Session *s;
    OK(open(argv[1], NULL, NULL, &s));
    const struct transcribe_model *model = transcribe_get_model(s);
    bool qwen = !strcmp(transcribe_model_arch_string(model), "qwen3_asr");
    struct transcribe_capabilities caps;
    transcribe_capabilities_init(&caps);
    OK(model_get_capabilities(model, &caps));
    assert(caps.supports_streaming);

    struct transcribe_run_params run;
    transcribe_run_params_init(&run);
    run.language = *language ? language : NULL;
    OK(run(s, pcm, n, &run));
    char *file = strdup(transcribe_full_text(s));
    char *detected = strdup(transcribe_detected_language(s));
    // The library never repeats the caller's language as a detected one.
    if (!qwen || *language) assert(!*detected);

    // Options for another model leave the previous result alone.
    struct transcribe_parakeet_buffered_stream_ext ext;
    transcribe_parakeet_buffered_stream_ext_init(&ext);
    struct transcribe_stream_params params;
    transcribe_stream_params_init(&params);
    params.family = &ext.ext;
    assert(!transcribe_model_accepts_ext_kind(model, TRANSCRIBE_EXT_SLOT_STREAM, ext.ext.kind));
    assert(transcribe_stream_begin(s, &run, &params) == TRANSCRIBE_ERR_INVALID_ARG);
    assert(!strcmp(transcribe_full_text(s), file));

    char *frames = dictate(s, language, pcm, n, FRAME, TRANSCRIBE_STREAM_COMMIT_AUTO);
    assert(*frames && transcribe_n_segments(s) == 1 && transcribe_returned_timestamp_kind(s) == TRANSCRIBE_TIMESTAMPS_NONE);
    assert(!strcmp(transcribe_detected_language(s), detected));
    char *whole = dictate(s, language, pcm, n, n, TRANSCRIBE_STREAM_COMMIT_AUTO);
    char *deferred = dictate(s, language, pcm, n, FRAME, TRANSCRIBE_STREAM_COMMIT_ON_FINALIZE);
    assert(*whole && *deferred);
    // Qwen's final is always a reading of the whole recording.
    if (qwen) assert(!strcmp(frames, file) && !strcmp(whole, file) && !strcmp(deferred, file));

    // Letting go without saying anything, or right away, is an empty result.
    begin(s, language, TRANSCRIBE_STREAM_COMMIT_AUTO);
    OK(stream_finalize(s, NULL));
    assert(!*view(s).full_text);
    begin(s, language, TRANSCRIBE_STREAM_COMMIT_AUTO);
    OK(stream_feed(s, pcm, 100, NULL));
    OK(stream_finalize(s, NULL));
    assert(!*view(s).full_text);

    // A muted microphone says nothing.
    float *muted = calloc(n, sizeof *muted);
    assert(muted);
    char *silence = dictate(s, language, muted, n, n, TRANSCRIBE_STREAM_COMMIT_AUTO);
    assert(!*silence);

    if (qwen) {
        // Talking past the context limit keeps the text that fit.
        struct transcribe_session_params small;
        transcribe_session_params_init(&small);
        small.n_ctx = 320 + n / 1280 * 3 / 2;
        Session *tight;
        OK(session_init((struct transcribe_model *)model, &small, &tight));
        begin(tight, language, TRANSCRIBE_STREAM_COMMIT_AUTO);
        for (int i = 0; i < 3; ++i) {
            OK(stream_feed(tight, pcm, n, NULL));
            assert(!strcmp(view(tight).full_text, file) && transcribe_was_truncated(tight) == (i > 0));
        }
        OK(stream_finalize(tight, NULL));
        assert(!strcmp(view(tight).committed_text, file) && transcribe_was_truncated(tight));
        transcribe_session_free(tight);
    }

    // Cancelling keeps what was shown, and the session stays usable.
    begin(s, language, TRANSCRIBE_STREAM_COMMIT_AUTO);
    char *shown = strdup("");
    Stop limit = {.limit = 0};
    transcribe_status status = TRANSCRIBE_OK;
    for (int pos = 0; pos + FRAME <= n && !status; pos += FRAME) {
        if (*shown) transcribe_set_abort_callback(s, stop, &limit);
        status = transcribe_stream_feed(s, pcm + pos, FRAME, NULL);
        free(shown);
        shown = strdup(transcribe_full_text(s));
    }
    assert(*shown && status == TRANSCRIBE_ERR_ABORTED && transcribe_was_aborted(s));
    assert(transcribe_stream_get_state(s) == TRANSCRIBE_STREAM_FAILED && !strcmp(view(s).full_text, shown));
    transcribe_set_abort_callback(s, NULL, NULL);
    transcribe_stream_reset(s);
    assert(!*view(s).full_text && !*view(s).committed_text);
    char *again = dictate(s, language, pcm, n, FRAME, TRANSCRIBE_STREAM_COMMIT_AUTO);
    if (qwen) assert(!strcmp(again, file));

    transcribe_close(s);
    free(pcm); free(file); free(detected); free(frames); free(whole); free(deferred); free(shown); free(again); free(muted); free(silence);
}

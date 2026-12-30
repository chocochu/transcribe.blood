// Compile once with the stock v0.6.0 headers and dylib. No dlopen or symbol shims.
#define _GNU_SOURCE
#include <transcribe.h>
#include <transcribe/parakeet.h>
#include "../../../shared/platform.h"

#include <dlfcn.h>
#include <inttypes.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void check(transcribe_status status) {
    if (status != TRANSCRIBE_OK) {
        fprintf(stderr, "transcribe error %d (%s)\n", status, transcribe_status_string(status));
        exit(1);
    }
}

static void string(const char *s) {
    putchar('"');
    for (const unsigned char *p = (const unsigned char *)s; p && *p; ++p) {
        if (*p < 32 || *p == '"' || *p == '\\') printf("\\u%04x", *p);
        else putchar(*p);
    }
    putchar('"');
}

static void stream(struct transcribe_session *session, const struct transcribe_run_params *run,
                   const float *pcm, int n) {
    struct transcribe_parakeet_buffered_stream_ext ext;
    transcribe_parakeet_buffered_stream_ext_init(&ext);
    ext.left_ms = 5600;
    ext.chunk_ms = ext.right_ms = 160;
    struct transcribe_stream_params params;
    transcribe_stream_params_init(&params);
    params.family = &ext.ext;
    check(transcribe_stream_begin(session, run, &params));
    for (int pos = 0;;) {
        struct transcribe_stream_update u;
        transcribe_stream_update_init(&u);
        int count = n - pos < 320 ? n - pos : 320;
        if (count) check(transcribe_stream_feed(session, pcm + pos, count, &u));
        else check(transcribe_stream_finalize(session, &u));
        struct transcribe_stream_text view;
        transcribe_stream_text_init(&view);
        check(transcribe_stream_get_text(session, &view));
        printf("%s[%d,%d,%d,%" PRId64 ",%" PRId64 ",%" PRId64 ",%d,%d,",
               pos ? "," : "", u.result_changed, u.is_final, u.revision, u.input_received_ms,
               u.audio_committed_ms, u.buffered_ms, u.committed_changed, u.tentative_changed);
        string(view.full_text);
        putchar(',');
        string(view.committed_text);
        putchar(',');
        string(view.tentative_text);
        putchar(']');
        if (!count) break;
        pos += count;
    }
    check(transcribe_stream_last_status(session));
    if (transcribe_stream_get_state(session) != TRANSCRIBE_STREAM_FINISHED) exit(1);
}

static void result(const struct transcribe_session *session) {
    printf("],\"text\":");
    string(transcribe_full_text(session));
    printf(",\"raw\":");
    string(transcribe_raw_text(session));
    printf(",\"language\":");
    string(transcribe_detected_language(session));
    printf(",\"kind\":%d,\"segments\":[", transcribe_returned_timestamp_kind(session));
    for (int i = 0; i < transcribe_n_segments(session); ++i) {
        struct transcribe_segment s;
        transcribe_segment_init(&s);
        check(transcribe_get_segment(session, i, &s));
        printf("%s[%" PRId64 ",%" PRId64 ",%d,%d,%d,%d,%d,", i ? "," : "", s.t0_ms, s.t1_ms,
               s.first_word, s.n_words, s.first_token, s.n_tokens, s.speaker_id);
        string(s.text);
        putchar(']');
    }
    printf("],\"words\":[");
    for (int i = 0; i < transcribe_n_words(session); ++i) {
        struct transcribe_word w;
        transcribe_word_init(&w);
        check(transcribe_get_word(session, i, &w));
        printf("%s[%" PRId64 ",%" PRId64 ",%d,%d,%d,", i ? "," : "", w.t0_ms, w.t1_ms,
               w.seg_index, w.first_token, w.n_tokens);
        string(w.text);
        putchar(']');
    }
    printf("],\"tokens\":[");
    for (int i = 0; i < transcribe_n_tokens(session); ++i) {
        struct transcribe_token t;
        transcribe_token_init(&t);
        check(transcribe_get_token(session, i, &t));
        printf("%s[%d,%" PRId64 ",%" PRId64 ",%d,%d,", i ? "," : "", t.id, t.t0_ms, t.t1_ms,
               t.seg_index, t.word_index);
        string(t.text);
        putchar(']');
    }
    struct transcribe_timings tm;
    transcribe_timings_init(&tm);
    check(transcribe_get_timings(session, &tm));
    printf("],\"timings\":{\"load_ms\":%.9g,\"mel_ms\":%.9g,\"encode_ms\":%.9g,\"decode_ms\":%.9g}}\n",
           tm.load_ms, tm.mel_ms, tm.encode_ms, tm.decode_ms);
}

int main(int argc, char **argv) {
    if (argc != 7) return 2;
    const char *path = argv[1], *language = argv[2], *timestamps = argv[3];
    bool streaming = strcmp(argv[4], "stream") == 0;
    bool cpu = strcmp(argv[5], "cpu") == 0;
    long n = strtol(argv[6], NULL, 10);
    if (n <= 0 || n > INT_MAX) return 2;
    float *pcm = malloc(n * sizeof(float));
    if (!pcm || fread(pcm, sizeof(float), n, stdin) != (size_t)n || getchar() != EOF) return 2;

    Dl_info info;
    if (!dladdr((const void *)transcribe_run, &info)) return 1;
    printf("{\"library\":");
    string(info.dli_fname);
    printf(",\"version\":");
    string(transcribe_version());
    printf(",\"commit\":");
    string(transcribe_version_commit());

    struct transcribe_model_load_params load;
    transcribe_model_load_params_init(&load);
    load.backend = cpu ? TRANSCRIBE_BACKEND_CPU : GPU_BACKEND;
    struct transcribe_model *model = NULL;
    check(load_backends());
    transcribe_status missing = transcribe_model_load_file("missing.gguf", &load, &model);
    if (model || missing != TRANSCRIBE_ERR_FILE_NOT_FOUND) {
        fprintf(stderr, "expected FILE_NOT_FOUND and null model, got %d and %p\n", missing, (void *)model);
        return 1;
    }
    printf(",\"missing\":%d,\"arch\":", missing);
    check(transcribe_model_load_file(path, &load, &model));
    string(transcribe_model_arch_string(model));
    printf(",\"variant\":");
    string(transcribe_model_variant_string(model));
    printf(",\"backend\":");
    string(transcribe_model_backend(model));

    struct transcribe_session_params init;
    transcribe_session_params_init(&init);
    init.n_threads = cpu ? 2 : 0;
    struct transcribe_session *session = NULL;
    check(transcribe_session_init(model, &init, &session));
    struct transcribe_capabilities caps;
    transcribe_capabilities_init(&caps);
    check(transcribe_model_get_capabilities(model, &caps));
    if (!caps.supports_streaming &&
        transcribe_stream_begin(session, NULL, NULL) != TRANSCRIBE_ERR_NOT_IMPLEMENTED) {
        fprintf(stderr, "expected streaming to be unsupported\n");
        return 1;
    }
    struct transcribe_run_params run;
    transcribe_run_params_init(&run);
    run.language = *language ? language : NULL;
    if (!strcmp(timestamps, "none")) run.timestamps = TRANSCRIBE_TIMESTAMPS_NONE;
    else if (!strcmp(timestamps, "segment")) run.timestamps = TRANSCRIBE_TIMESTAMPS_SEGMENT;
    else if (!strcmp(timestamps, "token")) run.timestamps = TRANSCRIBE_TIMESTAMPS_TOKEN;
    else return 2;
    printf(",\"streaming\":%d,\"updates\":[", caps.supports_streaming);
    if (streaming) stream(session, &run, pcm, (int)n);
    else check(transcribe_run(session, pcm, (int)n, &run));
    result(session);
    if (streaming) transcribe_stream_reset(session);
    transcribe_session_free(session);
    transcribe_model_free(model);
    free(pcm);
    return 0;
}

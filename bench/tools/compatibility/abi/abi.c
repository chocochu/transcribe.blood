// Compile as C11. The generated schema comes only from the pinned public headers.
#include <transcribe/extensions.h>
#include "../../../shared/platform.h"
#include <dlfcn.h>
#include <inttypes.h>
#include <limits.h>
#include <math.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(test) do { if (!(test)) { \
    fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #test); exit(1); \
} } while (0)
#define EXPECT(call, code) do { transcribe_status got = api.call; if (got != (code)) { \
    fprintf(stderr, "%s:%d: %s returned %d (%s), expected %s (%d)\n", \
            __FILE__, __LINE__, #call, got, api.status_string(got), #code, (int)(code)); exit(1); \
} } while (0)
#define OK(call) EXPECT(call, TRANSCRIBE_OK)
#define INVALID(call) EXPECT(call, TRANSCRIBE_ERR_INVALID_ARG)
#define SHORT(call) EXPECT(call, TRANSCRIBE_ERR_BAD_STRUCT_SIZE)
#define INIT(type, v) struct transcribe_##type v; api.type##_init(&v)
#define DIRTY(v) do { memset(&(v), 0xa5, sizeof(v)); (v).struct_size = sizeof(v); } while (0)
#define END(v, f) (offsetof(__typeof__(v), f) + sizeof((v).f))
#define COUNT(a) (sizeof(a) / sizeof((a)[0]))
#define POISON ((void *)&poison)
static int poison;

static bool same(const char *s, const char *t) {
    return s && t && !strcmp(s, t);
}

// Compare the named fields, excluding indeterminate struct padding.
static void field(const char *name, size_t offset, const void *p, size_t size) {
    printf("%s @%zu ", name, offset);
    for (size_t i = 0; i < size; ++i) printf("%02x", ((const unsigned char *)p)[i]);
    putchar('\n');
}

#define DECLARE(n) __typeof__(&transcribe_##n) n;
#define TYPE(v, t) _Static_assert(__builtin_types_compatible_p(__typeof__(v), t), #v " type")
#define LAYOUT(t) printf(#t " %zu/%zu\n", sizeof(t), _Alignof(t))
#define VALUE(c) printf(#c " %.17g\n", (double)(c))
#define NATIVE(id, t) CHECK(api.abi_struct_size(id) == sizeof(t) && api.abi_struct_align(id) == _Alignof(t))
#define DEFAULTS(n, tag) \
    struct { uint64_t before; struct transcribe_##n value; uint64_t after; } box; \
    memset(&box, 0xa5, sizeof(box)); \
    api.n##_init(&box.value); \
    CHECK(box.before == UINT64_C(0xa5a5a5a5a5a5a5a5) && box.after == box.before); \
    CHECK(box.value.tag == sizeof(box.value)); \
    struct transcribe_##n obj = box.value
#define FIELD(n, f) field(#n "." #f, offsetof(struct n, f), &obj.f, sizeof(obj.f))
#include "schema.h"

typedef struct transcribe_model Model;
typedef struct transcribe_session Session;
static atomic_int logs[TRANSCRIBE_LOG_LEVEL_CONT + 1];
static const char *const requested[] = {"pnc=OFF", "itn=ON", "diarize=ON", "transcript_style=CLEAN"};
static atomic_bool warned[COUNT(requested)];

static void logger(transcribe_log_level level, const char *msg, void *data) {
    CHECK(data == logs && msg && (unsigned)level < COUNT(logs));
    atomic_fetch_add(&logs[level], 1);
    if (level == TRANSCRIBE_LOG_LEVEL_WARN) {
        for (size_t i = 0; i < COUNT(requested); ++i)
            if (strstr(msg, requested[i])) warned[i] = true;
    }
}

static void devices(bool restricted) {
    INIT(backend_init_params, p);
    p.struct_size = 0;
    SHORT(init_backends_ex(&p));
    if (restricted) {
        transcribe_status st = api.init_backends_ex(NULL);
        CHECK(api.allowed_backends() == TRANSCRIBE_BACKEND_MASK_CPU);
        CHECK(!api.backend_available(GPU_BACKEND));
        CHECK(st == (api.device_count() ? TRANSCRIBE_OK : TRANSCRIBE_ERR_BACKEND));
        return;
    }
    INVALID(init_backends(NULL));
    INVALID(init_backends(""));
    EXPECT(init_backends("missing"), TRANSCRIBE_ERR_FILE_NOT_FOUND);
    OK(init_backends_default());
    OK(init_backends_ex(NULL));
    CHECK(api.allowed_backends() == TRANSCRIBE_BACKEND_MASK_ALL);
    OK(init_backends("."));
    int count = api.device_count();
    OK(init_backends("."));
    CHECK(count > 0 && count == api.device_count() && !api.device_get(-1) && !api.device_get(count));
    CHECK(api.backend_available(TRANSCRIBE_BACKEND_AUTO) && !api.backend_available(999));
    INIT(device_info, d);
    INVALID(device_get_info(NULL, &d));
    INVALID(device_get_info(POISON, &d));
    INVALID(device_get_info(api.device_get(0), NULL));
    bool cpu = false, gpu = false;
    for (int i = 0; i < count; ++i) {
        transcribe_device_t h = api.device_get(i);
        CHECK(h && h == api.device_get(i));
        d.struct_size = END(d, kind) - 1;
        SHORT(device_get_info(h, &d));
        d.struct_size++;
        d.memory_total = UINT64_MAX;
        OK(device_get_info(h, &d));
        CHECK(d.kind && *d.kind && d.memory_total == UINT64_MAX);
        api.device_info_init(&d);
        OK(device_get_info(h, &d));
        CHECK(d.name && *d.name && d.description && d.kind && *d.kind);
        cpu |= same(d.kind, "cpu");
        gpu |= same(d.kind, GPU_KIND);
    }
    CHECK(cpu == api.backend_available(TRANSCRIBE_BACKEND_CPU));
    CHECK(cpu == api.backend_available(TRANSCRIBE_BACKEND_CPU_ACCEL));
    CHECK(gpu == api.backend_available(GPU_BACKEND));
    CHECK(!api.backend_available(TRANSCRIBE_BACKEND_VULKAN));
    CHECK(!api.backend_available(OTHER_BACKEND) && !api.backend_available(TRANSCRIBE_BACKEND_ROCM));
    api.backend_init_params_init(&p);
    p.allowed_backends = TRANSCRIBE_BACKEND_MASK_CPU;
    EXPECT(init_backends_ex(&p), TRANSCRIBE_ERR_BACKEND);
    CHECK(api.allowed_backends() == TRANSCRIBE_BACKEND_MASK_ALL);
}

static void reject_load(const char *path, struct transcribe_model_load_params *p, transcribe_status expected) {
    Model *m = POISON;
    EXPECT(model_load_file(path, p, &m), expected);
    CHECK(!m);
    Session *s = POISON;
    EXPECT(open(path, p, NULL, &s), expected);
    CHECK(!s);
}

static void roles(Model *m) {
    transcribe_status code = m ? TRANSCRIBE_ERR_UNSUPPORTED_ROLE : TRANSCRIBE_ERR_INVALID_ARG;
    INIT(timings, t);
#define ROLE(n) do { \
    INIT(n##_info, info); \
    EXPECT(n##_get_info(m, &info), code); \
    struct transcribe_##n##_session *s = POISON; \
    EXPECT(n##_session_init(m, NULL, &s), code); \
    CHECK(!s); \
    api.n##_session_free(NULL); \
    api.n##_set_abort_callback(NULL, NULL, NULL); \
    INIT(n##_result, r); \
    INVALID(n##_get_result(NULL, &r)); \
    INVALID(n##_get_timings(NULL, &t)); \
    INVALID(n##_run(NULL, NULL, 0, NULL)); \
} while (0)
    ROLE(langid);
    ROLE(diarize);
    ROLE(turn);
    ROLE(vad);
#undef ROLE
#define STREAM(n) do { \
    INVALID(n##_stream_feed(NULL, NULL, 0)); \
    INVALID(n##_stream_flush(NULL)); \
    api.n##_stream_reset(NULL); \
} while (0)
    STREAM(turn);
    STREAM(vad);
    STREAM(diarize);
#undef STREAM
    INVALID(turn_stream_feed_batch(NULL, NULL, NULL, 0));
    INVALID(diarize_stream_begin(NULL, NULL));
    CHECK(!api.turn_probs(NULL) && !api.turn_speech_probs(NULL) && !api.vad_probs(NULL));
    CHECK(!api.langid_label_code(m, 0) && !api.langid_label_name(m, 0) && api.langid_label_index(m, "en") == -1);
    struct transcribe_langid_candidate c;
    struct transcribe_vad_segment v;
    struct transcribe_speaker_segment d;
    DIRTY(c);
    DIRTY(v);
    DIRTY(d);
    OK(langid_get_candidate(NULL, 0, &c));
    OK(vad_get_segment(NULL, 0, &v));
    OK(diarize_get_segment(NULL, 0, &d));
    CHECK(!c.code && !c.name && !v.end_sample && !d.speaker_id && !api.diarize_n_segments(NULL));
}

static void missing_rows(Session *s) {
    int n = api.batch_n_results(s);
    INIT(timings, tm);
    // v0.6.0 exposes slot zero's session timings even before the first result.
    INVALID(batch_get_timings(s, n ? n : 1, &tm));
    INVALID(batch_status(s, -1));
    INVALID(batch_status(s, n));
    CHECK(same(api.batch_full_text(s, n), "") && same(api.batch_raw_text(s, -1), ""));
    CHECK(same(api.batch_detected_language(s, n), "") && api.batch_returned_timestamp_kind(s, n) == 0);
#define ROW(name, absent) do { \
    struct transcribe_##name row; \
    DIRTY(row); \
    OK(get_##name(s, api.n_##name##s(s), &row)); \
    CHECK(absent); \
    CHECK(!api.batch_n_##name##s(s, n)); \
    DIRTY(row); \
    OK(batch_get_##name(s, n, 0, &row)); \
    CHECK(absent); \
    INVALID(get_##name(s, 0, NULL)); \
    INVALID(batch_get_##name(s, 0, 0, NULL)); \
    row.struct_size = 0; \
    SHORT(get_##name(s, 0, &row)); \
    SHORT(batch_get_##name(s, 0, 0, &row)); \
} while (0)
    ROW(segment, !row.text && !row.t0_ms && !row.speaker_id);
    ROW(word, !row.text && !row.n_tokens);
    ROW(token, !row.text && !row.id && row.p == 0);
    ROW(speaker_segment, !row.speaker_id && row.p == 0);
#undef ROW
    struct transcribe_whisper_chunk_trace trace;
    DIRTY(trace);
    OK(get_whisper_chunk_trace(s, api.get_whisper_chunk_count(s), &trace));
    CHECK(!trace.t1_ms && !trace.n_fallbacks);
    trace.struct_size = 0;
    SHORT(get_whisper_chunk_trace(s, 0, &trace));
}

static void empty(Session *s) {
    CHECK(!api.was_aborted(s) && !api.was_truncated(s) && !api.batch_n_results(s));
    CHECK(same(api.full_text(s), "") && same(api.raw_text(s), "") && same(api.detected_language(s), ""));
    CHECK(!api.n_segments(s) && !api.n_words(s) && !api.n_tokens(s) && !api.n_speaker_segments(s));
    CHECK(api.returned_timestamp_kind(s) == TRANSCRIBE_TIMESTAMPS_NONE && !api.get_whisper_chunk_count(s));
    CHECK(!api.stream_revision(s) && api.stream_last_status(s) == TRANSCRIBE_OK);
    CHECK(!api.stream_n_committed_segments(s) && !api.stream_n_committed_words(s) && !api.stream_n_committed_tokens(s));
    INIT(stream_text, text);
    INVALID(stream_get_text(s, NULL));
    text.struct_size = 0;
    SHORT(stream_get_text(s, &text));
    api.stream_text_init(&text);
    OK(stream_get_text(s, &text));
    CHECK(same(text.full_text, "") && same(text.committed_text, "") && same(text.tentative_text, ""));
    CHECK(!text.full_text_bytes && !text.committed_text_bytes && !text.tentative_text_bytes);
    missing_rows(s);
}

static void basic(const char *pinned_revision) {
    check_schema();
    CHECK(same(api.version(), "0.6.0") && same(api.version(), TRANSCRIBE_VERSION));
    const char *commit = api.version_commit();
    CHECK(commit && (same(commit, "unknown") || (strlen(commit) >= 4 && strlen(commit) <= 40 &&
          strspn(commit, "0123456789abcdef") == strlen(commit))));
    if (pinned_revision) CHECK(strlen(commit) >= 7 && !strncmp(pinned_revision, commit, strlen(commit)));
    CHECK(!api.abi_struct_size(999) && !api.abi_struct_align(999));
    for (int i = 0; i <= TRANSCRIBE_ERR_INPUT_TOO_SHORT; ++i) {
        const char *msg = api.status_string(i);
        CHECK(msg && *msg && !same(msg, "unknown status"));
        printf("status %d %s\n", i, msg);
    }
    CHECK(same(api.status_string(-1), "unknown status") && same(api.status_string(INT_MAX), "unknown status"));
    struct transcribe_ext e = {sizeof(e), 123};
    OK(ext_check(NULL, 123, 99));
    OK(ext_check(&e, 123, sizeof(e)));
    INVALID(ext_check(&e, 124, 99));
    SHORT(ext_check(&e, 123, UINT64_C(1) << 32));
    e.size--;
    SHORT(ext_check(&e, 124, 0));

    devices(false);
    roles(NULL);
    CHECK(!api.model_device(NULL) && !api.model_roles(NULL) && !api.get_model(NULL));
    CHECK(same(api.model_arch_string(NULL), "") && same(api.model_variant_string(NULL), ""));
    CHECK(same(api.model_backend(NULL), "") && same(api.model_meta_val_str(NULL, "general.name"), ""));
    CHECK(api.tokenize(NULL, "text", NULL, 0) == INT_MIN && !api.model_supports(NULL, 0));
    for (size_t i = 0; i < COUNT(kinds); ++i) CHECK(!api.model_accepts_ext_kind(NULL, 0, kinds[i]));
    reject_load(NULL, NULL, TRANSCRIBE_ERR_INVALID_ARG);
    reject_load("missing", NULL, TRANSCRIBE_ERR_FILE_NOT_FOUND);
    reject_load("broken.gguf", NULL, TRANSCRIBE_ERR_GGUF);
    reject_load("unknown.gguf", NULL, TRANSCRIBE_ERR_UNSUPPORTED_ARCH);
    INIT(model_load_params, p);
    p.struct_size = END(p, device) - 1;
    reject_load("missing", &p, TRANSCRIBE_ERR_BAD_STRUCT_SIZE);
    p.struct_size++;
    reject_load("missing", &p, TRANSCRIBE_ERR_FILE_NOT_FOUND);
    p.backend = 99;
    reject_load("missing", &p, TRANSCRIBE_ERR_INVALID_ARG);
    Session *s = POISON;
    INVALID(session_init(NULL, NULL, &s));
    CHECK(!s);
    INIT(session_limits, lim);
    INIT(capabilities, caps);
    INIT(timings, tm);
    INVALID(session_get_limits(NULL, &lim));
    INVALID(model_get_capabilities(NULL, &caps));
    INVALID(get_timings(NULL, &tm));
    INVALID(run(NULL, NULL, 0, NULL));
    INVALID(run_batch(NULL, NULL, NULL, 0, NULL));
    INVALID(stream_begin(NULL, NULL, NULL));
    INVALID(stream_feed(NULL, NULL, 0, NULL));
    INVALID(stream_finalize(NULL, NULL));
    CHECK(api.stream_get_state(NULL) == TRANSCRIBE_STREAM_IDLE);
    api.stream_reset(NULL);
    api.set_abort_callback(NULL, NULL, NULL);
    api.print_timings(NULL);
    api.reset_timings(NULL);
    empty(NULL);
    api.close(NULL);
    api.session_free(NULL);
    api.model_free(NULL);
}

#include "models.h"

static void vad_tests(const char *path, const char *backend) {
    printf("backend %s\n", backend);
    INIT(model_load_params, load);
    load.metadata_only = same(backend, "metadata");
    load.backend = TRANSCRIBE_BACKEND_CPU;
    Model *m = NULL;
    OK(model_load_file(path, &load, &m));
    CHECK(m && api.model_roles(m) == TRANSCRIBE_ROLE_VAD);
    CHECK(same(api.model_arch_string(m), "silero_vad"));
    CHECK(api.model_supports(m, TRANSCRIBE_FEATURE_CANCELLATION));
    CHECK(!api.model_supports(m, TRANSCRIBE_FEATURE_VOCABULARY));
    INIT(capabilities, c);
    EXPECT(model_get_capabilities(m, &c), TRANSCRIBE_ERR_UNSUPPORTED_ROLE);
    INIT(vad_info, info);
    info.struct_size--;
    SHORT(vad_get_info(m, &info));
    info.struct_size++;
    OK(vad_get_info(m, &info));
    CHECK(info.sample_rate == 16000 && info.frame_samples == 512);
    struct transcribe_vad_session *s = POISON;
    if (load.metadata_only) {
        CHECK(!api.model_device(m) && same(api.model_backend(m), ""));
        INVALID(vad_session_init(m, NULL, &s));
        CHECK(!s);
        api.model_free(m);
        return;
    }
    INIT(device_info, d);
    OK(device_get_info(api.model_device(m), &d));
    CHECK(same(d.kind, "cpu") && api.backend_available(TRANSCRIBE_BACKEND_CPU));
    // This probe runs with TRANSCRIBE_BACKENDS=cpu. An explicit GPU
    // request must fail instead of silently returning a CPU detector.
    load.backend = GPU_BACKEND;
    reject_load(path, &load, TRANSCRIBE_ERR_BACKEND);
    load.backend = TRANSCRIBE_BACKEND_AUTO;
    load.device = api.model_device(m);
    Model *pinned = NULL;
    OK(model_load_file(path, &load, &pinned));
    CHECK(api.model_device(pinned) == load.device);
    api.model_free(pinned);
    Session *asr = POISON;
    EXPECT(session_init(m, NULL, &asr), TRANSCRIBE_ERR_UNSUPPORTED_ROLE);
    CHECK(!asr && api.tokenize(m, "word", NULL, 0) == INT_MIN);
    INIT(vad_session_params, sp);
    sp.n_threads = -1;
    INVALID(vad_session_init(m, &sp, &s));
    CHECK(!s);
    OK(vad_session_init(m, NULL, &s));
    INIT(vad_result, r);
    OK(vad_get_result(s, &r));
    CHECK(!r.n_probs && !r.n_segments && !api.vad_probs(s));
    const float pcm[4097] = {0};
    OK(vad_run(s, pcm, COUNT(pcm), NULL));
    OK(vad_get_result(s, &r));
    CHECK(!r.n_segments && !r.first_frame && r.n_probs == 9 && api.vad_probs(s));
    float scores[9];
    memcpy(scores, api.vad_probs(s), sizeof scores);
    INIT(vad_params, p);
    p.threshold = 0;
    p.neg_threshold = 0;
    OK(vad_run(s, pcm, COUNT(pcm), &p));
    OK(vad_get_result(s, &r));
    CHECK(r.n_segments == 1 && r.n_probs == 9);
    INIT(vad_segment, seg);
    OK(vad_get_segment(s, 0, &seg));
    CHECK(!seg.start_sample && seg.end_sample == COUNT(pcm));
    OK(vad_get_segment(s, 1, &seg));
    CHECK(!seg.start_sample && !seg.end_sample);

    OK(vad_stream_feed(s, NULL, 0));
    OK(vad_stream_feed(s, pcm, 513));
    const float *prev = api.vad_probs(s);
    CHECK(prev && *prev == scores[0]);
    p.neg_threshold = 1;
    INVALID(vad_run(s, pcm, 512, &p));
    INVALID(vad_run(s, pcm, 0, NULL));
    INVALID(vad_stream_feed(s, (float[]){NAN}, 1));
    INVALID(vad_stream_feed(s, NULL, 1));
    OK(vad_get_result(s, &r));
    CHECK(r.n_probs == 1 && !r.first_frame && prev == api.vad_probs(s) && *prev == scores[0]);
    OK(vad_stream_feed(s, pcm + 513, COUNT(pcm) - 513));
    OK(vad_get_result(s, &r));
    CHECK(r.n_probs == 7 && !r.n_segments && r.first_frame == 1);
    CHECK(!memcmp(api.vad_probs(s), scores + 1, 7 * sizeof(float)));
    OK(vad_stream_flush(s));
    api.vad_stream_reset(s);
    OK(vad_get_result(s, &r));
    CHECK(r.first_frame == 8 && r.n_probs == 1 && *api.vad_probs(s) == scores[8]);
    struct Stop stop = {.thread = pthread_self(), .stop = true};
    api.vad_set_abort_callback(s, cancel, &stop);
    EXPECT(vad_stream_feed(s, pcm, COUNT(pcm)), TRANSCRIBE_ERR_ABORTED);
    OK(vad_get_result(s, &r));
    CHECK(stop.calls && !r.n_probs && !r.first_frame && !r.n_segments && !api.vad_probs(s));
    api.vad_set_abort_callback(s, NULL, NULL);
    OK(vad_stream_feed(s, pcm, 512));
    OK(vad_get_result(s, &r));
    CHECK(r.n_probs == 1 && !r.first_frame && *api.vad_probs(s) == scores[0]);
    api.vad_session_free(s);
    api.model_free(m);
}

int main(int argc, char **argv) {
    CHECK(argc >= 3);
    void *lib = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL | RTLD_FIRST);
    if (!lib) { fprintf(stderr, "%s\n", dlerror()); return 1; }
#define BIND(n) api.n = (__typeof__(api.n))dlsym(lib, "transcribe_" #n); CHECK(api.n);
    SYMBOLS(BIND)
    api.log_set(logger, logs);
#ifdef __linux__
    if (!same(argv[2], "abi") && !same(argv[2], "mask")) OK(init_backends_default());
#endif
    if (same(argv[2], "abi")) basic(argv[3]);
    else if (same(argv[2], "mask")) devices(true);
    else if (same(argv[2], "vad")) { CHECK(argc == 5); vad_tests(argv[3], argv[4]); }
    else { CHECK(argc == 5); model_tests(argv[2], argv[3], argv[4]); }
    return 0;
}

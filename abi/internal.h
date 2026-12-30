#pragma once

#include <transcribe/extensions.h>
#include "runtime.h"

#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#if TRANSCRIBE_VERSION_NUMBER != 600
#error "The native ABI requires the transcribe.cpp v0.6.0 headers"
#endif

typedef transcribe_status Status;
typedef struct transcribe_model Model;
typedef struct transcribe_session Session;
typedef struct transcribe_run_params Run;
typedef struct transcribe_timings Timings;

// v0.6 accepts older prefixes and newer tails. Never write a full-size
// struct into caller storage except in its explicit initializer.
#define END_OF(type, field) (offsetof(type, field) + sizeof(((type *)0)->field))
#define HAS(ptr, field) ((ptr)->struct_size >= END_OF(__typeof__(*(ptr)), field))
#define CHECK(ptr, field) do { \
    if (!(ptr)) return TRANSCRIBE_ERR_INVALID_ARG; \
    if (!HAS(ptr, field)) return TRANSCRIBE_ERR_BAD_STRUCT_SIZE; \
} while (0)

static inline void copy_prefix(void *dst, const void *src, uint64_t size, size_t known) {
    memcpy(dst, src, size < known ? (size_t)size : known);
}

#define WRITE(out, value) do { \
    (value).struct_size = (out)->struct_size; \
    copy_prefix((out), &(value), (out)->struct_size, sizeof(value)); \
} while (0)

static inline uint64_t now_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC_RAW, &t);
    return (uint64_t)t.tv_sec * 1000000000 + (uint64_t)t.tv_nsec;
}
static inline float elapsed_ms(uint64_t began) { return (float)(now_ns() - began) / 1.0e6f; }

void emit(transcribe_log_level level, const char *message);
Status checked_call(int status);
char *copy_text(const uint8_t *bytes, size_t size);

struct Metadata {
    char *key, *value;
};

enum Family { PARAKEET, QWEN, WHISPER, SILERO, TINYASR, COHERE };

// Each build supports one kind of GPU.
#ifdef __APPLE__
#define GPU_BACKEND TRANSCRIBE_BACKEND_METAL
#define GPU_MASK TRANSCRIBE_BACKEND_MASK_METAL
#define GPU_NAME "MTL0"
#define GPU_KIND "metal"
#else
#define GPU_BACKEND TRANSCRIBE_BACKEND_CUDA
#define GPU_MASK TRANSCRIBE_BACKEND_MASK_CUDA
#define GPU_NAME "CUDA0"
#define GPU_KIND "cuda"
#endif

bool find_gpu(char *description, size_t size);
void describe_gpu(struct transcribe_device_info *info);
transcribe_device_t cpu_device(void);

struct transcribe_model {
    pthread_mutex_t lease;
    enum Family family;
    uint64_t tokenizer;  // Only metadata-only loads need a separate BPE handle.
    uint64_t handle;  // Zero for a metadata-only load.
    struct transcribe_capabilities caps;
    struct Metadata *metadata;
    size_t n_metadata;
    char **languages;
    bool oom;
    int32_t context;
    int64_t kv_elements;
    int32_t ms_per_token;
    bool long_form;  // Parakeet splits long audio at pauses.
    float load_ms;
};

typedef struct {
    int count;
    struct transcribe_whisper_chunk_trace *rows;
} Chunks;

// A session owns all row and text storage. Scalar accessors and batch
// accessors share the same array, including the one-utterance case.
typedef struct {
    Status status;
    char *text, *raw, *language;
    transcribe_timestamp_kind kind;
    int n_segments, n_words, n_tokens;
    struct transcribe_segment *segments;
    struct transcribe_word *words;
    struct transcribe_token *tokens;
    Timings timings;
    Chunks chunks;
} Result;

typedef struct {
    uint64_t handle;
    enum transcribe_stream_state state;
    Status last_status;
    transcribe_stream_commit_policy policy;
    int32_t revision;
    int64_t received, committed;
    size_t committed_bytes;
    char *prefix; // Only allocated when a partial prefix needs its own terminator.
    int32_t chunk, right;
    bool keep_tags;
    int n_tokens;
} Stream;

struct transcribe_session {
    Model *model;
    bool owns_model;
    transcribe_kv_type kv_type;
    int32_t n_ctx;  // As requested. v0.6 applies it to Cohere without reporting a limit.
    struct transcribe_session_limits limits;
    transcribe_abort_callback abort;
    void *userdata;
    bool aborted, truncated;
    Result *results;
    int count;
    bool batch;
    Timings timings;
    Stream stream;
    Chunks chunks; // Most recent successful Whisper trace survives a cancelled run.
};

bool acquire_model(const Model *m);
void release_model(const Model *m);
void drop_handle(uint64_t handle, void (*destroy)(uint64_t));
Session *activate_callback(Session *session);
void free_result(Result *result);
void clear_session(Session *session);
void end_stream(Stream *stream);
Status validate_run(Session *s, const Run *params, Run *out);
Status validate_stream_vocabulary(const Session *s, const Run *params);
Status finish_result(Result *r, const Model *model, transcribe_timestamp_kind requested, int samples);
void asr_set_abort_callback(transcribe_abort_callback cb, void *userdata);
bool finite_pcm(const float *pcm, int n);

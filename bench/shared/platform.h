// What differs between the Metal and CUDA builds the C clients test.
#pragma once
#ifdef __APPLE__
#define GPU_BACKEND TRANSCRIBE_BACKEND_METAL
#define OTHER_BACKEND TRANSCRIBE_BACKEND_CUDA
#define GPU_KIND "metal"
#define load_backends() TRANSCRIBE_OK
#else
#include <stdint.h>
#include <time.h>
#define GPU_BACKEND TRANSCRIBE_BACKEND_CUDA
#define OTHER_BACKEND TRANSCRIBE_BACKEND_METAL
#define GPU_KIND "cuda"
#define CLOCK_UPTIME_RAW CLOCK_MONOTONIC_RAW
#define RTLD_FIRST 0
// transcribe.cpp's Linux packages keep each backend in its own file.
#define load_backends() transcribe_init_backends_default()
static inline uint64_t clock_gettime_nsec_np(clockid_t clock) {
    struct timespec t;
    clock_gettime(clock, &t);
    return (uint64_t)t.tv_sec * 1000000000 + (uint64_t)t.tv_nsec;
}
#endif

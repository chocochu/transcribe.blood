// CUDA implementation of the asr_* interface in compute.blood.
// The driver is loaded at run time, so building needs no NVIDIA headers and
// a machine without a driver gets an error message instead of a link failure.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

// cuda/build.sh compiles kernels.cu ahead of time. A build without it still
// links and reports the missing kernels when a model is opened.
#if __has_include("kernels.fatbin")
__asm__(".section .rodata\n.balign 64\n.type asr_kernels, @object\nasr_kernels:\n.incbin \"kernels.fatbin\"\n"
        ".size asr_kernels, . - asr_kernels\n.previous\n");
extern const char asr_kernels[] __attribute__((visibility("hidden")));
#define KERNELS asr_kernels
#else
#define KERNELS NULL
#endif

// The subset of cuda.h used here. Names carry the ABI version suffix.
typedef int CUresult, CUdevice;
typedef uint64_t CUdeviceptr;
typedef struct CUctx_st *CUcontext;
typedef struct CUmod_st *CUmodule;
typedef struct CUfunc_st *CUfunction;
typedef struct CUstream_st *CUstream;
typedef struct CUevent_st *CUevent;
enum { CUDA_ERROR_OUT_OF_MEMORY = 2 };
enum { COMPUTE_CAPABILITY_MAJOR = 75, COMPUTE_CAPABILITY_MINOR = 76 }; // CUdevice_attribute

#define DRIVER(X) \
    X(cuInit, (unsigned)) \
    X(cuDeviceGetCount, (int *)) \
    X(cuDeviceGet, (CUdevice *, int)) \
    X(cuDeviceGetName, (char *, int, CUdevice)) \
    X(cuDeviceGetAttribute, (int *, int, CUdevice)) \
    X(cuDevicePrimaryCtxRetain, (CUcontext *, CUdevice)) \
    X(cuDevicePrimaryCtxRelease_v2, (CUdevice)) \
    X(cuCtxPushCurrent_v2, (CUcontext)) \
    X(cuCtxPopCurrent_v2, (CUcontext *)) \
    X(cuModuleLoadData, (CUmodule *, const void *)) \
    X(cuModuleUnload, (CUmodule)) \
    X(cuModuleGetFunction, (CUfunction *, CUmodule, const char *)) \
    X(cuMemGetInfo_v2, (size_t *, size_t *)) \
    X(cuMemAlloc_v2, (CUdeviceptr *, size_t)) \
    X(cuMemFree_v2, (CUdeviceptr)) \
    X(cuMemHostAlloc, (void **, size_t, unsigned)) \
    X(cuMemFreeHost, (void *)) \
    X(cuMemcpyHtoD_v2, (CUdeviceptr, const void *, size_t)) \
    X(cuMemcpyDtoH_v2, (void *, CUdeviceptr, size_t)) \
    X(cuStreamCreate, (CUstream *, unsigned)) \
    X(cuStreamDestroy_v2, (CUstream)) \
    X(cuStreamSynchronize, (CUstream)) \
    X(cuEventCreate, (CUevent *, unsigned)) \
    X(cuEventDestroy_v2, (CUevent)) \
    X(cuEventRecord, (CUevent, CUstream)) \
    X(cuEventSynchronize, (CUevent)) \
    X(cuEventElapsedTime, (float *, CUevent, CUevent)) \
    X(cuLaunchKernel, (CUfunction, unsigned, unsigned, unsigned, unsigned, unsigned, unsigned, \
                       unsigned, CUstream, void **, void **)) \
    X(cuGetErrorName, (CUresult, const char **))

#define X(name, args) static CUresult (*name) args;
DRIVER(X)
#undef X

typedef enum { ASR_BACKEND, ASR_OOM, ASR_CANCELLED } ASRError;
static _Thread_local char message[2048];
static _Thread_local ASRError last_kind;

__attribute__((format(printf, 2, 3)))
static int32_t failed(ASRError kind, const char *format, ...) {
    va_list args;
    va_start(args, format);
    last_kind = kind;
    vsnprintf(message, sizeof message, format, args);
    va_end(args);
    return -1;
}
#define fail(...) failed(ASR_BACKEND, __VA_ARGS__)

static int32_t check(CUresult r, const char *what) {
    if (!r) return 0;
    if (r == CUDA_ERROR_OUT_OF_MEMORY)
        return failed(ASR_OOM, "%s: the NVIDIA GPU is out of memory", what);
    const char *name = NULL;
    cuGetErrorName(r, &name);
    return fail("%s: %s", what, name ? name : "unknown CUDA error");
}

uint64_t asr_last_error(uint8_t *dst, size_t cap, uint32_t *kind) {
    *kind = last_kind;
    size_t n = strlen(message);
    if (n > cap) n = cap;
    if (n) memcpy(dst, message, n);
    return n;
}

// The records in compute.blood.
typedef struct { uint64_t raw, off; } View;
typedef struct { uint64_t start_ns, end_ns; } Span;
typedef struct {
    uint64_t name_len, memory_total, memory_free;
    bool unified_memory;
} ASRDeviceInfo;

// Every handle starts with this header. Batches retain what they use, so a
// buffer can be freed as soon as its last use has been recorded.
typedef enum { GPU, BUFFER, BATCH } Kind;
typedef struct { Kind kind; _Atomic uint32_t refs; } Object;

typedef struct {
    CUdeviceptr ptr;
    size_t size;
} Storage;

typedef struct Function Function;
struct Function { char name[32]; CUfunction fn; Function *next; };

typedef struct {
    Object object;
    CUdevice device;
    CUcontext context;
    CUmodule module;
    CUstream stream;
    pthread_mutex_t lock;
    Function *functions;
    Storage scratch;
    uint64_t finished_ns; // When the last batch waited for ended.
    // Inputs of batched products. Batches use it one at a time.
    pthread_mutex_t submit;
    Storage packed;
    bool log_times;
} Gpu;

typedef struct {
    Object object;
    Gpu *gpu;
    Storage storage;
    size_t length; // The visible size. Reused scratch storage can be larger.
    bool read_only, scratch;
} Buffer;

enum { MAX_VIEWS = 8, MAX_WORDS = 16 };

typedef struct {
    CUfunction fn;
    CUdeviceptr views[MAX_VIEWS];
    uint32_t args[MAX_WORDS]; // Integers or the bits of floats.
    uint32_t count, words, groups[3], threads[3];
    int32_t packed; // The view that is the GPU's packing area, or -1.
} Launch;

// Launches wait here until commit. Abandoned batches never reach the GPU.
typedef struct {
    Object object;
    Gpu *gpu;
    Launch *launches;
    Buffer **buffers;
    size_t count, capacity, held, held_capacity;
    // The packing area this batch needs, and the input it holds now.
    size_t packed_size;
    View packed;
    uint32_t packed_k, packed_rows;
    CUevent start, end;
    uint64_t submitted_ns;
    bool committed;
} Batch;

static void *make(Kind kind, size_t size) {
    Object *o = calloc(1, size);
    if (!o) { failed(ASR_OOM, "out of memory"); return NULL; }
    o->kind = kind;
    o->refs = 1;
    return o;
}

static void *retain(void *object) {
    ((Object *)object)->refs++;
    return object;
}

static void release(void *object);

// An app using the C library may have its own CUDA context on this thread.
// Every successful enter needs a leave, which brings that context back.
static CUresult enter(const Gpu *g) { return cuCtxPushCurrent_v2(g->context); }
static void leave(void) {
    CUcontext ours;
    cuCtxPopCurrent_v2(&ours);
}

// Call these four between enter and leave.
static void drop(Storage *s) {
    if (s->ptr) cuMemFree_v2(s->ptr);
    *s = (Storage){0};
}

static void drop_scratch(Gpu *g) {
    pthread_mutex_lock(&g->lock);
    Storage spare = g->scratch;
    g->scratch = (Storage){0};
    pthread_mutex_unlock(&g->lock);
    drop(&spare);
}

// The caller holds `submit`. Batches still running may use this area.
static CUresult drop_packed(Gpu *g) {
    CUresult r = cuStreamSynchronize(g->stream);
    if (!r) drop(&g->packed);
    return r;
}

// Kernels load weights in whole 16-byte vectors, so the last one must fit.
static CUresult reserve(Storage *s, size_t bytes) {
    bytes = (bytes + 15) & ~(size_t)15;
    CUresult r = cuMemAlloc_v2(&s->ptr, bytes);
    *s = r ? (Storage){0} : (Storage){s->ptr, bytes};
    return r;
}

static void destroy_gpu(Gpu *g) {
    if (g->context) {
        if (!enter(g)) {
            if (g->stream) cuStreamDestroy_v2(g->stream);
            drop(&g->scratch);
            drop(&g->packed);
            if (g->module) cuModuleUnload(g->module);
            leave();
        }
        cuDevicePrimaryCtxRelease_v2(g->device);
    }
    for (Function *f = g->functions, *next; f; f = next) { next = f->next; free(f); }
    pthread_mutex_destroy(&g->lock);
    pthread_mutex_destroy(&g->submit);
    free(g);
}

static void destroy_buffer(Buffer *b) {
    Gpu *g = b->gpu;
    Storage spare = b->storage;
    if (b->scratch) {
        pthread_mutex_lock(&g->lock);
        if (spare.size > g->scratch.size) {
            Storage old = g->scratch;
            g->scratch = spare;
            spare = old;
        }
        pthread_mutex_unlock(&g->lock);
    }
    if (spare.ptr && !enter(g)) {
        drop(&spare);
        leave();
    }
    free(b);
    release(g);
}

static void destroy_batch(Batch *b) {
    Gpu *g = b->gpu;
    if (b->start && !enter(g)) {
        cuEventDestroy_v2(b->start);
        if (b->end) cuEventDestroy_v2(b->end);
        leave();
    }
    for (size_t i = 0; i < b->held; ++i) release(b->buffers[i]);
    free(b->buffers);
    free(b->launches);
    free(b);
    release(g);
}

static void release(void *object) {
    Object *o = object;
    if (!o || --o->refs) return;
    switch (o->kind) {
        case GPU: destroy_gpu(object); break;
        case BUFFER: destroy_buffer(object); break;
        case BATCH: destroy_batch(object); break;
    }
}

#define OBJ(T, h) ((T *)(uintptr_t)(h))
#define RAW(p) ((uint64_t)(uintptr_t)(p))

void asr_release(uint64_t h) { release(OBJ(void, h)); }

static pthread_once_t driver_once = PTHREAD_ONCE_INIT;
static char driver_error[256];

static void load_driver(void) {
    void *lib = dlopen("libcuda.so.1", RTLD_NOW | RTLD_LOCAL);
    if (!lib) {
        snprintf(driver_error, sizeof driver_error, "no NVIDIA driver found (cannot load libcuda.so.1)");
        return;
    }
#define X(name, args) \
    if (!(*(void **)&name = dlsym(lib, #name))) { \
        snprintf(driver_error, sizeof driver_error, "the NVIDIA driver is too old (missing %s)", #name); \
        return; \
    }
    DRIVER(X)
#undef X
}

// kernels.cu needs the half-precision tensor cores that came with compute capability 7.5.
static bool is_supported(CUdevice device) {
    int major = 0, minor = 0;
    return !cuDeviceGetAttribute(&major, COMPUTE_CAPABILITY_MAJOR, device) &&
           !cuDeviceGetAttribute(&minor, COMPUTE_CAPABILITY_MINOR, device) && major * 10 + minor >= 75;
}

// Used by the C library to list the GPU without opening a model. Only lists one
// that asr_open accepts.
int32_t asr_device_info(uint8_t *name, size_t cap, ASRDeviceInfo *info) {
    pthread_once(&driver_once, load_driver);
    int count = 0;
    CUdevice device;
    CUcontext context;
    char text[256];
    if (!KERNELS || driver_error[0] || cuInit(0) || cuDeviceGetCount(&count) || !count || cuDeviceGet(&device, 0) ||
        !is_supported(device) || cuDeviceGetName(text, sizeof text, device) ||
        cuDevicePrimaryCtxRetain(&context, device)) return 0;
    size_t unused = 0, all = 0;
    bool ok = !cuCtxPushCurrent_v2(context);
    if (ok) {
        ok = !cuMemGetInfo_v2(&unused, &all);
        leave();
    }
    cuDevicePrimaryCtxRelease_v2(device);
    if (!ok) return 0;
    size_t n = strnlen(text, sizeof text);
    if (n > cap) n = cap;
    if (n) memcpy(name, text, n);
    *info = (ASRDeviceInfo){.name_len = n, .memory_total = all, .memory_free = unused};
    return 1;
}

uint64_t asr_open(void) {
    pthread_once(&driver_once, load_driver);
    if (driver_error[0]) { fail("%s", driver_error); return 0; }
    const void *kernels = KERNELS;
    if (!kernels) {
        fail("this build has no CUDA kernels. Run native/compute/cuda/build.sh and build again");
        return 0;
    }
    int count = 0;
    if (check(cuInit(0), "cannot start the NVIDIA driver") ||
        check(cuDeviceGetCount(&count), "cannot list NVIDIA GPUs")) return 0;
    if (!count) { fail("no NVIDIA GPU found"); return 0; }
    Gpu *g = make(GPU, sizeof *g);
    if (!g) return 0;
    pthread_mutex_init(&g->lock, NULL);
    pthread_mutex_init(&g->submit, NULL);
    const char *log_times = getenv("TRANSCRIBE_BLOOD_GPU_TIMES");
    g->log_times = log_times && !strcmp(log_times, "1");
    // CUDA_VISIBLE_DEVICES already selects and orders devices.
    if (check(cuDeviceGet(&g->device, 0), "cannot open the NVIDIA GPU")) goto error;
    if (!is_supported(g->device)) {
        fail("this NVIDIA GPU is too old. GTX 16, RTX 20 or newer is required");
        goto error;
    }
    if (check(cuDevicePrimaryCtxRetain(&g->context, g->device), "cannot open the NVIDIA GPU") ||
        check(enter(g), "cannot use the NVIDIA GPU")) goto error;
    bool ok = !check(cuStreamCreate(&g->stream, 0), "cannot create a CUDA stream") &&
              !check(cuModuleLoadData(&g->module, kernels), "cannot load the CUDA kernels");
    leave();
    if (ok) return RAW(g);
error:
    release(g);
    return 0;
}

static Buffer *allocate(Gpu *g, size_t bytes, bool scratch) {
    if (!bytes || bytes > INT64_MAX) { fail("invalid CUDA buffer size"); return NULL; }
    Buffer *b = make(BUFFER, sizeof *b);
    if (!b) return NULL;
    b->gpu = retain(g);
    b->length = bytes;
    if (check(enter(g), "cannot use the NVIDIA GPU")) goto error;
    if (scratch) {
        // Check out one spare per model. Oversize requests are never retained.
        b->scratch = bytes <= 80 * 1024 * 1024;
        pthread_mutex_lock(&g->lock);
        Storage spare = g->scratch;
        g->scratch = (Storage){0};
        pthread_mutex_unlock(&g->lock);
        if (spare.size >= bytes) {
            leave();
            b->storage = spare;
            return b;
        }
        drop(&spare);
    }
    CUresult r = reserve(&b->storage, bytes);
    if (r == CUDA_ERROR_OUT_OF_MEMORY) {
        // Give back what is only kept for reuse.
        drop_scratch(g);
        pthread_mutex_lock(&g->submit);
        r = drop_packed(g);
        pthread_mutex_unlock(&g->submit);
        if (!r) r = reserve(&b->storage, bytes);
    }
    if (r == CUDA_ERROR_OUT_OF_MEMORY) {
        size_t available = 0, total = 0;
        cuMemGetInfo_v2(&available, &total);
        failed(ASR_OOM, "not enough GPU memory: %zu MB needed, %zu of %zu MB free",
               (bytes + 999999) / 1000000, available / 1000000, total / 1000000);
    } else {
        check(r, "cannot allocate GPU memory");
    }
    leave();
    if (!r) return b;
error:
    release(b);
    return NULL;
}

uint64_t asr_buffer(uint64_t gpu, uint64_t bytes, int32_t scratch) {
    return RAW(allocate(OBJ(Gpu, gpu), bytes, scratch));
}

// Fill the buffer from the file, through page-locked memory for faster transfers.
static int32_t upload(Buffer *b, int fd) {
    enum { CHUNK = 16 * 1024 * 1024 };
    if (check(enter(b->gpu), "cannot use the NVIDIA GPU")) return -1;
    void *staging = NULL;
    int32_t status = check(cuMemHostAlloc(&staging, CHUNK, 0), "cannot allocate transfer memory");
    for (size_t at = 0; at < b->length && !status;) {
        size_t want = b->length - at < CHUNK ? b->length - at : CHUNK, have = 0;
        while (have < want && !status) {
            ssize_t n = read(fd, (char *)staging + have, want - have);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) status = fail("%s", n < 0 ? strerror(errno) : "short read of model weights");
            else have += (size_t)n;
        }
        if (!status) status = check(cuMemcpyHtoD_v2(b->storage.ptr + at, staging, want), "cannot copy the model to the GPU");
        at += want;
    }
    if (staging) cuMemFreeHost(staging);
    leave();
    return status;
}

// The GPU has its own memory, so weights are always copied and no_mmap has
// nothing to change.
uint64_t asr_map_file(uint64_t gpu, const uint8_t *path, size_t len, uint64_t *file_len, int32_t no_mmap) {
    (void)no_mmap;
    Gpu *g = OBJ(Gpu, gpu);
    char p[PATH_MAX];
    if (!len || len >= sizeof p || memchr(path, 0, len)) { fail("invalid model path"); return 0; }
    memcpy(p, path, len);
    p[len] = 0;
    int fd = open(p, O_RDONLY | O_CLOEXEC | O_NONBLOCK);
    if (fd < 0) { fail("%s", strerror(errno)); return 0; }
    struct stat st;
    Buffer *b = NULL;
    if (fstat(fd, &st) || !S_ISREG(st.st_mode) || st.st_size <= 0) {
        fail("expected a nonempty regular file");
        goto error;
    }
    if (!(b = allocate(g, (size_t)st.st_size, false)) || upload(b, fd)) goto error;
    close(fd);
    b->read_only = true;
    *file_len = b->length;
    return RAW(b);
error:
    release(b);
    close(fd);
    return 0;
}

void asr_prepare(uint64_t raw) { (void)raw; }

// Kernels here read the unpacked activations directly.
int32_t asr_packs(uint64_t gpu) { (void)gpu; return 0; }

static bool fits(const Buffer *b, uint64_t off, size_t bytes) {
    return off <= b->length && bytes <= b->length - off;
}

// Both copies use the default stream, which waits for all submitted batches.
int32_t asr_read(uint64_t raw, uint64_t off, uint8_t *dst, size_t len) {
    Buffer *b = OBJ(Buffer, raw);
    if (!fits(b, off, len)) return fail("GPU read out of bounds");
    if (!len) return 0;
    if (check(enter(b->gpu), "cannot use the NVIDIA GPU")) return -1;
    int32_t status = check(cuMemcpyDtoH_v2(dst, b->storage.ptr + off, len), "cannot read GPU memory");
    leave();
    return status;
}

int32_t asr_write(uint64_t raw, uint64_t off, const uint8_t *src, size_t len) {
    Buffer *b = OBJ(Buffer, raw);
    if (b->read_only) return fail("cannot write to model weights");
    if (!fits(b, off, len)) return fail("GPU write out of bounds");
    if (!len) return 0;
    if (check(enter(b->gpu), "cannot use the NVIDIA GPU")) return -1;
    int32_t status = check(cuMemcpyHtoD_v2(b->storage.ptr + off, src, len), "cannot write GPU memory");
    leave();
    return status;
}

int32_t asr_read_f32(uint64_t raw, uint64_t off, float *dst, size_t n) {
    return asr_read(raw, off, (uint8_t *)dst, n * sizeof(float));
}

int32_t asr_write_f32(uint64_t raw, uint64_t off, const float *src, size_t n) {
    return asr_write(raw, off, (const uint8_t *)src, n * sizeof(float));
}

// Run-scoped callback for C clients, polled before recording more work.
static _Thread_local bool (*abort_callback)(void *);
static _Thread_local void *abort_data;

void asr_set_abort_callback(bool (*cb)(void *), void *user_data) {
    abort_callback = cb;
    abort_data = user_data;
}

// Work on the CPU polls between steps instead.
bool asr_aborted(void) { return abort_callback && abort_callback(abort_data); }

uint64_t asr_begin(uint64_t gpu) {
    if (asr_aborted()) { failed(ASR_CANCELLED, "cancelled"); return 0; }
    Batch *b = make(BATCH, sizeof *b);
    if (b) b->gpu = retain(OBJ(Gpu, gpu));
    return RAW(b);
}

// One stream runs launches in order. Overlap is only a hint.
uint64_t asr_overlap(uint64_t gpu) { return asr_begin(gpu); }
void asr_independent(uint64_t enc) { (void)enc; }

static CUfunction function(Gpu *g, const char *name) {
    pthread_mutex_lock(&g->lock);
    Function *f = g->functions;
    while (f && strcmp(f->name, name)) f = f->next;
    if (!f && !(f = calloc(1, sizeof *f))) {
        failed(ASR_OOM, "out of memory");
    } else if (!f->fn) {
        snprintf(f->name, sizeof f->name, "%s", name);
        int32_t status = check(enter(g), "cannot use the NVIDIA GPU");
        if (!status) {
            status = check(cuModuleGetFunction(&f->fn, g->module, name), name);
            leave();
        }
        if (status) {
            free(f);
            f = NULL;
        } else {
            f->next = g->functions;
            g->functions = f;
        }
    }
    pthread_mutex_unlock(&g->lock);
    return f ? f->fn : NULL;
}

static bool grow(void **items, size_t *capacity, size_t need, size_t size) {
    if (need <= *capacity) return true;
    size_t n = *capacity ? *capacity * 2 : 64;
    while (n < need) n *= 2;
    void *p = realloc(*items, n * size);
    if (!p) { failed(ASR_OOM, "out of memory"); return false; }
    *items = p;
    *capacity = n;
    return true;
}

static bool append(Batch *b, const char *name, const View *views, uint32_t count, const uint32_t *args,
                      uint32_t words, const uint32_t groups[3], const uint32_t threads[3]) {
    if (b->committed) { fail("CUDA batch already submitted"); return false; }
    if (groups[1] > 65535 || groups[2] > 65535) { fail("too many rows for %s", name); return false; }
    CUfunction fn = function(b->gpu, name);
    if (!fn || !grow((void **)&b->launches, &b->capacity, b->count + 1, sizeof *b->launches) ||
        !grow((void **)&b->buffers, &b->held_capacity, b->held + count, sizeof *b->buffers)) return false;
    Launch *l = &b->launches[b->count++];
    *l = (Launch){.fn = fn, .count = count, .words = words, .packed = -1};
    memcpy(l->args, args, words * sizeof *args);
    memcpy(l->groups, groups, sizeof l->groups);
    memcpy(l->threads, threads, sizeof l->threads);
    for (uint32_t i = 0; i < count; ++i) {
        if (!views[i].raw) { l->packed = (int32_t)i; continue; }
        Buffer *buf = OBJ(Buffer, views[i].raw);
        l->views[i] = buf->storage.ptr + views[i].off;
        b->buffers[b->held++] = retain(buf);
    }
    return true;
}

static int32_t record(Batch *b, const char *name, const View *views, uint32_t count, const uint32_t *args,
                      uint32_t words, const uint32_t groups[3], const uint32_t threads[3]) {
    b->packed_rows = 0; // This may write to the packed input.
    return append(b, name, views, count, args, words, groups, threads) ? 0 : -1;
}

static bool matrix_fits(View v, size_t rows, size_t stride) {
    Buffer *b = OBJ(Buffer, v.raw);
    return v.off <= b->length && rows <= (b->length - v.off) / stride;
}

static bool overlap(View a, size_t bytes_a, View b, size_t bytes_b) {
    return a.raw == b.raw && a.off < b.off + bytes_b && b.off < a.off + bytes_a;
}

// Warps that share a column of a one-row product, each with up to 1024 inputs at a time.
static uint32_t column_parts(uint32_t k) {
    uint32_t parts = 1 + (k - 1) / 1024;
    return parts < 8 ? parts : 8;
}

// With `exact`, a row has the same bits alone and in any batch.
static int32_t matmul(uint64_t enc, const View *w, uint32_t kind, const View *x, const View *y,
                      uint32_t k, uint32_t n, uint32_t m, bool exact) {
    if (!k || !n || !m || (kind == 8 && k % 32)) return fail("invalid matrix dimensions");
    if (kind != 0 && kind != 1 && kind != 8) return fail("unsupported matrix type");
    size_t stride = kind == 8 ? (size_t)(k / 32) * 34 : (size_t)k * (kind == 1 ? 2 : 4);
    size_t x_stride = (size_t)k * 4, y_stride = (size_t)n * 4;
    if (!matrix_fits(*w, n, stride) || !matrix_fits(*x, m, x_stride) || !matrix_fits(*y, m, y_stride) ||
        w->off % (kind == 0 ? 4 : 2) || x->off % 4 || y->off % 4)
        return fail("invalid matrix buffer range or alignment");
    if (OBJ(Buffer, y->raw)->read_only) return fail("cannot write to model weights");
    if (overlap(*y, m * y_stride, *w, n * stride) || overlap(*y, m * y_stride, *x, m * x_stride))
        return fail("matrix output overlaps input");
    const char *type = kind == 8 ? "q8" : kind == 1 ? "f16" : "f32";
    char name[32];
    Batch *b = OBJ(Batch, enc);
    snprintf(name, sizeof name, "mm_%s_%s", m == 1 ? "one" : "many", type);
    if (m == 1) {
        View views[] = {*w, *x, *y};
        uint32_t parts = column_parts(k), columns = 8 / parts, args[] = {k, n, parts};
        uint32_t groups[] = {1 + (n - 1) / columns, 1, 1}, threads[] = {32 * parts * columns, 1, 1};
        if (!append(b, name, views, 3, args, 3, groups, threads)) return -1;
        if (b->packed_rows && overlap(*y, y_stride, b->packed, (size_t)b->packed_rows * b->packed_k * 4)) b->packed_rows = 0;
        return 0;
    }
    if (!exact && m > 16) {
        View views[] = {*w, *x, *y};
        uint32_t groups[] = {1 + (m - 1) / 128, 1 + (n - 1) / 128, 1}, threads[] = {256, 1, 1}, args[] = {k, n, m};
        snprintf(name, sizeof name, "mm_tensor_%s", type);
        if (!append(b, name, views, 3, args, 3, groups, threads)) return -1;
        if (b->packed_rows && overlap(*y, m * y_stride, b->packed, (size_t)b->packed_rows * b->packed_k * 4)) b->packed_rows = 0;
        return 0;
    }
    // Pack at most 512 rows at a time, which bounds the packing area.
    for (uint32_t row = 0; row < m; row += 512) {
        uint32_t rows = m - row < 512 ? m - row : 512, blocks = 1 + (k - 1) / 32;
        View in = {x->raw, x->off + row * x_stride}, out = {y->raw, y->off + row * y_stride}, area = {0, 0};
        if (b->packed_rows < rows || b->packed_k != k || b->packed.raw != in.raw || b->packed.off != in.off) {
            size_t size = (size_t)rows * (1 + (blocks - 1) / 32) * 4096;
            View views[] = {in, area};
            uint32_t groups[] = {1 + (blocks - 1) / 32, rows, 1}, block[] = {256, 1, 1};
            if (!append(b, "mm_pack", views, 2, &k, 1, groups, block)) return -1;
            if (size > b->packed_size) b->packed_size = size;
            b->packed = in;
            b->packed_k = k;
            b->packed_rows = rows;
        }
        View views[] = {*w, area, out};
        uint32_t groups[] = {1 + (rows - 1) / 16, 1 + (n - 1) / 32, 1}, threads[] = {256, 1, 1}, args[] = {k, n, rows};
        if (!append(b, name, views, 3, args, 3, groups, threads)) return -1;
        if (overlap(out, rows * y_stride, b->packed, (size_t)b->packed_rows * k * 4)) b->packed_rows = 0;
    }
    return 0;
}

int32_t asr_matmul(uint64_t enc, const View *w, uint32_t kind, const View *x, const View *y,
                   uint32_t k, uint32_t n, uint32_t m) {
    return matmul(enc, w, kind, x, y, k, n, m, false);
}

// Most kernels keep the grid that the models chose for Metal.
typedef enum {
    SAME_GRID, EXACT_PRODUCT, PRODUCT, PAIR, ENCODER_ATTENTION, DECODER_ATTENTION, STEP, RELATIVE, RELATIVE_ATTENTION, COHERE_ATTENTION, WHISPER_ATTENTION
} Grid;
static const struct { const char *name; uint32_t views, words; Grid grid; uint32_t kind; } kernels[] = {
    {"mv_q8", 3, 3, EXACT_PRODUCT, 8},      {"mv_f16", 3, 3, EXACT_PRODUCT, 1},  {"mv_f32", 3, 3, EXACT_PRODUCT, 0},
    {"dec_batch_q8", 3, 3, EXACT_PRODUCT, 8}, {"mm_f32", 3, 3, PRODUCT, 0},
    {"dec_gate_pair", 4, 2, PAIR, 8},
    {"enc_short", 4, 2, ENCODER_ATTENTION, 0}, {"enc_attention", 4, 2, ENCODER_ATTENTION, 0},
    {"dec_step", 4, 4, STEP, 0},      {"dec_step_one", 4, 4, STEP, 0}, {"dec_attention", 4, 4, DECODER_ATTENTION, 0},
    {"enc_conv0", 4, 5, SAME_GRID, 0}, {"enc_im2col", 2, 3, SAME_GRID, 0}, {"enc_flatten", 3, 3, SAME_GRID, 0},
    {"enc_bias", 2, 3, SAME_GRID, 0}, {"enc_residual", 3, 2, SAME_GRID, 0}, {"enc_norm", 4, 1, SAME_GRID, 0},
    {"dec_embed", 3, 2, SAME_GRID, 0}, {"dec_copy", 2, 1, SAME_GRID, 0}, {"dec_rms", 4, 3, SAME_GRID, 0},
    {"dec_heads", 7, 6, SAME_GRID, 0}, {"dec_swiglu", 2, 1, SAME_GRID, 0}, {"dec_argmax", 2, 1, SAME_GRID, 0},
    {"pk_patch", 2, 4, SAME_GRID, 0}, {"pk_spatial", 5, 4, SAME_GRID, 0}, {"pk_flatten", 3, 3, SAME_GRID, 0},
    {"pk_scale", 1, 2, SAME_GRID, 0}, {"pk_silu", 2, 2, SAME_GRID, 0}, {"pk_residual", 3, 3, SAME_GRID, 0},
    {"pk_glu", 3, 2, SAME_GRID, 0},   {"pk_temporal", 5, 3, SAME_GRID, 0}, {"pk_qkv", 8, 4, SAME_GRID, 0},
    {"pk_positions", 2, 1, SAME_GRID, 0}, {"pk_relative", 3, 4, RELATIVE, 0},
    {"pk_short", 3, 8, RELATIVE_ATTENTION, 0}, {"pk_attention", 3, 8, RELATIVE_ATTENTION, 0},
    {"co_spatial", 5, 3, SAME_GRID, 0}, {"co_flatten", 3, 3, SAME_GRID, 0}, {"co_swiglu", 4, 2, SAME_GRID, 0},
    {"co_heads_half", 3, 5, SAME_GRID, 0}, {"co_heads_float", 3, 5, SAME_GRID, 0}, {"co_half", 2, 2, SAME_GRID, 0},
    {"co_attention", 4, 3, COHERE_ATTENTION, 0},
    {"whisper_im2col", 2, 3, SAME_GRID, 0}, {"wh_norm", 6, 2, SAME_GRID, 0}, {"wh_cache", 5, 5, SAME_GRID, 0},
    {"wh_attention", 6, 5, WHISPER_ATTENTION, 0}, {"wh_copy", 2, 1, SAME_GRID, 0}, {"wh_prob", 2, 2, SAME_GRID, 0},
    {"wh_pick_part", 4, 6, SAME_GRID, 0}, {"wh_pick_finish", 4, 6, SAME_GRID, 0},
};

int32_t asr_dispatch(uint64_t enc, const uint8_t *name, size_t len, const View *views, size_t count,
                     const uint32_t *args, size_t words, const uint32_t *groups, const uint32_t *threads) {
    char key[32];
    if (!len || len >= sizeof key || memchr(name, 0, len)) return fail("invalid kernel name");
    memcpy(key, name, len);
    key[len] = 0;
    Batch *b = OBJ(Batch, enc);
    if (b->committed) return fail("CUDA batch already submitted");
    for (size_t i = 0; i < 3; ++i)
        if (!threads[i] || !groups[i] || groups[i] > UINT32_MAX / threads[i])
            return fail("invalid dispatch dimensions");
    size_t i = 0;
    while (i < sizeof kernels / sizeof *kernels && strcmp(key, kernels[i].name)) ++i;
    if (i == sizeof kernels / sizeof *kernels) return fail("%s is not available on CUDA yet", key);
    if (count != kernels[i].views || words != kernels[i].words) return fail("invalid arguments for %s", key);

    switch (kernels[i].grid) {
        case SAME_GRID:
            return record(b, key, views, (uint32_t)count, args, (uint32_t)words, groups, threads);
        case EXACT_PRODUCT:
        case PRODUCT:
            return matmul(enc, &views[0], kernels[i].kind, &views[1], &views[2], args[0], args[1], args[2],
                          kernels[i].grid == EXACT_PRODUCT);
        case PAIR: {
            uint32_t k = args[0], n = args[1];
            if (!k || k % 32 || !n) return fail("invalid matrix dimensions");
            uint32_t parts = column_parts(k), cols = 8 / parts, pair[] = {k, n, parts};
            uint32_t grid[] = {1 + (n - 1) / cols, 1, 1}, block[] = {32 * parts * cols, 1, 1};
            return record(b, key, views, (uint32_t)count, pair, 3, grid, block);
        }
        // At least eight queries per block, except in decoder steps, whose rows then
        // have the same bits in any batch.
        case ENCODER_ATTENTION: {
            uint32_t grid[] = {groups[0], 1 + (args[0] - 1) / 128, 1}, block[] = {256, 1, 1};
            return args[0] ? record(b, "enc_attention", views, 4, args, 2, grid, block) : fail("invalid dispatch dimensions");
        }
        case DECODER_ATTENTION: {
            uint32_t grid[] = {groups[0], 1 + (args[2] - 1) / 8, 1}, block[] = {256, 1, 1};
            return args[2] ? record(b, "dec_attention", views, 4, args, 4, grid, block) : fail("invalid dispatch dimensions");
        }
        case STEP: {
            uint32_t grid[] = {groups[0], groups[1], 1}, block[] = {256, 1, 1};
            uint32_t step[] = {args[0], args[1], groups[1], args[3]};
            return record(b, "dec_step", views, 4, step, 4, grid, block);
        }
        case RELATIVE: {
            if (!args[0] || !args[3]) return fail("invalid dispatch dimensions");
            uint32_t grid[] = {1 + (args[0] - 1) / 128, 1 + (args[3] - 1) / 128, groups[2]}, block[] = {256, 1, 1};
            return record(b, key, views, 3, args, 4, grid, block);
        }
        case RELATIVE_ATTENTION: {
            uint32_t grid[] = {groups[0], 1 + (args[0] - 1) / 8, 1}, block[] = {256, 1, 1};
            return args[0] ? record(b, "pk_attention", views, 3, args, 8, grid, block) : fail("invalid dispatch dimensions");
        }
        case WHISPER_ATTENTION: {
            // The first row of a window reads the projections, not the cache.
            const char *kernel = args[2] == 0 && args[3] == 1 ? "wh_attention_float" : "wh_attention_half";
            uint32_t grid[] = {groups[0], groups[1], 1}, block[] = {256, 1, 1};
            uint32_t visible[] = {args[0], args[1], args[2], args[4]};
            return record(b, kernel, views, 6, visible, 4, grid, block);
        }
        case COHERE_ATTENTION: {
            const char *kernel = args[0] == 96 ? "co_attention_96" : args[0] == 128 ? "co_attention_128" : "co_attention_160";
            if (args[0] != 96 && args[0] != 128 && args[0] != 160) return fail("unsupported attention head width %u", args[0]);
            uint32_t grid[] = {groups[0], 1 + (args[2] - 1) / 8, 1}, block[] = {256, 1, 1};
            return args[2] ? record(b, kernel, views, 4, args + 1, 2, grid, block) : fail("invalid dispatch dimensions");
        }
    }
    return fail("invalid grid for %s", key);
}

// The clock that the benchmarks time their trials with.
static uint64_t now_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC_RAW, &t);
    return (uint64_t)t.tv_sec * 1000000000 + (uint64_t)t.tv_nsec;
}

uint64_t asr_commit(uint64_t enc) {
    Batch *b = OBJ(Batch, enc);
    if (b->committed) { fail("CUDA batch already submitted"); return 0; }
    b->committed = true;
    Gpu *g = b->gpu;
    if (check(enter(g), "cannot use the NVIDIA GPU")) return 0;
    int32_t status = check(cuEventCreate(&b->start, 0), "cannot create a CUDA event");
    if (!status) status = check(cuEventCreate(&b->end, 0), "cannot create a CUDA event");
    pthread_mutex_lock(&g->submit);
    if (!status && b->packed_size > g->packed.size) {
        status = check(drop_packed(g), "CUDA batch failed");
        CUresult r = status ? 0 : reserve(&g->packed, b->packed_size);
        if (r == CUDA_ERROR_OUT_OF_MEMORY) {
            drop_scratch(g);
            r = reserve(&g->packed, b->packed_size);
        }
        if (!status) status = check(r, "cannot allocate GPU memory");
    }
    b->submitted_ns = now_ns();
    if (!status) status = check(cuEventRecord(b->start, g->stream), "cannot time the CUDA batch");
    for (size_t i = 0; i < b->count && !status; ++i) {
        Launch *l = &b->launches[i];
        if (l->packed >= 0) l->views[l->packed] = g->packed.ptr;
        void *params[MAX_VIEWS + MAX_WORDS];
        for (uint32_t j = 0; j < l->count; ++j) params[j] = &l->views[j];
        for (uint32_t j = 0; j < l->words; ++j) params[l->count + j] = &l->args[j];
        status = check(cuLaunchKernel(l->fn, l->groups[0], l->groups[1], l->groups[2], l->threads[0], l->threads[1],
                                      l->threads[2], 0, g->stream, params, NULL), "CUDA kernel failed to start");
    }
    if (!status) status = check(cuEventRecord(b->end, g->stream), "cannot time the CUDA batch");
    pthread_mutex_unlock(&g->submit);
    // Finish what did start before its buffers can be released.
    if (status) cuStreamSynchronize(g->stream);
    leave();
    return status ? 0 : RAW(retain(b));
}

int32_t asr_wait(uint64_t pending, Span *span) {
    Batch *b = OBJ(Batch, pending);
    Gpu *g = b->gpu;
    float ms = 0;
    uint64_t done = 0;
    int32_t status = check(enter(g), "cannot use the NVIDIA GPU");
    if (!status) {
        status = check(cuEventSynchronize(b->end), "CUDA batch failed");
        done = now_ns();
        if (!status) status = check(cuEventElapsedTime(&ms, b->start, b->end), "cannot time the CUDA batch");
        leave();
    }
    if (!status) {
        // CUDA reports durations only, so the times are estimates. A batch starts
        // once it is submitted and the one before it has ended.
        pthread_mutex_lock(&g->lock);
        span->start_ns = b->submitted_ns > g->finished_ns ? b->submitted_ns : g->finished_ns;
        if (span->start_ns > done) span->start_ns = done;
        span->end_ns = span->start_ns + (uint64_t)((double)ms * 1e6);
        if (span->end_ns > done) span->end_ns = done;
        g->finished_ns = span->end_ns;
        pthread_mutex_unlock(&g->lock);
        if (g->log_times)
            fprintf(stderr, "gpu_interval %.9f %.9f\n", (double)span->start_ns / 1e9, (double)span->end_ns / 1e9);
    }
    release(b);
    return status;
}

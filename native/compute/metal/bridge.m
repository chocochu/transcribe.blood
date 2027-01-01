// Adapted from llama.blood's Metal bridge and blood-metal (MIT).
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
// Link Apple frameworks via Mach-O autolink for executables and static libraries.
__asm__(".linker_option \"-framework\", \"Metal\"\n"
        ".linker_option \"-framework\", \"Foundation\"\n");
#include <dispatch/dispatch.h>
#include <errno.h>
#include <fcntl.h>
#include <os/lock.h>
#include <stdatomic.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static const char source[] = {
#embed "kernels/matmul.metal"
    , '\n',
#embed "kernels/encoder.metal"
    , '\n',
#embed "kernels/decoder.metal"
    , '\n',
#embed "kernels/conformer.metal"
    , '\n',
#embed "../../whisperenc/encoder.metal"
    , '\n',
#embed "../../whisper/decoder.metal"
    , '\n',
#embed "../../cohere/cohere.metal"
    , 0
};

// The @repr(C) records shared with compute.blood.
typedef struct { uint64_t raw, off; } View;
typedef struct { uint64_t start_ns, end_ns; } Span;
typedef struct {
    uint64_t name_len, memory_total, memory_free;
    bool unified_memory;
} ASRDeviceInfo;

@interface ASRPipeline : NSObject {
@public
    id<MTLComputePipelineState> state;
    NSUInteger count, alignment[31], size[31];
    uint32_t writes;
}
@end
@implementation ASRPipeline @end

@interface ASRGpu : NSObject {
@public
    id<MTLCommandQueue> queue;
    id<MTLLibrary> library;
    NSMutableDictionary<NSString *, ASRPipeline *> *pipelines;
    bool log_times;
    id<MTLBuffer> scratch;
}
@end
@implementation ASRGpu @end

// Bounded Metal residency for mapped weight files:
// - Activated lazily on first GPU submission or asr_prepare (never at map time).
// - Skipped when a file exceeds 25% of recommendedMaxWorkingSetSize (or process
//   Metal allocations exceed 50%), preventing 2+ GB models from starving 8 GB Macs.
// - Kept warm across speaking pauses with a gentle timer, then released via
//   endResidency after an idle timeout or on dealloc.
static const uint64_t RESIDENCY_TOUCH_DEBOUNCE_NS = 250ULL * 1000000ULL;
static const uint64_t RESIDENCY_KEEPALIVE_NS      = 1000ULL * 1000000ULL;
static const uint64_t RESIDENCY_IDLE_TIMEOUT_NS   = 120ULL * 1000000000ULL;

static uint64_t uptime_ns(void) { return clock_gettime_nsec_np(CLOCK_UPTIME_RAW); }

static dispatch_queue_t residency_queue(void) {
    static dispatch_queue_t queue;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        dispatch_queue_attr_t attr = dispatch_queue_attr_make_with_qos_class(
            DISPATCH_QUEUE_SERIAL, QOS_CLASS_UTILITY, 0);
        queue = dispatch_queue_create("transcribe.blood.residency", attr);
    });
    return queue;
}

@interface ASRBuffer : NSObject {
@public
    id<MTLBuffer> storage;
    size_t length; // File size before rounding up to the page boundary.
    bool read_only;
    os_unfair_lock residency_lock;
    id<MTLResidencySet> residency;
    dispatch_source_t residency_timer;
    bool residency_active;
    _Atomic uint64_t residency_touched_ns;
    ASRGpu *owner;
}
@end
@implementation ASRBuffer
- (void)dealloc {
    // Once dealloc starts, ARC weak references to self already return nil, so
    // no timer callback can enter or hold self. Cancel and release cleanly.
    if (residency_timer) {
        dispatch_source_cancel(residency_timer);
        residency_timer = nil;
    }
    if (residency) {
        if (residency_active) [residency endResidency];
        [residency removeAllAllocations];
        [residency commit];
        residency = nil;
        residency_active = false;
    }
    if (owner && storage) {
        @synchronized (owner) {
            if (storage.length > owner->scratch.length) owner->scratch = storage;
        }
    }
}
@end

@interface ASRBatch : NSObject {
@public
    ASRGpu *gpu;
    id<MTLCommandBuffer> commands;
    id<MTLComputeCommandEncoder> encoder;
    ASRBuffer *weights;
    bool parallel;
    bool barrier;
}
@end
@implementation ASRBatch
- (void)dealloc {
    // Cancellation or a failed dispatch can drop an unsubmitted batch.
    [encoder endEncoding];
}
@end

// Large Q8_0 products read a packed copy of their activations.
int32_t asr_packs(uint64_t gpu) { (void)gpu; return 1; }

static _Thread_local char message[2048];

typedef enum { ASR_BACKEND, ASR_OOM, ASR_CANCELLED } ASRError;
static _Thread_local ASRError last_kind;

static int32_t failed(ASRError kind, const char *text) {
    last_kind = kind;
    strlcpy(message, text ?: "unknown Metal error", sizeof message);
    return -1;
}

static int32_t fail(const char *text) { return failed(ASR_BACKEND, text); }

uint64_t asr_last_error(uint8_t *dst, size_t cap, uint32_t *kind) {
    *kind = last_kind;
    size_t n = MIN(strlen(message), cap);
    if (n) memcpy(dst, message, n);
    return n;
}

static uint64_t keep(id object) { return (uint64_t)(__bridge_retained void *)object; }
#define OBJ(T, h) ((__bridge T *)(void *)(h))

void asr_release(uint64_t h) {
    @autoreleasepool {
        id object = (__bridge_transfer id)(void *)h;
        (void)object;
    }
}

// A single GPU needs no display lookup. With more than one device,
// let macOS choose the default as usual.
static id<MTLDevice> select_device(void) {
    NSArray<id<MTLDevice>> *devices = MTLCopyAllDevices();
    return devices.count == 1 ? devices.firstObject : MTLCreateSystemDefaultDevice();
}

int32_t asr_device_info(uint8_t *name, size_t cap, ASRDeviceInfo *info) {
    @autoreleasepool {
        id<MTLDevice> device = select_device();
        if (!device) return 0;
        const char *utf8 = device.name.UTF8String ?: "";
        size_t n = MIN(strlen(utf8), cap);
        if (n) memcpy(name, utf8, n);
        uint64_t total = device.recommendedMaxWorkingSetSize;
        uint64_t used = device.currentAllocatedSize;
        info->name_len = n;
        info->memory_total = total;
        info->memory_free = used < total ? total - used : 0;
        info->unified_memory = device.hasUnifiedMemory;
        return 1;
    }
}

uint64_t asr_open(void) {
    @autoreleasepool {
        id<MTLDevice> device = select_device();
        if (!device || ![device supportsFamily:MTLGPUFamilyApple7]) {
            fail("an Apple Silicon Metal device is required");
            return 0;
        }
        ASRGpu *g = [ASRGpu new];
        const char *log_times = getenv("TRANSCRIBE_BLOOD_GPU_TIMES");
        g->log_times = log_times && strcmp(log_times, "1") == 0;
        g->queue = [device newCommandQueue];
        if (!g->queue) { fail("cannot create Metal command queue"); return 0; }
        NSError *error = nil;
        MTLCompileOptions *options = [MTLCompileOptions new];
        options.languageVersion = MTLLanguageVersion3_2;
        g->library = [device newLibraryWithSource:@(source) options:options error:&error];
        if (!g->library) { fail(error.localizedDescription.UTF8String ?: "Metal compilation failed"); return 0; }
        g->pipelines = [NSMutableDictionary new];
        return keep(g);
    }
}

uint64_t asr_map_file(uint64_t gpu, const uint8_t *path, size_t len, uint64_t *file_len, int32_t no_mmap) {
    @autoreleasepool {
        char p[PATH_MAX];
        if (!len || len >= sizeof p || memchr(path, 0, len)) { fail("invalid model path"); return 0; }
        memcpy(p, path, len);
        p[len] = 0;
        int fd = open(p, O_RDONLY | O_CLOEXEC | O_NONBLOCK);
        if (fd < 0) { fail(strerror(errno)); return 0; }
        struct stat st;
        if (fstat(fd, &st) || !S_ISREG(st.st_mode) || st.st_size <= 0) {
            close(fd);
            fail("expected a nonempty regular file");
            return 0;
        }
        id<MTLDevice> device = OBJ(ASRGpu, gpu)->queue.device;
        size_t page = getpagesize();
        size_t bytes = ((size_t)st.st_size + page - 1) & ~(page - 1);
        if (bytes > device.maxBufferLength) {
            close(fd);
            fail("file exceeds Metal buffer limit");
            return 0;
        }
        ASRBuffer *b = [ASRBuffer new];
        if (no_mmap) {
            b->storage = [device newBufferWithLength:bytes options:MTLResourceStorageModeShared];
            if (!b->storage) { close(fd); failed(ASR_OOM, "cannot allocate model buffer"); return 0; }
            // Read straight into unified memory. Darwin limits each read to INT_MAX.
            uint8_t *dst = b->storage.contents;
            size_t left = (size_t)st.st_size;
            while (left) {
                ssize_t n = read(fd, dst, MIN(left, (size_t)INT_MAX));
                if (n < 0 && errno == EINTR) continue;
                if (n <= 0) {
                    int err = errno;
                    close(fd);
                    fail(n < 0 ? strerror(err) : "short read of model weights");
                    return 0;
                }
                left -= (size_t)n;
                dst += n;
            }
            close(fd);
        } else {
            // Share clean file pages with Metal. Wiring private mappings for
            // the first dispatch costs tens of milliseconds on large models.
            void *base = mmap(NULL, bytes, PROT_READ, MAP_SHARED, fd, 0);
            int err = errno;
            close(fd);
            if (base == MAP_FAILED) { fail(strerror(err)); return 0; }
            b->storage = [device newBufferWithBytesNoCopy:base length:bytes
                options:MTLResourceStorageModeShared
                deallocator:^(void *ptr, NSUInteger size) { munmap(ptr, size); }];
            if (!b->storage) {
                munmap(base, bytes);
                fail("cannot map file into Metal buffer");
                return 0;
            }
        }
        b->read_only = true;
        b->residency_lock = OS_UNFAIR_LOCK_INIT;
        atomic_init(&b->residency_touched_ns, 0);
        *file_len = b->length = st.st_size;
        return keep(b);
    }
}

static bool residency_allowed(ASRBuffer *b) {
    if (!b->read_only || !b->storage) return false;
    id<MTLDevice> dev = b->storage.device;
    uint64_t limit = dev.recommendedMaxWorkingSetSize;
    if (!limit) return false;
    if (b->storage.length > limit / 4) return false;
    if (dev.currentAllocatedSize > limit / 2) return false;
    return true;
}

static void residency_tick(ASRBuffer *b) {
    os_unfair_lock_lock(&b->residency_lock);
    if (!b->residency || !b->residency_active) {
        if (b->residency_timer) {
            dispatch_source_cancel(b->residency_timer);
            b->residency_timer = nil;
        }
        os_unfair_lock_unlock(&b->residency_lock);
        return;
    }
    uint64_t now = uptime_ns();
    uint64_t last = atomic_load_explicit(&b->residency_touched_ns, memory_order_acquire);
    if (!residency_allowed(b) || last == 0 || (now >= last && now - last >= RESIDENCY_IDLE_TIMEOUT_NS)) {
        [b->residency endResidency];
        b->residency_active = false;
        atomic_store_explicit(&b->residency_touched_ns, 0, memory_order_release);
        if (b->residency_timer) {
            dispatch_source_cancel(b->residency_timer);
            b->residency_timer = nil;
        }
    } else {
        [b->residency requestResidency];
    }
    os_unfair_lock_unlock(&b->residency_lock);
}

static void touch_residency(ASRBuffer *b, bool force_request) {
    if (!b || !b->read_only) return;
    uint64_t now = uptime_ns();
    uint64_t prev = atomic_load_explicit(&b->residency_touched_ns, memory_order_acquire);
    if (!force_request && prev != 0 && now >= prev && now - prev < RESIDENCY_TOUCH_DEBOUNCE_NS) return;
    os_unfair_lock_lock(&b->residency_lock);
    if (!residency_allowed(b)) {
        os_unfair_lock_unlock(&b->residency_lock);
        return;
    }
    if (!b->residency) {
        MTLResidencySetDescriptor *desc = [MTLResidencySetDescriptor new];
        desc.initialCapacity = 1;
        b->residency = [b->storage.device newResidencySetWithDescriptor:desc error:NULL];
        if (!b->residency) {
            os_unfair_lock_unlock(&b->residency_lock);
            return;
        }
        [b->residency addAllocation:b->storage];
        [b->residency commit];
    }
    [b->residency requestResidency];
    b->residency_active = true;
    atomic_store_explicit(&b->residency_touched_ns, now, memory_order_release);
    if (!b->residency_timer) {
        dispatch_source_t timer = dispatch_source_create(
            DISPATCH_SOURCE_TYPE_TIMER, 0, 0, residency_queue());
        __weak ASRBuffer *weak = b;
        dispatch_source_set_timer(
            timer,
            dispatch_time(DISPATCH_TIME_NOW, (int64_t)RESIDENCY_KEEPALIVE_NS),
            RESIDENCY_KEEPALIVE_NS,
            RESIDENCY_KEEPALIVE_NS / 10);
        dispatch_source_set_event_handler(timer, ^{
            @autoreleasepool {
                ASRBuffer *strong = weak;
                if (!strong) return;
                residency_tick(strong);
            }
        });
        b->residency_timer = timer;
        dispatch_resume(timer);
    }
    os_unfair_lock_unlock(&b->residency_lock);
}

// Residency is a hint and a device that declines it can still bind the buffer
// as usual. Safe to call from both Blood sessions and C ABI callers.
void asr_prepare(uint64_t raw) {
    @autoreleasepool {
        touch_residency(OBJ(ASRBuffer, raw), true);
    }
}

uint64_t asr_buffer(uint64_t gpu, uint64_t bytes, int32_t scratch) {
    @autoreleasepool {
        id<MTLDevice> device = OBJ(ASRGpu, gpu)->queue.device;
        if (!bytes || bytes > device.maxBufferLength) { fail("invalid Metal buffer size"); return 0; }
        ASRBuffer *b = [ASRBuffer new];
        // Check out one spare per model, dropping undersized storage before
        // allocating its replacement. Oversize requests are never retained.
        if (scratch) {
            ASRGpu *g = OBJ(ASRGpu, gpu);
            if (bytes <= 80 * 1024 * 1024) b->owner = g;
            @synchronized (g) {
                if (g->scratch.length >= bytes) b->storage = g->scratch;
                g->scratch = nil;
            }
        }
        if (!b->storage) {
            b->storage = [device newBufferWithLength:bytes options:MTLResourceStorageModeShared];
        }
        if (!b->storage) { failed(ASR_OOM, "Metal buffer allocation failed"); return 0; }
        b->length = bytes;
        return keep(b);
    }
}

static bool fits(ASRBuffer *b, uint64_t off, size_t bytes) {
    return off <= b->length && bytes <= b->length - off;
}

int32_t asr_read(uint64_t raw, uint64_t off, uint8_t *dst, size_t len) {
    ASRBuffer *b = OBJ(ASRBuffer, raw);
    if (!fits(b, off, len)) return fail("Metal read out of bounds");
    if (len) memcpy(dst, (const uint8_t *)b->storage.contents + off, len);
    return 0;
}

int32_t asr_write(uint64_t raw, uint64_t off, const uint8_t *src, size_t len) {
    ASRBuffer *b = OBJ(ASRBuffer, raw);
    if (b->read_only) return fail("cannot write to model weights");
    if (!fits(b, off, len)) return fail("Metal write out of bounds");
    if (len) memcpy((uint8_t *)b->storage.contents + off, src, len);
    return 0;
}

int32_t asr_read_f32(uint64_t raw, uint64_t off, float *dst, size_t n) {
    return asr_read(raw, off, (uint8_t *)dst, n * sizeof(float));
}

int32_t asr_write_f32(uint64_t raw, uint64_t off, const float *src, size_t n) {
    return asr_write(raw, off, (const uint8_t *)src, n * sizeof(float));
}

// C clients install a run-scoped callback on the synchronous caller's thread.
// Poll before encoding any more work. The asynchronous Blood session uses
// its own stop flag and never calls back into its client from this thread.
static _Thread_local bool (*abort_callback)(void *);
static _Thread_local void *abort_data;

void asr_set_abort_callback(bool (*cb)(void *), void *user_data) {
    abort_callback = cb;
    abort_data = user_data;
}

// Work on the CPU polls between steps instead.
bool asr_aborted(void) { return abort_callback && abort_callback(abort_data); }

static uint64_t start_batch(uint64_t gpu, bool concurrent) {
    if (asr_aborted()) {
        failed(ASR_CANCELLED, "cancelled");
        return 0;
    }
    @autoreleasepool {
        ASRBatch *b = [ASRBatch new];
        b->gpu = OBJ(ASRGpu, gpu);
        // Retain bound resources through completion, even if Blood frees a temporary
        // after encoding its last use. Overlapping dispatches use explicit barriers.
        b->commands = [b->gpu->queue commandBuffer];
        b->parallel = concurrent;
        b->encoder = [b->commands computeCommandEncoderWithDispatchType:concurrent ? MTLDispatchTypeConcurrent : MTLDispatchTypeSerial];
        if (!b->encoder) { fail("cannot create Metal compute encoder"); return 0; }
        return keep(b);
    }
}

uint64_t asr_begin(uint64_t gpu) { return start_batch(gpu, false); }
uint64_t asr_overlap(uint64_t gpu) { return start_batch(gpu, true); }
void asr_independent(uint64_t enc) { OBJ(ASRBatch, enc)->barrier = false; }

static ASRPipeline *pipeline(ASRGpu *g, NSString *name) {
    @synchronized (g) {
        ASRPipeline *p = g->pipelines[name];
        if (p) return p;
        id<MTLFunction> fn = [g->library newFunctionWithName:name];
        if (!fn) { fail([@"unknown Metal kernel " stringByAppendingString:name].UTF8String); return nil; }
        NSError *error = nil;
        MTLComputePipelineReflection *info = nil;
        p = [ASRPipeline new];
        p->state = [g->queue.device newComputePipelineStateWithFunction:fn
            options:MTLPipelineOptionBindingInfo reflection:&info error:&error];
        if (!p->state) { fail(error.localizedDescription.UTF8String ?: "cannot create Metal pipeline"); return nil; }
        for (id<MTLBinding> binding in info.bindings) {
            if (binding.type != MTLBindingTypeBuffer) continue;
            id<MTLBufferBinding> buf = (id<MTLBufferBinding>)binding;
            NSUInteger i = buf.index;
            if (i >= 31) { fail("invalid Metal buffer index"); return nil; }
            p->count = MAX(p->count, i + 1);
            p->alignment[i] = MAX(buf.bufferAlignment, 1);
            p->size[i] = MAX(buf.bufferDataSize, 1);
            if (buf.access != MTLBindingAccessReadOnly) p->writes |= 1u << i;
        }
        g->pipelines[name] = p;
        return p;
    }
}

static int32_t encode(ASRBatch *b, NSString *name, const View *views, size_t count,
                      const uint32_t *args, size_t words, const uint32_t *groups, const uint32_t *threads) {
    if (!b->encoder) return fail("Metal batch already submitted");
    ASRPipeline *p = pipeline(b->gpu, name);
    if (!p) return -1;
    if (count > 31 || count + (words != 0) != p->count || words > 1024 ||
        (words && (words * 4 < p->size[count] || (p->writes & (1u << count))))) {
        return fail([@"invalid arguments for " stringByAppendingString:name].UTF8String);
    }
    NSUInteger limit = p->state.maxTotalThreadsPerThreadgroup;
    for (size_t i = 0; i < 3; ++i) {
        if (!threads[i] || threads[i] > limit || !groups[i] || groups[i] > UINT32_MAX / threads[i])
            return fail("invalid Metal dispatch dimensions");
        limit /= threads[i];
    }
    for (size_t i = 0; i < count; ++i) {
        ASRBuffer *buf = OBJ(ASRBuffer, views[i].raw);
        if (!p->alignment[i] || views[i].off % p->alignment[i] || !fits(buf, views[i].off, p->size[i]) ||
            (buf->read_only && (p->writes & (1u << i)))) {
            return fail([@"invalid buffer binding for " stringByAppendingString:name].UTF8String);
        }
    }
    if (b->barrier) [b->encoder memoryBarrierWithScope:MTLBarrierScopeBuffers];
    b->barrier = b->parallel;
    [b->encoder setComputePipelineState:p->state];
    for (size_t i = 0; i < count; ++i) {
        ASRBuffer *buf = OBJ(ASRBuffer, views[i].raw);
        if (buf->read_only) {
            if (!b->weights) b->weights = buf;
            else if (b->weights != buf) touch_residency(buf, false);
        }
        [b->encoder setBuffer:buf->storage offset:views[i].off atIndex:i];
    }
    if (words) [b->encoder setBytes:args length:words * 4 atIndex:count];
    [b->encoder dispatchThreadgroups:MTLSizeMake(groups[0], groups[1], groups[2])
              threadsPerThreadgroup:MTLSizeMake(threads[0], threads[1], threads[2])];
    return 0;
}

int32_t asr_dispatch(uint64_t enc, const uint8_t *name, size_t len, const View *views, size_t count,
                     const uint32_t *args, size_t words, const uint32_t *groups, const uint32_t *threads) {
    @autoreleasepool {
        if (!len || memchr(name, 0, len)) return fail("invalid Metal kernel name");
        NSString *key = [[NSString alloc] initWithBytes:name length:len encoding:NSUTF8StringEncoding];
        return encode(OBJ(ASRBatch, enc), key, views, count, args, words, groups, threads);
    }
}

static bool matrix_fits(View v, size_t rows, size_t stride) {
    ASRBuffer *b = OBJ(ASRBuffer, v.raw);
    return v.off <= b->length && rows <= (b->length - v.off) / stride;
}

// After matrix_fits, both ends are bounded by their buffers' byte lengths.
static bool overlap(View a, size_t bytes_a, View b, size_t bytes_b) {
    return a.raw == b.raw && a.off < b.off + bytes_b && b.off < a.off + bytes_a;
}

int32_t asr_matmul(uint64_t enc, const View *w, uint32_t kind, const View *x, const View *y,
                   uint32_t k, uint32_t n, uint32_t m) {
    @autoreleasepool {
        if (!k || !n || !m || (kind == 8 && k % 32)) return fail("invalid matrix dimensions");
        if (kind != 0 && kind != 1 && kind != 8) return fail("unsupported matrix type");
        size_t stride = kind == 8 ? (size_t)(k / 32) * 34 : (size_t)k * (kind == 1 ? 2 : 4);
        size_t x_stride = (size_t)k * 4, y_stride = (size_t)n * 4;
        if (!matrix_fits(*w, n, stride) || !matrix_fits(*x, m, x_stride) ||
            !matrix_fits(*y, m, y_stride) || w->off % (kind == 0 ? 4 : 2))
            return fail("invalid matrix buffer range or alignment");
        if (overlap(*y, m * y_stride, *w, n * stride) || overlap(*y, m * y_stride, *x, m * x_stride))
            return fail("matrix output overlaps input");
        View views[] = {*w, *x, *y};
        uint32_t args[] = {k, n, m};
        uint32_t cols = 2, rows = 1, lanes = 128;
        NSString *key;
        // Match the reference's reduction order. Short batches split K in
        // float. Larger ones round both operands to half, accumulating in float.
        uint32_t min_rows = kind == 8 ? 2 : kind == 1 ? 3 : 6;
        uint32_t step = kind == 8 && m <= 8 ? 32 : 64;
        if (m >= min_rows && m <= 16 && k % step == 0) {
            rows = cols = 8;
            lanes = n <= 64 ? 1024 : n <= 6144 ? 512 : 256;
            while (lanes / 32 > k / step) lanes /= 2;
            if (kind == 8 && lanes == 512) {
                // Specialize the common 16-way K split without changing its reduction.
                key = m <= 8 ? @"small_q8_block_16" : @"small_q8_16";
                if (m > 8) cols = 16;
            } else {
                key = kind == 8 ? (m <= 8 ? @"small_q8_block" : @"small_q8") : kind == 1 ? @"small_f16" : @"small_f32";
            }
        } else if (m > 8 && k >= 32) {
            key = kind == 8 ? @"mm_q8" : kind == 1 ? @"mm_f16" : @"mm_f32";
            rows = 32;
            cols = 64;
            // Taller tiles amortize weight loads across encoder frames.
            // On narrower products keep enough groups to fill the GPU and
            // avoid padding an extra half tile at the end.
            const bool samePadding = (m - 1) % 64 >= 32;
            if (kind == 1 && k % 32) {
                key = @"mm_f16_tail";
            } else if (kind != 0 && m >= 512 && (n >= 2048 || (m >= 768 && samePadding))) {
                key = kind == 8 ? @"mm_q8_64" : @"mm_f16_64";
                rows = 64;
            }
            // A Conformer window can leave most of a 32-row tile empty.
            // Favor fewer padded rows, keeping the smaller tiles for short
            // inputs or wide outputs where more parallel groups pay off.
            if (kind == 8 && m > 16 && m <= 8 * 40) {
                const uint32_t p32 = (m + 31) / 32 * 32;
                const uint32_t p24 = (m + 23) / 24 * 24;
                const uint32_t p40 = (m + 39) / 40 * 40;
                if (m > 6 * 24 && n <= 2048 && p40 < p32 && p40 < p24) {
                    key = @"mm_q8_40";
                    rows = 40;
                } else if (p24 < p32) {
                    key = @"mm_q8_24";
                    rows = 24;
                } else if (m <= 6 * 24 && p32 - m >= 16) {
                    key = @"mm_q8_16";
                    rows = 16;
                }
            }
        } else if (kind == 8 && m == 1 && k <= 512) {
            key = @"mv_q8_512";
            cols = 8;
        } else {
            key = kind == 8 ? @"mv_q8" : kind == 1 ? @"mv_f16" : @"mv_f32";
            if (kind != 8 && m > 1 && k % 128 == 0) lanes = m == 2 && k % 256 == 0 ? 32 : 16;
        }
        uint32_t groups[] = {1 + (n - 1) / cols, 1 + (m - 1) / rows, 1};
        uint32_t threads[] = {lanes, 1, 1};
        return encode(OBJ(ASRBatch, enc), key, views, 3, args, 3, groups, threads);
    }
}

uint64_t asr_commit(uint64_t enc) {
    @autoreleasepool {
        ASRBatch *b = OBJ(ASRBatch, enc);
        if (!b->encoder) { fail("Metal batch already submitted"); return 0; }
        [b->encoder endEncoding];
        b->encoder = nil;
        // Submit first. The bounded residency hint can wire the mapped
        // weights while the queue starts this batch.
        [b->commands commit];
        if (b->weights) touch_residency(b->weights, false);
        // The encoder's caller may discard its handle before the wait.
        return keep(b);
    }
}

int32_t asr_wait(uint64_t pending, Span *span) {
    @autoreleasepool {
        ASRBatch *b = (__bridge_transfer ASRBatch *)(void *)pending;
        id<MTLCommandBuffer> commands = b->commands;
        [commands waitUntilCompleted];
        if (commands.status != MTLCommandBufferStatusCompleted)
            return fail(commands.error.localizedDescription.UTF8String ?: "Metal command buffer failed");
        if (b->weights) touch_residency(b->weights, false);
        span->start_ns = (uint64_t)(commands.GPUStartTime * 1e9);
        span->end_ns = (uint64_t)(commands.GPUEndTime * 1e9);
        if (b->gpu->log_times)
            fprintf(stderr, "gpu_interval %.9f %.9f\n", commands.GPUStartTime, commands.GPUEndTime);
        return 0;
    }
}

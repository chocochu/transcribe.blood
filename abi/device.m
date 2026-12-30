#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <sys/stat.h>
#include "internal.h"

// ASR uses the system default Metal device. Silero runs on the CPU and
// can be loaded without probing the Metal driver.
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_once_t initialize = PTHREAD_ONCE_INIT;
static pthread_once_t parse_env = PTHREAD_ONCE_INIT;
static uint32_t env_mask = TRANSCRIBE_BACKEND_MASK_ALL;
static uint32_t allowed = TRANSCRIBE_BACKEND_MASK_ALL;
static bool fixed;
static id<MTLDevice> gpu;
static struct transcribe_device {
    char description[256];
} device, cpu = { "Silero VAD (CPU)" };

static void read_mask(void) {
    static const struct { const char *name; uint32_t bit; } names[] = {
        {"cpu", TRANSCRIBE_BACKEND_MASK_CPU}, {"metal", TRANSCRIBE_BACKEND_MASK_METAL},
        {"vulkan", TRANSCRIBE_BACKEND_MASK_VULKAN}, {"cuda", TRANSCRIBE_BACKEND_MASK_CUDA},
        {"rocm", TRANSCRIBE_BACKEND_MASK_ROCM}, {"other", TRANSCRIBE_BACKEND_MASK_OTHER},
        {"all", TRANSCRIBE_BACKEND_MASK_ALL},
    };
    const char *env = getenv("TRANSCRIBE_BACKENDS");
    if (env && *env) {
        uint32_t requested = 0;
        while (*env) {
            env += strspn(env, ", \t");
            size_t n = strcspn(env, ", \t");
            for (size_t i = 0; i < sizeof names / sizeof *names; ++i) {
                if (strlen(names[i].name) == n && !strncasecmp(names[i].name, env, n))
                    requested |= names[i].bit;
            }
            env += n;
        }
        env_mask = requested;
    }
}

static uint32_t effective(uint32_t mask) {
    pthread_once(&parse_env, read_mask);
    return (mask & env_mask) | TRANSCRIBE_BACKEND_MASK_CPU;
}

uint32_t transcribe_allowed_backends(void) {
    pthread_mutex_lock(&lock);
    uint32_t mask = fixed ? allowed : effective(allowed);
    pthread_mutex_unlock(&lock);
    return mask;
}

// Fix the process mask on a CPU-only query too, without starting Metal.
static uint32_t register_backends(void) {
    pthread_mutex_lock(&lock);
    if (!fixed) {
        allowed = effective(allowed);
        fixed = true;
    }
    pthread_mutex_unlock(&lock);
    return allowed;
}

transcribe_device_t cpu_device(void) {
    register_backends();
    return &cpu;
}

const char *device_backend_name(transcribe_device_t d) {
    if (d == &cpu) return "CPU";
    if (d == &device && d == transcribe_device_get(0)) return "MTL0";
    return "";
}

Status select_gpu_device(transcribe_backend_request backend, transcribe_device_t requested,
                         transcribe_device_t *out) {
    bool metal = backend == TRANSCRIBE_BACKEND_AUTO || backend == TRANSCRIBE_BACKEND_METAL;
    if (requested && (!metal || requested == cpu_device() || requested != transcribe_device_get(0)))
        return TRANSCRIBE_ERR_INVALID_ARG;
    if (!metal || !transcribe_backend_available(TRANSCRIBE_BACKEND_METAL))
        return TRANSCRIBE_ERR_BACKEND;
    *out = transcribe_device_get(0);
    return TRANSCRIBE_OK;
}

static void discover(void) {
    if (!(register_backends() & TRANSCRIBE_BACKEND_MASK_METAL)) return;
    @autoreleasepool {
        gpu = MTLCreateSystemDefaultDevice();
        if (gpu) strlcpy(device.description, gpu.name.UTF8String, sizeof device.description);
    }
}

int transcribe_device_count(void) {
    pthread_once(&initialize, discover);
    return gpu ? 2 : 1;
}

transcribe_device_t transcribe_device_get(int index) {
    int n = transcribe_device_count();
    if (index < 0 || index >= n) return NULL;
    return index == n - 1 ? &cpu : &device;
}

bool transcribe_backend_available(transcribe_backend_request request) {
    if (request == TRANSCRIBE_BACKEND_CPU || request == TRANSCRIBE_BACKEND_CPU_ACCEL ||
        request == TRANSCRIBE_BACKEND_AUTO) {
        register_backends();
        return true;
    }
    if (request != TRANSCRIBE_BACKEND_METAL) return false;
    pthread_once(&initialize, discover);
    return gpu != nil;
}

Status transcribe_device_get_info(transcribe_device_t d, struct transcribe_device_info *out) {
    CHECK(out, kind);
    if (d == &cpu) {
        struct transcribe_device_info info = {
            .name = "CPU", .kind = "cpu", .description = cpu.description,
            .device_type = TRANSCRIBE_DEVICE_TYPE_CPU,
        };
        WRITE(out, info);
        return TRANSCRIBE_OK;
    }
    if (d != &device || d != transcribe_device_get(0)) return TRANSCRIBE_ERR_INVALID_ARG;
    uint64_t total = gpu.recommendedMaxWorkingSetSize, used = gpu.currentAllocatedSize;
    struct transcribe_device_info info = {
        .name = "MTL0", .kind = "metal", .description = d->description,
        .device_type = gpu.hasUnifiedMemory ? TRANSCRIBE_DEVICE_TYPE_IGPU : TRANSCRIBE_DEVICE_TYPE_GPU,
        .memory_total = total, .memory_free = used < total ? total - used : 0,
    };
    WRITE(out, info);
    return TRANSCRIBE_OK;
}

Status transcribe_init_backends(const char *dir) {
    if (!dir || !*dir) return TRANSCRIBE_ERR_INVALID_ARG;
    struct stat st;
    if (stat(dir, &st) != 0 || !S_ISDIR(st.st_mode)) return TRANSCRIBE_ERR_FILE_NOT_FOUND;
    return transcribe_device_count() ? TRANSCRIBE_OK : TRANSCRIBE_ERR_BACKEND;
}

Status transcribe_init_backends_default(void) {
    // No loadable backend modules.
    return TRANSCRIBE_OK;
}

Status transcribe_init_backends_ex(const struct transcribe_backend_init_params *params) {
    if (params) CHECK(params, allowed_backends);
    uint32_t mask = effective(params ? params->allowed_backends : TRANSCRIBE_BACKEND_MASK_ALL);
    pthread_mutex_lock(&lock);
    bool conflict = fixed && allowed != mask;
    if (!fixed) {
        allowed = mask;
        fixed = true;
    }
    pthread_mutex_unlock(&lock);
    if (conflict) return TRANSCRIBE_ERR_BACKEND;
    if (params && params->artifact_dir) return transcribe_init_backends(params->artifact_dir);
    return transcribe_device_count() ? TRANSCRIBE_OK : TRANSCRIBE_ERR_BACKEND;
}

#include "internal.h"

// Backend policy, directory checks and GPU probing live in Blood (device.blood).
// This file owns only the process-lifetime opaque device handles and synchronization.
static tb_mutex_t lock = TB_MUTEX_INIT;
static tb_once_t initialize = TB_ONCE_INIT;
static tb_once_t parse_env = TB_ONCE_INIT;
static tb_once_t query_supported = TB_ONCE_INIT;
// Fail closed to CPU-only if Blood runtime entry or env parsing fails.
static uint32_t env_mask = TRANSCRIBE_BACKEND_MASK_CPU;
static uint32_t supported_gpu_mask = 0;
static uint32_t allowed = TRANSCRIBE_BACKEND_MASK_ALL;
static bool fixed;

struct transcribe_device {
    transcribe_backend_request backend;
    uint32_t mask;
    transcribe_device_type type;
    char name[32];
    char kind[32];
    char description[256];
};

static struct transcribe_device gpu_dev;
static bool has_gpu;
static struct transcribe_device cpu = {
    .backend = TRANSCRIBE_BACKEND_CPU,
    .mask = TRANSCRIBE_BACKEND_MASK_CPU,
    .type = TRANSCRIBE_DEVICE_TYPE_CPU,
    .name = "CPU",
    .kind = "cpu",
    .description = "Silero VAD (CPU)",
};

static void read_mask(void) {
    if (blood_thread_enter()) return;
    uint32_t mask = tb_backends_env_mask();
    if (!blood_last_trap_code()) env_mask = mask;
    blood_thread_leave();
}

static void read_supported_gpu(void) {
    if (blood_thread_enter()) return;
    uint32_t mask = tb_supported_gpu_backends();
    if (!blood_last_trap_code()) supported_gpu_mask = mask;
    blood_thread_leave();
}

static uint32_t gpu_backend_mask(transcribe_backend_request request) {
    switch (request) {
        case TRANSCRIBE_BACKEND_METAL: return TRANSCRIBE_BACKEND_MASK_METAL;
        case TRANSCRIBE_BACKEND_VULKAN: return TRANSCRIBE_BACKEND_MASK_VULKAN;
        case TRANSCRIBE_BACKEND_CUDA: return TRANSCRIBE_BACKEND_MASK_CUDA;
        case TRANSCRIBE_BACKEND_ROCM: return TRANSCRIBE_BACKEND_MASK_ROCM;
        default: return 0;
    }
}

static bool gpu_backend_supported(transcribe_backend_request request) {
    tb_call_once(&query_supported, read_supported_gpu);
    if (request == TRANSCRIBE_BACKEND_AUTO) return supported_gpu_mask != 0;
    uint32_t bit = gpu_backend_mask(request);
    return bit != 0 && (supported_gpu_mask & bit) != 0;
}

static uint32_t effective(uint32_t mask) {
    tb_call_once(&parse_env, read_mask);
    return (mask & env_mask) | TRANSCRIBE_BACKEND_MASK_CPU;
}

uint32_t transcribe_allowed_backends(void) {
    if (!tb_mutex_lock(&lock)) return TRANSCRIBE_BACKEND_MASK_CPU;
    uint32_t mask = fixed ? allowed : effective(allowed);
    tb_mutex_unlock(&lock);
    return mask;
}

// Fix the process mask on a CPU-only query too, without probing any GPU driver.
static uint32_t register_backends(void) {
    if (!tb_mutex_lock(&lock)) return TRANSCRIBE_BACKEND_MASK_CPU;
    if (!fixed) {
        allowed = effective(allowed);
        fixed = true;
    }
    uint32_t mask = allowed;
    tb_mutex_unlock(&lock);
    return mask;
}

transcribe_device_t cpu_device(void) {
    register_backends();
    return &cpu;
}

static bool probe_gpu(uint32_t mask, uint8_t *name, size_t name_cap, uint8_t *kind, size_t kind_cap,
                      uint8_t *desc, size_t desc_cap, transcribe_ffi_GpuDeviceInfo *info) {
    if (blood_thread_enter()) return false;
    bool ok = tb_gpu_device(mask, name, name_cap, kind, kind_cap, desc, desc_cap, info);
    if (blood_last_trap_code()) ok = false;
    blood_thread_leave();
    return ok;
}

static void discover(void) {
    uint32_t mask = register_backends();
    transcribe_ffi_GpuDeviceInfo info = {0};
    if (!probe_gpu(mask, (uint8_t *)gpu_dev.name, sizeof gpu_dev.name - 1,
                   (uint8_t *)gpu_dev.kind, sizeof gpu_dev.kind - 1,
                   (uint8_t *)gpu_dev.description, sizeof gpu_dev.description - 1, &info)) {
        return;
    }
    gpu_dev.name[info.name_len] = 0;
    gpu_dev.kind[info.kind_len] = 0;
    gpu_dev.description[info.desc_len] = 0;
    gpu_dev.backend = (transcribe_backend_request)info.backend_request;
    gpu_dev.mask = info.backend_mask;
    gpu_dev.type = info.unified_memory ? TRANSCRIBE_DEVICE_TYPE_IGPU : TRANSCRIBE_DEVICE_TYPE_GPU;
    has_gpu = true;
}

const char *device_backend_name(transcribe_device_t d) {
    if (d == &cpu) return cpu.name;
    if (d == &gpu_dev && has_gpu) return gpu_dev.name;
    return "";
}

Status select_gpu_device(transcribe_backend_request backend, transcribe_device_t requested,
                         transcribe_device_t *out) {
    // Reject CPU-only or uncompiled GPU requests before touching any GPU driver.
    if (!gpu_backend_supported(backend)) {
        return requested ? TRANSCRIBE_ERR_INVALID_ARG : TRANSCRIBE_ERR_BACKEND;
    }
    tb_call_once(&initialize, discover);
    bool match = has_gpu && (backend == TRANSCRIBE_BACKEND_AUTO || backend == gpu_dev.backend);
    if (requested && (!match || requested != &gpu_dev)) return TRANSCRIBE_ERR_INVALID_ARG;
    if (!match) return TRANSCRIBE_ERR_BACKEND;
    *out = &gpu_dev;
    return TRANSCRIBE_OK;
}

int transcribe_device_count(void) {
    tb_call_once(&initialize, discover);
    return has_gpu ? 2 : 1;
}

transcribe_device_t transcribe_device_get(int index) {
    int n = transcribe_device_count();
    if (index < 0 || index >= n) return NULL;
    return index == n - 1 ? &cpu : &gpu_dev;
}

bool transcribe_backend_available(transcribe_backend_request request) {
    if (request == TRANSCRIBE_BACKEND_CPU || request == TRANSCRIBE_BACKEND_CPU_ACCEL ||
        request == TRANSCRIBE_BACKEND_AUTO) {
        register_backends();
        return true;
    }
    if (!gpu_backend_supported(request)) return false;
    tb_call_once(&initialize, discover);
    return has_gpu && request == gpu_dev.backend;
}

Status transcribe_device_get_info(transcribe_device_t d, struct transcribe_device_info *out) {
    CHECK(out, kind);
    if (d == &cpu) {
        struct transcribe_device_info info = {
            .name = cpu.name, .kind = cpu.kind, .description = cpu.description,
            .device_type = cpu.type,
        };
        WRITE(out, info);
        return TRANSCRIBE_OK;
    }
    if (d != &gpu_dev || d != transcribe_device_get(0)) return TRANSCRIBE_ERR_INVALID_ARG;
    transcribe_ffi_GpuDeviceInfo live = {0};
    uint8_t name_buf[1], kind_buf[1], desc_buf[1];
    if (!probe_gpu(register_backends(), name_buf, 0, kind_buf, 0, desc_buf, 0, &live)) {
        return TRANSCRIBE_ERR_BACKEND;
    }
    struct transcribe_device_info info = {
        .name = gpu_dev.name, .kind = gpu_dev.kind, .description = gpu_dev.description,
        .device_type = gpu_dev.type,
        .memory_total = live.memory_total, .memory_free = live.memory_free,
    };
    WRITE(out, info);
    return TRANSCRIBE_OK;
}

Status transcribe_init_backends(const char *dir) {
    if (!dir || !*dir) return TRANSCRIBE_ERR_INVALID_ARG;
    if (blood_thread_enter()) return TRANSCRIBE_ERR_BACKEND;
    bool ok = tb_is_dir((const uint8_t *)dir, strlen(dir));
    if (blood_last_trap_code()) ok = false;
    blood_thread_leave();
    if (!ok) return TRANSCRIBE_ERR_FILE_NOT_FOUND;
    return transcribe_device_count() ? TRANSCRIBE_OK : TRANSCRIBE_ERR_BACKEND;
}

Status transcribe_init_backends_default(void) {
    // No loadable backend modules.
    return TRANSCRIBE_OK;
}

Status transcribe_init_backends_ex(const struct transcribe_backend_init_params *params) {
    if (params) CHECK(params, allowed_backends);
    uint32_t mask = effective(params ? params->allowed_backends : TRANSCRIBE_BACKEND_MASK_ALL);
    if (!tb_mutex_lock(&lock)) return TRANSCRIBE_ERR_BACKEND;
    bool conflict = fixed && allowed != mask;
    if (!fixed) {
        allowed = mask;
        fixed = true;
    }
    tb_mutex_unlock(&lock);
    if (conflict) return TRANSCRIBE_ERR_BACKEND;
    if (params && params->artifact_dir) return transcribe_init_backends(params->artifact_dir);
    return transcribe_device_count() ? TRANSCRIBE_OK : TRANSCRIBE_ERR_BACKEND;
}

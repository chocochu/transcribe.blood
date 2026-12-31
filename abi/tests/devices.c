// Exercise backend mask narrowing and lazy GPU probing without initializing a GPU.
#include "../internal.h"
#include <assert.h>

// A GPU backend that this platform's library never has.
#ifdef __linux__
#define FOREIGN_BACKEND TRANSCRIBE_BACKEND_METAL
#else
#define FOREIGN_BACKEND TRANSCRIBE_BACKEND_CUDA
#endif

int main(int argc, char **argv) {
    const char *mode = argc > 1 ? argv[1] : "lazy";
    if (!strcmp(mode, "lazy")) {
        // Unsupported backend queries and explicit CPU requests for GPU models must
        // neither probe the GPU nor freeze the process backend mask.
        assert(!transcribe_backend_available(TRANSCRIBE_BACKEND_VULKAN));
        assert(!transcribe_backend_available(FOREIGN_BACKEND));
        assert(!transcribe_backend_available(TRANSCRIBE_BACKEND_ROCM));
        assert(!transcribe_backend_available((transcribe_backend_request)999));

        transcribe_device_t dev = NULL;
        assert(select_gpu_device(TRANSCRIBE_BACKEND_CPU, NULL, &dev) == TRANSCRIBE_ERR_BACKEND);
        assert(select_gpu_device(TRANSCRIBE_BACKEND_CPU_ACCEL, NULL, &dev) == TRANSCRIBE_ERR_BACKEND);
        assert(select_gpu_device(TRANSCRIBE_BACKEND_CPU, (transcribe_device_t)(uintptr_t)1, &dev) ==
               TRANSCRIBE_ERR_INVALID_ARG);
        assert(select_gpu_device(TRANSCRIBE_BACKEND_VULKAN, NULL, &dev) == TRANSCRIBE_ERR_BACKEND);
        assert(dev == NULL);

        // Rejecting a GPU backend request for a CPU-only model must not freeze the process mask either.
        if (argc > 2) {
            struct transcribe_model_load_params lp;
            transcribe_model_load_params_init(&lp);
            lp.backend = TRANSCRIBE_BACKEND_CUDA;
            Model *m = NULL;
            assert(transcribe_model_load_file(argv[2], &lp, &m) == TRANSCRIBE_ERR_BACKEND);
            assert(m == NULL);
            lp.backend = TRANSCRIBE_BACKEND_METAL;
            assert(transcribe_model_load_file(argv[2], &lp, &m) == TRANSCRIBE_ERR_BACKEND);
            assert(m == NULL);
            lp.device = (transcribe_device_t)(uintptr_t)1;
            assert(transcribe_model_load_file(argv[2], &lp, &m) == TRANSCRIBE_ERR_INVALID_ARG);
            assert(m == NULL);
        }

        // Because nothing above fixed the mask, narrowing to CPU still succeeds.
        struct transcribe_backend_init_params params;
        transcribe_backend_init_params_init(&params);
        params.allowed_backends = TRANSCRIBE_BACKEND_MASK_CPU;
        assert(transcribe_init_backends_ex(&params) == TRANSCRIBE_OK);
        assert(transcribe_allowed_backends() == TRANSCRIBE_BACKEND_MASK_CPU);
        assert(transcribe_device_count() == 1);
        assert(!transcribe_backend_available(TRANSCRIBE_BACKEND_METAL));
        assert(!transcribe_backend_available(TRANSCRIBE_BACKEND_CUDA));
    } else if (!strcmp(mode, "malformed-env")) {
        // Non-UTF-8 tokens in TRANSCRIBE_BACKENDS must narrow to CPU, never widen to ALL.
        assert(transcribe_allowed_backends() == TRANSCRIBE_BACKEND_MASK_CPU);
        assert(!transcribe_backend_available(TRANSCRIBE_BACKEND_METAL));
        assert(!transcribe_backend_available(TRANSCRIBE_BACKEND_CUDA));
        assert(transcribe_device_count() == 1);
    } else if (!strcmp(mode, "malformed-metal")) {
        // Valid tokens beside non-UTF-8 bytes are still parsed without widening to ALL.
        assert(transcribe_allowed_backends() == (TRANSCRIBE_BACKEND_MASK_CPU | TRANSCRIBE_BACKEND_MASK_METAL));
    } else if (!strcmp(mode, "empty-env")) {
        // An empty TRANSCRIBE_BACKENDS value leaves all backends allowed.
        assert(transcribe_allowed_backends() == TRANSCRIBE_BACKEND_MASK_ALL);
    } else {
        assert(0 && "unknown mode");
    }
    return 0;
}

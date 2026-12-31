// Linked directly against the finished Linux library, as an app would be.
// The app's own CUDA context must stay current. Pass a model to run it too.
#include <assert.h>
#include <dlfcn.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <transcribe.h>

#ifndef TRANSCRIBE_EXPECT_CUDA
#define TRANSCRIBE_EXPECT_CUDA 1
#endif

typedef struct CUctx_st *CUcontext;
enum { COMPUTE_CAPABILITY_MAJOR = 75, COMPUTE_CAPABILITY_MINOR = 76 };

int main(int argc, char **argv) {
    assert(*transcribe_version());
    void *cuda = dlopen("libcuda.so.1", RTLD_NOW);
    if (!cuda) { puts("No NVIDIA driver. Only linking was checked."); return 0; }
    int (*init)(unsigned) = dlsym(cuda, "cuInit");
    int (*get_dev)(int *, int) = dlsym(cuda, "cuDeviceGet");
    int (*get_attr)(int *, int, int) = dlsym(cuda, "cuDeviceGetAttribute");
    int (*create)(CUcontext *, unsigned, int) = dlsym(cuda, "cuCtxCreate_v2");
    int (*current)(CUcontext *) = dlsym(cuda, "cuCtxGetCurrent");
    assert(init && get_dev && get_attr && create && current);
    int dev = 0;
    CUcontext own = NULL, now = NULL;
    if (init(0) || get_dev(&dev, 0) || create(&own, 0, dev)) {
        puts("No usable NVIDIA GPU. Only linking was checked.");
        return 0;
    }

    int major = 0, minor = 0;
    bool supported = !get_attr(&major, COMPUTE_CAPABILITY_MAJOR, dev) &&
                     !get_attr(&minor, COMPUTE_CAPABILITY_MINOR, dev) &&
                     major * 10 + minor >= 75;

    struct transcribe_device_info info;
    transcribe_device_info_init(&info);
    assert(transcribe_device_get_info(transcribe_device_get(0), &info) == TRANSCRIBE_OK);
    assert(!current(&now) && now == own);

    if (!TRANSCRIBE_EXPECT_CUDA || !supported) {
        assert(argc <= 1); // Running a CUDA model requires embedded kernels and compute capability 7.5+.
        assert(!strcmp(info.kind, "cpu"));
        printf("CPU-only %s; verified CPU enumeration and CUDA context preservation.\n",
               !TRANSCRIBE_EXPECT_CUDA ? "build (no kernels.fatbin)" : "fallback (GPU below compute capability 7.5)");
        return 0;
    }

    assert(!strcmp(info.kind, "cuda") && info.memory_total); // Not the CPU, which would prove nothing.
    if (argc > 1) {
        struct transcribe_model_load_params load;
        transcribe_model_load_params_init(&load);
        load.backend = TRANSCRIBE_BACKEND_CUDA;
        struct transcribe_model *model = NULL;
        struct transcribe_session *session = NULL;
        assert(transcribe_model_load_file(argv[1], &load, &model) == TRANSCRIBE_OK);
        assert(!current(&now) && now == own);
        assert(transcribe_session_init(model, NULL, &session) == TRANSCRIBE_OK);
        static float silence[16000];
        struct transcribe_run_params run;
        transcribe_run_params_init(&run);
        assert(transcribe_run(session, silence, 16000, &run) == TRANSCRIBE_OK);
        assert(!current(&now) && now == own);
        transcribe_session_free(session);
        transcribe_model_free(model);
        assert(!current(&now) && now == own);
    }
    printf("The app's CUDA context stayed current%s.\n", argc > 1 ? " while a model ran" : "");
}

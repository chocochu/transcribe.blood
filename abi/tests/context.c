// Linked directly against the finished Linux library, as an app would be.
// The app's own CUDA context must stay current. Pass a model to run it too.
#include <assert.h>
#include <dlfcn.h>
#include <stdio.h>
#include <string.h>
#include <transcribe.h>

typedef struct CUctx_st *CUcontext;

int main(int argc, char **argv) {
    assert(*transcribe_version());
    void *cuda = dlopen("libcuda.so.1", RTLD_NOW);
    if (!cuda) { puts("No NVIDIA driver. Only linking was checked."); return 0; }
    int (*init)(unsigned) = dlsym(cuda, "cuInit");
    int (*create)(CUcontext *, unsigned, int) = dlsym(cuda, "cuCtxCreate_v2");
    int (*current)(CUcontext *) = dlsym(cuda, "cuCtxGetCurrent");
    assert(init && create && current);
    CUcontext own = NULL, now = NULL;
    if (init(0) || create(&own, 0, 0)) { puts("No usable NVIDIA GPU. Only linking was checked."); return 0; }

    struct transcribe_device_info info;
    transcribe_device_info_init(&info);
    assert(transcribe_device_get_info(transcribe_device_get(0), &info) == TRANSCRIBE_OK);
    assert(!strcmp(info.kind, "cuda") && info.memory_total); // Not the CPU, which would prove nothing.
    assert(!current(&now) && now == own);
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

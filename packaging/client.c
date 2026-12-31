// Link once against libtranscribe v0.6.0. Check the actual image the loader chose on every run.
#include <transcribe/extensions.h>
#include <stdio.h>
#include <string.h>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <stdlib.h>
#include <windows.h>

static int check_image(const char *expected_arg, char *loaded, size_t cap) {
    HMODULE mod = NULL;
    char expected[MAX_PATH];
    if (!GetModuleHandleExA(
            GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
            (LPCSTR)(uintptr_t)transcribe_version,
            &mod) ||
        !GetModuleFileNameA(mod, loaded, (DWORD)cap) ||
        !_fullpath(expected, expected_arg, sizeof expected) ||
        _stricmp(loaded, expected) != 0) {
        return 0;
    }
    return 1;
}
#else
#include <dlfcn.h>
#include <sys/stat.h>

static int check_image(const char *expected_arg, char *loaded, size_t cap) {
    Dl_info image;
    struct stat actual, expected;
    if (!dladdr((void *)transcribe_version, &image) || !image.dli_fname ||
        stat(image.dli_fname, &actual) || stat(expected_arg, &expected) ||
        actual.st_dev != expected.st_dev || actual.st_ino != expected.st_ino) {
        return 0;
    }
    snprintf(loaded, cap, "%s", image.dli_fname);
    return 1;
}
#endif

int main(int argc, char **argv) {
    char loaded[4096];
    if (argc != 2 || !check_image(argv[1], loaded, sizeof loaded)) {
        fputs("Unexpected libtranscribe image\n", stderr);
        return 1;
    }

    const char *version = transcribe_version();
    const char *commit = transcribe_version_commit();
    struct transcribe_run_params params;
    if (!version || strcmp(version, TRANSCRIBE_VERSION) || !commit || !*commit ||
        transcribe_abi_struct_size(TRANSCRIBE_ABI_RUN_PARAMS) != sizeof(params) ||
        transcribe_abi_struct_align(TRANSCRIBE_ABI_RUN_PARAMS) != _Alignof(struct transcribe_run_params)) {
        fputs("Incompatible version or run parameters\n", stderr);
        return 1;
    }
    transcribe_run_params_init(&params);
    if (params.struct_size != sizeof(params)) return 1;
    printf("Loaded %s (%s) from %s\n", version, commit, loaded);
    return 0;
}

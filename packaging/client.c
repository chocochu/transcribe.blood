// Link once against stock v0.6.0. Check the actual image dyld chose on every run.
#include <transcribe/extensions.h>
#include <dlfcn.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>

int main(int argc, char **argv) {
    Dl_info image;
    struct stat actual, expected;
    if (argc != 2 || !dladdr((void *)transcribe_version, &image) ||
        stat(image.dli_fname, &actual) || stat(argv[1], &expected) ||
        actual.st_dev != expected.st_dev || actual.st_ino != expected.st_ino) {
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
    printf("Loaded %s (%s) from %s\n", version, commit, image.dli_fname);
    return 0;
}

// Reuse the stock C calls made by our Blood reference client. Time from
// the first submission of a complete recording, with no preview or pacing.
#include "../latency/reference/bridge.c"
#include <inttypes.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>

static void check(int status) {
    if (status != TRANSCRIBE_OK) {
        fprintf(stderr, "transcribe: %s (%d)\n", transcribe_status_string(status), status);
        exit(1);
    }
}

static uint64_t now(void) { return clock_gettime_nsec_np(CLOCK_UPTIME_RAW); }

int main(int argc, char **argv) {
    if (argc != 4) return 2;
    alarm(1200); // Bound a stalled load or request, including the wait for the next input.
    setbuf(stdout, NULL); // Deliver each complete record before the next request.
    bool stream = strcmp(argv[3], "stream") == 0;
    tb_quiet();
    info m;
    uint64_t handle;
    check(tb_load(argv[1], &m));
    struct transcribe_model *model = (void *)(uintptr_t)m.handle;
    check(tb_open(model, &handle));
    decoder *d = (void *)(uintptr_t)handle;
    printf("%s %s\n", transcribe_version(), transcribe_version_commit());

    // A little-endian u32 sample count followed by mono f32 PCM. Keep I/O,
    // transcript serialization and measurement bookkeeping outside the timer.
    uint32_t n;
    while (fread(&n, sizeof n, 1, stdin) == 1) {
        alarm(1200); // A complete corpus can take longer than one request's deadline.
        if (!n || n > m.max_samples) return 2;
        float *pcm = malloc(sizeof(float) * n);
        if (!pcm || fread(pcm, sizeof(float), n, stdin) != n) return 2;
        uint64_t cpu = clock_gettime_nsec_np(CLOCK_PROCESS_CPUTIME_ID);
        uint64_t start = now(), release = start;
        int status = TRANSCRIBE_OK;
        if (stream) {
            check(tb_begin(d, argv[2], 160));
            for (size_t pos = 0; pos < n; pos += 320)
                check(tb_feed(d, pcm + pos, n - pos < 320 ? n - pos : 320));
            release = now();
            check(tb_flush(d));
        } else {
            status = tb_run(d, pcm, n, argv[2]);
            // Both terminal conditions preserve a readable, incomplete transcript.
            if (status != TRANSCRIBE_ERR_OUTPUT_TRUNCATED && status != TRANSCRIBE_ERR_OUTPUT_REPETITION)
                check(status);
        }
        const char *text = tb_text(d);
        uint64_t end = now();
        cpu = clock_gettime_nsec_np(CLOCK_PROCESS_CPUTIME_ID) - cpu;
        struct rusage usage;
        if (!text || getrusage(RUSAGE_SELF, &usage) != 0) return 2;
#ifdef __linux__
        usage.ru_maxrss *= 1024; // Reported in KiB there.
#endif
        const char *lang = tb_detected(d);
        struct transcribe_timings t;
        transcribe_timings_init(&t);
        check(transcribe_get_timings(d->session, &t));
        printf("%u %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 " %ld %.6f %.6f %.6f %s %d %zu\n",
               n, start, release, end, cpu, usage.ru_maxrss, t.mel_ms, t.encode_ms, t.decode_ms,
               lang && *lang ? lang : "-", status, strlen(text));
        fwrite(text, 1, strlen(text), stdout);
        free(pcm);
    }
    tb_close(d);
    transcribe_model_free(model);
    return ferror(stdin) || ferror(stdout);
}

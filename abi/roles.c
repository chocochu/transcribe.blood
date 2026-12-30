#include "internal.h"

// No session can be created for the remaining unsupported roles.
// Keep the header's null-session sentinels and size checks usable by bindings.
#define UNSUPPORTED_ROLE(role, info_field) \
    typedef struct transcribe_##role##_session role##_session; \
    Status transcribe_##role##_get_info(const Model *model, struct transcribe_##role##_info *out) { \
        if (!model) return TRANSCRIBE_ERR_INVALID_ARG; \
        CHECK(out, info_field); \
        return TRANSCRIBE_ERR_UNSUPPORTED_ROLE; \
    } \
    Status transcribe_##role##_session_init(Model *model, const struct transcribe_##role##_session_params *, \
                                            role##_session **out) { \
        if (!out) return TRANSCRIBE_ERR_INVALID_ARG; \
        *out = NULL; \
        return model ? TRANSCRIBE_ERR_UNSUPPORTED_ROLE : TRANSCRIBE_ERR_INVALID_ARG; \
    } \
    void transcribe_##role##_session_free(role##_session *) {} \
    void transcribe_##role##_set_abort_callback(role##_session *, transcribe_abort_callback, void *) {} \
    Status transcribe_##role##_run(role##_session *s, const float *, int, const struct transcribe_##role##_params *) { \
        return s ? TRANSCRIBE_ERR_UNSUPPORTED_ROLE : TRANSCRIBE_ERR_INVALID_ARG; \
    } \
    Status transcribe_##role##_get_result(const role##_session *s, struct transcribe_##role##_result *out) { \
        return s && out ? TRANSCRIBE_ERR_UNSUPPORTED_ROLE : TRANSCRIBE_ERR_INVALID_ARG; \
    } \
    Status transcribe_##role##_get_timings(const role##_session *s, Timings *out) { \
        return s && out ? TRANSCRIBE_ERR_UNSUPPORTED_ROLE : TRANSCRIBE_ERR_INVALID_ARG; \
    }

UNSUPPORTED_ROLE(diarize, max_speakers)
UNSUPPORTED_ROLE(langid, max_audio_ms)
UNSUPPORTED_ROLE(turn, threshold)

#define UNSUPPORTED_STREAM(role) \
    Status transcribe_##role##_stream_feed(role##_session *s, const float *, int) { \
        return s ? TRANSCRIBE_ERR_UNSUPPORTED_ROLE : TRANSCRIBE_ERR_INVALID_ARG; \
    } \
    Status transcribe_##role##_stream_flush(role##_session *s) { \
        return s ? TRANSCRIBE_ERR_UNSUPPORTED_ROLE : TRANSCRIBE_ERR_INVALID_ARG; \
    } \
    void transcribe_##role##_stream_reset(role##_session *) {}

UNSUPPORTED_STREAM(diarize)
UNSUPPORTED_STREAM(turn)

Status transcribe_diarize_stream_begin(diarize_session *s, const struct transcribe_diarize_params *) {
    return s ? TRANSCRIBE_ERR_UNSUPPORTED_ROLE : TRANSCRIBE_ERR_INVALID_ARG;
}

int transcribe_diarize_n_segments(const diarize_session *) { return 0; }

Status transcribe_diarize_get_segment(const diarize_session *, int, struct transcribe_speaker_segment *out) {
    return transcribe_get_speaker_segment(NULL, 0, out);
}

const char *transcribe_langid_label_code(const Model *, int32_t) { return NULL; }
const char *transcribe_langid_label_name(const Model *, int32_t) { return NULL; }
int32_t transcribe_langid_label_index(const Model *, const char *) { return -1; }

Status transcribe_langid_get_candidate(const langid_session *, int, struct transcribe_langid_candidate *out) {
    CHECK(out, logit);
    struct transcribe_langid_candidate empty = {0};
    WRITE(out, empty);
    return TRANSCRIBE_OK;
}

const float *transcribe_turn_probs(const turn_session *) { return NULL; }
const float *transcribe_turn_speech_probs(const turn_session *) { return NULL; }

Status transcribe_turn_stream_feed_batch(turn_session *const *sessions, const float *const *pcm,
                                         const int *counts, int n) {
    return sessions && pcm && counts && n > 0 && sessions[0] ? TRANSCRIBE_ERR_UNSUPPORTED_ROLE
                                                            : TRANSCRIBE_ERR_INVALID_ARG;
}

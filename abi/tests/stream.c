// TRANSCRIBE_ABI_TESTS=1 bash abi/build.sh <output>
// Exercise the private publication step without loading a model or GPU.
#include "../stream.c"
#include <assert.h>

int main(void) {
    struct transcribe_token tokens[] = {{.text = " Hello"}, {.text = "  world"}, {.text = "!"}};
    Result snapshot = {0}, next = {.text = "Hello world!", .n_tokens = 3, .tokens = tokens};
    Session session = {.results = &snapshot, .count = 1, .stream = {.state = TRANSCRIBE_STREAM_ACTIVE, .chunk = 1280}};
    struct transcribe_stream_text text;
    transcribe_stream_text_init(&text);
    Update update = {0};

    // Stock drops one leading boundary, then compares against normalized text.
    assert(!publish(&session, &next, 1280, false, &update));
    assert(!transcribe_stream_get_text(&session, &text));
    assert(text.raw_tentative_start_bytes == 6);
    assert(!strcmp(text.committed_text, "Hello "));
    assert(!strcmp(text.tentative_text, "world!"));
    assert(update.committed_changed && update.tentative_changed);

    update = (Update){0};
    assert(!publish(&session, &(Result){0}, 0, true, &update));
    assert(!transcribe_stream_get_text(&session, &text));
    assert(!strcmp(text.committed_text, "Hello world!"));
    assert(!*text.tentative_text && update.committed_changed && update.tentative_changed);
    assert(!transcribe_n_segments(&session) && !transcribe_n_words(&session));
}

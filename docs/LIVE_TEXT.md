# Show live text in an app

The C library can return text while someone is still speaking, with Parakeet Unified, Qwen3-ASR or TinyASR. It uses the `transcribe_stream_*` calls from transcribe.cpp v0.6.0. For Blood apps, see [live transcription](../README.md#live-transcription).

## Example

Run this on a background thread. `transcribe_stream_feed` waits for the model whenever a new preview is due.

```c
struct transcribe_run_params run;
transcribe_run_params_init(&run);
run.language = "en";  // Required for a TinyASR pack with several languages
transcribe_stream_begin(session, &run, NULL);

while (recording) {
    int n = read_microphone(pcm);  // 16 kHz mono float, 20 ms at a time works well
    struct transcribe_stream_update update;
    transcribe_stream_update_init(&update);
    transcribe_stream_feed(session, pcm, n, &update);
    if (update.result_changed) {
        struct transcribe_stream_text text;
        transcribe_stream_text_init(&text);
        transcribe_stream_get_text(session, &text);
        show(text.committed_text, text.tentative_text);  // Replace the line
    }
}
transcribe_stream_finalize(session, NULL);
save(transcribe_full_text(session));
```

Check the status each call returns. If one fails, call `transcribe_stream_reset` before starting again. The same call discards a recording.

## Display and save

- **Replace the line on every update.** Each update holds the whole text so far, so appending would repeat words.
- **Show `tentative_text` in gray.** It can change with the next update. `committed_text` only grows.
- **Copy both strings before passing them to the UI thread.** The next stream call on that session invalidates them.
- **Save `transcribe_full_text` after finalizing.** It includes corrections that `committed_text` can't show.
- **Check `transcribe_was_truncated` after finalizing.** Qwen stops adding text when a recording outgrows its context, and keeps the text it had.
- **Check for speech before using Qwen's text.** It can invent a sentence when a recording has only room noise. [Silero VAD](../native/silero/README.md) detects speech.

## What each model does

| | Parakeet Unified | Qwen3-ASR | TinyASR |
| --- | --- | --- | --- |
| **Each preview** | Adds to the text | Rereads the whole recording | Rereads the open sentence |
| **Commits** | New text as it arrives | Words that three previews in a row agree on | Finished sentences |
| **Can correct committed text** | No | Yes, in `transcribe_full_text` | No |
| **Least new audio between previews** | Set by its stream options | 400 ms | 40 ms |
| **Times in live text** | Tokens | None | None |

Previews slow down when the model needs more time, so Qwen’s get further apart in long recordings. In a 40-second dictation on an M4 Pro, the longest `transcribe_stream_feed` call took 0.54 s with Qwen and 0.09 s with TinyASR.

Set the language when you know it. Qwen can guess wrong from the first second of speech, and those words can stay in `committed_text`.

## Choose when text is committed

Pass a `transcribe_stream_params` to `transcribe_stream_begin`. With `TRANSCRIBE_STREAM_COMMIT_ON_FINALIZE`, all text stays tentative until the end. With Qwen, a higher `stable_prefix_agreement_n` commits later and makes corrections less likely.

Use `supports_streaming` from `transcribe_model_get_capabilities` to check a model. transcribe.cpp v0.6.0 reports false for Qwen, so an app that supports both libraries needs this check.

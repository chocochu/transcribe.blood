# Silero voice detection

Use Silero when a silent key press or typing could produce an unwanted transcript.
It runs in Blood on one CPU thread. With the filter on, Qwen and Parakeet Unified
wait for speech before starting recognition. Once they hear speech, they receive
the **whole recording**, including the beginning and any pauses. A recording
without detected speech produces no previews and one empty final.

## Try it

Build the [CLI from source](../../README.md#transcribe-a-wav), then download the
[Silero v6.2 F32 GGUF](https://huggingface.co/handy-computer/silero-vad-v6.2-gguf/resolve/a9b2d61c20ae4ddf3644edb34969e8185a485448/silero-vad-v6.2-F32.gguf)
(1.24 MB) as `vad.gguf`. The CLI expects a 16 kHz mono WAV.

```sh
curl -fL -o vad.gguf \
  https://huggingface.co/handy-computer/silero-vad-v6.2-gguf/resolve/a9b2d61c20ae4ddf3644edb34969e8185a485448/silero-vad-v6.2-F32.gguf
./transcribe -m qwen.gguf -l yue --live --vad vad.gguf recording.wav
./transcribe -m unified.gguf --live --vad vad.gguf english.wav
```

The filter is opt-in. Omit `--vad` for the original live behavior. Offline
transcription and direct stream flushing stay unfiltered. A background
speaker can pass the filter. Very short or quiet speech can be lost. For
example, the default settings rejected 11 of 7,060 short WenetSpeech-Yue
clips, including five previously correct transcripts. See the
[speech and silence checks](../../bench/results/accuracy.md#what-gets-through-and-what-gets-lost).

## Embed it

In the [Blood session example](../../README.md#embed-in-blood), supply the
checkpoint when opening the session. Use the usual `.Live` calls. The worker
checks new audio at preview time and processes any remaining samples at release.
The caller can discard the GGUF bytes once the session is open.

```blood
let vad = std.sys.Fs.read("vad.gguf")?
let session = model.session(.Some(vad.view_of()))?
defer transcribe.Session.close(move session)
let _ = session.begin("auto", .Live)?
session.feed(pcm)?
let result = session.finish([])?
```

For detection alone, depend on the `silero` package. Use 16 kHz mono f32
samples. Each score covers 512 samples (32 ms). Segment offsets are in
samples, with an inclusive start and exclusive end.

```blood
let detector = silero.Model.parse(std.sys.Fs.read("vad.gguf")?)?
let result = detector.run(pcm)?
let has_speech = !result.segments.is_empty()
```

`Model.run` accepts optional [segmentation settings](segments.blood). The
defaults require more than 250 ms of speech. For incremental probabilities,
keep a `silero.Stream.new()` per recording. Call
`stream.process(detector, chunk, .Feed) { false }?` for each packet and
`stream.process(detector, [], .Flush) { false }?` at the end. The callback
can return true to cancel. Flushing scores a partial frame once and resets
the stream. Only whole-clip runs return segments.

C and Python clients can load the detector separately using the v0.6.0
[VAD API](https://github.com/handy-computer/transcribe.cpp/blob/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/include/transcribe/vad.h).
Choose `auto` or `cpu` for Silero. The GPU recognizers use Metal on macOS or CUDA on Linux, and TinyASR runs on the CPU.
Loading a detector does not change any other model's sessions.

## Verify against transcribe.cpp

After [Phase 0 setup](../../bench/shared/README.md#reproduce-phase-0), run
from the project root. The first Python process saves stock scores and
boundaries. The second compares the Blood library on the same audio. Both
also compare 20 ms packets with whole-clip inference.

```sh
blood --frozen test native/silero src cmd --release
bash abi/build.sh .native/bin/libtranscribe.dylib
run=$(mktemp -d)
python3.13 -B bench/tools/accuracy/vad.py "$run/reference.jsonl"
python3.13 -B bench/tools/accuracy/vad.py "$run/reference.jsonl" --candidate .native/bin/libtranscribe.dylib
python3.13 -B bench/tools/compatibility/abi/check.py .native/bin/libtranscribe.dylib --models vad --backend cpu
```

Use the same `--suite` for both processes to check a different corpus.
For [real-time replay](../../bench/tools/latency/replay/README.md#how-to-read-a-replay),
build `nativebench.main` as `.native/bin/replay` and run
`python3.13 -B bench/tools/latency/replay/replay.py --native --vad live`. Compare with a
second run without `--vad`. Keep first-preview and final latency separate.

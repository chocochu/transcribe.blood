# Benchmarks

**[transcribe.blood 0.4.0 vs four other engines](results/offline-sprint.md)** · [0.3.0 to 0.4.0 improvements and trade-offs](results/0.4.0.md)

Each file answers one question about a speech engine. They all take the same options and save the same kind of results.

| File | Question |
| --- | --- |
| [parity.py](parity.py) | Does it return exactly the same output as transcribe.cpp? |
| [compatibility.py](compatibility.py) | Can existing apps switch to it without changes? |
| [latency.py](latency.py) | How long is the wait after speech ends? |
| [throughput.py](throughput.py) | How fast is a complete recording transcribed? |
| [accuracy.py](accuracy.py) | How many mistakes are there against human transcripts? |

- **[bench.toml](bench.toml)** lists the engines, models, datasets, metrics and saved runs.
- **[METRICS.md](METRICS.md)** explains every number and how to read it.
- **[core](core)** holds the code they share.

## Set up (macOS, Apple Silicon)

The general setup below targets Apple Silicon Macs with Python 3.11+, Ninja, FFmpeg and `uv`. For Linux with an NVIDIA GPU, follow [CUDA on Linux](cuda/README.md) instead (which builds `.native/bin/libtranscribe.so` and runs `compare.py`, `parity.py`, and the Linux ABI + C/Python `compatibility.py` checks). [Build the CLI from source](../README.md#build-from-source) first. Then, from the repository root:

```sh
bash bench/shared/setup.sh
python3 -B bench/tools/parity/tdt/fixtures.py
python3 -B bench/tools/parity/whisper/fixtures.py
bash bench/tools/latency/replay/build.sh
MACOSX_DEPLOYMENT_TARGET="$(sw_vers -productVersion)" \
    blood --frozen build reference.play.main --release -o .bench/cpp/bin/replay
```

The `full` compatibility suite also swaps the library under real apps. Building those needs Node 22+, Rust 1.82+ and Xcode:

```sh
bash bench/tools/compatibility/bindings/build.sh .bench/cpp/apps
```

Everything these download or build stays out of Git in two folders. `.native` holds your Blood builds, and `.bench` holds the rest:

| `.bench` | Contents |
| --- | --- |
| `models` | Every model file |
| `datasets` | Downloaded and prepared recordings |
| `cpp` | transcribe.cpp v0.6.0, its builds and the apps built on it |
| `references` | C++ output you capture yourself |
| `results` | One folder for each run |

[paths.py](shared/paths.py) defines these for the scripts. Everything except `references` and `results` can be downloaded or built again.

## Run

Rebuild after each change. `latency.py` uses the second program (macOS only), and everything else uses the library (`.native/bin/libtranscribe.so` on Linux).

```sh
bash abi/build.sh .native/bin/libtranscribe.dylib
blood --frozen build nativebench.main --release -o .native/bin/replay
```

A run combines engines, models and datasets. Without options it’s the `quick` suite.

```sh
python3 -B bench/latency.py                                                      # the quick suite
python3 -B bench/latency.py --suite full                                         # another saved run
python3 -B bench/accuracy.py --engine blood --model whisper --data test-clean    # one engine, one model, one dataset
python3 -B bench/throughput.py --engine blood --engine old/libtranscribe.dylib   # two builds
python3 -B bench/accuracy.py --model hk17 --data ~/my-recordings --language yue  # your own recordings
```

| Option | Effect |
| --- | --- |
| `--suite NAME` | Start from a saved run in bench.toml |
| `--engine NAME` | Replace its engines. One gets plain measurements. With more, the first is compared with each of the others. Pass or fail checks test each one separately |
| `--model NAME` | Replace its models |
| `--data NAME` | Replace its datasets. Needs `--model` |
| `--language CODE` | Say what is spoken in a folder of your own |
| `--limit N` | Use only the first N recordings, to try a setup. Not for saved parity results, which always check every case |
| `--rounds N` | Repeat every recording N times, in latency and throughput |
| `--metric NAME` | Show other metrics |
| `--out FOLDER` | Save the results in this new folder |
| `--from FOLDER` | Report saved results again. Nothing runs |

Repeat `--engine`, `--model`, `--data` or `--metric` to give more than one. `compatibility.py` has fixed checks, so it takes only `--suite`, `--engine`, `--out` and `--from`.

### When a command fails

A slower result never does. These do:

- a failed check
- different text, language or status in parity, latency or throughput
- output cut short in throughput
- accuracy where the first engine makes clearly more mistakes, or where nothing could be scored
- anything skipped, such as a model you haven’t downloaded. Only a `quick` suite without `--model` may skip something and still pass

Between runtimes that load different model files, different text and more mistakes are only reported.

### Results

They go to a dated folder in `.bench/results`:

- **`result.json`** holds the setup, the metrics, and what was `skipped` or `failed`. `complete` is false if the run stopped early or skipped anything. It says nothing about passing.
- **`trials.jsonl`** holds one line for each measurement, saved as it happens.
- **`<check>.log`** holds the whole output of a pass or fail check. With several engines, the name ends in the engine’s position, such as `interface-2.log`.

Metrics are computed from the measurements, so `--from` can show one you hadn’t asked for. It fails if the saved run failed or stopped early, and leaves out anything unfinished.

| In each line | Meaning |
| --- | --- |
| `run`, `engine`, `id`, `round` | Which model and dataset, engine, recording and repeat |
| `seconds` | Length of the recording |
| `ms` | The time measured, in milliseconds |
| `last_ms` | With streaming models, the part of `ms` after the last piece of audio |
| `previews` | In latency, how many partial results appeared |
| `text`, `language`, `status` | The answer. A status other than 0 means it was cut short |
| `reference`, `units`, `errors`, `wrong`, `missing`, `extra` | In accuracy, the human transcript and its score |
| `passed`, `took` | For a check, its result and how many seconds it ran |

Run `full` suites before publishing. For accuracy that downloads several gigabytes and takes hours.

## Extend

Edit [bench.toml](bench.toml). A combination that can’t work is refused before anything runs.

| To add | Do this |
| --- | --- |
| A saved run | Add `[suites.<benchmark>.<name>]` with engines, runs and, if needed, rounds and metrics |
| A percentile | Add it to a list under `[metrics]`, such as `"p99"` or `"p99.9"` |
| Another metric | Add one line to `METRICS` in [core/metrics.py](core/metrics.py), a row to METRICS.md and its name under `[metrics]` |
| Your recordings | Add `[datasets.<name>]` with a path and language. The folder needs a `transcripts.tsv` with one `file name<TAB>transcript` line for each recording |
| A model | Add `[models.<name>]` with its files and the languages you test it on, in codes it accepts |
| A Blood or transcribe.cpp build | Add `[engines.<name>]` with a `library`, and a `replay` program for latency |
| Another runtime | Add `[engines.<name>]` with a `command` and the `models` it can run, as below |
| A benchmark | Copy [accuracy.py](accuracy.py). Yield one row for each measurement, then add its metrics, comparison and suites |

Check changes with `python3 -B bench/test_bench.py`. It uses made-up engines, so it needs no models or GPU.

### Another runtime

Accuracy and throughput can run any program that reads and writes one JSON object per line. Describe it in bench.toml:

```toml
[engines.other]
command = ["python3", "path/to/adapter.py"]
models = { whisper = "the name it loads that model by" }
```

Then compare it with Blood, or leave out `--engine blood` to score it alone:

```sh
python3 -B bench/accuracy.py --engine blood --engine other --model whisper --data test-clean
```

The benchmark starts the program with that model name as its last argument.

1. The program loads the model, warms up and prints `{"ready": true}`.
2. It reads `{"path": "/tmp/0.wav", "language": "en"}`. The audio is mono 16 kHz float WAV. The language is `null` when the model should detect it.
3. It prints `{"text": "Hello.", "ms": 41.7}`. `ms` runs from having the audio in memory to having the final text. It repeats from step 2 until its input closes.

It has ten minutes to load, and ten for each recording. Anything it prints to stderr is shown if it fails. Other runtimes usually load other model files, so the result compares the whole setup.

Parity and compatibility only make sense for a transcribe.cpp replacement. Latency needs a live program with the same output as [the replay client](tools/latency/replay/README.md).

## Supporting tools

The benchmarks build on these. They also answer narrower questions on their own.

| Folder | Contents |
| --- | --- |
| [shared](shared/README.md) | Test recordings, scoring and the transcribe.cpp setup |
| [tools/parity](tools/parity) | Deeper checks for [Qwen](tools/parity/qwen/README.md), [Unified](tools/parity/unified/README.md), [TDT](tools/parity/tdt/README.md) and [Whisper](tools/parity/whisper/README.md) |
| [tools/compatibility](tools/compatibility) | [C API](tools/compatibility/abi/README.md), [C and Python swap](tools/compatibility/swap/README.md), [TypeScript, Rust and Swift](tools/compatibility/bindings/README.md) |
| [tools/latency](tools/latency) | [Live replay](tools/latency/replay/README.md), [dictation studies](tools/latency/dictation/README.md), and the [Blood](tools/latency/native) and [C++](tools/latency/reference) programs |
| [tools/throughput](tools/throughput/README.md) | The C timing client and GPU-time runs |
| [tools/accuracy](tools/accuracy/README.md) | Public collections, silence and voice detection |
| [results](results/README.md) | Published numbers and their data |

# transcribe.blood website

A [Bloody](https://bloodydocs.com/docs/) site. Build it from the project checkout with [Blood 0.0.28](https://github.com/anomalyco/blood/releases/tag/v0.0.28), Git and `wasm-ld` (also bundled with Rust).

Build from the repository root, then run the site tests and start the local server.

```sh
bash site/build.sh
cd site
blood --frozen test
target/pages dev
```

[Bloody’s dev server](https://bloodydocs.com/docs/reference/cli#dev) updates Markdown and public assets on save. Run `bash site/build.sh` from the root and restart the server after changing Blood code, the embedded transcript, benchmark data or downloads. Pass an origin, such as `bash site/build.sh https://example.com`, for canonical links and the sitemap.

- [content](content) holds the docs and sidebar. Use [Bloody components](https://bloodydocs.com/docs/ui/components) in Markdown.
- [parts](parts) holds the install commands that the quick start and install pages share. The homepage has its own copy in [home.blood](pages/home.blood).
- [pages](pages) sets up the site, the product homepage, the [bars on the benchmark overview](pages/highlights.blood) and the [results tables](pages/results.blood). It writes the tables to `target/results`, and pages take them in with `::include`.
- [home](home) runs the homepage controls, audio and animations in WebAssembly. [browser.js](public/home/browser.js) connects it to the DOM, audio, Canvas and WebGL.
- [voice](voice) supplies the words, timings and spectrogram rendering. After editing [voice_pixels.blood](voice/voice_pixels.blood), regenerate `voice_shader.blood` with SerumUI’s `shade` tool.
- [links](links) handles old bookmarks in WebAssembly. [The browser loader](public/browser.js) passes in the address and applies the redirect.
- [grid](grid) runs as a Bloody live view. The [SerumUI components](serumui) come from [f3f95c4](https://github.com/rishabhx29/serumui/tree/f3f95c4) with local adjustments for the grid, tabs, badge and empty state.

## Deployment

[Vercel](../vercel.json) builds [transcribe-blood.chocology.dev](https://transcribe-blood.chocology.dev/) from `main`. While a [release](../packaging/README.md) is being packaged, the new version in the release notes is ahead of the published Scoop version. Vercel skips those builds until the release workflow updates Scoop on `main`. Once the versions match, ordinary pushes deploy as usual. [The Linux build script](vercel.sh) publishes only `site/out` after the site tests pass.

When changing the [Blood version](workspace.blood), update the Linux x86-64 archive checksum in [vercel.sh](vercel.sh) from the release’s `SHA256SUMS.txt`.

## Site content

- The grid, family pages, overview and homepage figure read the [downloadable table](../bench/results/benchmarks.tsv) at build time. Group entries by test and model, in engine column order. Each group starts with transcribe.blood. Use one version per engine in the table. The three-file LibriSpeech subset appears on the overview and family pages but does not count again in the grid or win total. The summaries at the top of these pages are written by hand, so check them after changing the results. Describe a new test in [results.blood](pages/results.blood) and name it in [rows.blood](grid/rows.blood). Run `python3 -B -m unittest discover -s bench/results` to check the [trial calculations](../bench/results/offline-sprint.md#trial-data). Engine labels refer to the [tested commits](../bench/results/offline-sprint.md#method).
- Use `?metric=error&dataset=FLEURS` or `?model=Qwen3-ASR` on `/benchmarks/compare/` to open a filtered table. The [grid](grid/benchmarks.blood) accepts a model name or family, a corpus or test ID, and `speed`, `error`, `memory` or `wait`.
- The [upgrade page](content/benchmarks/0.4.0.md) uses the [version comparison](../bench/results/0.4.0.md), [v0.3.0 file trials](../bench/results/files-0.3.0.tsv) and [paired live replays](../bench/results/paired-live.tsv). Each build uses its own defaults.
- The [Qwen3-ASR and Parakeet Unified runs](../bench/results/qwen-unified-0.4.0.tsv) have one transcribe.blood v0.4.0 pass per test and model. Run `python3 -B bench/results/medians.py --qwen-unified` to recompute them. Keep the original transcribe.cpp v0.6.0 measurements and leave unreported metrics blank.
- For the earlier two-engine results, run `python3 -B bench/results/summary.py` at the repository root to check throughput, short-clip timings and error counts without a GPU. The [multilingual Qwen trials](../bench/tools/latency/dictation/qwen-live.tsv) report time from the last audio sample to final text.
- For [full collections](../bench/results/rc-full.tsv), divide total audio seconds by total recognition seconds across both Common Voice passes or all four LibriSpeech passes. Count each recording once for accuracy. The [benchmark guide](../bench/results/README.md#reading-the-samples) explains which figures require the local logs.
- For [dictation](../bench/results/rc-live.tsv), use `blood_ms` and `stock_ms` directly for `live` with `mix` or `en`. Pool all four passes of `hk17` and `unified` for [short-file throughput](../bench/results/rc-api.tsv). Updated Parakeet Unified and TDT rows come from [parakeet-57fe6d9.tsv](../bench/results/parakeet-57fe6d9.tsv), Cohere file rows come from [cohere-whisper-8fb9f66.tsv](../bench/results/cohere-whisper-8fb9f66.tsv), and updated Whisper base file and 20-pair reference rows come from [whisper-0eb0d1e.tsv](../bench/results/whisper-0eb0d1e.tsv). Use unrounded timings for medians and nearest-rank p95, then compare displayed values in the Diff column. [TDT and Whisper](../bench/results/rc-checkpoints.tsv) repeat individual files. [Earlier runs](../bench/results/README.md#earlier-package) use a separate baseline.

## Credits

The [quick start](content/quick-start.md) uses the [English sample](public/voices/english.mp3). See [credits and licenses](content/credits.md).

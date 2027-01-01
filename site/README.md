# transcribe.blood website

A [Bloody](https://bloodydocs.com/docs/) site. Build it from the project checkout with [Blood 0.0.28](https://github.com/anomalyco/blood/releases/tag/v0.0.28), Git and `wasm-ld` (also bundled with Rust).

```sh
bash site/build.sh dev   # shows the site while you write
bash site/build.sh       # writes it to site/out
(cd site && blood --frozen test)
```

Pass an origin, such as `bash site/build.sh https://example.com`, for canonical links, the share image and the sitemap.

- [content](content) has the pages in Markdown. `meta.json` orders the sidebar.
- [pages](pages) is the program: [site settings](pages/main.blood), the [home page](pages/home.blood), the [page with all results](pages/results.blood) and the [frame around the benchmark table](pages/table.blood).
- [grid](grid) is the benchmark table, a WebAssembly module. [serumui](serumui) is its data grid, a changed copy of [SerumUI’s](https://serumui.pages.dev/site/#/components/data_grid).
- [replay](replay) has the player and the correction timeline, a second WebAssembly module that runs on [blood-web](https://github.com/anomalyco/blood-web).

## Deployment

[Vercel](../vercel.json) builds [transcribe-blood.chocology.dev](https://transcribe-blood.chocology.dev/) on every push to `main`. It runs [the Linux build script](vercel.sh) from the repository root and publishes only `site/out` after the site tests pass. Other branches skip deployment.

When changing the [Blood version](workspace.blood), update the Linux x86-64 archive checksum in [vercel.sh](vercel.sh) from the release’s `SHA256SUMS.txt`.

## Site content

- The benchmark table, the page with all results and the homepage file chart read the [downloadable table](../bench/results/benchmarks.tsv) at build time. Group entries by test and model, in engine column order. Each group starts with transcribe.blood. Keep the first release in the file current and group older builds separately: they are on the page with all results only. Describe a new test in [results.blood](pages/results.blood) and name it in [rows.blood](grid/rows.blood). Run `python3 -B -m unittest discover -s bench/results` to check the [trial calculations](../bench/results/offline-sprint.md#trial-data). Engine labels refer to the [tested commits](../bench/results/offline-sprint.md#method).
- Links such as `/benchmarks/?metric=error&dataset=FLEURS` open the table on a metric and a set of recordings. [frame.html](grid/frame.html) lists the values.
- The [upgrade page](content/benchmarks/0.4.0.md) uses the [version comparison](../bench/results/0.4.0.md), [v0.3.0 file trials](../bench/results/files-0.3.0.tsv) and [paired live replays](../bench/results/paired-live.tsv). Each build uses its own defaults.
- For the earlier two-engine results, run `python3 -B bench/results/summary.py` at the repository root to check throughput, short-clip timings and error counts without a GPU. The [multilingual Qwen trials](../bench/tools/latency/dictation/qwen-live.tsv) report time from the last audio sample to final text.
- For [full collections](../bench/results/rc-full.tsv), divide total audio seconds by total recognition seconds across both Common Voice passes or all four LibriSpeech passes. Count each recording once for accuracy. The [benchmark guide](../bench/results/README.md#reading-the-samples) explains which figures require the local logs.
- For [dictation](../bench/results/rc-live.tsv), use `blood_ms` and `stock_ms` directly for `live` with `mix` or `en`. Pool all four passes of `hk17` and `unified` for [short-file throughput](../bench/results/rc-api.tsv). Updated Parakeet Unified and TDT rows come from [parakeet-57fe6d9.tsv](../bench/results/parakeet-57fe6d9.tsv), Cohere file rows come from [cohere-whisper-8fb9f66.tsv](../bench/results/cohere-whisper-8fb9f66.tsv), and updated Whisper base file and 20-pair reference rows come from [whisper-0eb0d1e.tsv](../bench/results/whisper-0eb0d1e.tsv). Use unrounded timings for medians and nearest-rank p95, then compare displayed values in the Diff column. [TDT and Whisper](../bench/results/rc-checkpoints.tsv) repeat individual files. [Earlier runs](../bench/results/README.md#earlier-package) use a separate baseline.
- The [player](replay/takes.blood) compares two model runs on one English clip. The [correction timeline](replay/revisions.blood) uses the same Qwen run. Each replay follows one offline warmup, with language detection on and Silero off. Timings describe those runs only.
- Keep the scripts and [blood-web license](vendor/LICENSE) on the same revision as the `package.blood` files of `pages` and `replay` (`vendor/blood-boot.min.js` includes a one-line `createElementNS` patch for dynamically created SVG elements). The design draws on [llama.blood](https://github.com/Heman10x-NGU/llama.blood/tree/43d65dd4480de96d230c98014667d6a70b69ea11). The [credits page](content/credits.md) links to its license and all others.

## Credits

The [demo](public/voices/english.mp3) is a trimmed, resampled MP3 of LibriSpeech test-clean `8463-294828-0034`, read by Michele Fry. [LibriSpeech](https://www.openslr.org/12/) © 2014 Vassil Panayotov, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [MIT License](../LICENSE) covers this project’s code. See the [font licenses](public/fonts/OFL.txt) and the vendor notices above for third-party assets.

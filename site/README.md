# transcribe.blood website

Build from the project checkout with [Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26), Git and `wasm-ld` (also bundled with Rust). [blood-web](https://github.com/anomalyco/blood-web) renders the HTML and runs the player and correction timeline from one WebAssembly module. Blood UI supplies the theme, control metrics and slider logic.

```sh
export PATH="$HOME/.blood/bin:$PATH"
bash site/build.sh
(cd site && blood --frozen test)
python3 -m http.server --bind 127.0.0.1 -d site/dist 4173
```

For a site under a prefix, use `bash site/build.sh https://example.com /transcribe`. Supplying an origin enables the share image, canonical links and sitemap.

- [Benchmarks](pages/benchmarks.blood) supplies both pages. Run `python3 -B bench/results/summary.py` at the repository root to check throughput, short-clip timings and error counts without a GPU. The [multilingual Qwen trials](../bench/m4/qwen-live.tsv) report time from release. Only the `short` clips have an estimated speech endpoint.
- For [full collections](../bench/results/rc-full.tsv), divide total audio seconds by total recognition seconds across both Common Voice passes or all four LibriSpeech passes. Count each recording once for accuracy. The [benchmark guide](../bench/results/README.md#reading-the-samples) explains which figures require the local logs.
- For [dictation](../bench/results/rc-live.tsv), use `live` with `mix` or `en`. Add 100 ms only for the estimated speech-end clock. Pool all four passes of `hk17` and `unified` for [short-file throughput](../bench/results/rc-api.tsv). Use unrounded timings for medians and nearest-rank p95, then compare displayed values in the Diff column. [TDT and Whisper](../bench/results/rc-checkpoints.tsv) repeat individual files. [Earlier runs](../bench/results/README.md#earlier-package) and the [Qwen build comparison](../bench/m4/preview-latency.tsv) have separate baselines.
- The [player](replay/takes.blood) compares two model runs on one English clip. The [correction timeline](replay/revisions.blood) uses the same Qwen run. Each replay follows one offline warmup, with language detection on and Silero off. Timings describe those runs only.
- Keep the scripts and [blood-web license](vendor/LICENSE) on the same revision as both `package.blood` files. The design draws on [llama.blood](https://github.com/Heman10x-NGU/llama.blood/tree/43d65dd4480de96d230c98014667d6a70b69ea11). The build includes [its license](vendor/llama.blood-LICENSE) and the [font licenses](public/fonts/OFL.txt). If new Chinese characters appear in large type, regenerate the [Chiron Hei HK](https://github.com/chiron-fonts/chiron-hei-hk) weight 900 subset in `public/fonts/`.

## Credits

The [demo](public/voices/english.mp3) is a trimmed, resampled MP3 of LibriSpeech test-clean `8463-294828-0034`, read by Michele Fry. [LibriSpeech](https://www.openslr.org/12/) © 2014 Vassil Panayotov, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [MIT License](../LICENSE) covers this project’s code. See the [font licenses](public/fonts/OFL.txt) and the vendor notices above for third-party assets.

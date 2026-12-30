# Recognition accuracy on public speech

For the release candidate, see [public accuracy across eight collections](README.md#public-accuracy). This page covers the [earlier package](README.md#earlier-package) at `22dbd1c`.

**Blood and C++ returned identical text in all 48,271 comparisons.** The nine test sets contain 31,290 recordings (44.51 hours). We repeated some with other checkpoints or language settings. Status codes and reported language also matched. Five pairs stopped for repetition. We scored the partial text in all five, including four Koelony answers on short WenetSpeech-Yue recordings and one base Qwen answer on silence.

Engine agreement checks the rewrite. To check recognition quality, we compare each answer to a human transcript. The engines can agree on a mistake, and the transcript can be wrong.

[English](#english) · [Cantonese](#cantonese) · [Code-switching](#cantonese-and-english-together) · [Silence and short replies](#silence-and-short-replies)

These are **evaluation recordings**. We used pretrained weights. The [short dictation tests](README.md#earlier-package) helped us tune the engine. Larger public splits test how those decisions transfer. We cannot establish which recordings were seen by every model during training.

[Reproduce the comparisons](../swap/README.md#measure-accuracy-on-public-data) on an M4 Pro. We submitted one complete recording at a time at its original duration, without partial results or silence filtering. Lower error rates are better. Each rate is total substitutions, deletions and insertions divided by the number of reference units across the split. Model-card results are context. Checkpoints, precision, audio preparation and scoring can differ.

## English

We used [NVIDIA’s offline results](https://huggingface.co/nvidia/parakeet-unified-en-0.6b/blob/main/README.md#L50-L140) and [Qwen’s zero-shot results](https://huggingface.co/Qwen/Qwen3-ASR-1.7B#evaluation) as benchmarks. Both local runs use the same English word scorer, [whisper-normalizer 0.1.12](https://pypi.org/project/whisper-normalizer/0.1.12/) as specified by NVIDIA. Base Qwen detects the language automatically. Qwen used BF16 and vLLM. The authors do not specify the exact English scoring code on the card.

| Test split | Files | Unified Q8_0 | NVIDIA | Base Qwen Q8_0 | Qwen |
| --- | ---: | ---: | ---: | ---: | ---: |
| LibriSpeech clean | 2,620 | 1.62% | 1.63% | 1.63% | 1.63% |
| LibriSpeech other | 2,939 | 3.10% | 3.11% | 3.41% | 3.38% |
| VoxPopuli | 1,842 | 5.76% | 5.77% | 6.29% | 9.15% |
| AMI meetings | 12,643 | 9.99% | 10.14% | — | — |
| Earnings22 calls | 2,741 | 11.31% | 11.16% | — | — |

Both engines returned identical text for each model on every English file, including **22,785 Unified pairs**. The 2,580 LibriSpeech clean recordings outside our original 40 still share all 40 speakers. Unified scored 851/52,498 (1.62%) on those recordings. The “other” split adds 33 new speakers. The [short dictation score](README.md#accuracy) uses our own simpler scorer. For example, it counts one edit between `ITS` and `it's`. The public scorer expands the latter to two words and counts two.

**Meetings and calls.** We keep all audio, including brief acknowledgments. As in the [Open ASR scoring pipeline](https://github.com/huggingface/open_asr_leaderboard/blob/673061a5eca7f1103567b3c21212979b8858752b/normalizer/data_utils.py#L393-L405), we exclude empty normalized references from word error. This affects 990 AMI recordings (including 421 labelled “Mm-hmm.”) and four Earnings22 recordings. The engines emitted 111 normalized words on those AMI files and eight on the Earnings22 files. These insertions appear separately in the results. We do not compute the eight-set leaderboard average. [Two datasets need separate access](https://huggingface.co/datasets/hf-audio/open-asr-leaderboard#access) and [TED-LIUM was withdrawn](https://huggingface.co/datasets/hf-audio/open-asr-leaderboard/discussions/9).

On Earnings22 the engines returned empty text on 46 files with scorable labels. We listened to the four longest such labels. Two spill into the next recording. For example, the end of `4483338/570.wav`’s sentence is audible in `571.wav`. Other misses contained clear speech. We kept every file in its original position.

**Label quality.** On 628 byte-matched VoxPopuli recordings with [independently corrected transcripts](https://huggingface.co/datasets/ArtificialAnalysis/VoxPopuli-Cleaned-AA), Unified’s word error changed from 5.51% to 4.40% and base Qwen’s from 5.81% to 3.22%. The apparent ranking flips. In 9,999 paired resamples grouped by 200 debate dates (seed 1441), the middle 95% of the Unified minus Qwen gap was −0.59 to 0.00 percentage points with the original labels and +0.87 to +1.50 with the corrections. The table retains the original labels. A match to a faulty label alone cannot establish [benchmark fitting](https://github.com/huggingface/open_asr_leaderboard/blob/main/benchmark_fitting/README.md).

## Cantonese

### WenetSpeech-Yue

**Base Qwen had fewer errors on the short split. Koelony had fewer on the long split.** We ran every file in both [published splits](https://huggingface.co/datasets/ASLP-lab/WSYue-ASR-eval/tree/0f0596eef6b373b0e265dd9ad8b97743d7fffd1c). Koelony used a Cantonese hint. Base Qwen chose the language. The rightmost columns give two published baselines for the original model.

| Recording | Files | Koelony Q8_0 | Base Q8_0 | [Qwen BF16](https://huggingface.co/Qwen/Qwen3-ASR-1.7B#evaluation) | [Independent evaluation](https://arxiv.org/html/2611.41510v1#S5.T7) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Short · median 4.2 s | 7,060 | 8.19% | 6.33% | 5.82% | 6.26% |
| Long · median 19.4 s | 370 | 8.44% | 9.87% | 8.85% | 9.72% |

We use [mixed error](https://arxiv.org/html/2509.03959v1) with one unit per Han character or English word. As in the [independent study](https://arxiv.org/html/2611.41510v1#S3.SS2), we convert both sides to Simplified Chinese, spell out digits and ignore case and punctuation. Qwen used greedy decoding in vLLM without language hints. The model card leaves the exact scoring rules unspecified. These differences across setups cannot isolate the effect of quantization.

**Spelling matters.** In a [JiWER 4.0 alignment](https://pypi.org/project/jiwer/4.0.0/) of the short set, 681 edits paired reference `咁` with Koelony’s `噉`, and 616 paired `啦` with `喇`. We kept them in the 10,084 errors across 123,054 units. These forms can have different meanings in context. A transcript mismatch alone cannot tell us whether the model misheard the speaker.

**Length is only one difference.** English words occur in 173 of 7,060 short references and 266 of 370 long ones. Base Qwen kept more of those words in both splits (213/323 and 558/893, versus Koelony’s 193 and 527). Koelony led on [MCE](#cantonese-and-english-together), where 244 of 256 references mix languages. These results support keeping Koelony as our reference for Hong Kong code-switching. They don’t justify switching models based on duration.

### How much the scoring rules matter

On the 819 [Hong Kong Cantonese FLEURS](https://huggingface.co/datasets/google/fleurs/tree/70bb2e84b976b7e960aa89f1c648e09c59f894dd/data/yue_hant_hk) recordings, the Koelony Q8_0 checkpoint made **1,676 errors in 28,997 characters (5.78%)**. We used the [public character scorer](https://github.com/koelony/qwen3-asr-cantonese-hk/blob/9e187cdf1c4cafcc2c60bfbf69cbbee285334e40/eval/eval_cer.py#L52-L64) with OpenCC Traditional-to-Simplified conversion. Just 152 references contain digits. Those account for **965** of the errors.

[Koelony’s published table](https://huggingface.co/koelony/Qwen3-ASR-1.7B-Cantonese-HK) also standardizes numbers. We could not verify their exact rules. Converting Chinese numbers to digits with [cn2an](https://github.com/Ailln/cn2an) on both sides changed our result to **1,021/29,015 (3.52%)**. For example, `二零一七年九月` now matches `2017年9月`. It helped 148 clips and hurt four, without changing any audio or inference. The converter warned about unrecognized number patterns on 20 HK and 21 base clips. All remain in the scores.

| Qwen checkpoint and hint | Public scorer | With number conversion | Published character error |
| --- | ---: | ---: | ---: |
| Koelony HK · Cantonese | 5.78% | 3.52% | 3.89% (Koelony) |
| Base · Cantonese | 5.74% | 4.09% | 4.20% (Koelony) |
| Base · automatic | 5.74% | 4.09% | 3.98% (Qwen) |

Base Qwen identified Cantonese on all 819 recordings. The hint changed none of its transcripts. The ranking between checkpoints changes with number conversion.

[Munia’s app checks](https://github.com/koelony/munia/blob/ade0aa65f2169bed61937b80bd7fb7f58ed72a08/evals/README.md#L164-L204) select digit-free recordings that an earlier Koelony model already read with at most 10% character error. They also require a voice check. Koelony [replaced two quiet recordings](https://github.com/koelony/munia/commit/224e613edcb261fdd3a3dd4ad07565ff416c3b5b) with other speakers reading the same text. We matched the selected audio by hash. With the same Q8_0 output and public scorer, those 40 clips give **1.92%** (25/1,303), all 667 digit-free clips give **3.14%** (711/22,624), and the full split gives **5.78%**. The selected clips serve a useful regression test. Use the full split for a quality estimate.

## Cantonese and English together

We took [256 more files](../m4/mce-fresh.tsv) from [MCE](https://huggingface.co/datasets/AlienKevin/mixed_cantonese_and_english_speech), outside the sampling windows for our [first 48](../m4/README.md#check-mixed-speech-from-another-source). People read scripted sentences. 244 of 256 references switch languages. [Koelony’s overlap audit](https://github.com/koelony/munia/blob/ade0aa65f2169bed61937b80bd7fb7f58ed72a08/evals/README.md#L191-L204) lists MCE among its training and development sources. The audit cleared their selected Common Voice and FLEURS cases. We don’t know whether the model saw any of our 256 clips.

Both engines produced identical Koelony results on all 256 files. Each made **540 edits in 6,840 mixed units (7.89%)**, retaining 992/1,076 English words and 1,001/1,196 language switches. [Mixed scoring](../phase0/README.md#cantonese-and-english-in-one-utterance) counts each English word once and keeps Traditional and Simplified characters distinct. Using the public character scorer instead counts English letters individually and gives **582/12,384 (4.70%)**. Koelony reports **5.52% character error** on MCE. We have not verified that their test membership or number handling matches ours.

Base Qwen often writes Simplified characters. To compare what was said, we also convert both sides to Simplified with OpenCC before counting mixed units. This preserves differences in wording. It is a narrower transformation than Koelony’s Hong Kong variant normalization.

| Q8_0 checkpoint | Mixed error | After script conversion | English words retained |
| --- | ---: | ---: | ---: |
| Koelony HK · Cantonese | 7.89% | 5.66% | 992/1,076 |
| Base Qwen · Cantonese | 18.35% | 9.96% | 834/1,076 |
| Base Qwen · automatic | 18.44% | 10.06% | 838/1,076 |

Changing the hint changed only six base Qwen answers. Five were identified as English. The sixth was the silent file below. With automatic detection it returned nothing. With the hint it stopped for repetition and returned `係啊！`. We scored the partial answer.

**Three references account for 68 of the 540 edits.** We checked the two speech files by ear and the silence sample by sample. All three stay in the score.

| MCE row | What the recording contains | Edits |
| --- | --- | ---: |
| 611 | Shopping as therapy, matching row 612. Its label is about discounts. | 23 |
| 3,301 | Netflix documentaries, matching row 3,300. Its label is about a romantic comedy. | 21 |
| 2,977 | 113,323 zero samples (7.08 seconds) paired with a sentence. Both engines generated a Cantonese sentence. | 24 |

The [source snapshot](https://huggingface.co/datasets/AlienKevin/mixed_cantonese_and_english_speech/tree/f2407dcb5dfab12fe0fc7275df8ac35affeddc93) contains **27 entirely silent recordings among 14,051**. The app can suppress text on silence. Correcting a shifted label requires listening and publishing a separate, versioned reference. We found no public Koelony correction for these rows.

### Dictation on unfamiliar recordings

We replayed the first 48 of these 256 recordings in real time. C++ ran first on 24 and Blood first on the other 24. All final transcripts matched the file results in both engines, with **102/1,328 mixed errors (7.68%)**. Blood finished first in all 48 pairs. From scheduled release to the final transcript, the median and p95 were **128 and 283 ms** in Blood, **547 and 826 ms** in C++. These files lack speech-end timestamps. Those times exclude the simulated 100 ms finger-lift delay in the [short dictation table](README.md#earlier-package).

## Silence and short replies

We reproduced [issue 17](https://github.com/koelony/qwen3-asr-cantonese-hk/issues/17) in both engines. On 580 ms of digital silence the Koelony fine-tune returned `我哋嘅生活`. Giving the model a Cantonese hint or letting it choose made no difference on this clip.

| Q8_0 checkpoint | Text on five silences and 15 seeded noise clips | Error on 95 one- or two-unit replies |
| --- | ---: | ---: |
| Koelony HK · Cantonese | 20/20 | 17/189 |
| Koelony HK · automatic | 20/20 | 17/189 |
| Base Qwen · Cantonese | 20/20 | 33/189 |
| Base Qwen · automatic | 0/20 | 33/189 |

For each checkpoint the 95 replies were identical under both language settings. On five controls the base model with a Cantonese hint stopped for repetition. We counted the partial output as unwanted text. Automatic language selection alone did not protect the HK checkpoint.

### How Koelony handles silence

Koelony [reports](https://huggingface.co/koelony/Qwen3-ASR-1.7B-Cantonese-HK#deployment-best-practices-voice-activity--non-speech-guard) that unwanted text on its synthetic non-speech suite fell from 53.5% to 1.0% with filtering. That test used BF16. The [Munia Mac app](https://github.com/koelony/munia/blob/ade0aa65f2169bed61937b80bd7fb7f58ed72a08/apps/desktop/src-tauri/src/stt/llama_asr.rs#L194-L208) has since narrowed its text rules.

We [compiled the app’s Rust checks](../swap/README.md#check-silence-and-short-replies), replayed our own audio and scored rejected recordings as blank answers. Both engines used the same Q8_0 weights. The raw benchmark above always includes the original answer.

1. [Volume](https://github.com/koelony/munia/blob/ade0aa65f2169bed61937b80bd7fb7f58ed72a08/apps/desktop/src-tauri/src/stt/silence.rs#L89-L164) ignores 80 ms at each end. At least 200 ms of 20 ms windows must reach both −45 dBFS and 12 dB above the estimated background.
2. [FireRedAed mVAD](https://github.com/koelony/munia/blob/ade0aa65f2169bed61937b80bd7fb7f58ed72a08/apps/desktop/src-tauri/src/stt/silence.rs#L203-L236) runs a speech classifier on the CPU to distinguish speech from sounds such as typing. If the classifier cannot run, the volume check stands.
3. [Qwen handling](https://github.com/koelony/munia/blob/ade0aa65f2169bed61937b80bd7fb7f58ed72a08/apps/desktop/src-tauri/src/stt/whisper_compat.rs#L558-L575) drops answers tagged `language None` and trims extreme repetition. The [text filter](https://github.com/koelony/munia/blob/ade0aa65f2169bed61937b80bd7fb7f58ed72a08/apps/desktop/src-tauri/src/stt/hallucination.rs#L140-L171) catches seven exact variants of `我哋嘅生活` below 500 ms of measured voice, known subtitle phrases on short speech and dense loops. A [broader speaking-rate rule](https://github.com/koelony/munia/pull/122) could erase real dictation after pauses. The [merged code](https://github.com/koelony/munia/pull/162) uses the narrower match. The probe sees only the text body returned by the C API.

The text filter catches the 580 ms echo. The longer sentence on row 2,977 starts with the same phrase and passes. **Bypassing the two audio checks left 22 of 35 unwanted transcripts** on the controls below, even with the text filter and its measured voice duration. Both audio checks stop the silent file. The volume threshold also rejected **ten spoken MCE clips**, three with a perfect mixed score. On FLEURS it rejected **23 recordings**, ten with a perfect character score. It passed every recording in our original set of 139 speech clips.

| Same Koelony predictions | Raw | Munia | mVAD alone | Silero alone |
| --- | ---: | ---: | ---: | ---: |
| MCE · 256 files · mixed | 7.89% | 10.37% | 7.85% | 7.85% |
| FLEURS · 819 files · character | 5.78% | 8.07% | 5.78% | 5.78% |
| WenetSpeech-Yue short · 7,060 files · mixed | 8.19% | 11.08% | 8.63% | 8.26% |
| WenetSpeech-Yue long · 370 files · mixed | 8.44% | 8.94% | 8.44% | 8.44% |

Munia includes both audio checks and the text filter. We ran [Silero v6.2](https://huggingface.co/handy-computer/silero-vad-v6.2-gguf) on a single CPU thread with the [stock defaults](https://github.com/handy-computer/transcribe.cpp/blob/fcdf11ce393741db1bf7a84c9d3b6d74c6684866/src/transcribe-vad.h#L24-L32), including a 250 ms minimum speech segment. Each detector makes a single decision on the whole recording. We kept the original audio for accepted files.

The silence still carries a sentence in MCE, so even the correct decision to return nothing costs 21 edits. Evaluate unwanted text on separate silence controls. Count missed speech alongside it.

### What gets through and what gets lost

Both engines returned the same text and status on **981 inputs** with Koelony HK and a Cantonese hint. We ran the recognizer on all of them before applying any checks. These counts measure the decision to keep or reject the recording, independently of the accuracy of the words.

| Inputs | Count | Raw | Munia volume + mVAD | mVAD alone | Silero alone |
| --- | ---: | ---: | ---: | ---: | ---: |
| Silence and noise · unwanted text | 20 | 20 | 0 | 0 | 0 |
| Keyboard and mouse · unwanted text | 80 | 15 | 0 | 0 | 0 |
| One- or two-unit replies · rejected | 95 | 0 | 1 | 0 | 0 |
| Other short speech · rejected | 700 | 0 | 3 | 3 | 0 |
| Noisy copies of replies · rejected | 80 | 0 | 1 | 0 | 0 |

The [Common Voice selection](../swap/speech.py) uses speakers outside the original test. The volume check missed `夠鐘` and its noisy copy. The classifier missed `漁歌街`, `第二街` and `古董街`. **All five were correctly transcribed before filtering.** Adding [ESC-50](https://github.com/karolpiczak/ESC-50) desk sounds at a 10 dB signal-to-noise ratio raised the errors on the same 80 replies from 15 to 25 in 159 units.

The six remaining recordings are room sound after speech. The raw engine produced text on five. Munia’s two checks blocked all six. The classifier alone and Silero each passed the one with audible background speech. A speech detector can hear someone other than the intended speaker.

**What changes on a larger set?** On 7,060 WenetSpeech-Yue short recordings, Silero rejected 11, including five with a perfect score. Munia’s two audio checks rejected 292, including 102 with a perfect score. Of those 292, the volume check alone accounted for 223 that the classifier would have kept.

Some references include sounds a dictation app might skip. Of the five exact answers Silero lost, three had a mean [FireRedAed singing probability](https://github.com/koelony/munia/blob/ade0aa65f2169bed61937b80bd7fb7f58ed72a08/apps/desktop/src-tauri/src/stt/mvad/mod.rs#L83-L112) above 0.90. We listened to the other two. One was laughter and one was clearly spoken Cantonese (`大人冤枉啊`). Munia kept both. On seven of the 11 rejections the two approaches agreed.

### Cost during dictation

We timed the audio checks alone on the M4 Pro, using six passes over the same [69 dictations](README.md#earlier-package). We alternated which check ran first and reversed clip order within each pair of passes. Both accepted every clip. Each timer covered one complete recording in memory, excluding audio conversion and recognition.

| CPU check · 414 warm calls each | Median | p95 | Wall ms per audio second |
| --- | ---: | ---: | ---: |
| Munia volume + mVAD | 8.14 ms | 15.95 ms | 2.16 |
| Silero | 2.98 ms | 5.90 ms | 0.77 |

The first check on the same 3.94-second clip took a median 298 ms across six fresh Munia probes, including lazy classifier initialization. Six new Silero model sessions in one Python process took 4.1 ms at the median including model load. Those setup paths differ. We excluded these first calls from the table. An app can initialize the detector in advance and work during recording, so these times need not add to the wait after release.

For short dictation we’d test Silero on real microphone sessions next. These are separate CPU checks, with no change to model output or engine dependencies. The controls cover a few minutes of desk sounds. They cannot estimate unwanted insertions per hour in everyday use.

### Why file transcription is different

We also applied the audio checks to individual AMI meeting segments. A short interjection cut from a conversation is a different input from a complete push-to-talk recording. Of 2,126 scorable segments no longer than half a second, Munia’s checks would drop 2,079.

| Unified · 11,653 scorable segments | Rejected | Exact answers lost | Word error |
| --- | ---: | ---: | ---: |
| Raw | 0 | 0 | 9.99% |
| Munia volume + mVAD | 3,943 | 2,565 | 17.01% |
| mVAD alone | 1,068 | 607 | 10.92% |
| Silero alone | 2,366 | 1,486 | 12.40% |

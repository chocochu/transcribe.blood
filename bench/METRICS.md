# Metrics

What each benchmark measures, what its numbers mean and what they can’t tell you. A dash means there isn’t enough data for that number.

## Comparisons

With two or more engines, the first is compared with each of the others. Changes are the first minus the other, so a negative time or error rate favors the first.

| Verdict | Meaning |
| --- | --- |
| faster, slower | The repeats agree too often for chance (a sign test at 5%). With six repeats, all six must agree |
| fewer errors, more errors | The whole range of likely differences is on one side of zero, and at least six recordings changed |
| too close to call | This run can’t separate them. It doesn’t prove they’re equal |
| too few trials | Fewer than six repeats, so no verdict is possible |
| too few recordings | Fewer than 20 with a usable transcript, so there’s no range or verdict |
| noise check | Both engines are the same build. The difference shows how noisy the Mac is |
| same text, identical | Every transcript matched |

Engines that are equally good still get a verdict by chance now and then, so repeat a surprising one. A verdict covers the recordings and the Mac you used.

**Text differs** counts recordings where any answer differed, in any round. It includes punctuation that accuracy ignores. Between engines that run the same model file, it also covers the detected language and whether the output was cut short.

## Latency

**How long is the wait between the end of speech and the final text?**

Recordings play at speaking speed. The clock starts at the last audio sample and stops at the final text, including any time spent queueing. It leaves out the microphone, detecting that someone stopped talking, and inserting text into an app.

Each recording gives one wait per round. Engines take turns on every recording, so a busy moment is less likely to favor one. Each wait has its own process, which first transcribes the recording before it, untimed.

```text
  engine  median    p95  p99  slowest  waits
  blood    52 ms  69 ms    –    71 ms     70
  cpp      58 ms  77 ms    –    80 ms     70
  blood against cpp: faster, -6 ms, shorter in 55 of 70 pairs, text differs on 0 of 35
```

*Example numbers.* The typical wait is 52 ms, and 95% are 69 ms or less. There are too few waits for p99.

| Metric | Meaning | Better |
| --- | --- | --- |
| `median` | The typical wait. Half are shorter | Lower |
| `pNN` | NN% of waits are this short or shorter. p95 and p99 show the slow cases people notice | Lower |
| `slowest` | The longest wait. One hiccup on the Mac can set it | Lower |
| `waits` | How many waits the other numbers rest on | – |
| `recordings` | How many different recordings those waits came from | – |

- **A percentile needs enough waits.** p95 appears from 20 and p99 from 100, where it still rests on one wait. For a steady p99 aim for about 1,000, so it rests on the ten slowest.
- **More rounds don’t replace more recordings.** The verdict counts each repeat, so with few recordings it says little about others.
- **The change** is the middle difference between the same recording in both engines. It isn’t the gap between the two medians.

## Throughput

**How fast is a complete recording transcribed?**

The clock starts when a recording already in memory is submitted and stops when its transcript is back. It leaves out loading the model, reading files and converting audio. Engines take turns after an untimed warmup, so a busy moment is less likely to favor one.

```text
  engine   speed  median    p95  last-call
  blood   120.0×   50 ms  91 ms          –
  cpp     110.0×   55 ms  98 ms          –
  blood against cpp: faster, -8.3% time (-9.1% to -7.2% over 6 rounds), text differs on 0 of 35
```

*Example numbers.* A minute of audio takes half a second at 120×.

| Metric | Meaning | Better |
| --- | --- | --- |
| `speed` | Audio length divided by transcription time, over everything. Long recordings count most | Higher |
| `median` | The typical time for one recording | Lower |
| `pNN` | NN% of recordings finish in this time or less. Long recordings set it | Lower |
| `slowest` | The longest time for one recording | Lower |
| `last-call` | With streaming models only, the typical time from the last piece of audio to the final text | Lower |
| `recordings` | How many different recordings were used | – |
| `cut-short` | Recordings where the engine stopped early. Its times then cover less work, so the command fails | 0 |

- **Speed depends on the recordings.** Only compare speeds measured on the same dataset.
- **Streaming models** get audio as fast as they can take it. That measures work. For the wait people notice, use latency.
- **The change** compares each round’s total time. The range is the best and worst round.

## Accuracy

**How many mistakes are there against human transcripts?**

Each recording is transcribed once. The transcript is lined up with the human one, and every word that is wrong, missing or extra counts as a mistake.

```text
  engine  errors  likely-range    count  wrong  missing  extra
  blood    1.58%    0.65–2.83%  7 / 444      7        0      0
  cpp      1.58%    0.65–2.83%  7 / 444      7        0      0
  blood against cpp: same text, +0.00 points (+0.00 to +0.00), text differs on 0 of 35
```

There are 7 mistakes in 444 words. With other recordings like these, the rate would probably land between 0.65% and 2.83%.

The range comes from picking the same number of recordings at random, with repeats, 1,000 times. The middle 95% of those rates is the range. The range beside a comparison does the same with the difference between two engines.

| Metric | Meaning | Better |
| --- | --- | --- |
| `errors` | Mistakes divided by the words in the human transcripts. It can pass 100% if a model invents text | Lower |
| `likely-range` | Where the rate would land 95% of the time with other recordings like these. If it’s wide, use more recordings. Needs at least 20 | Narrower |
| `count` | The mistakes and words behind the rate. Long recordings count for more | – |
| `wrong` | Words replaced by another | Lower |
| `missing` | Words left out. Many suggest the output was cut off | Lower |
| `extra` | Words added. Many suggest repeated or invented text | Lower |
| `perfect` | Recordings without a mistake | Higher |
| `unscored` | Recordings without a usable human transcript. They don’t affect the rate | – |
| `recordings` | How many recordings were transcribed | – |
| `cut-short` | Recordings where the engine stopped early. They are scored as they are | 0 |

- **Points** are the difference between two rates. From 5% to 4% is one point.
- **The range treats recordings as unrelated.** If a few speakers supply many of them, the real uncertainty is larger.
- **A score only covers speech like the dataset’s.** Read speech says little about meetings.

## Scoring

A dataset’s `scoring` decides what counts as a word and which differences are ignored. **Only compare rates that use the same one.**

| Scoring | Counts | Ignores |
| --- | --- | --- |
| `english` | Words, with the Open ASR Leaderboard’s rules | Case, punctuation, fillers such as “um”, spelling variants, number format |
| `chinese` | Characters | Case, punctuation, Simplified or Traditional |
| `mixed` | Each Chinese character and each English word | Case, punctuation |
| `mixed-numbers` | As `mixed` | Case, punctuation, Simplified or Traditional, number format |
| `words` | Words in any language with spaces | Case, punctuation |
| `characters` | Letters and digits | Case, punctuation |

Your own recordings use `english` for English, `mixed` for Chinese, `characters` for Japanese and Thai, and `words` otherwise, unless you set one.

## Parity

**Does it return exactly what transcribe.cpp returns?**

Both engines transcribe the same recordings, and their text, detected language and status must match exactly. The `saved` datasets go further and compare every timestamp, segment and error case with saved C++ results. Each engine passes or fails on its own, and transcribe.cpp itself is left out.

```text
  engine  recordings  cut-short
  blood           35          0
  cpp             35          0
  blood against cpp: different, text differs on 1 of 35: jfk
```

*Example numbers.* Any difference fails. The first five recordings are named, `result.json` lists them all, and both transcripts are in `trials.jsonl`.

| Metric | Meaning | Better |
| --- | --- | --- |
| `recordings` | How many recordings were compared | – |
| `cut-short` | Recordings where the engine stopped early | 0 |
| `passed` | With saved results only, whether every check matched | All |

Parity doesn’t say which text is right. Use accuracy for that.

## Compatibility

**Can an app built for transcribe.cpp switch without changes?**

| Metric | Meaning | Better |
| --- | --- | --- |
| `passed` | Checks passed out of those run | All |

| Check | What it does |
| --- | --- |
| interface | Compares every C function, struct and constant |
| inference | Does the same, then transcribes through the C API with all four models |
| clients | Swaps the library under existing C and Python programs, one case for each model |
| all-clients | Does the same with every case |
| apps | Swaps the library under the TypeScript, Rust and Swift examples |

Any failure could break an existing app. The whole log is saved beside the results. Passing says nothing about speed or accuracy.

"""Fast, local checks. No model calls or downloads."""

import csv
import itertools
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from corpus import DATA, FRAME, TAIL_MS, conditions, controls, digest, manifest, samples
from score import align, errors, gpu_ms, load_run, p95, summarize, units


class TranscriptTests(unittest.TestCase):
    def test_mixed_units(self):
        self.assertEqual(
            units("我試過MacBook Air上嘅Chrome。"), ["我", "試", "過", "macbook", "air", "上", "嘅", "chrome"]
        )
        self.assertEqual(units("WE’LL push １２!"), ["we'll", "push", "12"])
        self.assertEqual(errors("Book咗", "book咗。")["edits"], 0)
        self.assertEqual(errors("喺度", "在度")["edits"], 1)

    def test_switch_neighbors(self):
        good = errors("我喺GitHub上", "我喺 github 上")
        self.assertEqual((good["english_hits"], good["switch_hits"]), (1, 2))
        gap = errors("我喺GitHub上", "我喺GitHub website上")
        self.assertEqual((gap["english_hits"], gap["switch_hits"], gap["edits"]), (1, 1, 1))
        deleted = errors("我喺GitHub上", "我喺上")
        self.assertEqual((deleted["english_hits"], deleted["switch_hits"], deleted["edits"]), (0, 0, 1))

    def test_distance_boundaries(self):
        self.assertEqual(align([], ["missing"]), (1, {}, 0, {0}))
        self.assertEqual(errors("係呀", "")["edits"], 2)
        self.assertEqual(errors("係呀", "")["empty"], 1)
        self.assertEqual(align("kitten", "sitting")[0], 3)
        self.assertEqual(align("aab", "ab")[0], 1)
        for a, b in itertools.product(["", "abc", "abcde", "aabb", "我試過"], repeat=2):
            cost, matches, _, _ = align(a, b)
            self.assertEqual(cost, align(b, a)[0])
            self.assertTrue(all(a[i] == b[j] for i, j in matches.items()))

    def test_preservation_and_deletions(self):
        exact = errors("喺MacBook Air上嘅Chrome", "喺 macbook air 上嘅 Chrome")
        self.assertEqual((exact["terms"], exact["term_hits"], exact["colloquial_hits"]), (2, 2, 2))
        lost = errors("喺MacBook Air上嘅Chrome", "在MacBook Pro Air上嘅")
        self.assertEqual((lost["term_hits"], lost["colloquial_hits"], lost["deleted_ending"]), (0, 1, 1))
        self.assertEqual(errors("冇錯", "冇咗")["deleted_ending"], 0)
        self.assertEqual(errors("我哋", "")["deleted_ending"], 1)
        self.assertEqual(errors("呢個", "呢個呢個")["new_repeat"], 1)
        self.assertEqual(errors("下下", "下下")["new_repeat"], 0)
        self.assertEqual(errors("go go", "go go go")["new_repeat"], 1)
        self.assertEqual(errors("hea下hea下", "hea下hea下")["new_repeat"], 0)
        self.assertEqual(errors("hea下hea下", "歇下歇下")["new_repeat"], 0)

    def test_negative_controls_have_no_wer(self):
        base = {"id": "silence", "group": "control", "window": 0, "status": "ok"}
        result = summarize([{**base, "text": ""}, {**base, "text": "我哋嘅生活"}], {})
        self.assertNotIn("error_pct", result)
        self.assertEqual(result["false_text"], 1)
        self.assertEqual(result["unstable"], 1)
        self.assertEqual(p95(range(1, 21)), 19)

    def test_metal_intervals(self):
        self.assertAlmostEqual(gpu_ms([(2, 2.1), (1, 1.2), (1.1, 1.3), (2, 2.1)]), 400)
        for invalid in ([], [(0, 1)], [(2, 1)]):
            with self.assertRaises(ValueError):
                gpu_ms(invalid)


class FixtureTests(unittest.TestCase):
    def test_speaker_split(self):
        data = list(manifest().values())
        self.assertEqual(Counter(r["group"] for r in data), {"mix": 87, "yue": 12, "en": 40})
        dev, test = ({r["speaker"] for r in data if r["split"] == k} for k in ("dev", "eval"))
        self.assertFalse(dev & test)
        self.assertEqual(len({r["speaker"] for r in data if r["group"] == "mix"}), 51)
        for r in data:
            self.assertTrue(0 < int(r["end_ms"]) < 12000)
            if r["group"] == "mix":
                self.assertGreater(errors(r["text"], r["text"])["switches"], 0)

    def test_comparisons(self):
        self.assertEqual(conditions("unified", "mix", "live"), [])
        self.assertEqual(conditions("unified", "en", "live"), [("en", 0), ("en", 160), ("en", 320)])
        self.assertIn((None, 0), conditions("hk17", "en", "live"))
        self.assertIn(("yue", 0), conditions("hk17", "mix", "live"))

    def test_reference_scoring(self):
        refs = manifest()
        with Path(__file__).with_name("reference.tsv").open() as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual(len({(r["id"], r["language"]) for r in rows}), 302)
        counts = Counter()
        for r in rows:
            ref = refs.get(r["id"])
            if ref and ref["group"] == "mix" and ref["split"] == "eval" and r["language"] == "yue":
                counts.update(errors(ref["text"], r["text"]))
        self.assertEqual((counts["edits"], counts["units"]), (43, 886))
        self.assertEqual((counts["english_hits"], counts["english"]), (86, 102))

    def test_complete_run_and_clock(self):
        meta = {
            "manifest_sha256": digest(Path(__file__).with_name("clips.tsv").read_bytes()),
            "model": "hk17",
            "suite": "long",
            "repeats": 1,
            "sessions": 1,
            "frame_samples": FRAME,
            "tail_ms": TAIL_MS,
        }
        trials = [
            {
                "kind": "trial",
                "id": k,
                "group": "mix",
                "language": "yue",
                "window": 0,
                "rep": 0,
                "samples": (r["end_ms"] + TAIL_MS) * 16,
                "ready_ms": 8,
                "backlog_ms": 3,
                "finalize_ms": 5,
            }
            for k, r in manifest("long").items()
        ]
        with tempfile.TemporaryDirectory() as d:
            report = Path(d) / "demo.jsonl"

            def read(rows):
                report.write_text("\n".join(map(json.dumps, [meta, *rows])))
                return load_run(report)[2]

            self.assertEqual(read(trials), trials)
            # Older logs also stored a fixed speech-end estimate.
            old = [{**r, "status": "ok", "text": "", "end_to_text_ms": TAIL_MS + 8} for r in trials]
            stats = summarize(read(old), manifest("long"))
            self.assertEqual(stats["ready_ms"], 8)
            self.assertEqual(stats["ready_ms_p95"], 8)
            self.assertNotIn("end_to_text_ms", stats)
            with self.assertRaisesRegex(ValueError, "sample count"):
                read([{**trials[0], "samples": trials[0]["samples"] - 1}, *trials[1:]])
            for bad in (trials[:-1], trials + trials[:1]):
                with self.assertRaisesRegex(ValueError, "Missing, duplicate"):
                    read(bad)
            trials[0]["ready_ms"] = trials[0]["finalize_ms"]  # silently dropping the backlog
            with self.assertRaisesRegex(ValueError, "clock"):
                read(trials)

    def test_separate_long_cases(self):
        pairs = manifest("long")
        self.assertEqual(Counter(r["split"] for r in pairs.values()), {"dev": 5, "eval": 7})
        self.assertEqual(len({r["speaker"] for r in pairs.values()}), len(pairs))
        for r in pairs.values():
            self.assertTrue(9000 <= r["end_ms"] <= 12000)
            a, b = r["parts"]
            self.assertEqual((a["speaker"], a["split"]), (b["speaker"], b["split"]))

    @unittest.skipUnless((DATA / "full").is_dir(), "requires prepared fixtures")
    def test_replay_audio(self):
        for row in itertools.chain(manifest().values(), manifest("long").values()):
            pcm = samples(row)
            self.assertEqual(len(pcm), (int(row["end_ms"]) + TAIL_MS) * 16)
            self.assertLessEqual(max(map(abs, pcm)), 1)
        self.assertEqual(len(dict(controls())), 12)


if __name__ == "__main__":
    unittest.main()

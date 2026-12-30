"""Corpus and score checks without models, downloads, or nonstandard packages."""

import csv
import json
import random
import struct
import tempfile
import unittest
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import public
from munia import tally


class TestAccuracy(unittest.TestCase):
    def test_matching_float_wav_preserves_every_bit_and_checks_the_full_header(self):
        # The fact chunk contains the sample count. Include a value below PCM16 resolution.
        header = bytes.fromhex(
            "52494646 3a000000 57415645 666d7420 12000000 0300 0100 803e0000 00fa0000 "
            "0400 2000 0000 66616374 04000000 02000000 64617461 08000000"
        )
        pcm = struct.pack("<ff", 2**-20, -0.0)
        with patch.object(public, "decode_audio", return_value=pcm) as convert:
            self.assertEqual(public.recording(header + pcm, 2), public.packet(pcm))
            with self.assertRaises(ValueError):
                public.recording(header + pcm[:-1], 2)
            convert.assert_not_called()
            other_rate = header.replace(struct.pack("<I", 16000), struct.pack("<I", 24000)) + pcm
            public.recording(other_rate, 2)
            convert.assert_called_once_with(other_rate, "f32le")

    def test_rejections_change_errors_without_changing_the_denominator(self):
        counts = Counter()
        vote = {"energy": False, "mvad": True, "accepted": True, "silero": True}
        row = {"ref_text": "試 email", "hyp_text": "試 email", "edits": 0, "units": 6}
        tally(counts, "mce", row, vote)
        self.assertEqual(counts["units"], 2)
        self.assertEqual(counts["munia_lost_exact"], 1)
        self.assertEqual(counts["munia_edits"], 2)
        self.assertEqual(counts["mvad_edits"], 0)
        self.assertEqual(counts["silero_edits"], 0)
        self.assertEqual(counts["text_only_outputs"], 1)
        self.assertEqual(counts["munia_outputs"], 0)

        silence = Counter()
        tally(silence, "silence", {"ref_text": "", "hyp_text": "我哋嘅生活"}, vote)
        self.assertEqual(silence["raw_outputs"], 1)
        self.assertEqual(silence["munia_outputs"], 0)
        self.assertEqual(silence["units"], 0)

        meeting = Counter()
        del vote["accepted"]
        tally(meeting, "ami", {"ref_text": "Uh", "hyp_text": "Yes", "edits": None, "units": 0}, vote)
        self.assertEqual(meeting["munia_rejected"], 1)
        self.assertNotIn("munia_edits", meeting)
        self.assertNotIn("text_only_outputs", meeting)

    def test_long_recording_stitches_only_transcript_intervals(self):
        grid = """item [1]:
        name = "文本"
        intervals: size = 3
        text = "睇下 timetable"
        text = ""
        text = "先"
        item [2]:
        name = "性别"
        text = "男"
        """
        self.assertEqual(public.text_tier(grid), "睇下 timetable 先")
        for bad in (grid.replace("文本", "年龄"), grid.replace("size = 3", "size = 4")):
            with self.assertRaises(ValueError):
                public.text_tier(bad)

    def test_frozen_selection_excludes_earlier_sampling_windows(self):
        pool = set(range(14051))
        for i in range(24):
            start = int((i + 0.5) * 14051 / 24)
            pool.difference_update(range(start, start + 64))
        with (public.TOOLS / "latency/dictation/mce-fresh.tsv").open() as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual([int(r["row"]) for r in rows], random.Random(20261229).sample(sorted(pool), 256))
        self.assertEqual(len({r["sha256"] for r in rows}), 256)

    def test_bad_sample_count_or_missing_recording(self):
        for pcm in (b"", bytes(3), bytes(7), bytes(8)):
            with self.subTest(pcm=pcm), self.assertRaises(ValueError):
                public.packet(pcm, 1)
        self.assertEqual(public.packet(bytes(8), 3, resampled=True), public.packet(bytes(8), 2))
        with self.assertRaises(ValueError):
            public.packet(bytes(8), 3)
        with self.assertRaises(ValueError):
            public.packet(bytes(8), 4, resampled=True)
        labels = {"a": "one", "b": "two", "c": "three"}
        with (
            patch.object(public, "archive_data", return_value=(labels, dict.fromkeys("abd"))),
            self.assertRaises(ValueError),
        ):
            public.corpus("test-clean", True)

    def test_same_hypotheses_scored_twice(self):
        # One of four words is wrong. An unweighted mean of clip rates would say 50%.
        labels = {"a": "one", "b": "two three four"}
        corrected = {"a": "won"}
        audio = {k: public.packet(bytes(8)) for k in labels}

        @contextmanager
        def fake_client(client, library, model, lang, recordings):
            def submit(key, last):
                hyp = "won" if key == "a" else labels[key]
                if library == "candidate" and key == "b":
                    hyp = "two three"
                return {
                    "end_ns": last + 2,
                    "samples": 2,
                    "hyp_text": hyp,
                    "wall_ms": 1.0,
                    "status": 18 if hyp == "two three" else 0,
                }

            yield library, submit

        with (
            tempfile.TemporaryDirectory() as path,
            patch.object(public, "resident", fake_client),
            patch.object(public, "normalizer", return_value=str.split),
            patch.object(public, "sha", side_effect=str),
            patch("builtins.print"),
        ):
            stats = public.evaluate(
                Path(path),
                None,
                None,
                "voxpopuli",
                labels,
                audio,
                corrected,
                {"stock": "upstream", "blood": "candidate"},
            )
            self.assertEqual(stats["stock"]["error_pct"], 25)
            self.assertEqual(stats["blood"]["error_pct"], 50)
            self.assertEqual(stats["blood"]["partial"], 1)
            self.assertEqual(stats["identical_text"], 1)
            self.assertEqual(stats["stock"]["paired_labels"]["corrected_edits"], 0)
            self.assertEqual(stats["stock"]["paired_labels"]["edits"], 1)
            rows = list(map(json.loads, (Path(path) / "blood.jsonl").read_text().splitlines()))
            self.assertCountEqual([r["id"] for r in rows], labels)
            self.assertEqual(sum(r["samples"] for r in rows), 4)

    def test_common_voice_checks_the_whole_index_before_sampling(self):
        names = [f"raw/cv_{i:05}.wav" for i in range(17400)]
        refs = {f"cv_{i:05}": ("speaker", "字") for i in range(16182)}
        with (
            patch.object(public, "source"),
            patch.object(public, "cv_labels", return_value=refs),
            patch.object(public.zipfile, "ZipFile") as archive,
            patch.object(public, "recording", return_value=public.packet(bytes(4))),
        ):
            wavs = archive.return_value.__enter__.return_value
            wavs.namelist.return_value = names
            labels, audio, _ = public.corpus("cv-yue", limit=3)
            self.assertEqual(labels, dict.fromkeys(["cv_00000", "cv_00001", "cv_00002"], "字"))
            wavs.read.reset_mock()
            labels, audio, _ = public.corpus("cv-yue", limit=3, unlabeled=True)
            self.assertEqual(labels, {"cv_00000": "字", "cv_00001": "字", "cv_16182": None})
            self.assertEqual(labels.keys(), audio.keys())
            self.assertEqual(wavs.read.call_count, 3)
            names[-1] = names[-2]
            with self.assertRaisesRegex(ValueError, "duplicate Common Voice"):
                public.corpus("cv-yue", limit=3)
            names[-1] = "raw/cv_17399.wav"
            names[9000] = "raw/unknown.wav"
            with self.assertRaisesRegex(ValueError, "Common Voice references"):
                public.corpus("cv-yue", limit=3)

    def test_unlabeled_audio_counts_toward_speed_only_in_both_orders(self):
        labels = {"a": "甲", "b": "乙", "c": None}
        audio = {key: public.packet(bytes(8)) for key in labels}
        seen = []

        @contextmanager
        def fake_client(client, library, model, lang, recordings):
            seen.append(library)

            def submit(key, last):
                return {
                    "end_ns": last + 2,
                    "samples": 2,
                    "hyp_text": labels[key] or "未標記",
                    "wall_ms": 1.0 if labels[key] else 4.0,
                    "status": 0,
                }

            yield library, submit

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(public, "resident", fake_client),
            patch.object(public, "normalizer", return_value=list),
            patch.object(public, "sha", side_effect=str),
            patch("builtins.print"),
        ):
            orders = []
            for reverse in (False, True):
                out = Path(tmp) / str(reverse)
                out.mkdir()
                result = public.evaluate(
                    out,
                    None,
                    None,
                    "cv-yue",
                    labels,
                    audio,
                    {},
                    {"stock": "a", "blood": "b"},
                    reverse=reverse,
                )
                rows = list(map(json.loads, (out / "blood.jsonl").read_text().splitlines()))
                orders.append([r["id"] for r in rows])
                self.assertIsNone(next(r for r in rows if r["id"] == "c")["edits"])
                stats = result["blood"]
                self.assertEqual((stats["clips"], stats["missing_references"]), (3, 1))
                self.assertNotIn("empty_references", stats)
                self.assertEqual((stats["edits"], stats["units"]), (0, 2))
                self.assertEqual((stats["audio_s"], stats["wall_s"]), (6 / 16000, 0.006))
            self.assertEqual(seen, ["a", "b", "b", "a"])
            self.assertEqual(orders[1], orders[0][::-1])

    def test_desk_noise_level_and_clipping(self):
        from array import array

        from speech import mixture, rms

        # Noise is one tenth the speech power, and a loud sum never clips.
        voice = array("f", [0.2, 0.2])
        mix = mixture(voice, [1, -1, 1])
        self.assertEqual(len(mix), len(voice))
        self.assertAlmostEqual(rms([m - v for m, v in zip(mix, voice)]) ** 2, rms(voice) ** 2 / 10)
        self.assertLess(max(mixture([1, 1], [1, 1])), 1)

    def test_auto_language_and_fillers(self):
        labels = {"a": "um", "b": "hello there"}
        audio = {k: public.packet(bytes(8)) for k in labels}

        @contextmanager
        def fake_client(client, library, model, lang, recordings):
            self.assertEqual(lang, "")
            self.assertIsNone(recordings["a"][2])

            def submit(key, last):
                return {
                    "end_ns": last + 2,
                    "samples": 2,
                    "hyp_text": "two words" if key == "a" else "hello",
                    "detected": "zh",
                    "wall_ms": 1.0,
                    "status": 0,
                }

            yield library, submit

        with (
            tempfile.TemporaryDirectory() as path,
            patch.object(public, "resident", fake_client),
            patch.object(public, "normalizer", return_value=lambda s: [] if s == "um" else s.split()),
            patch.object(public, "sha", side_effect=str),
            patch("builtins.print"),
        ):
            report = public.evaluate(
                Path(path), None, None, "ami", labels, audio, {}, {"blood": "candidate"}, auto=True
            )
            self.assertEqual(report["blood"]["error_pct"], 50)
            self.assertEqual(report["blood"]["empty_references"], 1)
            self.assertEqual(report["blood"]["insertions_on_empty"], 2)
            rows = {
                r["id"]: r for r in map(json.loads, (Path(path) / "blood.jsonl").read_text().splitlines())
            }
            self.assertIsNone(rows["a"]["edits"])
            self.assertEqual(rows["b"]["detected"], "zh")


if __name__ == "__main__":
    unittest.main()

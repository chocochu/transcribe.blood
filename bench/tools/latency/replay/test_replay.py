"""Local checks of the replay protocol and metrics. No Metal or model weights."""

import tempfile
import unittest
from array import array
from collections import Counter
from pathlib import Path
from unittest.mock import MagicMock, patch

from replay import SMOKE, jobs, reference, verify, write_wav
from report import (
    attach_gpu,
    idle_stats,
    live_stats,
    preview_stats,
    revoked,
    summarize,
    verify_previews,
)


class ReplayTests(unittest.TestCase):
    def test_filter_label_is_specific_to_live_trials(self):
        live = {
            "mode": "live",
            "condition": "paced",
            "vad": "silero-v6.2",
            "start_ns": 0,
            "end_ns": 2_000_000_000,
            "warm_ns": 0,
            "result": {"text": "hello", "samples": 16_000},
            "previews": [],
        }
        with patch("report.read", return_value=[live]):
            result = summarize(None, "hk17", "pause")
            self.assertEqual(result["live_vad"], live["vad"])
        for wrong in ({"mode": "live"}, dict(live, mode="offline")):
            with patch("report.read", return_value=[live, wrong]), self.assertRaises(ValueError):
                summarize(None, "hk17", "pause")

    def test_every_offline_reference_has_a_live_pair(self):
        for model in SMOKE:
            expected = Counter()
            for key, hint, window in reference(model):
                for mode in ["flush"] if window else ["offline", "live"]:
                    expected[key, hint, mode] += 1
            actual = Counter(
                (r["id"], r["language"], r["mode"]) for r in jobs(model, "check") if r["condition"] == "trial"
            )
            self.assertEqual(actual, expected)
            self.assertEqual(len(actual), 604 if model == "hk17" else 156)

    def test_seeded_noise_does_not_get_rounded_to_pcm16(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "noise-1000.wav"
            pcm = array("f", [0.00123456, -0.00345678])
            write_wav(path, pcm)
            self.assertEqual(path.read_bytes()[44:], pcm.tobytes())
            with self.assertRaises(ValueError):
                write_wav(path, array("f", [0.25]))

    def test_replay_rejects_a_stale_preview_and_an_incomplete_final(self):
        job = {"id": "a", "language": "yue", "mode": "live", "paced": True}
        ref = {("a", "yue", 0): {"text": "Hello.", "detected": "", "status": "ok"}}
        result = {
            "is_final": True,
            "utterance": 2,
            "revision": 2,
            "text": "Hello.",
            "language": "",
            "samples": 32000,
            "queued_ns": 2_000_000_000,
            "started_ns": 2_010_000_000,
            "ready_ns": 2_100_000_000,
            "preview_in_flight": True,
        }
        draft = {
            **result,
            "is_final": False,
            "revision": 1,
            "samples": 16000,
            "text": "Hell",
            "queued_ns": 1_000_000_000,
            "started_ns": 1_010_000_000,
            "ready_ns": 1_200_000_000,
        }
        row = {
            **job,
            "start_ns": 0,
            "end_ns": 2_101_000_000,
            "result": result,
            "previews": [{"snapshot": draft, "observed_ns": 1_220_000_000}],
        }
        verify(job, row, 32000, ref)
        stats = live_stats([row], {"a": row})
        self.assertEqual(stats["first_ms"], [1220, 1220])
        self.assertEqual(stats["stable_start_ms"], [2101, 2101])
        self.assertEqual(stats["stable_only_at_final"], 1)
        self.assertEqual(stats["release_ms"], [101, 101])
        self.assertNotIn("end_to_text_ms", stats)
        self.assertEqual(stats["busy_queue_ms"], [10, 10])
        self.assertEqual(stats["slowest"]["inference_ms"], 90)
        self.assertEqual(stats["slowest"]["delivery_ms"], 1)
        row["start_ns"] -= 30_000_000
        late = live_stats([row], {"a": row})
        self.assertEqual(late["submission_lag_ms"], [30, 30])
        self.assertEqual(late["release_ms"], [131, 131])
        self.assertEqual(late["busy_queue_ms"], [10, 10])
        row["start_ns"] += 30_000_000
        self.assertEqual(stats["changed_at_release"], 1)
        self.assertEqual(stats["rewritten_at_release"], 0)
        result["samples"] -= 1
        with self.assertRaises(ValueError):
            verify(job, row, 32000, ref)
        result["samples"] += 1
        draft["samples"] += 320
        with self.assertRaises(ValueError):
            verify(job, row, 32000, ref)
        draft["samples"] -= 320
        draft["utterance"] = 1
        with self.assertRaises(ValueError):
            verify(job, row, 32000, ref)

    def test_preview_uses_only_audio_available_at_that_revision(self):
        tc = MagicMock()
        tc.native_commit.return_value = "fcdf11c"
        model = tc.Model.return_value.__enter__.return_value
        model.device.kind = "metal"
        run = model.session.return_value.__enter__.return_value.run
        run.return_value.text, run.return_value.language = "係", ""
        pcm = {"outside": array("f", [0.25, 0.5, 0.75])}
        snapshot = {"text": "係", "language": "", "samples": 2}
        rows = [{"id": "outside", "language": "yue", "previews": [{"snapshot": snapshot}]}]
        self.assertEqual(verify_previews(tc, "hk17", rows, pcm), 1)
        self.assertEqual(list(run.call_args.args[0]), [0.25, 0.5])
        for invalid in (0, 4):
            snapshot["samples"] = invalid
            with self.assertRaisesRegex(ValueError, "Invalid preview length"):
                verify_previews(tc, "hk17", rows, pcm)

    def test_live_pause_rotates_conditions_on_the_same_clips(self):
        for model, count in (("hk17", 69), ("unified", 35)):
            trials = [r for r in jobs(model, "pause") if r["condition"] != "prime"]
            self.assertEqual(len(trials), 3 * count)
            orders = Counter()
            for j in range(0, len(trials), 3):
                block = trials[j : j + 3]
                self.assertEqual(len({r["id"] for r in block}), 1)
                self.assertEqual({r["condition"] for r in block}, {"paced", "idle", "wake"})
                orders[tuple(r["condition"] for r in block)] += 1
            self.assertEqual(len(orders), 6)
            self.assertLessEqual(max(orders.values()) - min(orders.values()), 1)
            self.assertEqual(len({r["id"] for r in trials}), count)
            for r in trials:
                self.assertTrue(r["mode"] == "live" and r["paced"])
                self.assertEqual(r["idle_ms"], 0 if r["condition"] == "paced" else 10000)
                self.assertEqual(r["wake"], r["condition"] == "wake")

    def test_idle_deltas_keep_each_clip_paired(self):
        rows = [
            {
                "id": i,
                "condition": k,
                "end_ns": (t + 100) * 1_000_000,
                "result": {"queued_ns": 100_000_000},
                "wake": k == "wake",
                "warm_ns": 50_000_000 if k == "wake" else 0,
            }
            for i, times in enumerate([(1, 3, 4, 6), (5, 9, 11, 10), (10, 11, 12, 8)])
            for k, t in zip(("hot", "paced", "idle", "wake"), times, strict=True)
        ]
        stats = idle_stats(rows)
        self.assertEqual(stats["paced_minus_hot_ms"], [2, 4])
        self.assertEqual(stats["wake_minus_idle_ms"], [-1, 2])
        self.assertEqual(stats["wake_faster"], 2)
        self.assertEqual(stats["warmup_ms"], [50, 50])

    def test_edit_counts_do_not_penalize_completing_a_word_or_punctuation(self):
        self.assertEqual(revoked("我試過Mac", "我試過MacBook Air"), 0)
        self.assertEqual(revoked("試過Chrome。", "試過Chrome就得"), 0)
        self.assertEqual(revoked("試過Chrome", "試過Edge"), 1)
        self.assertEqual(revoked("To day?", "To day I shouted."), 0)

    def test_stable_start_survives_revisions_and_counts_missing_previews(self):
        def replay(text, previews):
            return {
                "start_ns": 100_000_000,
                "end_ns": 2_100_000_000,
                "result": {"text": text},
                "previews": [
                    {
                        "snapshot": {"text": value, "samples": i * 4800, "started_ns": 0, "queued_ns": 0},
                        "observed_ns": 100_000_000 + i * 300_000_000,
                    }
                    for i, value in enumerate(previews, 1)
                ],
            }

        mixed = replay("試 Chrome 得", ["我哋嘅", "試 Chrome", "試 Edge", "試 chrome！", "試 Chrome 得"])
        stats = preview_stats([mixed])
        self.assertEqual(stats["first_ms"], [300, 300])
        self.assertEqual(stats["first_unit_changed"], 1)
        self.assertEqual(stats["stable_start_ms"], [1200, 1200])
        self.assertEqual(stats["stable_only_at_final"], 0)
        short = preview_stats([replay("Yes.", ["", "yes"]), replay("Hello", []), replay("…", [])])
        self.assertEqual(short["clips_with_preview"], 1)
        self.assertEqual(short["clips_with_final_units"], 2)
        self.assertEqual(short["stable_start_ms"], [1300, 2000])
        self.assertEqual(short["stable_only_at_final"], 1)

    def test_gpu_intervals_are_merged_and_cannot_cross_trials(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "metal.log"
            final = {"started_ns": 1_050_000_000, "ready_ns": 1_600_000_000}
            rows = [
                {
                    "id": "a",
                    "start_ns": 1_000_000_000,
                    "end_ns": 2_000_000_000,
                    "wake": False,
                    "result": final,
                }
            ]
            path.write_text("gpu_interval 1.01 1.03\ngpu_interval 1.1 1.4\ngpu_interval 1.3 1.5\n")
            attach_gpu(rows, path)
            self.assertAlmostEqual(rows[0]["gpu_ms"], 420)
            self.assertAlmostEqual(rows[0]["final_gpu_ms"], 400)
            self.assertEqual(rows[0]["before_first_gpu_ms"], 50)
            self.assertEqual(rows[0]["first_gpu_to_ready_ms"], 500)
            path.write_text("gpu_interval 1.01 1.03\n")
            with self.assertRaises(ValueError):
                attach_gpu(rows, path)
            path.write_text("gpu_interval 1.5 2.1\n")
            with self.assertRaises(ValueError):
                attach_gpu(rows, path)


if __name__ == "__main__":
    unittest.main()

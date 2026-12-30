"""Latency checks that need neither models nor Metal."""

import unittest
from io import BytesIO
from typing import ClassVar

from latency import batches, gpu_ms, gpu_trials, read_row, summarize


class ClientTiming(unittest.TestCase):
    # Text is length-prefixed. A transcript can itself contain whitespace,
    # UTF-8 and line breaks. The next record starts at the very next byte.
    audio: ClassVar[dict] = {"x": (bytes(12), "粵\nA", "yue")}
    frame = b"2 10 11 12 9 44 0 0 0 yue 0 5\n" + "粵\nA".encode()

    def test_capture_unfrozen_text(self):
        audio = {"x": (bytes(12), None, "yue")}
        row = read_row(BytesIO(self.frame), "x", audio, 0)
        self.assertEqual(row["hyp_text"], "粵\nA")
        self.assertEqual(row["detected"], "yue")
        for code in (b"en", b"zh", b"-"):
            auto = read_row(BytesIO(self.frame.replace(b"yue", code)), "x", {"x": (bytes(12), None, None)}, 0)
            self.assertEqual(auto["detected"], "" if code == b"-" else code.decode())
        for status in (18, 19):
            partial = self.frame.replace(b"yue 0", f"yue {status}".encode())
            self.assertEqual(read_row(BytesIO(partial), "x", audio, 0)["status"], status)
            with self.assertRaises(ValueError):
                read_row(BytesIO(partial), "x", self.audio, 0)
        self.assertNotIn("hyp_text", read_row(BytesIO(self.frame), "x", self.audio, 0))
        for bad in (self.frame[:-1], self.frame.replace(b"yue", b"en"), self.frame.replace(b"2 10", b"1 10")):
            with self.subTest(data=bad), self.assertRaises(ValueError):
                read_row(BytesIO(bad), "x", audio, 0)

    def test_protocol(self):
        pipe = BytesIO(self.frame * 2)
        row = read_row(pipe, "x", self.audio, 0)
        self.assertEqual(row["wall_ms"], 2e-6)
        self.assertEqual(pipe.tell(), len(self.frame))
        with self.assertRaises(ValueError):
            read_row(pipe, "x", self.audio, row["end_ns"])
        self.assertEqual(row["flush_ms"], 1e-6)
        for data in (
            self.frame[:-1],
            self.frame.replace(b"yue 0 5", b"yue 0 4"),
            self.frame.replace(b"yue", b"en"),
            self.frame.replace(b"10 11", b"11 10"),
            self.frame.replace(b"0 0 0", b"0 nan 0"),
            self.frame.replace(b"A", b"B"),
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                read_row(BytesIO(data), "x", self.audio, 0)

    def test_alternate_interleaves_pairs_and_reverses_both_orders(self):
        for keys in (["x"], ["a", "b"], ["a", "b", "c"]):
            blocks = list(batches(["prime"], keys, False))
            self.assertEqual([b[0][0] for b in blocks], ["stock", "blood", "blood", "stock"])
            self.assertEqual([r[1] for r in blocks[-1][1:]], keys[::-1])
            (mixed,) = batches(["prime"], keys, True)
            trials = [r for r in mixed if not r[3]]
            self.assertCountEqual(trials, [r for b in blocks for r in b if not r[3]])
            self.assertEqual([r[1] for r in trials[::2]], keys + keys[::-1])
            for j, (a, b) in enumerate(zip(trials[::2], trials[1::2], strict=True)):
                self.assertEqual(a[1:], b[1:])
                self.assertEqual((a[0], b[0]), ("blood", "stock") if a[2] else ("stock", "blood"))
                if j < len(keys):
                    self.assertEqual(a[2], j % 2)

    def test_identical_clip_sets_in_both_orders(self):
        trial = read_row(BytesIO(self.frame), "x", self.audio, 0)
        batch = []
        for i in (0, 1):
            for side, ms in (("stock", 42), ("blood", 30 + i)):
                row = dict(trial, workload="unified", side=side, wall_ms=ms, prime=False)
                row["pass"] = i
                batch.extend([dict(row, prime=True, wall_ms=1000), row])
        summary = summarize(batch)
        self.assertEqual(summary["paired_median_by_pass_ms"], [-12, -11])
        self.assertEqual(summary["blood"]["wall_ms"][0], 30.5)
        for bad in (batch + batch[-1:], batch[:-1], batch[:4] + [dict(r, id="y") for r in batch[4:]]):
            with self.assertRaises(ValueError):
                summarize(bad)

    def test_gpu_time_excludes_loading_and_counts_overlaps_once(self):
        rows = [{"id": "x", "start_ns": 10**9, "end_ns": 3 * 10**9}]
        logs = ["gpu_interval 0.1 0.5", "gpu_interval 2 3", "gpu_interval 1 2.5"]
        ((_, spans),) = gpu_trials(rows, logs)
        self.assertEqual(gpu_ms(spans), 2000)
        with self.assertRaises(ValueError):
            list(gpu_trials(rows, ["gpu_interval 2 4"]))

    def test_speed_uses_total_audio_and_wall_time_excluding_warmup(self):
        trial = read_row(BytesIO(self.frame), "x", self.audio, 0)
        rows = []
        for side in ("stock", "blood"):
            for order in (0, 1):
                for key, seconds, ms in (("x", 1, 100), ("y", 5, 200)):
                    r = dict(trial, workload="hk17", side=side, id=key, samples=seconds * 16000, wall_ms=ms)
                    r["pass"] = order
                    rows.extend([dict(r, prime=True, wall_ms=900), dict(r, prime=False)])
        self.assertEqual(summarize(rows)["blood"]["rtfx"], 20)
        self.assertNotIn("rtfx", summarize([dict(r, gpu_ms=1) for r in rows])["stock"])


if __name__ == "__main__":
    unittest.main()

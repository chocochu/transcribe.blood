"""Local checks for the frozen suite and diagnostics, without weights or audio."""

import json
import multiprocessing
import tempfile
import unittest
from array import array
from copy import deepcopy
from pathlib import Path
from trace import tensor_error

from fixtures import CASES, labels
from run import (
    GOLDEN,
    METAL_GOLDEN,
    accepted,
    baseline,
    character_errors,
    differences,
    read_ids,
    read_rows,
)
from timing import attach_gpu, schedule, summarize


def check_spawn_import():
    from timing import observe

    if Path(observe.__code__.co_filename).resolve() != Path(__file__).with_name("run.py").resolve():
        raise ImportError("Timing worker imported a different run.py")


class Whisper(unittest.TestCase):
    rows = read_rows(GOLDEN)

    def test_backend_references(self):
        for engine in ("stock", "probe"):
            self.assertEqual(baseline(engine), GOLDEN)
        for engine in ("metal", "metal-probe", "native"):
            self.assertEqual(baseline(engine), METAL_GOLDEN)
        metal = read_rows(METAL_GOLDEN)
        self.assertEqual(list(self.rows), list(metal))
        changed = set()
        for key, cpu in self.rows.items():
            for field in ("request", "samples", "input_sha256", "status", "aborted"):
                self.assertEqual(cpu[field], metal[key][field])
            if not cpu["status"]:
                self.assertEqual(len(metal[key]["ids"]), len(metal[key]["chunks"]))
            if set(differences(cpu, metal[key], {}, strict=False)) - {"ids"}:
                changed.add(key)
        self.assertEqual(changed, {"es-wrong", "es-translate", "dots-en", "ko-short-auto", "zh-long-auto"})
        self.assertEqual(accepted(self.rows["dots-over-30"]), accepted(metal["dots-over-30"]))

    def test_timing_worker_import(self):
        worker = multiprocessing.get_context("spawn").Process(target=check_spawn_import)
        worker.start()
        worker.join()
        self.assertEqual(worker.exitcode, 0)

    def test_requests_and_language(self):
        rows = self.rows
        self.assertEqual({c.id: c.request() for c in CASES}, {k: v["request"] for k, v in rows.items()})
        self.assertEqual(rows["es-auto"]["language"], "es")
        self.assertEqual(rows["es-forced"]["language"], "")
        self.assertEqual(rows["es-auto"]["text"], rows["es-forced"]["text"])
        self.assertNotEqual(rows["es-auto"]["text"], rows["es-wrong"]["text"])
        self.assertEqual(rows["jfk-prefix"]["timestamps"], "none")
        self.assertEqual(character_errors("Ａb， 試！", "ab試"), (0, 3))
        for clip, reference in labels().items():
            self.assertGreater(character_errors(reference, rows[clip + "-auto"]["text"])[1], 0)

    def test_windows_and_token_filter(self):
        rows = self.rows
        self.assertEqual([c["t0_ms"] for c in rows["dots-en"]["chunks"]], [0, 27000])
        self.assertEqual([c["t0_ms"] for c in rows["dots-none"]["chunks"]], [0, 30000])
        self.assertEqual(len(rows["dots-at-30"]["chunks"]), 1)
        self.assertEqual(rows["dots-over-30"]["chunks"][1]["t1_ms"], 30010)
        self.assertEqual(accepted(rows["dots-at-30"]), accepted(rows["dots-over-30"]))
        self.assertTrue(accepted(rows["silence-auto"]))
        self.assertFalse(accepted(rows["silence-gated"]))
        self.assertFalse(accepted(rows["noise-auto"]))
        self.assertNotIn(50257, accepted(rows["jfk-en"]))
        self.assertTrue(rows["cancelled"]["aborted"])
        self.assertTrue(rows["bad-language"]["prior_result_retained"])

    def test_differences(self):
        ref = self.rows["jfk-auto"]
        got = deepcopy(ref)
        got["chunks"][0]["no_speech_prob"] = 0.5
        drift = {}
        self.assertFalse(differences(ref, got, drift, strict=False))
        self.assertGreater(drift["no_speech_prob"], 0)
        self.assertTrue(differences(ref, got, drift, strict=True))
        got["segments"][0]["t1_ms"] += 20
        got["ids"][0]["sampled"][0] += 1
        self.assertEqual(differences(ref, got, drift, strict=False), ["ids", "segments"])
        got["chunks"][0]["avg_logprob"] = float("nan")
        with self.assertRaises(ValueError):
            differences(ref, got, drift, strict=False)

    def test_probe_and_tensor_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            ids = d / "ids.txt"
            ids.write_text("0 0 50258 | 9\n0 1 50258 | 42 50257\n")
            chunks = [{"n_fallbacks": 1, "t0_ms": 0}]
            self.assertEqual(read_ids(ids, chunks)[0]["sampled"], [42, 50257])
            native = d / "native"
            native.mkdir()
            info = {"name": "a", "shape": [1, 2], "dtype": "f32", "layout": "row-major"}
            (d / "a.json").write_text(json.dumps(info))
            (d / "a.f32").write_bytes(array("f", [3, 4]).tobytes())
            (native / "a.f32").write_bytes(array("f", [3, 5]).tobytes())
            self.assertAlmostEqual(tensor_error(d, native, "a")["relative_l2"], 0.2)
            for bad in ([3], [3, float("inf")]):
                (native / "a.f32").write_bytes(array("f", bad).tobytes())
                with self.assertRaises(ValueError):
                    tensor_error(d, native, "a")

    def test_paired_runs(self):
        cases = CASES[:2]
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            passes = list(schedule(d, cases))
            self.assertEqual([p[1] for p in passes], ["metal", "native", "native", "metal"])
            for i, (path, side, seq) in enumerate(passes):
                self.assertEqual(seq, cases if i < 2 else cases[::-1])
                with path.open("x") as f:
                    for c in seq:
                        timing = {"wall_ms": 9 if side == "metal" else 7, "process_peak_bytes": 1}
                        row = dict(self.rows[c.id], trial=0, timing=timing)
                        if i == 2 and c == cases[0]:
                            row["text"] = "changed"
                        print(json.dumps(row), file=f)
            summary = summarize(d, cases, 1)
            self.assertEqual(summary["clips"]["jfk-en"]["paired_native_minus_stock_ms"], -2)
            self.assertEqual(summary["differences"], {"3-native/0/jfk-en": ["text"]})
            path.write_text("")
            with self.assertRaises(ValueError):
                summarize(d, cases, 1)

    def test_gpu_intervals(self):
        row = {"id": "test", "timing": {"start_ns": 1_000_000_000, "end_ns": 2_000_000_000}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pass.gpu"
            path.write_text("gpu_interval 1.2 1.4\ngpu_interval 0.1 0.9\ngpu_interval 1.1 1.3\n")
            attach_gpu([row], path)
            self.assertAlmostEqual(row["timing"]["gpu_ms"], 300)
            for spans in ("", "gpu_interval 0.9 1.1", "gpu_interval 1.9 2.1", "gpu_interval 2.2 2.3"):
                path.write_text(spans)
                with self.assertRaises(ValueError):
                    attach_gpu([row], path)


if __name__ == "__main__":
    unittest.main()

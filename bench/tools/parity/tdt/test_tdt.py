"""Offline regression checks for scoring, parity gates and pairing. No model required."""

import copy
import json
import multiprocessing
import tempfile
import unittest
from pathlib import Path

from fixtures import SHORT, labels
from run import METAL_GOLDEN, differences, encode, read_rows, word_errors
from timing import attach_gpu, schedule, summarize


class TDT(unittest.TestCase):
    def test_spawn_uses_tdt_run_module(self):
        worker = multiprocessing.get_context("spawn").Process(target=read_rows, args=(METAL_GOLDEN,))
        worker.start()
        worker.join()
        self.assertEqual(worker.exitcode, 0)

    def test_multilingual_scoring(self):
        self.assertEqual(word_errors("L’accident à Rome", "l'accident À Rome."), (0, 3))
        self.assertEqual(word_errors("у країні", "в Україні"), (2, 2))
        self.assertEqual(word_errors("25 to 30 year", "25-30 years"), (2, 4))
        rows = read_rows()
        scores = [word_errors(label, rows[key]["text"]) for key, label in labels().items()]
        self.assertEqual(tuple(map(sum, zip(*scores, strict=True))), (5, 188))

    def test_preserves_point_tokens_and_rejects_drift(self):
        rows = read_rows()
        ref = rows["ru-short"]
        i = next(i for i, t in enumerate(ref["tokens"]) if t[1] == t[2])
        for field, value in ((0, -1), (2, 2800), (3, ""), (5, -1), (6, float("nan"))):
            got = copy.deepcopy(ref)
            got["tokens"][i][field] = value
            self.assertTrue(list(differences(ref, got, [])))
        got = copy.deepcopy(ref)
        got["tokens"][i][-1] = 0.9
        deltas = []
        self.assertFalse(list(differences(ref, got, deltas)))
        self.assertGreater(max(deltas), 0.09)
        rejected = rows["error-language"]
        self.assertTrue(list(differences(rejected, {**rejected, "result": ""}, [])))

    def test_device_specific_reference(self):
        cpu, metal = read_rows(), read_rows(METAL_GOLDEN)
        self.assertEqual(cpu.keys(), metal.keys())
        for field, index, end in (("tokens", 35, 2), ("words", 13, 1)):
            self.assertEqual(cpu["ru-short"][field][index][end], 5840)
            self.assertEqual(metal["ru-short"][field][index][end], 5760)
        failed = {key for key, row in cpu.items() if list(differences(row, metal[key], []))}
        self.assertEqual(failed, {"ru-short"})

    def test_both_orders_and_a_corrupted_trial(self):
        frozen = read_rows()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            self.assertEqual([side for _, side, _ in schedule(out)], ["stock", "native", "native", "stock"])
            for path, side, clips in schedule(out):
                with path.open("x") as f:
                    for key in clips:
                        row = {
                            "id": key,
                            "repeat": 0,
                            "sha256": frozen[key]["sha256"],
                            "wall_ns": (8 if side == "stock" else 11) * 1_000_000,
                            "maxrss_bytes": 1,
                            "result": frozen[key],
                        }
                        print(encode(row), file=f)
            summary = summarize(out, 1)["clips"][SHORT]
            self.assertEqual(summary["pairs"], 2)
            self.assertEqual(summary["paired_native_minus_stock_ms"], 3)
            path = out / "native-2.jsonl"
            rows = list(map(json.loads, path.read_text().splitlines()))
            rows[0]["result"]["tokens"][0][1] += 80
            path.write_text("".join(encode(r) + "\n" for r in rows))
            with self.assertRaisesRegex(ValueError, "tokens"):
                summarize(out, 1)
            path.write_text("".join(encode(r) + "\n" for r in reversed(rows)))
            with self.assertRaisesRegex(ValueError, "schedule"):
                summarize(out, 1)

    def test_gpu_attribution(self):
        rows = [{"start_ns": n * 10**9, "wall_ns": 500_000_000} for n in (1, 2)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trial.gpu"
            data = "gpu_interval 2.1 2.3\ngpu_interval 0.2 0.4\ngpu_interval 1.1 1.3\ngpu_interval 1.2 1.4\n"
            path.write_text(data)
            attach_gpu(rows, path)
            self.assertAlmostEqual(rows[0]["gpu_ms"], 300)
            self.assertAlmostEqual(rows[1]["gpu_ms"], 200)
            for bad in ("0.9 1.1", "1.4 1.6", "1.9 2.3", "2.6 2.7", "1.4 1.3"):
                path.write_text(data + "gpu_interval " + bad + "\n")
                with self.assertRaisesRegex(ValueError, "GPU interval"):
                    attach_gpu(rows, path)
            path.write_text("gpu_interval 1.05 1.1\n")
            with self.assertRaisesRegex(ValueError, "Missing GPU"):
                attach_gpu(rows, path)


if __name__ == "__main__":
    unittest.main()

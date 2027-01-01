"""Guard the paired-trial denominators used by the published results."""

import csv
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from collect import full_files, paired
from medians import file_results, fleurs_results, groups, live_results, paired_speech, qwen_unified_results, read
from summary import (
    base_qwen_trials,
    comparison,
    manifest,
    report_base_qwen,
    report_full_files,
    speaker_range,
    trials,
)


class SavedTrials(unittest.TestCase):
    def test_benchmark_table_matches_the_downloadable_trials(self):
        table = read("benchmarks.tsv")
        cells = {(r["test"], r["model"], r["engine"]): r for r in table}
        self.assertEqual(len(cells), len(table))
        for key, engines in groups(table, "test", "model").items():
            self.assertGreater(len(engines), 1, key)
            self.assertEqual(engines[0]["engine"], "transcribe.blood", key)
            self.assertEqual(engines[0]["version"], "v0.4.0", key)
            self.assertEqual(len({r["recordings"] for r in engines}), 1, key)
            # Some historical C++ runs reported timings without an error rate.
            scores = {(r["error_unit"], r["reference_units"]) for r in engines if r["error_pct"]}
            self.assertLessEqual(len(scores), 1, key)
        for r in table:
            self.assertEqual(bool(r["errors"]), bool(r["error_pct"]))
            if r["errors"]:
                self.assertIn(r["error_unit"], {"WER", "CER", "MER"})
                self.assertEqual(r["error_pct"], f'{100 * int(r["errors"]) / int(r["reference_units"]):.2f}')
            self.assertTrue(r["speed_x"] or r["error_pct"] or r["wait_ms"])

        def check(test, model, engine, **fields):
            name, version, *mode = engine.split()
            r = cells[test, model, name]
            self.assertTrue(version.startswith("v"), engine)
            self.assertEqual(r["version"], version)
            self.assertEqual(r["mode"], " ".join(mode))
            for key, value in fields.items():
                self.assertEqual(r[key], str(value), (test, model, engine, key))

        files = read("files-0.4.0.tsv") + read("files-acft-0.4.0.tsv")
        for m, n, e, seconds, speed, errors, wer, peak in file_results(files):
            if e.endswith("default") or (e.endswith("greedy") and "ACFT" not in m):
                continue
            check(f"files{n}", m, e, time_s=f"{seconds:.2f}", speed_x=f"{speed:.0f}",
                  errors=errors, error_pct=f"{wer:.2f}", peak_mib=f"{peak:.0f}")
        for m, style, e, seconds, speed, p50, p95, errors, wer, empty in paired_speech(read("whisperedAudio-0.4.0.tsv")):
            check(style, m, e, time_s=f"{seconds:.2f}", speed_x=f"{speed:.1f}", errors=errors,
                  error_pct=f"{wer:.2f}", median_ms=f"{p50:.1f}", p95_ms=f"{p95:.1f}", empty=empty)
        timed = set()
        for m, sample, e, seconds, speed, p50, p95 in fleurs_results(read("fleurs-0.4.0.tsv")):
            check(sample, m, e, time_s=f"{seconds:.2f}", speed_x=f"{speed:.1f}",
                  median_ms=f"{p50:.1f}", p95_ms=f"{p95:.1f}")
            timed.add((sample, m))
        self.assertEqual(len(timed), 28)
        for (test, model, engine), r in cells.items():
            if test in ("en100", "en55", "es40", "fr43"):
                self.assertEqual(bool(r["speed_x"]), (test, model) in timed, (test, model, engine))
        for run, e, full, now, later, edits, wer in live_results(read("live-0.4.0.tsv")):
            if run == "later" and "parity" not in e:
                check("live", "TinyASR fr-de", e, wait_ms=f"{full:.2f}", edits_per_100=f"{edits:.2f}", error_pct=f"{wer:.2f}")
                check("release", "TinyASR fr-de", e, wait_ms=f"{now:.1f}")
                check("pause", "TinyASR fr-de", e, wait_ms=f"{later:.1f}")

        measured = set()
        for test, model, result in qwen_unified_results(read("qwen-unified-0.4.0.tsv")):
            check(test, model, "transcribe.blood v0.4.0", **result)
            measured.add((test, model))
        expected = {(test, model) for test, model, engine in cells
                    if engine == "transcribe.blood" and model.startswith(("Qwen3-ASR", "Parakeet Unified"))}
        self.assertEqual(measured, expected)
        self.assertEqual(len(measured), 18)

    def test_qwen_and_unified_reject_repeats_and_unscored_edits(self):
        first = read("qwen-unified-0.4.0.tsv")[0]
        with self.assertRaisesRegex(ValueError, "one pass"):
            list(qwen_unified_results([first, first]))
        with self.assertRaisesRegex(ValueError, "Invalid score"):
            list(qwen_unified_results([dict(first, units="0", reference="missing", errors="1", wrong="1")]))

    def test_fleurs_rejects_mixed_clocks_and_missing_recordings(self):
        rows = read("fleurs-0.4.0.tsv")
        results = list(fleurs_results(rows))
        self.assertEqual(len(results), 90)
        self.assertFalse(any(test == "en100" and model.startswith("Whisper") for model, test, *_ in results))
        with self.assertRaisesRegex(ValueError, "Missing"):
            list(fleurs_results(rows[:-1]))

    def test_paired_speech_includes_blank_responses_and_matches_inputs(self):
        rows = read("whisperedAudio-0.4.0.tsv")
        results = list(paired_speech(rows))
        self.assertEqual(len(results), 28)
        key = ("Whisper base.en", "whispered", "blood-stt v0.1.0")
        elapsed, speed, p50, p95, edits, wer, blank = next(r[3:] for r in results if r[:3] == key)
        self.assertEqual((edits, blank), (323, 8))
        self.assertAlmostEqual(wer, 100 * edits / 1944)
        self.assertAlmostEqual(speed, 783.063 / elapsed)
        self.assertEqual((round(p50, 1), round(p95, 1)), (30.5, 107.8))
        with self.assertRaisesRegex(ValueError, "duplicated"):
            list(paired_speech(rows + rows[:1]))
        with self.assertRaisesRegex(ValueError, "Mismatched"):
            list(paired_speech([dict(rows[0], samples_16khz="1"), *rows[1:]]))

    def test_base_qwen_preserves_both_orders_and_separates_builds(self):
        path = Path(__file__).resolve().parents[1] / "tools/latency/dictation/qwen-live.tsv"
        index = manifest()
        groups = base_qwen_trials(path, index)
        rows = groups["c81a4de", "short"]
        self.assertEqual(len(rows), 70)
        self.assertEqual(len(groups["7f7a479", "short"]), 70)
        self.assertEqual(len(groups["7f7a479", "calls"]), 36)
        with redirect_stdout(StringIO()) as output:
            report_base_qwen(path, index)
        report = output.getvalue()
        self.assertIn("c81a4de short · 35 clips · Blood faster in 70/70 live pairs", report)
        self.assertIn("10/444 word errors", report)
        self.assertIn("unchanged at last sample 50/70", report)
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "paired.tsv"

            def check(data):
                with sample.open("w") as f:
                    writer = csv.DictWriter(f, rows[0].keys(), delimiter="\t")
                    writer.writeheader()
                    writer.writerows(data)
                return base_qwen_trials(sample, index, published=False)

            self.assertEqual(len(check(rows)), 1)
            with self.assertRaises(ValueError):
                base_qwen_trials(sample, index)
            for bad in (rows[:-1], [rows[1], *rows[1:]], [rows[-1], *rows[1:-1], rows[0]]):
                with self.assertRaises(ValueError):
                    check(bad)
            for field, value in (
                ("blood_ms", "nan"),
                ("stock_file_ms", "inf"),
                ("stock_queue_ms", "-1"),
                ("blood_worker_ms", rows[0]["blood_ms"]),
                ("samples", "80"),
                ("detected", "fr"),
                ("edits", "40"),
                ("stock_unchanged", "2"),
                ("blood_first_ms", "999999"),
            ):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    check([{**rows[0], field: value}, *rows[1:]])

            # Both passes agree internally, but the repeat has a different score.
            repeated = groups["7f7a479", "short"]
            for row in (repeated[0], repeated[-1]):
                row["edits"] = str(int(row["edits"]) + 1)
            check(r for group in groups.values() for r in group)
            with self.assertRaisesRegex(ValueError, "second build"):
                base_qwen_trials(sample, index)

    def test_full_files_pair_by_recording_and_keep_missing_labels_out_of_scores(self):
        def recording(name, label):
            return {
                "id": name,
                "samples": 16000,
                "latency_ms": 10,
                "ref_text": label,
                "hyp_text": "a",
                "edits": 0 if label else None,
                "units": int(bool(label)),
                "status": 0,
            }

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows = [recording("one", "a"), recording("two", None)]
            for split, model, lang in (("cv-yue", "hk17", "yue"), ("test-clean", "unified", "en")):
                for suffix in ("forward", "reverse"):
                    folder = root / f"{split}-{suffix}"
                    folder.mkdir()
                    reverse = suffix == "reverse"
                    meta = {
                        "split": split,
                        "model": model,
                        "language": lang,
                        "reverse": reverse,
                        "smoke": False,
                        "metric": "cer" if lang == "yue" else "wer",
                        "weights": "test",
                        "stock": {"library": "s"},
                        "blood": {"library": "b"},
                    }
                    (folder / "summary.json").write_text(json.dumps(meta))
                    for side in ("stock", "blood"):
                        (folder / f"{side}.jsonl").write_text(
                            "\n".join(map(json.dumps, rows[::-1] if reverse else rows))
                        )
            pairs = paired(full_files(root, "b"))
            self.assertEqual(len(pairs), 4)
            r = pairs[0]
            self.assertEqual((r["files"], r["scored"], r["samples"], r["blood_ms"]), (2, 1, 32000, 20))
            self.assertEqual(r["identical_text"], 2)
            self.assertEqual(r["blood_faster"], 0)  # Ties are not wins.
            for name in ("test-clean-forward", "test-clean-reverse"):
                shutil.copytree(root / name, root / "repeat" / name)
            self.assertEqual(len(paired(full_files(root, "b"))), 6)
            repeat = root / "repeat/test-clean-forward/blood.jsonl"
            repeat.write_text(repeat.read_text().replace('"hyp_text": "a"', '"hyp_text": "b"'))
            with self.assertRaisesRegex(ValueError, "Different inputs, order or results"):
                paired(full_files(root, "b"))
            (root / "cv-yue-reverse/blood.jsonl").write_text("\n".join(map(json.dumps, rows)))
            with self.assertRaisesRegex(ValueError, "Unpaired recordings"):
                paired(full_files(root, "b"))

    def test_full_file_speed_uses_total_time_in_both_orders(self):
        header = (
            "split\tpass_id\tfiles\tscored\tsamples\tmetric\tunits\tidentical_text\t"
            "stock_ms\tblood_ms\tstock_edits\tblood_edits\tblood_faster\n"
        )
        rows = [
            f"{split}\t{order}\t{files}\t{labels}\t16000\t{metric}\t100\t{files}\t100\t{ms}\t3\t3\t{order}\n"
            for split, files, labels, metric in (
                ("cv-yue", 17400, 16182, "cer"),
                ("test-clean", 2620, 2620, "wer"),
            )
            for order, ms in ((1, 20), (2, 80))
        ]
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()) as output:
            path = Path(tmp) / "rc-full.tsv"
            path.write_text(header + "".join(rows))
            report_full_files(path)
            self.assertIn("Blood · 20.0× real time · 3/100 CER (3.00%)", output.getvalue())
            self.assertIn("Blood faster in 3/34,800 pairs", output.getvalue())
            repeat = [
                f"test-clean\t{i}\t2620\t2620\t16000\twer\t100\t2620\t100\t150\t3\t3\t0\n" for i in (3, 4)
            ]
            path.write_text(header + "".join(rows + repeat))
            report_full_files(path)
            self.assertIn("Blood · 10.0× real time · 3/100 WER (3.00%)", output.getvalue())
            for bad in (
                rows[:-1],
                [rows[0]] + rows,
                [rows[0].replace("16182", "17400")] + rows[1:],
                rows + repeat[:1],
            ):
                path.write_text(header + "".join(bad))
                with self.assertRaises(ValueError):
                    report_full_files(path)

    def test_export_requires_both_clients_once(self):
        key = {"clip": "a", "pass_id": 1}
        a = key, "stock", {"ms": 80}
        b = key, "blood", {"ms": 50}
        self.assertEqual(paired([b, a]), [dict(key, stock_ms=80, blood_ms=50)])
        for incomplete in ([], [a], [a, b, a], [b, a, (dict(key, pass_id=2), "stock", {"ms": 100})]):
            with self.assertRaises(ValueError):
                paired(incomplete)

    def test_exact_pairs(self):
        clips = {"a": {"end_ms": "900", "speaker": "s1"}}
        header = "workload\tclip\tpass_id\tsamples\tstock_ms\tblood_ms\tstock_gpu_ms\tblood_gpu_ms\n"
        first = "hk17\ta\t1\t16000\t50\t30\t22\t11\n"
        second = "hk17\ta\t2\t16000\t80\t40\t44\t33\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "times.tsv"
            path.write_text(header + first + second)
            self.assertEqual(speaker_range(trials(path, "hk17", clips), clips), (35, 35))
            for bad in (
                "",
                first,
                second.replace("16000", "15999"),
                second.replace("80", "nan"),
                second.replace("40", "0"),
                second.replace("44", "inf"),
                second.replace("33", ""),
                second.replace("\ta\t", "\tb\t"),
            ):
                path.write_text(header + first + bad)
                with self.subTest(row=bad), self.assertRaises(ValueError):
                    trials(path, "hk17", clips)

    def test_repeated_live_orders(self):
        clips = {"a": {"end_ms": "900"}}
        header = (
            "workload\tgroup\tmode\tclip\tpass_id\tsamples\tstock_ms\tblood_ms\tstock_gpu_ms\tblood_gpu_ms\n"
        )
        rows = [
            f"unified\ten\tlive\ta\t{i}\t16000\t70\t40\t" + ("10\t9\n" if i % 2 else "\t\n")
            for i in range(1, 5)
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "times.tsv"
            path.write_text(header + "".join(rows))
            self.assertEqual(len(trials(path, "unified", clips, "en", passes=4)), 4)
            for bad in (
                rows[1],
                rows[3].replace("\t\t\n", "\t8\t2\n"),
                rows[3].replace("live", "flush"),
            ):
                path.write_text(header + "".join(rows[:3]) + bad)
                with self.subTest(row=bad), self.assertRaises(ValueError):
                    trials(path, "unified", clips, "en", passes=4)

    def test_repeated_files_keep_probes_separate(self):
        clips = {"a": {"end_ms": "900"}}
        header = (
            "workload\tclip\tpass_id\tsamples\tstock_ms\tblood_ms\t"
            "stock_gpu_ms\tblood_gpu_ms\tstock_adjacent_ms\tblood_adjacent_ms\n"
        )
        rows = [
            f"hk17\ta\t{i}\t16000\t100\t{time}\t" + ("61\t40\t120\t90\n" if i <= 2 else "\t\t\t\n")
            for i, time in enumerate((50, 50, 100, 100), start=1)
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "files.tsv"
            path.write_text(header + "".join(rows))
            out = StringIO()
            with redirect_stdout(out):
                comparison("Files", trials(path, "hk17", clips, passes=4))
            self.assertIn("4.00 s audio / 0.300 s = 13.3×", out.getvalue())
            self.assertIn("Passes 1–2 · Blood 20.0×", out.getvalue())
            self.assertIn("Passes 3–4 · Blood 10.0×", out.getvalue())
            self.assertIn("Alternating clients · Blood faster in 2/2 pairs", out.getvalue())
            for bad in (rows[3].replace("\t\t\t\n", "10\t9\t\t\n"), rows[3].replace("\n", "95\n")):
                path.write_text(header + "".join(rows[:3]) + bad)
                with self.assertRaises(ValueError):
                    trials(path, "hk17", clips, passes=4)

    def test_different_clocks_and_gpu_denominators(self):
        rows = [
            {"samples": n, "stock_ms": a, "blood_ms": b, "stock_gpu_ms": g, "blood_gpu_ms": g}
            for n, a, b, g in [
                (16000, 120, 100, 60),
                (80000, 180, 200, 120),
                (16000, 130, 100, ""),
                (80000, 190, 200, ""),
            ]
        ]
        out = StringIO()
        with redirect_stdout(out):
            comparison("Live", rows, paced=True)
            comparison("Files", rows)
        self.assertIn("2/4 pairs", out.getvalue())
        self.assertNotIn("from speech end", out.getvalue())
        self.assertIn("150.00 / 200.00 ms from last sample", out.getvalue())
        self.assertIn("30.00 GPU ms/audio s", out.getvalue())
        self.assertIn("12.00 s audio / 0.600 s = 20.0×", out.getvalue())


if __name__ == "__main__":
    unittest.main()

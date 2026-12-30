"""Check the framework with made-up engines. No models, GPU or downloads."""

import json
import os
import re
import signal
import struct
import sys
import tempfile
import threading
import time
import unittest
from argparse import Namespace
from array import array
from collections import Counter
from contextlib import contextmanager, redirect_stdout
from io import StringIO
from itertools import pairwise
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import accuracy
import compatibility
import latency
import parity
import throughput
from core import config, datasets, engines, metrics
from core import run as harness

SETTINGS = config.load()
KINDS = {
    "parity": parity, "compatibility": compatibility, "latency": latency,
    "throughput": throughput, "accuracy": accuracy,
}  # fmt: skip


def plan(kind, *choices, settings=SETTINGS):
    return config.plan(kind, harness.options(kind, "").parse_args(choices), settings)


def trials(ms, text="same", engine="a"):
    """One row for each time. Rows alternate between two recordings, two to a round."""
    return [
        {
            "engine": engine,
            "id": str(i % 2),
            "round": i // 2,
            "seconds": 1,
            "ms": t,
            "text": text,
            "status": 0,
        }
        for i, t in enumerate(ms)
    ]


def scored(errors, text="x"):
    """One recording of ten words for each error count."""
    return [
        {"id": str(i), "units": 10, "errors": e, "wrong": e, "missing": 0, "extra": 0, "text": f"{text}{e}"}
        for i, e in enumerate(errors)
    ]


class ConfigTest(unittest.TestCase):
    def test_every_saved_run_is_valid(self):
        self.assertEqual(SETTINGS["suites"].keys(), KINDS.keys())
        for kind, suites in SETTINGS["suites"].items():
            self.assertIn("quick", suites)
            for suite in suites:
                self.assertTrue(plan(kind, "--suite", suite).pairs, f"{kind} {suite}")

    def test_checks_in_suites_exist(self):
        known = compatibility.commands(Path("lib"), {})
        for suite in SETTINGS["suites"]["compatibility"].values():
            self.assertLessEqual(set(suite["checks"]), known.keys())

    def test_public_datasets_keep_their_published_scoring(self):
        for name, d in SETTINGS["datasets"].items():
            if "public" in d:
                _, language, metric = datasets.public.SPLITS[d["public"]]
                self.assertEqual((d["language"], datasets.PACKAGED[d["scoring"]]), (language, metric), name)

    def test_choices_replace_the_suite(self):
        p = plan("accuracy", "--engine", "cpp", "--model", "hk17", "--data", "ami", "--data", "cv-yue")
        self.assertEqual(
            (list(p.engines), [x.title for x in p.pairs]), (["cpp"], ["hk17 on ami", "hk17 on cv-yue"])
        )
        self.assertEqual([x.hint for x in p.pairs], ["en", "yue"])
        self.assertEqual(
            [x.title for x in plan("latency", "--model", "hk17").pairs], ["hk17 on samples-zh-en-short"]
        )
        self.assertEqual(plan("accuracy", "--model", "tdt", "--data", "ami").pairs[0].hint, "")

    def test_linux_leaves_out_live_speed_that_cpp_cannot_match(self):
        with patch.object(config, "LINUX", True), redirect_stdout(StringIO()) as printed:
            titles = [p.model for p in plan("throughput").pairs]
            self.assertNotIn("unified-stream", titles)
            self.assertIn("unified", titles)
            self.assertIn("unified-stream", printed.getvalue())
            self.assertIn("unified-stream", [p.model for p in plan("throughput", "--engine", "blood").pairs])
            with self.assertRaisesRegex(SystemExit, "no text"):
                plan("throughput", "--model", "unified-stream")

    def test_variants_share_their_base(self):
        stream = config.model(SETTINGS, "unified-stream")
        self.assertEqual((stream["base"], stream["stream"]), ("unified", True))
        self.assertEqual(stream["files"], config.model(SETTINGS, "unified")["files"])

    def test_refuses_what_cannot_run(self):
        other = {
            **SETTINGS,
            "engines": {**SETTINGS["engines"], "other": {"command": ["x"], "models": {"whisper": "w"}}},
        }
        for kind, match, *choices in (
            ("accuracy", "not yue", "--model", "unified", "--data", "mce"),
            ("accuracy", "not yue", "--model", "whisper", "--data", "mce"),
            ("accuracy", "no metric called passed", "--metric", "passed"),
            ("accuracy", "not auto", "--model", "unified", "--data", "samples-tdt"),
            ("accuracy", "no human transcripts", "--model", "whisper", "--data", "samples-whisper"),
            ("accuracy", "which model", "--data", "ami"),
            ("accuracy", "which dataset", "--model", "whisper"),
            ("accuracy", "No engine called", "--engine", "nope"),
            ("accuracy", "which language", "--model", "unified", "--data", str(HERE)),
            ("accuracy", "no metric called", "--metric", "p99"),
            ("accuracy", "saved results", "--model", "tdt", "--data", "saved-tdt"),
            ("accuracy", "has no model for unified", "--engine", "other", "--model", "unified"),
            ("latency", "no metric called", "--metric", "p100"),
            ("latency", "does not support whisper", "--model", "whisper", "--data", "ami"),
            ("latency", "cannot run latency", "--engine", "other"),
            ("latency", "multiple of 2", "--rounds", "3"),
            ("throughput", "at least 1", "--rounds", "0"),
            ("parity", "second engine", "--engine", "blood"),
            ("parity", "cannot run parity", "--engine", "other"),
            ("parity", "no metric called passed", "--metric", "passed"),
            ("parity", "only pass or fail", "--model", "tdt", "--metric", "recordings"),
            ("parity", "always checks every case", "--limit", "1"),
            ("parity", "always checks every case", "--model", "tdt", "--limit", "1"),
            ("parity", "choose another engine", "--engine", "cpp", "--model", "tdt"),
            ("compatibility", "choose another engine", "--engine", "cpp"),
        ):
            with self.assertRaisesRegex(SystemExit, match, msg=choices):
                plan(kind, *choices, settings=other)

    def test_folders_with_the_same_name_stay_apart(self):
        with tempfile.TemporaryDirectory() as temp:
            a, b = (Path(temp).resolve() / p / "clips" for p in "ab")
            for folder in (a, b):
                folder.mkdir(parents=True)
            choices = ["--model=unified", "--language=en", f"--data={a}"]
            self.assertEqual([p.title for p in plan("accuracy", *choices).pairs], ["unified on clips"])
            titles = [p.title for p in plan("accuracy", *choices, f"--data={b}", f"--data={a}/").pairs]
            self.assertEqual(titles, [f"unified on {a}", f"unified on {b}"])


class MetricsTest(unittest.TestCase):
    def test_a_percentile_needs_a_value_beyond_it(self):
        self.assertEqual(metrics.percentile(range(1, 101), 95), 95)
        self.assertEqual(metrics.percentile(range(1, 101), 99), 99)
        self.assertIsNone(metrics.percentile(range(99), 99))
        self.assertIsNone(metrics.percentile(range(6), 95))
        self.assertEqual(metrics.percentile(range(1, 21), 95), 19)
        self.assertEqual(metrics.percentile(range(1, 1001), 99.9), 999)
        self.assertIsNone(metrics.percentile(range(999), 99.9))

    def test_any_percentile_is_a_metric(self):
        names = ["median", "p90", "p99", "slowest"]
        values, shown = metrics.measure("latency", names, trials(range(1, 51)))
        self.assertEqual(values, {"median": 25.5, "p90": 45, "p99": None, "slowest": 50})
        self.assertEqual(shown["p99"], "–")

    def test_speed(self):
        values, _ = metrics.measure("throughput", ["speed", "last-call"], trials([10, 30]))
        self.assertEqual(values, {"speed": 50, "last-call": None})

    def test_small_runs_need_agreement_and_large_runs_tolerate_noise(self):
        self.assertEqual(metrics.sign_test([-1] * 5), "too few trials")
        self.assertEqual(metrics.sign_test([-1] * 6), "faster")
        self.assertEqual(metrics.sign_test([-1] * 7 + [1]), "too close to call")
        self.assertEqual(metrics.sign_test([1] * 50 + [-1] * 20), "slower")
        self.assertEqual(metrics.sign_test([1] * 38 + [-1] * 32), "too close to call")
        self.assertEqual(metrics.sign_test([0] * 8), "too close to call")

    def test_timings_are_paired(self):
        slow, fast = trials([20, 40] * 6), trials([10, 30] * 6)
        r, _ = metrics.compare("latency", fast, slow)
        self.assertEqual((r["change_ms"], r["faster"], r["pairs"], r["verdict"]), (-10, 12, 12, "faster"))
        r, _ = metrics.compare("throughput", slow, fast)
        self.assertEqual((r["change_pct"], r["rounds"], r["verdict"]), (50, 6, "slower"))
        self.assertEqual(metrics.compare("latency", fast, slow, same_build=True)[0]["verdict"], "noise check")
        for kind in ("latency", "throughput", "parity"):
            with self.assertRaises(ValueError):
                metrics.compare(kind, fast, slow[1:])

    def test_different_text_only_fails_engines_with_the_same_model(self):
        a, b = trials([1] * 12), trials([1] * 12, "other")
        for kind in ("latency", "throughput"):
            self.assertTrue(metrics.compare(kind, a, b)[0]["failed"])
            r, _ = metrics.compare(kind, a, b, same_model=False)
            self.assertEqual((r["failed"], r["different_text"]), (False, ["0", "1"]))
        self.assertEqual(metrics.compare("parity", a[:2], b[:2])[0]["verdict"], "different")
        self.assertEqual(metrics.compare("parity", a[:2], a[:2])[0]["verdict"], "identical")

    def test_accuracy_verdict_needs_more_than_one_lucky_recording(self):
        bad, good = scored([1] * 40), scored([0] * 40)
        self.assertEqual(metrics.compare("accuracy", good, bad)[0]["verdict"], "fewer errors")
        r, _ = metrics.compare("accuracy", bad, good)
        self.assertEqual((r["verdict"], r["failed"]), ("more errors", True))
        self.assertFalse(metrics.compare("accuracy", bad, good, same_model=False)[0]["failed"])
        self.assertEqual(
            metrics.compare("accuracy", scored([0] + [1] * 39), bad)[0]["verdict"], "too close to call"
        )
        self.assertEqual(metrics.compare("accuracy", bad, bad)[0]["verdict"], "same text")
        # Five recordings that all got worse can still be chance, however many others tied.
        r, _ = metrics.compare("accuracy", scored([1] * 5 + [0] * 35), good)
        self.assertEqual((r["verdict"], r["worse"], r["better"]), ("too close to call", 5, 0))
        self.assertEqual(
            metrics.compare("accuracy", scored([1] * 9 + [0] * 31), good)[0]["verdict"], "more errors"
        )

    def test_a_few_recordings_get_no_range_or_verdict(self):
        for count in (1, 19):
            r, shown = metrics.compare("accuracy", scored([1] * count), scored([0] * count))
            self.assertEqual(
                (r["verdict"], r["range_points"], r["failed"]), ("too few recordings", None, False)
            )
            self.assertIn("+10.00 points", shown)
            values, _ = metrics.measure("accuracy", ["errors", "likely-range"], scored([1] * count))
            self.assertEqual(values, {"errors": 10, "likely-range": None})

    def test_unscored_recordings_do_not_change_the_rate(self):
        empty = {**scored([0])[0], "id": "none", "units": 0, "status": 18}
        names = ["errors", "likely-range", "count", "perfect", "unscored", "cut-short"]
        values, _ = metrics.measure("accuracy", names, [*scored([1, 0, 2] * 10), empty])
        low, high = values.pop("likely-range")
        self.assertTrue(low <= 10 <= high)
        self.assertEqual(
            values, {"errors": 10, "count": [30, 300], "perfect": 10, "unscored": 1, "cut-short": 1}
        )
        self.assertIsNone(metrics.measure("accuracy", ["errors"], [empty])[0]["errors"])


class ScoringTest(unittest.TestCase):
    def test_counts_each_kind_of_mistake(self):
        words = accuracy.splitter("words")
        for text, expected in (
            ("The cat sat!", (0, 0, 0)),
            ("the dog sat", (1, 0, 0)),
            ("the sat", (0, 1, 0)),
            ("the big cat sat", (0, 0, 1)),
            ("", (0, 3, 0)),
        ):
            r = accuracy.score("the cat sat", text, words)
            self.assertEqual((r["wrong"], r["missing"], r["extra"]), expected, text)
            self.assertEqual(r["errors"], sum(expected))
        self.assertEqual(accuracy.score(None, "anything", words)["units"], 0)
        self.assertEqual(accuracy.score("...", "anything", words)["units"], 0)
        self.assertEqual(words("Über-Straße don’t"), ["über", "strasse", "don't"])


class FolderTest(unittest.TestCase):
    def test_reads_your_own_folder(self):
        with tempfile.TemporaryDirectory() as temp:
            here = Path(temp)
            (here / "a.wav").write_bytes(b"")
            table = here / "transcripts.tsv"
            with patch.object(datasets.public, "recording", lambda _: (b"pcm", None, "")):
                table.write_text("a.wav\thello there\n\n")
                self.assertEqual(datasets.folder(here), ({"a.wav": "hello there"}, {"a.wav": b"pcm"}))
                for wrong in ("b.wav\tno such file", "a.wav no tab", "a.wav\tone\na.wav\ttwice"):
                    table.write_text(wrong)
                    with self.assertRaisesRegex(SystemExit, "transcripts.tsv:"):
                        datasets.folder(here)


class ScheduleTest(unittest.TestCase):
    def test_favors_no_engine(self):
        for sides, count in ((1, 3), (2, 2), (2, 35), (3, 4)):
            names, calls = "abc"[:sides], []

            @contextmanager
            def start(run, name, pair, audio, calls=calls):
                yield lambda key: calls.append((name, key)) or {"engine": name, "id": key}

            run = Namespace(engines=dict.fromkeys(names), plan=Namespace(rounds=6))
            with patch.object(engines, "start", start):
                rows = list(throughput.measure(run, None, {}, dict.fromkeys(range(count))))
            self.assertEqual((len(calls), len(rows)), (7 * sides * count, 6 * sides * count))
            self.assertFalse(any(a == b for a, b in pairwise(calls)), "an engine repeated a recording")
            first = Counter((r["id"], r["engine"]) for r in rows[::sides])
            self.assertEqual(set(first.values()), {6 // sides})


class LibraryTest(unittest.TestCase):
    def test_passes_the_hint_and_streaming_to_the_c_client(self):
        seen = []

        @contextmanager
        def resident(client, library, model, hint, packets, *, stream, cpu):
            self.assertFalse(cpu)
            seen.append((library, model, hint, stream))

            def submit(key, previous):
                seen.append(previous)
                row = {"hyp_text": key, "detected": "en", "status": 0}
                return {**row, "wall_ms": 5, "flush_ms": 2, "end_ns": previous + 1}

            yield "commit", submit

        audio = {k: struct.pack("<I", 16000) + bytes(64000) for k in ("one", "two")}
        for model, hint, stream in (
            ("unified-stream", "en", True),
            ("whisper", "en", False),
            ("tdt", "", False),
        ):
            seen.clear()
            pair = config.pair(SETTINGS, "throughput", {}, model, "dictation-en", None)
            run = Namespace(
                engines={"blood": {"library": Path("lib")}}, client=lambda: "client", weights=lambda _: "file"
            )
            with patch.object(engines, "resident", resident), engines.start(run, "blood", pair, audio) as go:
                rows = [go(k) for k in audio]
            self.assertEqual(seen, [(Path("lib"), "file", hint, stream), 0, 1])
            self.assertEqual(
                [(r["engine"], r["id"], r["seconds"], r["ms"]) for r in rows][1], ("blood", "two", 1, 5)
            )
            self.assertEqual(rows[0].get("last_ms"), 2 if stream else None)


# Takes the same arguments and plan as tools/latency/replay/main.blood, and is as strict about them.
REPLAY = """#!{python}
import json, sys
if len(sys.argv) not in (3, 4): sys.exit("expected MODEL PLAN.json [VAD.gguf]")
if open(sys.argv[1], "rb").read(4) != b"GGUF": sys.exit("not a model")
warmup, job = json.load(open(sys.argv[2]))
if (warmup["paced"], job["paced"]) != (False, True): sys.exit("expected a warmup, then a wait")
wait = 50 if "fast" in sys.argv[0] else 80
for job in (warmup, job):
    n = (len(open(job["path"], "rb").read()) - 44) // 4
    said = 1000 + n * 62500
    end = said + wait * 1_000_000
    result = dict(text="hi", language=job["language"], is_final=True, utterance=1, revision=1, samples=n)
    result.update(queued_ns=said, started_ns=said, ready_ns=end)
    print(json.dumps(dict(start_ns=1000, end_ns=end, warm_ns=0, previews=[], result=result)))
"""

ADAPTER = """
import json, sys, wave
print(json.dumps({"ready": True}), flush=True)
for line in sys.stdin:
    job = json.loads(line)
    open(job["path"], "rb").read()
    text = "guten tag" if sys.argv[1] == "good" else "guten"
    print(json.dumps({"text": text, "ms": 10 if sys.argv[1] == "good" else 20}), flush=True)
"""


class WholeRunTest(unittest.TestCase):
    """Run the real harness with made-up engines from start to finish."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.here = Path(temp.name)
        (self.here / "adapter.py").write_text(ADAPTER)
        speech = array("f", [0.5] * 16000)
        self.audio = {k: struct.pack("<I", 16000) + speech.tobytes() for k in ("one", "two")}
        adapter = [sys.executable, str(self.here / "adapter.py")]
        self.settings = {
            **SETTINGS,
            "engines": {n: {"command": adapter, "models": {"whisper": n}} for n in ("good", "bad", "gone")},
            "datasets": {"mine": {"path": str(self.here), "language": "de"}},
        }

    def run_it(self, kind, *names, out="out", measure=None, **options):
        choices = [f"--engine={n}" for n in names] + options.get("choose", ["--model=whisper", "--data=mine"])
        loaded = options.get("loaded", ({k: "Guten Tag." for k in self.audio}, self.audio))
        with (
            patch.object(harness, "LOCK", self.here / "lock"),
            patch.object(datasets, "load", lambda *_: loaded),
            redirect_stdout(StringIO()) as shown,
        ):
            p = plan(kind, *choices, *options.get("extra", ()), settings=self.settings)
            code = harness.execute(p, measure or KINDS[kind].measure, self.here / out)
        return code, shown.getvalue(), json.loads((self.here / out / "result.json").read_text())

    def test_one_engine_gets_a_plain_score(self):
        code, shown, report = self.run_it("accuracy", "bad")
        self.assertEqual((code, report["complete"]), (0, True))
        self.assertIn("50.00%", shown)
        self.assertNotIn("against", shown)

    def test_other_runtimes_are_compared_without_failing(self):
        many = {str(i): self.audio["one"] for i in range(20)}
        loaded = dict.fromkeys(many, "Guten Tag."), many
        code, shown, report = self.run_it("accuracy", "bad", "good", loaded=loaded)
        self.assertEqual(code, 0)
        self.assertIn("bad against good: more errors, +50.00 points", shown)
        self.assertEqual(report["config"]["runs"][0]["language"], "de")

    def test_saved_results_answer_new_questions(self):
        _, first, _ = self.run_it("throughput", "good", "bad", extra=["--rounds=6"])
        self.assertIn("good against bad: faster, -50.0% time", first)
        saved = (self.here / "out/result.json").read_bytes()
        with redirect_stdout(StringIO()) as shown:
            harness.reread("throughput", self.here / "out", ["p90", "slowest"])
        self.assertRegex(shown.getvalue(), r"engine +p90 +slowest\n +good +10 ms +10 ms\n +bad +20 ms +20 ms")
        self.assertIn("good against bad: faster", shown.getvalue())
        self.assertEqual((self.here / "out/result.json").read_bytes(), saved)
        with self.assertRaisesRegex(SystemExit, "does not hold latency"):
            harness.reread("latency", self.here / "out")

    def test_a_late_failure_keeps_what_finished(self):
        def measure(run, pair, labels, audio):
            yield from trials([1, 2, 3])
            raise RuntimeError("engine stopped")

        with self.assertRaisesRegex(RuntimeError, "engine stopped"):
            self.run_it("throughput", "good", measure=measure, extra=["--rounds=1"])
        self.assertEqual(len((self.here / "out/trials.jsonl").read_text().splitlines()), 3)
        code, shown = self.reread("throughput")
        self.assertEqual(code, 1)
        self.assertIn("whisper on mine\n  did not finish, so it has no result. 3 measurements", shown)

    def reread(self, kind, names=None):
        with redirect_stdout(StringIO()) as shown:
            code = harness.reread(kind, self.here / "out", names)
        return code, shown.getvalue()

    def test_nothing_to_score_is_a_failure(self):
        loaded = dict.fromkeys(self.audio), self.audio
        code, shown, _ = self.run_it("accuracy", "good", loaded=loaded)
        self.assertEqual(code, 1)
        self.assertIn("nothing was scored", shown)
        self.assertEqual(self.reread("accuracy")[0], 1)

    def test_latency_runs_the_real_replay_interface(self):
        source = (HERE / "tools/latency/replay/main.blood").read_text()
        fields = re.search(r"struct Trial \{(.*?)\}", source, re.DOTALL)[1]
        self.assertIn('"expected MODEL PLAN.json [VAD.gguf]"', source)
        (self.here / "model.gguf").write_bytes(b"GGUF")
        for name in ("fast", "slow"):
            (self.here / name).write_text(REPLAY.replace("{python}", sys.executable) + f"# {name}")
            (self.here / name).chmod(0o755)
        whisper = {"files": [str(self.here / "model.gguf")], "languages": ["de"], "live": True}
        self.settings["engines"] = {n: {"replay": str(self.here / n)} for n in ("fast", "slow")}
        self.settings["models"] = {"whisper": whisper}
        plans, play = [], latency.play

        def watch(program, weights, folder, plan, counts):
            plans.append((program.name, [job["id"] for job in plan]))
            self.assertLessEqual(set(re.findall(r"(\w+):", fields)), plan[0].keys())
            return play(program, weights, folder, plan, counts)

        with patch.object(latency, "play", watch):
            code, shown, report = self.run_it("latency", "fast", "slow", extra=["--rounds=6"])
        self.assertEqual(code, 0)
        self.assertIn("fast against slow: faster, -30 ms, shorter in 12 of 12 pairs", shown)
        self.assertEqual(report["results"]["whisper on mine"]["engines"]["fast"]["median"], 50)
        # Engines alternate on each recording, after a warmup with the one before it.
        self.assertEqual(
            plans[:4],
            [
                ("fast", ["two", "one"]),
                ("slow", ["two", "one"]),
                ("slow", ["one", "two"]),
                ("fast", ["one", "two"]),
            ],
        )

    def test_checks_cover_every_engine_but_the_reference(self):
        for name in ("new", "old", "cpp"):
            (self.here / name).write_text(f"raise SystemExit({int(name == 'old')})")
        stock = self.here / "cpp"
        self.settings["engines"] = {n: {"library": str(self.here / n)} for n in ("new", "old", "cpp")}
        self.settings["datasets"] = {"mine": {"saved": "whisper", "language": "auto"}}
        self.settings["suites"] = {
            **SETTINGS["suites"], "compatibility": {"quick": {"engines": ["new"], "checks": ["interface"]}},
        }  # fmt: skip
        for kind, title, choices in (
            ("parity", "whisper on mine", ["--model=whisper", "--data=mine"]),
            ("compatibility", "compatibility", []),
        ):
            with (
                patch.object(config, "STOCK", stock),
                patch.object(harness, "STOCK", stock),
                patch.object(harness, "check_source"),
                patch.object(harness.Run, "weights", lambda *_: "file"),
                patch.object(engines, "prepare", lambda entry, _: (entry, {"sha256": entry["library"].name})),
                patch.dict(parity.SAVED, whisper=lambda library: [library]),
                patch.object(compatibility, "commands", lambda library, _: {"interface": [library]}),
            ):
                engine_names = ("new", "old", "cpp")
                code, shown, report = self.run_it(kind, *engine_names, out=kind, choose=choices)
                self.assertEqual((code, report["failed"]), (1, [title]))
                self.assertEqual(
                    report["results"][title]["engines"],
                    {"new": {"passed": [1, 1]}, "old": {"passed": [0, 1]}},
                )
                self.assertEqual(len(list((self.here / kind).glob("*.log"))), 2)
                self.assertNotIn("against", shown)
                self.assertEqual(self.run_it(kind, "new", out=kind + "-one", choose=choices)[0], 0)
                with redirect_stdout(StringIO()):
                    self.assertEqual(harness.reread(kind, self.here / kind), 1)
                    self.assertEqual(harness.reread(kind, self.here / f"{kind}-one"), 0)
                if kind == "parity":
                    with self.assertRaisesRegex(SystemExit, "only pass or fail"):
                        harness.reread(kind, self.here / kind, ["cut-short"])

    def test_never_overwrites_results(self):
        (self.here / "out").mkdir()
        with self.assertRaisesRegex(SystemExit, "already exists"):
            self.run_it("accuracy", "good")

    def test_says_when_an_adapter_misbehaves(self):
        ready, sleep = """print('{"ready": true}', flush=True); input()\n""", "import time; time.sleep(60)"
        replies = [
            f"""{ready}print('{{"text": "x", "ms": {ms}}}')""" for ms in ("true", "NaN", "Infinity", "0")
        ]
        for i, (program, match) in enumerate(
            [
                ("raise SystemExit('no such model')", "no such model"),
                ("""print('{"ready": false}')""", "ready"),
                (ready + """print('{"text": "x"}')""", "milliseconds"),
                *((reply, "milliseconds") for reply in replies),
                (sleep, "stopped, or took over"),
                (ready + sleep, "stopped, or took over"),
            ]
        ):
            (self.here / "adapter.py").write_text(program)
            slow = patch.object(engines, "PATIENCE", 0.5 if sleep in program else 60)
            with slow, self.assertRaisesRegex(SystemExit, match, msg=program):
                self.run_it("accuracy", "good", out=f"out{i}")

    def test_stops_everything_an_adapter_started(self):
        file, me = self.here / "pid", threading.get_ident()
        (self.here / "adapter.py").write_text(
            "import subprocess, sys\n"
            "child = subprocess.Popen(['/bin/sleep', '60'])\n"
            f"open({str(file)!r}, 'w').write(str(child.pid))\n"
            "child.wait()"
        )

        def interrupt():
            while not file.exists() or not file.read_text():
                time.sleep(0.01)
            signal.pthread_kill(me, signal.SIGINT)

        for patience, expected in ((1, SystemExit), (60, KeyboardInterrupt)):
            file.unlink(missing_ok=True)
            started = time.monotonic()
            if expected is KeyboardInterrupt:
                threading.Thread(target=interrupt, daemon=True).start()
            with patch.object(engines, "PATIENCE", patience), self.assertRaises(expected):
                self.run_it("accuracy", "good", out=f"after{patience}")
            self.assertLess(time.monotonic() - started, 20)
            self.assertFalse(
                [t for t in threading.enumerate() if isinstance(t, threading.Timer) and t.is_alive()]
            )
            time.sleep(0.2)
            with self.assertRaises(ProcessLookupError):
                os.kill(int(file.read_text()), 0)


class CompatibilityTest(unittest.TestCase):
    def test_only_uses_models_where_the_checkers_look(self):
        with tempfile.TemporaryDirectory() as temp:
            looked, skipped = [], []
            run = Namespace(
                weights=lambda pair: looked.extend(pair.weights["files"]),
                skip=lambda name, why: skipped.append(name),
                plan=Namespace(checks=()), engines={},
            )  # fmt: skip
            with patch.object(compatibility, "FILES", Path(temp)):
                self.assertEqual(list(compatibility.measure(run, None, {}, {})), [])
            self.assertEqual(looked, [f"{temp}/{m}.gguf" for m in compatibility.MODELS])
            self.assertEqual(skipped, list(compatibility.MODELS))


class DocsTest(unittest.TestCase):
    """Every metric and option must be explained, and nothing else may be."""

    def test_readme_lists_every_option(self):
        text = (HERE / "README.md").read_text()
        actions = [a for kind in KINDS for a in harness.options(kind, "")._actions]
        expected = {a.option_strings[-1] for a in actions} - {"--help"}
        self.assertEqual(set(re.findall(r"^\| `(--\w+)", text, re.MULTILINE)), expected)

    def test_metrics_guide_matches_the_code(self):
        text = (HERE / "METRICS.md").read_text()
        sections = dict(re.findall(r"^## (\w+)\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL))
        for kind in KINDS:
            documented = set(re.findall(r"^\| `([\w-]+)`", sections[kind.capitalize()], re.MULTILINE))
            expected = set(metrics.METRICS[kind]) | ({"pNN"} if kind in config.TIMED else set())
            if kind in ("compatibility", "parity"):
                expected.add("passed")
            self.assertEqual(documented, expected, kind)
        scoring = set(re.findall(r"^\| `([\w-]+)`", sections["Scoring"], re.MULTILINE))
        self.assertEqual(scoring, set(config.SCORING))


if __name__ == "__main__":
    unittest.main()

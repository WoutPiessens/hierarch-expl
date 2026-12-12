"""Whole runs on real scenarios, through the runner (`run.py`), including that every run keeps
its counts and PAR2 time, whatever happens to it."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ihexp.hierarch import Hierarch
from ihexp.record import STEP_TYPES, counts
from ihexp.run import (PAR, REPLAYS, ROOT, STRATEGIES, _spawn, check, check_replays,
                       journal_path, read_records, read_trace, replay_runs, rerun, run_many,
                       run_one, screens, trace_path, write_trace)
from tests.helpers import every_commit_relaxes


def source_trace(key, folder):
    """Run `key`, a hierarchical run, and write its trace into `folder`, as the source of
    replays. Returns the trace file."""
    file = Path(folder) / (key.replace("/", "_") + ".json.gz")
    write_trace(run_one(key)["trace"], file)
    return file


class TestRealScenarios(unittest.TestCase):
    """A few real scenarios through `run_one`, as the sweeps run them. They are picked to
    finish within seconds with every strategy."""

    SCENARIOS = ["nurse/1/0", "nurse/2/0", "thesis/1/0", "workforce/2/0"]

    def test_runs_and_replays(self):
        for scenario in self.SCENARIOS:
            results = {c: run_one(f"{c}/{scenario}", time_limit=120) for c in STRATEGIES}
            # Both algorithms replay the path of the Hierarch-Greedy run.
            with tempfile.TemporaryDirectory() as tmp:
                source = Path(tmp) / "greedy.json.gz"
                write_trace(results["hierarch-greedy"]["trace"], source)
                for c in REPLAYS:
                    results[c] = run_one(f"{c}/{scenario}", time_limit=120, source=source)
            for r in results.values():
                with self.subTest(key=r["key"]):
                    self.assertEqual(r["status"], "finished")
                    self.assertTrue(r["finished"])
                    self.assertEqual(r["par2"], r["runtime"])
                    self.assertIsNotNone(r["target"])
                    if r["config"].startswith("hierarch"):
                        self.assertTrue(every_commit_relaxes(r["steps"]))
                    # The counts agree with the step records.
                    self.assertEqual(r["counts"], counts(r["steps"]))
                    self.assertEqual(r["judgements"],
                                     sum(e[0] == "judge" for e in r["trace"]["events"]))
            with self.subTest(replays=scenario):
                greedy = results["hierarch-greedy"]
                taken = [(s["type"], s["arg"], s["relaxed"], s["background"], s["open"])
                         for s in greedy["steps"]]
                for c in REPLAYS:
                    self.assertEqual([(s["type"], s["arg"], s["relaxed"], s["background"],
                                       s["open"]) for s in results[c]["steps"]], taken)
                    self.assertEqual(results[c]["target"], greedy["target"])
                    self.assertTrue(all(a <= b for a, b in zip(
                        screens(greedy["trace"]["events"]), screens(results[c]["trace"]["events"]))))
                self.assertEqual(*(screens(results[c]["trace"]["events"]) for c in REPLAYS))

    def test_unfinished_run(self):
        """A run that reaches its time limit is recorded as unfinished, and its trace so far
        is the start of the finished run's trace."""
        key = "h-marco/workforce/2/6"
        with tempfile.TemporaryDirectory() as tmp:
            source = source_trace("hierarch-greedy/workforce/2/6", tmp)
            done = run_one(key, source=source)
            cut = run_one(key, time_limit=done["runtime"] / 2, source=source)
        self.assertFalse(cut["finished"])
        self.assertEqual(cut["status"], "timeout")
        self.assertEqual(cut["par2"], PAR * cut["time_limit"])
        self.assertEqual(cut["counts"], counts(cut["steps"]))
        self.assertIsNone(cut["relaxed"])
        self.assertIsNone(cut["target"])
        events = cut["trace"]["events"]
        self.assertLess(len(events), len(done["trace"]["events"]))
        self.assertEqual(events, done["trace"]["events"][:len(events)])

    def test_time_limit_does_not_steer(self):
        """The solvers get the remaining time with every call; its value must not change the
        run (Exact uses it only to stop)."""
        with tempfile.TemporaryDirectory() as tmp:
            source = source_trace("hierarch-greedy/thesis/1/0", tmp)
            for key in ("hierarch-greedy/workforce/2/0", "flat-prune/workforce/2/0",
                        "h-marco/thesis/1/0"):
                with self.subTest(key=key):
                    a, b = (run_one(key, time_limit=t, source=source)["trace"]["events"]
                            for t in (100, 10 ** 6))
                    self.assertEqual(a, b)

    def test_hash_seed_independence(self):
        """Runs in subprocesses, as the sweeps do them, under different hash seeds: the traces
        are identical, event for event, including the order in which explanations are found.
        (Before the map solvers created their variables in a fixed order, the flat method's
        runs depended on the hash seed.)"""
        for key in ("flat-prune/nurse/2/0", "hierarch-greedy/nurse/2/0", "h-marco/nurse/1/0"):
            traces = []
            with tempfile.TemporaryDirectory() as tmp:
                source = []
                if key.startswith("h-marco"):
                    source = ["--source", str(source_trace("hierarch-greedy/nurse/1/0", tmp))]
                for hash_seed in ("0", "1", "12345"):
                    file = Path(tmp) / f"{hash_seed}.json.gz"
                    out = subprocess.run(
                        [sys.executable, "-m", "ihexp.run", "one", key, "--trace", str(file)]
                        + source,
                        cwd=ROOT, capture_output=True, text=True,
                        env=dict(os.environ, PYTHONHASHSEED=hash_seed))
                    line = next(l for l in out.stdout.splitlines() if l.startswith("RESULT "))
                    self.assertIsNone(json.loads(line[len("RESULT "):])["error"])
                    traces.append(read_trace(file))
            with self.subTest(key=key):
                self.assertTrue(traces[0]["finished"])
                for t in traces[1:]:
                    self.assertEqual(t["events"], traces[0]["events"])

    def test_sweep_resume_check_replays_and_rerun(self):
        """`run_many` writes one line and one trace per run, and skips runs already in its
        output file; `check` finds every run complete, and reports a run without a record;
        `replay_runs` replays the finished Hierarch-Greedy runs of a sweep; `check_replays`
        finds no difference between the replays and their source, nor between the two
        algorithms' screens; `rerun` reproduces a replay from its trace."""
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "replays.jsonl"
            with contextlib.redirect_stdout(io.StringIO()):
                source_out = Path(tmp) / "sweep.jsonl"   # the source: a sweep of two runs
                run_many(["hierarch-greedy/nurse/1/0", "hierarch-cautious/nurse/1/0"],
                         source_out, workers=1)
                keys, sources = replay_runs(source_out)
                problems = run_many(keys, out, workers=2, sources=sources)
                run_many(keys, out, workers=2, sources=sources)     # nothing left to run
                # A sweep interrupted while writing leaves its last record cut off: resuming
                # runs that run again.
                text = out.read_text(encoding="utf-8").splitlines(keepends=True)
                out.write_text("".join(text[:-1]) + text[-1][:100], encoding="utf-8")
                resumed = run_many(keys, out, workers=2, sources=sources)
                missing = check(out, keys + ["ih-marco/nurse/1/1"])
                differences = check_replays(out)
                reproduced = rerun(trace_path(out, keys[0]))
            lines = list(read_records(out)[0].values())
            n_lines = len(out.read_text(encoding="utf-8").splitlines())
            traces = [read_trace(r["trace"]) for r in lines]
            journals = [journal_path(r["trace"]).exists() for r in lines]
        self.assertEqual(keys, ["ih-marco/nurse/1/0", "h-marco/nurse/1/0"])
        self.assertEqual(sorted(r["key"] for r in lines), sorted(keys))
        self.assertEqual(n_lines, 3)                    # with the cut-off line
        self.assertTrue(all(r["error"] is None and r["finished"] for r in lines))
        self.assertEqual([t["key"] for t in traces], [r["key"] for r in lines])
        self.assertEqual((problems, resumed, missing), (0, 0, 1))
        self.assertFalse(any(journals))
        self.assertEqual(differences, 0)
        self.assertTrue(reproduced)


class TestRobustness(unittest.TestCase):
    """Every run keeps the counts of its steps and its PAR2 time, whatever happens to it."""

    KEY = "hierarch-greedy/nurse/3/13"     # reaches the time limit, after thousands of steps

    def test_error_keeps_counts(self):
        """An exception inside a run (here after its second explore) is recorded with the
        counts of the steps taken."""
        explore = Hierarch._explore

        def failing(self, g):
            explore(self, g)
            if self.rec.counts()["explore"] == 2:
                raise RuntimeError("injected failure")

        with mock.patch.object(Hierarch, "_explore", failing):
            r = run_one(self.KEY)
        self.assertEqual(r["status"], "error")
        self.assertIn("injected failure", r["error"])
        self.assertEqual(r["counts"]["explore"], 2)
        self.assertEqual(r["counts"], counts(r["steps"]))
        self.assertEqual(r["par2"], PAR * r["time_limit"])
        self.assertEqual([e[1] for e in r["trace"]["events"] if e[0] == "step"],
                         [s["type"] for s in r["steps"]])

    def test_killed_run_keeps_counts(self):
        """A run whose subprocess is killed before it reports gets its record and trace from
        its journal: the counts and step records of the steps it took, which are the first
        steps of the same run without a kill."""
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "trace.json.gz"
            killed = _spawn(self.KEY, trace, kill_after=20)
            events = read_trace(trace)["events"]
            journal_left = journal_path(trace).exists()
        self.assertEqual(killed["status"], "killed")
        self.assertFalse(journal_left)
        self.assertEqual(sorted(killed["counts"]), sorted(STEP_TYPES))
        self.assertGreater(sum(killed["counts"].values()), 0)
        self.assertEqual(killed["counts"], counts(killed["steps"]))
        self.assertEqual(killed["par2"], PAR * killed["time_limit"])
        self.assertIsNone(killed["runtime"])
        # The run is killed 20 s after its start, so before 30 s of computation.
        cut = run_one(self.KEY, time_limit=30)
        self.assertEqual(cut["status"], "timeout")
        n = len(killed["steps"])
        without_waits = [{k: v for k, v in s.items() if k != "wait"} for s in killed["steps"]]
        self.assertEqual(without_waits,
                         [{k: v for k, v in s.items() if k != "wait"} for s in cut["steps"][:n]])
        self.assertEqual(events, cut["trace"]["events"][:len(events)])


if __name__ == "__main__":
    unittest.main()

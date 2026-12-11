"""Whole runs: the strategies, the flat baseline, the Q3 replays, and the runner, including
that every run keeps its counts and PAR2 time, whatever happens to it."""
import contextlib
import io
import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cpmpy as cp

from ihexp.clock import Clock
from ihexp.flat import Flat, Naive
from ihexp.hierarch import Hierarch
from ihexp.record import STEP_TYPES, counts
from ihexp.replay import Replay
from ihexp.run import (CONFIGS, PAR, Q3_CONFIGS, ROOT, _spawn, check, check_q3, journal_path,
                       q3_runs, read_records, read_trace, rerun, run_many, run_one, screens,
                       trace_path, write_trace)
from tests.helpers import make_instance, random_instance, random_scenario

FOREVER = 10 ** 6
# The hierarchical configurations of the sweeps (run.py), as keyword arguments of Hierarch.
HIERARCH = {config: {k: v for k, v in options.items() if k != "method"}
            for config, options in CONFIGS.items() if options["method"] == "hierarch"}


def run_hierarch(inst, scenario, delta, config, seed="s", n=100):
    run = Hierarch(inst, scenario, delta, seed=seed, clock=Clock(FOREVER), n=n, **HIERARCH[config])
    run.run()           # asserts that the run ends with M*, and the properties of design §5
    return run


def path(run):
    return [(s["type"], s["arg"]) for s in run.rec.steps]


class CheckedReplay(Replay):
    """A Q3 replay that checks, before every step, that the screen holds every explanation of
    the state exactly once (brute force: `truth`)."""

    def __init__(self, truth, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.truth = truth

    def _replay(self, kind, ids):
        assert len(set(self.screen)) == len(self.screen), "an explanation is shown twice"
        assert set(self.screen) == self.truth.explanations(self.state), "incomplete screen"
        super()._replay(kind, ids)


def assert_replays(test, source, replays):
    """Q3: every replay, as (step records, trace events), took the steps of the source, with
    the same states after every step, and showed before every step a screen that holds the
    source's screen; all replays showed the same screens."""
    def taken(steps):
        return [(s["type"], s["arg"], s["relaxed"], s["background"], s["open"]) for s in steps]

    for steps, events in replays:
        test.assertEqual(taken(steps), taken(source[0]))
        test.assertTrue(all(a <= b for a, b in zip(screens(source[1]), screens(events))))
    for _steps, events in replays[1:]:
        test.assertEqual(screens(events), screens(replays[0][1]))


def source_trace(key, folder):
    """Run `key`, a hierarchical run, and write its trace into `folder`, as the source of Q3
    replays. Returns the trace file."""
    file = Path(folder) / (key.replace("/", "_") + ".json.gz")
    write_trace(run_one(key)["trace"], file)
    return file


def every_commit_relaxes(steps):
    """Whether every commit in the step records relaxes at least one primitive constraint,
    as under Hierarch (`relaxed` counts the relaxed constraints after each step)."""
    before = [0] + [s["relaxed"] for s in steps]
    return all(s["relaxed"] > b for s, b in zip(steps, before) if s["type"] == "commit")


class TestExample(unittest.TestCase):
    def test_alice_and_bob(self):
        """The example of design §2: P = {p1, p2} and q; conflicts {p1} and {p2, q};
        M* = {p1, q}. Hierarch does not commit to {P}, which contains no primitive constraint:
        it explores P, and then commits to {p1, q}. Hierarch-Premature commits to {P}, which
        prunes q, which makes p2 conflict on its own: a dead end."""
        alice_mon, alice_tue, bob_tue = (cp.boolvar(name=n) for n in ("am", "at", "bt"))
        inst = make_instance(
            ("root", [("P", [("p1", ~alice_mon), ("p2", ~alice_tue)]), ("q", ~bob_tue)]),
            [alice_mon, alice_tue | bob_tue], scenarios=[(["P p1", "q"], ["P p1", "q"])])
        hierarch = [("explore", ["P"]), ("commit", ["P p1", "q"])]
        premature = [("commit", ["P"]), ("explore", ["P"]), ("backtrack", ["P"]),
                     ("explore", ["P"]), ("commit", ["P p1", "q"])]
        for config in HIERARCH:
            with self.subTest(config=config):
                run = run_hierarch(inst, inst.scenarios[0], 1, config)
                expected = premature if HIERARCH[config].get("premature") else hierarch
                self.assertEqual(path(run), expected)


class TestRandomScenarios(unittest.TestCase):
    """Random small instances and scenarios: every configuration finishes with M*; the
    properties of design §5 hold (asserted inside the runs); both algorithms replay the path
    of every run, with complete screens."""

    def test_all_configurations(self):
        for seed in range(30):
            rng = random.Random(seed)
            inst, truth = random_instance(rng)
            scenario = random_scenario(rng, inst, truth)
            for delta in (1, 0.5, 0.25):
                with self.subTest(seed=seed, delta=delta):
                    runs = {c: run_hierarch(inst, scenario, delta, c, seed=f"r{seed}", n=2)
                            for c in HIERARCH}
                    for c, run in runs.items():
                        if not HIERARCH[c].get("premature"):
                            self.assertTrue(every_commit_relaxes(run.rec.steps), c)
                        steps = [(e[1], e[2]) for e in run.rec.events if e[0] == "step"]
                        replays = []
                        for algorithm in ("ih", "h"):
                            replay = CheckedReplay(truth, inst, scenario, steps,
                                                   algorithm=algorithm, clock=Clock(FOREVER))
                            replay.run()
                            replays.append((replay.rec.steps, replay.rec.events))
                        assert_replays(self, (run.rec.steps, run.rec.events), replays)
                    Flat(inst, scenario, delta, seed=f"r{seed}", clock=Clock(FOREVER)).run()

    def test_flat_lists_true_mcses(self):
        for seed in range(15):
            rng = random.Random(seed)
            inst, truth = random_instance(rng)
            scenario = random_scenario(rng, inst, truth)
            flat = Flat(inst, scenario, 0.25, seed=f"f{seed}", clock=Clock(FOREVER))
            flat.run()
            mcses = truth.mcses()
            self.assertLessEqual(set(flat.found), mcses)
            self.assertEqual(len(set(flat.found)), len(flat.found))

    def test_naive_enumerates_without_pruning(self):
        """Naive shows Flat's first MCS first, then new MCSes one at a time, keeping nothing
        (an MCS may contain a constraint Flat would have pruned), and stops at M*, with one
        decision per MCS and no draws."""
        for seed in range(15):
            rng = random.Random(seed)
            inst, truth = random_instance(rng)
            scenario = random_scenario(rng, inst, truth)
            naive = Naive(inst, scenario, 2.0, seed=f"n{seed}", clock=Clock(FOREVER), cost=True)
            naive.run()
            flat = Flat(inst, scenario, 2.0, seed=f"n{seed}", clock=Clock(FOREVER), cost=True)
            flat.run()
            self.assertEqual(naive.found[0], flat.found[0])
            self.assertLessEqual(set(naive.found), truth.mcses())
            self.assertEqual(len(set(naive.found)), len(naive.found))
            self.assertEqual(naive.found[-1], scenario.M)
            self.assertNotIn(scenario.M, naive.found[:-1])
            self.assertEqual(naive.relaxed, scenario.M)
            self.assertEqual([s["type"] for s in naive.rec.steps],
                             ["continue"] * (len(naive.found) - 1) + ["commit"])
            self.assertFalse(any(e[0] == "draw" for e in naive.rec.events))
            self.assertEqual(naive.pruned, frozenset())


class TestRealScenarios(unittest.TestCase):
    """A few real scenarios through `run_one`, as the sweeps run them. They are picked to
    finish within seconds in every configuration (about two minutes in all)."""

    SCENARIOS = [("nurse/1/0", 1), ("nurse/1/0", 0.25), ("nurse/2/0", 0.25),
                 ("thesis/1/0", 1), ("workforce/2/0", 1), ("workforce/2/0", 0.25)]

    def test_runs_and_q3_replays(self):
        for scenario, delta in self.SCENARIOS:
            # Naive (the worst case) may need thousands of MCSes on these scenarios; its own
            # test is test_naive_enumerates_without_pruning.
            results = {c: run_one(f"{c}/{delta:g}/{scenario}", time_limit=120)
                       for c in CONFIGS
                       if CONFIGS[c]["method"] not in ("replay", "latent-replay", "naive")}
            # Q3: both algorithms replay the path of the Full run.
            with tempfile.TemporaryDirectory() as tmp:
                source = Path(tmp) / "full.json.gz"
                write_trace(results["full"]["trace"], source)
                for c in Q3_CONFIGS:
                    results[c] = run_one(f"{c}/{delta:g}/{scenario}", time_limit=120,
                                         source=source)
            for r in results.values():
                with self.subTest(key=r["key"]):
                    self.assertTrue(r["finished"] and r["success"])
                    self.assertEqual(r["status"], "finished")
                    self.assertEqual(r["par2"], r["runtime"])
                    if delta == 1:
                        self.assertEqual(r["counts"]["restart"], 0)
                    options = CONFIGS[r["config"]]
                    if options["method"] == "hierarch" and not options.get("premature"):
                        self.assertTrue(every_commit_relaxes(r["steps"]))
                    # The counts agree with the step records.
                    self.assertEqual(sum(r["counts"].values()),
                                     sum(len(s["arg"]) if s["type"] == "prune" else 1
                                         for s in r["steps"]))
            with self.subTest(q3=f"{delta:g}/{scenario}"):
                full = results["full"]
                assert_replays(self, (full["steps"], full["trace"]["events"]),
                               [(results[c]["steps"], results[c]["trace"]["events"])
                                for c in Q3_CONFIGS])

    def test_unfinished_run(self):
        """A run that reaches its time limit is recorded as unfinished, and its trace so far
        is the start of the finished run's trace."""
        key = "q3-h/0.25/nurse/1/0"
        with tempfile.TemporaryDirectory() as tmp:
            source = source_trace("full/0.25/nurse/1/0", tmp)
            done = run_one(key, source=source)
            cut = run_one(key, time_limit=done["runtime"] / 2, source=source)
        self.assertFalse(cut["finished"] or cut["success"])
        self.assertEqual(cut["status"], "timeout")
        self.assertEqual(cut["par2"], PAR * cut["time_limit"])
        self.assertEqual(cut["counts"], counts(cut["steps"]))
        self.assertIsNone(cut["relaxed"])
        events = cut["trace"]["events"]
        self.assertLess(len(events), len(done["trace"]["events"]))
        self.assertEqual(events, done["trace"]["events"][:len(events)])

    def test_time_limit_does_not_steer(self):
        """The solvers get the remaining time with every call; its value must not change the
        run (Exact uses it only to stop)."""
        with tempfile.TemporaryDirectory() as tmp:
            source = source_trace("full/0.5/thesis/1/0", tmp)
            for key in ("partial/0.25/workforce/2/0", "q3-h/0.5/thesis/1/0"):
                with self.subTest(key=key):
                    a, b = (run_one(key, time_limit=t, source=source)["trace"]["events"]
                            for t in (100, 10 ** 6))
                    self.assertEqual(a, b)

    def test_hash_seed_independence(self):
        """Runs in subprocesses, as the sweeps do them, under different hash seeds: the traces
        are identical, event for event, including the order in which explanations are found.
        (Before the map solvers created their variables in a fixed order, Flat took 227, 82 or
        47 steps on flat/0.25/nurse/2/0, depending on the hash seed.)"""
        for key in ("flat/0.25/nurse/2/0", "partial/0.5/nurse/2/0", "q3-h/0.5/nurse/1/0"):
            traces = []
            with tempfile.TemporaryDirectory() as tmp:
                source = []
                if key.startswith("q3"):
                    source = ["--source", str(source_trace("full/0.5/nurse/1/0", tmp))]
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

    def test_sweep_resume_check_q3_and_rerun(self):
        """`run_many` writes one line and one trace per run, and skips runs already in its
        output file; `check` finds every run complete, and reports a run without a record;
        `q3_runs` replays the finished runs of a sweep; `check_q3` finds no difference between
        the replays and their source, nor between the two algorithms' screens; `rerun`
        reproduces a replay from its trace."""
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "q3.jsonl"
            with contextlib.redirect_stdout(io.StringIO()):
                source_out = Path(tmp) / "main.jsonl"   # the source: a sweep of one run
                run_many(["full/1/nurse/1/0"], source_out, workers=1)
                keys, sources = q3_runs(source_out, "full")
                problems = run_many(keys, out, workers=2, sources=sources)
                run_many(keys, out, workers=2, sources=sources)     # nothing left to run
                # A sweep interrupted while writing leaves its last record cut off: resuming
                # runs that run again.
                text = out.read_text(encoding="utf-8").splitlines(keepends=True)
                out.write_text("".join(text[:-1]) + text[-1][:100], encoding="utf-8")
                resumed = run_many(keys, out, workers=2, sources=sources)
                missing = check(out, keys + ["q3-ih/1/nurse/1/1"])
                differences = check_q3(out)
                reproduced = rerun(trace_path(out, keys[0]))
            lines = list(read_records(out)[0].values())
            n_lines = len(out.read_text(encoding="utf-8").splitlines())
            traces = [read_trace(r["trace"]) for r in lines]
            journals = [journal_path(r["trace"]).exists() for r in lines]
        self.assertEqual(keys, ["q3-ih/1/nurse/1/0", "q3-h/1/nurse/1/0"])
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

    KEY = "partial/1/thesis/5/1"        # takes well over a minute, with many steps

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

"""The strategies and the replays on small synthetic instances, against brute-force truth."""
import random
import unittest

import cpmpy as cp

from ihexp.clock import Clock
from ihexp.flat import FlatNaive, FlatPrune
from ihexp.hierarch import Hierarch
from ihexp.replay import Replay
from ihexp.run import screens
from tests.helpers import (every_commit_relaxes, make_instance, random_instance,
                           random_scenario)

FOREVER = 10 ** 6


def strategies(inst, scenario, seed="s"):
    """The four strategies of the sweep (run.py), ready to run."""
    return {
        "flat-naive": FlatNaive(inst, scenario, clock=Clock(FOREVER)),
        "flat-prune": FlatPrune(inst, scenario, clock=Clock(FOREVER)),
        "hierarch-greedy": Hierarch(inst, scenario, seed=seed, clock=Clock(FOREVER)),
        "hierarch-cautious": Hierarch(inst, scenario, seed=seed, clock=Clock(FOREVER),
                                      cautious=True),
    }


def final(run):
    return run.state.relaxed if isinstance(run, Hierarch) else run.relaxed


def path(run):
    return [(s["type"], s["arg"]) for s in run.rec.steps]


class CheckedReplay(Replay):
    """A replay that checks, before every step, that the screen holds every explanation of the
    state exactly once (brute force: `truth`). With nothing open (a mixture, before the
    backtrack from it), the screen is empty."""

    def __init__(self, truth, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.truth = truth

    def _replay(self, kind, ids):
        assert len(set(self.screen)) == len(self.screen), "an explanation is shown twice"
        if self.state.open:
            assert set(self.screen) == self.truth.explanations(self.state), "incomplete screen"
        else:
            assert not self.screen and kind == "backtrack", "a step after a full repair"
        super()._replay(kind, ids)


def check_replays(test, truth, inst, scenario, run):
    """The path of a hierarchical run, replayed with IH-Marco and with H-Marco, with complete
    screens, takes the same steps to the same target; the complete screens hold what the run
    showed, and both algorithms show the same screens."""
    steps = [(e[1], e[2]) for e in run.rec.events if e[0] == "step"]
    shown = []
    for algorithm in ("ih", "h"):
        replay = CheckedReplay(truth, inst, scenario, steps, algorithm=algorithm,
                               clock=Clock(FOREVER))
        replay.run()
        test.assertEqual([(e[1], e[2]) for e in replay.rec.events if e[0] == "step"], steps)
        test.assertEqual(replay.state.relaxed, run.state.relaxed)
        test.assertFalse(any(e[0] == "judge" for e in replay.rec.events))
        shown.append(screens(replay.rec.events))
        test.assertTrue(all(a <= b for a, b in zip(screens(run.rec.events), shown[-1])))
    test.assertEqual(shown[0], shown[1])


class TestExamples(unittest.TestCase):
    def test_alice_and_bob(self):
        """P = {p1, p2} and q; conflicts {p1} and {p2, q}; one target {p1, q}. Neither strategy
        commits to {P}, which contains no primitive constraint: both explore P, and then commit
        to {p1, q}."""
        alice_mon, alice_tue, bob_tue = (cp.boolvar(name=n) for n in ("am", "at", "bt"))
        inst = make_instance(
            ("root", [("P", [("p1", ~alice_mon), ("p2", ~alice_tue)]), ("q", ~bob_tue)]),
            [alice_mon, alice_tue | bob_tue], scenarios=[[["P p1", "q"]]])
        for name, run in strategies(inst, inst.scenarios[0]).items():
            if name.startswith("hierarch"):
                with self.subTest(strategy=name):
                    run.run()
                    self.assertEqual(path(run), [("explore", ["P"]), ("commit", ["P p1", "q"])])

    def test_mixture_is_rejected(self):
        """Conflicts {a, G c} and {G b, d}; targets {a, G b} and {G c, d}. The initial GMCSes are
        {a, d} and {G}. The repair {a, d} is a mixture, but a is acceptable through the first
        target and d through the second, so Hierarch-Greedy commits to it. Nothing is left open,
        and the repair is not a target, so the user backtracks, explores G, and commits again.
        Hierarch-Cautious never commits to {a, d}: no target holds both a and d."""
        x, y = cp.boolvar(name="x"), cp.boolvar(name="y")
        inst = make_instance(
            ("root", [("a", x | x), ("G", [("b", y | y), ("c", ~x | ~x)]), ("d", ~y | ~y)]), [],
            scenarios=[[["a", "G b"], ["G c", "d"]]])
        scenario = inst.scenarios[0]
        runs = strategies(inst, scenario)
        for name, run in runs.items():
            run.run()
            self.assertIn(final(run), scenario.targets, name)
        self.assertEqual(path(runs["hierarch-greedy"])[:3],
                         [("commit", ["a", "d"]), ("backtrack", ["a", "d"]), ("explore", ["G"])])
        self.assertEqual([s["type"] for s in runs["hierarch-cautious"].rec.steps],
                         ["explore", "commit"])


class TestRandomInstances(unittest.TestCase):
    """Random small instances with two or three of their MCSes as targets."""

    def test_all_strategies(self):
        """Every strategy ends on a target, and the properties asserted inside the runs hold;
        every commit of a hierarchical run relaxes a primitive constraint; both algorithms
        replay the path of every hierarchical run, with complete screens."""
        for seed in range(30):
            rng = random.Random(seed)
            inst, truth = random_instance(rng)
            scenario = random_scenario(rng, inst, truth, seed)
            for name, run in strategies(inst, scenario, seed=f"r{seed}").items():
                with self.subTest(seed=seed, strategy=name):
                    run.run()
                    self.assertIn(final(run), scenario.targets)
                    if name.startswith("hierarch"):
                        self.assertTrue(every_commit_relaxes(run.rec.steps))
                        check_replays(self, truth, inst, scenario, run)

    def test_flat_prune_lists_true_mcses(self):
        for seed in range(15):
            rng = random.Random(seed)
            inst, truth = random_instance(rng)
            scenario = random_scenario(rng, inst, truth, seed)
            flat = FlatPrune(inst, scenario, clock=Clock(FOREVER))
            flat.run()
            self.assertLessEqual(set(flat.found), set(truth.mcses()))
            self.assertEqual(len(set(flat.found)), len(flat.found))
            self.assertTrue(all(not (c & flat.pruned) for c in scenario.targets))

    def test_flat_naive_enumerates_without_pruning(self):
        """Flat-Naive shows Flat-Prune's first MCS first, then new MCSes one at a time, keeping
        nothing, and stops at the first target, with one decision per MCS and no
        judgements."""
        for seed in range(15):
            rng = random.Random(seed)
            inst, truth = random_instance(rng)
            scenario = random_scenario(rng, inst, truth, seed)
            naive = FlatNaive(inst, scenario, clock=Clock(FOREVER))
            naive.run()
            flat = FlatPrune(inst, scenario, clock=Clock(FOREVER))
            flat.run()
            self.assertEqual(naive.found[0], flat.found[0])
            self.assertLessEqual(set(naive.found), set(truth.mcses()))
            self.assertEqual(len(set(naive.found)), len(naive.found))
            self.assertIn(naive.found[-1], scenario.targets)
            self.assertFalse(any(m in scenario.targets for m in naive.found[:-1]))
            self.assertEqual(naive.relaxed, naive.found[-1])
            self.assertEqual([s["type"] for s in naive.rec.steps],
                             ["continue"] * (len(naive.found) - 1) + ["commit"])
            self.assertFalse(any(e[0] == "judge" for e in naive.rec.events))
            self.assertEqual(naive.pruned, frozenset())


if __name__ == "__main__":
    unittest.main()

"""The latent-MCS methods (latent.py): the user accepts any of her targets, and nothing else."""
import itertools
import random
import unittest

import cpmpy as cp

from ihexp.clock import Clock
from ihexp.latent import (LatentFlat, LatentHierarch, LatentNaive, LatentReplay,
                          make_latent_scenario)
from tests.helpers import make_instance, random_instance

FOREVER = 10 ** 6


def latent_methods(inst, scenario, seed="s"):
    """The four latent-MCS configurations of run.py, ready to run."""
    hierarch = dict(partial=False, algorithm="ih", seed=seed, cost=True)
    return {
        "naive": LatentNaive(inst, scenario, 1, seed=seed, clock=Clock(FOREVER)),
        "flat": LatentFlat(inst, scenario, 1, seed=seed, clock=Clock(FOREVER)),
        "hierarchical": LatentHierarch(inst, scenario, 1, clock=Clock(FOREVER), **hierarch),
        "joint": LatentHierarch(inst, scenario, 1, clock=Clock(FOREVER), joint=True, **hierarch),
    }


def final(run):
    return run.state.relaxed if isinstance(run, LatentHierarch) else run.relaxed


def check_replays(test, inst, scenario, run):
    """Q3: the path of a Hierarchical run, replayed with IH-Marco and with H-Marco, completing
    the enumeration of every state before each step, takes the same steps to the same
    target."""
    path = [(e[1], e[2]) for e in run.rec.events if e[0] == "step"]
    for algorithm in ("ih", "h"):
        replay = LatentReplay(inst, scenario, path, algorithm=algorithm, clock=Clock(FOREVER))
        replay.run()
        test.assertEqual([(e[1], e[2]) for e in replay.rec.events if e[0] == "step"], path)
        test.assertEqual(replay.state.relaxed, run.state.relaxed)


def all_mcses(h, truth):
    """Every MCS of a small instance, by brute force, smallest first."""
    leaves = sorted(h.leaves)
    out = []
    for r in range(1, len(leaves) + 1):
        for t in map(frozenset, itertools.combinations(leaves, r)):
            if truth.sat_leaves([c for c in leaves if c not in t]) and not any(m <= t for m in out):
                out.append(t)
    return out


class TestLatent(unittest.TestCase):
    def test_mixture_is_rejected(self):
        """Conflicts {a, G c} and {G b, d}; targets {a, G b} and {G c, d}. The initial GMCSes are
        {a, d} and {G}. The repair {a, d} is a mixture, but a is acceptable through the first
        target and d through the second, so Hierarchical commits to it. Nothing is left open,
        and the repair is not a target, so the user backtracks, explores G, and commits again.
        Hierarchical-joint never commits to {a, d}: no target holds both a and d."""
        x, y = cp.boolvar(name="x"), cp.boolvar(name="y")
        inst = make_instance(
            ("root", [("a", x | x), ("G", [("b", y | y), ("c", ~x | ~x)]), ("d", ~y | ~y)]), [])
        scenario = make_latent_scenario(inst.hierarchy, 0, "test", [["a", "G b"], ["G c", "d"]])
        runs = latent_methods(inst, scenario)
        for name, run in runs.items():
            run.run()
            self.assertIn(final(run), scenario.targets, name)
        steps = [(s["type"], s["arg"]) for s in runs["hierarchical"].rec.steps]
        self.assertEqual(steps[:3], [("commit", ["a", "d"]), ("backtrack", ["a", "d"]),
                                     ("explore", ["G"])])
        self.assertEqual([s["type"] for s in runs["joint"].rec.steps], ["explore", "commit"])
        check_replays(self, inst, scenario, runs["hierarchical"])

    def test_random_instances(self):
        """Random small instances with two or three of their MCSes as targets: every method ends
        on a target, and the properties asserted inside the runs hold."""
        for seed in range(30):
            rng = random.Random(seed)
            inst, truth = random_instance(rng)
            h = inst.hierarchy
            mcses = all_mcses(h, truth)
            targets = rng.sample(mcses, min(len(mcses), rng.randint(2, 3)))
            scenario = make_latent_scenario(h, seed, "test", [h.names(t) for t in targets])
            for name, run in latent_methods(inst, scenario, seed=f"r{seed}").items():
                with self.subTest(seed=seed, method=name):
                    run.run()
                    self.assertIn(final(run), scenario.targets)
                    if name == "hierarchical":
                        check_replays(self, inst, scenario, run)


if __name__ == "__main__":
    unittest.main()

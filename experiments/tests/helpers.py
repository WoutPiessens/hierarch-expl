"""Small synthetic instances and brute-force ground truth for the tests."""
import itertools

import cpmpy as cp
from cpmpy.tools.explain.hierarchical import (MCS, MUS, Expl, Hierarchy,
                                              constraint_node_from_dict)

from ihexp.instance import Instance, make_scenario


def make_instance(tree, hard, scenarios=()):
    """Build an Instance from a nested tree: a leaf is (name, constraint), a group is
    (name, [children]); the root is the tree itself.

    `scenarios` is a list of scenarios, each a list of targets (lists of full leaf names)."""
    constraints = []

    def spec(node):
        name, body = node
        if isinstance(body, list):
            return {"name": name, "constraints": [], "children": [spec(c) for c in body]}
        constraints.append(body)
        return {"name": name, "constraints": [len(constraints) - 1], "children": []}

    h = Hierarchy(constraint_node_from_dict(spec(tree), constraints))
    scens = [make_scenario(h, i, "test", targets) for i, targets in enumerate(scenarios)]
    return Instance("test", 0, list(hard), h, scens)


class Truth:
    """Brute-force GMUSes and GMCSes of a state, and MCSes (small instances only)."""

    def __init__(self, inst):
        self.inst, self.h = inst, inst.hierarchy
        self.ind = {leaf: cp.boolvar(name=f"truth_{leaf}") for leaf in self.h.leaves}
        model = cp.Model(list(inst.hard))
        for leaf in self.h.leaves:
            for c in self.h.constraints[leaf]:
                model += self.ind[leaf].implies(c)
        self.solver = cp.SolverLookup.get("exact", model)
        self._cache = {}

    def sat_leaves(self, leaves):
        key = frozenset(leaves)
        if key not in self._cache:
            self._cache[key] = bool(self.solver.solve(assumptions=[self.ind[l] for l in key]))
        return self._cache[key]

    def sat(self, st, groups):
        """Are the hard constraints, the background and these open groups satisfiable?"""
        return self.sat_leaves(self.h.leaves_of(st.background) + self.h.leaves_of(groups))

    def explanations(self, st):
        opened = sorted(st.open)
        subsets = [frozenset(s) for k in range(len(opened) + 1)
                   for s in itertools.combinations(opened, k)]
        unsat = [s for s in subsets if not self.sat(st, s)]
        corr = [s for s in subsets if self.sat(st, st.open - s)]
        gmus = [s for s in unsat if not any(t < s for t in unsat)]
        gmcs = [s for s in corr if not any(t < s for t in corr)]
        return {Expl(MUS, s) for s in gmus} | {Expl(MCS, s) for s in gmcs}

    def mcses(self):
        """All MCSes of the whole problem, over the primitive constraints, smallest first."""
        leaves = sorted(self.h.leaves)
        out = []
        for r in range(1, len(leaves) + 1):
            for t in map(frozenset, itertools.combinations(leaves, r)):
                if (self.sat_leaves([c for c in leaves if c not in t])
                        and not any(m <= t for m in out)):
                    out.append(t)
        return out


def every_commit_relaxes(steps):
    """Whether every commit in the step records relaxes at least one primitive constraint
    (`relaxed` counts the relaxed constraints after each step)."""
    before = [0] + [s["relaxed"] for s in steps]
    return all(s["relaxed"] > b for s, b in zip(steps, before) if s["type"] == "commit")


def random_instance(rng, n_vars=5, n_leaves=(6, 9), max_depth=3):
    """A random small instance: Boolean variables, primitive constraints that are random
    clauses, random hard clauses, and a random hierarchy. The whole problem is unsatisfiable
    and the hard constraints alone are satisfiable."""
    while True:
        x = [cp.boolvar(name=f"x{rng.randrange(10**9)}_{i}") for i in range(n_vars)]

        def clause(k):
            # A new object for every clause, also for a single literal: the leaves of a
            # hierarchy must partition the constraints, so no two leaves share one.
            lits = [x[i] if rng.random() < 0.5 else ~x[i] for i in rng.sample(range(n_vars), k)]
            return cp.any(lits) if k > 1 else lits[0] | lits[0]

        n = rng.randint(*n_leaves)
        leaves = [(f"c{i}", clause(rng.choice([1, 1, 2]))) for i in range(n)]
        hard = [clause(rng.choice([2, 3])) for _ in range(rng.randint(1, 3))]

        def group(items, depth, name):
            if len(items) == 1 and (depth >= max_depth or rng.random() < 0.7):
                return items[0]
            if depth >= max_depth:
                return (name, items)
            k = rng.randint(1, min(3, len(items)))
            cuts = sorted(rng.sample(range(1, len(items)), k - 1)) if k > 1 else []
            parts = [items[a:b] for a, b in zip([0] + cuts, cuts + [len(items)])]
            return (name, [group(p, depth + 1, f"{name}.{j}") for j, p in enumerate(parts)])

        rng.shuffle(leaves)
        k = rng.randint(2, 3)
        cuts = sorted(rng.sample(range(1, n), k - 1))
        parts = [leaves[a:b] for a, b in zip([0] + cuts, cuts + [n])]
        tree = ("root", [group(p, 1, f"G{j}") for j, p in enumerate(parts)])
        inst = make_instance(tree, hard)
        truth = Truth(inst)
        if truth.sat_leaves([]) and not truth.sat_leaves(inst.hierarchy.leaves):
            return inst, truth


def random_scenario(rng, inst, truth, seed=0):
    """A scenario with two or three random MCSes of the instance as targets (fewer if it has
    fewer MCSes)."""
    h = inst.hierarchy
    mcses = truth.mcses()
    targets = rng.sample(mcses, min(len(mcses), rng.randint(2, 3)))
    return make_scenario(h, seed, "test", [h.names(t) for t in targets])

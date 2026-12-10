"""
Tests for hierarchies and abstraction states, and for the hierarchical enumerators hmarco,
HMarco and IHMarco, against brute force. MARCO as an object is tested in test_tools_mus.py.

The central requirement on the hierarchical enumerators: in every state, every explanation
returned is an explanation of that state, none is returned twice, and once the enumeration of a
state is exhausted, all its explanations were returned (carried over or found). IH-Marco must
keep this true after every kind of step, including prunes in the middle of an enumeration.
"""
import itertools
import random

import pytest

import cpmpy as cp
from cpmpy.tools.explain import ConstraintNode, Hierarchy, HMarco, IHMarco, hmarco
from cpmpy.tools.explain.hierarchical import (MCS, MUS, Expl, commit, explore, initial_state,
                                              prune)

FOREVER = 10 ** 6


# -- helpers --------------------------------------------------------------------------------------

def make_tree(spec):
    """A ConstraintNode tree from a nested spec: a leaf is (name, constraint), a group is
    (name, [children])."""
    name, body = spec
    if not isinstance(body, list):
        return ConstraintNode(name, [body])
    node = ConstraintNode(name)
    for child_spec in body:
        child = make_tree(child_spec)
        child.parent = node
        node.children.append(child)
    return node


class Truth:
    """Brute-force explanations of the states of a small hierarchy."""

    def __init__(self, h, hard, solver):
        self.h = h
        self.ind = {leaf: cp.boolvar(name=f"truth_{leaf}") for leaf in h.leaves}
        model = cp.Model(list(hard))
        for leaf in h.leaves:
            for c in h.constraints[leaf]:
                model += self.ind[leaf].implies(c)
        self.solver = cp.SolverLookup.get(solver, model)
        self._cache = {}

    def sat_leaves(self, leaves):
        key = frozenset(leaves)
        if key not in self._cache:
            self._cache[key] = bool(self.solver.solve(assumptions=[self.ind[l] for l in sorted(key)]))
        return self._cache[key]

    def sat(self, st, groups):
        """Are the hard constraints, the background and these open nodes satisfiable?"""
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


def random_instance(rng, solver, n_vars=5, n_leaves=(6, 9), max_depth=3):
    """A random small hierarchy of random clauses, with random hard clauses. The whole problem
    is unsatisfiable, and the hard constraints alone are satisfiable."""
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
        h = Hierarchy(make_tree(("root", [group(p, 1, f"G{j}") for j, p in enumerate(parts)])))
        truth = Truth(h, hard, solver)
        if truth.sat_leaves([]) and not truth.sat_leaves(h.leaves):
            return h, hard, truth


def bools(*names):
    return [cp.boolvar(name=f"{n}_{random.randrange(10**9)}") for n in names]


# -- hierarchies and states -----------------------------------------------------------------------

class TestHierarchy:

    def test_index(self):
        a, b, c = bools("a", "b", "c")
        h = Hierarchy(make_tree(("root", [("G", [("g1", a), ("g2", b)]), ("h", c)])))
        assert h.name == ["", "G", "G g1", "G g2", "h"]          # preorder
        assert h.children[0] == (1, 4) and h.leaves == [2, 3, 4]
        assert h.mask[1] == 0b011 and h.mask[4] == 0b100
        assert h.by_name["G g2"] == 3 and h.is_below(3, 1) and not h.is_below(4, 1)
        assert [id(c) for c in h.constraints_of([1])] == [id(a), id(b)]

    def test_states(self):
        a, b, c = bools("a", "b", "c")
        h = Hierarchy(make_tree(("root", [("G", [("g1", a), ("g2", b)]), ("h", c)])))
        st = explore(h, initial_state(h), 1)
        assert st.open == {2, 3, 4}
        st = commit(h, st, frozenset({2, 4}))
        assert (st.open, st.background, st.relaxed) == (set(), {3}, {2, 4})
        st = prune(explore(h, initial_state(h), 1), frozenset({3}))
        assert (st.open, st.background, st.relaxed) == ({2, 4}, {3}, set())

    def test_invalid(self):
        a, = bools("a")
        with pytest.raises(ValueError):          # a group with constraints
            Hierarchy(ConstraintNode("root", [a], [ConstraintNode("x", [a])]))
        with pytest.raises(ValueError):          # a leaf without constraints
            Hierarchy(make_tree(("root", [("G", [])])))
        with pytest.raises(ValueError):          # two nodes with the same full name
            Hierarchy(make_tree(("root", [("x", a), ("x", a)])))


# -- the hierarchical enumerators -----------------------------------------------------------------

class TestHMarco:

    def test_random_states(self, solver):
        for seed in range(10):
            rng = random.Random(seed)
            h, hard, truth = random_instance(rng, solver)
            st = initial_state(h)
            for _ in range(4):
                found = list(hmarco(h, st, hard, solver=solver, map_solver=solver))
                assert len(set(found)) == len(found)
                assert set(found) == truth.explanations(st), f"seed {seed}"
                explorable = [g for g in h.sorted(st.open) if h.children[g]]
                if not explorable:
                    break
                st = explore(h, st, rng.choice(explorable))


class Driver:
    """Drives an enumerator through steps, as an interactive session does, and checks every
    screen against brute force: everything returned in a state is an explanation of that state,
    nothing is returned twice, and an exhausted enumeration returned every explanation."""

    def __init__(self, h, hard, truth, algorithm, solver):
        self.h, self.truth = h, truth
        self.engine = algorithm(h, hard, solver=solver, map_solver=solver)
        self.state = initial_state(h)
        self.stack = []
        self.screen = self.engine.enter(self.state)
        self.exhausted = False
        self.check()

    def check(self):
        if not self.state.open:
            return          # the session is over; nothing is shown
        expected = self.truth.explanations(self.state)
        shown = set(self.screen)
        assert len(shown) == len(self.screen), "explanation returned twice"
        assert shown <= expected, "returned explanation is not one of this state"
        if self.exhausted:
            assert shown == expected, "exhausted enumeration misses explanations"

    def enumerate(self, k=FOREVER):
        while k > 0 and not self.exhausted:
            e = self.engine.next()
            if e is None:
                self.exhausted = True
            else:
                self.screen.append(e)
                k -= 1
            self.check()

    def find(self, expl):
        """Enumerate until `expl` is on screen; return whether it is."""
        while expl not in self.screen and not self.exhausted:
            self.enumerate(1)
        return expl in self.screen

    def explore(self, g):
        self.state = explore(self.h, self.state, g)
        self.screen, self.exhausted = self.engine.enter(self.state), False
        self.check()

    def commit(self, gmcs):
        self.stack.append(self.state)
        self.state = commit(self.h, self.state, gmcs)
        self.screen, self.exhausted = self.engine.after_commit(self.state), True
        self.check()

    def prune(self, groups):
        self.state = prune(self.state, groups)
        self.screen, self.exhausted = self.engine.enter(self.state, after_prune=True), False
        self.check()

    def backtrack(self):
        self.state = self.stack.pop()
        self.screen, self.exhausted = self.engine.enter(self.state), False
        self.check()

    def restart(self):
        self.stack.clear()
        self.state = initial_state(self.h)
        self.screen, self.exhausted = self.engine.enter(self.state), False
        self.check()

    def nodes(self, *names):
        return frozenset(self.h.by_name[n] for n in names)


def driver(spec, hard, algorithm, solver):
    h = Hierarchy(make_tree(spec))
    return Driver(h, hard, Truth(h, hard, solver), algorithm, solver)


class TestIHMarco:
    """The cases that IH-Marco's carry-over must get right, and random sessions."""

    def test_twin_after_commit(self, solver):
        # G = {g1, g2} and h; conflicts {g1, h} and {g2, h}. After committing to {G} and
        # exploring G, {g1, g2} is the only GMCS, and the map blocks it as found.
        x1, x2, y = bools("x1", "x2", "y")
        for algorithm in (IHMarco, HMarco):
            d = driver(("root", [("G", [("g1", x1), ("g2", x2)]), ("h", y)]),
                       [~(x1 & y), ~(x2 & y)], algorithm, solver)
            d.enumerate()
            d.commit(d.nodes("G"))
            d.explore(d.h.by_name["G"])
            d.enumerate()
            assert Expl(MCS, d.nodes("G g1", "G g2")) in d.screen

    def test_twin_after_explore(self, solver):
        x1, x2, y = bools("x1", "x2", "y")
        d = driver(("root", [("G", [("g1", x1), ("g2", x2)]), ("h", y)]),
                   [~(x1 & y), ~(x2 & y)], IHMarco, solver)
        d.enumerate()
        d.explore(d.h.by_name["G"])
        # The twin {g1, g2} of {G} is carried over at once, before any enumeration.
        assert Expl(MCS, d.nodes("G g1", "G g2")) in d.screen
        d.enumerate()

    def test_non_minimal_twin_is_dropped(self, solver):
        # Only conflict {g1, h}: the twin {g1, g2} of the GMCS {G} is not minimal.
        x1, x2, y = bools("x1", "x2", "y")
        d = driver(("root", [("G", [("g1", x1), ("g2", x2)]), ("h", y)]), [~(x1 & y)],
                   IHMarco, solver)
        d.enumerate()
        d.explore(d.h.by_name["G"])
        assert Expl(MCS, d.nodes("G g1", "G g2")) not in d.screen
        d.enumerate()
        assert Expl(MCS, d.nodes("G g1")) in d.screen

    def test_explanation_from_another_state(self, solver):
        # G1, G2 and F; conflicts {G1, F} and {G2, F}. Commit to {G1, G2} as soon as it is
        # returned, explore G1, backtrack: the GMUS {G2, F} must be returned at the top level.
        p1, p2, q1, q2, z = bools("p1", "p2", "q1", "q2", "z")
        d = driver(("root", [("G1", [("a1", p1), ("a2", p2)]),
                             ("G2", [("b1", q1), ("b2", q2)]), ("F", z)]),
                   [~(p1 & z), ~(q1 & z)], IHMarco, solver)
        assert d.find(Expl(MCS, d.nodes("G1", "G2"))), "GMCS {G1, G2} not found"
        d.commit(d.nodes("G1", "G2"))
        d.explore(d.h.by_name["G1"])
        d.enumerate()
        d.backtrack()
        d.enumerate()       # the check at exhaustion covers {G2, F}

    def test_prune_mid_round_after_restart(self, solver):
        # A, B, C and D; conflicts {A, B} and {C, D}. Prune a node N of the conflict found
        # first before the other conflict is found, twice; the second time, a clause from the
        # first visit blocks the other conflict, so only the carry-over can return it.
        a, b, c, d_ = bools("a", "b", "c", "d")
        d = driver(("root", [("A", a), ("B", b), ("C", c), ("D", d_)]),
                   [~(a & b), ~(c & d_)], IHMarco, solver)
        d.enumerate(1)
        first = d.screen[-1]
        assert first.kind == MUS
        n = frozenset([min(first.groups)])
        other = next(e for e in d.truth.explanations(d.state) if e.kind == MUS and e != first)
        assert other not in d.screen
        d.prune(n)                      # first visit: prune N mid-round
        d.enumerate()                   # finds the other conflict, with N in the background
        d.restart()
        assert first in d.screen        # carried over at once
        assert other not in d.screen    # its candidate, with N, is not minimal
        d.prune(n)                      # second visit: prune N again at once
        assert Expl(MUS, other.groups) in d.screen
        d.enumerate()

    @pytest.mark.parametrize("algorithm, seeds", [(IHMarco, range(40)), (HMarco, range(10))])
    def test_random_sessions(self, solver, algorithm, seeds, n_steps=25):
        for seed in seeds:
            rng = random.Random(seed)
            h, hard, truth = random_instance(rng, solver)
            d = Driver(h, hard, truth, algorithm, solver)
            for _ in range(n_steps):
                d.enumerate(rng.choice([0, 1, 2, FOREVER]))
                st = d.state
                options = ["restart"]
                explorable = [g for g in h.sorted(st.open) if h.children[g]]
                if explorable:
                    options.append("explore")
                gmcses = [e.groups for e in truth.explanations(st) if e.kind == MCS
                          and (e.groups != st.open or any(h.is_leaf(g) for g in e.groups))]
                if gmcses:
                    options.append("commit")
                prunable = [frozenset(s) for k in range(1, len(st.open))
                            for s in itertools.combinations(h.sorted(st.open), k)
                            if truth.sat(st, s)]
                if prunable:
                    options += ["prune", "prune"]
                if d.stack:
                    options.append("backtrack")
                choice = rng.choice(options)
                if choice == "explore":
                    d.explore(rng.choice(explorable))
                elif choice == "commit":
                    d.commit(rng.choice(sorted(gmcses, key=sorted)))
                elif choice == "prune":
                    d.prune(rng.choice(sorted(prunable, key=sorted)))
                elif choice == "backtrack":
                    d.backtrack()
                else:
                    d.restart()
                if not d.state.open:
                    d.restart()

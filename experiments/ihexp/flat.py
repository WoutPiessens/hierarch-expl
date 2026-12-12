"""The flat method: MCS enumeration over the primitive constraints, with the strategies
Flat-Naive and Flat-Prune. No hierarchy is shown, but the user's knowledge uses it (`user.py`).

The MCSes come from CPMpy's MARCO (`cpmpy.tools.explain.MARCO`) over the primitive constraints,
in the order of their full names, with the pruned constraints kept: the map proposes a seed that
contains them and that no earlier MCS or MUS blocks, so the new MCS differs from every earlier
one. A satisfiable seed is grown to a maximal satisfiable set (MSS) as CPMpy grows it: first
every constraint that the model found satisfies, then the others in list order; the new MCS is
its complement. An unsatisfiable seed is shrunk to a MUS, which is blocked together with the
pruned constraints, and the map proposes another seed.

Flat-Prune. The screen lists every MCS found so far that avoids the pruned constraints. The user
judges every listed constraint whose label is unknown, and takes the first step that applies:
  1. accept a listed MCS that is a target: the run ends (counted as a commit);
  2. prune the listed constraints known to be unacceptable (listed MCSes that contain them
     disappear);
  3. continue: ask for one more MCS.
A prune is always allowed: a pruned constraint is in no target, so every target stays alive,
and one is listed in the end.

Flat-Naive, the worst case: the user recognises a target only when shown it in full, and cannot
tell which constraints of another MCS are to blame, so nothing is ever pruned. The screen shows
one MCS at a time, in the order in which MARCO finds them when it keeps nothing, until it shows
a target. The user makes no judgements. Each MCS shown is one decision: "continue" (ask for the
next one), or, for the last one, "commit". The constraints the user reads are the sizes of the
screens in the step records.
"""
from cpmpy.tools.explain import MARCO
from cpmpy.tools.explain.hierarchical import MCS

from .clock import SOLVER
from .record import Recorder
from .user import User, alive_targets


class FlatPrune:
    def __init__(self, inst, scenario, *, clock, journal=None):
        h = self.h = inst.hierarchy
        self.scenario, self.clock = scenario, clock
        self.rec = Recorder(h, clock, journal)
        self.user = User(h, scenario, self._alive, on_judge=self.rec.judge)
        # One soft constraint per primitive constraint, in the order of their full names. They
        # are distinct objects (the hierarchy checks that its leaves partition the constraints),
        # so their ids map MARCO's answers back to leaves.
        leaves = h.sorted(h.leaves)
        soft = [h.node[leaf].get_grouped_constraint() for leaf in leaves]
        self.soft = dict(zip(leaves, soft))
        self.leaf = {id(c): leaf for leaf, c in zip(leaves, soft)}
        # MARCO returns MCSes only; the MUSes it finds on the way are blocked, not returned.
        self.marco = MARCO(soft, inst.hard, solver=SOLVER, map_solver=SOLVER,
                           return_mus=False, do_solution_hint=False)
        self.found = []                 # every MCS found so far (frozensets of leaf ids)
        self.pruned = frozenset()
        self.relaxed = frozenset()
        self._alive_cache = (None, 0)

    def run(self):
        """Run until the user accepts an MCS. Raises TimeoutError at the time limit."""
        label = self.user.label
        self._judge_listed()
        while True:
            self.clock.check()
            # The user decides with the clock paused: they answer instantly.
            with self.clock.paused():
                listed = self._listed()
                accepted = [m for m in listed if m in self.scenario.targets]
                bad = frozenset(c for m in listed for c in m if label(c) is False)

            # 1. Accept.
            if accepted:
                self.relaxed = accepted[0]
                self._record("commit", accepted[0], listed)
                return

            # 2. Prune the listed constraints known to be unacceptable.
            if bad:
                self.pruned |= bad
                self._record("prune", bad, listed)
                continue

            # 3. Continue: ask for one more MCS. One is always left: no target is pruned.
            self._record("continue", [], listed)
            mcs = self._next_mcs()
            assert mcs is not None, "no MCS left, and no target listed"
            self.found.append(mcs)
            self.rec.show(MCS, mcs, "found")
            self._judge_listed()

    def _alive(self):
        """Bitmask of the alive targets: those without a pruned constraint (`user.py`)."""
        if self._alive_cache[0] is not self.pruned:
            self._alive_cache = (self.pruned, alive_targets(self.scenario.target_masks, 0,
                                                            self.h.mask_of(self.pruned)))
        return self._alive_cache[1]

    def _next_mcs(self):
        """A new MCS that avoids the pruned constraints, or None if there is none left."""
        found = self.marco.next(keep=[self.soft[c] for c in self.h.sorted(self.pruned)],
                                time_limit=self.clock.remaining())
        self.clock.check()
        if found is None:
            return None
        _kind, subset = found
        return frozenset(self.leaf[id(c)] for c in subset)

    def _listed(self):
        return [m for m in self.found if not (m & self.pruned)]

    def _judge_listed(self):
        """A new screen: every listed constraint whose label is unknown is judged, in name
        order, since they all appear together."""
        with self.clock.paused():
            self.user.judge(self.h.sorted({c for m in self._listed() for c in m}))

    def _record(self, kind, arg, listed):
        """Record a step; `listed` is the screen when the step was taken, and the counts are
        those after the step."""
        n_leaves = len(self.h.leaves)
        # Accepting an MCS is the flat method's commit: like the hierarchical method's last
        # commit, it keeps every constraint that it does not relax, so nothing stays open.
        background = n_leaves - len(self.relaxed) if kind == "commit" else len(self.pruned)
        self.rec.step(kind, arg,
                      relaxed=len(self.relaxed),
                      background=background,
                      open_=n_leaves - len(self.relaxed) - background,
                      screen_sizes=[len(m) for m in listed])


class FlatNaive(FlatPrune):
    """Flat-Naive (module docstring). Since nothing depends on the user's answers but the
    stopping point, the MCSes come in the same order for every scenario of an instance."""

    def run(self):
        """Run until the user accepts an MCS. Raises TimeoutError at the time limit."""
        while True:
            self.clock.check()
            mcs = self._next_mcs()          # nothing is pruned: MARCO keeps nothing
            assert mcs is not None, "every MCS was shown, but none was a target"
            self.found.append(mcs)
            self.rec.show(MCS, mcs, "found")
            with self.clock.paused():
                accepted = mcs in self.scenario.targets
            if accepted:
                self.relaxed = mcs
                self._record("commit", mcs, [mcs])
                return
            self._record("continue", [], [mcs])

"""The flat baseline (design §6): MCS enumeration over the primitive constraints, with the same
simulated user as the hierarchical method. No hierarchy is shown, but the user's knowledge model
still uses it (closure gives Flat context too).

Screen: every MCS found so far that avoids the pruned constraints. Each request for the next MCS
adds one new MCS, found by CPMpy's MARCO (`cpmpy.tools.explain.MARCO`) over the primitive
constraints, in the order of their full names, with the pruned constraints kept: the map
proposes a seed that contains them and that no earlier MCS or MUS blocks, so the new MCS differs
from every earlier one. A satisfiable seed is grown to a maximal satisfiable set (MSS) as CPMpy
grows it: first every constraint that the model found satisfies, then the others in list order;
the new MCS is its complement. An unsatisfiable seed is shrunk to a MUS, which is blocked
together with the pruned constraints, and the map proposes another seed.

Strategy, first step that applies:
  1. accept a listed MCS whose constraints are all known to be acceptable: it is M*, and the run
     ends (counted as a commit);
  2. prune the listed constraints known to be unacceptable (listed MCSes that contain them
     disappear);
  3. continue: ask for one more MCS;
  4. restart, if no new MCS is left: nothing is pruned any more, so every MCS found so far is
     listed again; the blocking is kept, so later MCSes are still new.
A prune is always allowed: pruned constraints are never in M* (design §6).
Every new MCS and every restart start a new visit of the user; a prune does not.
"""
from cpmpy.tools.explain import MARCO
from cpmpy.tools.explain.hierarchical import MCS

from .clock import SOLVER
from .record import Recorder
from .user import SimulatedUser


class Flat:
    def __init__(self, inst, scenario, delta, *, seed, clock, journal=None, cost=False):
        h = self.h = inst.hierarchy
        self.scenario, self.delta, self.clock = scenario, delta, clock
        self.rec = Recorder(h, clock, journal)
        self.user = SimulatedUser(h, scenario.S_mask, delta, seed + "/user",
                                  on_draw=self.rec.draw, cost=cost)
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

    def run(self):
        """Run until the user accepts an MCS. Raises TimeoutError at the time limit."""
        label = self.user.label
        self._new_visit()
        while True:
            self.clock.check()
            # The user decides with the clock paused: they answer instantly (design §8).
            with self.clock.paused():
                listed = self._listed()
                accepted = [m for m in listed if self._accepts(m)]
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

            # 3. Continue: ask for one more MCS.
            self._record("continue", [], listed)
            mcs = self._next_mcs()
            if mcs is not None:
                self.found.append(mcs)
                self.rec.show(MCS, mcs, "found")
                self._new_visit()
                continue

            # 4. Restart: no new MCS is left.
            # Property (design §5): when every draw succeeds (δ = 1, or the cost setting), the
            # user never restarts.
            assert not self.user.certain, "restart with certain draws"
            self.pruned = frozenset()
            self._record("restart", [], listed)
            self._new_visit()

    def _accepts(self, mcs):
        """Step 1: the user accepts a listed MCS whose constraints are all known to be
        acceptable. Only M* lies inside S, so that is M*, and at most one listed MCS
        qualifies."""
        ok = all(self.user.label(c) is True for c in mcs)
        assert not ok or mcs == self.scenario.M, "accepted an MCS other than M*"
        return ok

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

    def _new_visit(self):
        """A new screen: every listed constraint without a known label gets a draw, in name
        order, since they all appear together."""
        with self.clock.paused():
            self.user.new_visit()
            self.user.judge(self.h.sorted({c for m in self._listed() for c in m}))

    def _record(self, kind, arg, listed):
        """Record a step; `listed` is the screen when the step was taken, and the counts are
        those after the step."""
        n_leaves = len(self.h.leaves)
        # Accepting an MCS is Flat's commit: like the hierarchical method's last commit, it
        # keeps every constraint that it does not relax, so nothing stays open.
        background = n_leaves - len(self.relaxed) if kind == "commit" else len(self.pruned)
        self.rec.step(kind, arg,
                      relaxed=len(self.relaxed),
                      background=background,
                      open_=n_leaves - len(self.relaxed) - background,
                      screen_sizes=[len(m) for m in listed])


class Naive(Flat):
    """Naive MCS enumeration, the worst case: the user recognises a suitable repair only when
    shown it in full, and cannot tell which constraints of an unsuitable one are to blame, so
    nothing is ever pruned. The screen shows one MCS at a time, in the order in which Flat's
    MARCO finds them when it keeps nothing, until the user accepts one (`suitable`): M*.

    The user makes no draws. Each MCS shown is one decision: "continue" (ask for the next one),
    or, for the last one, "commit". The constraints the user reads are the sizes of the screens
    in the step records. Since nothing depends on the user's answers but the stopping point, the
    MCSes come in the same order for every scenario of an instance."""

    def run(self):
        """Run until the user accepts an MCS. Raises TimeoutError at the time limit."""
        while True:
            self.clock.check()
            mcs = self._next_mcs()          # nothing is pruned: MARCO keeps nothing
            assert mcs is not None, "every MCS was shown, but none was suitable"
            self.found.append(mcs)
            self.rec.show(MCS, mcs, "found")
            with self.clock.paused():
                suitable = self.suitable(mcs)
            if suitable:
                self.relaxed = mcs
                self._record("commit", mcs, [mcs])
                return
            self._record("continue", [], [mcs])

    def suitable(self, mcs):
        """The user's verdict on a full repair: only M* is suitable."""
        return mcs == self.scenario.M

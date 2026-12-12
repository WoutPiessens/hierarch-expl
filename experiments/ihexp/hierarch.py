"""The hierarchical method, with the strategies Hierarch-Greedy and Hierarch-Cautious.

The screen shows the GMUSes and GMCSes of the current state known so far, found in this round or
carried over. The shown items are the open groups that occur in them.

A *round* of enumeration starts after an explore or a backtrack. It runs until the state's
explanations are exhausted, or until a commit or backtrack ends it. After a commit, the new
state's explanations are derived directly, so no round is needed. A prune continues the current
round in the new state.

The user acts on the screen with three *screen steps*, tried in this order:
  1. commit to a shown GMCS that contains a primitive constraint and whose groups are all known
     to be acceptable (ends the round);
  2. otherwise, backtrack if a shown GMUS consists only of known-unacceptable groups (ends the
     round);
  3. otherwise, prune all shown open groups known to be unacceptable, as one step, as soon as a
     shown GMCS avoids them all (the round continues).
The user tries them *on the fly*, whenever the screen changes. (The replays take the path of
such a run with complete rounds: `replay.py`.)

Once the round has ended and no screen step applies, the user takes the first step that applies:
  1. explore a shown open group that is known to be acceptable;
  2. backtrack, if a commit is in place;
  3. explore a shown open group whose label is unknown.

The strategies differ only in the commit step. Hierarch-Greedy commits to any GMCS as above.
Items of one GMCS can be acceptable through different targets, so a commit can head for a
*mixture*. Once nothing is open, the user looks at the repair: if it is not a target, no target
is alive, and she backtracks (step 2 after the round). Hierarch-Cautious commits only to a GMCS
that one alive target fits as far as she knows: some alive target has a constraint in every item
of the GMCS, and no other open item is known to hold one of its constraints (that item would go
to the background). The relaxed constraints then always lie in one alive target.

The explanations come from CPMpy's IH-Marco (or H-Marco, in the replays: `cpmpy/tools/explain`).
Every call gets the time the run has left, and the clock is checked after every call
(`clock.py`).
"""
import random
from functools import partial

from cpmpy.tools.explain import HMarco, IHMarco
from cpmpy.tools.explain.hierarchical import MCS, MUS, commit, explore, initial_state, prune

from .clock import SOLVER
from .record import Recorder
from .user import User, alive_targets


class Hierarch:
    """One run of the hierarchical method on one scenario.

    seed:      a string; the strategy's random choices derive from it;
    cautious:  Hierarch-Cautious instead of Hierarch-Greedy;
    algorithm: "ih" (IH-Marco) or "h" (H-Marco);
    journal:   an open text file for the recorder's journal (`record.py`), or None."""

    def __init__(self, inst, scenario, *, seed, clock, cautious=False, algorithm="ih",
                 journal=None):
        self.h = inst.hierarchy
        self.scenario = scenario
        self.cautious = cautious
        self.clock = clock
        self.rec = Recorder(self.h, clock, journal)
        self.user = User(self.h, scenario, self._alive, on_judge=self.rec.judge)
        # The strategy's random choices. Candidates are always sorted by name before a random
        # pick, so a choice does not depend on the order in which explanations were found.
        self.rng = random.Random(seed + "/strategy")
        self.engine = {"ih": IHMarco, "h": HMarco}[algorithm](self.h, inst.hard, solver=SOLVER,
                                                              map_solver=SOLVER)

        self.state = initial_state(self.h)
        self.screen = []            # explanations of the current state on screen
        self.exhausted = False      # the current state's explanations are all on screen
        # One entry per commit in place: (state before it, last explored group then, its GMCS).
        self.stack = []
        # Commits the user backtracked from, as (GMCS, relaxed constraints before the commit).
        # This pair fixes the state after the commit, so such a commit always leads to a dead
        # end, and the user never makes it again. Dead ends and knowledge survive backtracks.
        self.dead_ends = set()
        self.last_explored = None   # for the branch rule
        self._alive_cache = (None, 0)

    # -- the main loop --------------------------------------------------------------------

    def run(self):
        """Run until the run is over (`_done`). Raises TimeoutError if the time limit is
        reached."""
        self._new_round(self._enter(self.state))
        while not self._done():
            self.clock.check()
            if self._take(self._screen_step):
                continue
            if not self.exhausted:
                e = self.engine.next(time_limit=self.clock.remaining())
                self.clock.check()
                if e is None:
                    self.exhausted = True
                else:
                    self._show([e], "found")
                continue
            self._take(self._step_after_round)

    def _done(self):
        """The run is over once nothing is open and the user accepts the repair: a target. A
        repair that is not a target is a mixture: no target is alive then, and the only step
        that applies is a backtrack (step 2 after the round)."""
        return not self.state.open and self.state.relaxed in self.scenario.targets

    def _take(self, decide):
        """Let the user decide, with the clock paused (the user answers instantly), then take
        the chosen step, if any, with the clock running (the computation it triggers counts).
        Returns whether a step was taken."""
        with self.clock.paused():
            step = decide()
        if step is None:
            return False
        step()
        return True

    def _new_round(self, shown):
        self.screen = []
        self._show(shown, "carried")
        self.exhausted = False

    def _show(self, explanations, source):
        """Put explanations on screen, and trace them (`source`: found, carried or derived)."""
        for e in explanations:
            self.screen.append(e)
            self.rec.show(e.kind, e.groups, source)

    # -- deciding -------------------------------------------------------------------------

    def _shown(self):
        """The shown items: open groups that occur in an explanation on screen."""
        return set().union(*(e.groups for e in self.screen))

    def _screen_step(self):
        """Judge the shown items, then decide to commit, backtrack or prune if possible.

        Returns the step to take, or None."""
        label = self.user.label
        shown = self._shown()
        # Items whose label is unknown are judged: these are the items that just appeared,
        # and items that appear together are judged in name order.
        self.user.judge(self.h.sorted(shown))
        if self.stack:
            # After a commit the user only explores groups known to be acceptable, so every
            # shown item is judged at first sight.
            assert all(label(g) is not None for g in shown), "unknown item after a commit"

        gmcses = [e.groups for e in self.screen if e.kind == MCS]

        # 1. Commit to a GMCS of known-acceptable groups that contains a primitive constraint,
        #    and that is not a known dead end (Hierarch-Cautious: that one alive target fits).
        #    Several may qualify: pick one at random.
        candidates = [m for m in gmcses
                      if all(label(g) is True for g in m)
                      and any(self.h.is_leaf(g) for g in m)
                      and (m, self.state.relaxed) not in self.dead_ends
                      and (not self.cautious or self._fits_one_target(m))]
        if candidates:
            return partial(self._commit, self.rng.choice(sorted(candidates, key=self._key)))

        # 2. Backtrack if a shown GMUS consists of known-unacceptable groups only: every repair
        #    left then relaxes one of them, so no target is alive.
        if any(e.kind == MUS and all(label(g) is False for g in e.groups) for e in self.screen):
            assert self.stack and not self._alive(), \
                "GMUS of unacceptable groups while a target is alive"
            return self._backtrack

        # 3. Prune all shown known-unacceptable groups, once a shown GMCS avoids them all: that
        #    GMCS shows that the prune is allowed.
        bad = frozenset(g for g in shown if label(g) is False)
        if bad and any(not (m & bad) for m in gmcses):
            return partial(self._prune, bad)
        return None

    def _fits_one_target(self, gmcs):
        """Hierarch-Cautious: some alive target has a constraint in every item of the GMCS,
        and no open item outside it is known to hold a constraint of that target. What the
        user knows of an item: the targets below it if she judged it, else those known from
        the judgements of its descendants."""
        u = self.user

        def known(g):
            return u.below[g] if g in u.below else u.lower.get(g, 0)

        fit = self._alive()
        for g in gmcs:
            fit &= known(g)
        for g in self.state.open - gmcs:
            fit &= ~known(g)
        return bool(fit)

    def _step_after_round(self):
        """The step after the round."""
        label = self.user.label
        explorable = [g for g in self._shown() if not self.h.is_leaf(g)]
        acceptable = [g for g in explorable if label(g) is True]
        if acceptable:
            return partial(self._explore, self._branch(acceptable))
        if self.stack:
            return self._backtrack
        unknown = [g for g in explorable if label(g) is None]
        assert unknown, "no step applies"
        return partial(self._explore, self._branch(unknown))

    def _branch(self, candidates):
        """Branch rule: prefer a group below the most recently explored group; otherwise pick
        one at random."""
        below = [g for g in candidates
                 if self.last_explored is not None and self.h.is_below(g, self.last_explored)]
        return self.rng.choice(self.h.sorted(below or candidates))

    def _key(self, groups):
        """Sort key that orders sets of groups by their sorted names."""
        return tuple(sorted(self.h.order[g] for g in groups))

    # -- the steps ------------------------------------------------------------------------
    # Each step is recorded before the computation it triggers, so that a step stays in the
    # record even if that computation runs out of time.

    def _explore(self, g):
        new = explore(self.h, self.state, g)
        self._record("explore", [g], new)
        self.state, self.last_explored = new, g
        self._new_round(self._enter(new))

    def _commit(self, gmcs):
        new = commit(self.h, self.state, gmcs)
        self._record("commit", gmcs, new)
        self.stack.append((self.state, self.last_explored, gmcs))
        self.state = new
        # No round: the new state's explanations follow directly.
        self.screen = []
        self._show(self.engine.after_commit(new), "derived")
        self.exhausted = True

    def _backtrack(self):
        """Undo the last commit, together with the prunes and explores after it. The user's
        prunes are never wrong, so they backtrack until their last commit is undone, without
        stopping in between; this is one backtrack."""
        # Backtracking never loses a target.
        assert not self._alive(), "backtrack while a target is alive"
        before, last_explored, gmcs = self.stack.pop()
        self.dead_ends.add((gmcs, before.relaxed))
        self._record("backtrack", gmcs, before)
        # The most recently explored group is the one recorded for the restored state.
        self.state, self.last_explored = before, last_explored
        self._new_round(self._enter(before))

    def _prune(self, groups):
        """Prune known-unacceptable groups. The round continues; the screen is updated by the
        carry-over (IH-Marco) or a new start (H-Marco)."""
        new = prune(self.state, groups)
        self._record("prune", groups, new)
        self.state = new
        self.screen = []
        self._show(self._enter(new, after_prune=True), "carried")
        self.exhausted = False

    # -- bookkeeping ----------------------------------------------------------------------

    def _alive(self):
        """Bitmask of the targets alive in the current state (`user.py`)."""
        st = self.state
        if self._alive_cache[0] is not st:
            self._alive_cache = (st, alive_targets(self.scenario.target_masks,
                                                   self.h.mask_of(st.relaxed),
                                                   self.h.mask_of(st.background)))
        return self._alive_cache[1]

    def _enter(self, state, after_prune=False):
        """The engine's carry-over for a new state, within the time the run has left."""
        shown = self.engine.enter(state, after_prune, time_limit=self.clock.remaining())
        self.clock.check()
        return shown

    def _record(self, kind, arg, new_state):
        count = self.h.mask_of
        self.rec.step(kind, arg,
                      relaxed=count(new_state.relaxed).bit_count(),
                      background=count(new_state.background).bit_count(),
                      open_=count(new_state.open).bit_count(),
                      screen_sizes=[len(e.groups) for e in self.screen if e.kind == MCS])

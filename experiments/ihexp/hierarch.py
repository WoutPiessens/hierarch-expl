"""The hierarchical method with the Hierarch strategy (design §5).

The screen shows the GMUSes and GMCSes of the current state known so far, found in this round or
carried over (§7). The shown items are the open groups that occur in them.

A *round* of enumeration starts after an explore, a backtrack or a restart. It runs until the
state's explanations are exhausted, until the Partial cap is reached, or until a commit or
backtrack ends it. After a commit, the new state's explanations are derived directly, so no
round is needed. A prune continues the current round in the new state, with the same cap.

The user acts on the screen with three *screen steps*, tried in this order:
  1. commit to a shown GMCS that contains a primitive constraint and whose groups are all known
     to be acceptable (ends the round);
  2. otherwise, backtrack if a shown GMUS consists only of known-unacceptable groups (ends the
     round);
  3. otherwise, prune all shown open groups known to be unacceptable, as one step, as soon as a
     shown GMCS avoids them all (the round continues).
The user tries them *on the fly*, whenever the screen changes. (Q3 replays the path of such a
run with complete rounds: `replay.py`.)

Once the round has ended and no screen step applies, the user takes the first step that applies:
  1. explore a shown open group that is known to be acceptable;
  2. continue (Partial only): if the round stopped at the cap, raise the cap by n;
  3. backtrack, if a commit is in place;
  4. explore a shown open group whose label is unknown;
  5. restart from the initial state.

Hierarch commits only to a GMCS that contains a primitive constraint (design §13), so every
commit relaxes at least one constraint. A GMCS made of groups only is never committed to; the
user explores instead, and commits further down. Hierarch-Premature (`premature=True`) also
commits to such GMCSes: such a commit relaxes nothing yet, and only prunes the open groups
outside the GMCS.

Three exploratory options make the commit step stricter: `unary_share`, `forced` and
`no_leftovers` (see the class). The full suite (`suite.py`) runs `unary_share = 0.5` as
`full-cost-u50`.

The explanations come from CPMpy's IH-Marco or H-Marco (`cpmpy/tools/explain`). Every call gets
the time the run has left, and the clock is checked after every call (`clock.py`).
"""
import random
from functools import partial

from cpmpy.tools.explain import HMarco, IHMarco
from cpmpy.tools.explain.hierarchical import MCS, MUS, commit, explore, initial_state, prune

from .clock import SOLVER
from .record import Recorder
from .user import SimulatedUser


class Hierarch:
    """One run of the hierarchical method on one scenario.

    partial:     Partial enumeration (a round stops once `cap` explanations are on screen,
                 with cap = n, raised by n at every "continue") instead of Full;
    algorithm:   "ih" (IH-Marco) or "h" (H-Marco);
    seed:        a string; the user's and the strategy's random streams derive from it;
    premature:   Hierarch-Premature: also commit to GMCSes made of groups only;
    cost:        the cost setting of the simulated user (`user.py`);
    journal:     an open text file for the recorder's journal (`record.py`), or None;
    unary_share: exploratory: commit only to a GMCS of which at least this share of the groups
                 is unary (|G| = 1); with 1, every commit relaxes part of M* and none is undone;
    forced:      exploratory: commit only to a GMCS whose primitive constraints are all forced
                 (`_forced`), or whose groups are all unary;
    no_leftovers: exploratory: commit only if no shown group outside the GMCS is known to be
                 acceptable, since the commit would put it in the background; the user explores
                 instead (step 1 after the round). Single constraints left outside do not
                 count: two acceptable alternatives are never both inside one GMCS."""

    def __init__(self, inst, scenario, delta, *, partial, algorithm, seed, clock, n=100,
                 premature=False, journal=None, cost=False, unary_share=0.0, forced=False,
                 no_leftovers=False):
        self.h = inst.hierarchy
        self.scenario = scenario
        self.delta = delta
        self.partial, self.n = partial, n
        self.premature = premature
        self.unary_share, self.forced = unary_share, forced
        self.no_leftovers = no_leftovers
        self.clock = clock
        self.rec = Recorder(self.h, clock, journal)
        self.user = SimulatedUser(self.h, scenario.S_mask, delta, seed + "/user",
                                  on_draw=self.rec.draw, cost=cost)
        # The strategy's random choices. Candidates are always sorted by name before a random
        # pick, so a choice does not depend on the order in which explanations were found.
        self.rng = random.Random(seed + "/strategy")
        self.engine = {"ih": IHMarco, "h": HMarco}[algorithm](self.h, inst.hard, solver=SOLVER,
                                                              map_solver=SOLVER)

        self.state = initial_state(self.h)
        self.screen = []            # explanations of the current state on screen (Expl)
        self.exhausted = False      # the current state's explanations are all on screen
        self.cap = None             # Partial: the round stops once this many are on screen
        # One entry per commit in place: (state before it, last explored group then, its GMCS).
        self.stack = []
        # Commits the user backtracked from, as (GMCS, relaxed constraints before the commit).
        # This pair fixes the state after the commit, so such a commit always leads to a dead
        # end, and the user never makes it again. Dead ends and knowledge survive backtracks
        # and restarts.
        self.dead_ends = set()
        self.last_explored = None   # for the branch rule

    # -- the main loop --------------------------------------------------------------------

    def run(self):
        """Run until the run is over (`_done`). Raises TimeoutError if the time limit is
        reached."""
        self._new_round(self._enter(self.state))
        while not self._done():
            self.clock.check()
            if self._take(self._screen_step):
                continue
            if self._round_goes_on():
                e = self.engine.next(time_limit=self.clock.remaining())
                self.clock.check()
                if e is None:
                    self.exhausted = True
                else:
                    self._show([e], "found")
                continue
            self._take(self._step_after_round)

    def _done(self):
        """The run is over once nothing is open. Every relaxed constraint is then known to be
        acceptable, so the run has relaxed an MCS inside S, which is M* (design §5)."""
        if self.state.open:
            return False
        assert self.state.relaxed == self.scenario.M, "the run finished with another repair"
        return True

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
        self.cap = self.n if self.partial else None

    def _show(self, explanations, source):
        """Put explanations on screen, and trace them (`source`: found, carried or derived)."""
        for e in explanations:
            self.screen.append(e)
            self.rec.show(e.kind, e.groups, source)

    def _round_goes_on(self):
        return not self.exhausted and not (self.partial and len(self.screen) >= self.cap)

    # -- deciding -------------------------------------------------------------------------

    def _shown(self):
        """The shown items: open groups that occur in an explanation on screen."""
        return set().union(*(e.groups for e in self.screen))

    def _screen_step(self):
        """Judge the shown items, then decide to commit, backtrack or prune if possible.

        Returns the step to take, or None."""
        label = self.user.label
        shown = self._shown()
        # Items without a draw in this visit get one. Previously shown items had theirs, so
        # these are the items that just appeared; items that appear together are judged in
        # name order (design §4).
        self.user.judge(self.h.sorted(shown))
        if self.stack:
            # Property (design §5): after a commit the user only explores groups known to be
            # acceptable, so every shown item is judged at first sight.
            assert all(label(g) is not None for g in shown), "unknown item after a commit"

        gmcses = [e.groups for e in self.screen if e.kind == MCS]
        forced = self._forced() if self.forced else None

        # 1. Commit to a GMCS of known-acceptable groups that contains a primitive constraint
        #    (under Hierarch-Premature, that changes something), and that is not a known dead
        #    end. Several may qualify: pick one at random.
        candidates = [m for m in gmcses
                      if all(label(g) is True for g in m)
                      and commit_changes_something(self.h, self.state, m)
                      and (m, self.state.relaxed) not in self.dead_ends
                      and (self.premature or any(self.h.is_leaf(g) for g in m))
                      and self._strict_enough(m, forced)]
        if candidates:
            return partial(self._commit, self.rng.choice(sorted(candidates, key=self._key)))

        # 2. Backtrack if a shown GMUS consists of known-unacceptable groups only: every repair
        #    left then relaxes one of them.
        if any(e.kind == MUS and all(label(g) is False for g in e.groups) for e in self.screen):
            self._check_gmus_backtrack()
            return self._backtrack

        # 3. Prune all shown known-unacceptable groups, once a shown GMCS avoids them all: that
        #    GMCS shows that the prune is allowed (design §2).
        bad = frozenset(g for g in shown if label(g) is False)
        if bad and any(not (m & bad) for m in gmcses):
            return partial(self._prune, bad)
        return None

    def _strict_enough(self, gmcs, forced):
        """The exploratory commit rules (`unary_share`, `forced`, `no_leftovers`); all pass by
        default."""
        if self.no_leftovers:
            label = self.user.label
            if any(label(g) is True and not self.h.is_leaf(g) for g in self._shown() - gmcs):
                return False
        unary = sum(self.h.mask[g].bit_count() == 1 for g in gmcs)
        if unary < self.unary_share * len(gmcs):
            return False
        return (forced is None or unary == len(gmcs)
                or all(g in forced for g in gmcs if self.h.is_leaf(g)))

    def _forced(self):
        """The forced primitive constraints: those that are the only group not known to be
        unacceptable in a shown GMUS. While M* is reachable, a forced constraint is in M*: M*
        breaks every GMUS, and contains no constraint of an unacceptable group."""
        label = self.user.label
        out = set()
        for e in self.screen:
            if e.kind == MUS:
                rest = [g for g in e.groups if label(g) is not False]
                if len(rest) == 1 and self.h.is_leaf(rest[0]):
                    out.add(rest[0])
        return out

    def _step_after_round(self):
        """The step after the round (one always applies: restart is the last resort)."""
        label = self.user.label
        explorable = [g for g in self._shown() if not self.h.is_leaf(g)]
        acceptable = [g for g in explorable if label(g) is True]
        if acceptable:
            return partial(self._explore, self._branch(acceptable))
        if self.partial and not self.exhausted:
            return self._continue                  # the round stopped at the cap
        if self.stack:
            return self._backtrack
        unknown = [g for g in explorable if label(g) is None]
        if unknown:
            return partial(self._explore, self._branch(unknown))
        return self._restart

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
        self.user.new_visit()
        self._new_round(self._enter(new))

    def _commit(self, gmcs):
        new = commit(self.h, self.state, gmcs)
        self._record("commit", gmcs, new)
        self.stack.append((self.state, self.last_explored, gmcs))
        self.state = new
        self.user.new_visit()
        # No round: the new state's explanations follow directly (design §7).
        self.screen = []
        self._show(self.engine.after_commit(new), "derived")
        self.exhausted = True

    def _backtrack(self):
        """Undo the last commit, together with the prunes and explores after it. The user's
        prunes are never wrong, so they backtrack until their last commit is undone, without
        stopping in between; this is one backtrack (design §5)."""
        # Property (design §5): backtracking never loses M*.
        assert not self._target_reachable(), "backtrack while M* is still reachable"
        before, last_explored, gmcs = self.stack.pop()
        self.dead_ends.add((gmcs, before.relaxed))
        self._record("backtrack", gmcs, before)
        # The most recently explored group is the one recorded for the restored state.
        self.state, self.last_explored = before, last_explored
        self.user.new_visit()
        self._new_round(self._enter(before))

    def _restart(self):
        # Property (design §5): when every draw succeeds (δ = 1, or the cost setting), the user
        # never restarts.
        assert not self.user.certain, "restart with certain draws"
        new = initial_state(self.h)
        self._record("restart", [], new)
        self.stack.clear()
        self.state, self.last_explored = new, None
        self.user.new_visit()
        self._new_round(self._enter(new))

    def _prune(self, groups):
        """Prune known-unacceptable groups. The visit continues (no new draws), and so does the
        round, with the same cap; the screen is updated by the carry-over (IH-Marco) or a new
        round (H-Marco)."""
        new = prune(self.state, groups)
        self._record("prune", groups, new)
        self.state = new
        self.screen = []
        self._show(self._enter(new, after_prune=True), "carried")
        self.exhausted = False

    def _continue(self):
        self._record("continue", [], self.state)
        self.cap += self.n

    # -- bookkeeping ----------------------------------------------------------------------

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

    def _target_reachable(self):
        """Can the current state still end with relaxed = M*? Exactly when every relaxed
        constraint is in M* and no constraint of M* is in the background. Used only in
        assertions: the strategy never reads M* or S."""
        h, m = self.h, self.scenario.M_mask
        return (h.mask_of(self.state.relaxed) & ~m) == 0 and (h.mask_of(self.state.background) & m) == 0

    def _check_gmus_backtrack(self):
        """Property (design §5) of the backtrack on a GMUS of known-unacceptable groups (screen
        step 2): it needs a constraint of M* in the background, and only a commit can put one
        there."""
        assert self.stack and (self.h.mask_of(self.state.background) & self.scenario.M_mask), \
            "GMUS of unacceptable groups without M* in the background"


def commit_changes_something(h, st, gmcs):
    """A commit must relax or prune at least one group (design §5): it changes nothing only
    when the GMCS contains every open group and none of them is primitive."""
    return gmcs != st.open or any(h.is_leaf(v) for v in gmcs)

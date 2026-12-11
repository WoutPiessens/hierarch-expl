"""Q3: IH-Marco versus H-Marco on the same paths (design §10).

A Q3 run replays the path of a hierarchical run, its *source*: the steps in the source's trace,
in order. Before each step the round is completed: the enumeration runs until the state's
explanations are exhausted, so that the screen holds all of them, with IH-Marco as with H-Marco.
The step is then checked against that complete screen (a commit to a GMCS on it, an explore of
a shown group, a prune that a GMCS on it allows, a backtrack of the last commit) and taken, with
the same code as in `Hierarch`. No user is simulated: the decisions are the source's, so both
algorithms take exactly the same path, whatever the order in which they find the explanations,
and a replay is reproducible from the source's trace alone.

A replay records what any run records (`record.py`), without draws. The `wait` of a step is the
computation before it: the carry-over (IH-Marco) or the new start (H-Marco) after the previous
step, and the completion of the round.
"""
from cpmpy.tools.explain.hierarchical import MCS, initial_state

from .hierarch import Hierarch


class Replay(Hierarch):
    """Replay `path`, the steps of a hierarchical run on `scenario` as (type, node ids) pairs,
    with IH-Marco (`algorithm="ih"`) or H-Marco ("h")."""

    def __init__(self, inst, scenario, path, *, algorithm, clock, journal=None):
        # The user of `Hierarch` is never asked anything: the decisions come from the path.
        super().__init__(inst, scenario, 1, partial=False, algorithm=algorithm, seed="replay",
                         clock=clock, journal=journal)
        self.path = path

    def run(self):
        """Replay the whole path. Raises TimeoutError if the time limit is reached, and an
        AssertionError if a step cannot be taken on the complete screen or the path does not
        end with M*."""
        self._new_round(self._enter(self.state))
        for kind, ids in self.path:
            while not self.exhausted:          # complete the round
                self.clock.check()
                e = self.engine.next(time_limit=self.clock.remaining())
                self.clock.check()
                if e is None:
                    self.exhausted = True
                else:
                    self._show([e], "found")
            self._replay(kind, frozenset(ids))
        self._check_end()

    def _check_end(self):
        """A path ends with the repair of its run: M*, with nothing open."""
        assert not self.state.open and self.state.relaxed == self.scenario.M, \
            "the path does not end with M*"

    def _replay(self, kind, ids):
        gmcses = [e.groups for e in self.screen if e.kind == MCS]
        shown = self._shown()
        if kind == "explore":
            assert len(ids) == 1 and ids <= shown and not self.h.is_leaf(min(ids)), \
                "explore: not a shown group"
            self._explore(min(ids))
        elif kind == "commit":
            assert ids in gmcses, "commit: not a GMCS on the screen"
            self._commit(ids)
        elif kind == "prune":
            assert ids <= shown and any(not (m & ids) for m in gmcses), \
                "prune: no GMCS on the screen allows it"
            self._prune(ids)
        elif kind == "backtrack":
            assert self.stack and self.stack[-1][2] == ids, "backtrack: not of the last commit"
            self._backtrack()
        elif kind == "restart":
            new = initial_state(self.h)
            self._record("restart", [], new)
            self.stack.clear()
            self.state, self.last_explored = new, None
            self._new_round(self._enter(new))
        else:                                  # continue (Partial): every round is complete here
            self._record("continue", [], self.state)

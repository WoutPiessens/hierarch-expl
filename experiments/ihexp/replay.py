"""IH-Marco versus H-Marco on the same paths: the replays.

A replay takes the path of a hierarchical run, its *source*: the steps in the source's trace, in
order. Before each step the round is completed: the enumeration runs until the state's
explanations are exhausted, so that the screen holds all of them, with IH-Marco as with H-Marco.
The step is then checked against that complete screen (a commit to a GMCS on it, an explore of
a shown group, a prune that a GMCS on it allows, a backtrack of the last commit) and taken, with
the same code as in `Hierarch`. No user is simulated: the decisions are the source's, so both
algorithms take exactly the same path, whatever the order in which they find the explanations,
and a replay is reproducible from the source's trace alone. The path ends with a target, and
each of its backtracks undoes a commit after which no target was alive.

A replay records what any run records (`record.py`), without judgements. The `wait` of a step
is the computation before it: the carry-over (IH-Marco) or the new start (H-Marco) after the
previous step, and the completion of the round.
"""
from cpmpy.tools.explain.hierarchical import MCS

from .hierarch import Hierarch


class Replay(Hierarch):
    """Replay `path`, the steps of a hierarchical run on `scenario` as (type, node ids) pairs,
    with IH-Marco (`algorithm="ih"`) or H-Marco ("h")."""

    def __init__(self, inst, scenario, path, *, algorithm, clock, journal=None):
        # The user of `Hierarch` is never asked anything: the decisions come from the path.
        super().__init__(inst, scenario, seed="replay", clock=clock, algorithm=algorithm,
                         journal=journal)
        self.path = path

    def run(self):
        """Replay the whole path. Raises TimeoutError if the time limit is reached, and an
        AssertionError if a step cannot be taken on the complete screen or the path does not
        end with a target."""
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
        assert self._done(), "the path does not end with a target"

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
        else:
            assert kind == "backtrack", f"not a step of the hierarchical method: {kind}"
            assert self.stack and self.stack[-1][2] == ids, "backtrack: not of the last commit"
            self._backtrack()

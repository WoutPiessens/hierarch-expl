"""Per-step records and step counts (design §9).

Every method records each step at the moment the user takes it. A step record holds:

- `type`: explore, commit, prune, backtrack, restart or continue (the same types for every
  method; Flat's accept is its commit, and its request for the next MCS is a continue);
- `arg`: full names of the step's argument, sorted: the group explored, the GMCS (or MCS)
  committed, the groups (or constraints) pruned, or the GMCS whose commit a backtrack undoes;
  empty for restart and continue;
- `wait`: the computation time (s) since the previous step, or since the start of the run. The
  user answers instantly, so this is the time a real user would wait (design §8);
- `relaxed`, `background`, `open`: the numbers of primitive constraints in each status after the
  step;
- `screen`: the sizes of the GMCSes (or MCSes) on screen when the step is taken.

Step counts are decisions (design §9): a prune counts once per group (or constraint) it
prunes; every other step counts once. A backtrack undoes exactly one commit, so it counts once.

The recorder also keeps the *trace* of the run: every event of the interaction, in order, with
node ids (preorder indices in hierarchy.json, root = 0) instead of names:

- ["show", kind, ids, source]: an explanation appears on screen: a GMUS or GMCS ("MUS",
  "MCS") of open groups, or one of Flat's MCSes. `source` says where it came from: "found" by
  the enumeration, "carried" over from earlier states by IH-Marco, or "derived" after a commit,
  without solver calls;
- ["draw", id, label, k]: the simulated user's draw for an item: the label learned (true or
  false), or null if the draw failed, and k = d(v) − d(a), the levels between the item and
  the deepest ancestor known to be acceptable at that moment; a draw costs δ^k in the cost
  setting (`user.py`, design §4);
- ["step", type, ids]: a step, as in the step records.

Runs are deterministic, so re-executing a run reproduces its trace exactly, except that a run
cut by the time limit may stop at another point (`run.py`, command `rerun`).

The *journal* of a run is a text file with every event as one JSON line, written as the run
goes on, and flushed to disk at every step; a step's line carries its step record as a fourth
element. If the run's process dies or is killed before it reports, `run.py` rebuilds the
counts, the step records and the trace from the journal (`read_journal`), so no run ever loses
its counts.
"""
import json

STEP_TYPES = ("explore", "commit", "prune", "backtrack", "restart", "continue")


def counts(steps):
    """The step counts of a list of step records, with every step type present."""
    out = dict.fromkeys(STEP_TYPES, 0)
    for s in steps:
        out[s["type"]] += len(s["arg"]) if s["type"] == "prune" else 1
    return out


class Recorder:
    def __init__(self, hierarchy, clock, journal=None):
        self.h, self.clock = hierarchy, clock
        self.journal = journal  # an open text file, or None
        self.steps = []
        self.events = []        # the trace
        self._last = 0.0

    def show(self, kind, items, source):
        """An explanation (or one of Flat's MCSes) appears on screen."""
        self._event(["show", kind, sorted(items), source])

    def draw(self, item, label, k):
        """The user's draw for an item: the label learned, or None if the draw failed, and its
        k (`user.py`)."""
        self._event(["draw", item, label, k])

    def step(self, kind, arg, relaxed, background, open_, screen_sizes):
        assert kind in STEP_TYPES
        now = self.clock.elapsed()
        record = {
            "type": kind,
            "arg": self.h.names(arg),
            "wait": round(now - self._last, 4),
            "relaxed": relaxed,
            "background": background,
            "open": open_,
            "screen": sorted(screen_sizes),
        }
        self.steps.append(record)
        self._event(["step", kind, sorted(arg)], record)
        self._last = now

    def counts(self):
        return counts(self.steps)

    def _event(self, event, step=None):
        self.events.append(event)
        if self.journal is not None:
            with self.clock.paused():
                self.journal.write(json.dumps(event if step is None else event + [step]) + "\n")
                if step is not None:
                    self.journal.flush()


def read_journal(path):
    """The events and step records in a journal, up to its last complete line."""
    events, steps = [], []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    event = json.loads(line)
                except ValueError:      # a line cut off by the end of the process
                    break
                if event[0] == "step":
                    steps.append(event[3])
                    event = event[:3]
                events.append(event)
    except FileNotFoundError:
        pass
    return events, steps

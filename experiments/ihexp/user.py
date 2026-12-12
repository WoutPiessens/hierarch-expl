"""The simulated user, who discovers her preferences gradually.

Truth. The user accepts any of the scenario's targets as the repair, and nothing else
(`instance.py`). Other MCSes inside the union of the targets, *mixtures*, are not acceptable:
she would accept any target, but cannot list them, and recognises one only when she sees it in
full. A target is *alive* while it can still be the outcome: every relaxed constraint is in it,
and none of its constraints is in the background (or pruned, in the flat method). A node (a
group or a primitive constraint) is *acceptable* iff some constraint below it belongs to an
alive target. So a constraint of T2 is acceptable until a commit relaxes a constraint outside T2
or puts a constraint of T2 in the background; a backtrack can make it acceptable again.

Knowledge. Initially the user knows nothing. When an item v whose label is unknown is shown,
she *judges* it: she learns which targets have a constraint below v. That does not change, so
v's label then follows the state without another judgement. Closure: a node with no target
below makes its whole subtree known to hold none; a node with targets below tells each ancestor
that those targets are below it too, which makes the ancestor acceptable while one of them is
alive. Otherwise the ancestor's label is unknown, and it is judged when shown. The methods and
strategies never read the targets; they only use what the user knows (`label`, and for
Hierarch-Cautious the targets known to be below an item).
"""


def alive_targets(masks, relaxed_mask, background_mask):
    """Bitmask of the alive targets, given the leaf masks of the targets and of the relaxed and
    background constraints."""
    return sum(1 << i for i, t in enumerate(masks)
               if not (relaxed_mask & ~t) and not (background_mask & t))


class User:
    """The user of the module docstring. `alive()` returns the bitmask of the alive targets in
    the method's current state. `on_judge(item, label)` is called after every judgement, with
    the label it gave; the methods pass their recorder's `judge`, for the trace."""

    def __init__(self, hierarchy, scenario, alive, on_judge=None):
        self.h = hierarchy
        self.masks = scenario.target_masks
        self.alive = alive
        self.on_judge = on_judge
        self.below = {}     # node -> bitmask of the targets below it (from its judgement: exact)
        self.lower = {}     # node -> bitmask of targets known to be below it (from below)

    def label(self, v):
        """True, False, or None if the user does not know the label of v (yet)."""
        alive = self.alive()
        s = self.below.get(v)
        if s is not None:
            return bool(s & alive)
        if self.lower.get(v, 0) & alive:
            return True
        return None

    def judge(self, items):
        """Judge every item in `items` whose label is unknown, in the given order. Each
        judgement uses what the user knows at that moment, so the order matters: callers pass
        items that appear together sorted by name (`Hierarchy.sorted`)."""
        for v in items:
            if self.label(v) is not None:
                continue
            self._learn_targets(v)
            if self.on_judge is not None:
                self.on_judge(v, self.label(v))

    def _learn_targets(self, v):
        mv = self.h.mask[v]
        s = sum(1 << i for i, t in enumerate(self.masks) if mv & t)
        self.below[v] = s
        if s:
            for a in self.h.ancestors(v):
                self.lower[a] = self.lower.get(a, 0) | s
        else:
            stack = list(self.h.children[v])
            while stack:
                u = stack.pop()
                self.below[u] = 0
                stack.extend(self.h.children[u])

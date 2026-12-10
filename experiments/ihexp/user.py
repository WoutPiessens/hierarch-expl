"""The simulated user, who discovers their preferences gradually (design §4).

Truth: node v is *acceptable* if v or some leaf below it is in S, and *unacceptable* otherwise.
The methods and strategies never read S; they only use what the user knows (`label`).

Knowledge: initially the user knows no label. When a screen shows an item v (a group or a
primitive constraint) whose label is unknown, the user judges it (a *draw*). Let a be the
deepest ancestor of v, other than the root, that is known to be acceptable (d(a) = −1 if there
is none), and k(v) = d(v) − d(a), the number of levels from that context down to v. There are
two settings:

- chance (the default): the draw succeeds, and the user learns the label, with probability
  δ^m(v), where m(v) = k(v) − 1 and δ ≤ 1;
- cost (`cost=True`): the draw always succeeds, and costs δ^k(v), with δ ≥ 1 the cost of each
  level of missing context. An item directly below a known-acceptable group costs δ; a
  constraint at depth 4 whose ancestor at depth 2 is known costs δ². The user's cost is the
  sum over their draws (`total_cost`). Since every label is learnt at first sight, the user
  acts exactly as in the chance setting at δ = 1, whatever δ is: only the cost depends on δ.

One chance per item per visit: an item gets at most one draw per visit. The method decides when
a new visit starts (`new_visit`): every explore, commit, backtrack and restart in the
hierarchical method; every new MCS and every restart in Flat. A prune or a "continue" keeps the
current visit.

Closure: a node found acceptable makes its ancestors acceptable; a node found unacceptable makes
its whole subtree unacceptable.
"""
import random


class SimulatedUser:
    def __init__(self, hierarchy, S_mask, delta, seed, on_draw=None, cost=False):
        self.h = hierarchy
        self.S_mask = S_mask
        self.delta = delta
        self.cost_setting = cost
        # Every draw succeeds in the cost setting, and in the chance setting at δ = 1.
        self.certain = cost or delta == 1
        self.total_cost = 0     # the cost of the draws so far, in the cost setting
        # The user draws from their own random stream, separate from the strategy's (§4).
        self.rng = random.Random(seed)
        self.known = {}        # node id -> True (acceptable) or False (unacceptable)
        self.drawn = set()     # items that had their draw in the current visit
        # Called as on_draw(item, label, k) after every draw, with the label learned, or None
        # if the draw failed, and k(item); the methods pass their recorder's `draw`, for the
        # trace.
        self.on_draw = on_draw

    def new_visit(self):
        self.drawn.clear()

    def label(self, v):
        """True, False, or None if the user does not know the label of v (yet)."""
        return self.known.get(v)

    def judge(self, items):
        """Give each item in `items` its draw, in the given order.

        Items with a known label need no draw, and an item that already had its draw in this
        visit gets no second one, even if its context has become known since (§4). Each draw
        uses what the user knows at that moment, so the order matters: callers pass items that
        appear together sorted by name (`Hierarchy.sorted`)."""
        for v in items:
            if v in self.known or v in self.drawn:
                continue
            self.drawn.add(v)
            m = self.m(v)
            if self.cost_setting:
                learned = True
                self.total_cost += self.delta ** (m + 1)
            else:
                learned = self.rng.random() < self.delta ** m
            if learned:
                self._learn(v, bool(self.h.mask[v] & self.S_mask))
            if self.on_draw is not None:
                self.on_draw(v, self.known[v] if learned else None, m + 1)

    def m(self, v):
        """m(v) = d(v) − d(a) − 1, with a the deepest known-acceptable proper ancestor."""
        d_a = -1
        for a in self.h.ancestors(v):          # from the parent upwards, root excluded
            if self.known.get(a) is True:
                d_a = self.h.depth[a]
                break
        return self.h.depth[v] - d_a - 1

    def _learn(self, v, acceptable):
        """Learn the label of v, with closure."""
        if acceptable:
            self.known[v] = True
            for a in self.h.ancestors(v):
                self.known[a] = True
        else:
            stack = [v]
            while stack:
                u = stack.pop()
                self.known[u] = False
                stack.extend(self.h.children[u])

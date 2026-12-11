"""Latent MCSes: the user accepts any of K repairs, the *targets*, and nothing else.

In the paper's scenarios the user accepts one repair, M*, and S (M* plus decoys) says which
constraints she finds acceptable. Here she has K = 5 targets T1..TK, MCSes of the instance that
lie inside one small core (`benchmarks-latent-mcs/`, sampled by `sample_multi.py`). Other MCSes
inside the union of the targets, *mixtures*, are not acceptable: the user would accept any
target, but cannot list them, and recognises one only when she sees it in full.

The user (`LatentUser`). A target is *alive* while it can still be the outcome: every relaxed
constraint is in it, and none of its constraints is in the background (or pruned, in Flat). A
node is acceptable iff some constraint below it belongs to an alive target. So a constraint of
T2 is acceptable until a commit relaxes a constraint outside T2 or puts a constraint of T2 in
the background; a backtrack can make it acceptable again. With one target, this is the user of
`user.py` with S = M*, except that nothing is acceptable once M* is unreachable.

Knowledge, in the cost setting of `user.py` (every draw succeeds): a draw on v tells the user
which targets have a constraint below v. That does not change, so v's label follows the state
without another draw. Closure as in `user.py`: a node with no target below makes its subtree
known to hold none; a node with targets below tells each ancestor that those targets are below
it too, which makes the ancestor acceptable while one of them is alive. Otherwise the
ancestor's label is unknown, and it gets a draw when shown.

The methods:
- `LatentNaive`: naive MCS enumeration (`flat.Naive`): MCSes one at a time, nothing pruned and
  nothing judged, until a target appears;
- `LatentFlat`: Flat (`flat.Flat`): the user judges the listed constraints and prunes those
  known to be unacceptable, but accepts a listed MCS only if it is a target;
- `LatentHierarch`: the hierarchical method with the Hierarch strategy (`hierarch.Hierarch`),
  unchanged but for the labels. Items of one GMCS can be acceptable through different targets,
  so a commit can head for a mixture. Once nothing is open, the user looks at the repair: if it
  is not a target, she backtracks (step 3 after the round), and that commit becomes a dead end.
  `joint` (Hierarchical-joint): she commits only to a GMCS that one alive target fits as far as
  she knows: some alive target has a constraint in every item of the GMCS, and no other open
  item is known to hold one of its constraints (that item would go to the background). The
  relaxed constraints then always lie in one alive target, so the final check never fails.
- `LatentReplay`: Q3 on these scenarios, the path of a finished Hierarchical run replayed with
  IH-Marco or H-Marco, completing the enumeration of every state before each step
  (`replay.py`).
"""
import json
from dataclasses import dataclass
from pathlib import Path

from .flat import Flat, Naive
from .hierarch import Hierarch
from .instance import list_instances
from .replay import Replay
from .user import SimulatedUser

# The latent-MCS scenarios, next to `benchmarks/`: <family>/<number>/oracles.json, a list of
# {"seed", "bin", "targets", ...} dicts with the targets as lists of full names, smallest first.
LATENT = Path(__file__).resolve().parent.parent / "benchmarks-latent-mcs"


@dataclass(frozen=True)
class LatentScenario:
    seed: int           # the slot's seed in oracles.json; identifies it within the instance
    bin: str            # the bin of the smallest target: "<=5", "6-10" or "11-15"
    targets: tuple      # frozensets of leaf ids, smallest first
    target_masks: tuple
    S: frozenset        # the union of the targets
    S_mask: int


def make_latent_scenario(h, seed, bin_, targets):
    """A scenario from targets given as lists of full names of leaves."""
    ts = tuple(frozenset(h.by_name[x] for x in t) for t in targets)
    assert ts and all(h.is_leaf(v) for t in ts for v in t), "no targets, or not leaves"
    S = frozenset().union(*ts)
    return LatentScenario(seed, bin_, ts, tuple(h.mask_of(t) for t in ts), S, h.mask_of(S))


def load_latent_scenario(inst, seed):
    """The latent-MCS scenario `seed` of an instance."""
    with open(LATENT / inst.family / str(inst.number) / "oracles.json", encoding="utf-8") as f:
        spec = next(o for o in json.load(f) if o["seed"] == seed)
    return make_latent_scenario(inst.hierarchy, spec["seed"], spec["bin"], spec["targets"])


def load_latent_index():
    """(family, number, seed, bin, target sizes) for every latent-MCS scenario."""
    out = []
    for fam, num in list_instances():
        with open(LATENT / fam / str(num) / "oracles.json", encoding="utf-8") as f:
            for spec in json.load(f):
                out.append((fam, num, spec["seed"], spec["bin"],
                            [len(t) for t in spec["targets"]]))
    return out


def alive_targets(masks, relaxed_mask, background_mask):
    """Bitmask of the alive targets."""
    return sum(1 << i for i, t in enumerate(masks)
               if not (relaxed_mask & ~t) and not (background_mask & t))


class LatentUser(SimulatedUser):
    """The user of the module docstring, in the cost setting. `alive()` returns the bitmask of
    the alive targets in the method's current state."""

    def __init__(self, hierarchy, scenario, delta, seed, alive, on_draw=None):
        super().__init__(hierarchy, scenario.S_mask, delta, seed, on_draw=on_draw, cost=True)
        self.masks = scenario.target_masks
        self.alive = alive
        self.below = {}     # node -> bitmask of the targets below it (from its draw: exact)
        self.lower = {}     # node -> bitmask of targets known to be below it (from below)

    def label(self, v):
        alive = self.alive()
        s = self.below.get(v)
        if s is not None:
            return bool(s & alive)
        if self.lower.get(v, 0) & alive:
            return True
        return None

    def judge(self, items):
        """As `SimulatedUser.judge` in the cost setting: an item whose label is unknown gets a
        draw, at most one per visit."""
        for v in items:
            if v in self.drawn or self.label(v) is not None:
                continue
            self.drawn.add(v)
            m = self.m(v)
            self.total_cost += self.delta ** (m + 1)
            self._learn_targets(v)
            if self.on_draw is not None:
                self.on_draw(v, self.label(v), m + 1)

    def m(self, v):
        d_a = -1
        for a in self.h.ancestors(v):
            if self.label(a) is True:
                d_a = self.h.depth[a]
                break
        return self.h.depth[v] - d_a - 1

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


class LatentNaive(Naive):
    def suitable(self, mcs):
        """The user's verdict on a full repair: any target is suitable."""
        return mcs in self.scenario.targets


class LatentFlat(Flat):
    """Flat, but the user accepts a listed MCS only if it is a target. Pruned constraints are
    in no alive target, so every target stays alive, and one is listed in the end."""

    def __init__(self, inst, scenario, delta, *, seed, clock, journal=None, cost=True):
        super().__init__(inst, scenario, delta, seed=seed, clock=clock, journal=journal)
        self.user = LatentUser(self.h, scenario, delta, seed + "/user", self._alive,
                               on_draw=self.rec.draw)
        self._cache = (None, 0)

    def _alive(self):
        if self._cache[0] is not self.pruned:
            self._cache = (self.pruned, alive_targets(self.scenario.target_masks, 0,
                                                      self.h.mask_of(self.pruned)))
        return self._cache[1]

    def _accepts(self, mcs):
        return mcs in self.scenario.targets


class LatentHierarch(Hierarch):
    """The hierarchical method with the latent-MCS user; `joint`: Hierarchical-joint."""

    def __init__(self, inst, scenario, delta, *, joint=False, **kw):
        super().__init__(inst, scenario, delta, **kw)
        self.joint = joint
        self.user = LatentUser(self.h, scenario, delta, kw["seed"] + "/user", self._alive,
                               on_draw=self.rec.draw)
        self._cache = (None, 0)

    def _alive(self):
        st = self.state
        if self._cache[0] is not st:
            self._cache = (st, alive_targets(self.scenario.target_masks,
                                             self.h.mask_of(st.relaxed),
                                             self.h.mask_of(st.background)))
        return self._cache[1]

    def _done(self):
        """The run is over once nothing is open and the user accepts the repair: a target. A
        repair that is not a target is a mixture: no target is alive then, and the only step
        that applies is a backtrack (step 3 after the round)."""
        return not self.state.open and self.state.relaxed in self.scenario.targets

    def _strict_enough(self, gmcs, forced):
        return (super()._strict_enough(gmcs, forced)
                and (not self.joint or self._fits_one_target(gmcs)))

    def _fits_one_target(self, gmcs):
        """Hierarchical-joint: some alive target has a constraint in every item of the GMCS,
        and no open item outside it is known to hold a constraint of that target. What the
        user knows of an item: the targets below it if it had a draw, else those known from
        its descendants' draws."""
        u = self.user

        def known(g):
            return u.below[g] if g in u.below else u.lower.get(g, 0)

        fit = self._alive()
        for g in gmcs:
            fit &= known(g)
        for g in self.state.open - gmcs:
            fit &= ~known(g)
        return bool(fit)

    def _target_reachable(self):
        return self._alive() != 0

    def _check_gmus_backtrack(self):
        """With several targets: a GMUS of unacceptable groups means that no target is
        alive."""
        assert self.stack and not self._alive(), \
            "GMUS of unacceptable groups while a target is alive"


class LatentReplay(Replay):
    """Q3 on a latent-MCS path: the path of a finished Hierarchical run (`LatentHierarch`),
    replayed with complete rounds before each step, as in `replay.py`. The path ends with a
    target, and each of its backtracks undoes a commit after which no target was alive."""

    def _target_reachable(self):
        st = self.state
        return alive_targets(self.scenario.target_masks, self.h.mask_of(st.relaxed),
                             self.h.mask_of(st.background)) != 0

    def _check_end(self):
        assert not self.state.open and self.state.relaxed in self.scenario.targets, \
            "the path does not end with a target"

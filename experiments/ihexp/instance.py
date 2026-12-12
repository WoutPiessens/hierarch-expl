"""Benchmark instances and their scenarios.

Each instance lives in `benchmarks/<family>/<number>/`:

- `constraints.pkl`: a pickled dict `{"all": [...], "hard": [...]}`, where `all` is a list of
  CPMpy constraints and `hard` lists the indices of the hard ones;
- `hierarchy.json`: a tree of `{"name", "constraints", "children"}` dicts. Its leaves are the
  soft (primitive) constraints; a leaf lists the indices (into `all`) of the CPMpy constraints
  that together form that one primitive constraint. Inner nodes are *groups*;
- `scenarios.json`: the scenarios, a list of `{"seed", "bin", "grown_from", "core", "targets",
  ...}` dicts (`sample_scenarios.py`). In a scenario the user accepts any of K = 5 repairs, the
  *targets*: MCSes of the instance that lie inside one small core, given as lists of full names
  of leaves, smallest first. `seed` identifies the scenario within its instance, and `bin` is
  the bin of the size of its smallest target: "<=5", "6-10" or "11-15".

The hierarchy is read into CPMpy's `ConstraintNode` tree and indexed with its `Hierarchy`
(`cpmpy/tools/explain/hierarchical.py`): nodes are numbered 0..n-1 in depth-first preorder,
with the root as node 0, and sets of primitive constraints are often represented as *leaf
masks*, Python integers with one bit per leaf.
"""
import json
import pickle
import re
from dataclasses import dataclass
from pathlib import Path

from cpmpy.expressions import variables as _vars
from cpmpy.tools.explain.hierarchical import Hierarchy, constraint_node_from_dict
from cpmpy.transformations.get_variables import get_variables

# The benchmarks directory, next to this package.
BENCHMARKS = Path(__file__).resolve().parent.parent / "benchmarks"


@dataclass(frozen=True)
class Scenario:
    """The targets of the user: the repairs she accepts."""
    seed: int           # identifies the scenario within its instance
    bin: str            # the bin of the smallest target: "<=5", "6-10" or "11-15"
    targets: tuple      # frozensets of leaf ids, smallest first
    target_masks: tuple
    S: frozenset        # the union of the targets
    S_mask: int


def make_scenario(h, seed, bin_, targets):
    """A scenario from targets given as lists of full names of leaves."""
    ts = tuple(frozenset(h.by_name[x] for x in t) for t in targets)
    assert ts and all(h.is_leaf(v) for t in ts for v in t), "no targets, or not leaves"
    S = frozenset().union(*ts)
    return Scenario(seed, bin_, ts, tuple(h.mask_of(t) for t in ts), S, h.mask_of(S))


@dataclass
class Instance:
    family: str
    number: int
    hard: list           # CPMpy constraints
    hierarchy: Hierarchy
    scenarios: list      # of Scenario, in the order of scenarios.json

    def scenario(self, seed):
        return next(s for s in self.scenarios if s.seed == seed)


def load_instance(family, number):
    """Load `benchmarks/<family>/<number>/`."""
    d = BENCHMARKS / family / str(number)
    with open(d / "constraints.pkl", "rb") as f:
        data = pickle.load(f)
    all_constraints = data["all"]
    _advance_var_counters(all_constraints)
    hard = [all_constraints[i] for i in data["hard"]]
    with open(d / "hierarchy.json", encoding="utf-8") as f:
        h = Hierarchy(constraint_node_from_dict(json.load(f), all_constraints))
    with open(d / "scenarios.json", encoding="utf-8") as f:
        scenarios = [make_scenario(h, spec["seed"], spec["bin"], spec["targets"])
                     for spec in json.load(f)]
    return Instance(family, int(number), hard, h, scenarios)


def list_instances():
    """All (family, number) pairs in the benchmarks directory, sorted."""
    out = []
    for fam in sorted(p.name for p in BENCHMARKS.iterdir() if p.is_dir()):
        for num in sorted(int(p.name) for p in (BENCHMARKS / fam).iterdir() if p.is_dir()):
            out.append((fam, num))
    return out


def load_scenario_index():
    """(family, number, seed, bin, target sizes) for every scenario, without unpickling
    constraints."""
    out = []
    for fam, num in list_instances():
        with open(BENCHMARKS / fam / str(num) / "scenarios.json", encoding="utf-8") as f:
            for spec in json.load(f):
                out.append((fam, num, spec["seed"], spec["bin"],
                            [len(t) for t in spec["targets"]]))
    return out


def _advance_var_counters(constraints):
    """Move CPMpy's automatic variable-name counters past the names used in the pickle.

    CPMpy names new variables BV0, BV1, ... (and IV0, ...) from global counters, which restart at
    0 in every process. Unpickled variables may already carry such names, and CPMpy identifies
    variables by name, so a new auxiliary variable could otherwise clash with one of them."""
    max_bv, max_iv = _vars._BoolVarImpl.counter, _vars._IntVarImpl.counter
    for v in get_variables(constraints):
        m = re.fullmatch(re.escape(_vars._BV_PREFIX) + r"(\d+)", v.name or "")
        if m:
            max_bv = max(max_bv, int(m.group(1)) + 1)
            continue
        m = re.fullmatch(re.escape(_vars._IV_PREFIX) + r"(\d+)", v.name or "")
        if m:
            max_iv = max(max_iv, int(m.group(1)) + 1)
    _vars._BoolVarImpl.counter, _vars._IntVarImpl.counter = max_bv, max_iv

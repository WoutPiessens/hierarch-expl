"""Benchmark instances and scenarios (design §3).

Each instance lives in `benchmarks/<family>/<number>/`:

- `constraints.pkl`: a pickled dict `{"all": [...], "hard": [...]}`, where `all` is a list of
  CPMpy constraints and `hard` lists the indices of the hard ones;
- `hierarchy.json`: a tree of `{"name", "constraints", "children"}` dicts. Its leaves are the
  soft (primitive) constraints; a leaf lists the indices (into `all`) of the CPMpy constraints
  that together form that one primitive constraint. Inner nodes are *groups*;
- `oracles.json`: the scenarios, a list of `{"seed", "bin", "S", "M"}` dicts, where `M` is the
  target MCS M* and `S` the user's hidden set of acceptable constraints (M* plus decoys), both
  given as full names of leaves.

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
    """A target MCS M* and the user's hidden set S of acceptable constraints (design §3)."""
    seed: int        # the seed with which the scenario was sampled; identifies it within the instance
    bin: str         # bin of |M*|: "<=5", "6-10" or "11-15"
    S: frozenset     # leaf ids
    M: frozenset     # leaf ids of M*
    S_mask: int
    M_mask: int


@dataclass
class Instance:
    family: str
    number: int
    hard: list           # CPMpy constraints
    hierarchy: Hierarchy
    scenarios: list      # of Scenario, in the order of oracles.json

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
    with open(d / "oracles.json", encoding="utf-8") as f:
        scenarios = []
        for spec in json.load(f):
            S = frozenset(h.by_name[x] for x in spec["S"])
            M = frozenset(h.by_name[x] for x in spec["M"])
            assert M <= S and all(h.is_leaf(v) for v in S)
            scenarios.append(Scenario(spec["seed"], spec["bin"], S, M,
                                      h.mask_of(S), h.mask_of(M)))
    return Instance(family, int(number), hard, h, scenarios)


def list_instances():
    """All (family, number) pairs in the benchmarks directory, sorted."""
    out = []
    for fam in sorted(p.name for p in BENCHMARKS.iterdir() if p.is_dir()):
        for num in sorted(int(p.name) for p in (BENCHMARKS / fam).iterdir() if p.is_dir()):
            out.append((fam, num))
    return out


def load_scenario_index():
    """(family, number, seed, bin, |M*|) for every scenario, without unpickling constraints."""
    out = []
    for fam, num in list_instances():
        with open(BENCHMARKS / fam / str(num) / "oracles.json", encoding="utf-8") as f:
            for spec in json.load(f):
                out.append((fam, num, spec["seed"], spec["bin"], len(spec["M"])))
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

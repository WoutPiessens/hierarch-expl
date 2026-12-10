"""The per-scenario CSV of the full suite (suite.py), from its merged records and their traces.

One row per scenario (instance + oracle), with its family, instance, scenario, bin and |M*|
(m_size). Then, per method (flat = Flat, hier = Hierarch, hier50 = Hierarch with the 50% commit
rule):
- repaired:           1 if the run relaxed M* within the time limit, 0 if it timed out;
- runtime_s, par2_s:  the runtime, and the PAR2 time (twice the limit for a timeout);
- judgements:         the number of judgements (draws) of the simulated user;
- judged_k1, ...:     how many of them had k levels of missing context, with the root counted as
                      known context (k = min(k recorded, depth of the item));
- judged_groups_depth1, ..., judged_constraints: the same judgements per kind of item judged: the
                      groups at each depth (depth 1: the children of the root), and the primitive
                      constraints (the leaves, at depth 2 to 5 depending on the instance). Flat
                      judges primitive constraints only;
- cost_d2, cost_d4:   the user cost, the sum of δ^k over the judgements, at δ = 2 and 4;
- cost_d2_recorded, cost_d4_recorded: the same with k as recorded, where the root is no context
                      (an item without a known-acceptable ancestor has k = depth + 1);
- the steps: Flat: prune_steps, pruned_constraints, continue; Hierarch: explore, commit,
  prune_steps, pruned_groups, backtrack. One prune step may prune several constraints or groups.
A timed-out run counts with the values it had when it stopped.

Every run is checked first for all its metrics (the counts of every step type, judgements and
their levels, runtime, PAR2, trace), and the judgements in its trace must match its record (and
judge neither the root nor, for Flat, a group). Any run that fails a check is reported, and then
no CSV is written.

Usage, from the experiments folder, where the records and traces are:
    python suite_csv.py results/suite.jsonl analysis/suite-20261208.csv
"""
import collections
import csv
import gzip
import json
import os
import sys

sys.path.insert(0, os.getcwd())

from ihexp.instance import load_instance  # noqa: E402
from ihexp.record import STEP_TYPES  # noqa: E402
from ihexp.run import read_records  # noqa: E402

METHODS = {"flat-cost": "flat", "full-cost": "hier", "full-cost-u50": "hier50"}
FIELDS = ("config", "family", "instance", "scenario", "bin", "m_size", "status", "finished",
          "runtime", "par2", "counts", "judgements", "levels", "steps", "trace")


def problems_of(r):
    """What the record misses."""
    out = [f for f in FIELDS if r.get(f) is None]
    if sorted(r.get("counts") or ()) != sorted(STEP_TYPES):
        out.append("counts of every step type")
    if r.get("status") not in ("finished", "timeout") or r.get("finished") != (r.get("status") == "finished"):
        out.append("a valid status")
    if r.get("status") == "timeout" and r.get("par2") != 2 * r.get("time_limit", 600):
        out.append("the PAR2 of a timeout")
    if r.get("trace") and not os.path.exists(r["trace"]):
        out.append("the trace file")
    return out


def judged(r, h):
    """The run's judgements, from the draws in its trace: per k as recorded, and with the root
    counted as known context; and per item judged: the groups per depth, and the primitive
    constraints."""
    with gzip.open(r["trace"], "rt", encoding="utf-8") as f:
        events = json.load(f)["events"]
    recorded, root, groups, constraints = (collections.Counter(), collections.Counter(),
                                           collections.Counter(), 0)
    for e in events:
        if e[0] == "draw":                      # ["draw", item, label, k]
            v, k = e[1], e[3]
            recorded[k] += 1
            root[min(k, h.depth[v])] += 1
            if h.is_leaf(v):
                constraints += 1
            else:
                groups[h.depth[v]] += 1
    return recorded, root, groups, constraints


def main():
    src, dst = sys.argv[1], sys.argv[2]
    records = read_records(src)[0]
    problems, runs, hierarchies = [], {}, {}
    for key, r in sorted(records.items()):
        missing = problems_of(r)
        if missing:
            problems.append(f"{key} ({r.get('status')}): missing {', '.join(missing)}")
            continue
        inst = (r["family"], r["instance"])
        if inst not in hierarchies:
            hierarchies[inst] = load_instance(*inst).hierarchy
        recorded, root, groups, constraints = judged(r, hierarchies[inst])
        if {str(k): n for k, n in recorded.items()} != r["levels"] or sum(recorded.values()) != r["judgements"]:
            problems.append(f"{key} ({r['status']}): the trace's judgements differ from the record's")
            continue
        if 0 in groups or (METHODS[r["config"]] == "flat" and groups):
            problems.append(f"{key} ({r['status']}): judges the root, or Flat judges a group")
            continue
        scenario = (r["family"], r["instance"], r["scenario"])
        runs[(METHODS[r["config"]],) + scenario] = (r, recorded, root, groups, constraints)

    scenarios = sorted({k[1:] for k in runs})
    for s in scenarios:
        for m in METHODS.values():
            if (m,) + s not in runs:
                problems.append(f"{s}: no valid {m} run")
    print(len(records), "records;", len(scenarios), "scenarios")
    if problems:
        print(f"{len(problems)} problems, no CSV written:")
        for p in problems:
            print("  ", p)
        sys.exit(1)

    max_k = max(k for run in runs.values() for k in run[2])
    max_depth = max(d for run in runs.values() for d in run[3])
    cols = ["family", "instance", "scenario", "bin", "m_size"]
    for m in METHODS.values():
        cols += [f"{m}_repaired", f"{m}_runtime_s", f"{m}_par2_s", f"{m}_judgements"]
        cols += [f"{m}_judged_k{k}" for k in range(1, max_k + 1)]
        cols += [f"{m}_judged_groups_depth{d}" for d in range(1, max_depth + 1)] + [f"{m}_judged_constraints"]
        cols += [f"{m}_cost_d2", f"{m}_cost_d4", f"{m}_cost_d2_recorded", f"{m}_cost_d4_recorded"]
        cols += ([f"{m}_prune_steps", f"{m}_pruned_constraints", f"{m}_continue"] if m == "flat" else
                 [f"{m}_explore", f"{m}_commit", f"{m}_prune_steps", f"{m}_pruned_groups", f"{m}_backtrack"])

    def cost(levels, d):
        return sum(n * d ** k for k, n in levels.items())

    with open(dst, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for s in scenarios:
            first = runs[("flat",) + s][0]
            row = [*s, first["bin"], first["m_size"]]
            for m in METHODS.values():
                r, recorded, root, groups, constraints = runs[(m,) + s]
                c = r["counts"]
                prune_steps = sum(1 for step in r["steps"] if step["type"] == "prune")
                row += [int(r["finished"]), r["runtime"], r["par2"], r["judgements"]]
                row += [root[k] for k in range(1, max_k + 1)]
                row += [groups[d] for d in range(1, max_depth + 1)] + [constraints]
                row += [cost(root, 2), cost(root, 4), cost(recorded, 2), cost(recorded, 4)]
                row += ([prune_steps, c["prune"], c["continue"]] if m == "flat" else
                        [c["explore"], c["commit"], prune_steps, c["prune"], c["backtrack"]])
            w.writerow(row)
    print(f"0 problems; {len(scenarios)} rows written to {dst}")


if __name__ == "__main__":
    main()

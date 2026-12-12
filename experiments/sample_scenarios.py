"""The scenarios: the user accepts any of K = 5 repairs (MCSes of the instance), the targets, and
nothing else. The repairs of a scenario overlap because they all lie inside one small core.
Other MCSes inside the union of the targets (mixtures of targets) are not accepted: they
model the user's incomplete information, so the scenarios need no added noise.

For every slot (seed, bin) of an instance's scenarios.json (the slots stay; their targets are
sampled anew):
  1. Sample an MCS M of the instance whose size is in the bin: the complement of a maximal
     satisfiable set grown greedily in a uniformly random order (a constraint joins the set if
     it stays satisfiable with the hard constraints).
  2. Grow a core U around M, of at most CORE_SIZE[bin] soft constraints (10, 20, 30 for the
     bins 1-5, 6-10, 11-15). GROWTHS times, grow a maximal satisfiable set in the same way,
     starting from one random constraint c of M, then over the constraints outside M and then
     over the rest of M, each in a new random order. Its complement N is an MCS that keeps c:
     a neighbour of M in which c is swapped for constraints that conflict with it (if M = {c},
     the other side of c's conflicts). U is M plus every such N that still fits.
  3. M is an MCS inside U. MARCO lists the other MCSes inside U (those of the problem in which
     the soft constraints outside U are hard) until it has found K - 1 that are not below the
     bin. The targets are M and these, smallest first; the smallest is in the bin, which is
     the bin of the whole scenario. If U has fewer, start again from 1.
A slot that finds no core within SLOT_LIMIT seconds stays unfilled, and the output says so.
"core_unsat" records whether U is unsatisfiable with the hard constraints; this is not required.

Output, per instance: OUTDIR/<family>/<number>/scenarios.json, a list of {"seed", "bin",
"grown_from", "core", "targets", "core_unsat", "attempts", "seconds"}, with constraint names
("grown_from" is M); an unfilled slot has "core": null and "targets": [].

Usage (with OUTDIR = benchmarks, the scenarios are sampled anew in place; benchmarks/
scenarios-provenance.json and scenarios-sampling.log describe how they were sampled):
  python sample_scenarios.py OUTDIR WORKERS [family/number[:seed,seed...] ...]
"""
import json
import os
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ihexp  # noqa: E402,F401
import cpmpy as cp  # noqa: E402
from cpmpy.solvers.solver_interface import ExitStatus  # noqa: E402
from cpmpy.tools.explain import MARCO  # noqa: E402
from cpmpy.tools.explain.utils import make_assump_model  # noqa: E402
from ihexp.instance import list_instances, load_instance  # noqa: E402

BINS = {"<=5": (1, 5), "6-10": (6, 10), "11-15": (11, 15)}
CORE_SIZE = {"<=5": 10, "6-10": 20, "11-15": 30}
K = 5
GROWTHS = 10           # neighbours of M tried per core
SLOT_LIMIT = 900.0     # s of attempts per slot (an attempt that has started is finished)
LIST_LIMIT = 60.0      # s for MARCO to find K - 1 other MCSes not below the bin inside a core
EXACT_LIMIT = 1.0      # s; a rare slow Exact call goes to OR-Tools


class Sat:
    """sat(keep): are the hard constraints plus the soft constraints `keep` (indices) SAT?"""

    def __init__(self, soft, hard):
        self.model, self.soft, self.A = make_assump_model(soft, hard=list(hard))
        self.exact = cp.SolverLookup.get("exact", self.model)
        self.ortools = None

    def __call__(self, keep):
        a = [self.A[i] for i in keep]
        ok = self.exact.solve(assumptions=a, time_limit=EXACT_LIMIT)
        if not ok and self.exact.status().exitstatus != ExitStatus.UNSATISFIABLE:
            if self.ortools is None:
                self.ortools = cp.SolverLookup.get("ortools", self.model)
            ok = self.ortools.solve(assumptions=a)
            assert ok or self.ortools.status().exitstatus == ExitStatus.UNSATISFIABLE
        return ok

    def satisfied(self, idx):
        """The constraints among `idx` that the last solution satisfies."""
        return {j for j in idx if self.A[j].value() or self.soft[j].value()}


def grow(sat, keep, order, enough, max_skipped):
    """Add the constraints of `order` one by one to the satisfiable set `keep`, skipping those
    that would make it unsatisfiable, until `enough` have joined. Returns the grown set, or None
    after more than `max_skipped` skips. A constraint that the last solution satisfies joins
    without a call; the result is the same as asking the solver every time."""
    keep = list(keep)
    assert sat(keep)
    free = sat.satisfied(order)
    joined = skipped = 0
    for k, i in enumerate(order):
        if joined == enough:
            break
        if i in free or sat(keep + [i]):
            if i not in free:
                free = sat.satisfied(order[k + 1:])
            keep.append(i)
            joined += 1
        else:
            skipped += 1
            if skipped > max_skipped:
                return None
    return keep


def random_mcs(sat, n, rng):
    """Step 1: the complement of a maximal satisfiable set grown in a uniformly random order."""
    order = list(range(n))
    rng.shuffle(order)
    return frozenset(range(n)) - set(grow(sat, [], order, n, n))


def core_around(sat, n, M, size, rng):
    """Step 2: M plus the neighbours N of GROWTHS growths that fit in `size` constraints."""
    U = set(M)
    for _ in range(GROWTHS):
        c = rng.choice(sorted(M))
        outer, rest = [i for i in range(n) if i not in M], [i for i in sorted(M) if i != c]
        rng.shuffle(outer)
        rng.shuffle(rest)
        N = frozenset(range(n)) - set(grow(sat, [], [c] + outer + rest, n, n))
        if len(U | N) <= size:
            U |= N
    return frozenset(U)


def mcses_inside(soft, hard, U, lo, M):
    """Step 3: the first K - 1 MCSes of the instance inside U other than M with at least lo
    constraints, as MARCO finds them; None if U has fewer, or if MARCO needs more than
    LIST_LIMIT."""
    inside = sorted(U)
    marco = MARCO([soft[i] for i in inside],
                  list(hard) + [c for i, c in enumerate(soft) if i not in U],
                  solver="exact", map_solver="exact", return_mus=False, do_solution_hint=False)
    index = {id(soft[i]): i for i in inside}
    found = []
    deadline = time.perf_counter() + LIST_LIMIT
    while len(found) < K - 1:
        try:
            e = marco.next(time_limit=max(0.01, deadline - time.perf_counter()))
        except TimeoutError:
            return None
        if e is None:
            return None
        T = frozenset(index[id(c)] for c in e[1])
        if len(T) >= lo and T != M:
            found.append(T)
    return found


def sample_instance(fam, num, seeds=None):
    t0 = time.perf_counter()
    inst = load_instance(fam, num)
    h = inst.hierarchy
    leaves = h.sorted(h.leaves)
    names = [h.name[v] for v in leaves]
    soft = [h.node[v].get_grouped_constraint() for v in leaves]
    sat = Sat(soft, inst.hard)
    n = len(soft)
    out = []
    for sc in sorted(inst.scenarios, key=lambda s: s.seed):
        if seeds is not None and sc.seed not in seeds:
            continue
        t1 = time.perf_counter()
        rng = random.Random(f"latent-mcs/{fam}/{num}/{sc.seed}")     # as when first sampled
        lo, hi = BINS[sc.bin]
        size = CORE_SIZE[sc.bin]
        slot = {"seed": sc.seed, "bin": sc.bin, "grown_from": None, "core": None, "targets": []}
        other_bin = too_few = attempt = 0
        while time.perf_counter() - t1 < SLOT_LIMIT:
            attempt += 1
            M = random_mcs(sat, n, rng)
            if not lo <= len(M) <= hi:
                other_bin += 1
                continue
            U = core_around(sat, n, M, size, rng)
            others = mcses_inside(soft, inst.hard, U, lo, M)
            if others is None:
                too_few += 1
                continue
            named = sorted((sorted(names[i] for i in T) for T in [M] + others),
                           key=lambda t: (len(t), t))
            slot.update(grown_from=sorted(names[i] for i in M), core=sorted(names[i] for i in U),
                        targets=named, core_unsat=not sat(sorted(U)))
            break
        slot["attempts"] = attempt
        slot["seconds"] = round(time.perf_counter() - t1, 1)
        out.append(slot)
        why = f"{other_bin} MCSes outside the bin, {too_few} cores had too few"
        if slot["core"] is None:
            line = f"UNFILLED after {attempt} attempts ({why}), {slot['seconds']:.0f} s"
        else:
            T = [set(t) for t in slot["targets"]]
            shared = sum(1 for c in set().union(*T) if sum(c in t for t in T) > 1)
            line = (f"attempt {attempt} ({why}), |M| {len(slot['grown_from'])}, core"
                    f" {len(slot['core'])}, unsat {slot['core_unsat']}, target sizes"
                    f" {[len(t) for t in T]}, |S| {len(set().union(*T))}, constraints in 2+"
                    f" targets {shared}, {slot['seconds']:.1f} s")
        print(f"{fam}/{num} seed {sc.seed:>2} {sc.bin:>5}: {line}", flush=True)
    print(f"{fam}/{num} done: {n} constraints, {time.perf_counter() - t0:.0f} s", flush=True)
    return fam, num, out


def main():
    out_dir, workers, only = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3:]
    wanted = {}
    for x in only:
        key, _, seeds = x.partition(":")
        wanted[key] = {int(s) for s in seeds.split(",")} if seeds else None
    jobs = [(f, n) for f, n in list_instances() if not wanted or f"{f}/{n}" in wanted]
    filled, total = {b: 0 for b in BINS}, {b: 0 for b in BINS}
    with ProcessPoolExecutor(workers) as ex:
        futs = [ex.submit(sample_instance, f, n, wanted.get(f"{f}/{n}")) for f, n in jobs]
        for fut in as_completed(futs):
            fam, num, out = fut.result()
            d = out_dir / fam / str(num)
            d.mkdir(parents=True, exist_ok=True)
            with open(d / "scenarios.json", "w", encoding="utf-8") as f:
                json.dump(out, f, indent=1)
            for o in out:
                filled[o["bin"]] += o["core"] is not None
                total[o["bin"]] += 1
    print("ALL DONE: " + ", ".join(f"bin {b}: {filled[b]} of {total[b]} slots filled"
                                    for b in BINS), flush=True)


if __name__ == "__main__":
    main()

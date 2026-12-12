"""The report of the sweep (`python -m ihexp.run sweep`): Flat-Naive, Flat-Prune, Hierarch-Greedy
and Hierarch-Cautious on the 270 scenarios, in which the simulated user accepts any of five
target repairs and nothing else (`ihexp/user.py`).

Usage, from the experiments folder, where the records and traces are:
    python analysis/report.py [results/sweep.jsonl]

It reads every record, its trace (results/sweep_traces/), the hierarchy of its instance and the
targets of its scenario, checks them against each other, and prints:

 1. Runs: per strategy, the runs that finished or timed out, PAR2, judgements (also split into
    primitive-level and group-level ones, as in 2), steps, and the mean number of steps of each
    type; per bin and per family; the finished runs alone.
 2. Judgements, explores and prunes: judgements split into primitive-level ones (the judged item
    is a primitive constraint, a leaf of the hierarchy) and group-level ones; explore steps;
    prune steps, the pruned items split in the same way, and the constraints those items hold.
 3. Targets: whether a finished run reached a smallest target, and how often two strategies
    reached the same target. (The targets are sorted by size, then by name, so a target's index
    says little by itself.)
 4. Paired comparisons of judgements and steps, on the scenarios that both strategies finished.
 5. Mixtures: MCSes inside the union of the targets that are not a target.
    - The flat strategies: every MCS they showed, classified as a target, a mixture or other.
      Flat-Prune never prunes a mixture (all its constraints are in targets, so acceptable), so
      every mixture it found is still listed when it accepts: checked against the record's last
      screen.
    - The hierarchical strategies: every trace is replayed with the state functions of
      `cpmpy/tools/explain/hierarchical.py` (explore, commit, prune; a backtrack restores the
      state before the last commit), and the numbers of relaxed, background and open
      constraints after every step are checked against the record. After every commit, the
      alive targets are computed as the user computes them (`user.alive_targets`). A *dead
      end* is a commit after which no target is alive. It is *mixed* if the relaxed constraints
      then lie in no single target that was alive before the commit, and a *cut* if they do,
      but every such target has a constraint in the background. A *mixed full repair* is a dead
      end that leaves nothing open. The *surviving path* of a finished run is the commits that
      were never undone.
 6. The timeouts of the hierarchical strategies: their steps, and where the time went. The run
    clock excludes the user's time, so the time limit minus the summed waits before the steps is
    the time spent after the last step.
 7. Flat-Naive: the MCSes shown, per bin.

Means are over all runs, with a timeout's counts up to the time limit, unless said otherwise.
`tables.py` writes the paper's tables from the same data.
"""
import gzip
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ihexp  # noqa: E402,F401  (before cpmpy: the CPMpy of this repository)
from cpmpy.tools.explain.hierarchical import commit, explore, initial_state, prune  # noqa: E402

from ihexp.instance import load_instance  # noqa: E402
from ihexp.run import STRATEGIES  # noqa: E402
from ihexp.user import alive_targets  # noqa: E402

METHODS = list(STRATEGIES)
SHORT = {"flat-naive": "Flat-Naive", "flat-prune": "Flat-Prune",
         "hierarch-greedy": "Hierarch-Greedy", "hierarch-cautious": "Hierarch-Cautious"}
FLATS = ("flat-naive", "flat-prune")
HIERS = ("hierarch-greedy", "hierarch-cautious")
BINS = ("<=5", "6-10", "11-15")
FAMILIES = ("nurse", "thesis", "workforce")
TYPES = ("commit", "backtrack", "explore", "prune", "continue")


def bits(x):
    return bin(x).count("1")


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


def median(xs):
    xs = list(xs)
    return statistics.median(xs) if xs else float("nan")


# -- per run -------------------------------------------------------------------------------

def judgements_explores_prunes(h, events):
    """Judgements by level, explore steps, and prune steps with their items by level."""
    c = dict.fromkeys(("judg_prim", "judg_group", "explores", "prune_steps", "pruned_prim",
                       "pruned_group", "pruned_constraints"), 0)
    for e in events:
        if e[0] == "judge":
            c["judg_prim" if h.is_leaf(e[1]) else "judg_group"] += 1
        elif e[0] == "step" and e[1] == "explore":
            c["explores"] += 1
        elif e[0] == "step" and e[1] == "prune":
            c["prune_steps"] += 1
            for v in e[2]:
                c["pruned_prim" if h.is_leaf(v) else "pruned_group"] += 1
                c["pruned_constraints"] += bits(h.mask[v])
    return c


def classify_shows(h, scen, events):
    """Every MCS shown (the flat strategies): a target, a mixture or other."""
    targets, union = set(scen.target_masks), scen.S_mask
    c = Counter()
    for e in events:
        if e[0] == "show":
            m = h.mask_of(e[2])
            c["target" if m in targets else "mixture" if not m & ~union else "other"] += 1
    return c


def replay(h, scen, events, steps):
    """Replay a hierarchical run's steps; check the counts after every step against the
    record; return the final state and one dict per commit."""
    masks = scen.target_masks

    def alive(st):
        return alive_targets(masks, h.mask_of(st.relaxed), h.mask_of(st.background))

    st, stack, commits = initial_state(h), [], []
    traced = [e for e in events if e[0] == "step"]
    assert len(traced) == len(steps), "trace and record differ in their number of steps"
    for e, rec in zip(traced, steps):
        kind, arg = e[1], e[2]
        assert kind == rec["type"]
        if kind == "explore":
            st = explore(h, st, arg[0])
        elif kind == "commit":
            before = alive(st)
            new = commit(h, st, frozenset(arg))
            after = alive(new)
            relaxed = h.mask_of(new.relaxed)
            fitting = [i for i, t in enumerate(masks) if before >> i & 1 and not relaxed & ~t]
            commits.append({"before": bits(before), "after": bits(after),
                            "full": not new.open,
                            "leaves": sum(h.is_leaf(v) for v in arg),
                            "why": None if after else ("cut" if fitting else "mixed"),
                            "undone": False})
            stack.append((st, len(commits) - 1))
            st = new
        elif kind == "prune":
            st = prune(st, frozenset(arg))
        else:
            assert kind == "backtrack", kind
            st, i = stack.pop()
            commits[i]["undone"] = True
        got = (bits(h.mask_of(st.relaxed)), bits(h.mask_of(st.background)),
               bits(h.mask_of(st.open)))
        assert got == (rec["relaxed"], rec["background"], rec["open"]), (kind, got, rec)
    return st, commits


def summarise(r, h, scen, events):
    steps = r["steps"]
    waits = [s["wait"] for s in steps]
    s = {k: r[k] for k in ("key", "config", "family", "instance", "scenario", "bin", "status",
                           "finished", "par2", "runtime", "judgements", "target",
                           "target_sizes", "time_limit")}
    s.update(scen_key=(r["family"], r["instance"], r["scenario"]), steps=len(steps),
             types=Counter(x["type"] for x in steps), wait_sum=sum(waits),
             wait_max=max(waits, default=0.0))
    s.update(judgements_explores_prunes(h, events))
    assert s["judg_prim"] + s["judg_group"] == r["judgements"], r["key"]
    assert s["explores"] == r["counts"]["explore"], r["key"]
    assert s["pruned_prim"] + s["pruned_group"] == r["counts"]["prune"], r["key"]
    assert all(s["types"][t] == r["counts"][t] for t in TYPES if t != "prune"), r["key"]
    if r["finished"]:
        assert r["target"] is not None and r["relaxed"] is not None, r["key"]
    if r["config"] in FLATS:
        s["shown"] = classify_shows(h, scen, events)
        # Flat-Prune prunes only constraints that are in no target, so all five stay alive.
        assert not any(e[0] == "step" and e[1] == "prune" and h.mask_of(e[2]) & scen.S_mask
                       for e in events), r["key"]
        if r["config"] == "flat-prune" and r["finished"]:
            assert s["shown"]["mixture"] == len(steps[-1]["screen"]) - 1, r["key"]
    else:
        st, s["commits"] = replay(h, scen, events, steps)
        if r["finished"]:
            assert sorted(h.names(st.relaxed)) == sorted(r["relaxed"]), r["key"]
            assert frozenset(st.relaxed) == scen.targets[r["target"]], r["key"]
    return s


def load(path):
    """The per-run summaries of a sweep, by strategy, after checking every record against its
    trace, its instance and its scenario."""
    runs, insts = defaultdict(list), {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            key = (r["family"], r["instance"])
            if key not in insts:
                insts[key] = load_instance(*key)
            inst = insts[key]
            with gzip.open(r["trace"], "rt", encoding="utf-8") as t:
                events = json.load(t)["events"]
            runs[r["config"]].append(summarise(r, inst.hierarchy, inst.scenario(r["scenario"]),
                                               events))
    for m in METHODS:
        assert len(runs[m]) == 270, (m, len(runs[m]))
    return runs


# -- the report -----------------------------------------------------------------------------

def section(title):
    print(f"\n{'=' * 4} {title} {'=' * max(4, 92 - len(title))}")


def runs_table(runs, select, title):
    print(f"\n{title}")
    print(f"{'strategy':17} {'n':>4} {'fin':>4} {'t/o':>4} {'PAR2 s':>7} {'judg':>6} {'(med)':>6}"
          f" {'prim':>6} {'group':>6} {'steps':>7} {'(med)':>6} {'(max)':>6} "
          + " ".join(f"{t:>9}" for t in TYPES))
    for m in METHODS:
        rs = [s for s in runs[m] if select(s)]
        print(f"{SHORT[m]:17} {len(rs):4} {sum(s['finished'] for s in rs):4} "
              f"{sum(not s['finished'] for s in rs):4} {mean(s['par2'] for s in rs):7.1f} "
              f"{mean(s['judgements'] for s in rs):6.1f} {median(s['judgements'] for s in rs):6.1f} "
              f"{mean(s['judg_prim'] for s in rs):6.1f} {mean(s['judg_group'] for s in rs):6.1f} "
              f"{mean(s['steps'] for s in rs):7.1f} {median(s['steps'] for s in rs):6.0f} "
              f"{max(s['steps'] for s in rs):6} "
              + " ".join(f"{mean(s['types'][t] for s in rs):9.2f}" for t in TYPES))


def report_runs(runs):
    section("1. Runs (judg: mean and median judgements; prim, group: mean primitive-level and "
            "group-level judgements; step-type columns: mean steps per run, where a prune step "
            "may prune several items)")
    runs_table(runs, lambda s: True, "All 270 scenarios")
    for b in BINS:
        runs_table(runs, lambda s, b=b: s["bin"] == b, f"Bin {b}")
    for f in FAMILIES:
        runs_table(runs, lambda s, f=f: s["family"] == f, f"Family {f}")
    print("\nFinished runs only:")
    for m in METHODS:
        rs = [s for s in runs[m] if s["finished"]]
        print(f"{SHORT[m]:17} n={len(rs):3}  runtime mean {mean(s['runtime'] for s in rs):6.1f} s, "
              f"median {median(s['runtime'] for s in rs):5.2f} s;  judgements mean "
              f"{mean(s['judgements'] for s in rs):6.1f} (primitive "
              f"{mean(s['judg_prim'] for s in rs):.1f}, group {mean(s['judg_group'] for s in rs):.1f});"
              f"  steps mean {mean(s['steps'] for s in rs):7.1f}")


def report_judgements(runs):
    section("2. Judgements (primitive / group level), explores and prunes: means per run")
    cols = ("judgements", "judg_prim", "judg_group", "explores", "prune_steps", "pruned_prim",
            "pruned_group", "pruned_constraints")
    heads = ("judg", "prim", "group", "group%", "explore", "prune st", "pr prim", "pr group",
             "pr constr")
    for title, select in ([("All 270 scenarios", lambda s: True)]
                          + [(f"Bin {b}", lambda s, b=b: s["bin"] == b) for b in BINS]
                          + [(f"Family {f}", lambda s, f=f: s["family"] == f) for f in FAMILIES]):
        print(f"\n{title}")
        print(f"{'strategy':17} " + " ".join(f"{h:>9}" for h in heads))
        for m in METHODS[1:]:
            rs = [s for s in runs[m] if select(s)]
            mu = {c: mean(s[c] for s in rs) for c in cols}
            share = 100 * sum(s["judg_group"] for s in rs) / max(1, sum(s["judgements"] for s in rs))
            print(f"{SHORT[m]:17} {mu['judgements']:9.1f} {mu['judg_prim']:9.1f} "
                  f"{mu['judg_group']:9.1f} {share:8.0f}% {mu['explores']:9.1f} "
                  f"{mu['prune_steps']:9.1f} {mu['pruned_prim']:9.1f} {mu['pruned_group']:9.1f} "
                  f"{mu['pruned_constraints']:9.1f}")
    print("\nMedians, all runs:")
    for m in METHODS[1:]:
        print(f"{SHORT[m]:17} " + "  ".join(f"{c} {median(s[c] for s in runs[m]):.0f}" for c in cols))
    print("(Flat-Naive makes no judgements, explores or prunes.)")


def report_targets(runs):
    section("3. Targets reached (finished runs)")
    for m in METHODS:
        rs = [s for s in runs[m] if s["finished"]]
        reached = [s["target_sizes"][s["target"]] - min(s["target_sizes"]) for s in rs]
        print(f"{SHORT[m]:17} a smallest target: {sum(x == 0 for x in reached)}/{len(rs)};  "
              f"mean size above the smallest target: {mean(reached):.2f}")
    by = {m: {s["scen_key"]: s for s in runs[m]} for m in METHODS}
    for a, b in (("hierarch-greedy", "hierarch-cautious"), ("flat-prune", "hierarch-greedy"),
                 ("flat-prune", "hierarch-cautious"), ("flat-naive", "flat-prune")):
        both = [k for k in by[a] if by[a][k]["finished"] and by[b][k]["finished"]]
        same = sum(by[a][k]["target"] == by[b][k]["target"] for k in both)
        print(f"same target, {SHORT[a]} and {SHORT[b]}: {same}/{len(both)}")


def report_paired(runs):
    section("4. Paired comparisons (scenarios that both strategies finished)")
    by = {m: {s["scen_key"]: s for s in runs[m]} for m in METHODS}
    for a, b in (("hierarch-cautious", "hierarch-greedy"), ("hierarch-greedy", "flat-prune"),
                 ("hierarch-cautious", "flat-prune")):
        both = [k for k in by[a] if by[a][k]["finished"] and by[b][k]["finished"]]
        for what in ("judgements", "steps"):
            xa = [by[a][k][what] for k in both]
            xb = [by[b][k][what] for k in both]
            print(f"{SHORT[a]} vs {SHORT[b]}, {what} (n={len(both)}): fewer "
                  f"{sum(x < y for x, y in zip(xa, xb))}, equal {sum(x == y for x, y in zip(xa, xb))}, "
                  f"more {sum(x > y for x, y in zip(xa, xb))};  means {mean(xa):.1f} vs {mean(xb):.1f}, "
                  f"medians {median(xa):.1f} vs {median(xb):.1f}")


def report_mixtures(runs):
    section("5. Mixtures")
    print("The flat strategies: the MCSes shown")
    for m in FLATS:
        rs = runs[m]
        total = sum((s["shown"] for s in rs), Counter())
        mix = [s["shown"]["mixture"] for s in rs]
        print(f"{SHORT[m]:17} shown: targets {total['target']}, mixtures {total['mixture']}, "
              f"other {total['other']};  runs with a mixture {sum(x > 0 for x in mix)}/{len(rs)}; "
              f"mixtures per run: mean {mean(mix):.1f}, median {median(mix):.0f}, max {max(mix)};  "
              "mean per bin: " + ", ".join(
                  f"{b} {mean(s['shown']['mixture'] for s in rs if s['bin'] == b):.1f}" for b in BINS))
    print("(Flat-Prune: every mixture found is still listed when it accepts: checked for every run.)")
    print("Flat-Prune accepts with all five targets alive: it relaxes nothing before, and prunes "
          "only constraints that are in no target.")

    for m in HIERS:
        rs = runs[m]
        cs = [c for s in rs for c in s["commits"]]
        dead = [c for c in cs if not c["after"]]
        why = Counter(c["why"] for c in dead)
        full = [c for c in dead if c["full"]]
        print(f"\n{SHORT[m]}: every step of all {len(rs)} runs replayed and matched the record")
        print(f"  commits {len(cs)}; dead ends {len(dead)} (mixed {why['mixed']}, cut {why['cut']}); "
              f"backtracks {sum(s['types']['backtrack'] for s in rs)}, "
              f"commits undone {sum(c['undone'] for c in cs)}")
        print(f"  mixed full repairs {len(full)}, in {sum(any(c['full'] and not c['after'] for c in s['commits']) for s in rs)} runs; "
              f"runs with a mixed commit {sum(any(c['why'] == 'mixed' for c in s['commits']) for s in rs)}; "
              f"runs with a dead end {sum(any(not c['after'] for c in s['commits']) for s in rs)}")
        bt = [s["types"]["backtrack"] for s in rs]
        print(f"  backtracks per run: median {median(bt):.0f}, mean {mean(bt):.1f}; runs with more "
              f"than 10: {sum(x > 10 for x in bt)}, more than 100: {sum(x > 100 for x in bt)}")
        print("  dead ends per bin: " + ", ".join(
            f"{b} {sum(1 for s in rs if s['bin'] == b for c in s['commits'] if not c['after'])}"
            for b in BINS))
        last = [s["commits"][-1] for s in rs if s["finished"]]
        print("  targets alive just before the commit that completed the repair (finished runs): "
              f"{dict(sorted(Counter(c['before'] for c in last).items()))}")
        print("  targets alive just before a mixed full repair: "
              f"{dict(sorted(Counter(c['before'] for c in full).items()))}")
        first = [s["commits"][0] for s in rs if s["commits"]]
        print(f"  the first commit of a run ({len(first)} runs): targets alive after it "
              f"{dict(sorted(Counter(c['after'] for c in first).items()))}")
        paths = [[c for c in s["commits"] if not c["undone"]] for s in rs if s["finished"]]
        print(f"  surviving path, commits per finished run: "
              f"{dict(sorted(Counter(len(p) for p in paths).items()))}")
        for i in range(6):
            xs = [p[i]["after"] for p in paths if len(p) > i]
            print(f"    after its commit {i + 1}: {len(xs)} runs, targets alive "
                  f"{dict(sorted(Counter(xs).items()))}")
        alive = [c for c in cs if c["after"]]
        print(f"  primitive constraints relaxed per commit: dead ends {mean(c['leaves'] for c in dead):.1f}, "
              f"others {mean(c['leaves'] for c in alive):.1f}")


def report_timeouts(runs):
    section("6. Timeouts of the hierarchical strategies")
    by = {m: {s["scen_key"]: s for s in runs[m]} for m in METHODS}
    for m in HIERS:
        for s in sorted((s for s in runs[m] if not s["finished"]), key=lambda s: s["scen_key"]):
            k = s["scen_key"]
            others = ", ".join(f"{SHORT[o]} {by[o][k]['status']}" for o in METHODS if o != m)
            print(f"{SHORT[m]:17} {k[0]}/{k[1]}/{k[2]} ({s['bin']}): {s['steps']} steps "
                  f"({s['types']['commit']} commits, {s['types']['backtrack']} backtracks, "
                  f"{s['types']['explore']} explores), {s['judgements']} judgements; "
                  f"{s['wait_sum']:.0f} s before steps (longest {s['wait_max']:.0f} s), "
                  f"{s['time_limit'] - s['wait_sum']:.0f} s after the last step | {others}")


def report_naive(runs):
    section("7. Flat-Naive: MCSes shown")
    for b in BINS:
        rs = [s for s in runs["flat-naive"] if s["bin"] == b]
        fin = [s["steps"] for s in rs if s["finished"]]
        out = [s["steps"] for s in rs if not s["finished"]]
        print(f"bin {b:6} finished {len(fin)}/{len(rs)}: MCSes shown, finished runs mean "
              f"{mean(fin):.0f} (max {max(fin, default=0)}); timeouts mean {mean(out):.0f} "
              f"before the limit")


def main(path="results/sweep.jsonl"):
    runs = load(path)
    print(f"{sum(len(v) for v in runs.values())} runs read from {path}; every record matched its "
          "trace, hierarchy and scenario")
    report_runs(runs)
    report_judgements(runs)
    report_targets(runs)
    report_paired(runs)
    report_mixtures(runs)
    report_timeouts(runs)
    report_naive(runs)


if __name__ == "__main__":
    main(*sys.argv[1:])

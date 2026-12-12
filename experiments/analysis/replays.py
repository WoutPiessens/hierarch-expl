"""The replays (`python -m ihexp.run replays`): IH-Marco and H-Marco replaying the paths of the
sweep's finished Hierarch-Greedy runs, completing every round before each step.

Usage, from the experiments folder, where the records are:
    python analysis/replays.py [results/replays.jsonl] [results/sweep.jsonl] [analysis/replays.csv]

Every record is checked first: its status and PAR2, its steps and the counts of every step type,
that both algorithms replayed the path, and that a replay that finished took as many steps as
the path has. Any problem is reported, and then nothing is written. (That the replays took the
very steps of their sources, with the same screens for both algorithms, is checked by
`python -m ihexp.run check-replays`, which needs the traces.)

Then it writes the per-path CSV, one row per path: its scenario (family, instance, scenario,
bin), the runtime of its source run (source_runtime_s: the Hierarch-Greedy run, with partial
screens) and its number of steps (steps); then, per algorithm (ih = IH-Marco, h = H-Marco):
- repaired:          1 if the replay took every step of the path within the time limit, 0 if it
                     timed out;
- runtime_s, par2_s: the runtime, and the PAR2 time (twice the limit for a timeout);
- steps:             the steps it took (all of the path's, if repaired);
- wait_median_s, wait_max_s: the median and the longest computation time before a step, over
                     the steps it took: how long a user waits for a complete screen.

And it prints: per algorithm, the replays that finished or timed out, the mean PAR2 and the
median runtime, overall, per bin and per family; the paths that both algorithms, one of them or
neither finished; on the paths both finished, H-Marco's runtime over IH-Marco's (geometric mean
and median, overall and per bin) and their total runtimes; and the waits before the steps both
took, per pair of the step before and the step itself (the first step comes after "start").
`plots.py` draws the scatter of the runtimes from the CSV.
"""
import csv
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ihexp.record import STEP_TYPES  # noqa: E402
from ihexp.run import PAR, REPLAYS, read_records  # noqa: E402

NAMES = ("ih", "h")             # REPLAYS: ih-marco -> ih, h-marco -> h
BINS = ("<=5", "6-10", "11-15")
FAMILIES = ("nurse", "thesis", "workforce")


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs)


def geomean(xs):
    return math.exp(mean(math.log(x) for x in xs))


def problems_of(r):
    """What the record misses."""
    out = []
    if r.get("status") not in ("finished", "timeout") or r.get("finished") != (r.get("status") == "finished"):
        out.append("a valid status")
    if r.get("runtime") is None or r.get("par2") != (r["runtime"] if r.get("finished") else PAR * r["time_limit"]):
        out.append("its runtime and PAR2")
    if sorted(r.get("counts") or ()) != sorted(STEP_TYPES) or r.get("steps") is None:
        out.append("its steps and the counts of every step type")
    return out


def read_paths(replays_file, sweep_file):
    """The replays by path (the source trace), as {"ih": record, "h": record}, and the source
    records by trace; exits if a record has a problem."""
    sources = {r["trace"]: r for r in read_records(sweep_file)[0].values()}
    records = read_records(replays_file)[0]
    problems, paths = [], {}
    for key, r in sorted(records.items()):
        missing = problems_of(r)
        source = sources.get(r.get("source"))
        if source is None or not source["finished"]:
            missing.append("a finished source run")
        elif len(r["steps"]) > len(source["steps"]) or r["finished"] != (len(r["steps"]) == len(source["steps"])):
            missing.append("the steps of its source")
        if missing:
            problems.append(f"{key} ({r.get('status')}): missing {', '.join(missing)}")
            continue
        paths.setdefault(r["source"], {})[REPLAYS[r["config"]]] = r
    for source, rs in sorted(paths.items()):
        if sorted(rs) != sorted(NAMES):
            problems.append(f"{source}: replayed by {sorted(rs)} only")
    print(len(records), "records;", len(paths), "paths")
    if problems:
        print(f"{len(problems)} problems, nothing written:")
        for p in problems:
            print("  ", p)
        sys.exit(1)
    return paths, sources


def write_csv(paths, sources, dst):
    cols = ["family", "instance", "scenario", "bin", "source_runtime_s", "steps"]
    for a in NAMES:
        cols += [f"{a}_repaired", f"{a}_runtime_s", f"{a}_par2_s", f"{a}_steps",
                 f"{a}_wait_median_s", f"{a}_wait_max_s"]
    rows = []
    for source, rs in paths.items():
        s = sources[source]
        row = [s["family"], s["instance"], s["scenario"], s["bin"], s["runtime"], len(s["steps"])]
        for a in NAMES:
            r = rs[a]
            waits = [step["wait"] for step in r["steps"]]
            row += [int(r["finished"]), r["runtime"], r["par2"], len(waits),
                    round(statistics.median(waits), 4) if waits else "", max(waits, default="")]
        rows.append(row)
    rows.sort(key=lambda row: row[:3])
    with open(dst, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(rows)
    print(f"0 problems; {len(rows)} rows written to {dst}")


def report(paths):
    ps = list(paths.values())

    def row(name, group):
        out = [f"{name:9} n={len(group):3}"]
        for a in NAMES:
            rs = [p[a] for p in group]
            out.append(f"{a.upper():>2}: finished {sum(r['finished'] for r in rs):3}, timeouts "
                       f"{sum(not r['finished'] for r in rs):2}, PAR2 {mean(r['par2'] for r in rs):6.1f} s, "
                       f"median runtime {statistics.median(r['runtime'] for r in rs):6.2f} s")
        print("  |  ".join(out))

    print("\nPer algorithm:")
    row("all", ps)
    for b in BINS:
        row(b, [p for p in ps if p["ih"]["bin"] == b])
    for f in FAMILIES:
        row(f, [p for p in ps if p["ih"]["family"] == f])
    both = [p for p in ps if p["ih"]["finished"] and p["h"]["finished"]]
    only = {a: sum(p[a]["finished"] and not p[b]["finished"] for p in ps)
            for a, b in (("ih", "h"), ("h", "ih"))}
    neither = sum(not p["ih"]["finished"] and not p["h"]["finished"] for p in ps)
    print(f"\nPaths finished by both {len(both)}, only by IH-Marco {only['ih']}, only by H-Marco "
          f"{only['h']}, by neither {neither}")
    ratio = [p["h"]["runtime"] / p["ih"]["runtime"] for p in both]
    print(f"On the paths both finished, H-Marco's runtime over IH-Marco's: geometric mean "
          f"{geomean(ratio):.2f}, median {statistics.median(ratio):.2f}, IH-Marco faster on "
          f"{sum(x > 1 for x in ratio)}/{len(ratio)}; total runtime IH-Marco "
          f"{sum(p['ih']['runtime'] for p in both):.0f} s, H-Marco {sum(p['h']['runtime'] for p in both):.0f} s")
    for b in BINS:
        rb = [p["h"]["runtime"] / p["ih"]["runtime"] for p in both if p["ih"]["bin"] == b]
        print(f"  bin {b:6} n={len(rb):3}: geometric mean {geomean(rb):.2f}, median "
              f"{statistics.median(rb):.2f}, IH-Marco faster on {sum(x > 1 for x in rb)}")

    print("\nWaits before the steps both took, per step before -> step (IH-Marco vs H-Marco):")
    by = defaultdict(list)
    for p in ps:
        a, b = p["ih"]["steps"], p["h"]["steps"]
        before = "start"
        for i in range(min(len(a), len(b))):
            by[f"{before} -> {a[i]['type']}"].append((a[i]["wait"], b[i]["wait"]))
            before = a[i]["type"]
    for k, w in sorted(by.items(), key=lambda x: -len(x[1])):
        print(f"  {k:22} n={len(w):6}: IH shorter {sum(i < h for i, h in w):6}, H shorter "
              f"{sum(h < i for i, h in w):6}; median IH {statistics.median(i for i, _ in w):.4f} s, "
              f"H {statistics.median(h for _, h in w):.4f} s; total IH {sum(i for i, _ in w):8.1f} s, "
              f"H {sum(h for _, h in w):8.1f} s")


def main(replays_file="results/replays.jsonl", sweep_file="results/sweep.jsonl",
         dst="analysis/replays.csv"):
    paths, sources = read_paths(replays_file, sweep_file)
    write_csv(paths, sources, dst)
    report(paths)


if __name__ == "__main__":
    main(*sys.argv[1:])

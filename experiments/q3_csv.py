"""The per-path CSV of the Q3 sweep (run.py q3): IH-Marco and H-Marco replaying the paths of
the suite's hierarchical runs that finished, completing every round before each step. Also the
same CSV for Q3 on the latent-MCS scenarios (run.py q3 --config latent-hierarchical), the paths
of the finished latent-hierarchical runs; their m_size is empty.

One row per path, with its scenario (family, instance, scenario, bin, m_size), the runtime of
its source run (source_runtime_s: the run that made the path, with partial screens) and its
number of steps (steps). Then, per algorithm (ih = IH-Marco, h = H-Marco):
- repaired:          1 if the replay took every step of the path within the time limit, 0 if it
                     timed out;
- runtime_s, par2_s: the runtime, and the PAR2 time (twice the limit for a timeout);
- steps:             the steps it took (all of the path's, if repaired);
- wait_median_s, wait_max_s: the median and the longest computation time before a step, over
                     the steps it took: how long a user waits for a complete screen.

Every record is checked first: its status and PAR2, its steps and the counts of every step type, that
both algorithms replayed the path, and that a repaired replay took as many steps as the path
has. Any problem is reported, and then no CSV is written. That the replays took the very steps
of their sources, with the same screens for both algorithms, is checked by `run.py check-q3`
(which needs the source traces).

Usage, from the experiments folder, where the records are:
    python q3_csv.py results/q3.jsonl results/suite.jsonl analysis/q3-20261208.csv
    python q3_csv.py results/latent-q3.jsonl results/latent.jsonl analysis/latent-q3-20261211.csv
"""
import csv
import os
import statistics
import sys

sys.path.insert(0, os.getcwd())

from ihexp.record import STEP_TYPES  # noqa: E402
from ihexp.run import read_records  # noqa: E402

ALGORITHMS = {"q3-ih": "ih", "q3-h": "h", "latent-q3-ih": "ih", "latent-q3-h": "h"}
NAMES = ("ih", "h")


def problems_of(r):
    """What the record misses."""
    out = []
    if r.get("status") not in ("finished", "timeout") or r.get("finished") != (r.get("status") == "finished"):
        out.append("a valid status")
    if r.get("runtime") is None or r.get("par2") != (r["runtime"] if r.get("finished") else 2 * r["time_limit"]):
        out.append("its runtime and PAR2")
    if sorted(r.get("counts") or ()) != sorted(STEP_TYPES) or r.get("steps") is None:
        out.append("its steps and the counts of every step type")
    return out


def main():
    q3_file, suite_file, dst = sys.argv[1:4]
    sources = {r["trace"]: r for r in read_records(suite_file)[0].values()}
    records = read_records(q3_file)[0]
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
        paths.setdefault(r["source"], {})[ALGORITHMS[r["config"]]] = r
    for source, rs in sorted(paths.items()):
        if sorted(rs) != sorted(NAMES):
            problems.append(f"{source}: replayed by {sorted(rs)} only")
    print(len(records), "records;", len(paths), "paths")
    if problems:
        print(f"{len(problems)} problems, no CSV written:")
        for p in problems:
            print("  ", p)
        sys.exit(1)

    cols = ["family", "instance", "scenario", "bin", "m_size", "source_runtime_s", "steps"]
    for a in NAMES:
        cols += [f"{a}_repaired", f"{a}_runtime_s", f"{a}_par2_s", f"{a}_steps", f"{a}_wait_median_s",
                 f"{a}_wait_max_s"]
    rows = []
    for source, rs in paths.items():
        s = sources[source]
        row = [s["family"], s["instance"], s["scenario"], s["bin"], s["m_size"], s["runtime"], len(s["steps"])]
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


if __name__ == "__main__":
    main()

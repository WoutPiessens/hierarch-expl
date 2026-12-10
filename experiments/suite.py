"""The full suite: Flat, Hierarch (commits need a primitive constraint) and Hierarch with
unary_share = 0.5, all in the cost setting of the user, on all 270 scenarios, at the 600 s limit.

One run per scenario and method: in the cost setting every draw succeeds, so the steps do not
depend on δ, and the cost for any δ follows from each record's `levels` (the keys carry δ = 2).

The runs are sorted slowest first (Hierarch before Flat, large M* first, nurse first) and dealt
round-robin over the shards, so that every shard gets the same mix.

Usage, from the experiments folder:
  python suite.py run SHARD NSHARDS OUT WORKERS   # one shard of the suite
  python suite.py sanity OUT WORKERS              # 9 quick runs: 3 methods x 3 small scenarios
  python suite.py check OUT...                    # every run of the suite in the given files
"""
import os
import sys

sys.path.insert(0, os.getcwd())

from ihexp.instance import load_scenario_index  # noqa: E402
from ihexp.run import check, make_key, read_records, run_many  # noqa: E402

CONFIGS = ("full-cost", "full-cost-u50", "flat-cost")
BINS = ("11-15", "6-10", "<=5")
FAMILIES = ("nurse", "thesis", "workforce")
SANITY = (("nurse", 1, 0), ("thesis", 1, 0), ("workforce", 1, 0))


def all_keys():
    keyed = [(c == "flat-cost", BINS.index(b), FAMILIES.index(f), make_key(c, 2, f, n, s))
             for f, n, s, b, _size in load_scenario_index() for c in CONFIGS]
    return [k for *_, k in sorted(keyed)]


def main():
    cmd = sys.argv[1]
    if cmd == "run":
        shard, nshards, out, workers = int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], int(sys.argv[5])
        keys = all_keys()[shard::nshards]
        sys.exit(1 if run_many(keys, out, workers) else 0)
    elif cmd == "sanity":
        out, workers = sys.argv[2], int(sys.argv[3])
        keys = [make_key(c, 2, f, n, s) for (f, n, s) in SANITY for c in CONFIGS]
        sys.exit(1 if run_many(keys, out, workers) else 0)
    elif cmd == "check":
        # Merge the shards' records into one file and check the whole suite.
        merged = os.path.join(os.path.dirname(sys.argv[2]) or ".", "suite.jsonl")
        with open(merged, "w", encoding="utf-8") as f:
            for path in sys.argv[2:]:
                for line in open(path, encoding="utf-8"):
                    if line.strip():
                        f.write(line if line.endswith("\n") else line + "\n")
        print(len(read_records(merged)[0]), "records merged into", merged)
        sys.exit(1 if check(merged, all_keys()) else 0)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()

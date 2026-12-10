"""The aggregate tables of the full suite, computed from its per-scenario CSV alone.

The CSV (made by ../suite_csv.py, which documents its columns) has one row per scenario. This
script uses only the standard library, so that every number can be checked by hand or with other
tools. It prints, as markdown:
- the repaired runs and the mean PAR2 per group of scenarios: all, each bin of |M*|, each family;
- the mean and the median user cost (δ = 2 and 4) and steps per group, over all runs (a timed-out
  run counts with its values when it stopped, so where runs timed out these are lower bounds),
  and over the scenarios that all three methods repaired;
- the mean judgements per level of the item judged (the groups at each depth, and the primitive
  constraints), over the same two sets of runs;
- the other numbers quoted with these tables.

Usage, from the experiments folder (the second argument also writes the output to a file):
    python analysis/aggregate.py analysis/suite-20261208.csv [analysis/aggregates.md]
"""
import csv
import statistics
import sys

METHODS = {"flat": "Flat", "hier": "Hierarch", "hier50": "Hierarch 50%"}
STEPS = {"flat": ["prune_steps", "continue"],
         "hier": ["explore", "commit", "prune_steps", "backtrack"],
         "hier50": ["explore", "commit", "prune_steps", "backtrack"]}
STEPS_HEADER = ["group", "n", "Flat prune", "Flat continue",
                "Hierarch explore", "commit", "prune", "backtrack",
                "Hierarch 50% explore", "commit", "prune", "backtrack"]
BINS = ["<=5", "6-10", "11-15"]
FAMILIES = ["nurse", "thesis", "workforce"]
ALL_RUNS = ("all runs (a timed-out run counts with its values when it was stopped, "
            "so where runs timed out these are lower bounds)")
COMMON = "the scenarios all three methods repaired"
LEVELS = ("Level d: the groups at depth d (level 1: the children of the root). Constraints: the primitive "
          "constraints, the leaves, which sit at depth 2 to 5 depending on the instance. Flat judges "
          "primitive constraints only. Means only: they add up to the total.")


def values(rows, column):
    return [float(r[column]) for r in rows]


def mean(xs):
    return statistics.mean(xs) if xs else float("nan")


def median(xs):
    return statistics.median(xs) if xs else float("nan")


def groups(rows):
    """The groups of scenarios: all of them, each bin of |M*|, each family."""
    return ([("all", rows)]
            + [(f"bin {b}", [r for r in rows if r["bin"] == b]) for b in BINS]
            + [(f, [r for r in rows if r["family"] == f]) for f in FAMILIES])


def table(title, header, body, note=None):
    lines = ["", f"## {title}", ""] + ([note, ""] if note else [])
    lines += ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return lines + ["| " + " | ".join(row) + " |" for row in body]


def main_tables(rows, common):
    out = ["# Full suite: Flat, Hierarch and Hierarch 50% (cost setting, 600 s limit)", "",
           "User cost: Σ δ^k over the judgements, with the root counted as known context "
           "(the CSV also has the cost as recorded, without the root)."]
    out += table("Repaired within 600 s, and mean PAR2 (all runs)",
                 ["group", "scenarios", *METHODS.values(), *(f"PAR2 {n} (s)" for n in METHODS.values())],
                 [[name, str(len(rs)),
                   *(f"{sum(values(rs, f'{m}_repaired')):.0f}" for m in METHODS),
                   *(f"{mean(values(rs, f'{m}_par2_s')):.1f}" for m in METHODS)]
                  for name, rs in groups(rows)])
    for title, subset in ((ALL_RUNS, rows), (COMMON, common)):
        for stat_name, stat in (("Mean", mean), ("Median", median)):
            out += table(f"{stat_name} user cost, over {title}",
                         ["group", "n", *(f"{n} δ={d}" for d in (2, 4) for n in METHODS.values())],
                         [[name, str(len(rs)),
                           *(f"{stat(values(rs, f'{m}_cost_d{d}')):.0f}" for d in (2, 4) for m in METHODS)]
                          for name, rs in groups(subset)])
            out += table(f"{stat_name} steps, over {title}", STEPS_HEADER,
                         [[name, str(len(rs)),
                           *(f"{stat(values(rs, f'{m}_{s}')):.1f}" for m in METHODS for s in STEPS[m])]
                          for name, rs in groups(subset)],
                         note="Prune steps count actions; one prune step may prune several constraints or groups.")
    return out


def level_tables(rows, common):
    """The mean judgements per level of the item judged: the groups per depth, and the primitive
    constraints."""
    depths = sum(1 for col in rows[0] if col.startswith("flat_judged_groups_depth"))
    kinds = [f"judged_groups_depth{d}" for d in range(1, depths + 1)] + ["judged_constraints", "judgements"]
    header = ["group", "n", "Flat constraints"]
    for name in ("Hierarch", "Hierarch 50%"):
        header += [f"{name} level 1", *map(str, range(2, depths + 1)), "constraints", "total"]
    out = []
    for title, subset in ((ALL_RUNS, rows), (COMMON, common)):
        out += table(f"Mean judgements per level, over {title}", header,
                     [[name, str(len(rs)), f"{mean(values(rs, 'flat_judged_constraints')):.1f}",
                       *(f"{mean(values(rs, f'{m}_{kind}')):.1f}" for m in ("hier", "hier50") for kind in kinds)]
                      for name, rs in groups(subset)],
                     note=LEVELS)
    return out


def other_numbers(rows, common):
    """The numbers quoted in the text with the tables."""
    out = []
    # Against Flat, per scenario and on average, over the scenarios all three methods repaired.
    body = []
    for d in (2, 4):
        body.append([f"scenarios where it costs less than Flat, δ={d}",
                     *(str(sum(float(r[f"{m}_cost_d{d}"]) < float(r[f"flat_cost_d{d}"]) for r in common))
                       for m in ("hier", "hier50"))])
    for d in (2, 4):
        flat = mean(values(common, f"flat_cost_d{d}"))
        body.append([f"Flat's mean cost divided by its mean cost, δ={d}",
                     *(f"{flat / mean(values(common, f'{m}_cost_d{d}')):.1f}" for m in ("hier", "hier50"))])
    for d in (2, 4):
        hier = mean(values(common, f"hier_cost_d{d}"))
        body.append([f"its mean cost against Hierarch's, δ={d}", "",
                     f"{mean(values(common, f'hier50_cost_d{d}')) / hier - 1:+.1%}"])
    body.append(["scenarios where it makes fewer judgements than Flat",
                 *(str(sum(float(r[f"{m}_judgements"]) < float(r["flat_judgements"]) for r in common))
                   for m in ("hier", "hier50"))])
    body.append(["scenarios where it judges fewer primitive constraints than Flat",
                 *(str(sum(float(r[f"{m}_judged_constraints"]) < float(r["flat_judged_constraints"]) for r in common))
                   for m in ("hier", "hier50"))])
    body.append(["scenarios where it judges more primitive constraints than Flat",
                 *(str(sum(float(r[f"{m}_judged_constraints"]) > float(r["flat_judged_constraints"]) for r in common))
                   for m in ("hier", "hier50"))])
    out += table(f"Other numbers: against Flat, over {COMMON} ({len(common)})",
                 ["", "Hierarch", "Hierarch 50%"], body)
    out += table(f"Other numbers: its mean primitive constraints judged against Flat's, over {COMMON}",
                 ["group", "n", "Hierarch", "Hierarch 50%"],
                 [[name, str(len(rs)),
                   *(f"{mean(values(rs, f'{m}_judged_constraints')) / mean(values(rs, 'flat_judged_constraints')) - 1:+.0%}"
                     for m in ("hier", "hier50"))]
                  for name, rs in groups(common)])

    # The judgements, and how much context they missed.
    max_k = sum(1 for col in rows[0] if col.startswith("flat_judged_k"))
    body = []
    for subset_name, subset in (("all runs", rows), ("common scenarios", common)):
        body.append([f"mean judgements, {subset_name}", *(f"{mean(values(subset, f'{m}_judgements')):.1f}" for m in METHODS)])
        body.append([f"median judgements, {subset_name}", *(f"{median(values(subset, f'{m}_judgements')):g}" for m in METHODS)])
    for k in range(1, max_k + 1):
        body.append([f"share of the judgements with k = {k}, all runs",
                     *(f"{sum(values(rows, f'{m}_judged_k{k}')) / sum(values(rows, f'{m}_judgements')):.1%}"
                       for m in METHODS)])
    out += table("Other numbers: judgements (k counts the root as known context)",
                 ["", *METHODS.values()], body)

    # Flat's continue steps, and the timeouts.
    holds = sum(float(r["flat_continue"]) == float(r["flat_prune_steps"]) + 1 for r in rows)
    out += ["", f"Flat runs where continue = prune steps + 1: {holds} of {len(rows)}.", "",
            "Timeouts (not repaired within 600 s):"]
    for m, name in METHODS.items():
        lost = [f"{r['family']} {r['instance']}/{r['scenario']}" for r in rows if r[f"{m}_repaired"] == "0"]
        out.append(f"- {name}: {len(lost)}" + (f" ({', '.join(lost)})" if lost else ""))
    return out


def main():
    with open(sys.argv[1], newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    common = [r for r in rows if all(r[f"{m}_repaired"] == "1" for m in METHODS)]
    text = "\n".join(main_tables(rows, common) + level_tables(rows, common) + other_numbers(rows, common)) + "\n"
    sys.stdout.reconfigure(encoding="utf-8")
    print(text, end="")
    if len(sys.argv) > 2:
        with open(sys.argv[2], "w", encoding="utf-8", newline="\n") as f:
            f.write(text)


if __name__ == "__main__":
    main()

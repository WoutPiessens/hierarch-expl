"""Table 1 of the paper, computed from the suite's per-scenario CSV alone (../suite_csv.py
documents its columns).

For Flat (\\mcsenum{}, columns flat_*) and Hierarch (\\hierarch{}, columns hier_*):
- the number of scenarios repaired within the time limit (column *_repaired);
- the mean per scenario, over all scenarios, of the judgements on groups (the sum of the columns
  *_judged_groups_depth1, 2, ...) and on primitive constraints (*_judged_constraints);
- the mean per scenario of the steps of each type: for Flat prune (flat_prune_steps) and continue
  (flat_continue); for Hierarch explore, commit, backtrack and prune (hier_prune_steps). A prune
  step counts once, however many groups or constraints it prunes.
A run that reached the time limit counts with its values when it was stopped.

Before that, it checks that the CSV's columns agree with each other, for every run: the
judgements on groups and on primitive constraints add up to all its judgements (*_judgements),
and so do its judgements per k (*_judged_k1, 2, ...); Flat judges no group.

Prints the numbers, then the LaTeX table. Uses only the standard library.

Usage, from the experiments folder:
    python analysis/table1.py analysis/suite-20261208.csv
"""
import csv
import statistics
import sys

METHODS = {"flat": r"\mcsenum{}", "hier": r"\hierarch{}"}


def main(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    n = len(rows)
    depths = sum(1 for c in rows[0] if c.startswith("flat_judged_groups_depth"))
    ks = sum(1 for c in rows[0] if c.startswith("flat_judged_k"))

    def value(row, column):
        return float(row[column])

    def groups(row, m):
        return sum(value(row, f"{m}_judged_groups_depth{d}") for d in range(1, depths + 1))

    # The checks: the table's columns against the CSV's other columns.
    for row in rows:
        scenario = f"{row['family']}/{row['instance']}/{row['scenario']}"
        for m in METHODS:
            judgements = value(row, f"{m}_judgements")
            assert row[f"{m}_repaired"] in ("0", "1"), scenario
            assert groups(row, m) + value(row, f"{m}_judged_constraints") == judgements, \
                f"{scenario} {m}: judgements on groups and constraints do not add up"
            assert sum(value(row, f"{m}_judged_k{k}") for k in range(1, ks + 1)) == judgements, \
                f"{scenario} {m}: judgements per k do not add up"
        assert groups(row, "flat") == 0, f"{scenario}: Flat judges a group"
    print(f"{n} scenarios; the columns agree with each other in every run")

    def mean(get):
        return statistics.mean(get(row) for row in rows)

    repaired = {m: sum(row[f"{m}_repaired"] == "1" for row in rows) for m in METHODS}
    # The table's rows: (block, label, {method: mean}); a method without a value gets "--".
    table = [
        ("Judgements", "groups", {"hier": mean(lambda r: groups(r, "hier"))}),
        ("", "primitive constraints", {m: mean(lambda r, m=m: value(r, f"{m}_judged_constraints"))
                                       for m in METHODS}),
        ("Steps", "explore", {"hier": mean(lambda r: value(r, "hier_explore"))}),
        ("", "commit", {"hier": mean(lambda r: value(r, "hier_commit"))}),
        ("", "backtrack", {"hier": mean(lambda r: value(r, "hier_backtrack"))}),
        ("", "prune", {m: mean(lambda r, m=m: value(r, f"{m}_prune_steps")) for m in METHODS}),
        ("", "continue", {"flat": mean(lambda r: value(r, "flat_continue"))}),
    ]

    print(f"repaired: Flat {repaired['flat']}, Hierarch {repaired['hier']} (of {n})")
    for block, label, values in table:
        print(f"  {block or '':10} {label:22} " + "  ".join(
            f"{m} {values[m]:8.3f}" if m in values else f"{m} {'--':>8}" for m in METHODS))

    def line(first, second, cells):
        return f"{first:<10} & {second:<24} & {cells[0]:<10} & {cells[1]:<11} \\\\"

    def wide(text, cells):
        return f"{text:<37} & {cells[0]:<10} & {cells[1]:<11} \\\\"

    print()
    print(r"\begin{table}[t]")
    print(r"\centering")
    print(rf"\caption{{Over the {n} scenarios: the number each method repaired within the time limit, and the")
    print(r"mean number of judgements and steps per scenario. A run that reached the time limit counts with")
    print(r"its values when stopped, so the means of \hierarch{} are lower bounds. Judgements are split by")
    print(r"the item judged: a group or a primitive constraint. A prune step may prune several groups or")
    print(r"constraints at once; -- marks what a method does not do.}")
    print(r"\label{tab:judgements-steps}")
    print(r"\begin{tabular}{llrr}")
    print(r"\toprule")
    print(wide(r"\multicolumn{2}{l}{}", list(METHODS.values())))
    print(r"\midrule")
    print(wide(rf"\multicolumn{{2}}{{l}}{{Repaired (of {n})}}", [str(repaired[m]) for m in METHODS]))
    for block, label, values in table:
        if block:
            print(r"\midrule")
        print(line(block, label, [f"{values[m]:.1f}" if m in values else "--" for m in METHODS]))
    print(r"\bottomrule")
    print(r"\end{tabular}")
    print(r"\end{table}")


if __name__ == "__main__":
    main(sys.argv[1])

"""Figures of the full suite, from its per-scenario CSV alone (see ../suite_csv.py for the columns).

Needs matplotlib, which is not in requirements.txt. Writes into analysis/figures/, as PNG and PDF:
- trends:  per family and bin of |M*|, the mean computation time (PAR2), user steps, judgements
           and user cost at δ = 2 of the three methods, over all runs (a timed-out run counts
           with PAR2 = 1200 s, and with its steps, judgements and cost when it stopped). Per
           family, because the families differ more than the sizes do: pooled per |M*|, the
           curves follow which families have scenarios of that size;
- delta:   how the user cost depends on δ, over the scenarios all three methods repaired: the mean
           cost per method, and the share of scenarios in which the hierarchical methods cost less
           than Flat. The cost for any δ follows from the judgements per k (judged_k1, ...);
- context: how much context each judgement misses: the share of the judgements per k, for Flat
           (per family and overall) and for the hierarchical methods, over all runs;
- levels:  what the user judges: the mean judgements per level of the item judged (the groups at
           each depth, and the primitive constraints), per family, over the scenarios all three
           methods repaired;
- commits_undone: the share of the commits that a backtrack later undid, per bin of |M*|, for
           Hierarch and Hierarch 50%, over all runs;
- q3_runtimes, q3_runtimes_wait: given the Q3 CSV too (see ../q3_csv.py), the runtime of IH-Marco
           against that of H-Marco on each replayed path, per family, or coloured by IH-Marco's
           mean wait per step. On plain white, without a title;
- latent_q3_runtimes_wait: q3_runtimes_wait for Q3 on the latent-MCS scenarios, from their
           Q3 CSV alone (`--latent-q3`).

Usage, from the experiments folder:
    python analysis/plots.py analysis/suite-20261208.csv [analysis/q3-20261208.csv]
    python analysis/plots.py --latent-q3 analysis/latent-q3-20261211.csv
"""
import csv
import os
import statistics
import sys
import textwrap

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, LogNorm  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402
from mpl_toolkits.axes_grid1 import make_axes_locatable  # noqa: E402

# Colours of the validated reference palette (light mode): categorical slots 1-3 in fixed order
# for the methods, and the ordinal blue ramp (steps 250-650) for k.
SURFACE, INK, INK2, MUTED, GRID, BASE = "#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
METHODS = {"flat": "Flat", "hier": "Hierarch", "hier50": "Hierarch 50%"}
COLOUR = {"flat": "#2a78d6", "hier": "#eb6834", "hier50": "#1baf7a"}
MARKER = {"flat": "o", "hier": "s", "hier50": "^"}
K_RAMP = ["#86b6ef", "#5598e7", "#2a78d6", "#1c5cab", "#104281"]
FAMILIES = ["nurse", "thesis", "workforce"]
# The families, where a figure shows them as series: categorical slots 4-6, as 1-3 are the methods'.
FAMILY_COLOUR = {"nurse": "#eda100", "thesis": "#e87ba4", "workforce": "#008300"}
FAMILY_MARKER = {"nurse": "o", "thesis": "s", "workforce": "^"}
# A magnitude on a log scale (the Q3 waits), gradually from dark blue (short) through light blue,
# a neutral grey and light orange to a dark rust (long).
WAIT_RAMP = ["#0d366b", "#2a78d6", "#86b6ef", "#b9b7ae", "#f2b48c", "#eb6834", "#8c3510"]
# The Q3 figures stand on plain white.
WHITE = "#ffffff"
ON_WHITE = {"figure.facecolor": WHITE, "axes.facecolor": WHITE, "savefig.facecolor": WHITE}
BINS = {"<=5": "≤5", "6-10": "6–10", "11-15": "11–15"}
STEPS = {"flat": ["prune_steps", "continue"],
         "hier": ["explore", "commit", "prune_steps", "backtrack"],
         "hier50": ["explore", "commit", "prune_steps", "backtrack"]}

plt.rcParams.update({
    "font.family": "sans-serif", "font.sans-serif": ["Segoe UI", "DejaVu Sans"], "font.size": 9,
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": BASE, "axes.linewidth": 0.75, "axes.labelcolor": INK2,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.grid.axis": "y", "axes.axisbelow": True,
    "grid.color": GRID, "grid.linewidth": 0.75, "grid.linestyle": "-",
    "xtick.color": BASE, "ytick.color": BASE, "xtick.labelcolor": INK2, "ytick.labelcolor": INK2,
    "legend.frameon": False, "text.color": INK,
})
PLAIN = FuncFormatter(lambda v, _pos: f"{v:,.0f}" if v >= 1 else f"{v:g}")
PERCENT = FuncFormatter(lambda v, _pos: f"{v:.0f}%")


def num(row, column):
    return float(row[column])


def max_k(rows):
    return sum(1 for column in rows[0] if column.startswith("flat_judged_k"))


def cost(row, m, delta, ks):
    """The user cost of method m at any δ, from the judgements per k."""
    return sum(num(row, f"{m}_judged_k{k}") * delta ** k for k in range(1, ks + 1))


def line(ax, xs, ys, m, markers=True):
    ax.plot(xs, ys, color=COLOUR[m], lw=1.5, solid_capstyle="round", solid_joinstyle="round",
            marker=MARKER[m] if markers else None, ms=5.5, mec=SURFACE, mew=1.2, label=METHODS[m])


def method_handles(markers=True):
    return [Line2D([], [], color=COLOUR[m], lw=1.5, marker=MARKER[m] if markers else None, ms=5.5,
                   mec=SURFACE, mew=1.2) for m in METHODS], list(METHODS.values())


def header(fig, text, subtitle, handles=(), labels=()):
    """Title, subtitle and legend (if any) above the panels; returns the top of the panels'
    area."""
    height = fig.get_figheight()
    sub = textwrap.fill(subtitle, int(fig.get_figwidth() * 17))
    lines = sub.count("\n") + 1
    fig.text(0.01, 1 - 0.1 / height, text, fontsize=11, weight="semibold", va="top")
    fig.text(0.01, 1 - 0.36 / height, sub, fontsize=8.5, color=INK2, va="top", linespacing=1.35)
    below = 0.36 + 0.165 * lines + 0.06
    if not handles:
        return 1 - (below + 0.05) / height
    fig.legend(handles, labels, loc="upper left", bbox_to_anchor=(0.0, 1 - below / height), ncol=len(labels),
               handlelength=2.0, columnspacing=1.6)
    return 1 - (below + 0.3) / height


def save(fig, outdir, name, crop=False):
    """Save as PNG and PDF; `crop`: without the empty margin around the drawing."""
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(outdir, f"{name}.{ext}"), dpi=150,
                    **(dict(bbox_inches="tight", pad_inches=0.03) if crop else {}))
    plt.close(fig)


def trends(rows, outdir):
    metrics = [("Computation time: mean PAR2 (s)", lambda r, m: num(r, f"{m}_par2_s"), True),
               ("User steps (mean)", lambda r, m: sum(num(r, f"{m}_{s}") for s in STEPS[m]), True),
               ("Judgements (mean)", lambda r, m: num(r, f"{m}_judgements"), False),
               ("User cost at δ = 2 (mean)", lambda r, m: num(r, f"{m}_cost_d2"), True)]
    cells = {(f, b): [r for r in rows if r["family"] == f and r["bin"] == b] for f in FAMILIES for b in BINS}
    sizes = sorted({len(rs) for rs in cells.values()})
    xs = range(len(BINS))
    fig, axes = plt.subplots(3, 4, figsize=(10, 7.6), sharex=True, sharey="col")
    for i, family in enumerate(FAMILIES):
        for j, (name, get, log) in enumerate(metrics):
            ax = axes[i][j]
            for m in METHODS:
                line(ax, xs, [statistics.mean(get(r, m) for r in cells[(family, b)]) for b in BINS], m)
            if log:
                ax.set_yscale("log")
            ax.yaxis.set_major_formatter(PLAIN)
            if i == 0:
                ax.set_title(name, loc="left", fontsize=9.5)
            if j == 0:
                ax.set_ylabel(family, fontsize=10, color=INK, labelpad=8)
            if i == len(FAMILIES) - 1:
                ax.set_xticks(list(xs), list(BINS.values()))
                ax.set_xlabel("|M*|")
            ax.set_xlim(-0.25, len(BINS) - 0.75)
    for j, (_name, _get, log) in enumerate(metrics):
        if not log:     # only now, so that the shared scale covers every family
            axes[0][j].set_ylim(bottom=0)
    top = header(fig, "How the methods scale with the size of the repair, per family",
                 f"Means over the scenarios of each family and bin of |M*| ({'–'.join(map(str, sizes))} each); "
                 "each column shares its scale, logarithmic except for the judgements. The 18 timed-out runs "
                 "(nurse 3 and 5, thesis 6; all at |M*| ≥ 14) count with PAR2 = 1200 s and with what they had "
                 "done when stopped.",
                 *method_handles())
    fig.tight_layout(rect=(0, 0, 1, top))
    save(fig, outdir, "trends")


def delta(rows, outdir):
    ks = max_k(rows)
    for r in rows:      # the judgements per k reproduce the cost columns
        for m in METHODS:
            assert cost(r, m, 2, ks) == num(r, f"{m}_cost_d2") and cost(r, m, 4, ks) == num(r, f"{m}_cost_d4")
    common = [r for r in rows if all(r[f"{m}_repaired"] == "1" for m in METHODS)]
    deltas = [1 + i / 100 for i in range(301)]
    fig, (a, b) = plt.subplots(1, 2, figsize=(9, 4))
    for m in METHODS:
        line(a, deltas, [statistics.mean(cost(r, m, d, ks) for r in common) for d in deltas], m, markers=False)
    a.set_yscale("log")
    a.yaxis.set_major_formatter(PLAIN)
    a.set_title("Mean user cost", loc="left", fontsize=9.5)
    for m in ("hier", "hier50"):
        share = [100 * sum(cost(r, m, d, ks) < cost(r, "flat", d, ks) for r in common) / len(common)
                 for d in deltas]
        line(b, deltas, share, m, markers=False)
        if m == "hier":
            half = next(d for d, s in zip(deltas, share) if s >= 50)
            b.annotate(f"half of the scenarios\nfrom δ = {half:.2f}", xy=(half, 50), xytext=(half + 0.45, 36),
                       fontsize=8, color=INK2, arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.75))
            for d, offset, ha in ((1, (7, -3), "left"), (2, (0, -14), "center"), (4, (0, -14), "right")):
                s = share[deltas.index(d)]
                b.plot([d], [s], marker="o", ms=5.5, color=COLOUR[m], mec=SURFACE, mew=1.2)
                b.annotate(f"{s:.0f}%", xy=(d, s), xytext=offset, textcoords="offset points", ha=ha,
                           va="center", fontsize=8, color=INK2)
    b.set_ylim(0, 105)
    b.yaxis.set_major_formatter(PERCENT)
    b.set_title("Scenarios where the hierarchical method costs less than Flat", loc="left", fontsize=9.5)
    for ax in (a, b):
        ax.set_xlabel("δ, the cost of one level of missing context")
        ax.set_xticks([1, 1.5, 2, 2.5, 3, 3.5, 4])
        ax.set_xlim(1, 4.05)
    top = header(fig, "How the user cost depends on δ",
                 f"Over the {len(common)} scenarios all three methods repaired. A judgement with k levels of "
                 "missing context costs δ^k, so at δ = 1 the cost is the number of judgements.",
                 *method_handles(markers=False))
    fig.tight_layout(rect=(0, 0, 1, top))
    save(fig, outdir, "delta")


def context(rows, outdir):
    ks = max_k(rows)
    bars = ([(f"Flat, {f}", "flat", [r for r in rows if r["family"] == f]) for f in FAMILIES]
            + [("Flat, all", "flat", rows), ("Hierarch, all", "hier", rows), ("Hierarch 50%, all", "hier50", rows)])
    fig, ax = plt.subplots(figsize=(9, 3.6))
    for i, (_label, m, rs) in enumerate(bars):
        total = sum(num(r, f"{m}_judgements") for r in rs)
        left = 0.0
        for k in range(1, ks + 1):
            share = 100 * sum(num(r, f"{m}_judged_k{k}") for r in rs) / total
            if share > 0:
                ax.barh(i, share, left=left, height=0.52, color=K_RAMP[k - 1], edgecolor=SURFACE, linewidth=1.5)
                if share >= 6:
                    ax.text(left + share / 2, i, f"{share:.0f}%", ha="center", va="center", fontsize=8,
                            color=INK if k <= 2 else "#ffffff")
            left += share
    ax.set_yticks(range(len(bars)), [b[0] for b in bars])
    ax.tick_params(axis="y", length=0)
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.xaxis.set_major_formatter(PERCENT)
    ax.grid(False)
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("share of the judgements (all runs)")
    top = header(fig, "How much context each judgement misses",
                 "k: the levels between the judged item and its deepest ancestor known to be acceptable "
                 "(the root counts as known). A judgement costs δ^k.",
                 [Patch(color=c) for c in K_RAMP[:ks]],
                 ["k = 1 (parent known)"] + [f"k = {k}" for k in range(2, ks + 1)])
    fig.tight_layout(rect=(0, 0, 1, top))
    save(fig, outdir, "context")


def levels(rows, outdir, bin_=None, median=False):
    """What the user judges, per level; `bin_`: only the scenarios of that bin of |M*|; `median`:
    medians instead of means. Medians do not add up: each segment is the median of its level, and
    a tick marks the median total, which the label above the bar gives."""
    stat = statistics.median if median else statistics.mean
    if bin_ is not None:
        rows = [r for r in rows if r["bin"] == bin_]
    depths = sum(1 for column in rows[0] if column.startswith("flat_judged_groups_depth"))
    # Bottom to top: the primitive constraints (darkest), then the groups from the deepest level up.
    kinds = ["judged_constraints"] + [f"judged_groups_depth{d}" for d in range(depths, 0, -1)]
    colours = [K_RAMP[depths]] + [K_RAMP[d - 1] for d in range(depths, 0, -1)]
    common = [r for r in rows if all(r[f"{m}_repaired"] == "1" for m in METHODS)]
    panels = [(f, [r for r in common if r["family"] == f]) for f in FAMILIES] + [("all", common)]
    fig, axes = plt.subplots(1, len(panels), figsize=(9, 4.4), sharey=True)
    ymax = max(stat(num(r, "flat_judged_constraints") for r in rs) for _, rs in panels)
    for ax, (name, rs) in zip(axes, panels):
        flat = stat(num(r, "flat_judged_constraints") for r in rs)
        for i, m in enumerate(METHODS):
            bottom = 0.0
            for kind, colour in zip(kinds, colours):
                height = stat(num(r, f"{m}_{kind}") for r in rs)
                if height > 0:
                    ax.bar(i, height, bottom=bottom, width=0.62, color=colour, edgecolor=SURFACE, linewidth=1.5)
                if kind == "judged_constraints":
                    ax.text(i, height / 2, f"{height:.0f}", ha="center", va="center", fontsize=8, color="#ffffff")
                bottom += height
            total = stat(sum(num(r, f"{m}_{kind}") for kind in kinds) for r in rs)
            if abs(total - bottom) > 0.005 * ymax:      # medians: the median total, apart from the stack
                ax.plot([i - 0.31, i + 0.31], [total, total], color=INK, lw=1.4, solid_capstyle="butt")
            top_ = max(bottom, total)
            # Above Flat's line too, where the line is close.
            above = max(top_, flat) if m != "flat" and abs(flat - top_) < 0.05 * ymax else top_
            ax.text(i, above + 0.012 * ymax, f"{total:.0f}", ha="center", va="bottom", fontsize=8, color=INK2)
        ax.plot([0.62, 2.38], [flat, flat], color=INK, lw=0.9, ls=(0, (3, 2)))
        ax.set_xticks(range(len(METHODS)), ["Flat", "Hierarch", "Hierarch\n50%"])
        ax.tick_params(axis="x", length=0)
        ax.set_xlim(-0.55, len(METHODS) - 0.45)
        ax.set_title(f"{name} ({len(rs)} scenarios)", loc="left", fontsize=9.5)
    axes[0].set_ylim(0, axes[0].get_ylim()[1] * 1.06)      # room for the totals above the bars
    axes[0].set_ylabel(f"judgements per scenario ({'median' if median else 'mean'})")
    handles = [Patch(color=K_RAMP[d - 1]) for d in range(1, depths + 1)] + [Patch(color=K_RAMP[depths]),
                                                                             Line2D([], [], color=INK, lw=0.9, ls=(0, (3, 2)))]
    labels = (["groups, level 1"] + [f"level {d}" for d in range(2, depths + 1)]
              + ["primitive constraints", "Flat's judgements"])
    top = header(fig, "What the user judges: groups per level, and primitive constraints",
                 f"{'Median' if median else 'Mean'} judgements per scenario over the {len(common)} scenarios"
                 + (f" with |M*| {BINS[bin_]}" if bin_ else "") + " that all three methods repaired; in "
                 "each bar its primitive constraints, above it the total"
                 + (" (medians do not add up: each segment is its level's median, the black tick the median "
                    "total)" if median else "") + ". Level d: the groups at depth d (level 1: "
                 "the children of the root). The primitive constraints sit at depth 2 to 5, depending on the "
                 "instance; Flat judges only those.",
                 handles, labels)
    fig.tight_layout(rect=(0, 0, 1, top))
    name = "levels" if bin_ is None else "levels_bin" + {"<=5": "1-5", "6-10": "6-10", "11-15": "11-15"}[bin_]
    save(fig, outdir, name + ("_median" if median else ""))


def commits_undone(rows, outdir):
    """Q2: the share of the commits that a backtrack later undid, per bin of |M*|, for Hierarch and
    Hierarch 50%, over all runs. A backtrack undoes exactly one commit, so the share is
    backtracks / commits."""
    methods = ("hier", "hier50")
    width = 0.38
    fig, ax = plt.subplots(figsize=(4.8, 3.8))
    for x, b in enumerate(BINS):
        rs = [r for r in rows if r["bin"] == b]
        for i, m in enumerate(methods):
            commits = sum(num(r, f"{m}_commit") for r in rs)
            share = 100 * sum(num(r, f"{m}_backtrack") for r in rs) / commits
            at = x + (i - 0.5) * width
            ax.bar(at, share, width=width, color=COLOUR[m], edgecolor=SURFACE, linewidth=1.5)
            ax.text(at, share + 1.5, f"{share:.0f}%", ha="center", va="bottom", fontsize=8.5, color=INK)
            ax.text(at, -2.5, f"{commits:,.0f}", ha="center", va="top", fontsize=7.5, color=MUTED,
                    clip_on=False)
    ax.set_xticks(range(len(BINS)), list(BINS.values()))
    ax.tick_params(axis="x", length=0, pad=14)
    ax.set_xlabel("|M*|, the size of the repair")
    ax.set_ylim(0, 108)
    ax.set_yticks(range(0, 101, 25))
    ax.yaxis.set_major_formatter(PERCENT)
    ax.set_ylabel("commits undone by a backtrack")
    top = header(fig, "Commits later undone",
                 f"Share of the commits that a backtrack undid, per size of the repair, over all {len(rows)} "
                 "scenarios (a timed-out run counts as far as it got). Under each bar: the number of commits.",
                 [Patch(color=COLOUR[m]) for m in methods], [METHODS[m] for m in methods])
    fig.tight_layout(rect=(0, 0, 1, top))
    save(fig, outdir, "commits_undone")


def q3_frame(ax, rows):
    """The frame of the Q3 scatters: per replayed path, the runtime of H-Marco (x) against that of
    IH-Marco (y), log-log, with the diagonal, the line where IH-Marco is 10× faster, and the time
    limit (dashed). A replay that timed out sits at its PAR2 time, beyond the limit. Returns the
    handles and labels of the two lines, for a legend."""
    par2 = max(num(r, f"{a}_par2_s") for r in rows for a in ("ih", "h") if r[f"{a}_repaired"] == "0")
    limit = par2 / 2
    neither = sum(r["ih_repaired"] == r["h_repaired"] == "0" for r in rows)
    lo, hi = 0.05, 2.2 * limit
    equal = dict(color=MUTED, lw=0.9)
    tenfold = dict(color=MUTED, lw=0.9, ls=(0, (1, 2.5)))
    ax.plot([lo, hi], [lo, hi], zorder=1, **equal)
    ax.plot([lo, hi], [lo / 10, hi / 10], zorder=1, **tenfold)
    ax.axvline(limit, color=BASE, lw=0.9, ls=(0, (4, 3)), zorder=1)
    ax.axhline(limit, color=BASE, lw=0.9, ls=(0, (4, 3)), zorder=1)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(lo, hi)
    ax.set_ylim(lo, hi)
    ax.set_aspect("equal")
    ticks = [0.1, 1, 10, 100, par2]
    labels = ["0.1", "1", "10", "100", "timeout"]
    ax.set_xticks(ticks, labels)
    ax.set_yticks(ticks, labels)
    ax.minorticks_off()
    ax.grid(True, axis="both")
    # In the band between the time limit and the timeouts, where no mark can be.
    ax.annotate(f"both time out: {neither}", (par2, par2), xytext=(-8, -10), textcoords="offset points",
                ha="right", va="center", fontsize=7.5, color=INK2,
                bbox=dict(facecolor=WHITE, edgecolor="none", pad=0.5))
    ax.set_xlabel("H-Marco runtime (s)")
    ax.set_ylabel("IH-Marco runtime (s)")
    return [Line2D([], [], **equal), Line2D([], [], **tenfold)], ["equal", "10× faster"]


def q3_runtimes(rows, outdir):
    """Q3: the runtime of IH-Marco against that of H-Marco on each replayed path, per family."""
    with plt.rc_context(ON_WHITE):
        fig, ax = plt.subplots(figsize=(4.3, 4.3))
        lines, names = q3_frame(ax, rows)
        for f in FAMILIES:
            rs = [r for r in rows if r["family"] == f]
            ax.scatter([num(r, "h_par2_s") for r in rs], [num(r, "ih_par2_s") for r in rs], s=24,
                       marker=FAMILY_MARKER[f], color=FAMILY_COLOUR[f], edgecolor=WHITE, linewidth=0.7,
                       zorder=3)
        marks = [Line2D([], [], ls="", marker=FAMILY_MARKER[f], ms=6, color=FAMILY_COLOUR[f], mec=WHITE,
                        mew=0.7) for f in FAMILIES]
        ax.legend(marks + lines, FAMILIES + names, loc="upper left")
        fig.tight_layout()
        save(fig, outdir, "q3_runtimes", crop=True)


def q3_runtimes_wait(rows, outdir, name="q3_runtimes_wait"):
    """Q3: as q3_runtimes, with each path coloured by IH-Marco's mean wait per step: its runtime
    over the steps it took (for a replay that timed out, the time spent on the step it did not
    get to is included)."""
    def wait(r):
        return num(r, "ih_runtime_s") / num(r, "ih_steps")

    rs = sorted(rows, key=wait)         # the slowest on top
    with plt.rc_context(ON_WHITE):
        fig, ax = plt.subplots(figsize=(4.9, 4.3))
        lines, names = q3_frame(ax, rows)
        dots = ax.scatter([num(r, "h_par2_s") for r in rs], [num(r, "ih_par2_s") for r in rs],
                          c=[wait(r) for r in rs], cmap=LinearSegmentedColormap.from_list("wait", WAIT_RAMP),
                          norm=LogNorm(1e-3, 30), s=26, edgecolor=MUTED, linewidth=0.4, zorder=3)
        ax.legend(lines, names, loc="upper left")
        cax = make_axes_locatable(ax).append_axes("right", size="4%", pad=0.12)
        bar = fig.colorbar(dots, cax=cax)
        bar.set_ticks([0.001, 0.01, 0.1, 1, 10], labels=["1 ms", "10 ms", "0.1 s", "1 s", "10 s"])
        bar.minorticks_off()
        bar.outline.set_visible(False)
        bar.set_label("IH-Marco: mean wait per step")
        fig.tight_layout()
        save(fig, outdir, name, crop=True)


def flat_vs_hier(rows, outdir, value, what, name):
    """Per scenario that both repaired, `value(row, method)` for Flat (x) against Hierarch (y),
    log-log, coloured by |M*|; `what` names it on the axes."""
    rs = sorted((r for r in rows if r["flat_repaired"] == r["hier_repaired"] == "1"), key=lambda r: int(r["m_size"]))
    xs, ys = [value(r, "flat") for r in rs], [value(r, "hier") for r in rs]
    lo, hi = 0.7 * min(xs + ys), 1.4 * max(xs + ys)
    sizes = [int(r["m_size"]) for r in rs]
    with plt.rc_context(ON_WHITE):
        fig, ax = plt.subplots(figsize=(4.9, 4.3))
        ax.plot([lo, hi], [lo, hi], color=MUTED, lw=0.9, zorder=1)
        dots = ax.scatter(xs, ys, c=sizes, cmap=LinearSegmentedColormap.from_list("size", WAIT_RAMP), s=26,
                          edgecolor=MUTED, linewidth=0.4, zorder=3)
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlim(lo, hi)
        ax.set_ylim(lo, hi)
        ax.set_aspect("equal")
        ax.xaxis.set_major_formatter(PLAIN)
        ax.yaxis.set_major_formatter(PLAIN)
        ax.minorticks_off()
        ax.grid(True, axis="both")
        ax.set_xlabel(f"Flat {what}")
        ax.set_ylabel(f"Hierarch {what}")
        cax = make_axes_locatable(ax).append_axes("right", size="4%", pad=0.12)
        bar = fig.colorbar(dots, cax=cax, ticks=range(min(sizes), max(sizes) + 1, 2))
        bar.outline.set_visible(False)
        bar.set_label("|M*|")
        fig.tight_layout()
        save(fig, outdir, name, crop=True)


def steps_scatter(rows, outdir):
    """The user's steps, Flat against Hierarch. Flat: prune and continue steps; Hierarch: explore,
    commit, prune and backtrack steps (the final accept of either is not counted)."""
    flat_vs_hier(rows, outdir, lambda r, m: sum(num(r, f"{m}_{s}") for s in STEPS[m]), "steps", "steps_scatter")


def primitive_scatter(rows, outdir):
    """The judgements of primitive constraints, Flat against Hierarch."""
    flat_vs_hier(rows, outdir, lambda r, m: num(r, f"{m}_judged_constraints"), "primitive judgements",
                 "primitive_scatter")


def commits_undone_size(rows, outdir):
    """The share of the commits that a backtrack later undid, per |M*|, for Hierarch and Hierarch
    50%, over all runs (backtracks / commits, summed over the scenarios of that size)."""
    methods = ("hier", "hier50")
    sizes = sorted({int(r["m_size"]) for r in rows})
    with plt.rc_context(ON_WHITE):
        fig, ax = plt.subplots(figsize=(4.6, 3.0))
        for m in methods:
            share = []
            for k in sizes:
                rs = [r for r in rows if int(r["m_size"]) == k]
                commits = sum(num(r, f"{m}_commit") for r in rs)
                share.append(100 * sum(num(r, f"{m}_backtrack") for r in rs) / commits if commits else float("nan"))
            ax.plot(sizes, share, color=COLOUR[m], lw=1.5, marker=MARKER[m], ms=5.5, mec=WHITE, mew=1.2,
                    label=METHODS[m])
        ax.set_xticks(sizes)
        ax.set_xlim(sizes[0] - 0.5, sizes[-1] + 0.5)
        ax.set_ylim(-3, 103)
        ax.set_yticks(range(0, 101, 25))
        ax.yaxis.set_major_formatter(PERCENT)
        ax.set_xlabel("|M*|")
        ax.set_ylabel("commits undone")
        ax.legend(loc="lower right")
        fig.tight_layout()
        save(fig, outdir, "commits_undone_size", crop=True)


def main():
    latent = sys.argv[1] == "--latent-q3"
    src = sys.argv[2] if latent else sys.argv[1]
    with open(src, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    outdir = os.path.join(os.path.dirname(os.path.abspath(src)), "figures")
    os.makedirs(outdir, exist_ok=True)
    if latent:
        q3_runtimes_wait(rows, outdir, "latent_q3_runtimes_wait")
        print("figure written to", outdir)
        return
    trends(rows, outdir)
    delta(rows, outdir)
    context(rows, outdir)
    levels(rows, outdir)
    levels(rows, outdir, "<=5")
    levels(rows, outdir, median=True)
    commits_undone(rows, outdir)
    steps_scatter(rows, outdir)
    primitive_scatter(rows, outdir)
    commits_undone_size(rows, outdir)
    if len(sys.argv) > 2:
        with open(sys.argv[2], newline="", encoding="utf-8") as f:
            q3_rows = list(csv.DictReader(f))
        q3_runtimes(q3_rows, outdir)
        q3_runtimes_wait(q3_rows, outdir)
    print("figures written to", outdir)


if __name__ == "__main__":
    main()

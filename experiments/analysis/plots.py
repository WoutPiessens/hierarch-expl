"""The scatter of the replays, from their per-path CSV alone (see replays.py for the columns): per
replayed path, the runtime of IH-Marco against that of H-Marco, log-log, with each path coloured
by IH-Marco's mean wait per step. On plain white, without a title.

Needs matplotlib, which is not in requirements.txt. Writes
analysis/figures/replays_runtimes_wait.png and .pdf.

Usage, from the experiments folder:
    python analysis/plots.py [analysis/replays.csv]
"""
import csv
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, LogNorm  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from mpl_toolkits.axes_grid1 import make_axes_locatable  # noqa: E402

# Colours of the validated reference palette (light mode).
SURFACE, INK, INK2, MUTED, GRID, BASE = "#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
# A magnitude on a log scale (the waits), gradually from dark blue (short) through light blue,
# a neutral grey and light orange to a dark rust (long).
WAIT_RAMP = ["#0d366b", "#2a78d6", "#86b6ef", "#b9b7ae", "#f2b48c", "#eb6834", "#8c3510"]
WHITE = "#ffffff"
ON_WHITE = {"figure.facecolor": WHITE, "axes.facecolor": WHITE, "savefig.facecolor": WHITE}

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


def num(row, column):
    return float(row[column])


def save(fig, outdir, name):
    """Save as PNG and PDF, without the empty margin around the drawing."""
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(outdir, f"{name}.{ext}"), dpi=150, bbox_inches="tight",
                    pad_inches=0.03)
    plt.close(fig)


def frame(ax, rows):
    """The frame of the scatter: per replayed path, the runtime of H-Marco (x) against that of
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


def runtimes_wait(rows, outdir, name="replays_runtimes_wait"):
    """The runtime of IH-Marco against that of H-Marco on each replayed path, coloured by
    IH-Marco's mean wait per step: its runtime over the steps it took (for a replay that timed
    out, the time spent on the step it did not get to is included)."""
    def wait(r):
        return num(r, "ih_runtime_s") / num(r, "ih_steps")

    rs = sorted(rows, key=wait)         # the slowest on top
    with plt.rc_context(ON_WHITE):
        fig, ax = plt.subplots(figsize=(4.9, 4.3))
        lines, names = frame(ax, rows)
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
        save(fig, outdir, name)


def main(src="analysis/replays.csv"):
    with open(src, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    outdir = os.path.join(os.path.dirname(os.path.abspath(src)), "figures")
    os.makedirs(outdir, exist_ok=True)
    runtimes_wait(rows, outdir)
    print("figure written to", outdir)


if __name__ == "__main__":
    main(*sys.argv[1:])

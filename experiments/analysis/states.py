"""How the primitive constraints move between open, pruned (in the background) and relaxed during
one run of a hierarchical strategy: per step, the share of primitive constraints in each state
(left), and the state of every constraint under its place in the hierarchy (right). A backtrack
is a white line on the left.

Two parts, so that the figures need only matplotlib and the data file, like plots.py:
- extract (needs the experiments' Python): replay the trace of a Hierarch-Greedy or
  Hierarch-Cautious run of the sweep with the state functions, check every step against its
  record, and write the state of every constraint after every step to
  analysis/states/<family>_<instance>_<scenario>.json;
- plot (needs matplotlib): draw analysis/figures/states_<family>_<instance>_<scenario>.png and .pdf
  from such a file.

Usage, from the experiments folder:
    python analysis/states.py extract results/sweep.jsonl hierarch-greedy/nurse/3/19 hierarch-greedy/thesis/3/9
    python analysis/states.py plot analysis/states/nurse_3_19.json analysis/states/thesis_3_9.json
"""
import gzip
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = {"hierarch-greedy": "Hierarch-Greedy", "hierarch-cautious": "Hierarch-Cautious"}
COL = {"O": "#2a78d6", "P": "#eb6834", "R": "#1baf7a"}
NAME = {"O": "open", "P": "pruned", "R": "relaxed"}
INK, MUTED, GRID, SURF = "#0b0b0b", "#6f6d66", "#d9d8d1", "#ffffff"


def extract(results, keys):
    sys.path.insert(0, os.path.dirname(HERE))
    import ihexp  # noqa: F401  (before cpmpy: the CPMpy of this repository)
    from cpmpy.tools.explain.hierarchical import commit, explore, initial_state, prune
    from ihexp.instance import load_instance
    records = {}
    with open(results, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["key"] in keys:
                records[r["key"]] = r
    os.makedirs(os.path.join(HERE, "states"), exist_ok=True)
    for key in keys:
        r = records[key]
        assert r["config"] in NAMES and r["finished"], key
        h = load_instance(r["family"], r["instance"]).hierarchy
        with gzip.open(r["trace"], "rt", encoding="utf-8") as t:
            events = [e for e in json.load(t)["events"] if e[0] == "step"]
        assert len(events) == len(r["steps"]), key

        def snap(st):
            rel, bg = h.mask_of(st.relaxed), h.mask_of(st.background)
            return "".join("R" if rel >> i & 1 else "P" if bg >> i & 1 else "O" for i in range(len(h.leaves)))

        st, stack, states, types = initial_state(h), [], [], []
        states.append(snap(st))
        for (_, kind, arg, *_), rec in zip(events, r["steps"]):
            assert kind == rec["type"], key
            if kind == "explore":
                st = explore(h, st, arg[0])
            elif kind == "commit":
                stack.append(st)
                st = commit(h, st, frozenset(arg))
            elif kind == "prune":
                st = prune(st, frozenset(arg))
            elif kind == "backtrack":
                st = stack.pop()
            else:
                raise AssertionError(f"{key}: unexpected step {kind}")
            got = (h.mask_of(st.relaxed).bit_count(), h.mask_of(st.background).bit_count())
            assert got == (rec["relaxed"], rec["background"]), (key, len(states))
            states.append(snap(st))
            types.append(kind)
        assert "O" not in states[-1], f"{key}: the run ends with constraints open"
        tree = [{"parent": h.parent[v], "depth": h.depth[v], "name": h.name[v]} for v in range(len(h.node))]
        name = f"{r['family']}_{r['instance']}_{r['scenario']}"
        with open(os.path.join(HERE, "states", name + ".json"), "w", encoding="utf-8") as f:
            json.dump({"key": key, "method": NAMES[r["config"]],
                       "title": f"{r['family']}/{r['instance']}, scenario {r['scenario']}", "bin": r["bin"],
                       "counts": r["counts"], "states": states, "types": types, "leaves": h.leaves,
                       "tree": tree}, f)
        print(f"{key}: {len(types)} steps, {len(h.leaves)} constraints -> analysis/states/{name}.json")


def anc(v, tree):
    while tree[v]["parent"] != 0:
        v = tree[v]["parent"]
    return v


def draw(path, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Patch
    plt.rcParams.update({"font.size": 8, "axes.edgecolor": GRID, "axes.labelcolor": INK, "xtick.color": MUTED,
                         "ytick.color": MUTED, "figure.facecolor": SURF, "axes.facecolor": SURF})
    d = json.load(open(path))
    S, n = d["states"], len(d["leaves"])
    steps = range(len(S))
    c = d["counts"]
    title = (f"{d['title']} (bin {d['bin']}): {len(S) - 1} steps: {c['explore']} explore, "
             f"{c['commit']} commit, {c['backtrack']} backtrack, {c['prune']} prune")
    fig = plt.figure(figsize=(11, 4.2))
    gs = fig.add_gridspec(1, 3, width_ratios=[1.15, 0.45, 1.0], wspace=0.02)
    # left: stacked shares
    ax = fig.add_subplot(gs[0])
    shares = {k: [100 * s.count(k) / n for s in S] for k in "ORP"}
    bottom = [0] * len(S)
    for k in "RPO":
        top = [b + v for b, v in zip(bottom, shares[k])]
        ax.fill_between(list(steps) + [len(S)], bottom + bottom[-1:], top + top[-1:], step="post",
                        color=COL[k], lw=0)
        bottom = top
    ax.set_xlim(0, len(S)); ax.set_ylim(0, 100)
    ax.set_xlabel("step"); ax.set_ylabel("% of primitive constraints")
    for i, t in enumerate(d["types"], 1):
        if t == "backtrack":
            ax.axvline(i, color="white", lw=0.6, alpha=0.8)
    ax.set_xlabel("state after step")
    ax.set_title("share per state", loc="left", fontsize=8, color=MUTED)
    # middle: dendrogram, root left, leaves right
    tree = d["tree"]
    leaf_row = {v: i for i, v in enumerate(d["leaves"])}
    kids = {}
    for v, t in enumerate(tree):
        if v: kids.setdefault(t["parent"], []).append(v)
    y = {}
    def place(v):
        if v in leaf_row: y[v] = leaf_row[v]
        else: y[v] = sum(place(k) for k in kids[v]) / len(kids[v])
        return y[v]
    place(0)
    maxd = max(t["depth"] for t in tree)
    dn = fig.add_subplot(gs[1])
    x = lambda v: maxd if v in leaf_row else tree[v]["depth"]
    for v in range(1, len(tree)):
        p = tree[v]["parent"]
        dn.plot([x(p), x(v)], [y[v], y[v]], color=MUTED, lw=0.4)
    for p, ks in kids.items():
        if p and len(ks) > 1:
            dn.plot([x(p), x(p)], [min(y[k] for k in ks), max(y[k] for k in ks)], color=MUTED, lw=0.4)
    for k in kids[0]:
        dn.text(x(k) - 0.15, y[k], tree[k]["name"], ha="right", va="center", fontsize=7, color=INK)
    dn.set_xlim(-maxd * 0.9 - 2, maxd + 0.3); dn.set_ylim(n - 0.5, -0.5); dn.axis("off")
    # right: raster
    rs = fig.add_subplot(gs[2], sharey=dn)
    grid = [[{"O": 0, "P": 1, "R": 2}[S[t][i]] for t in steps] for i in range(n)]
    rs.imshow(grid, aspect="auto", interpolation="nearest", cmap=ListedColormap([COL[k] for k in "OPR"]),
              vmin=0, vmax=2, extent=(0, len(S), n - 0.5, -0.5))
    firsts = sorted(min(leaf_row[l] for l in d["leaves"] if anc(l, tree) == k) for k in kids[0])
    for r0 in firsts[1:]:
        rs.axhline(r0 - 0.5, color="white", lw=1.2)
    rs.set_xlabel("state after step"); rs.tick_params(axis="y", left=False, labelleft=False)
    rs.set_title("state per constraint", loc="left", fontsize=8, color=MUTED)
    fig.legend([Patch(color=COL[k]) for k in "OPR"], [NAME[k] for k in "OPR"], loc="lower center", ncol=3,
               frameon=False, bbox_to_anchor=(0.5, -0.02))
    fig.suptitle(f"{d['method']} on " + title, x=0.06, ha="left", fontsize=9, color=INK)
    fig.subplots_adjust(left=0.06, right=0.99, top=0.86, bottom=0.2)
    for ext in ("png", "pdf"):
        fig.savefig(f"{out}.{ext}", dpi=170)


def main():
    if sys.argv[1] == "extract":
        extract(sys.argv[2], sys.argv[3:])
    elif sys.argv[1] == "plot":
        os.makedirs(os.path.join(HERE, "figures"), exist_ok=True)
        for p in sys.argv[2:]:
            out = os.path.join(HERE, "figures", "states_" + os.path.basename(p)[:-5])
            draw(p, out)
            print("written:", out + ".png, .pdf")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()

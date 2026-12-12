# Experiments: Interactive Hierarchical Explanations in Constraint Solving

Code to run the experiments of the paper. A simulated user repairs an unsatisfiable constraint
problem with Flat or the hierarchical method, and the runs record which steps the user takes, how
many judgements they make, and how long they wait for the computation.

| Configuration | Method | Enumeration | Strategy | User acts |
|---|---|---|---|---|
| `flat` | Flat (MCS enumeration over the primitive constraints) | – | – | – |
| `full` | Hierarchical, IH-Marco | Full | Hierarch | on the fly |
| `partial` | Hierarchical, IH-Marco | Partial (n = 100) | Hierarch | on the fly |
| `q3-ih` | Hierarchical, IH-Marco | Full | the steps of a source run | after each round |
| `q3-h` | Hierarchical, H-Marco | Full | the steps of a source run | after each round |
| `full-premature` | Hierarchical, IH-Marco | Full | Hierarch-Premature | on the fly |
| `partial-premature` | Hierarchical, IH-Marco | Partial (n = 100) | Hierarch-Premature | on the fly |

Hierarch commits only to GMCSes that contain a primitive constraint; Hierarch-Premature also
commits to GMCSes made of groups only (see `ihexp/hierarch.py`). `flat` and `full` are the main
runs: 270 scenarios × δ ∈ {1, 0.5, 0.25}, 1,620 runs. `q3-ih` and `q3-h` compare IH-Marco with
H-Marco (Q3) on the same paths: each replays the steps of a finished hierarchical run, its
*source* (by default the `full-cost` runs of the full suite), and completes every round before
taking the next step (`ihexp/replay.py`). No user is simulated: the decisions are the source's,
so a replay is reproducible from the source's trace alone. No sweep runs `partial` or the two
Hierarch-Premature
configurations; run them one at a time with `one`. `flat-cost` and `full-cost` are `flat` and
`full` with the cost setting of the user (`ihexp/user.py`): every judgement succeeds and costs
δ^k, with δ ≥ 1 the cost of a level of missing context. `full-cost-u50` is `full-cost` with a
stricter commit rule: at least half of the groups of the GMCS must be single constraints.
`full-cost-noleft` is another one, exploratory: no commit while a shown group outside the GMCS
is known to be acceptable (the user explores it first). The
full suite (`suite.py`) runs these three on all 270 scenarios, 810 runs: in the cost setting the
user's steps do not depend on δ, so one run per scenario gives the cost for every δ. Every run
has a time limit of 600 s. `naive` is naive MCS enumeration, the worst case (`ihexp/flat.py`):
the user recognises a suitable repair only when shown it in full, so the MCSes come one at a
time, in the order of Flat's MARCO but with nothing pruned, until M* appears; each MCS shown is
one decision, and the user judges no single constraint. No sweep runs it yet.

## Code

The enumeration is CPMpy's, from this repository (`../cpmpy/tools/explain/`):

- `marco.py`: MARCO, also as an object (`MARCO`) that returns one explanation at a time, with a
  time limit and soft constraints to keep. Flat uses it on the primitive constraints, with the
  pruned constraints kept;
- `hierarchical.py`: constraint hierarchies (`ConstraintNode`, `Hierarchy`), abstraction states
  and the steps that change them;
- `hmarco.py`: H-Marco, which runs MARCO from scratch in every state, on the open groups;
- `ihmarco.py`: IH-Marco, which keeps its solvers and what it found while the state changes.

`ihexp/` holds what is specific to the experiments: the benchmarks' loader, the simulated user,
the strategies, the records and the runner (see the docstring of `ihexp/__init__.py`). It checks
at import that it runs on the CPMpy of this repository, not on an installed copy.

## Setup

Python 3.10 or later. From this folder:

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt     # .venv/bin/python on Linux
```

This installs Exact 2.2.1, both the satisfiability solver and the map solver, and the
dependencies of CPMpy, but not CPMpy itself: `ihexp` puts the root of this repository first on
the path.

## Running

From this folder:

```
python -m ihexp.run main --workers 4                # main runs  -> results/main.jsonl
python -m ihexp.run q3 --source results/suite.jsonl --workers 4   # Q3 runs -> results/q3.jsonl
python -m ihexp.run check main                      # every main run recorded, with counts and PAR2?
python -m ihexp.run check-q3                        # replays true to their sources, same screens?
python -m ihexp.run rerun results/main_traces/partial_0.5_nurse_2_0.json.gz   # reproduce a run
python -m ihexp.run show results/q3_traces/q3-ih_2_nurse_1_0.json.gz          # read a trace
python -m ihexp.run one partial/0.5/nurse/2/0       # one run, printed as JSON
```

`q3` replays every finished run of `--config` (default `full-cost`) in the output file of
`--source`, with both algorithms: 2 × 262 replays for the full suite of 2026-12-08. The key of a
replay is that of its source with the configuration replaced (`q3-ih/2/nurse/1/0` replays
`full-cost/2/nurse/1/0`); its record and trace name the source's trace (`source`), relative to
this folder. To replay one run: `one q3-ih/2/nurse/1/0 --source <its source's trace>`.

Each run executes in its own subprocess with `PYTHONHASHSEED=0`. Results are appended to the
output file one JSON line per run, as soon as the run is over, and runs already in the file are
skipped, so an interrupted sweep resumes when the same command is run again. Runs are
single-threaded; with several workers, keep the number of workers below the number of physical
cores, since runtimes are reported.

A run key reads `config/delta/family/instance/scenario`, where `scenario` is the scenario's
`seed` in `oracles.json`.

The full suite, from this folder:

```
python suite.py sanity results/sanity.jsonl 8             # 9 quick runs first
python suite.py run 0 3 results/suite-shard0.jsonl 8      # shard 0 of 3 (one per machine), 8 workers
python suite.py check results/suite-shard0.jsonl results/suite-shard1.jsonl results/suite-shard2.jsonl
python suite_csv.py results/suite.jsonl analysis/suite-20261208.csv
python analysis/aggregate.py analysis/suite-20261208.csv analysis/aggregates.md
python analysis/table1.py analysis/suite-20261208.csv     # Table 1 of the paper, as LaTeX
python q3_csv.py results/q3.jsonl results/suite.jsonl analysis/q3-20261208.csv
python analysis/plots.py analysis/suite-20261208.csv analysis/q3-20261208.csv
```

The latent-MCS runs (see below), from this folder:

```
python -m ihexp.run latent --workers 8              # 1,080 runs -> results/latent.jsonl
python -m ihexp.run check latent                    # every latent run recorded, with counts and PAR2?
python latent_report.py                             # the report of the latent runs, checked against their traces
python -m ihexp.run q3 --source results/latent.jsonl --config latent-hierarchical --out results/latent-q3.jsonl --workers 4
python -m ihexp.run check-q3 results/latent-q3.jsonl   # Q3 on the latent paths: replays true to their sources?
```

`check` merges the shards into `results/suite.jsonl` and checks all 810 runs. `suite_csv.py`
checks again that every run has all its metrics, timed out or not, and writes one row per
scenario (its docstring lists the columns). `analysis/aggregate.py` computes the tables from that
CSV alone, with the standard library. `q3_csv.py` does the same for the Q3 replays of the suite
(`python -m ihexp.run q3 --source results/suite.jsonl`), with one row per path.

## Latent MCSes

`benchmarks-latent-mcs/` holds a second set of 270 scenarios, with the same instances, slots
(seeds) and bins. In each, the user accepts any of K = 5 target repairs, MCSes of the instance,
and nothing else; other MCSes inside the union of the targets (*mixtures*) are not acceptable.
The targets overlap: they lie inside one core of at most 10, 20 or 30 constraints for the bins
≤5, 6–10 and 11–15. `sample_multi.py` sampled them (see its docstring, and
`benchmarks-latent-mcs/provenance.json`): an MCS M of the slot's bin, a core of M and MCSes that
swap one of M's constraints for constraints that conflict with it, and as targets M and the
first four other MCSes in the core that are not below the bin. Only the smallest target has to
be in the bin.

The user (`ihexp/latent.py`) finds a node acceptable iff some constraint below it belongs to a
target that is still *alive*: one that holds every relaxed constraint and none in the
background. There are four configurations, all at δ = 1 and, but for Naive, in the cost
setting, so that the cost of a run is its number of judgements:

| Configuration | Method | The user accepts |
|---|---|---|
| `latent-naive` | naive MCS enumeration: one full repair at a time, nothing judged or pruned | the first target shown |
| `latent-flat` | Flat: the user judges the listed constraints, and prunes those known to be unacceptable | a listed MCS that is a target |
| `latent-hierarchical` | Hierarch, unchanged (IH-Marco, Full rounds, on the fly) | a final repair that is a target; otherwise she backtracks |
| `latent-joint` | Hierarch, but committing only to a GMCS that one alive target fits | a final repair, always a target |

In `latent-hierarchical`, the items of a GMCS can each be acceptable through different targets,
so a commit can complete a mixture; the user then sees the whole repair, rejects it, and
backtracks, which makes that commit a dead end. The record of a latent run has no `m_size`
(null), but `target_sizes`, the sizes of the scenario's targets, and `target`, the index of the
target it ended on (null if it did not finish).

`latent_report.py` reads the records and traces of the latent runs and prints the report: runs,
PAR2 and judgements (primitive-level and group-level), explores and prunes, the targets
reached, and the mixtures each method met. It replays every hierarchical trace and checks it
against its record first (its docstring defines every measure).

Q3 on these scenarios (`latent-q3-ih`, `latent-q3-h`) replays the path of every finished
`latent-hierarchical` run with IH-Marco and with H-Marco, completing the enumeration of every
state before each step, as Q3 does (`ihexp/replay.py`, `latent.LatentReplay`). The path ends
with a target, and each of its backtracks undoes a commit after which no target was alive.
Its per-path CSV (`q3_csv.py`, as for the suite) is `analysis/latent-q3-20261211.csv`, and
`python analysis/plots.py --latent-q3 analysis/latent-q3-20261211.csv` draws its scatter
(`analysis/figures/latent_q3_runtimes_wait`).

## Every run is counted

Every run gets its record, with the counts of every step type and its PAR2 time, however it
ends. Its `status` says how:

- `finished`: the user found the repair, M\*;
- `timeout`: the run reached the time limit;
- `error`: an exception, such as a failed assertion (a bug);
- `killed`: the subprocess was still running 600 s after the time limit, and was killed;
- `crashed`: the subprocess ended without reporting.

A run that reaches its time limit stops itself and reports, with the counts of the steps it
took. An exception inside a run is caught and reported the same way. A subprocess that is killed,
or dies, cannot report, so every run also writes a *journal* next to its trace file while it
goes: every event, one JSON line each, flushed to disk at every step. The sweep then rebuilds the
record and the trace from the journal, with the counts and step records of every step taken.
`runtime` and `user_time` are then unknown (null), and the PAR2 time is twice the time limit,
as for any run that did not finish. The journal is removed once the record is written.

Every sweep ends with `check`, which can also be run on its own (`check main`, or
`check q3 --source ...`). It checks that every run of the sweep has exactly one record, with the
counts of every step type, the judgements, a PAR2 time and a trace file; it lists the runs per configuration
and status, and reports every run that is missing, incomplete, or neither finished nor timed
out. The sweep's exit code is 1 if it finds any problem. `tests/test_runs.py` kills a run in the
middle and checks that its counts survive.

## Traces and determinism

Every run writes a trace to `<output>_traces/<key>.json.gz` (for `results/main.jsonl`:
`results/main_traces/`, with the `/` of the key replaced by `_`). It is gzipped JSON with the
key, the time limit, the status, whether the run finished, the versions of Python, CPMpy and
Exact, fingerprints of the code (`ihexp/` and this repository's CPMpy) and of the instance's
files, and every event of the run in order (node ids are preorder indices in `hierarchy.json`,
root = 0):

- `["show", kind, ids, source]`: an explanation (GMUS, GMCS, or one of Flat's MCSes) appears on
  screen, `found` by the enumeration, `carried` over by IH-Marco, or `derived` after a commit;
- `["draw", id, label, k]`: a draw of the simulated user: the label learned, or `null`, and k,
  the levels between the item and its deepest ancestor known to be acceptable;
- `["step", type, ids]`: a step, as in `steps`.

Runs are deterministic. All randomness comes from seeds derived from the key. Every loop that
feeds a solver runs in a fixed order, so nothing depends on Python's hash seed or on how sets
happen to be ordered (`tests/test_runs.py` runs the same keys under different hash seeds and
time limits, and compares the traces). Exact is deterministic and uses the time limit only to
stop. So, with the same versions of Python and Exact, only the time limit can make two
executions of a run differ: one may be cut at another point than the other. `rerun` re-executes
the runs of the given traces and checks that they reproduce them event for event, up to where a
time limit cut either execution; it also says if the versions, the code or the instance's files
differ from those of the trace.

The Q3 comparison does not even need this: a replay takes the steps of its source, so both
algorithms take the same path, whatever the order in which they find the explanations. A
replay checks every step against its complete screen before taking it: a commit must be to a
GMCS on it, an explore of a shown group, a prune must be allowed by a GMCS on it, and a backtrack
must undo the last commit; otherwise the replay fails (status `error`). `check-q3` then checks,
from the traces, that every replay took all the steps of its source (up to where a time limit
cut it), that its screen before every step held everything the source's screen showed there,
and that both algorithms showed the same complete screens. `tests/test_runs.py` also checks, by
brute force on small random instances, that the screen before every step holds every
explanation of the state, each once.

## Output

One JSON object per run:

- `key`, `config`, `delta`, `family`, `instance`, `scenario`, `bin`, `m_size` (|M\*|), and
  `seed`, the string from which the run's random streams derive;
- `status` (see above), `finished` (true for status `finished`), `time_limit` (s), `runtime`
  (s; that of a run that did not finish can exceed the time limit, since Exact can overrun it
  on a hard call), `par2` (s: the runtime if the run finished, otherwise twice the time limit),
  and `error`
  (a traceback or the reason for a kill, otherwise null). The simulated user answers instantly,
  so the runtime, the waits and the time limit exclude the time the code spends simulating the
  user's decisions (and writing the journal); that time is reported separately as `user_time`;
- `counts`: steps per type, counted as decisions: explore, commit, prune (once per pruned group,
  or per constraint in Flat), backtrack (once per commit undone), restart and continue. Flat's
  accept is its commit, and its request for the next MCS is a continue;
- `judgements`: the number of the simulated user's draws (design §4), failed ones included;
- `levels`: the number of draws per k, the levels between the item and its deepest ancestor
  known to be acceptable (`ihexp/user.py`); `cost`: in the cost setting, the cost of the draws,
  δ^k each (null otherwise);
- `relaxed`: the final relaxed constraints of a finished run (always M\*, which is asserted),
  and `success`, equal to `finished`;
- `steps`: one record per step, with its `type`, its argument `arg` (full names), `wait` (the
  computation time before the step, s), the numbers of primitive constraints `relaxed`,
  `background` and `open` after the step, and `screen`, the sizes of the GMCSes (or MCSes) on
  screen when the step was taken;
- `trace`: the path of the run's trace file (see above);
- `source`: for a Q3 replay, the path of its source's trace file.

## Layout

- `benchmarks/`: 16 instances and their 270 scenarios (`<family>/<id>/constraints.pkl`,
  `hierarchy.json`, `oracles.json`);
- `benchmarks-latent-mcs/`: the 270 latent-MCS scenarios (`<family>/<id>/oracles.json`), with
  `provenance.json` and the sampler's log; `sample_multi.py` sampled them;
- `ihexp/`: the experiments;
- `suite.py`, `suite_csv.py`, `q3_csv.py`: the full suite, its per-scenario CSV, and the per-path
  CSV of its Q3 replays;
- `latent_report.py`: the report of the latent-MCS runs;
- `analysis/`: the results of the full suite of 2026-12-08: the per-scenario CSV
  (`suite-20261208.csv`), `aggregate.py`, which computes the tables from it, and its output
  (`aggregates.md`); `table1.py`, which prints Table 1 of the paper from the same CSV, after
  checking that its columns agree with each other; the per-path CSV of the Q3 replays
  (`q3-20261208.csv`); `plots.py`, which draws the figures in `figures/` from the two CSVs (it
  needs matplotlib, which `requirements.txt` does not install); and the per-path CSV of Q3 on
  the latent-MCS scenarios of 2026-12-11 (`latent-q3-20261211.csv`), with its scatter; and
  `states.py`, which draws how the constraints move between open, pruned and relaxed during one
  latent-MCS run of Hierarch-Greedy (`latent-hierarchical`), from the states it extracts from
  the run's trace (`states/`; figures `figures/states_*`);
- `tests/`: tests of the experiments, run with `python -m pytest tests` from this folder (several
  minutes). The tests of the enumeration are CPMpy's: `../tests/test_tools_hierarchical.py`.

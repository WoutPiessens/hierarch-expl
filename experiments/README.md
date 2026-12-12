# Experiments: Interactive Hierarchical Explanations in Constraint Solving

Code to run the experiments of the paper. A simulated user repairs an unsatisfiable constraint
problem. She accepts any of five target repairs (MCSes of the instance), and nothing else. The
runs record which steps she takes, how many judgements she makes, and how long she waits for
the computation. There are two methods, with two strategies each, and the replays, which
compare IH-Marco with H-Marco on the same paths:

| Configuration | Method | Strategy |
|---|---|---|
| `flat-naive` | flat: MCS enumeration over the primitive constraints (MARCO) | one full repair at a time, nothing judged or pruned; the user accepts the first target shown |
| `flat-prune` | flat | the user judges the listed constraints, prunes those known to be unacceptable, and accepts a listed MCS that is a target |
| `hierarch-greedy` | hierarchical: GMUSes and GMCSes of an abstraction state, enumerated by IH-Marco | commit to any shown GMCS of known-acceptable groups that holds a primitive constraint; backtrack from a full repair that is not a target |
| `hierarch-cautious` | hierarchical | as `hierarch-greedy`, but commit only to a GMCS that one alive target fits |
| `ih-marco`, `h-marco` | hierarchical, with IH-Marco or H-Marco | replay the path of a finished `hierarch-greedy` run, completing the enumeration of every state before each step |

The *sweep* runs the four strategies on all 270 scenarios: 1,080 runs. The *replays* take the
path of every finished `hierarch-greedy` run of the sweep, once with each algorithm. Every run
has a time limit of 600 s.

## Scenarios

`benchmarks/` holds 16 instances of three problem classes, or families (nurse, thesis and
workforce), each with a hierarchy of its soft constraints, and 270 scenarios: 30 per family and
bin of the size of the smallest target (≤5, 6–10, 11–15). In each scenario, the five
targets lie inside one core of at most 10, 20 or 30 constraints for the three bins, so they
overlap. `sample_scenarios.py` sampled them (see its docstring, and
`benchmarks/scenarios-provenance.json`): an MCS M of the slot's bin, a core of M and MCSes that
swap one of M's constraints for constraints that conflict with it, and as targets M and the
first four other MCSes in the core that are not below the bin. The sampler reproduces the
scenarios exactly only on the platform they were sampled on (Linux, Python 3.10.12): elsewhere,
MARCO may list the MCSes inside a core in another order.

The user (`ihexp/user.py`) finds an item (a group or a primitive constraint) acceptable iff some
constraint below it belongs to a target that is still *alive*: one that holds every relaxed
constraint and none in the background. Other MCSes inside the union of the targets (*mixtures*)
are not acceptable: she recognises a target only when she sees it in full. She judges an item
the first time she sees it without knowing its label, and learns which targets lie below it.

In `hierarch-greedy`, the items of a GMCS can each be acceptable through different targets, so
a commit can complete a mixture; the user then sees the whole repair, rejects it, and
backtracks, which makes that commit a dead end. `hierarch-cautious` commits only to a GMCS of
which some alive target has a constraint in every item, while no other open item is known to
hold one of its constraints, so its repairs are always targets.

## Code

The enumeration is CPMpy's, from this repository (`../cpmpy/tools/explain/`):

- `marco.py`: MARCO, also as an object (`MARCO`) that returns one explanation at a time, with a
  time limit and soft constraints to keep. The flat method uses it on the primitive
  constraints, with the pruned constraints kept;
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
the path. The figures also need matplotlib.

## Running

From this folder:

```
python -m ihexp.run sweep --workers 8           # the 1,080 runs of the sweep -> results/sweep.jsonl
python -m ihexp.run replays --workers 4         # the replays -> results/replays.jsonl
python -m ihexp.run check sweep                 # every run recorded, with counts and PAR2?
python -m ihexp.run check replays
python -m ihexp.run check-replays               # replays true to their sources, same screens?
python -m ihexp.run rerun results/sweep_traces/hierarch-greedy_nurse_2_0.json.gz   # reproduce a run
python -m ihexp.run show results/replays_traces/ih-marco_nurse_1_0.json.gz         # read a trace
python -m ihexp.run one hierarch-greedy/nurse/2/0                                  # one run, as JSON
```

A run key reads `config/family/instance/scenario`, where `scenario` is the scenario's `seed` in
`scenarios.json`. A replay has the key of its source with the configuration replaced
(`ih-marco/nurse/1/0` replays `hierarch-greedy/nurse/1/0`); its record and trace name the
source's trace (`source`), relative to this folder. To replay one run:
`one ih-marco/nurse/1/0 --source <its source's trace>`.

Each run executes in its own subprocess with `PYTHONHASHSEED=0`. Results are appended to the
output file, one JSON line per run, as soon as the run is over, and runs already in the file are
skipped, so an interrupted sweep resumes when the same command is run again. Runs are
single-threaded; with several workers, keep the number of workers below the number of physical
cores, since runtimes are reported. The results in `analysis/` come from runs with 8 workers for
the sweep and 4 for the replays, on one Linux machine.

## Analysis

From this folder, once the runs are in `results/`:

```
python analysis/report.py           # the report of the sweep, checked against the traces
python analysis/tables.py           # the paper's two tables -> analysis/tables.tex
python analysis/replays.py          # the replays: per-path CSV -> analysis/replays.csv, and statistics
python analysis/plots.py            # their scatter -> analysis/figures/replays_runtimes_wait.png, .pdf
python analysis/states.py extract results/sweep.jsonl hierarch-greedy/nurse/3/19 hierarch-greedy/thesis/3/9
python analysis/states.py plot analysis/states/nurse_3_19.json analysis/states/thesis_3_9.json
```

- `report.py` reads every record of the sweep and its trace, replays every hierarchical trace
  with the state functions and checks it against its record, and prints: runs, PAR2 and
  judgements (primitive-level and group-level), explores and prunes, the targets reached, paired
  comparisons, the mixtures each strategy met, and the timeouts (its docstring defines every
  measure);
- `tables.py` writes the tables per bin and per problem class: the scenarios repaired, and the
  mean judgements and steps per scenario, split by item and by step type;
- `replays.py` checks the records of the replays, writes one row per path, and prints how often
  each algorithm finished, their runtimes on the paths both finished, and the waits before the
  steps, per pair of the step before and the step itself;
- `plots.py` draws the runtimes of IH-Marco against those of H-Marco, per path;
- `states.py` draws how the constraints move between open, pruned and relaxed during one run of
  a hierarchical strategy, from the states it extracts from the run's trace (`states/`).

## Every run is counted

Every run gets its record, with the counts of every step type and its PAR2 time, however it
ends. Its `status` says how:

- `finished`: the user found a repair she accepts, a target;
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

Every sweep ends with `check`, which can also be run on its own (`check sweep`, `check
replays`). It checks that every run has exactly one record, with the counts of every step type,
the judgements, a PAR2 time and a trace file; it lists the runs per configuration and status,
and reports every run that is missing, incomplete, or neither finished nor timed out. The exit
code is 1 if it finds any problem. `tests/test_runs.py` kills a run in the middle and checks
that its counts survive.

## Traces and determinism

Every run writes a trace to `<output>_traces/<key>.json.gz` (for `results/sweep.jsonl`:
`results/sweep_traces/`, with the `/` of the key replaced by `_`). It is gzipped JSON with the
key, the time limit, the status, whether the run finished, the versions of Python, CPMpy and
Exact, fingerprints of the code (`ihexp/` and this repository's CPMpy) and of the instance's
files, and every event of the run in order (node ids are preorder indices in `hierarchy.json`,
root = 0):

- `["show", kind, ids, source]`: an explanation (GMUS, GMCS, or one of the flat method's MCSes)
  appears on screen, `found` by the enumeration, `carried` over by IH-Marco, or `derived` after a
  commit;
- `["judge", id, label]`: a judgement of the simulated user, and the label it gave;
- `["step", type, ids]`: a step, as in `steps`.

Runs are deterministic. All randomness comes from seeds derived from the scenario. Every loop
that feeds a solver runs in a fixed order, so nothing depends on Python's hash seed or on how
sets happen to be ordered (`tests/test_runs.py` runs the same keys under different hash seeds and
time limits, and compares the traces). Exact is deterministic and uses the time limit only to
stop. So, on the same platform, only the time limit can make two executions of a run differ: one
may be cut at another point than the other. Another operating system or Python version can make
the solvers find explanations in another order, so compare runs made on the same platform.
`rerun` re-executes the runs of the given traces and checks that they reproduce them event for
event, up to where a time limit cut either execution; it also says if the versions, the code or
the instance's files differ from those of the trace.

The replays do not even need this: a replay takes the steps of its source, so both algorithms
take the same path, whatever the order in which they find the explanations. A replay checks
every step against its complete screen before taking it: a commit must be to a GMCS on it, an
explore of a shown group, a prune must be allowed by a GMCS on it, and a backtrack must undo
the last commit; otherwise the replay fails (status `error`). `check-replays` then checks, from
the traces, that every replay took all the steps of its source (up to where a time limit cut
it), that its screen before every step held everything the source's screen showed there, and
that both algorithms showed the same complete screens. `tests/test_methods.py` also checks, by
brute force on small random instances, that the screen before every step holds every
explanation of the state, each once.

## Output

One JSON object per run:

- `key`, `config`, `family`, `instance`, `scenario`, `bin`, `target_sizes` (the sizes of the
  scenario's targets, smallest first), and `seed`, the string from which the strategy's random
  choices derive;
- `status` (see above), `finished` (true for status `finished`), `time_limit` (s), `runtime`
  (s; that of a run that did not finish can exceed the time limit, since Exact can overrun it
  on a hard call), `par2` (s: the runtime if the run finished, otherwise twice the time limit),
  and `error` (a traceback or the reason for a kill, otherwise null). The simulated user answers
  instantly, so the runtime, the waits and the time limit exclude the time the code spends
  simulating the user's decisions (and writing the journal); that time is reported separately as
  `user_time`;
- `counts`: steps per type, counted as decisions: explore, commit, prune (once per pruned group,
  or per constraint in the flat method), backtrack (once per commit undone), and continue. The
  flat method's accept is its commit, and its request for the next MCS is a continue;
- `judgements`: the number of the simulated user's judgements;
- `relaxed`: the final relaxed constraints of a finished run, and `target`, the index of the
  target it is (null if the run did not finish);
- `steps`: one record per step, with its `type`, its argument `arg` (full names), `wait` (the
  computation time before the step, s), the numbers of primitive constraints `relaxed`,
  `background` and `open` after the step, and `screen`, the sizes of the GMCSes (or MCSes) on
  screen when the step was taken;
- `trace`: the path of the run's trace file (see above);
- `source`: for a replay, the path of its source's trace file.

## Layout

- `benchmarks/`: the 16 instances and their 270 scenarios (`<family>/<id>/constraints.pkl`,
  `hierarchy.json`, `scenarios.json`), the instances' sources (`provenance.json`), and how the
  scenarios were sampled (`scenarios-provenance.json`, `scenarios-sampling.log`);
- `sample_scenarios.py`: the sampler of the scenarios;
- `ihexp/`: the experiments;
- `analysis/`: the analysis scripts (see above) and their output for the sweep of 2026-12-10 and
  the replays of 2026-12-11, which ran before the code was cleaned up and its configurations
  renamed: the tables (`tables.tex`), the per-path CSV of the replays (`replays.csv`), the
  states of two runs (`states/`) and the figures (`figures/`);
- `tests/`: tests of the experiments, run with `python -m pytest tests` from this folder (several
  minutes). The tests of the enumeration are CPMpy's: `../tests/test_tools_hierarchical.py`.

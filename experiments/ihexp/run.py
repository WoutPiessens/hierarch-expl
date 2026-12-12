"""Running the experiments (design §8 and §10).

Usage, from the folder `experiments`:

    python -m ihexp.run main [--out results/main.jsonl] [--workers N]
    python -m ihexp.run q3 --source OUT [--config full-cost] [--out results/q3.jsonl] [--workers N]
    python -m ihexp.run latent [--out results/latent.jsonl] [--workers N]
    python -m ihexp.run q3 --source results/latent.jsonl --config latent-hierarchical
                           --out results/latent-q3.jsonl [--workers N]
    python -m ihexp.run check main [--out results/main.jsonl]
    python -m ihexp.run check q3 --source OUT [--config full-cost] [--out results/q3.jsonl]
    python -m ihexp.run check latent [--out results/latent.jsonl]
    python -m ihexp.run check-q3 [results/q3.jsonl]
    python -m ihexp.run rerun TRACE [TRACE ...]
    python -m ihexp.run show TRACE
    python -m ihexp.run one KEY [--trace PATH] [--time-limit SECONDS] [--source TRACE]

`main` runs Flat and Hierarch (`full`: IH-Marco with Full enumeration, the Hierarch strategy,
and a user who acts on the fly) on all 270 scenarios for each δ in {1, 0.5, 0.25}: 1,620 runs.
`q3` replays the path of every finished run of a hierarchical configuration (`--config`) in the
output file of another sweep (`--source`, such as results/suite.jsonl), once with IH-Marco
(`q3-ih`) and once with H-Marco (`q3-h`), completing every round before each step
(`replay.py`). `check-q3` checks that every replay took the steps of its source, with complete
screens that hold what the source's screens showed, and that both algorithms showed the same
screens. `show` prints a trace with the names of the nodes. No sweep
of this module runs Partial (`partial`), Hierarch-Premature (`full-premature`,
`partial-premature`), or the cost setting of the user (`flat-cost`, `full-cost`, see `user.py`;
`suite.py` runs it), in which δ ≥ 1 is the cost of a level of missing context and the record's
`cost` is the cost of the user's judgements, or naive MCS enumeration (`naive`, `flat.py`), the
worst case, in which the user makes no judgements and reads one full repair per decision.

`latent` runs the four latent-MCS configurations (`latent.py`: the user accepts any of 5 target
repairs, and nothing else) on the 270 scenarios of `benchmarks-latent-mcs/`, in the cost setting
at δ = 1, so that the cost of a run is its number of judgements: 1,080 runs. The record of such a
run says which target it ended on (`target`, an index into the scenario's targets). With
`--config latent-hierarchical`, `q3` replays the paths of that sweep's finished Hierarchical runs
(`latent-q3-ih`, `latent-q3-h`; `latent.LatentReplay`), largest bin first.

Every run executes in its own subprocess (`one KEY`), with PYTHONHASHSEED fixed. A run key
reads `config/delta/family/instance/scenario`; a Q3 replay has the key of its source with the
configuration replaced, and also needs the source's trace (`--source`).

Every run yields one record, whatever happens to it, appended as one JSON line to the output
file as soon as it is in. Its `status` says how the run ended:

- "finished": the user found the repair, M*;
- "timeout": the run reached its time limit;
- "error": an exception, such as a failed assertion (a bug);
- "killed": the subprocess was still running KILL_MARGIN seconds after the time limit;
- "crashed": the subprocess ended without reporting.

Whatever the status, the record holds the counts of every step type (`counts`), the number of
the user's judgements (`judgements`: draws, failed ones included), the step records of every
step the run took, and its PAR2 time (`par2`): the runtime if the run finished, else twice the
time limit. For the last two statuses, the subprocess cannot report,
so the record is rebuilt from the run's journal, which the run writes as it goes and flushes at
every step (`record.py`); `runtime` and `user_time` are then unknown (null). Runs already in
the output file are skipped, so an interrupted sweep resumes when the same command is run
again. Every sweep ends with `check`, which checks that every run of the sweep has its record,
with counts, a PAR2 time and a trace, and lists the runs that did not finish or reach the time
limit.

Every run also writes its trace (record.py): a gzipped JSON file in the directory `<out>_traces`
next to the output file (for results/main.jsonl: results/main_traces/), named after the key,
with "/" replaced by "_". The trace holds every event of the run in order (what the screen
showed, the user's draws, the steps), the time limit, the status, and the versions and code
that ran it; the trace of a Q3 replay also names its source's trace (`source`). Runs are
deterministic: nothing depends on timing except where the time limit cuts a run, and nothing
depends on Python's hash seed. `rerun` re-executes the runs of the given trace files and checks
that they reproduce their traces.
"""
import argparse
import gzip
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import traceback
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from importlib.metadata import version
from pathlib import Path

import cpmpy

from . import REPO
from .clock import Clock
from .instance import BENCHMARKS, load_instance, load_scenario_index
from .record import STEP_TYPES, counts, read_journal

TIME_LIMIT = 600           # seconds of computation per run (design §8)
PAR = 2                    # PAR2: an unfinished run counts as PAR times the time limit
# A run's subprocess is killed if it is still alive this long after the time limit. This only
# guards against hangs: the time limit excludes loading the instance and simulating the user,
# so a healthy run can outlive it a little.
KILL_MARGIN = 600
N = 100                    # Partial: explanations per round, and per "continue" (design §8)
MAIN_DELTAS = (1, 0.5, 0.25)
ROOT = Path(__file__).resolve().parent.parent

# Configurations. "flat" ignores the hierarchical options. The hierarchical ones use the
# Hierarch strategy, which commits only to GMCSes that contain a primitive constraint; the
# "-premature" ones use Hierarch-Premature, which also commits to GMCSes made of groups only.
CONFIGS = {
    "flat":    dict(method="flat"),
    "full":    dict(method="hierarch", partial=False, algorithm="ih"),
    "partial": dict(method="hierarch", partial=True, algorithm="ih"),
    # Q3 (replay.py): the path of a hierarchical run (its trace, the source), replayed with
    # complete rounds, with IH-Marco or H-Marco.
    "q3-ih":   dict(method="replay", algorithm="ih"),
    "q3-h":    dict(method="replay", algorithm="h"),
    "full-premature":    dict(method="hierarch", partial=False, algorithm="ih", premature=True),
    "partial-premature": dict(method="hierarch", partial=True, algorithm="ih", premature=True),
    # The cost setting of the user (user.py): every draw succeeds, and costs δ^k.
    "flat-cost": dict(method="flat", cost=True),
    "full-cost": dict(method="hierarch", partial=False, algorithm="ih", cost=True),
    # Exploratory, stricter commit rules for Hierarch (hierarch.py), in the cost setting.
    "full-cost-u50":    dict(method="hierarch", partial=False, algorithm="ih", cost=True,
                             unary_share=0.5),
    "full-cost-u100":   dict(method="hierarch", partial=False, algorithm="ih", cost=True,
                             unary_share=1.0),
    "full-cost-forced": dict(method="hierarch", partial=False, algorithm="ih", cost=True,
                             forced=True),
    "full-cost-noleft": dict(method="hierarch", partial=False, algorithm="ih", cost=True,
                             no_leftovers=True),
    # Naive MCS enumeration (flat.py), the worst case: one full repair at a time, nothing
    # pruned, no judgements of single constraints; δ plays no role.
    "naive": dict(method="naive"),
    # Latent MCSes (latent.py): the user accepts any of the scenario's targets, and nothing
    # else; scenarios from benchmarks-latent-mcs/. Naive and Flat accept a full repair only if
    # it is a target; Hierarchical is Hierarch, with a final check of the repair (a backtrack
    # if it is not a target); Hierarchical-joint commits only to GMCSes that one target fits.
    "latent-naive":        dict(method="latent-naive"),
    "latent-flat":         dict(method="latent-flat", cost=True),
    "latent-hierarchical": dict(method="latent-hierarch", partial=False, algorithm="ih",
                                cost=True),
    "latent-joint":        dict(method="latent-hierarch", partial=False, algorithm="ih",
                                cost=True, joint=True),
    # Q3 on the latent-MCS scenarios: the path of a Hierarchical run, replayed as in Q3.
    "latent-q3-ih": dict(method="latent-replay", algorithm="ih"),
    "latent-q3-h":  dict(method="latent-replay", algorithm="h"),
}
MAIN_CONFIGS = ("flat", "full")
Q3_CONFIGS = ("q3-ih", "q3-h")
LATENT_CONFIGS = ("latent-naive", "latent-flat", "latent-hierarchical", "latent-joint")
LATENT_Q3_CONFIGS = ("latent-q3-ih", "latent-q3-h")
STATUSES = ("finished", "timeout", "error", "killed", "crashed")


def is_latent(config):
    return CONFIGS[config]["method"].startswith("latent-")


def make_key(config, delta, family, number, seed):
    return f"{config}/{delta:g}/{family}/{number}/{seed}"


def parse_key(key):
    config, delta, family, number, seed = key.split("/")
    return config, float(delta), family, int(number), int(seed)


def keys_for(configs, deltas):
    """All run keys for the given configurations and values of δ, in a fixed order."""
    return [make_key(config, delta, fam, num, seed)
            for delta in deltas
            for fam, num, seed, _bin, _size in load_scenario_index()
            for config in configs]


def latent_index():
    """The latent-MCS scenarios, largest bin first, so that the slowest runs start first."""
    from .latent import load_latent_index
    bins = ("11-15", "6-10", "<=5")
    return sorted(load_latent_index(), key=lambda s: (bins.index(s[3]), s[0], s[1], s[2]))


def latent_keys():
    """The runs of the `latent` sweep: every latent-MCS configuration on every latent-MCS
    scenario, at δ = 1."""
    return [make_key(config, 1, fam, num, seed)
            for fam, num, seed, _bin, _sizes in latent_index() for config in LATENT_CONFIGS]


def q3_runs(source_out, config="full-cost"):
    """The Q3 runs: a replay with each algorithm of every finished run of `config` in the
    output file `source_out` of another sweep. Returns their keys, in a fixed order, and the
    source trace of each key, as its record names it: relative to this folder (the experiments
    folder), where the sweeps run. For a latent-MCS configuration (`latent-hierarchical`), the
    replays are `latent-q3-ih` and `latent-q3-h`, largest bin first."""
    finished = {(r["family"], r["instance"], r["scenario"]): r
                for r in read_records(source_out)[0].values()
                if r["config"] == config and r["finished"]}
    configs, index = ((LATENT_Q3_CONFIGS, latent_index()) if is_latent(config)
                      else (Q3_CONFIGS, load_scenario_index()))
    keys, sources = [], {}
    for fam, num, seed, _bin, _size in index:
        r = finished.get((fam, num, seed))
        for q3 in (configs if r else ()):
            key = make_key(q3, r["delta"], fam, num, seed)
            keys.append(key)
            sources[key] = r["trace"]
    return keys, sources


# -- the record of a run ----------------------------------------------------------------------

_SCENARIOS = None
_LATENT = None


def base_record(key):
    """The fields of a run's record that follow from its key. A latent-MCS run has no M*: its
    `m_size` is null, `target_sizes` lists the sizes of the targets, and `target` will say
    which target it ended on."""
    global _SCENARIOS, _LATENT
    config, delta, family, number, seed = parse_key(key)
    if is_latent(config):
        if _LATENT is None:
            from .latent import load_latent_index
            _LATENT = {(f, n, s): (b, sizes) for f, n, s, b, sizes in load_latent_index()}
        bin_, sizes = _LATENT[family, number, seed]
        extra = {"m_size": None, "target_sizes": sizes, "target": None}
    else:
        if _SCENARIOS is None:
            _SCENARIOS = {(f, n, s): (b, size) for f, n, s, b, size in load_scenario_index()}
        bin_, m_size = _SCENARIOS[family, number, seed]
        extra = {"m_size": m_size}
    # All random streams of a run derive from `seed`, so every configuration and every δ sees
    # the same seeds.
    return {"key": key, "config": config, "delta": delta,
            "family": family, "instance": number, "scenario": seed,
            "bin": bin_, **extra, "seed": f"{family}/{number}/{seed}"}


def complete(record, status, time_limit, steps, events, *, runtime=None, user_time=None,
             relaxed=None, error=None):
    """Add how the run ended to its record, with its counts, its judgements and its PAR2
    time."""
    finished = status == "finished"
    draws = [e for e in events if e[0] == "draw"]
    levels = Counter(e[3] for e in draws)
    record.update({
        "status": status,
        "finished": finished,
        "success": finished,         # a finished run always relaxes M* (asserted)
        "time_limit": time_limit,
        "runtime": None if runtime is None else round(runtime, 3),
        "par2": round(runtime, 3) if finished else PAR * time_limit,
        # Time spent simulating the user's decisions, excluded from the runtime (clock.py).
        "user_time": None if user_time is None else round(user_time, 3),
        "counts": counts(steps),
        # The user's draws (design §4), failed ones included, and their number per k (user.py).
        "judgements": len(draws),
        "levels": {str(k): levels[k] for k in sorted(levels)},
        # In the cost setting, the cost of the draws: δ^k each.
        "cost": (sum(n * record["delta"] ** k for k, n in levels.items())
                 if CONFIGS.get(record.get("config"), {}).get("cost") else None),
        "relaxed": relaxed,          # the final relaxed set, if finished
        "steps": steps,
        "error": error,
    })
    return record


def make_trace(key, time_limit, status, events, source=None):
    config, _delta, family, number, _seed = parse_key(key)
    trace = {"key": key, "time_limit": time_limit, "status": status,
             "finished": status == "finished", "environment": environment(),
             "data": data_fingerprint(family, number, is_latent(config)), "events": events}
    if source is not None:
        trace["source"] = str(source)
    return trace


def source_path(trace, inst, scenario):
    """The path (steps as (type, node ids)) in the trace of a hierarchical run on `scenario`,
    for a Q3 replay."""
    config, _delta, family, number, seed = parse_key(trace["key"])
    assert CONFIGS[config]["method"] in ("hierarch", "latent-hierarch"), \
        f"not a hierarchical run: {trace['key']}"
    assert (family, number, seed) == (inst.family, inst.number, scenario.seed), \
        f"the source runs another scenario: {trace['key']}"
    return [(e[1], e[2]) for e in trace["events"] if e[0] == "step"]


# -- one run ----------------------------------------------------------------------------------

def run_one(key, time_limit=TIME_LIMIT, journal=None, source=None):
    """Run one configuration on one scenario and return its record (design §9), with its trace
    under "trace". `journal`: an open text file for the run's journal (`record.py`), or None.
    `source`: for a Q3 replay, the trace file of the run whose path it replays.

    Never raises: the record holds the counts and the step records of every step taken,
    and the PAR2 time, also when the run reaches the time limit (status "timeout") or fails
    with an exception (status "error", with the traceback under "error")."""
    from .flat import Flat, Naive
    from .hierarch import Hierarch
    from .latent import (LatentFlat, LatentHierarch, LatentNaive, LatentReplay,
                         load_latent_scenario)
    from .replay import Replay

    record = base_record(key)
    config, delta, family, number, seed = parse_key(key)
    options = CONFIGS[config]
    latent = is_latent(config)
    # The methods that list full repairs (MCSes) rather than navigate the hierarchy.
    flat = {"flat": Flat, "naive": Naive, "latent-flat": LatentFlat,
            "latent-naive": LatentNaive}.get(options["method"])
    replay = {"replay": Replay, "latent-replay": LatentReplay}.get(options["method"])
    if replay is not None:
        record["source"] = None if source is None else str(source)
    method = clock = None
    error = None
    try:
        inst = load_instance(family, number)
        scenario = load_latent_scenario(inst, seed) if latent else inst.scenario(seed)
        if replay is not None:
            assert source is not None, "a Q3 replay needs the trace of its source"
            path = source_path(read_trace(source), inst, scenario)
        clock = Clock(time_limit)  # starts after loading: runtime is the methods' computation
        if flat is not None:
            method = flat(inst, scenario, delta, seed=record["seed"], clock=clock,
                          journal=journal, cost=options.get("cost", False))
        elif replay is not None:
            method = replay(inst, scenario, path, algorithm=options["algorithm"], clock=clock,
                            journal=journal)
        else:
            hierarch, extra = ((LatentHierarch, {"joint": options.get("joint", False)})
                               if latent else (Hierarch, {}))
            method = hierarch(inst, scenario, delta, partial=options["partial"],
                              algorithm=options["algorithm"], seed=record["seed"], clock=clock,
                              n=N, premature=options.get("premature", False), journal=journal,
                              cost=options.get("cost", False),
                              unary_share=options.get("unary_share", 0.0),
                              forced=options.get("forced", False),
                              no_leftovers=options.get("no_leftovers", False), **extra)
        method.run()
        status = "finished"
    except TimeoutError:
        status = "timeout"
    except Exception:          # an assertion or a bug: record it with the counts so far
        status, error = "error", traceback.format_exc()

    rec = method.rec if method is not None else None
    relaxed = None
    if status == "finished":
        final = method.relaxed if flat is not None else method.state.relaxed
        relaxed = inst.hierarchy.names(final)
        if latent:
            record["target"] = scenario.targets.index(final)    # a finished run ends on one
    complete(record, status, time_limit, rec.steps if rec else [], rec.events if rec else [],
             runtime=clock.elapsed() if clock else None,
             user_time=clock.paused_total if clock else None, relaxed=relaxed, error=error)
    record["trace"] = make_trace(key, time_limit, status, rec.events if rec else [],
                                 record.get("source"))
    return record


_ENVIRONMENT = None


def environment():
    """What a re-execution must share with the original run to reproduce it: the versions of
    Python, CPMpy and Exact, and a fingerprint of the code (this package and the CPMpy of this
    repository)."""
    global _ENVIRONMENT
    if _ENVIRONMENT is None:
        code = hashlib.sha256()
        for path in sorted([*ROOT.glob("ihexp/*.py"), *REPO.glob("cpmpy/**/*.py")]):
            code.update(path.relative_to(REPO).as_posix().encode())
            code.update(path.read_bytes().replace(b"\r\n", b"\n"))
        _ENVIRONMENT = {"python": platform.python_version(), "cpmpy": cpmpy.__version__,
                        "exact": version("exact"), "code": code.hexdigest()[:16]}
    return _ENVIRONMENT


def data_fingerprint(family, number, latent=False):
    """A fingerprint of an instance's files (model, hierarchy and scenarios, and with `latent`
    its latent-MCS scenarios), so that a trace also names the data it ran on. Line endings of
    the JSON files do not count."""
    digest = hashlib.sha256()
    folder = BENCHMARKS / family / str(number)
    files = [folder / name for name in ("constraints.pkl", "hierarchy.json", "oracles.json")]
    if latent:
        from .latent import LATENT
        files.append(LATENT / family / str(number) / "oracles.json")
    for path in files:
        data = path.read_bytes()
        digest.update(data if path.suffix == ".pkl" else data.replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:16]


def write_trace(trace, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump(trace, f, separators=(",", ":"))


def read_trace(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def trace_path(out, key):
    """Where `run_many` writes the trace of a run: <out>_traces/<key with "/" as "_">.json.gz."""
    out = Path(out)
    return out.parent / (out.stem + "_traces") / (key.replace("/", "_") + ".json.gz")


def journal_path(trace_file):
    """The journal of a run that is writing its trace to `trace_file`."""
    trace_file = Path(trace_file)
    return trace_file.with_name(trace_file.name.removesuffix(".json.gz") + ".journal.jsonl")


def _child(key, trace_file=None, time_limit=TIME_LIMIT, source=None):
    """Entry point of a run's subprocess: write the trace, and print the record as one line.
    With a trace file, the run writes its journal next to it as it goes; `_spawn` removes it."""
    if trace_file is None:
        result = run_one(key, time_limit, source=source)
        del result["trace"]
    else:
        journal = journal_path(trace_file)
        journal.parent.mkdir(parents=True, exist_ok=True)
        with open(journal, "w", encoding="utf-8") as f:
            result = run_one(key, time_limit, journal=f, source=source)
        write_trace(result.pop("trace"), trace_file)
        result["trace"] = str(trace_file)
    print("RESULT " + json.dumps(result), flush=True)


# -- many runs --------------------------------------------------------------------------------

def _spawn(key, trace_file, time_limit=TIME_LIMIT, kill_after=None, source=None):
    """Run `key` in a subprocess, as the sweeps do, and return its record, whose "trace" is
    `trace_file`. `source`: for a Q3 replay, the trace file of the run it replays, absolute or
    relative to this folder (the experiments folder), where the subprocess runs; the records
    keep it as given, so that the replays of a sweep name their sources wherever it ran.

    Never raises, and the record always holds the counts and the PAR2 time. The subprocess is
    killed if it is still running `kill_after` seconds after its start (default: the time limit
    plus KILL_MARGIN). If it ends without reporting, or is killed, the record and the trace are
    rebuilt from the run's journal (status "crashed" or "killed")."""
    if kill_after is None:
        kill_after = time_limit + KILL_MARGIN
    trace_file = Path(trace_file)
    # The runs do not depend on the hash seed (tests/test_runs.py checks this); fixing it
    # anyway removes one more source of variation.
    env = dict(os.environ, PYTHONHASHSEED="0")
    command = [sys.executable, "-m", "ihexp.run", "one", key,
               "--trace", str(trace_file.resolve()), "--time-limit", str(time_limit)]
    if source is not None:
        command += ["--source", str(source)]
    record = None
    try:
        # The RESULT line is ASCII; decoding errors elsewhere (in a traceback on stderr, say)
        # must not lose it.
        proc = subprocess.run(command, cwd=ROOT, env=env, capture_output=True,
                              encoding="utf-8", errors="replace", timeout=kill_after)
        line = next((l for l in proc.stdout.splitlines() if l.startswith("RESULT ")), None)
        if line is not None:
            record = json.loads(line[len("RESULT "):])
        else:
            status = "crashed"
            error = f"no result (exit code {proc.returncode}): {proc.stderr[-2000:]}"
    except subprocess.TimeoutExpired:
        status, error = "killed", f"killed {kill_after:g} s after its start"
    except Exception:
        status, error = "crashed", traceback.format_exc()
    if record is None:
        try:
            record = salvage(key, trace_file, time_limit, status, error, source)
        except Exception:      # not even the journal could be read: the counts are lost
            record = complete({"key": key}, status, time_limit, [], [],
                              error=error + "\nsalvage failed:\n" + traceback.format_exc())
    journal_path(trace_file).unlink(missing_ok=True)
    record["trace"] = str(trace_file)
    return record


def salvage(key, trace_file, time_limit, status, error, source=None):
    """The record of a run whose subprocess ended without reporting, rebuilt from its journal:
    the step records and counts of every step it took, and its trace so far."""
    events, steps = read_journal(journal_path(trace_file))
    write_trace(make_trace(key, time_limit, status, events, source), trace_file)
    record = base_record(key)
    if source is not None:
        record["source"] = str(source)
    return complete(record, status, time_limit, steps, events, error=error)


def run_many(keys, out, workers, time_limit=TIME_LIMIT, sources=None):
    """Run the given keys in subprocesses, `workers` at a time, and append each record to
    `out` as soon as it is in. Runs already in `out` are skipped. `sources`: the source trace
    of each Q3 replay, by key. Ends with `check`, and returns the number of problems it
    finds."""
    sources = sources or {}
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = set(read_records(out)[0])
    if out.exists() and out.stat().st_size:
        with open(out, "rb+") as f:
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":         # a line cut off by an interrupted sweep
                f.write(b"\n")
    todo = [k for k in keys if k not in done]
    print(f"{len(keys)} runs, {len(done & set(keys))} already done, {len(todo)} to go", flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_spawn, key, trace_path(out, key), time_limit,
                               source=sources.get(key))
                   for key in todo]
        for i, future in enumerate(as_completed(futures), 1):
            record = future.result()
            with open(out, "a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")
            print(f"[{i}/{len(todo)}] {record['key']}: {record['status']}"
                  + (f", {record['runtime']} s" if record.get("runtime") is not None else ""),
                  flush=True)
    return check(out, keys)


def read_records(out):
    """The records in an output file, by key, and the keys that occur more than once.

    A line cut off by an interrupted sweep is skipped (and reported), so that its run counts as
    not done, and runs again when the sweep resumes."""
    records, repeated = {}, []
    if Path(out).exists():
        with open(out, encoding="utf-8") as f:
            for i, line in enumerate(f, 1):
                if not line.strip():
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    print(f"note: {out}, line {i} is not a complete record; skipped")
                    continue
                if r["key"] in records:
                    repeated.append(r["key"])
                records[r["key"]] = r
    return records, repeated


def check(out, keys):
    """Check that every run in `keys` has one record in `out`, with the counts of every step
    type, a PAR2 time and its trace, and that it finished or reached the time limit. Prints the
    runs per configuration and status, and every problem; returns the number of problems."""
    records, repeated = read_records(out)
    expected = set(keys)
    problems = [f"{k}: recorded more than once" for k in repeated if k in expected]
    table = Counter()
    for key in keys:
        r = records.get(key)
        if r is None:
            problems.append(f"{key}: no record")
            continue
        table[r.get("config"), r.get("status")] += 1
        if sorted(r.get("counts") or ()) != sorted(STEP_TYPES):
            problems.append(f"{key}: no counts")
        if r.get("judgements") is None:
            problems.append(f"{key}: no judgements")
        if r.get("par2") is None:
            problems.append(f"{key}: no PAR2 time")
        if not r.get("trace") or not Path(r["trace"]).exists():
            problems.append(f"{key}: no trace")
        if r.get("status") not in ("finished", "timeout"):
            last = (r.get("error") or "").strip().splitlines()[-1:] or [""]
            problems.append(f"{key}: {r.get('status')}: {last[0]}")
    configs = sorted({c for c, _ in table})
    print(f"{len(keys)} runs expected, {sum(table.values())} recorded:")
    for c in configs:
        print(f"  {c}: " + ", ".join(f"{table[c, s]} {s}" for s in STATUSES if table[c, s]))
    for p in problems:
        print("  problem:", p)
    print(f"{len(problems)} problems")
    return len(problems)


def screens(events):
    """The screen at each step of a hierarchical run, from its trace: the set of explanations
    shown since the previous step that changed the state (every step but "continue")."""
    out, screen = [], set()
    for event in events:
        if event[0] == "show":
            screen.add((event[1], tuple(event[2])))
        elif event[0] == "step":
            out.append(screen)
            if event[1] != "continue":
                screen = set()
    return out


def check_q3(path):
    """Check the Q3 replays in an output file against their sources (`replay.py`). Every
    replay must take the steps of its source in order, all of them if it finished, and show
    before each step a complete screen that holds everything the source's screen showed at that
    step. The two replays of a path must show the same complete screens, up to where the time
    limit cut one of them: all explanations of every state, whatever the order in which an
    algorithm finds them. A difference reveals a bug, for example in IH-Marco's carry-over.
    Returns the number of paths with a difference."""
    replays = {}
    for r in read_records(path)[0].values():
        if (r.get("config") in Q3_CONFIGS + LATENT_Q3_CONFIGS
                and r.get("status") in ("finished", "timeout")):
            replays.setdefault(r["source"], []).append(r)
    differences, both = [], 0
    for source, rs in sorted(replays.items()):
        events = read_trace(source)["events"]
        steps, shown = [e for e in events if e[0] == "step"], screens(events)
        same, complete = True, []
        for r in rs:
            replay = read_trace(r["trace"])["events"]
            taken = [e for e in replay if e[0] == "step"]
            same &= taken == steps[:len(taken)] and (len(taken) == len(steps) or not r["finished"])
            complete.append(screens(replay))
            same &= all(a <= b for a, b in zip(shown, complete[-1]))
        n = min(map(len, complete))
        same &= all(c[:n] == complete[0][:n] for c in complete)
        both += len(rs) == 2 and all(r["finished"] for r in rs)
        if not same:
            differences.append(source)
    print(f"{len(replays)} paths replayed ({both} to the end by both algorithms); "
          f"{len(differences)} with a difference")
    for s in differences:
        print("  difference:", s)
    return len(differences)


def rerun(trace_file):
    """Re-execute the run of a trace file, in a subprocess as in the sweeps, and check that it
    reproduces the trace. A run cut by the time limit may stop at another point than before;
    then the two only have to agree up to where the earlier one stopped. Returns whether the
    run was reproduced."""
    old = read_trace(trace_file)
    if old["environment"] != environment():
        print(f"  note: other versions or code than the original run: {old['environment']} "
              f"versus {environment()}")
    config, _delta, family, number, _seed = parse_key(old["key"])
    if "data" in old and old["data"] != data_fingerprint(family, number, is_latent(config)):
        print("  note: the instance's files differ from those of the original run")
    with tempfile.TemporaryDirectory() as tmp:
        new_file = Path(tmp) / "trace.json.gz"
        result = _spawn(old["key"], new_file, old["time_limit"], source=old.get("source"))
        if result["status"] not in ("finished", "timeout"):
            print(f"{old['key']}: the re-execution failed: {result['status']}: {result['error']}")
            return False
        new = read_trace(new_file)
    a, b = old["events"], new["events"]
    n = min(len(a), len(b))
    k = next((i for i in range(n) if a[i] != b[i]), n)
    if a == b and old["finished"] == new["finished"]:
        print(f"{old['key']}: reproduced ({len(a)} events)")
        return True
    # Agreement up to the end of a run that the time limit cut short.
    cut_short = (len(a) == n and not old["finished"]) or (len(b) == n and not new["finished"])
    if k == n and cut_short:
        print(f"{old['key']}: reproduced up to event {n}, where "
              f"{'the original' if len(a) == n else 'the re-execution'} reached the time limit")
        return True
    print(f"{old['key']}: differs at event {k}: original {a[k] if k < len(a) else 'end'}, "
          f"re-execution {b[k] if k < len(b) else 'end'}")
    return False


def show(trace_file):
    """Print a trace, one event per line, with the names of the nodes: every explanation that
    appears on screen (MUS or MCS, and where it came from) and every draw of the user,
    indented, and the steps, numbered, at the margin."""
    trace = read_trace(trace_file)
    _config, _delta, family, number, _seed = parse_key(trace["key"])
    h = load_instance(family, number).hierarchy
    print(f"{trace['key']}: {trace['status']}"
          + (f", replays {trace['source']}" if trace.get("source") else ""))
    step = 0
    for e in trace["events"]:
        if e[0] == "show":
            print(f"    {e[3]:7} {e[1]} {{{', '.join(h.names(e[2]))}}}")
        elif e[0] == "draw":
            print(f"    draw    {h.name[e[1]]}: {e[2]} (k = {e[3]})")
        else:
            step += 1
            print(f"step {step}: {e[1]}" + (f" {{{', '.join(h.names(e[2]))}}}" if e[2] else ""))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m ihexp.run", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("main", help="the main runs")
    p.add_argument("--out", default="results/main.jsonl")
    p.add_argument("--workers", type=int, default=1)
    p = sub.add_parser("q3", help="the Q3 runs (IH-Marco versus H-Marco), replaying paths")
    p.add_argument("--source", required=True, help="the output file of the sweep to replay")
    p.add_argument("--config", default="full-cost", help="the configuration to replay")
    p.add_argument("--out", default="results/q3.jsonl")
    p.add_argument("--workers", type=int, default=1)
    p = sub.add_parser("latent", help="the latent-MCS runs (latent.py)")
    p.add_argument("--out", default="results/latent.jsonl")
    p.add_argument("--workers", type=int, default=1)
    p = sub.add_parser("check", help="check that every run of a sweep has its counts and PAR2")
    p.add_argument("sweep", choices=("main", "q3", "latent"))
    p.add_argument("--source", help="Q3: the output file of the sweep it replays")
    p.add_argument("--config", default="full-cost", help="Q3: the configuration it replays")
    p.add_argument("--out", help="default: results/<sweep>.jsonl")
    p = sub.add_parser("check-q3", help="check that both Q3 algorithms showed the same screens")
    p.add_argument("path", nargs="?", default="results/q3.jsonl")
    p = sub.add_parser("rerun", help="re-execute runs from their traces, and compare")
    p.add_argument("traces", nargs="+")
    p = sub.add_parser("show", help="print a trace with the names of the nodes")
    p.add_argument("trace")
    p = sub.add_parser("one", help="one run, printed as a RESULT line (used by the sweeps)")
    p.add_argument("key")
    p.add_argument("--trace", help="write the run's trace to this file")
    p.add_argument("--time-limit", type=float, default=TIME_LIMIT)
    p.add_argument("--source", help="Q3: the trace of the run to replay")
    args = parser.parse_args(argv)

    if args.command == "main":
        sys.exit(1 if run_many(keys_for(MAIN_CONFIGS, MAIN_DELTAS), args.out, args.workers)
                 else 0)
    elif args.command == "q3":
        keys, sources = q3_runs(args.source, args.config)
        sys.exit(1 if run_many(keys, args.out, args.workers, sources=sources) else 0)
    elif args.command == "latent":
        sys.exit(1 if run_many(latent_keys(), args.out, args.workers) else 0)
    elif args.command == "check":
        if args.sweep == "q3" and not args.source:
            parser.error("check q3 needs --source")
        keys = (keys_for(MAIN_CONFIGS, MAIN_DELTAS) if args.sweep == "main"
                else latent_keys() if args.sweep == "latent"
                else q3_runs(args.source, args.config)[0])
        sys.exit(1 if check(args.out or f"results/{args.sweep}.jsonl", keys) else 0)
    elif args.command == "check-q3":
        sys.exit(1 if check_q3(args.path) else 0)
    elif args.command == "rerun":
        reproduced = [rerun(t) for t in args.traces]
        sys.exit(0 if all(reproduced) else 1)
    elif args.command == "show":
        sys.stdout.reconfigure(encoding="utf-8")
        show(args.trace)
    else:
        _child(args.key, args.trace, args.time_limit, args.source)


if __name__ == "__main__":
    main()

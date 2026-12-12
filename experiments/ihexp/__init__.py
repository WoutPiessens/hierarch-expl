"""Experiments for *Interactive Hierarchical Explanations in Constraint Solving*.

A simulated user repairs an unsatisfiable constraint problem. She accepts any of five target
repairs (MCSes), and nothing else. Two methods, with two strategies each:

- the **flat method**: MCS enumeration over the primitive constraints, with CPMpy's `MARCO`;
  strategies Flat-Naive and Flat-Prune (`flat.py`);
- the **hierarchical method**: navigation of a constraint hierarchy with group-level
  explanations (GMUSes and GMCSes), enumerated by IH-Marco; strategies Hierarch-Greedy and
  Hierarch-Cautious (`hierarch.py`).

The replays compare IH-Marco with H-Marco: both take the path of a Hierarch-Greedy run,
completing the enumeration of every state before each step (`replay.py`).

The enumeration is CPMpy's, from this repository (`cpmpy/tools/explain`: `marco.py`,
`hmarco.py`, `ihmarco.py`, and `hierarchical.py` for hierarchies and abstraction states). This
package holds what is specific to the experiments, in the order in which the modules build on
each other:

- `instance.py`: benchmark instances (hard constraints and hierarchy) and scenarios (targets);
- `clock.py`: the time limit of a run;
- `user.py`: the simulated user, who discovers her preferences gradually;
- `record.py`: per-step records, step counts, and the trace of every event of a run;
- `hierarch.py`: the hierarchical method;
- `replay.py`: the replays;
- `flat.py`: the flat method;
- `run.py`: the list of runs, and a command line that runs them in subprocesses.
"""
import sys
from pathlib import Path

# The experiments run on the CPMpy of this repository, never on an installed copy: its root goes
# first on the path, and the check below fails if CPMpy was already imported from elsewhere.
REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import cpmpy  # noqa: E402

if Path(cpmpy.__file__).resolve().parent != REPO / "cpmpy":
    raise ImportError(f"the experiments must run on the CPMpy of this repository, "
                      f"not on {Path(cpmpy.__file__).resolve().parent}")

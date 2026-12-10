"""Experiments for *Interactive Hierarchical Explanations in Constraint Solving*.

A simulated user repairs an unsatisfiable constraint problem with one of three methods:

- **Flat**: MCS enumeration over the primitive constraints, with CPMpy's `MARCO` (`flat.py`);
- **Full** and **Partial**: navigation of a constraint hierarchy with group-level explanations
  (GMUSes and GMCSes), enumerated by IH-Marco, with the Hierarch strategy (`hierarch.py`).
  Hierarch commits only to GMCSes that contain a primitive constraint; Hierarch-Premature,
  which also commits to GMCSes made of groups only, is an option.

Two more configurations compare IH-Marco with H-Marco (question Q3): both replay the path of a
hierarchical run, completing every round before each step.

The enumeration is CPMpy's, from this repository (`cpmpy/tools/explain`: `marco.py`,
`hmarco.py`, `ihmarco.py`, and `hierarchical.py` for hierarchies and abstraction states). This
package holds what is specific to the experiments, in the order in which the modules build on
each other:

- `instance.py`: benchmark instances (hard constraints and hierarchy) and scenarios (M*, S);
- `clock.py`: the time limit of a run;
- `user.py`: the simulated user, who discovers their preferences gradually;
- `record.py`: per-step records, step counts, and the trace of every event of a run;
- `hierarch.py`: the hierarchical method and the Hierarch strategy;
- `replay.py`: the Q3 replays;
- `flat.py`: the flat baseline;
- `latent.py`: latent MCSes, scenarios in which the user accepts any of several repairs, with
  their user and versions of Naive, Flat and Hierarch;
- `run.py`: the list of runs, and a command line that runs them in subprocesses.

The design document behind all choices is `experiment-design.md` in the paper's repository; the
code refers to its sections as "design §n".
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

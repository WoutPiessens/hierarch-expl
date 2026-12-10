"""The time limit of a run (design §8: 600 s per run), and the solver.

CPMpy's enumerators (`MARCO`, `HMarco`, `IHMarco`) take a time limit with every call and raise
`TimeoutError` when it runs out. The methods pass them the time that the run has left, and check
the clock after every call: on a hard call, Exact can overrun the time limit, by several seconds
(6 s seen on nurse/5 alone, about a minute with the machine loaded), and still return an answer.
An answer that comes in after the limit does not count, so that a finished run always finished
within the limit. A run that overruns by far more is killed by `run.py`, which keeps its counts.
"""
import time
from contextlib import contextmanager

# Exact is both the satisfiability solver and the map solver for every method (design §8).
SOLVER = "exact"


class Clock:
    """Computation time of one run, with its time limit.

    The simulated user answers instantly (design §8), so the time the code spends simulating
    the user's decisions is excluded, and so is the time spent writing the run's journal: both
    run inside `with clock.paused():`. Runtime, waits and the time limit all count only the
    rest, which is the computation a real user would wait for."""

    def __init__(self, limit):
        self.start = time.perf_counter()
        self.limit = limit
        self.paused_total = 0.0      # time spent in paused sections
        self._paused = False

    def elapsed(self):
        return time.perf_counter() - self.start - self.paused_total

    def remaining(self):
        return self.limit - self.elapsed()

    def check(self):
        """Raise `TimeoutError` if the time limit is reached."""
        if self.remaining() <= 0:
            raise TimeoutError()

    @contextmanager
    def paused(self):
        if self._paused:             # nested: the outer section counts the time
            yield
            return
        self._paused = True
        t = time.perf_counter()
        try:
            yield
        finally:
            self.paused_total += time.perf_counter() - t
            self._paused = False

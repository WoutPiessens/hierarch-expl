"""
    H-Marco: enumeration of the explanations (GMUSes and GMCSes) of an abstraction state of a
    hierarchy (see :mod:`cpmpy.tools.explain.hierarchical`) with :func:`marco`.

    Each open node is one soft constraint: the conjunction of the constraints below it. The
    background is hard, and relaxed constraints are left out. MARCO then enumerates the MUSes
    and MCSes of these soft constraints, which are the GMUSes and GMCSes of the state.

    :func:`hmarco` enumerates the explanations of one state. :class:`HMarco` does so state by
    state, with the interface of :class:`~cpmpy.tools.explain.ihmarco.IHMarco`, but starts MARCO
    from scratch in every state, whereas IH-Marco reuses its solvers and what it found.
"""
from .hierarchical import Expl, explanations_after_commit
from .marco import MARCO, marco


def hmarco(hierarchy, state, hard=[], solver="ortools", map_solver="ortools", return_mus=True, return_mcs=True, do_solution_hint=True):
    """
        Enumerate the explanations of an abstraction state with MARCO.

        Yields :class:`~cpmpy.tools.explain.hierarchical.Expl` objects: the kind ("MUS" or
        "MCS") and the set of open node ids.

        :param: hierarchy: a :class:`~cpmpy.tools.explain.hierarchical.Hierarchy`
        :param: state: a :class:`~cpmpy.tools.explain.hierarchical.State` of that hierarchy
        :param: hard: the hard constraints
        :param: solver, map_solver, return_mus, return_mcs, do_solution_hint: as for :func:`marco`
    """
    soft, node_of = _soft(hierarchy, state)
    for kind, subset in marco(soft, _hard(hierarchy, state, hard), solver=solver, map_solver=map_solver,
                              return_mus=return_mus, return_mcs=return_mcs, do_solution_hint=do_solution_hint):
        yield Expl(kind, frozenset(node_of[id(c)] for c in subset))


class HMarco:
    """
        Hierarchical MARCO, state by state, without reuse: every state gets a new
        :class:`MARCO`, with a new core solver and a new, empty map.

        Same interface as :class:`~cpmpy.tools.explain.ihmarco.IHMarco`, so that the two can
        be compared in the same session.

        :param: hierarchy: a :class:`~cpmpy.tools.explain.hierarchical.Hierarchy`
        :param: hard: the hard constraints
        :param: solver, map_solver: as for :func:`marco`
    """

    def __init__(self, hierarchy, hard=[], solver="ortools", map_solver="ortools"):
        self.h, self.hard = hierarchy, list(hard)
        self.solver, self.map_solver = solver, map_solver
        self.marco, self.node_of = None, None

    def enter(self, state, after_prune=False, time_limit=None):
        """
            Switch to `state`. Returns an empty list: H-Marco carries nothing over, so
            :meth:`next` finds all explanations of `state`.

            `after_prune` and `time_limit` are accepted for the interface of
            :class:`~cpmpy.tools.explain.ihmarco.IHMarco`; building the solvers is not timed.
        """
        soft, self.node_of = _soft(self.h, state)
        self.marco = MARCO(soft, _hard(self.h, state, self.hard), solver=self.solver, map_solver=self.map_solver)
        return []

    def after_commit(self, state):
        """Switch to `state`, which follows from the current state by a commit, and return its
        explanations, which follow without solving (see
        :func:`~cpmpy.tools.explain.hierarchical.explanations_after_commit`)."""
        self.marco, self.node_of = None, None
        return explanations_after_commit(self.h, state)

    def next(self, time_limit=None):
        """
            The next explanation of the current state, as an
            :class:`~cpmpy.tools.explain.hierarchical.Expl`, or None when they are exhausted.

            :param: time_limit: optional, in seconds. Raises `TimeoutError` when it runs out.
        """
        if self.marco is None:
            return None
        found = self.marco.next(time_limit=time_limit)
        if found is None:
            self.marco, self.node_of = None, None
            return None
        kind, subset = found
        return Expl(kind, frozenset(self.node_of[id(c)] for c in subset))


def _soft(h, state):
    """The soft constraints of a state, one per open node in the order of their full names,
    and a map from the id of each to its node. They are distinct objects, since the leaves
    partition the constraints (see :class:`~cpmpy.tools.explain.hierarchical.Hierarchy`)."""
    nodes = h.sorted(state.open)
    soft = [h.node[g].get_grouped_constraint() for g in nodes]
    return soft, {id(c): g for g, c in zip(nodes, soft)}


def _hard(h, state, hard):
    """The hard constraints of a state: the given ones and those of its background."""
    return list(hard) + h.constraints_of(h.sorted(state.background))

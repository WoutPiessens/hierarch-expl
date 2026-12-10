"""
    IH-Marco: incremental enumeration of the explanations of the abstraction states of a
    hierarchy (see :mod:`cpmpy.tools.explain.hierarchical`).

    The explanations of a state are its GMUSes and GMCSes: minimal sets of open nodes. They are
    found with the MARCO loop (see :func:`marco`), on groups instead of constraints: a map
    solver proposes a *seed* (a set of open nodes); a satisfiable seed is grown to a maximal
    satisfiable set, whose complement is a GMCS, and an unsatisfiable seed is shrunk to a GMUS.
    The background is kept in every satisfiability check, and relaxed constraints are never
    kept. The policies are those of :func:`marco`: the map prefers large seeds, the grow first
    adds every node that the model already satisfies, and the shrink drops the nodes with most
    variables first. Every loop runs in a fixed order (by full name), so the results do not
    depend on Python's hash seed.

    :func:`hmarco` runs MARCO from scratch in every state. :class:`IHMarco` keeps one core
    solver and one map solver while the state changes, so explanations found in one state keep
    blocking seeds in the others (see :class:`_HierMap`). On entering a state, its *carry-over*
    returns the explanations of that state that the map already blocks, so that the
    explanations returned in a state, carried over or found, are all its explanations.
"""
import time
from collections import namedtuple

import cpmpy as cp
from cpmpy.exceptions import NotSupportedError
from cpmpy.transformations.get_variables import get_variables

from .hierarchical import MCS, MUS, Expl, bits, explanations_after_commit, partitioned
from .utils import _deadline, _solve_before


class IHMarco:
    """
        Incremental hierarchical MARCO.

        Use it while a user (or a program) changes the abstraction state: call :meth:`enter`
        for every new state, then :meth:`next` until it returns None, or until a new state is
        entered. After a commit, :meth:`after_commit` returns the new state's explanations
        without solving.

        :param: hierarchy: a :class:`~cpmpy.tools.explain.hierarchical.Hierarchy`; its leaves
            are the soft constraints
        :param: hard: the hard constraints
        :param: solver: the core solver, must support assumptions (e.g. "ortools" or "exact")
        :param: map_solver: the map solver, must support assumptions
    """

    def __init__(self, hierarchy, hard=[], solver="ortools", map_solver="ortools"):
        h = self.h = hierarchy
        ind = {leaf: cp.boolvar(name=f"ihcore_{leaf}") for leaf in h.leaves}
        self.core = _CoreSolver(h, hard, ind, solver)
        self.map = _HierMap(h, map_solver)
        self.records = []      # every explanation the map blocks, in the order blocked
        # Satisfiability of sets of primitive constraints (leaf masks), as found by the
        # minimality checks or implied by explanations already known. Most minimality checks
        # of the carry-over need no solver call thanks to it.
        self.sat_cache = {}
        self.view = None
        self.exhausted = False

    def enter(self, state, after_prune=False, time_limit=None):
        """
            Switch to `state`, and return its carry-over: the explanations of `state` that the
            map already blocks, as a list of :class:`~cpmpy.tools.explain.hierarchical.Expl`.
            :meth:`next` then finds the others.

            The carry-over tries every explanation blocked so far, in any state, with its
            context (:meth:`_candidate`), and returns the candidate if it is an explanation of
            `state`. These candidates are exactly the explanations of `state` that the map
            blocks; the enumeration then finds all the others, including the minimal subsets
            of dropped candidates.

            :param: after_prune: whether `state` follows from the current state by a prune.
                If the current state's explanations were exhausted, no solver call is needed:
                every GMUS of the old state was found, so the new state's GMUSes are the GMUS
                candidates that have no other candidate as a proper subset, and its GMCSes are
                the old ones that avoid the pruned nodes, whose minimality checks are all known.
            :param: time_limit: optional, in seconds. Raises `TimeoutError` when it runs out.
        """
        deadline = _deadline(time_limit)
        complete = after_prune and self.exhausted
        self.view = _View(self.h, state)
        self.map.set_state(self.view)
        self.exhausted = False

        shown, seen, mus_candidates = [], set(), []
        for rec in self.records:
            _check(deadline)
            cand = self._candidate(rec)
            if cand is None or (rec.kind, cand) in seen:
                continue
            seen.add((rec.kind, cand))
            if complete and rec.kind == MUS:
                mus_candidates.append(cand)
            elif self._is_minimal(Expl(rec.kind, cand), deadline):
                shown.append(Expl(rec.kind, cand))
        for cand in mus_candidates:
            if not any(other < cand for other in mus_candidates):
                e = Expl(MUS, cand)
                self._remember(e)
                shown.append(e)
        return shown

    def after_commit(self, state):
        """
            Switch to `state`, which follows from the current state by a commit, and return its
            explanations, which follow without solving (see
            :func:`~cpmpy.tools.explain.hierarchical.explanations_after_commit`). They are
            all the explanations of `state`: :meth:`next` returns None.

            They are blocked and recorded like explanations found by the map, so that the map
            never proposes them again, and the carry-over can bring them back later.
        """
        self.view = _View(self.h, state)
        found = explanations_after_commit(self.h, state)
        for e in found:
            self._block(e)
        self.exhausted = True
        return found

    def next(self, time_limit=None):
        """
            The next explanation of the current state, as an
            :class:`~cpmpy.tools.explain.hierarchical.Expl`, or None when they are exhausted.

            :param: time_limit: optional, in seconds. Raises `TimeoutError` when it runs out.
        """
        if self.exhausted:
            return None
        deadline = _deadline(time_limit)
        seed = self.map.seed(deadline)
        if seed is None:
            self.exhausted = True
            return None
        e = _find(self.h, self.core, seed, self.view, deadline)
        self._block(e)
        return e

    def _block(self, e):
        """Block e in the map with its context, record it, and remember why it is minimal."""
        st = self.view.state
        context = st.background if e.kind == MUS else st.relaxed
        self.map.block(e, context)
        nodes = e.groups | context
        self.records.append(_Record(e.kind, frozenset(nodes), self.h.mask_of(nodes)))
        self._remember(e)

    def _candidate(self, rec):
        """
            The set of open nodes that `rec`'s clause blocks in the current state, or None if
            the clause blocks nothing here.

            - Every node of the context X (the explanation's nodes and its context) must be
              linked; otherwise the clause mentions a free variable. This skips X with a node
              strictly inside a node of the current state.
            - A GMUS clause blocks nothing if a relaxed constraint lies below X (its up is
              false); a GMCS clause blocks nothing if a background node lies below X (its down
              is true).
            - Otherwise the clause blocks the seeds that contain (GMUS), or avoid (GMCS), every
              open node below X: that set is the candidate. A GMUS candidate is always
              unsatisfiable together with the background, and a GMCS candidate is always a
              correction set, so only their minimality needs checking.
        """
        v = self.view
        if not rec.nodes <= v.linked:
            return None
        if (rec.mask & (v.relaxed_mask if rec.kind == MUS else v.bg_mask)) != 0:
            return None
        cand = frozenset(g for g in v.open if (self.h.mask[g] & rec.mask) != 0)
        # An empty candidate would mean an unsatisfiable background (GMUS) or open nodes that
        # are jointly satisfiable with the background (GMCS); neither has explanations.
        assert len(cand) > 0, "empty carry-over candidate"
        return cand

    def _is_minimal(self, e, deadline):
        """Minimality check of a candidate, with at most one satisfiability check per node:
        a GMUS is minimal if dropping any one node makes it satisfiable; a GMCS is minimal if
        each of its nodes conflicts on its own with the constraints it keeps."""
        v = self.view
        if e.kind == MUS:
            return all(self._sat(v.bg_mask | self.h.mask_of(e.groups - {g}), deadline)
                       for g in self.h.sorted(e.groups))
        kept = v.bg_mask | (v.open_mask & ~self.h.mask_of(e.groups))
        return not any(self._sat(kept | self.h.mask[g], deadline) for g in self.h.sorted(e.groups))

    def _remember(self, e):
        """Record in `sat_cache` the facts that make the explanation e of the current state
        minimal, so that later minimality checks of the same sets need no solver call."""
        v = self.view
        if e.kind == MUS:
            for g in e.groups:
                self.sat_cache[v.bg_mask | self.h.mask_of(e.groups - {g})] = True
        else:
            kept = v.bg_mask | (v.open_mask & ~self.h.mask_of(e.groups))
            for g in e.groups:
                self.sat_cache[kept | self.h.mask[g]] = False

    def _sat(self, mask, deadline):
        result = self.sat_cache.get(mask)
        if result is None:
            result = self.core.sat([self.h.leaves[i] for i in bits(mask)], deadline)
            self.sat_cache[mask] = result
        return result


# An explanation that the map blocks: its nodes together with its context, and their leaf mask.
_Record = namedtuple("_Record", "kind nodes mask")


def _check(deadline):
    if deadline is not None and time.perf_counter() >= deadline:
        raise TimeoutError()


class _View:
    """What the MARCO loop and the carry-over need to know about the current state."""

    def __init__(self, h, st):
        self.state = st
        self.open = h.sorted(st.open)                        # fixed iteration order
        self.bg_leaves = h.leaves_of(h.sorted(st.background))
        self.bg_mask = h.mask_of(st.background)
        self.open_mask = h.mask_of(st.open)
        self.relaxed_mask = h.mask_of(st.relaxed)
        # The nodes whose up/down variables are linked in the map in this state: the nodes of
        # the state and the partitioned nodes above them.
        self.linked = frozenset(st.pi | partitioned(h, st))
        # leaf -> the open node that contains it, to map a solver core back to open nodes.
        self.owner = {leaf: g for g in st.open for leaf in h.leaves_below(g)}

    def groups(self, leaves):
        """The open nodes that contain some of the given leaves (background leaves are
        ignored: they are context, not part of an explanation)."""
        return {self.owner[leaf] for leaf in leaves if leaf in self.owner}


class _CoreSolver:
    """
        The satisfiability solver: the hard constraints, plus ind[leaf] -> (constraints of the
        leaf) for every leaf.

        Keeping a set of primitive constraints means assuming their indicators; leaves whose
        indicator is not assumed are free to be violated. A group is kept by assuming the
        indicators of all its leaves, so the model never changes when the state does.
    """

    def __init__(self, h, hard, ind, solver):
        self.h, self.ind = h, ind
        model = cp.Model(list(hard))
        for leaf in h.leaves:
            for c in h.constraints[leaf]:
                model += ind[leaf].implies(c)
        self.solver = cp.SolverLookup.get(solver, model)
        # get_core() returns the assumption literals themselves, so identity maps them back.
        self._leaf_of = {id(ind[leaf]): leaf for leaf in h.leaves}
        # The solver interface reads back the value of every variable in `user_vars` after
        # every call, and by default these are all variables of the model, including those
        # that only the hard constraints mention. Only those of the soft constraints are ever
        # read (`satisfies`), and keeping only them cuts the time per call considerably on
        # large models, without changing any answer.
        self.solver.user_vars = set(get_variables(h.constraints_of(h.leaves))) | set(ind.values())

    def sat(self, leaves, deadline):
        """Are the hard constraints and the given primitive constraints jointly satisfiable?"""
        return _solve_before(self.solver, deadline, [self.ind[leaf] for leaf in leaves])

    def core(self):
        """After an UNSAT call: the leaves of the solver's (not necessarily minimal) core."""
        return [self._leaf_of[id(v)] for v in self.solver.get_core()]

    def satisfies(self, leaf):
        """After a SAT call: does the model found also satisfy this primitive constraint?"""
        return all(c.value() for c in self.h.constraints[leaf])


def _find(h, core, seed, view, deadline):
    """One MARCO iteration for the seed proposed by the map (a list of open nodes).

    Returns the GMCS or GMUS found. The caller blocks it in the map."""
    if core.sat(h.leaves_of(seed) + view.bg_leaves, deadline):
        # Grow to a maximal satisfiable set of open nodes: first every node whose primitive
        # constraints the model satisfies (this includes the seed), then try the others.
        mss = [g for g in view.open
               if all(core.satisfies(leaf) for leaf in h.leaves_below(g))]
        in_mss = set(mss)
        for g in view.open:
            if g not in in_mss and core.sat(h.leaves_of(mss + [g]) + view.bg_leaves, deadline):
                mss.append(g)
                in_mss.add(g)
        gmcs = frozenset(view.open) - in_mss
        assert gmcs, "the open nodes are jointly satisfiable with the background"
        return Expl(MCS, gmcs)

    # Shrink to a minimal unsatisfiable set of open nodes (deletion-based, with core
    # refinement: after an UNSAT check, continue from the solver's smaller core).
    gmus = view.groups(core.core())
    for g in sorted(gmus, key=lambda g: (-h.n_vars(g), h.order[g])):
        if g not in gmus:
            continue                                         # dropped by a core refinement
        gmus.discard(g)
        # Assumptions in node order (not the set's order): their order steers the solver.
        if core.sat(h.leaves_of(sorted(gmus)) + view.bg_leaves, deadline):
            gmus.add(g)                                      # g is needed
        else:
            gmus = view.groups(core.core())
    assert gmus, "the background is unsatisfiable"
    return Expl(MUS, frozenset(gmus))


class _HierMap:
    """
        IH-Marco's map solver, kept while the state changes.

        Each node v has five Boolean variables:

        - ind[v]: v is in the seed (meaningful while v is open);
        - up[v]: every leaf below v is kept;
        - down[v]: some leaf below v is kept;
        - act[v], part[v]: assumption literals that switch on v's links in the current state.

        In a state, act is assumed for every node of the state, which links
        up[v] = down[v] = ind[v]; ind is assumed true for background nodes and false for relaxed
        ones, and is the seed for open ones. part is assumed for every partitioned node, which
        links down[v] = any(down of children) and up[v] = all(up of children). The up/down
        variables of all other nodes are free, so a clause that mentions such a node blocks
        nothing in this state.

        Blocking clauses are stated over up/down, plus the explanation's *context*, so they hold
        in every state:

        - GMUS U found with background B: not (up[u] for all u in U, and up[b] for all b in B);
        - GMCS M found with relaxed set R: down[m] for some m in M, or down[r] for some r in R.

        Links are posted lazily, the first time a node needs them.
    """

    def __init__(self, h, map_solver):
        n = len(h.name)

        def variables(tag):
            return [cp.boolvar(name=f"ihmap_{tag}{v}") for v in range(n)]

        self.h = h
        self.ind, self.up, self.down = variables("ind"), variables("up"), variables("down")
        self.act, self.part = variables("act"), variables("part")
        self.solver = cp.SolverLookup.get(map_solver)
        self.hint = True
        self._act_linked, self._part_linked = set(), set()
        self.assumptions, self.open, self.seed_vars = [], [], []

    def set_state(self, view):
        st = view.state
        part = view.linked - st.pi
        # Links are posted in node order: the order of the constraints and variables steers the
        # solver, and the iteration order of a set is not the same in every process.
        for v in sorted(st.pi - self._act_linked):
            self.solver += self.act[v].implies(self.up[v] == self.ind[v])
            self.solver += self.act[v].implies(self.down[v] == self.ind[v])
            self._act_linked.add(v)
        for p in sorted(part - self._part_linked):
            kids = self.h.children[p]
            self.solver += self.part[p].implies(self.down[p] == cp.any([self.down[c] for c in kids]))
            self.solver += self.part[p].implies(self.up[p] == cp.all([self.up[c] for c in kids]))
            self._part_linked.add(p)
        self.assumptions = ([self.act[v] for v in sorted(st.pi)]
                            + [self.part[p] for p in sorted(part)]
                            + [self.ind[b] for b in sorted(st.background)]
                            + [~self.ind[r] for r in sorted(st.relaxed)])
        self.open = view.open
        self.seed_vars = [self.ind[g] for g in self.open]

    def seed(self, deadline):
        """A seed (list of open nodes) that no clause blocks, or None if there is none."""
        # Prefer large seeds: they are more likely to be unsatisfiable, so GMUSes tend to be
        # found first.
        if self.hint:
            try:
                self.solver.solution_hint(self.seed_vars, [1] * len(self.seed_vars))
            except NotSupportedError:  # not all solvers support solution hinting
                self.hint = False
        if not _solve_before(self.solver, deadline, self.assumptions):
            return None
        return [g for g, x in zip(self.open, self.seed_vars) if x.value()]

    def block(self, expl, context):
        nodes = sorted(expl.groups | context)
        if expl.kind == MUS:
            self.solver += ~cp.all([self.up[v] for v in nodes])
        else:
            self.solver += cp.any([self.down[v] for v in nodes])

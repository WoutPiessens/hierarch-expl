#!/usr/bin/env python
#-*- coding:utf-8 -*-
##
## utils.py
##
"""
    Utilities for explanation techniques

    =================
    List of functions
    =================

    .. autosummary::
        :nosignatures:

        make_assump_model
"""

import copy
import time

import cpmpy as cp
from cpmpy.expressions.utils import is_any_list
from cpmpy.expressions.variables import NegBoolView
from cpmpy.solvers.solver_interface import ExitStatus
from cpmpy.transformations.normalize import toplevel_list

def make_assump_model(soft, hard=[], name=None):
    """
        Construct implied version of all soft constraints.
        Can be used to extract cores (see :func:`tools.mus() <cpmpy.tools.explain.mus.mus>`).
        Provide name for assumption variables with `name` param.
    """
    # ensure toplevel list
    soft2 = toplevel_list(soft, merge_and=False)

    # make assumption variables
    assump = cp.boolvar(shape=(len(soft2),), name=name)

    # hard + implied soft constraints
    hard = toplevel_list(hard)
    model = cp.Model(hard + [assump.implies(soft2)])  # each assumption variable implies a candidate

    return model, soft2, assump

def replace_cons_with_assump(cpm_cons, assump_map):
    """
        Replace soft constraints with assumption variables in a Boolean CPMpy expression.
    """

    if is_any_list(cpm_cons):
        return [replace_cons_with_assump(c, assump_map) for c in cpm_cons]
    
    if cpm_cons in assump_map:
        return assump_map[cpm_cons]
    
    elif hasattr(cpm_cons, "args"):
        cpm_cons = copy.copy(cpm_cons)
        cpm_cons.update_args(replace_cons_with_assump(cpm_cons.args, assump_map))
        return cpm_cons

    elif isinstance(cpm_cons, NegBoolView):
        return ~replace_cons_with_assump(cpm_cons._bv, assump_map)
    return cpm_cons

class OCUSException(Exception):
    pass


def _deadline(time_limit):
    """The `time.perf_counter()` value at which `time_limit` seconds from now run out, or None
    if there is no time limit."""
    return None if time_limit is None else time.perf_counter() + time_limit


def _solve_before(solver, deadline, assumptions=()):
    """
        Solve under the given assumption literals, within the time left until `deadline` (see
        :func:`_deadline`; None means no limit).

        Returns whether the solver found a solution. Raises `TimeoutError` if no time is left
        before the call, or if the solver stops without an answer: its status is then UNKNOWN,
        which must not be read as unsatisfiable. This can also happen without a deadline, as
        some solver interfaces keep the time limit of an earlier call.

        The assumptions are always passed as a list, possibly empty: some solver interfaces
        keep the assumptions of an earlier call when given none.
    """
    kwargs = {}
    if deadline is not None:
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            raise TimeoutError()
        kwargs["time_limit"] = remaining
    result = solver.solve(assumptions=list(assumptions), **kwargs)
    if not result and solver.status().exitstatus == ExitStatus.UNKNOWN:
        raise TimeoutError()
    return bool(result)

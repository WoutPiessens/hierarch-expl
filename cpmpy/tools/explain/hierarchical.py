"""
    Hierarchical constraint groups and abstraction states, used by :func:`hmarco` and
    :class:`IHMarco`.

    A *hierarchy* is a tree of named groups. Its leaves are the *primitive constraints*: each
    leaf holds one or more CPMpy constraints that are relaxed or kept together. Inner nodes are
    *groups*; a group stands for all primitive constraints below it. Build the tree with
    :class:`ConstraintNode` (or load it with :func:`constraint_node_from_dict`), then index it
    with :class:`Hierarchy`.

    An *abstraction state* looks at the soft constraints at the level of some of these groups.
    It is a set of nodes Π that partitions the leaves, with a role for each node:

    - *open*: undecided; the explanations of the state are sets of open nodes;
    - *background*: kept, as if hard (also called pruned);
    - *relaxed*: dropped. Only primitive constraints are ever relaxed.

    Three steps change a state: :func:`explore` replaces an open group by its children,
    :func:`commit` commits to a GMCS (relaxing its primitive constraints and pruning every open
    node outside it), and :func:`prune` moves open nodes to the background.

    The *explanations* of a state are its group-level MUSes and MCSes (GMUSes and GMCSes):
    minimal sets of open nodes that are unsatisfiable together with the hard constraints and
    the background, and minimal sets of open nodes whose relaxation leaves the hard
    constraints, the background and the other open nodes satisfiable.

    Nodes are numbered in depth-first preorder, with the root as node 0. Sets of primitive
    constraints are often represented as *leaf masks*: Python integers with one bit per leaf,
    which make unions, intersections and hashing cheap.

    =================
    List of functions
    =================

    .. autosummary::
        :nosignatures:

        ConstraintNode
        constraint_node_to_dict
        constraint_node_from_dict
        Hierarchy
        State
        Expl
        initial_state
        explore
        commit
        prune
        explanations_after_commit
"""

from dataclasses import dataclass, field

import cpmpy as cp
from cpmpy.transformations.get_variables import get_variables
from cpmpy.transformations.normalize import toplevel_list

# The two kinds of explanations
MUS, MCS = "MUS", "MCS"


@dataclass
class ConstraintNode:
    """
        A node in a hierarchy of constraint groups.

        Each node has a name, a (possibly empty) list of constraints that live directly
        at this node, and a list of child nodes. The constraints of a node's subtree
        are the constraints at the node itself plus those of all its descendants.

        Used as the input hierarchy for :class:`Hierarchy`, where only leaves may carry
        constraints.
    """
    name: str
    constraints: list = field(default_factory=list)
    children: list = field(default_factory=list)
    parent: "ConstraintNode" = field(default=None, repr=False, compare=False)

    def add_child(self, name):
        """Get or create a child node with the given name."""
        for child in self.children:
            if child.name == name:
                return child
        child = ConstraintNode(name, parent=self)
        self.children.append(child)
        return child

    def iter_nodes(self):
        """Pre-order iterator over this node and all its descendants."""
        yield self
        for child in self.children:
            yield from child.iter_nodes()

    def leaves(self):
        """All nodes in this subtree that have no children."""
        if len(self.children) == 0:
            return [self]
        result = []
        for child in self.children:
            result.extend(child.leaves())
        return result

    def all_constraints(self):
        """All constraints in this node's subtree, recursively."""
        result = list(self.constraints)
        for child in self.children:
            result.extend(child.all_constraints())
        return result

    def get_grouped_constraint(self):
        """The conjunction of all constraints in this subtree, or None if there are none."""
        cons = toplevel_list(self.all_constraints(), merge_and=False)
        if len(cons) == 0:
            return None
        if len(cons) == 1:
            return cons[0]
        return cp.all(cons)

    def get_full_name(self):
        """Space-separated path of names from the root (exclusive) to this node."""
        parts = []
        node = self
        while node is not None and node.parent is not None:
            parts.append(node.name)
            node = node.parent
        return " ".join(reversed(parts))

    def level(self):
        """Depth of this node below the root (root is level 0, its children level 1, ...)."""
        lvl = 0
        node = self.parent
        while node is not None:
            lvl += 1
            node = node.parent
        return lvl


def constraint_node_to_dict(root, index_of):
    """
        Serialize a :class:`ConstraintNode` tree to a JSON-friendly dict.

        :param: root: the root :class:`ConstraintNode` of the tree
        :param: index_of: mapping from `id(constraint)` to an integer index into a flat
            list of constraints (e.g. as produced when writing out a benchmark instance)
    """
    return {
        "name": root.name,
        "constraints": [index_of[id(c)] for c in root.constraints],
        "children": [constraint_node_to_dict(child, index_of) for child in root.children],
    }


def constraint_node_from_dict(spec, constraints):
    """
        Reconstruct a :class:`ConstraintNode` tree from the dict produced by
        :func:`constraint_node_to_dict`.

        :param: spec: the serialized tree
        :param: constraints: flat list of constraints, indexed as referenced in `spec`
    """
    node = ConstraintNode(
        name=spec["name"],
        constraints=[constraints[i] for i in spec.get("constraints", [])],
    )
    for child_spec in spec.get("children", []):
        child = constraint_node_from_dict(child_spec, constraints)
        child.parent = node
        node.children.append(child)
    return node


class Hierarchy:
    """
        An index over a :class:`ConstraintNode` tree, as used by :func:`hmarco` and
        :class:`IHMarco`: nodes are numbered 0..n-1 in depth-first preorder (the root is 0).

        Only leaves may carry constraints, and every leaf must carry at least one: a leaf is one
        primitive constraint. The leaves partition the constraints: a constraint (object) occurs
        in one leaf only. Full names (:meth:`ConstraintNode.get_full_name`) must be unique.

        Attributes, all indexed by node id:

        - ``node``: the :class:`ConstraintNode`;
        - ``name``: the full name: the names on the path from the root, root excluded, joined by
          spaces (the root's full name is the empty string);
        - ``parent``: parent id (-1 for the root); ``children``: tuple of child ids;
        - ``depth``: 0 for the root;
        - ``constraints``: for a leaf, its list of CPMpy constraints; ``[]`` for a group;
        - ``mask``: the leaf mask of all leaves at or below the node;
        - ``order``: the rank of the node when all nodes are sorted by full name. Iterating in
          this order (:meth:`sorted`) makes results independent of how sets happen to be
          ordered.

        Also: ``leaves`` (leaf ids in preorder), ``bit`` (leaf id -> bit position in a leaf
        mask) and ``by_name`` (full name -> node id).
    """

    def __init__(self, root):
        self.node, self.name, self.parent, self.children = [], [], [], []
        self.depth, self.constraints = [], []

        def add(node, parent, path):
            v = len(self.name)
            self.node.append(node)
            self.name.append(" ".join(path))
            self.parent.append(parent)
            self.children.append(())
            self.depth.append(len(path))
            self.constraints.append(list(node.constraints))
            kids = tuple(add(c, v, path + [c.name]) for c in node.children)
            self.children[v] = kids
            return v

        add(root, -1, [])
        n = len(self.name)
        self.leaves = [v for v in range(n) if len(self.children[v]) == 0]
        self.bit = {leaf: i for i, leaf in enumerate(self.leaves)}

        seen = set()
        for v in range(n):
            if len(self.children[v]) > 0 and len(self.constraints[v]) > 0:
                raise ValueError(f"group {self.name[v]!r} carries constraints; "
                                 f"only leaves may carry constraints")
            if len(self.children[v]) == 0 and len(self.constraints[v]) == 0:
                raise ValueError(f"leaf {self.name[v]!r} has no constraint")
            for c in self.constraints[v]:
                if id(c) in seen:
                    raise ValueError(f"a constraint of leaf {self.name[v]!r} occurs twice in "
                                     f"the hierarchy; the leaves must partition the constraints")
                seen.add(id(c))
        self.by_name = {self.name[v]: v for v in range(1, n)}
        if len(self.by_name) != n - 1:
            raise ValueError("the full names of the nodes are not unique")

        # Leaf masks, computed bottom-up (children have larger ids than their parent).
        self.mask = [0] * n
        for v in reversed(range(n)):
            if len(self.children[v]) > 0:
                for c in self.children[v]:
                    self.mask[v] |= self.mask[c]
            else:
                self.mask[v] = 1 << self.bit[v]

        self.order = [0] * n
        for rank, v in enumerate(sorted(range(n), key=lambda v: self.name[v])):
            self.order[v] = rank

        self._n_vars = {}

    @property
    def root(self):
        return 0

    def is_leaf(self, v):
        return not self.children[v]

    def ancestors(self, v):
        """The proper ancestors of v, from its parent up to (and excluding) the root."""
        out = []
        v = self.parent[v]
        while v > 0:
            out.append(v)
            v = self.parent[v]
        return out

    def is_below(self, v, a):
        """Whether v lies strictly below a."""
        return v != a and (self.mask[v] & ~self.mask[a]) == 0 and self.depth[v] > self.depth[a]

    def leaves_below(self, v):
        """The leaves at or below v, in preorder."""
        return [self.leaves[i] for i in bits(self.mask[v])]

    def leaves_of(self, nodes):
        """The leaves at or below the given nodes, as a list of leaf ids."""
        return [leaf for v in nodes for leaf in self.leaves_below(v)]

    def constraints_of(self, nodes):
        """The CPMpy constraints of the leaves at or below the given nodes."""
        return [c for leaf in self.leaves_of(nodes) for c in self.constraints[leaf]]

    def mask_of(self, nodes):
        m = 0
        for v in nodes:
            m |= self.mask[v]
        return m

    def sorted(self, nodes):
        """The nodes, sorted by full name."""
        return sorted(nodes, key=self.order.__getitem__)

    def names(self, nodes):
        """The full names of the nodes, sorted."""
        return [self.name[v] for v in self.sorted(nodes)]

    def n_vars(self, v):
        """The number of distinct variables in the constraints at or below v (cached).

        The shrink of :class:`IHMarco` tries to drop the nodes with most variables first, as
        :func:`marco` does."""
        if v not in self._n_vars:
            self._n_vars[v] = len(get_variables(self.constraints_of([v])))
        return self._n_vars[v]


def bits(mask):
    """The positions of the set bits of a mask, in increasing order."""
    out = []
    while mask != 0:
        low = mask & -mask
        out.append(low.bit_length() - 1)
        mask ^= low
    return out


@dataclass(frozen=True)
class Expl:
    """An explanation of a state: a GMUS or a GMCS, as a set of open node ids."""
    kind: str            # MUS or MCS
    groups: frozenset    # node ids


@dataclass(frozen=True)
class State:
    """An abstraction state: three disjoint sets of node ids whose union Π partitions the
    leaves."""
    open: frozenset
    background: frozenset
    relaxed: frozenset

    @property
    def pi(self):
        return self.open | self.background | self.relaxed


def initial_state(h):
    """The state in which the root's children are all open."""
    return State(frozenset(h.children[h.root]), frozenset(), frozenset())


def explore(h, st, g):
    """Replace the open group g by its children, all open."""
    assert g in st.open and len(h.children[g]) > 0
    return State((st.open - {g}) | frozenset(h.children[g]), st.background, st.relaxed)


def commit(h, st, gmcs):
    """Commit to the GMCS `gmcs`: relax its primitive constraints, prune the open nodes outside
    it, and keep its other nodes open."""
    assert gmcs <= st.open
    relax = frozenset(v for v in gmcs if h.is_leaf(v))
    return State(gmcs - relax, st.background | (st.open - gmcs), st.relaxed | relax)


def prune(st, groups):
    """Move the open nodes `groups` to the background."""
    assert groups and groups <= st.open
    return State(st.open - groups, st.background | groups, st.relaxed)


def partitioned(h, st):
    """The proper ancestors of the nodes of Π, excluding the root: the groups that were
    explored on the way to this state."""
    out = set()
    for v in st.pi:
        out.update(h.ancestors(v))
    return out


def explanations_after_commit(h, new_state):
    """The explanations of the state right after a commit, derived without solving.

    The only GMCS is the committed GMCS minus its primitive constraints, which is the new set
    of open nodes. Each of these nodes conflicts with the background on its own (by the
    minimality of the committed GMCS), so it is a GMUS on its own."""
    if len(new_state.open) == 0:
        return []
    return ([Expl(MCS, new_state.open)]
            + [Expl(MUS, frozenset([g])) for g in h.sorted(new_state.open)])

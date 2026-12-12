"""The simulated user (`user.py`)."""
import unittest

import cpmpy as cp

from ihexp.instance import make_scenario
from ihexp.user import User, alive_targets
from tests.helpers import make_instance


def tree():
    """root -> A -> (A1 -> a1, a2), (A2 -> a3);  root -> B -> b1.
    Targets T0 = {a1} and T1 = {a3}."""
    v = [cp.boolvar(name=f"u{i}") for i in range(4)]
    inst = make_instance(("root", [("A", [("A1", [("a1", v[0]), ("a2", v[1])]),
                                          ("A2", [("a3", v[2])])]),
                                   ("B", [("b1", v[3])])]), [])
    h = inst.hierarchy
    return h, make_scenario(h, 0, "test", [["A A1 a1"], ["A A2 a3"]])


class TestUser(unittest.TestCase):
    def test_closure(self):
        """Judging an item with a target below makes its ancestors acceptable, not its
        siblings; judging an item without one makes its whole subtree unacceptable."""
        h, scenario = tree()
        n = h.by_name
        user = User(h, scenario, lambda: 0b11)
        user.judge([n["A A1 a1"]])
        self.assertTrue(user.label(n["A A1"]) and user.label(n["A"]))
        self.assertIsNone(user.label(n["A A1 a2"]))         # siblings are not learnt
        self.assertIsNone(user.label(n["A A2"]))
        user.judge([n["B"]])
        self.assertIs(user.label(n["B"]), False)
        self.assertIs(user.label(n["B b1"]), False)         # the subtree of an unacceptable item

    def test_label_follows_the_alive_targets(self):
        """A judged item is acceptable exactly while a target below it is alive; an item known
        only through its descendants is acceptable while one of their targets is alive, and
        unknown otherwise."""
        h, scenario = tree()
        n = h.by_name
        alive = [0b11]
        user = User(h, scenario, lambda: alive[0])
        user.judge([n["A A1 a1"]])
        self.assertIs(user.label(n["A A1 a1"]), True)
        alive[0] = 0b10                                      # T0 is dead
        self.assertIs(user.label(n["A A1 a1"]), False)
        self.assertIsNone(user.label(n["A"]))
        alive[0] = 0b11                                      # a backtrack revives it
        self.assertIs(user.label(n["A A1 a1"]), True)
        self.assertIs(user.label(n["A"]), True)

    def test_judgements_in_order(self):
        """Items are judged in the given order, each with what the user knows at that moment:
        an item whose label became known earlier in the batch is not judged. Every judgement
        is reported with the label it gave."""
        h, scenario = tree()
        n = h.by_name
        judged = []
        user = User(h, scenario, lambda: 0b11, on_judge=lambda v, l: judged.append((v, l)))
        user.judge([n["A A1 a1"], n["A A1"], n["B"], n["B b1"], n["A A1 a1"]])
        self.assertEqual(judged, [(n["A A1 a1"], True), (n["B"], False)])

    def test_alive_targets(self):
        t0, t1 = 0b011, 0b110
        self.assertEqual(alive_targets([t0, t1], 0, 0), 0b11)
        self.assertEqual(alive_targets([t0, t1], 0b010, 0), 0b11)    # relaxed: in both
        self.assertEqual(alive_targets([t0, t1], 0b001, 0), 0b01)    # relaxed: only in t0
        self.assertEqual(alive_targets([t0, t1], 0, 0b100), 0b01)    # t1 in the background


if __name__ == "__main__":
    unittest.main()

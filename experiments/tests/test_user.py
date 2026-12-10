"""The simulated user (design §4)."""
import unittest

import cpmpy as cp

from ihexp.user import SimulatedUser
from tests.helpers import make_instance


def tree():
    """root -> A -> (A1 -> a1, a2), (A2 -> a3);  root -> B -> b1. S = {a1}."""
    v = [cp.boolvar(name=f"u{i}") for i in range(4)]
    inst = make_instance(("root", [("A", [("A1", [("a1", v[0]), ("a2", v[1])]),
                                          ("A2", [("a3", v[2])])]),
                                   ("B", [("b1", v[3])])]), [])
    h = inst.hierarchy
    return h, h.mask_of([h.by_name["A A1 a1"]])


class TestUser(unittest.TestCase):
    def test_m(self):
        h, S = tree()
        user = SimulatedUser(h, S, 0.5, "seed")
        n = h.by_name
        self.assertEqual(user.m(n["A"]), 1)                 # top-level group: δ^1
        self.assertEqual(user.m(n["A A1 a1"]), 3)           # depth 3, no context: δ^3
        user.known[n["A"]] = True
        self.assertEqual(user.m(n["A A1"]), 0)              # child of a known-acceptable group
        self.assertEqual(user.m(n["A A1 a1"]), 1)

    def test_closure(self):
        h, S = tree()
        n = h.by_name
        user = SimulatedUser(h, S, 1, "seed")
        user.judge([n["A A1 a1"]])
        self.assertTrue(user.label(n["A A1"]) and user.label(n["A"]))
        self.assertIsNone(user.label(n["A A1 a2"]))         # siblings are not learnt
        user.judge([n["B"]])
        self.assertIs(user.label(n["B b1"]), False)         # the subtree of an unacceptable group

    def test_one_draw_per_visit(self):
        h, S = tree()
        n = h.by_name
        failed = 0
        for seed in range(200):
            user = SimulatedUser(h, S, 0.5, f"s{seed}")
            user.judge([n["A"]])
            if user.label(n["A"]) is None:
                failed += 1
                user.judge([n["A"]])                        # same visit: no second draw
                self.assertIsNone(user.label(n["A"]))
                user.new_visit()
                for _ in range(50):                         # new visits: new draws
                    user.judge([n["A"]])
                    user.new_visit()
                self.assertIs(user.label(n["A"]), True)
        # About half of the first draws fail at δ = 0.5.
        self.assertTrue(70 < failed < 130, failed)

    def test_cost(self):
        h, S = tree()
        n = h.by_name
        draws = []
        user = SimulatedUser(h, S, 2, "seed", cost=True, on_draw=lambda v, l, k: draws.append(k))
        self.assertTrue(user.certain)
        user.judge([n["A A1 a1"]])                          # depth 3, no context: k = 4
        self.assertIs(user.label(n["A A1 a1"]), True)       # always learnt
        self.assertEqual(user.total_cost, 2 ** 4)
        user.judge([n["A A1 a2"]])                          # A1 is now known: k = 1
        self.assertEqual(user.total_cost, 2 ** 4 + 2)
        user.judge([n["B"]])                                # top-level group: k = 2
        self.assertIs(user.label(n["B"]), False)
        self.assertEqual(user.total_cost, 2 ** 4 + 2 + 2 ** 2)
        self.assertEqual(draws, [4, 1, 2])

    def test_order_within_a_visit(self):
        h, S = tree()
        n = h.by_name
        # δ = 0 except at first sight: once A is known, A1 is judged at once (m = 0) in the
        # same batch, since A comes first in name order.
        user = SimulatedUser(h, S, 0.0, "seed")
        user.known[n["A"]] = True
        user.judge(h.sorted([n["A A1"], n["A A1 a1"]]))
        self.assertIs(user.label(n["A A1"]), True)
        self.assertIs(user.label(n["A A1 a1"]), True)        # judged after A1 became known


if __name__ == "__main__":
    unittest.main()

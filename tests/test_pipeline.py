import unittest

from tools.catalog import ROOT
from tools.verify import evaluate, probe


class Pipeline(unittest.TestCase):
    def test_tis_net_directory_includes_regression_seeds(self):
        (result,) = probe(ROOT / "tests/fixtures/NEXUS.07.050.0.336-11-65.txt")
        self.assertEqual(result["puzzle"], "NEXUS.07.050.0")
        self.assertEqual(result["score"], [336, 11, 65])
        receipt = result["receipt"]
        self.assertNotIn("spec", receipt)
        self.assertGreaterEqual(receipt["ran"], 6006)
        self.assertLessEqual(
            {"200009", "200031", "200713", "201163", "204958", "207559"},
            set(receipt["ranges"][2:]),
        )

    def test_tournament_uses_numeric_lua_spec_seed(self):
        (result,) = probe(ROOT / "tests/fixtures/SPEC26159035.177-6-43.txt")
        self.assertEqual(result["puzzle"], "SPEC26159035")
        # A nonnumeric Lua Spec filename gives 174 cycles with base seed 0.
        self.assertEqual(result["score"], [177, 6, 43])
        receipt = result["receipt"]
        self.assertGreaterEqual(receipt["ran"], 6001)
        self.assertIn("222666", receipt["ranges"][2:])
        self.assertEqual(
            receipt["spec"],
            "a41839640766fd294358d4b06ce5f413fdbb8d75a905c4d9883cab3a47c9062f",
        )

    def test_real_save_and_duplicate(self):
        board = dict(entries=[])
        result = probe(ROOT / "tests/fixtures/10981.84-5-9.txt")
        self.assertEqual([e["puzzle"] for e in result], ["10981"])
        self.assertTrue(evaluate(board, result)[0]["accepted"])
        duplicate = [dict(result[0])]
        self.assertEqual(evaluate(board, duplicate)[0]["dominated_by"], [1])

    def test_hardcoded(self):
        result = probe(ROOT / "tests/fixtures/42656.155-7-61-h.txt")
        self.assertEqual(result[0]["category"], "h")
        self.assertTrue(evaluate(dict(entries=[]), result)[0]["accepted"])

    def test_invalid(self):
        self.assertEqual(probe(ROOT / "LICENSE"), [])

    def test_dominating_solution_link(self):
        from tools.verify import report

        board = dict(entries=[])
        a = dict(
            puzzle="10981",
            score=[84, 5, 9],
            category="normal",
            sha256="abc",
            receipt={"ran": 0, "first_failure": None},
        )
        evaluate(board, [a])
        decisions = evaluate(board, [dict(a, score=[85, 5, 9])])
        self.assertIn("[84/5/9](solutions/10981/10981.84-5-9.txt)", report(decisions))

import unittest

from tools.board import frontier


def entry(score, category="normal", sha="abc", puzzle="10981"):
    return dict(score=score, category=category, sha256=sha, puzzle=puzzle)


class Board(unittest.TestCase):
    def test_tradeoff_and_cross_category(self):
        a, b, c = [entry(s) for s in ([432, 10, 95], [451, 9, 71], [508, 8, 62])]
        d = entry([400, 9, 71], "c")
        self.assertEqual(
            frontier(
                [
                    a,
                    b,
                    c,
                    d,
                    entry(b["score"], "c"),
                    entry(d["score"], "h"),
                    entry(b["score"], sha="def"),
                ]
            ),
            [a, b, c, d],
        )

    def test_placeholder_and_rollback(self):
        old = entry([42, 5, 9], sha=None)
        program = entry([42, 5, 9])
        better = entry([42, 4, 9])
        self.assertEqual(frontier([old, program]), [program])
        self.assertEqual(frontier([old, program, better]), [better])
        better["disqualified"] = "invalid"
        self.assertEqual(frontier([old, program, better]), [program])

    def test_polyglot_and_restoration(self):
        from tools.board import accept, refresh

        board = {"entries": []}
        first = entry([100, 4, 8])
        second = entry([100, 4, 8], puzzle="20176")
        self.assertEqual(accept(board, [first, second]), [first, second])
        self.assertFalse(accept(board, [entry([100, 4, 8], sha="xyz")]))
        better = entry([99, 4, 8], sha="xyz")
        accept(board, [better])
        self.assertTrue(first["file"].startswith("archive/"))
        better["disqualified"] = "test"
        refresh(board)
        self.assertEqual(first["file"], "solutions/10981/10981.100-4-8.txt")

    def test_summary(self):
        from tools.catalog import SEGMENT_MAP
        from tools.pages import summary

        rows = []
        for score in [[100, 4, 20], [100, 8, 10], [100, 5, 12], [100, 6, 11]]:
            rows.append(dict(entry(score), credits="Alice", file="save.txt"))
        table = summary(SEGMENT_MAP["puzzles"], rows, "")
        self.assertIn("[📄 **100**/4/20 Alice](save.txt)", table)
        self.assertIn("[📄 **100**/8/10 Alice](save.txt)", table)
        self.assertIn("[📄 **100**/5/12 Alice](save.txt)", table)
        self.assertNotIn("100**/6/11", table)

    def test_full_page_highlights_all_tied_minima(self):
        from tools.pages import link

        e = dict(entry([100, 4, 20]), credits="Alice", file="save.txt")
        self.assertEqual(
            link(e, "../", {0, 1}), "[📄 **100**/**4**/20 Alice](../save.txt)"
        )

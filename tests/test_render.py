import unittest

from sbautosave.render import frontmatter, render_turns, session_header, slugify
from sbautosave.state import SessionState
from tests.helpers import turn


class TestRender(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(slugify("Автозбереження сесій у second-brain"),
                         "avtozberezhennya-sesiy-u-second-brain")
        self.assertEqual(slugify("Щоденник: Ґанок!"), "shchodennyk-ganok")
        self.assertEqual(slugify("Пам'ять — Їжак"), "pamyat-yizhak")
        self.assertLessEqual(len(slugify("дуже " * 40)), 60)
        self.assertFalse(slugify("дуже " * 40).endswith("-"))

    def test_render_groups_same_role(self):
        out = render_turns([turn("user", "hello"), turn("assistant", "one", mm=41),
                            turn("assistant", "two", mm=42)], None)
        self.assertEqual(out.count("### "), 2)
        self.assertIn("### 20:40 — User\n\nhello\n", out)
        self.assertIn("### 20:41 — Claude\n\none\n\ntwo\n", out)

    def test_render_continues_prev_role(self):
        out = render_turns([turn("assistant", "next")], "assistant")
        self.assertNotIn("###", out)
        self.assertIn("next", out)

    def test_render_redacts(self):
        out = render_turns([turn("user", "password=x1y2z3")], None)
        self.assertIn("[redacted]", out)
        self.assertNotIn("x1y2z3", out)

    def test_frontmatter_escapes_quotes(self):
        fm = frontmatter({"type": "Session", "title": 'He said "yes" \\ no', "tags": ["a", "b"],
                          "related_topics": []})
        self.assertTrue(fm.startswith("---\n") and fm.endswith("---\n"))
        self.assertIn('title: "He said \\"yes\\" \\\\ no"', fm)
        self.assertIn('tags: ["a", "b"]', fm)
        self.assertIn("related_topics: []", fm)

    def test_numeric_tags_quoted(self):
        fm = frontmatter({"tags": ["12345", "tracker"], "related_topics": ["02_Areas/x"]})
        self.assertIn('tags: ["12345", "tracker"]', fm)
        self.assertIn('related_topics: ["02_Areas/x"]', fm)

    def test_session_header(self):
        st = SessionState(session_id="2fca0fc5-b916", transcript_path="/t.jsonl", cwd="/home/u/projects/x",
                          started_at="2026-11-21T18:39:56+00:00")
        h = session_header(st)
        self.assertIn("type: Daily Log\n", h)
        self.assertIn("generator: sb-autosave\n", h)
        self.assertRegex(h, r"\ntimestamp: 20\d\d-\d\d-\d\dT[0-9:]+\+00:00\n")
        self.assertIn('description: "Claude Code session · /home/u/projects/x · 2026-11-21"', h)
        self.assertIn('session_id: "2fca0fc5-b916"', h)
        self.assertIn("timestamp:", h)
        self.assertTrue(h.endswith("# Session 2026-11-21 (2fca0fc5)\n\n"))


if __name__ == "__main__":
    unittest.main()

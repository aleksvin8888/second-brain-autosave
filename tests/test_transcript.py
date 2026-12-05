import json
import tempfile
import unittest
from pathlib import Path

from sbautosave.transcript import read_turns

FIX = Path(__file__).parent / "fixtures"


class TestTranscript(unittest.TestCase):
    def test_reads_user_and_assistant_only(self):
        turns, off = read_turns(FIX / "basic.jsonl", 0)
        self.assertEqual(
            [t.role for t in turns],
            ["user", "assistant", "assistant", "user", "assistant", "assistant"],
        )
        self.assertEqual(off, (FIX / "basic.jsonl").stat().st_size)

    def test_strips_system_reminder_thinking_meta_sidechain(self):
        text = "\n".join(t.text for t in read_turns(FIX / "basic.jsonl", 0)[0])
        for bad in ("<system-reminder>", "noise", "away_summary", "secret thoughts",
                    "Base directory", "subagent", "a.md"):
            self.assertNotIn(bad, text)

    def test_tool_use_rendered_as_one_line(self):
        turns = read_turns(FIX / "basic.jsonl", 0)[0]
        self.assertEqual(turns[1].text, "`[Bash] List the vault`")
        self.assertEqual(turns[4].text, "`[Edit] /home/u/x.md`\nUse `power search`.")

    def test_tool_error_and_image_markers(self):
        turns = read_turns(FIX / "basic.jsonl", 0)[0]
        self.assertEqual(turns[3].text, "and how do I search?\n[image]")
        self.assertEqual(turns[5].text, "`[tool error]`")

    def test_user_text_verbatim_with_timestamp(self):
        t = read_turns(FIX / "basic.jsonl", 0)[0][0]
        self.assertEqual(t.text, "explain what a vault is")
        self.assertEqual(t.uuid, "u1")
        self.assertEqual(t.ts.isoformat(), "2026-11-21T18:39:56.902000+00:00")

    def test_partial_last_line_not_consumed(self):
        p = FIX / "partial.jsonl"
        turns, off = read_turns(p, 0)
        self.assertEqual(off, (FIX / "basic.jsonl").stat().st_size)
        self.assertLess(off, p.stat().st_size)
        self.assertEqual(read_turns(p, off), ([], off))

    def test_resume_from_offset_no_duplicates(self):
        full = (FIX / "basic.jsonl").read_bytes()
        lines = full.splitlines(keepends=True)
        mid = sum(len(x) for x in lines[:6])
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.jsonl"
            p.write_bytes(full[:mid])
            a, off = read_turns(p, 0)
            self.assertEqual(off, mid)
            p.write_bytes(full)
            b, _ = read_turns(p, off)
        self.assertEqual(a + b, read_turns(FIX / "basic.jsonl", 0)[0])


def _rec(content, **kw):
    d = {"type": "user", "uuid": "r", "timestamp": "2026-11-21T18:00:00Z", "isSidechain": False,
         "message": {"role": "user", "content": content}}
    d.update(kw)
    return json.dumps(d, ensure_ascii=False) + "\n"


class TestTranscriptReview(unittest.TestCase):
    def parse(self, *lines):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.jsonl"
            p.write_text("".join(lines))
            return read_turns(p, 0)[0]

    def test_long_bash_secret_masked_before_truncation(self):
        tok = "a3f9" * 12
        cmd = "echo " + "x" * 100 + " " + tok
        line = json.dumps({"type": "assistant", "uuid": "a", "timestamp": "2026-11-21T18:00:00Z",
                           "message": {"role": "assistant", "content": [
                               {"type": "tool_use", "name": "Bash", "input": {"command": cmd}}]}}) + "\n"
        text = self.parse(line)[0].text
        self.assertNotIn(tok[:12], text)

    def test_skips_compact_summary_and_harness_records(self):
        turns = self.parse(
            _rec("This session is being continued from a previous conversation...", isCompactSummary=True),
            _rec("<task-notification>\n<task-id>x</task-id>\n</task-notification>"),
            _rec("<local-command-stdout>output</local-command-stdout>"),
            _rec([{"type": "text", "text": "<task-notification>x</task-notification>"}]),
            _rec("a real question"),
        )
        self.assertEqual([t.text for t in turns], ["a real question"])

    def test_command_wrapper_collapsed(self):
        turns = self.parse(_rec("<command-message>loop</command-message>\n<command-name>/loop</command-name>\n"
                                "<command-args>5m /foo</command-args>"))
        self.assertEqual(turns[0].text, "`/loop 5m /foo`")


if __name__ == "__main__":
    unittest.main()

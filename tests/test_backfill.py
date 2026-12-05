import json
import os
from pathlib import Path

from sbautosave.backfill import discover, run
from sbautosave.state import load_state, save_state, SessionState
from tests.helpers import ROOT, EnvCase

GOOD = {"title": "Import", "section": "03_Resources", "topic": "misc", "related_topics": [], "tags": []}


def write_tr(path: Path, sid: str, n_user: int, day: int, cwd="/home/u/projects/p", extra=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"type": "permission-mode", "sessionId": sid})]
    for i in range(n_user + extra):
        lines.append(json.dumps({"type": "user", "uuid": f"{sid}-{i}", "sessionId": sid, "cwd": cwd,
                                 "timestamp": f"2026-10-{day:02d}T10:{i:02d}:00Z",
                                 "message": {"role": "user", "content": f"question {i}"}}))
    path.write_text("\n".join(lines) + "\n")


class TestBackfill(EnvCase):
    def setUp(self):
        super().setUp()
        self.projects = self.state.parent / "projects"
        self.snap = self.state.parent / "snap"
        self.calls = self.state / "calls.log"
        self._env = {"SB_PROJECTS_DIR": str(self.projects), "SB_SNAPSHOT_DIR": str(self.snap),
                     "SB_CLAUDE_BIN": str(ROOT / "tests/fake_claude.py"), "SB_POWER_BIN": "/bin/true",
                     "FAKE_CLAUDE_LOG": str(self.calls), "FAKE_CLAUDE_RESULT": json.dumps(GOOD)}
        os.environ.update(self._env)

    def tearDown(self):
        for k in self._env:
            os.environ.pop(k, None)
        super().tearDown()

    def ncalls(self):
        return len(self.calls.read_text().splitlines()) if self.calls.exists() else 0

    def test_discover_skips_subagents_and_existing(self):
        write_tr(self.projects / "-p/aaa.jsonl", "aaa", 2, 5)
        write_tr(self.projects / "-p/aaa/subagents/agent-1.jsonl", "aaa", 2, 5)
        write_tr(self.projects / "-p/bbb.jsonl", "bbb", 2, 3)
        write_tr(self.projects / "-p/ccc.jsonl", "ccc", 2, 4)
        save_state(SessionState(session_id="ccc", transcript_path="x", cwd="/"))
        found = discover(self.projects, self.snap, active={"zzz"})
        self.assertEqual([f[0] for f in found], ["bbb", "aaa"])  # oldest first
        self.assertEqual(found[0][2], "/home/u/projects/p")

    def test_discover_skips_active(self):
        write_tr(self.projects / "-p/aaa.jsonl", "aaa", 2, 5)
        self.assertEqual(discover(self.projects, self.snap, active={"aaa"}), [])

    def test_discover_prefers_longer_duplicate(self):
        write_tr(self.snap / "-p/aaa.jsonl", "aaa", 2, 5)
        write_tr(self.projects / "-p/aaa.jsonl", "aaa", 2, 5, extra=3)
        found = discover(self.projects, self.snap, active=set())
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0][1], self.projects / "-p/aaa.jsonl")

    def test_dry_run_writes_nothing(self):
        write_tr(self.snap / "-p/aaa.jsonl", "aaa", 2, 5)
        run(dry_run=True, active=set())
        self.assertFalse(any(self.vault.rglob("*.md")))
        self.assertIsNone(load_state("aaa"))
        self.assertEqual(self.ncalls(), 1)

    def test_real_run_uses_cache_no_second_model_call(self):
        write_tr(self.snap / "-p/aaa.jsonl", "aaa", 2, 5)
        run(dry_run=True, active=set())
        run(dry_run=False, active=set())
        self.assertEqual(self.ncalls(), 1)
        st = load_state("aaa")
        self.assertEqual(st.note_path, "03_Resources/misc/2026-10-05-import.md")
        self.assertIn("backfill", (self.vault / ".git").exists() and os.popen(
            f"git -C {self.vault} log --format=%s").read())

    def test_trivial_session_stays_in_inbox_without_model(self):
        write_tr(self.snap / "-p/aaa.jsonl", "aaa", 1, 5)
        run(dry_run=False, active=set())
        self.assertEqual(self.ncalls(), 0)
        self.assertTrue(load_state("aaa").note_path.startswith("00_Inbox/2026-10-05"))

    def test_resume_after_interrupt(self):
        for i, sid in enumerate(("a1", "a2", "a3")):
            write_tr(self.snap / f"-p/{sid}.jsonl", sid, 2, 5 + i)
        run(dry_run=False, active=set(), limit=1)
        self.assertIsNotNone(load_state("a1"))
        self.assertIsNone(load_state("a2"))
        run(dry_run=False, active=set())
        self.assertIsNotNone(load_state("a3"))
        self.assertEqual(self.ncalls(), 3)

    def test_dry_run_feeds_previous_topics_to_model(self):
        write_tr(self.snap / "-p/a1.jsonl", "a1", 2, 5)
        write_tr(self.snap / "-p/a2.jsonl", "a2", 2, 6)
        run(dry_run=True, active=set())
        calls = [json.loads(x) for x in self.calls.read_text().splitlines()]
        self.assertNotIn("03_Resources/misc", calls[0]["prompt"])
        self.assertIn("- 03_Resources/misc", calls[1]["prompt"])

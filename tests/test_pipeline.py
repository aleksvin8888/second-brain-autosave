import json
import os
import subprocess
import threading
from pathlib import Path

from sbautosave.pipeline import process_session
from sbautosave.state import load_state
from tests.helpers import ROOT, EnvCase

SID = "2fca0fc5-b916-42e2-a0cd-455b251cfe15"
GOOD = {"title": "Test session", "section": "01_Projects", "topic": "demo", "related_topics": [], "tags": ["t"]}


def rec(role, text, n):
    return json.dumps({"type": role, "uuid": f"{role}{n}", "isSidechain": False, "sessionId": SID,
                       "timestamp": f"2026-11-21T18:{n:02d}:00Z", "cwd": "/home/u/projects/demo",
                       "message": {"role": role, "content": text}}, ensure_ascii=False) + "\n"


class TestPipeline(EnvCase):
    def setUp(self):
        super().setUp()
        self.tr = self.state / "t.jsonl"
        self.calls = self.state / "calls.log"
        self._env = {"SB_CLAUDE_BIN": str(ROOT / "tests/fake_claude.py"), "SB_POWER_BIN": "/bin/true",
                     "FAKE_CLAUDE_LOG": str(self.calls), "FAKE_CLAUDE_RESULT": json.dumps(GOOD)}
        os.environ.update(self._env)

    def tearDown(self):
        for k in self._env:
            os.environ.pop(k, None)
        os.environ.pop("SB_AUTOSAVE_CHILD", None)
        super().tearDown()

    def add(self, *lines):
        with open(self.tr, "a") as f:
            f.writelines(lines)

    def ncalls(self):
        return len(self.calls.read_text().splitlines()) if self.calls.exists() else 0

    def run_(self, trigger="idle"):
        return process_session(self.tr, SID, "/home/u/projects/demo", trigger)

    def git_log(self):
        return subprocess.run(["git", "-C", str(self.vault), "log", "--format=%s"],
                              capture_output=True, text=True).stdout

    def test_first_run_writes_inbox_without_classify(self):
        self.add(rec("user", "first question", 1), rec("assistant", "answer", 2))
        self.run_()
        self.assertTrue((self.vault / "00_Inbox/2026-11-21-2fca0fc5.md").exists())
        self.assertEqual(self.ncalls(), 0)
        self.assertIn("baseline", self.git_log())

    def test_end_removes_marks_and_lock(self):
        self.add(rec("user", "first question", 1), rec("assistant", "answer", 2))
        self.run_("idle")
        self.assertTrue((self.state / "pending" / SID).exists())
        self.run_("end")
        self.assertFalse((self.state / "pending" / SID).exists())
        self.assertFalse((self.state / "locks" / f"{SID}.lock").exists())

    def test_classifies_after_second_user_turn(self):
        self.add(rec("user", "first", 1), rec("assistant", "a1", 2))
        self.run_()
        self.add(rec("user", "second", 3), rec("assistant", "a2", 4))
        self.run_()
        st = load_state(SID)
        self.assertEqual(st.note_path, "01_Projects/demo/2026-11-21-test-session.md")
        text = (self.vault / st.note_path).read_text()
        for w in ("first", "a1", "second", "a2"):
            self.assertEqual(text.count(w), 1)
        self.assertTrue((self.vault / "01_Projects/demo/_topic.md").exists())
        self.assertIn("autosave: Test session (idle)", self.git_log())

    def test_idle_after_classified_does_not_call_model(self):
        self.add(rec("user", "1", 1), rec("user", "2", 2))
        self.run_()
        self.add(rec("assistant", "more", 3), rec("user", "3", 4))
        self.run_()
        self.assertEqual(self.ncalls(), 1)

    def test_end_reclassifies_only_if_new_content(self):
        self.add(rec("user", "1", 1), rec("user", "2", 2))
        self.run_()
        self.run_("end")
        self.assertEqual(self.ncalls(), 1)
        self.add(rec("assistant", "new", 3))
        os.environ["FAKE_CLAUDE_RESULT"] = json.dumps({**GOOD, "section": "02_Areas", "topic": "other"})
        self.run_("end")
        self.assertEqual(self.ncalls(), 2)
        self.assertTrue(load_state(SID).note_path.startswith("02_Areas/other/"))

    def test_no_new_lines_no_commit(self):
        self.add(rec("user", "1", 1))
        self.run_()
        before = self.git_log()
        self.run_()
        self.assertEqual(self.git_log(), before)

    def test_concurrent_runs_no_duplicates(self):
        self.add(*[rec("user" if i % 2 else "assistant", f"turn-{i}", i) for i in range(1, 40)])
        ts = [threading.Thread(target=self.run_) for _ in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        text = (self.vault / load_state(SID).note_path).read_text()
        for i in range(1, 40):
            self.assertEqual(text.count(f"turn-{i}\n"), 1, i)

    def test_bad_model_output_keeps_inbox(self):
        os.environ["FAKE_CLAUDE_RESULT"] = "not json"
        self.add(rec("user", "1", 1), rec("user", "2", 2))
        self.run_()
        st = load_state(SID)
        self.assertTrue(st.note_path.startswith("00_Inbox/"))
        self.assertFalse(st.classified)
        os.environ["FAKE_CLAUDE_RESULT"] = json.dumps(GOOD)
        self.add(rec("assistant", "x", 3))
        self.run_()
        self.assertTrue(load_state(SID).note_path.startswith("01_Projects/demo/"))

    def test_child_guard_exits(self):
        self.add(rec("user", "1", 1))
        env = {**os.environ, "SB_AUTOSAVE_CHILD": "1"}
        r = subprocess.run([str(ROOT / "bin/sb-autosave"), "run", "--transcript", str(self.tr), "--session", SID,
                            "--cwd", "/x", "--trigger", "idle"], env=env)
        self.assertEqual(r.returncode, 0)
        self.assertFalse((self.vault / "00_Inbox").exists())

    def test_cli_run_and_status(self):
        self.add(rec("user", "1", 1))
        r = subprocess.run([str(ROOT / "bin/sb-autosave"), "run", "--transcript", str(self.tr), "--session", SID,
                            "--cwd", "/x", "--trigger", "manual"], env=dict(os.environ))
        self.assertEqual(r.returncode, 0)
        out = subprocess.run([str(ROOT / "bin/sb-autosave"), "status"], capture_output=True, text=True,
                             env=dict(os.environ)).stdout
        self.assertIn(SID[:8], out)
        self.assertIn("Inbox", out)

    def test_pipeline_normalizes_section_and_aliases(self):
        (self.vault / "02_Areas/demo").mkdir(parents=True)
        self.add(rec("user", "1", 1), rec("user", "2", 2))
        self.run_()
        self.assertTrue(load_state(SID).note_path.startswith("02_Areas/demo/"))
        (self.state / "topic-aliases.json").write_text('{"02_Areas/demo": "02_Areas/merged"}')
        self.add(rec("assistant", "x", 3))
        self.run_("end")
        self.assertTrue(load_state(SID).note_path.startswith("02_Areas/merged/"))

    def test_bad_types_from_model_do_not_duplicate_text(self):
        os.environ["FAKE_CLAUDE_RESULT"] = json.dumps({**GOOD, "tags": 5, "related_topics": "x"})
        self.add(rec("user", "first-unique", 1), rec("user", "second-unique", 2))
        for _ in range(3):
            self.run_()
        text = (self.vault / load_state(SID).note_path).read_text()
        self.assertEqual(text.count("second-unique"), 1)

    def test_crash_in_classifier_does_not_duplicate_text(self):
        def boom(conv, vault):
            raise KeyError("unexpected failure")
        self.add(rec("user", "a-1", 1), rec("user", "a-2", 2))
        for _ in range(2):
            process_session(self.tr, SID, "/x", "idle", classifier=boom)
        text = (self.vault / load_state(SID).note_path).read_text()
        self.assertEqual(text.count("a-2"), 1)

    def test_concurrent_classification_of_many_sessions_keeps_registry(self):
        from sbautosave.state import load_registry
        trs = []
        for k in range(8):
            p = self.state / f"t{k}.jsonl"
            sid = f"{k:08d}-0000"
            p.write_text("".join(json.dumps({"type": "user", "uuid": f"{sid}{i}", "timestamp": f"2026-11-21T18:0{i}:00Z",
                                             "message": {"role": "user", "content": f"q{i}"}}) + "\n" for i in range(2)))
            trs.append((p, sid))
        ts = [threading.Thread(target=process_session, args=(p, sid, "/x", "idle")) for p, sid in trs]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(load_registry()), 8)
        hub = (self.vault / "01_Projects/demo/_topic.md").read_text()
        self.assertEqual(hub.count("- 2026-11-21"), 8)

    def test_busy_end_trigger_is_not_downgraded(self):
        from sbautosave.state import session_lock
        self.add(rec("user", "1", 1), rec("user", "2", 2))
        self.run_()                       # classified on idle
        self.add(rec("assistant", "tail", 3))
        os.environ["FAKE_CLAUDE_RESULT"] = json.dumps({**GOOD, "section": "02_Areas", "topic": "fin"})
        with session_lock(SID):
            self.assertEqual(self.run_("end"), "busy")
        self.run_("idle")                 # the lock owner must pick up the deferred end
        self.assertEqual(self.ncalls(), 2)
        st = load_state(SID)
        self.assertTrue(st.note_path.startswith("02_Areas/fin/"))
        self.assertIn("tail", (self.vault / st.note_path).read_text())

    def test_pending_left_by_busy_call_is_processed_later(self):
        from sbautosave.state import session_lock
        self.add(rec("user", "1", 1))
        with session_lock(SID):
            self.assertEqual(self.run_("end"), "busy")
        self.add(rec("assistant", "after", 2))
        self.run_("idle")
        self.assertIn("after", (self.vault / load_state(SID).note_path).read_text())
        self.assertFalse(any(p.is_file() for p in (self.state / "pending").rglob("*")))

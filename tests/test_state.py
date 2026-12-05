from sbautosave.state import (SessionState, load_registry, load_state, save_registry, save_state,
                              session_lock)
from sbautosave.vault import write_session_file
from tests.helpers import EnvCase


def _st():
    return SessionState(session_id="2fca0fc5-b916-42e2-a0cd-455b251cfe15", transcript_path="/t.jsonl",
                        cwd="/home/u", started_at="2026-11-21T18:39:56+00:00")


class TestState(EnvCase):
    def test_state_roundtrip(self):
        st = _st()
        st.offset = 42
        st.related = ["02_Areas/net"]
        save_state(st)
        self.assertEqual(load_state(st.session_id), st)
        self.assertIsNone(load_state("nope"))

    def test_registry_roundtrip(self):
        self.assertEqual(load_registry(), {})
        save_registry({"s": {"path": "a.md"}})
        self.assertEqual(load_registry(), {"s": {"path": "a.md"}})

    def test_session_lock_nonblocking(self):
        with session_lock("s1") as got:
            self.assertTrue(got)
            with session_lock("s1") as again:
                self.assertFalse(again)
        with session_lock("s1") as got2:
            self.assertTrue(got2)

    def test_write_session_file_creates_in_inbox_then_appends(self):
        st = _st()
        write_session_file(st, "### 20:39 — User\n\nfirst\n\n")
        self.assertEqual(st.note_path, "00_Inbox/2026-11-21-2fca0fc5.md")
        write_session_file(st, "second\n\n")
        text = (self.vault / st.note_path).read_text()
        self.assertEqual(text.count("type: Daily Log"), 1)
        self.assertTrue(text.endswith("first\n\nsecond\n\n"))

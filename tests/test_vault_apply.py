from sbautosave.classify import Classification
from sbautosave.state import SessionState, load_registry
from sbautosave.vault import apply_classification, render_hub, write_session_file
from tests.helpers import EnvCase

BODY = "### 20:39 — User\n\nhello\n\n"


def mk(sid="aaaaaaaa-1", started="2026-11-21T18:39:56+00:00", cwd="/home/u"):
    st = SessionState(session_id=sid, transcript_path="/t", cwd=cwd, started_at=started)
    write_session_file(st, BODY)
    return st


class TestApply(EnvCase):
    def apply(self, st, c):
        for t in apply_classification(st, c):
            render_hub(t, load_registry())

    def test_moves_from_inbox_to_topic(self):
        st = mk()
        self.apply(st, Classification("Session autosave", "01_Projects", "power-framework", [], ["power"]))
        self.assertEqual(st.note_path, "01_Projects/power-framework/2026-11-21-session-autosave.md")
        self.assertFalse(any((self.vault / "00_Inbox").glob("*.md")))
        text = (self.vault / st.note_path).read_text()
        self.assertIn('topic: "01_Projects/power-framework"', text)
        self.assertIn('title: "Session autosave"', text)
        self.assertTrue(text.endswith("# Session autosave\n\n" + BODY))
        self.assertTrue(st.classified)
        self.assertEqual(load_registry()[st.session_id]["path"], st.note_path)

    def test_hub_lists_sessions_sorted_and_related(self):
        a = mk("a", "2026-11-22T10:00:00+00:00")
        b = mk("b", "2026-11-20T10:00:00+00:00")
        c = mk("c", "2026-11-21T10:00:00+00:00")
        self.apply(a, Classification("Second", "01_Projects", "pf", [], []))
        self.apply(b, Classification("First", "01_Projects", "pf", [], []))
        self.apply(c, Classification("Network", "02_Areas", "net", ["01_Projects/pf"], []))
        hub = (self.vault / "01_Projects/pf/_topic.md").read_text()
        self.assertIn("type: Project\n", hub)
        self.assertIn("generator: sb-autosave\n", hub)
        self.assertRegex(hub, r"\ntimestamp: 20[0-9T:+-]+\n")
        self.assertIn("type: Area\n", (self.vault / "02_Areas/net/_topic.md").read_text())
        sessions = hub.split("## Sessions")[1].split("## Also mentioned in")[0]
        self.assertLess(sessions.index("First"), sessions.index("Second"))
        self.assertIn("- 2026-11-20 · [[2026-11-20-first|First]]", sessions)
        self.assertIn("[[2026-11-21-network|Network]]", hub.split("## Also mentioned in")[1])

    def test_reclassify_moves_again_and_cleans_old_hub(self):
        st = mk()
        self.apply(st, Classification("Topic", "01_Projects", "old-topic", [], []))
        self.apply(st, Classification("Topic", "02_Areas", "new-topic", [], []))
        self.assertTrue((self.vault / "02_Areas/new-topic/2026-11-21-topic.md").exists())
        self.assertFalse((self.vault / "01_Projects/old-topic").exists())
        self.assertIn("2026-11-21-topic", (self.vault / "02_Areas/new-topic/_topic.md").read_text())

    def test_same_classification_keeps_path(self):
        st = mk()
        c = Classification("Topic", "01_Projects", "t", [], [])
        self.apply(st, c)
        p = st.note_path
        self.apply(st, c)
        self.assertEqual(st.note_path, p)

    def test_name_collision_gets_suffix(self):
        a, b = mk("a"), mk("b")
        self.apply(a, Classification("Topic", "01_Projects", "t", [], []))
        self.apply(b, Classification("Topic", "01_Projects", "t", [], []))
        self.assertEqual(b.note_path, "01_Projects/t/2026-11-21-topic-2.md")

    def test_never_touches_foreign_files(self):
        foreign = self.vault / "01_Projects/t/my-own-note.md"
        foreign.parent.mkdir(parents=True)
        foreign.write_text("mine")
        mtime = foreign.stat().st_mtime_ns
        st = mk()
        self.apply(st, Classification("Topic", "01_Projects", "t", [], []))
        self.apply(st, Classification("Topic", "02_Areas", "x", [], []))
        self.assertEqual(foreign.read_text(), "mine")
        self.assertEqual(foreign.stat().st_mtime_ns, mtime)
        self.assertTrue(foreign.parent.exists())

import json
import os
import subprocess
import time
from datetime import datetime, timezone

from sbautosave.context import build_context
from sbautosave.state import save_registry
from tests.helpers import ROOT, EnvCase

NOW = datetime(2026, 11, 21, 12, 0, tzinfo=timezone.utc)


def entry(date, title, project="/home/u", topic="t"):
    return {"path": f"01_Projects/{topic}/{date}-x.md", "title": title, "date": date, "section": "01_Projects",
            "topic": topic, "related": [], "project": project}


class TestContext(EnvCase):
    def test_context_only_last_6_days(self):
        save_registry({"a": entry("2026-11-21", "Fresh"), "b": entry("2026-11-15", "Boundary"),
                       "c": entry("2026-11-14", "Old")})
        out = build_context("/home/u", NOW)
        self.assertIn("Fresh", out)
        self.assertIn("Boundary", out)
        self.assertNotIn("Old", out)
        self.assertIn("search_vault_tool", out)

    def test_context_current_project_first(self):
        save_registry({"a": entry("2026-11-21", "Other project", "/other"),
                       "b": entry("2026-11-20", "My project", "/home/u/projects/x")})
        out = build_context("/home/u/projects/x", NOW)
        self.assertLess(out.index("My project"), out.index("Other project"))

    def test_context_newest_first(self):
        save_registry({"a": entry("2026-11-19", "Earlier"), "b": entry("2026-11-21", "Later")})
        out = build_context("/x", NOW)
        self.assertLess(out.index("Later"), out.index("Earlier"))

    def test_context_size_limit(self):
        save_registry({str(i): entry("2026-11-20", f"A very long session title number {i} " * 3) for i in range(200)})
        out = build_context("/x", NOW)
        self.assertLessEqual(len(out.encode()), 3072)
        self.assertIn("more sessions", out)
        self.assertIn("search_vault_tool", out)

    def test_context_empty_registry(self):
        out = build_context("/x", NOW)
        self.assertIn("search_vault_tool", out)


class TestHook(EnvCase):
    def hook(self, payload: str, **env):
        t = time.monotonic()
        env = {k: v for k, v in dict(os.environ, SB_POWER_BIN="/bin/true", **env).items() if v is not None}
        r = subprocess.run([str(ROOT / "bin/sb-autosave"), "hook"], input=payload, capture_output=True,
                           text=True, env=env)
        return r, time.monotonic() - t

    def test_hook_returns_fast_and_spawns(self):
        tr = self.state / "t.jsonl"
        tr.write_text(json.dumps({"type": "user", "uuid": "u1", "timestamp": "2026-11-21T18:00:00Z",
                                  "message": {"role": "user", "content": "hello from hook"}}) + "\n")
        r, dt = self.hook(json.dumps({"hook_event_name": "Notification", "session_id": "abcdef12-0000",
                                      "transcript_path": str(tr), "cwd": "/x",
                                      "notification_type": "idle_prompt"}))
        self.assertEqual(r.returncode, 0)
        self.assertLess(dt, 1.0)
        target = self.vault / "00_Inbox/2026-11-21-abcdef12.md"
        for _ in range(50):
            if target.exists():
                break
            time.sleep(0.1)
        self.assertIn("hello from hook", target.read_text())

    def test_hook_session_start_prints_context(self):
        save_registry({"a": entry(datetime.now(timezone.utc).strftime("%Y-%m-%d"), "Today")})
        r, _ = self.hook(json.dumps({"hook_event_name": "SessionStart", "session_id": "s", "cwd": "/x",
                                     "transcript_path": "/nonexistent"}))
        self.assertEqual(r.returncode, 0)
        self.assertIn("Today", r.stdout)

    def test_hook_bad_stdin_exit0(self):
        r, _ = self.hook("this is not json")
        self.assertEqual(r.returncode, 0)
        r, _ = self.hook(json.dumps({"hook_event_name": "PreCompact"}))
        self.assertEqual(r.returncode, 0)

    def test_log_file_only_with_sb_log(self):
        logf = self.state / "autosave.log"
        self.hook("this is not json", SB_LOG=None)
        self.assertFalse(logf.exists())
        self.hook("this is not json", SB_LOG="1")
        self.assertIn("invalid JSON", logf.read_text())

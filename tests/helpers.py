import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from sbautosave.transcript import Turn

ROOT = Path(__file__).resolve().parent.parent


def turn(role, text, hh=18, mm=40, uuid="x"):
    return Turn(role=role, ts=datetime(2026, 11, 21, hh, mm, tzinfo=timezone.utc), text=text, uuid=uuid)


class EnvCase(unittest.TestCase):
    """Temporary vault and state, isolated through environment variables."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.vault = base / "vault"
        self.state = base / "state"
        self.vault.mkdir()
        self.state.mkdir()
        self._old = {k: os.environ.get(k) for k in ("SB_VAULT_DIR", "SB_STATE_DIR", "SB_CLAUDE_SETTINGS")}
        os.environ["SB_VAULT_DIR"] = str(self.vault)
        os.environ["SB_STATE_DIR"] = str(self.state)
        os.environ["SB_CLAUDE_SETTINGS"] = str(base / "settings.json")

    def tearDown(self):
        for k, v in self._old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._tmp.cleanup()

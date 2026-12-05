"""Paths and constants. Every path can be overridden with an environment variable (used by tests)."""
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

SECTIONS = ("01_Projects", "02_Areas", "03_Resources")
INBOX = "00_Inbox"
# None means the system local time zone.
TZ = ZoneInfo(os.environ["SB_TZ"]) if os.environ.get("SB_TZ") else None
CONTEXT_DAYS = 6
CONTEXT_MAX_BYTES = 3072
MIN_USER_TURNS = 2


def _path(env: str, default: str) -> Path:
    return Path(os.environ.get(env) or default).expanduser()


def vault_dir() -> Path:
    return _path("SB_VAULT_DIR", "~/second-brain")


def state_dir() -> Path:
    return _path("SB_STATE_DIR", "~/.local/state/second-brain-autosave")


def projects_dir() -> Path:
    return _path("SB_PROJECTS_DIR", "~/.claude/projects")


def snapshot_dir() -> Path:
    return state_dir() / "transcripts-snapshot" if not os.environ.get("SB_SNAPSHOT_DIR") \
        else _path("SB_SNAPSHOT_DIR", "")


def claude_bin() -> str:
    return os.environ.get("SB_CLAUDE_BIN") or str(Path("~/.local/bin/claude").expanduser())


def power_bin() -> str:
    return os.environ.get("SB_POWER_BIN") or str(Path("~/.local/bin/power").expanduser())


def user_language() -> str:
    """The `language` setting of Claude Code, or "" when it is not set."""
    p = _path("SB_CLAUDE_SETTINGS", "~/.claude/settings.json")
    try:
        lang = json.loads(p.read_text(encoding="utf-8")).get("language")
    except (OSError, ValueError, AttributeError):
        return ""
    return lang.strip() if isinstance(lang, str) else ""

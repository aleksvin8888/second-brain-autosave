"""Session state, registry of classified sessions, locks."""
import fcntl
import json
import os
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .config import state_dir


@dataclass
class SessionState:
    session_id: str
    transcript_path: str
    cwd: str
    offset: int = 0
    last_role: str | None = None
    user_turns: int = 0
    note_path: str | None = None
    started_at: str | None = None
    classified: bool = False
    classified_offset: int = 0
    title: str | None = None
    section: str | None = None
    topic: str | None = None
    related: list = field(default_factory=list)
    tags: list = field(default_factory=list)


def _atomic_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    os.replace(tmp, path)


def _state_path(session_id: str) -> Path:
    return state_dir() / "sessions" / f"{session_id}.json"


def load_state(session_id: str) -> SessionState | None:
    p = _state_path(session_id)
    if not p.exists():
        return None
    return SessionState(**json.loads(p.read_text()))


def save_state(st: SessionState) -> None:
    _atomic_json(_state_path(st.session_id), asdict(st))


def all_states() -> list[SessionState]:
    d = state_dir() / "sessions"
    return [SessionState(**json.loads(p.read_text())) for p in sorted(d.glob("*.json"))] if d.exists() else []


def load_registry() -> dict:
    p = state_dir() / "registry.json"
    return json.loads(p.read_text()) if p.exists() else {}


def save_registry(reg: dict) -> None:
    _atomic_json(state_dir() / "registry.json", reg)


def _lockfile(name: str):
    d = state_dir() / "locks"
    d.mkdir(parents=True, exist_ok=True)
    return open(d / f"{name}.lock", "w")


@contextmanager
def session_lock(session_id: str):
    f = _lockfile(session_id)
    try:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
    finally:
        f.close()


@contextmanager
def vault_lock():
    f = _lockfile("_vault")
    try:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(f, fcntl.LOCK_UN)
        f.close()

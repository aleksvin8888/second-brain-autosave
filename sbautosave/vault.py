"""Vault file operations."""
import logging
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from .config import INBOX, power_bin, vault_dir
from .render import frontmatter, local_date, session_header, slugify
from .state import load_registry, save_registry

log = logging.getLogger("sbautosave")
HUB = "_topic.md"
_HUB_TYPE = {"01_Projects": "Project", "02_Areas": "Area", "03_Resources": "Resource"}
_HEADER_TITLE = re.compile(r"^\n# [^\n]*\n\n")


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def append_text(path: Path, text: str) -> None:
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    atomic_write(path, old + text)


def write_session_file(st, body_append: str) -> None:
    vault = vault_dir()
    if not st.note_path:
        st.note_path = f"{INBOX}/{local_date(st.started_at)}-{st.session_id[:8]}.md"
        atomic_write(vault / st.note_path, session_header(st) + body_append)
    else:
        append_text(vault / st.note_path, body_append)


def _body(text: str) -> str:
    """Session file body without the frontmatter and the # title heading."""
    if text.startswith("---\n") and "\n---\n" in text:
        text = text.split("\n---\n", 1)[1]
    return _HEADER_TITLE.sub("", text, count=1)


def _target_path(vault: Path, st, section: str, topic: str, title: str) -> str:
    base = f"{section}/{topic}/{local_date(st.started_at)}-{slugify(title) or st.session_id[:8]}"
    n = 1
    while True:
        rel = f"{base}.md" if n == 1 else f"{base}-{n}.md"
        if rel == st.note_path or not (vault / rel).exists():
            return rel
        n += 1


def apply_classification(st, c) -> list[str]:
    vault = vault_dir()
    affected = {f"{st.section}/{st.topic}"} if st.topic else set()
    affected |= set(st.related)
    old_rel = st.note_path
    st.title, st.section, st.topic = c.title, c.section, c.topic
    st.related, st.tags, st.classified = list(c.related), list(c.tags), True
    new_rel = _target_path(vault, st, c.section, c.topic, c.title)
    body = _body((vault / old_rel).read_text(encoding="utf-8")) if old_rel else ""
    atomic_write(vault / new_rel, session_header(st) + body)
    if old_rel and old_rel != new_rel:
        (vault / old_rel).unlink(missing_ok=True)
    st.note_path = new_rel
    reg = load_registry()
    reg[st.session_id] = {"path": new_rel, "title": c.title, "date": local_date(st.started_at),
                          "section": c.section, "topic": c.topic, "related": list(c.related),
                          "project": st.cwd}
    save_registry(reg)
    affected |= {f"{c.section}/{c.topic}"} | set(c.related)
    return sorted(affected)


def render_hub(topic: str, registry: dict) -> None:
    vault = vault_dir()
    d = vault / topic
    own = sorted((r for r in registry.values() if f"{r['section']}/{r['topic']}" == topic),
                 key=lambda r: (r["date"], r["path"]))
    mentions = sorted((r for r in registry.values() if topic in r.get("related", [])),
                      key=lambda r: (r["date"], r["path"]))
    hub = d / HUB
    if not own and not mentions:
        hub.unlink(missing_ok=True)
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
        return

    def line(r):
        return f"- {r['date']} · [[{Path(r['path']).stem}|{r['title']}]]"

    name = topic.split("/", 1)[1]
    fm = frontmatter({"type": _HUB_TYPE[topic.split("/", 1)[0]], "generator": "sb-autosave", "title": name,
                      "description": f"Claude Code sessions on {name}",
                      "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    parts = [fm, f"\n# {name}\n\n", "This hub is maintained by sb-autosave. Do not edit it by hand.\n\n", "## Sessions\n\n"]
    parts += [line(r) + "\n" for r in own] or ["_none_\n"]
    parts.append("\n## Also mentioned in\n\n")
    parts += [line(r) + "\n" for r in mentions] or ["_none_\n"]
    atomic_write(hub, "".join(parts))


GITIGNORE = ".obsidian/workspace*\n.obsidian/cache\n.power/mutation.lock\n"
_GIT_ID = ["-c", "user.name=sb-autosave", "-c", "user.email=sb-autosave@localhost"]


def _git(vault: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(vault), *_GIT_ID, *args], capture_output=True, text=True, timeout=60)


def ensure_git(vault: Path) -> None:
    if (vault / ".git").exists():
        return
    _git(vault, "init", "-q", "-b", "main")
    gi = vault / ".gitignore"
    if not gi.exists():
        gi.write_text(GITIGNORE)
    _git(vault, "add", "-A")
    _git(vault, "commit", "-q", "--allow-empty", "-m", "baseline: state before autosave")


def git_commit(vault: Path, message: str) -> None:
    _git(vault, "add", "-A")
    if _git(vault, "diff", "--cached", "--quiet").returncode != 0:
        r = _git(vault, "commit", "-q", "-m", message)
        if r.returncode != 0:
            log.warning("git commit failed: %s", r.stderr.strip()[:300])


def power_refresh(vault: Path) -> None:
    for args in (["index", str(vault)], ["sync", str(vault), "--fts-only"]):
        try:
            r = subprocess.run([power_bin(), *args], capture_output=True, text=True, timeout=300)
            if r.returncode != 0:
                log.warning("power %s exit code %d: %s", args[0], r.returncode, (r.stderr or r.stdout).strip()[-300:])
        except (OSError, subprocess.TimeoutExpired) as e:
            log.warning("power %s failed: %s", args[0], e)

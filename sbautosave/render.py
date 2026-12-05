"""Rendering turns to Markdown, OKF frontmatter, slugs."""
import re
from datetime import datetime, timezone

from .config import TZ
from .redact import redact

# Cyrillic to Latin, so file names stay ASCII.
_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "h", "ґ": "g", "д": "d", "е": "e", "є": "ye", "ж": "zh",
    "з": "z", "и": "y", "і": "i", "ї": "yi", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n",
    "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "shch", "ь": "", "ю": "yu", "я": "ya", "'": "", "’": "", "ʼ": "",
    "ы": "y", "э": "e", "ё": "yo", "ъ": "",
}
_RAW_KEYS = {"type", "timestamp", "generator"}  # unquoted: power expects a date and an enum
MAX_DESCRIPTION = 150
ROLE_TITLE = {"user": "User", "assistant": "Claude"}


def slugify(title: str) -> str:
    s = "".join(_TRANSLIT.get(ch, ch) for ch in title.lower())
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:60].rstrip("-")


def local_date(iso_ts: str) -> str:
    return datetime.fromisoformat(iso_ts).astimezone(TZ).strftime("%Y-%m-%d")


def render_turns(turns, prev_role: str | None) -> str:
    out: list[str] = []
    for t in turns:
        if t.role != prev_role:
            out.append(f"### {t.ts.astimezone(TZ):%H:%M} — {ROLE_TITLE[t.role]}\n\n")
            prev_role = t.role
        out.append(redact(t.text).rstrip() + "\n\n")
    return "".join(out)


def _yaml(v) -> str:
    if isinstance(v, list):
        return "[" + ", ".join(_yaml(str(x)) for x in v) + "]"  # quoted: "12345" must stay a string
    if isinstance(v, bool):
        return "true" if v else "false"
    s = str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    return f'"{s}"'


def frontmatter(fields: dict) -> str:
    lines = ["---"]
    for k, v in fields.items():
        if v is None:
            continue
        lines.append(f"{k}: {v}" if k in _RAW_KEYS else f"{k}: {_yaml(v)}")
    lines.append("---")
    return "\n".join(lines) + "\n"


def default_title(st) -> str:
    return f"Session {local_date(st.started_at)} ({st.session_id[:8]})"


def session_header(st) -> str:
    title = st.title or default_title(st)
    fm = frontmatter({
        "type": "Daily Log",
        "generator": "sb-autosave",
        "title": title,
        "description": f"Claude Code session · {st.cwd} · {local_date(st.started_at)}"[:MAX_DESCRIPTION],
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "session_id": st.session_id,
        "project": st.cwd,
        "topic": f"{st.section}/{st.topic}" if st.topic else None,
        "related_topics": list(st.related),
        "tags": list(st.tags),
    })
    return f"{fm}\n# {title}\n\n"

"""Short vault context injected at the start of a new session (SessionStart)."""
from datetime import datetime, timedelta, timezone

from .config import CONTEXT_DAYS, CONTEXT_MAX_BYTES, TZ, vault_dir
from .state import load_registry

NOTES = (
    "Search older notes with the `power` MCP (`search_vault_tool`) or `power search`. "
    "Before answering about past decisions, settings or projects, search the vault first."
)


def build_context(cwd: str, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    since = (now.astimezone(TZ) - timedelta(days=CONTEXT_DAYS)).strftime("%Y-%m-%d")
    recent = [r for r in load_registry().values() if r.get("date", "") >= since]
    recent.sort(key=lambda r: (r["date"], r["path"]), reverse=True)
    recent.sort(key=lambda r: r.get("project") != cwd)  # stable sort: current project first

    head = f"## Second brain ({vault_dir()}): sessions from the last {CONTEXT_DAYS} days\n"
    tail = f"\n{NOTES}\n"
    budget = CONTEXT_MAX_BYTES - len(head.encode()) - len(tail.encode()) - 40
    lines: list[str] = []
    for i, r in enumerate(recent):
        line = f"- {r['date']} · {r['title']} · {r['section']}/{r['topic']} · {r['path']}\n"
        if len(line.encode()) > budget:
            lines.append(f"… and {len(recent) - i} more sessions\n")
            break
        lines.append(line)
        budget -= len(line.encode())
    if not recent:
        lines.append("(no sessions in this period)\n")
    return head + "".join(lines) + tail

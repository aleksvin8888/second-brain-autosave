"""Reading a Claude Code JSONL transcript from a byte offset into turns."""
import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from .redact import redact

log = logging.getLogger("sbautosave")

_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
_HARNESS_PREFIXES = ("<task-notification>", "<local-command-stdout>", "<local-command-caveat>",
                     "<local-command-stderr>")
_CMD_NAME = re.compile(r"<command-name>(.*?)</command-name>", re.S)
_CMD_ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.S)
_PATH_TOOLS = {"Edit", "Write", "Read", "NotebookEdit", "MultiEdit"}


@dataclass
class Turn:
    role: Literal["user", "assistant"]
    ts: datetime
    text: str
    uuid: str


def _clean(text: str) -> str:
    text = _REMINDER.sub("", text).strip()
    if text.startswith(_HARNESS_PREFIXES):
        return ""  # harness records are not user turns
    m = _CMD_NAME.search(text)
    if m:  # collapse a slash-command wrapper into one line
        a = _CMD_ARGS.search(text)
        args = " ".join(a.group(1).split()) if a else ""
        return f"`{m.group(1).strip()} {args}`".replace(" `", "`") if args else f"`{m.group(1).strip()}`"
    return text


def _tool_line(block: dict) -> str:
    name = block.get("name", "?")
    inp = block.get("input") or {}
    if not isinstance(inp, dict):
        inp = {}
    arg = ""
    if name == "Bash":
        arg = inp.get("description") or redact(inp.get("command") or "")[:120]
    elif name in _PATH_TOOLS:
        arg = inp.get("file_path") or inp.get("notebook_path") or ""
    arg = " ".join(str(arg).split())
    return f"`[{name}] {arg}`" if arg else f"`[{name}]`"


def _parse(rec: dict) -> Turn | None:
    t = rec.get("type")
    if t not in ("user", "assistant") or rec.get("isSidechain") or rec.get("isMeta") \
            or rec.get("isCompactSummary"):
        return None
    msg = rec.get("message") or {}
    content = msg.get("content")
    role = t
    parts: list[str] = []
    if isinstance(content, str):
        parts.append(_clean(content))
    elif isinstance(content, list):
        for b in content:
            if not isinstance(b, dict):
                continue
            bt = b.get("type")
            if bt == "text":
                parts.append(_clean(b.get("text", "")))
            elif bt == "tool_use":
                parts.append(_tool_line(b))
            elif bt == "image":
                parts.append("[image]")
            elif bt == "tool_result" and b.get("is_error"):
                # A tool error belongs to Claude's actions, not to a user turn.
                role = "assistant"
                parts.append("`[tool error]`")
    text = "\n".join(p for p in parts if p)
    if not text:
        return None
    ts = datetime.fromisoformat(rec.get("timestamp", "").replace("Z", "+00:00"))
    return Turn(role=role, ts=ts, text=text, uuid=rec.get("uuid", ""))


def read_turns(path: Path, offset: int) -> tuple[list[Turn], int]:
    turns: list[Turn] = []
    with open(path, "rb") as f:
        f.seek(offset)
        data = f.read()
    pos = offset
    for line in data.splitlines(keepends=True):
        if not line.endswith(b"\n"):
            break  # line is still being written: do not consume it
        pos += len(line)
        try:
            rec = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError):
            log.warning("broken JSONL line in %s at offset %d", path, pos - len(line))
            continue
        try:
            turn = _parse(rec)
        except (ValueError, TypeError) as e:
            log.warning("could not parse record %s: %s", rec.get("uuid"), e)
            continue
        if turn:
            turns.append(turn)
    return turns, pos

"""Session classification via `claude -p --model sonnet`: PARA section + topic + title."""
import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .config import SECTIONS, claude_bin, state_dir, user_language

SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_CONV = 30_000
_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.S)


@dataclass
class Classification:
    title: str
    section: str
    topic: str
    related: list = field(default_factory=list)
    tags: list = field(default_factory=list)


def list_topics(vault: Path) -> list[str]:
    out = []
    for sec in SECTIONS:
        d = vault / sec
        if d.is_dir():
            out += [f"{sec}/{p.name}" for p in sorted(d.iterdir()) if p.is_dir() and not p.name.startswith(".")]
    return out


def _truncate(conv: str) -> str:
    if len(conv) <= MAX_CONV:
        return conv
    half = MAX_CONV // 2
    return conv[:half] + "\n…[skipped]…\n" + conv[-half:]


def build_prompt(conversation_md: str, topics: list[str], language: str = "") -> str:
    topic_list = "\n".join(f"- {t}" for t in topics) or "(no topics yet)"
    title_lang = language or "the language of the conversation"
    return f"""You classify conversations for a personal knowledge base (PARA). You do NOT summarize or retell anything,
you only decide where to file the user's conversation with Claude Code.

Rules:
- section: exactly one of 01_Projects (a concrete project with a goal), 02_Areas (an ongoing area of responsibility:
  home network, laptop/OS, work with a specific system), 03_Resources (reference knowledge, learning, topics of interest).
- topic: the topic folder inside the section. FIRST pick one of the existing topics below if the conversation fits it.
  Create a new topic only when none fits. A topic is a PROJECT or product (broad and long-lived),
  NOT a single task, ticket or feature: all tasks and tickets of one project go into that project's topic. Format: Latin letters, lowercase, words joined by hyphens (for example power-framework).
- topic_is_new: true if the topic is not in the list.
- title: a short name for this specific session in {title_lang} (up to 80 characters), what it is about.
- related_topics: 0-3 other topics as "<section>/<topic>" that the conversation substantially touches (may be new).
- tags: 2-6 tags, lowercase.

Existing topics:
{topic_list}

Reply with ONLY a JSON object, no explanations:
{{"title": "...", "section": "01_Projects|02_Areas|03_Resources", "topic": "...", "topic_is_new": false,
 "related_topics": ["..."], "tags": ["..."]}}

Conversation:
<<<
{_truncate(conversation_md)}
>>>"""


def _valid_ref(ref) -> bool:
    if not isinstance(ref, str) or "/" not in ref:
        return False
    sec, _, topic = ref.partition("/")
    return sec in SECTIONS and bool(SLUG_RE.match(topic))


def parse_response(raw: str) -> Classification:
    try:
        outer = json.loads(raw)
        text = outer["result"] if isinstance(outer, dict) and "result" in outer else raw
        m = _FENCE.match(text)
        data = json.loads(m.group(1) if m else text)
    except (json.JSONDecodeError, TypeError, KeyError) as e:
        raise ValueError(f"invalid model response: {e}") from e
    if not isinstance(data, dict):
        raise ValueError("response is not an object")
    section, topic = data.get("section"), data.get("topic")
    if section not in SECTIONS:
        raise ValueError(f"section not allowed: {section!r}")
    if not isinstance(topic, str) or not SLUG_RE.match(topic):
        raise ValueError(f"invalid topic: {topic!r}")
    title = " ".join(str(data.get("title") or "").split())[:120]
    if not title:
        raise ValueError("empty title")
    rel_raw = data.get("related_topics")
    tags_raw = data.get("tags")
    rel_raw = rel_raw if isinstance(rel_raw, list) else []
    tags_raw = tags_raw if isinstance(tags_raw, list) else []
    related = [r for r in rel_raw if _valid_ref(r) and r != f"{section}/{topic}"][:3]
    tags = [re.sub(r"[^\w-]", "", re.sub(r"\s+", "-", str(t).strip().lower())) for t in tags_raw]
    tags = [t for t in tags if t][:6]
    return Classification(title=title, section=section, topic=topic, related=related, tags=tags)


def classify(conversation_md: str, vault: Path, timeout: int = 180, extra_topics=()) -> Classification:
    prompt = build_prompt(conversation_md, sorted(set(list_topics(vault)) | set(extra_topics)), user_language())
    cmd = [claude_bin(), "-p", "--model", "sonnet", "--output-format", "json",
           "--setting-sources", "", "--settings", '{"disableAllHooks": true}',
           "--strict-mcp-config", "--tools", "", "--no-session-persistence"]
    cwd = state_dir()
    cwd.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, "SB_AUTOSAVE_CHILD": "1"}, cwd=cwd)
    except (subprocess.TimeoutExpired, OSError) as e:
        raise RuntimeError(f"claude -p failed: {e}") from e
    if r.returncode != 0:
        raise RuntimeError(f"claude -p exit code {r.returncode}: {r.stderr.strip()[:300]}")
    return parse_response(r.stdout)


def load_aliases() -> dict[str, str]:
    """Topic merges "old -> new" from state_dir()/topic-aliases.json (invalid pairs are ignored)."""
    p = state_dir() / "topic-aliases.json"
    try:
        raw = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (json.JSONDecodeError, OSError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if _valid_ref(k) and _valid_ref(v)}


def _resolve(ref: str, topics: list[str], aliases: dict[str, str]) -> str:
    if ref in aliases:
        ref = aliases[ref]
    else:
        bare = ref.split("/", 1)[1]
        for k, v in aliases.items():
            if k.split("/", 1)[1] == bare:
                ref = v
                break
    bare = ref.split("/", 1)[1]
    for t in topics:  # the topic already exists: use its section
        if t.split("/", 1)[1] == bare:
            return t
    return ref


def normalize(c: Classification, topics: list[str], aliases: dict[str, str]) -> Classification:
    main = _resolve(f"{c.section}/{c.topic}", topics, aliases)
    related: list[str] = []
    for r in c.related:
        r2 = _resolve(r, topics, aliases)
        if r2 != main and r2 not in related:
            related.append(r2)
    section, topic = main.split("/", 1)
    return Classification(title=c.title, section=section, topic=topic, related=related, tags=list(c.tags))

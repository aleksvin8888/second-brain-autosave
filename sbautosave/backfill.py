"""One-off import of old transcripts into the vault."""
import json
import logging
import time
from dataclasses import asdict
from pathlib import Path

from .classify import Classification, classify
from .config import MIN_USER_TURNS, projects_dir, snapshot_dir, state_dir, vault_dir
from .pipeline import process_session
from .render import local_date, render_turns
from .state import load_state, vault_lock
from .transcript import read_turns
from .vault import ensure_git, git_commit, power_refresh

log = logging.getLogger("sbautosave")
ACTIVE_MINUTES = 10


def _meta(path: Path) -> tuple[str, str]:
    """(cwd, first timestamp) from the first record that has them."""
    cwd = ts = ""
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            cwd = cwd or rec.get("cwd", "")
            if rec.get("type") in ("user", "assistant"):
                ts = ts or rec.get("timestamp", "")
            if cwd and ts:
                break
    return cwd, ts


def active_sessions() -> set[str]:
    cutoff = time.time() - ACTIVE_MINUTES * 60
    return {p.stem for p in projects_dir().glob("*/*.jsonl") if p.stat().st_mtime > cutoff}


def discover(projects: Path, snapshot: Path, active: set[str]) -> list[tuple[str, Path, str]]:
    best: dict[str, Path] = {}
    for root in (snapshot, projects):
        for p in root.glob("*/*.jsonl"):
            cur = best.get(p.stem)
            if cur is None or p.stat().st_size > cur.stat().st_size:
                best[p.stem] = p
    out = []
    for sid, p in best.items():
        if sid in active or load_state(sid) is not None:
            continue
        cwd, ts = _meta(p)
        if ts:
            out.append((ts, sid, p, cwd))
    out.sort()
    return [(sid, p, cwd) for _, sid, p, cwd in out]


def _cache_path() -> Path:
    return state_dir() / "backfill-cache.json"


def _load_cache() -> dict:
    p = _cache_path()
    return json.loads(p.read_text()) if p.exists() else {}


def _save_cache(cache: dict) -> None:
    p = _cache_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cache, ensure_ascii=False, indent=1))


def _cached_classifier(sid: str, cache: dict):
    def _classify(conv: str, vault: Path) -> Classification:
        if sid in cache:
            return Classification(**cache[sid])
        known = {f"{v['section']}/{v['topic']}" for v in cache.values()}
        known |= {r for v in cache.values() for r in v.get("related", [])}
        c = classify(conv, vault, extra_topics=known)
        cache[sid] = asdict(c)
        _save_cache(cache)
        return c
    return _classify


def run(dry_run: bool, batch: int = 10, active: set[str] | None = None, limit: int | None = None) -> None:
    vault = vault_dir()
    active = active_sessions() if active is None else active
    items = discover(projects_dir(), snapshot_dir(), active)
    if limit is not None:
        items = items[:limit]
    cache = _load_cache()
    print(f"Sessions to import: {len(items)}" + (" (dry-run)" if dry_run else ""))
    if not dry_run:
        with vault_lock():
            ensure_git(vault)
    done = 0
    for i, (sid, path, cwd) in enumerate(items, 1):
        turns, _ = read_turns(path, 0)
        n_user = sum(1 for t in turns if t.role == "user")
        date = local_date(turns[0].ts.isoformat()) if turns else "?"
        if dry_run:
            where, title = "00_Inbox (trivial)", ""
            if n_user >= MIN_USER_TURNS:
                try:
                    c = _cached_classifier(sid, cache)(render_turns(turns, None), vault)
                    where, title = f"{c.section}/{c.topic}", c.title
                except (RuntimeError, ValueError) as e:
                    where = f"ERROR: {e}"[:80]
            print(f"{i:3} | {date} | {Path(cwd).name or cwd} | {n_user:3} | {where} | {title}", flush=True)
            continue
        if not turns:
            continue
        process_session(path, sid, cwd, "backfill", commit=False, classifier=_cached_classifier(sid, cache))
        done += 1
        if done % batch == 0:
            with vault_lock():
                power_refresh(vault)
                git_commit(vault, f"backfill: {done} sessions")
            print(f"  … {done}/{len(items)}", flush=True)
    if not dry_run and done:
        with vault_lock():
            power_refresh(vault)
            git_commit(vault, f"backfill: {done} sessions (done)")
    print(f"Done: {'checked' if dry_run else 'imported'} {len(items) if dry_run else done}")

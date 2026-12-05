"""Entry point: sb-autosave hook|run|status|backfill."""
import argparse
import logging
import os
import sys
from logging.handlers import RotatingFileHandler

from .config import INBOX, state_dir, vault_dir

log = logging.getLogger("sbautosave")


def setup_logging() -> None:
    if os.environ.get("SB_LOG") != "1":
        log.addHandler(logging.NullHandler())
        return
    d = state_dir()
    d.mkdir(parents=True, exist_ok=True)
    if not any(isinstance(h, RotatingFileHandler) for h in log.handlers):
        h = RotatingFileHandler(d / "autosave.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(h)
        log.setLevel(logging.INFO)


def cmd_run(a) -> int:
    from .pipeline import process_session
    process_session(a.transcript, a.session, a.cwd, a.trigger)
    return 0


_TRIGGERS = {"Notification": "idle", "PreCompact": "precompact", "SessionEnd": "end"}


def cmd_hook(a) -> int:
    import json
    import subprocess
    from pathlib import Path
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        log.warning("hook: invalid JSON on stdin")
        return 0
    event = data.get("hook_event_name")
    if event == "SessionStart":
        from .context import build_context
        print(build_context(data.get("cwd", "")))
        return 0
    trigger = _TRIGGERS.get(event)
    sid, tr = data.get("session_id"), data.get("transcript_path")
    if not trigger or not sid or not tr:
        log.info("hook: skipping event %s", event)
        return 0
    if event == "Notification":
        log.info("hook Notification: %s", {k: data.get(k) for k in ("notification_type", "message")})
    bin_path = Path(__file__).resolve().parent.parent / "bin" / "sb-autosave"
    subprocess.Popen([sys.executable, str(bin_path), "run", "--transcript", tr, "--session", sid,
                      "--cwd", data.get("cwd", ""), "--trigger", trigger],
                     start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)
    return 0


def cmd_backfill(a) -> int:
    from .backfill import run
    run(dry_run=a.dry_run, batch=a.batch, limit=a.limit)
    return 0


def cmd_status(a) -> int:
    from .state import all_states, load_registry
    if os.environ.get("SB_LOG") == "1":
        logf = state_dir() / "autosave.log"
        lines = logf.read_text(encoding="utf-8").splitlines()[-20:] if logf.exists() else []
        print("Recent runs:")
        print("\n".join(lines) or "  (empty)")
    else:
        print("Logging is off (set SB_LOG=1 to enable)")
    states = all_states()
    inbox = [s for s in states if s.note_path and s.note_path.startswith(INBOX + "/")]
    print(f"\nSessions: {len(states)}, classified: {len(load_registry())}, in Inbox: {len(inbox)}")
    for s in inbox[-10:]:
        print(f"  Inbox: {s.session_id[:8]} {s.note_path} (user_turns={s.user_turns})")
    print(f"Vault: {vault_dir()}")
    return 0


def main(argv=None) -> int:
    if os.environ.get("SB_AUTOSAVE_CHILD") == "1":
        return 0
    p = argparse.ArgumentParser(prog="sb-autosave")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--transcript", required=True)
    r.add_argument("--session", required=True)
    r.add_argument("--cwd", default="")
    r.add_argument("--trigger", default="manual",
                   choices=["idle", "precompact", "end", "manual", "backfill"])
    r.set_defaults(fn=cmd_run)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("hook").set_defaults(fn=cmd_hook)
    b = sub.add_parser("backfill")
    b.add_argument("--dry-run", action="store_true")
    b.add_argument("--batch", type=int, default=10)
    b.add_argument("--limit", type=int, default=None)
    b.set_defaults(fn=cmd_backfill)
    a = p.parse_args(argv)
    setup_logging()
    try:
        return a.fn(a)
    except Exception:  # noqa: BLE001 - a failure must never disturb Claude Code
        log.exception("command %s failed", a.cmd)
        return 0


if __name__ == "__main__":
    sys.exit(main())

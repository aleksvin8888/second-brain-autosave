"""One processing run for a session: append -> (classify) -> index/sync -> git."""
import logging
from pathlib import Path

from .classify import classify, list_topics, load_aliases, normalize
from .config import MIN_USER_TURNS, state_dir, vault_dir
from .render import render_turns
from .state import SessionState, load_registry, load_state, save_state, session_lock, vault_lock
from .transcript import read_turns
from .vault import _body, apply_classification, ensure_git, git_commit, power_refresh, render_hub, write_session_file

log = logging.getLogger("sbautosave")


def _pending(session_id: str) -> Path:
    return state_dir() / "pending" / session_id


def _run_once(transcript: Path, session_id: str, cwd: str, trigger: str, commit: bool, classifier) -> str:
    vault = vault_dir()
    st = load_state(session_id) or SessionState(session_id=session_id, transcript_path=str(transcript), cwd=cwd)
    st.transcript_path = str(transcript)
    turns, off = read_turns(transcript, st.offset)
    changed = False
    if turns:
        if not st.started_at:
            st.started_at = turns[0].ts.isoformat()
        write_session_file(st, render_turns(turns, st.last_role))
        st.last_role = turns[-1].role
        st.user_turns += sum(1 for t in turns if t.role == "user")
        changed = True
    st.offset = off
    save_state(st)  # save the offset before classifying: a later failure cannot duplicate text

    classified_now = False
    if st.note_path and st.user_turns >= MIN_USER_TURNS:
        need = (not st.classified) or (trigger in ("end", "backfill") and st.offset > st.classified_offset)
        if need:
            try:
                conv = _body((vault / st.note_path).read_text(encoding="utf-8"))
                raw = classifier(conv, vault)
                with vault_lock():  # the registry and hubs are shared by all sessions
                    c = normalize(raw, list_topics(vault), load_aliases())
                    reg_topics = apply_classification(st, c)
                    save_state(st)
                    reg = load_registry()
                    for t in reg_topics:
                        render_hub(t, reg)
                st.classified_offset = st.offset
                classified_now = changed = True
            except Exception as e:  # noqa: BLE001 - a classification failure must not break the append
                log.warning("classification of %s failed: %s", session_id[:8], e)
    save_state(st)

    if changed and commit:
        with vault_lock():
            power_refresh(vault)
            git_commit(vault, f"autosave: {st.title or st.note_path} ({trigger})")
    summary = (f"{trigger} {session_id[:8]}: +{len(turns)} turns, user_turns={st.user_turns}, "
               f"classified={'yes' if classified_now else 'no'}, file={st.note_path}")
    log.info(summary)
    return summary


_STRENGTH = {"idle": 0, "manual": 1, "precompact": 2, "end": 3, "backfill": 3}


def _take_pending(session_id: str) -> str | None:
    d = _pending(session_id)
    if not d.is_dir():
        return None
    found = [p.name for p in d.iterdir()]
    for name in found:
        (d / name).unlink(missing_ok=True)
    found = [t for t in found if t in _STRENGTH]
    return max(found, key=_STRENGTH.get) if found else None


def process_session(transcript: Path, session_id: str, cwd: str, trigger: str, commit: bool = True,
                    classifier=classify) -> str:
    vault = vault_dir()
    if commit:
        with vault_lock():
            ensure_git(vault)
    # Mark BEFORE trying the lock, so the lock owner is guaranteed to see it.
    d = _pending(session_id)
    d.mkdir(parents=True, exist_ok=True)
    (d / trigger).touch()
    result = "busy"
    ended = False
    while True:
        with session_lock(session_id) as got:
            if not got:
                log.info("%s %s: busy, marked for retry", trigger, session_id[:8])
                return result
            while (trig := _take_pending(session_id)) is not None:
                result = _run_once(Path(transcript), session_id, cwd, trig, commit, classifier)
                ended = ended or trig in ("end", "backfill")
        if not any(d.iterdir()):  # check after unlock: a new mark may have appeared at the last moment
            if ended:  # the session is over: remove its temporary mark folder and lock file
                d.rmdir()
                (state_dir() / "locks" / f"{session_id}.lock").unlink(missing_ok=True)
            return result

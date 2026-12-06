# Second Brain Autosave — persistent memory for Claude Code

Claude Code forgets everything between sessions. `sb-autosave` fixes that:
every session is saved to a local Markdown knowledge base, and the next session
starts with a list of recent work, so Claude can find past decisions, fixes and settings.

Automatic, verbatim saving of every Claude Code session into a local
[P.O.W.E.R. Framework](https://github.com/weby-homelab/power-framework) "second brain" vault.

Claude Code hooks append each conversation to a Markdown note as it happens.
A cheap model call (`claude -p --model sonnet`) picks a PARA section, a topic and a title,
and the note is filed into `<section>/<topic>/<date>-<title>.md`.
At the start of every new session Claude gets a short list of recent sessions,
so it can find past decisions in the vault.

Everything stays on your machine. The conversation text is never summarized or rewritten.

## Example note

```markdown
---
type: Daily Log
generator: sb-autosave
title: "Fix duplicate invoices on retry"
session_id: "37fd2f81-..."
topic: "01_Projects/billing-api"
tags: ["bugfix", "billing"]
---

# Fix duplicate invoices on retry

### 15:09 — User

Why does a retry create a second invoice?

### 15:10 — Claude

`[Read] app/Jobs/CreateInvoice.php`
The job is not idempotent...
```

Labels such as `User`, `[image]`, `[redacted]` are always in English.
The conversation itself is saved as is, in whatever language you speak.

The note title is written by the model:

- if `~/.claude/settings.json` has a `language` setting (for example `"language": "Ukrainian"`),
  the title is in that language;
- if it does not, the model is asked to write the title in the language the conversation is in.

## Requirements

- Linux or macOS (file locks use `fcntl`)
- Python 3.10+ (standard library only, nothing to install)
- [Claude Code](https://docs.claude.com/en/docs/claude-code) with the `claude` CLI
- [P.O.W.E.R. Framework](https://github.com/weby-homelab/power-framework) with the `power` CLI and an initialized vault
- `git`

## Tested with

| Component | Version |
|---|---|
| OS | Ubuntu 26.04.1 LTS |
| Claude Code | 2.1.337 |
| P.O.W.E.R. Framework | 3.7.13 |
| Python | 3.14.4 |
| git | 2.53.0 |

Not tested on macOS or other versions yet.

## Installation

1. Clone the repository into any folder you like and note its absolute path (`pwd`):

   ```bash
   git clone <repo-url> second-brain-autosave
   cd second-brain-autosave
   chmod +x bin/sb-autosave
   pwd
   ```

2. Open [`examples/settings.json`](examples/settings.json) and copy its `env` and `hooks`
   blocks into your `~/.claude/settings.json`.
   - Replace `/path/to/second-brain-autosave` with the path printed by `pwd`.
   - If you already have hooks for the same events, add the `sb-autosave` entry to the
     existing event array instead of replacing it.
   - Keep only the `env` variables whose values differ from the defaults (see below).

3. Start a new Claude Code session, talk for a bit, then check from the clone folder:

   ```bash
   bin/sb-autosave status
   ```

On first run the vault gets its own git repository (`git init`) with a baseline commit.
Every save after that is a separate commit, so nothing is ever lost.

## Configuration

All settings are environment variables. Set them in the `env` block of
`~/.claude/settings.json`: Claude Code passes them to every hook.

| Variable | Default | Meaning |
|---|---|---|
| `SB_VAULT_DIR` | `~/second-brain` | Your P.O.W.E.R. vault. `~/second-brain` is the recommended default location, not a requirement |
| `SB_STATE_DIR` | `~/.local/state/second-brain-autosave` | Session state (what was already saved), locks, optional log |
| `SB_PROJECTS_DIR` | `~/.claude/projects` | Where Claude Code keeps session transcripts |
| `SB_CLAUDE_BIN` | `~/.local/bin/claude` | Path to the `claude` CLI (`which claude`) |
| `SB_POWER_BIN` | `~/.local/bin/power` | Path to the `power` CLI (`which power`) |
| `SB_CLAUDE_SETTINGS` | `~/.claude/settings.json` | Where to read `language` from |
| `SB_TZ` | system time zone | Time zone for dates and times in notes, e.g. `Europe/Berlin` |
| `SB_LOG` | off | Set to `1` to write a debug log to `$SB_STATE_DIR/autosave.log` (rotated, max ~3 MB) |

## How it works

The same command, `sb-autosave hook`, is attached to four Claude Code events:

| Event | What happens |
|---|---|
| `SessionStart` | Prints recent sessions (last 6 days) so Claude sees them as context |
| `Notification` (`idle_prompt`) | Claude has waited ~60 s for your reply: new turns are appended |
| `PreCompact` | Before the context is compacted: new turns are appended |
| `SessionEnd` | New turns are appended and the topic is checked once more |

The main trigger is `idle_prompt`: the conversation is saved during the work, not only at the end.
`SessionEnd` alone is not enough, because it does not fire when the terminal is killed.

The hook itself starts a detached background worker and exits at once, so it never slows
Claude Code down. The worker:

1. Reads only new records of the JSONL transcript, from the last saved byte offset.
   One session is always one note, and text is never duplicated.
2. Masks secrets (passwords, tokens, keys, emails) and appends the turns to the note.
   Until the session is classified, the note lives in `00_Inbox/`.
3. Classifies the session once it has 2 user turns, and again at `SessionEnd`.
   Between these two calls the model is not used.
4. Moves the note to `<section>/<topic>/` and updates the topic hub `_topic.md`.
   Notes you write by hand are never touched.
5. Runs `power index` and `power sync --fts-only`, then commits the vault.

Sessions with fewer than 2 user turns stay in `00_Inbox/` unclassified.

## Import existing sessions

Claude Code keeps transcripts of past sessions in `~/.claude/projects` (30 days by default).
Run the import once, right after installation, to put that history into the vault:

```bash
bin/sb-autosave backfill --dry-run   # preview: where each session would go, nothing is written
bin/sb-autosave backfill             # import
```

- Each session with 2+ user turns costs one model call (your Claude subscription limits).
  The preview already makes these calls and caches the answers, so the import that follows
  does not repeat them.
- `--limit N` processes only the N oldest sessions, handy for a first try.
- Sessions that are already saved, and sessions active in the last 10 minutes, are skipped,
  so running it again does not create duplicates.

## Commands

```bash
bin/sb-autosave status              # recent runs, sessions left in Inbox
bin/sb-autosave run --transcript <file.jsonl> --session <id>   # process one session by hand
bin/sb-autosave backfill [--dry-run] [--limit N]   # import past sessions, see above
```

With `SB_LOG=1` the log is in `$SB_STATE_DIR/autosave.log`.

## Tests

```bash
python3 -m unittest discover -s tests -t .
```

## License

[MIT](LICENSE)

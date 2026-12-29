# dayz

A daily developer log with a survival theme. One file, Python standard library only.

- **For programmers:** a streak of days you logged work or committed code, plus a tally of bugs slain and features crafted.
- **For users:** plain notes you can jot down during the day.
- **For the AI assistant:** `dayz brief` writes a markdown handoff (open todos, recent notes, recent commits) that an assistant can read at the start of its next session.

## Usage

```bash
python3 dayz.py note ship the CSV export     # log a note for today
python3 dayz.py                              # today: streak, notes, commits, tally
python3 dayz.py today --repo ~/code/myapp    # same, counting commits from a repo
python3 dayz.py streak --repo ~/code/myapp   # days in a row you were alive
python3 dayz.py brief --repo . --days 3      # markdown handoff to stdout
python3 dayz.py brief --out BRIEF.md         # ...or to a file
```

Notes:

- `todo: <text>` opens a todo. `done: <text>` with the same text closes it.
- Commits are read live from git, and only commits by you count. "You" is whatever `git config user.email` says in that repo. If no email is set, every author counts.
- A commit subject with `fix`, `bug` or `hotfix` counts as a bug slain. `feat`, `feature`, `add` or `new` counts as a feature crafted.
- A streak stays alive until the day ends, and counts back up to a year.

## Storage

Notes live in `$DAYZ_HOME/notes.jsonl`, which defaults to `~/.dayz`. Nothing leaves your machine.

## Tests

```bash
python3 -m unittest -v test_dayz
```

Tested on Python 3.13 with git 2.43. The git tests are skipped if git is not installed.

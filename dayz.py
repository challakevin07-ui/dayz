"""dayz: a daily developer log with a survival theme.

Stdlib only. Notes live in $DAYZ_HOME/notes.jsonl (default: ~/.dayz).
Commits are read live from git, so nothing is duplicated.

Commands:
    dayz note <text...>            log a note for today
    dayz today [--repo PATH]       notes and commits for today (default command)
    dayz streak [--repo PATH]      days in a row you were alive (logged or committed)
    dayz brief [--repo PATH] [--days N] [--out FILE]
                                   markdown handoff: open todos, recent notes and commits.
                                   Written for people, and for the AI assistant that
                                   starts its next session cold.
"""

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

BUG_RE = re.compile(r"\b(fix|fixes|fixed|bug|bugfix|hotfix)\b", re.IGNORECASE)
FEATURE_RE = re.compile(r"\b(feat|feature|add|adds|added|new)\b", re.IGNORECASE)
STREAK_LOOKBACK_DAYS = 366


def classify_commit(subject):
    """Label a commit subject as a bug fix, a feature, or other work."""
    if BUG_RE.search(subject):
        return "bug"
    if FEATURE_RE.search(subject):
        return "feature"
    return "other"


def parse_git_log(output):
    """Parse `git log --date=short --pretty=format:%h%x09%ad%x09%s` output."""
    commits = []
    for line in output.splitlines():
        parts = line.split("\t", 2)
        if len(parts) != 3:
            continue  # not a log line (a git warning, say)
        commit_hash, date_text, subject = parts
        try:
            commit_date = dt.date.fromisoformat(date_text)
        except ValueError:
            continue
        commits.append(
            {
                "hash": commit_hash,
                "date": commit_date,
                "subject": subject,
                "kind": classify_commit(subject),
            }
        )
    return commits


def compute_streak(active_days, today):
    """Count consecutive active days. A streak stays alive until today ends."""
    one_day = dt.timedelta(days=1)
    if today in active_days:
        day = today
    elif today - one_day in active_days:
        day = today - one_day
    else:
        return 0
    streak = 0
    while day in active_days:
        streak += 1
        day -= one_day
    return streak


def _notes_path(home):
    return Path(home) / "notes.jsonl"


def add_note(home, text, when):
    """Append a note stamped with the given datetime."""
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    entry = {"date": when.date().isoformat(), "time": when.strftime("%H:%M"), "text": text}
    with _notes_path(home).open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def load_notes(home):
    """Return every note, oldest first, with dates as date objects."""
    path = _notes_path(home)
    if not path.exists():
        return []
    notes = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
            notes.append(
                {
                    "date": dt.date.fromisoformat(raw["date"]),
                    "time": raw["time"],
                    "text": raw["text"],
                }
            )
        except (ValueError, KeyError):
            continue  # one damaged line must not break every command
    return notes


def open_todos(notes):
    """Todo notes ("todo: ...") not yet closed by a matching "done: ..." note."""
    open_items = []
    for note in notes:
        text = note["text"]
        lowered = text.lower()
        if lowered.startswith("todo:"):
            item = text[5:].strip()
            if item:
                open_items.append(item)
        elif lowered.startswith("done:"):
            finished = text[5:].strip().lower()
            open_items = [item for item in open_items if item.lower() != finished]
    return open_items


def summarize_commits(commits):
    """Tally commits by kind."""
    counts = {"bug": 0, "feature": 0, "other": 0}
    for commit in commits:
        counts[commit["kind"]] += 1
    return counts


def build_brief(notes, commits, today, days=3):
    """Render the markdown handoff for the last `days` days."""
    cutoff = today - dt.timedelta(days=days - 1)
    recent_notes = sorted(
        (n for n in notes if cutoff <= n["date"] <= today),
        key=lambda n: (n["date"], n["time"]),
        reverse=True,
    )
    recent_commits = sorted(
        (c for c in commits if cutoff <= c["date"] <= today),
        key=lambda c: c["date"],
        reverse=True,
    )
    todos = open_todos(notes)

    lines = [
        f"# dayz brief: {today.isoformat()}",
        "",
        f"Window: {cutoff.isoformat()} to {today.isoformat()} ({days} days)",
        "",
        "## Open todos",
    ]
    lines += [f"- {todo}" for todo in todos] or ["- (nothing open)"]
    lines += ["", "## Recent notes"]
    lines += [f"- {n['date'].isoformat()} {n['time']}  {n['text']}" for n in recent_notes] or ["- (none)"]
    lines += ["", "## Recent commits"]
    lines += [
        f"- {c['date'].isoformat()} {c['hash']} [{c['kind']}] {c['subject']}" for c in recent_commits
    ] or ["- (none)"]
    return "\n".join(lines) + "\n"


def author_email(repo):
    """The git email configured for `repo`, or None if there is none."""
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "config", "user.email"],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return None
    return result.stdout.strip() or None


def git_commits(repo, since, author=None):
    """Commits in `repo` since the given date, optionally only by `author`.

    Returns [] outside a git repo, or when git is not installed.
    """
    command = [
        "git",
        "-C",
        str(repo),
        "log",
        f"--since={since.isoformat()}",
        "--date=short",
        "--pretty=format:%h%x09%ad%x09%s",
    ]
    if author:
        command += ["--fixed-strings", f"--author={author}"]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return []
    if result.returncode != 0:
        return []
    return parse_git_log(result.stdout)


def _home():
    return Path(os.environ.get("DAYZ_HOME", Path.home() / ".dayz"))


def _streak_message(streak):
    if streak == 0:
        return "Days alive in a row: 0. Log something to stay alive."
    return f"Days alive in a row: {streak}"


def _cmd_note(args):
    now = dt.datetime.now()
    add_note(_home(), " ".join(args.text), now)
    print(f"Logged at {now:%H:%M}. Still alive.")
    return 0


def _active_days(notes, commits):
    return {n["date"] for n in notes} | {c["date"] for c in commits}


def _cmd_today(args):
    today = dt.date.today()
    all_notes = load_notes(_home())
    history = git_commits(
        args.repo,
        since=today - dt.timedelta(days=STREAK_LOOKBACK_DAYS),
        author=author_email(args.repo),
    )
    notes = [n for n in all_notes if n["date"] == today]
    commits = [c for c in history if c["date"] == today]
    tally = summarize_commits(commits)
    streak = compute_streak(_active_days(all_notes, history), today)

    print(f"dayz - {today.isoformat()}")
    print(_streak_message(streak))
    print()
    print("Notes:")
    print("".join(f"  {n['time']}  {n['text']}\n" for n in notes) or "  (none)\n", end="")
    print("Commits:")
    print("".join(f"  {c['hash']}  [{c['kind']}]  {c['subject']}\n" for c in commits) or "  (none)\n", end="")
    print(
        f"Bugs slain: {tally['bug']} | Features crafted: {tally['feature']} | Other: {tally['other']}"
    )
    return 0


def _cmd_streak(args):
    today = dt.date.today()
    history = git_commits(
        args.repo,
        since=today - dt.timedelta(days=STREAK_LOOKBACK_DAYS),
        author=author_email(args.repo),
    )
    print(_streak_message(compute_streak(_active_days(load_notes(_home()), history), today)))
    return 0


def _cmd_brief(args):
    today = dt.date.today()
    commits = git_commits(
        args.repo,
        since=today - dt.timedelta(days=args.days - 1),
        author=author_email(args.repo),
    )
    text = build_brief(load_notes(_home()), commits, today=today, days=args.days)
    if not args.out:
        print(text, end="")
        return 0
    try:
        Path(args.out).write_text(text, encoding="utf-8")
    except OSError as exc:
        print(f"Could not write {args.out}: {exc.strerror}", file=sys.stderr)
        return 1
    print(f"Brief written to {args.out}")
    return 0


def _positive_int(text):
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number: {text}")
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv) or ["today"]
    parser = argparse.ArgumentParser(prog="dayz", description="A daily developer log with a survival theme.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_note = sub.add_parser("note", help="log a note for today")
    p_note.add_argument("text", nargs="+")
    p_note.set_defaults(handler=_cmd_note)

    p_today = sub.add_parser("today", help="notes and commits for today")
    p_today.add_argument("--repo", default=".")
    p_today.set_defaults(handler=_cmd_today)

    p_streak = sub.add_parser("streak", help="days in a row you were alive")
    p_streak.add_argument("--repo", default=".")
    p_streak.set_defaults(handler=_cmd_streak)

    p_brief = sub.add_parser("brief", help="markdown handoff for people and AI assistants")
    p_brief.add_argument("--repo", default=".")
    p_brief.add_argument("--days", type=_positive_int, default=3)
    p_brief.add_argument("--out")
    p_brief.set_defaults(handler=_cmd_brief)

    args = parser.parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())

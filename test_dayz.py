"""Tests for dayz: a small daily developer log with a survival theme.

Stdlib only. Run from the project folder with:
    python3 -m unittest -v test_dayz
"""

import datetime as dt
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import dayz

HERE = Path(__file__).resolve().parent
DAYZ_SCRIPT = HERE / "dayz.py"
D = dt.date


class ClassifyCommitTests(unittest.TestCase):
    def test_fix_words_mark_a_bug(self):
        self.assertEqual(dayz.classify_commit("fix: crash on empty input"), "bug")
        self.assertEqual(dayz.classify_commit("Hotfix for login timeout"), "bug")

    def test_add_words_mark_a_feature(self):
        self.assertEqual(dayz.classify_commit("feat: add CSV export"), "feature")
        self.assertEqual(dayz.classify_commit("Add login page"), "feature")

    def test_everything_else_is_other(self):
        self.assertEqual(dayz.classify_commit("docs: update readme"), "other")
        self.assertEqual(dayz.classify_commit("chore: bump deps"), "other")


class ParseGitLogTests(unittest.TestCase):
    def test_parses_tab_separated_lines(self):
        out = "a1b2c3d\t2026-12-29\tfeat: add export\n"
        self.assertEqual(
            dayz.parse_git_log(out),
            [
                {
                    "hash": "a1b2c3d",
                    "date": D(2026, 12, 29),
                    "subject": "feat: add export",
                    "kind": "feature",
                }
            ],
        )

    def test_blank_output_gives_no_commits(self):
        self.assertEqual(dayz.parse_git_log("\n\n"), [])

    def test_skips_lines_that_are_not_log_entries(self):
        out = "warning: something odd\na1b2c3d\t2026-12-29\tfeat: add export\n"
        self.assertEqual(len(dayz.parse_git_log(out)), 1)


class StreakTests(unittest.TestCase):
    def setUp(self):
        self.today = D(2026, 12, 29)

    def test_counts_consecutive_days_ending_today(self):
        active = {self.today, D(2026, 12, 28), D(2026, 12, 27)}
        self.assertEqual(dayz.compute_streak(active, self.today), 3)

    def test_streak_stays_alive_until_the_day_ends(self):
        active = {D(2026, 12, 28), D(2026, 12, 27)}
        self.assertEqual(dayz.compute_streak(active, self.today), 2)

    def test_a_gap_breaks_the_streak(self):
        active = {self.today, D(2026, 12, 27)}
        self.assertEqual(dayz.compute_streak(active, self.today), 1)

    def test_no_activity_means_zero(self):
        self.assertEqual(dayz.compute_streak(set(), self.today), 0)

    def test_only_old_activity_means_zero(self):
        self.assertEqual(dayz.compute_streak({D(2026, 12, 25)}, self.today), 0)


class NoteStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_and_load_roundtrip(self):
        dayz.add_note(self.home, "hello world", when=dt.datetime(2026, 12, 29, 9, 30))
        notes = dayz.load_notes(self.home)
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["text"], "hello world")
        self.assertEqual(notes[0]["date"], D(2026, 12, 29))
        self.assertEqual(notes[0]["time"], "09:30")

    def test_load_is_empty_when_nothing_was_logged(self):
        self.assertEqual(dayz.load_notes(self.home), [])

    def test_a_corrupt_line_is_skipped_not_fatal(self):
        dayz.add_note(self.home, "good note", when=dt.datetime(2026, 12, 29, 9, 0))
        with (self.home / "notes.jsonl").open("a", encoding="utf-8") as f:
            f.write("{not json\n")
        self.assertEqual([n["text"] for n in dayz.load_notes(self.home)], ["good note"])


class TodoTests(unittest.TestCase):
    def test_done_notes_close_matching_todos(self):
        notes = [
            {"text": "todo: write tests"},
            {"text": "todo: ship it"},
            {"text": "done: write tests"},
        ]
        self.assertEqual(dayz.open_todos(notes), ["ship it"])

    def test_an_empty_todo_is_ignored(self):
        self.assertEqual(dayz.open_todos([{"text": "todo:   "}]), [])


class SummaryTests(unittest.TestCase):
    def test_counts_each_kind(self):
        commits = [
            {"kind": "bug"},
            {"kind": "bug"},
            {"kind": "feature"},
            {"kind": "other"},
        ]
        self.assertEqual(
            dayz.summarize_commits(commits),
            {"bug": 2, "feature": 1, "other": 1},
        )


class BriefTests(unittest.TestCase):
    def setUp(self):
        self.today = D(2026, 12, 29)
        self.notes = [
            {"date": D(2026, 12, 29), "time": "08:00", "text": "todo: finish export"},
            {"date": D(2026, 12, 28), "time": "17:00", "text": "tried the cache idea"},
            {"date": D(2026, 12, 1), "time": "09:00", "text": "ancient note"},
        ]
        self.commits = [
            {"hash": "a1b2c3d", "date": D(2026, 12, 28), "subject": "feat: add export", "kind": "feature"},
        ]

    def test_brief_has_the_three_sections(self):
        out = dayz.build_brief(self.notes, self.commits, today=self.today, days=3)
        self.assertIn("## Open todos", out)
        self.assertIn("## Recent notes", out)
        self.assertIn("## Recent commits", out)

    def test_brief_shows_recent_items_and_hides_old_ones(self):
        out = dayz.build_brief(self.notes, self.commits, today=self.today, days=3)
        self.assertIn("finish export", out)
        self.assertIn("tried the cache idea", out)
        self.assertIn("feat: add export", out)
        self.assertNotIn("ancient note", out)


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = dict(os.environ, DAYZ_HOME=self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_dayz(self, *args, cwd=None):
        return subprocess.run(
            [sys.executable, str(DAYZ_SCRIPT), *args],
            capture_output=True,
            text=True,
            env=self.env,
            cwd=cwd or self.tmp.name,
        )

    def test_note_then_today_shows_it(self):
        self.assertEqual(self.run_dayz("note", "ship the thing").returncode, 0)
        result = self.run_dayz("today")
        self.assertEqual(result.returncode, 0)
        self.assertIn("ship the thing", result.stdout)

    def test_streak_counts_the_note_day(self):
        self.run_dayz("note", "first day")
        result = self.run_dayz("streak")
        self.assertEqual(result.returncode, 0)
        self.assertIn("Days alive in a row: 1", result.stdout)

    def test_days_must_be_at_least_one(self):
        result = self.run_dayz("brief", "--days", "0")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("Traceback", result.stderr)

    def test_unwritable_out_path_reports_cleanly(self):
        target = Path(self.tmp.name) / "missing" / "brief.md"
        result = self.run_dayz("brief", "--out", str(target))
        self.assertEqual(result.returncode, 1)
        self.assertIn("Could not write", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class GitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        self._git("init", "-q")
        self._git("config", "user.email", "dayz@example.invalid")
        self._git("config", "user.name", "dayz test")
        self._git("config", "commit.gpgsign", "false")
        for i, msg in enumerate(["fix: crash on empty input", "feat: add CSV export"], start=1):
            (self.repo / f"{i}.txt").write_text(msg)
            self._git("add", "-A")
            self._git("commit", "-q", "-m", msg)

    def tearDown(self):
        self.tmp.cleanup()

    def _git(self, *args):
        return subprocess.run(
            ["git", "-C", str(self.repo), *args],
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    def test_reads_todays_commits_from_a_real_repo(self):
        commits = dayz.git_commits(self.repo, since=dt.date.today())
        kinds = sorted(c["kind"] for c in commits)
        self.assertEqual(kinds, ["bug", "feature"])

    def test_a_plain_folder_gives_no_commits(self):
        with tempfile.TemporaryDirectory() as plain:
            self.assertEqual(dayz.git_commits(Path(plain), since=dt.date.today()), [])

    def _teammate_commits(self):
        self._git(
            "-c", "user.email=teammate@example.invalid",
            "-c", "user.name=teammate",
            "commit", "-q", "--allow-empty", "-m", "fix: teammate bug",
        )

    def test_author_email_reads_repo_config(self):
        self.assertEqual(dayz.author_email(self.repo), "dayz@example.invalid")

    def test_author_filter_keeps_only_my_commits(self):
        self._teammate_commits()
        mine = dayz.git_commits(self.repo, since=dt.date.today(), author="dayz@example.invalid")
        self.assertEqual(
            sorted(c["subject"] for c in mine),
            ["feat: add CSV export", "fix: crash on empty input"],
        )

    def test_today_lists_only_my_commits(self):
        self._teammate_commits()
        with tempfile.TemporaryDirectory() as home:
            env = dict(os.environ, DAYZ_HOME=home)
            result = subprocess.run(
                [sys.executable, str(DAYZ_SCRIPT), "today", "--repo", str(self.repo)],
                capture_output=True,
                text=True,
                env=env,
            )
        self.assertEqual(result.returncode, 0)
        self.assertIn("feat: add CSV export", result.stdout)
        self.assertNotIn("teammate bug", result.stdout)


if __name__ == "__main__":
    unittest.main()

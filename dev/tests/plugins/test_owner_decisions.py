import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "plugins/ramtoshiya/skills/owner-decisions/scripts/decisions.py"


def run(root, *args, env=None):
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=root, capture_output=True, text=True, env=env)


class OwnerDecisionsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.assertEqual(run(self.root, "init").returncode, 0)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def rules(self):
        result = run(self.root, "check")
        return result.returncode, sorted({line.split()[1] for line in result.stdout.splitlines() if not line.startswith(" ")})

    def test_init_in_an_empty_repository_passes_and_keeps_existing_files(self):
        self.assertEqual(self.rules(), (0, []))
        self.write(".claude/rules/process.md", "# Mine\n")
        run(self.root, "init")
        self.assertEqual((self.root / ".claude/rules/process.md").read_text(), "# Mine\n")
        self.assertEqual((self.root / "AGENTS.md").read_text().count("## Owner decisions"), 1)

    def test_a_cited_decision_passes_and_an_uncited_one_fails(self):
        self.write("docs/decisions/2026-01-02-use-tabs.md", "# Use tabs\n")
        self.assertEqual(self.rules(), (1, ["decisions/uncited"]))
        self.write(".claude/rules/style.md", "- Indent with tabs. [Use tabs](../../docs/decisions/2026-01-02-use-tabs.md)\n")
        self.assertEqual(self.rules(), (0, []))

    def test_a_decision_cited_in_a_doc_section_that_a_topic_page_lists_passes(self):
        self.write("docs/decisions/2026-01-02-use-tabs.md", "# Use tabs\n")
        self.write("docs/style.md", "# Style\n\n## Layout {:#layout}\n\nPages scroll.\n\n## Indentation\n\nIndent with tabs. [Use tabs](decisions/2026-01-02-use-tabs.md)\n")
        self.write(".claude/rules/style.md", "- [Layout](../../docs/style.md#layout)\n")
        result = run(self.root, "check")
        self.assertEqual(self.rules(), (1, ["decisions/uncited"]))
        self.assertIn("docs/style.md:9", result.stdout)
        self.write(".claude/rules/style.md", "- [Indentation](../../docs/style.md#indentation)\n")
        self.assertEqual(self.rules(), (0, []))
        self.write(".claude/rules/style.md", "- [Style](../../docs/style.md)\n")
        self.assertEqual(self.rules(), (0, []))

    def test_a_subsection_belongs_to_the_section_above_it(self):
        self.write("docs/decisions/2026-01-02-use-tabs.md", "# Use tabs\n")
        self.write("docs/style.md", "## Code {:#code}\n\n### Indentation\n\n[Use tabs](decisions/2026-01-02-use-tabs.md)\n\n## Prose\n")
        self.write(".claude/rules/style.md", "- [Code](../../docs/style.md#code)\n")
        self.assertEqual(self.rules(), (0, []))
        self.write(".claude/rules/style.md", "- [Prose](../../docs/style.md#prose)\n")
        self.assertEqual(self.rules(), (1, ["decisions/uncited"]))

    def test_a_topic_page_link_to_a_missing_doc_or_section_fails(self):
        self.write("docs/style.md", "# Style\n")
        self.write(".claude/rules/style.md", "- [Gone](../../docs/gone.md)\n- [Missing](../../docs/style.md#missing)\n- [Web](https://example.com/README.md)\n")
        returncode, rules = self.rules()
        self.assertEqual((returncode, rules), (1, ["decisions/spec-pointer"]))
        self.assertEqual(run(self.root, "check").stdout.count("decisions/spec-pointer"), 2)

    def test_a_numbered_record_fails_its_name(self):
        self.write("docs/decisions/0007-use-tabs.md", "# Use tabs\n")
        self.assertEqual(self.rules(), (1, ["decisions/name"]))

    def test_a_link_to_a_missing_record_fails_anywhere(self):
        self.write("docs/notes.md", "See [gone](decisions/2026-01-02-gone.md).\n")
        self.assertEqual(self.rules(), (1, ["decisions/reference"]))

    def test_citing_a_superseded_record_fails_and_the_old_record_needs_no_citation(self):
        self.write("docs/decisions/2026-01-02-use-tabs.md", "# Use tabs\n")
        self.write("docs/decisions/2026-02-03-use-spaces.md", "# Use spaces\n\nSupersedes: [Use tabs](2026-01-02-use-tabs.md)\n")
        self.write(".claude/rules/style.md", "- Indent with spaces. [Use spaces](../../docs/decisions/2026-02-03-use-spaces.md)\n")
        self.assertEqual(self.rules(), (0, []))
        self.write(".claude/rules/old.md", "- [Use tabs](../../docs/decisions/2026-01-02-use-tabs.md)\n")
        self.assertEqual(self.rules(), (1, ["decisions/superseded-citation"]))

    def test_a_record_past_its_deadline_needs_no_citation_and_list_marks_it(self):
        self.write("docs/decisions/2020-01-02-today-only.md", "# Today only\n\nUntil: 2020-01-03 05:00 KST\n")
        self.write("docs/decisions/2020-01-02-until-later.md", "# Until later\n\nUntil: 2999-01-01 00:00 +00:00\n")
        self.assertEqual(self.rules(), (1, ["decisions/uncited"]))
        listed = run(self.root, "list", "--all").stdout
        self.assertIn("Today only  (inactive)", listed)
        self.assertNotIn("Until later  (inactive)", listed)

    def test_a_copy_outside_git_is_checked_by_walking_its_files(self):
        self.write("docs/decisions/2026-01-02-use-tabs.md", "# Use tabs\n")
        with tempfile.TemporaryDirectory() as plain:
            subprocess.run(["cp", "-R", f"{self.root}/docs", f"{self.root}/.claude", plain], check=True)
            result = run(plain, "check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("decisions/uncited", result.stdout)


class LinkedWorktreeTest(unittest.TestCase):
    OLD = "docs/decisions/2026-01-02-use-tabs.md"
    NEW = "docs/decisions/2026-02-03-use-spaces.md"

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.main = Path(self.temp.name) / "main"
        self.linked = Path(self.temp.name) / "linked"
        self.main.mkdir()
        self.git(self.main, "init", "-q", "-b", "main")
        self.assertEqual(run(self.main, "init").returncode, 0)

    def tearDown(self):
        self.temp.cleanup()

    def git(self, root, *args):
        options = ["user.name=Test", "user.email=test@example.invalid", "core.hooksPath=/dev/null", "commit.gpgsign=false"]
        flags = [flag for option in options for flag in ("-c", option)]
        subprocess.run(["git", *flags, *args], cwd=root, check=True, capture_output=True)

    def write(self, root, path, text):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def commit(self, root):
        self.git(root, "add", "-A")
        self.git(root, "commit", "-q", "--allow-empty", "-m", "change")

    def ignore_records(self):
        self.write(self.main, ".gitignore", "docs/decisions/*\n!docs/decisions/README.md\n")

    def branch_off(self):
        self.commit(self.main)
        self.git(self.main, "worktree", "add", "-q", "-b", "linked", str(self.linked))

    def results(self, root):
        return [(result.returncode, result.stdout) for result in (run(root, "check"), run(root, "list", "--all"))]

    def test_ignored_records_written_after_the_worktree_are_read_from_the_main_checkout(self):
        self.ignore_records()
        self.branch_off()
        self.write(self.main, self.OLD, "# Use tabs\n")
        self.write(self.main, ".claude/rules/style.md", f"- [Use tabs](../../{self.OLD})\n")
        self.commit(self.main)
        self.git(self.linked, "merge", "-q", "main")
        self.assertEqual(self.results(self.linked), [(0, ""), (0, f"{self.OLD}  Use tabs\n")])
        self.assertEqual(self.results(self.linked), self.results(self.main))

    def test_the_main_checkout_replaces_the_worktrees_stale_ignored_copies(self):
        self.ignore_records()
        self.branch_off()
        self.write(self.linked, self.OLD, "# Stale title\n")
        self.write(self.linked, "docs/decisions/2026-01-02-renamed-since.md", "# Renamed since\n")
        self.write(self.linked, ".claude/rules/style.md", "- [Gone](../../docs/decisions/2026-01-02-renamed-since.md)\n")
        self.write(self.main, self.OLD, "# Use tabs\n")
        check, listed = self.results(self.linked)
        self.assertEqual(listed, (0, f"{self.OLD}  Use tabs\n"))
        self.assertIn("decisions/reference  docs/decisions/2026-01-02-renamed-since.md does not exist", check[1])
        self.assertIn(f"{self.OLD}:1:1  decisions/uncited", check[1])

    def test_tracked_records_come_from_the_worktrees_own_commit(self):
        self.write(self.main, self.OLD, "# Use tabs\n")
        self.write(self.main, ".claude/rules/style.md", f"- [Use tabs](../../{self.OLD})\n")
        self.branch_off()
        self.write(self.main, self.OLD, "# Edited in the main checkout\n")
        self.write(self.main, self.NEW, "# Use spaces\n")
        self.write(self.linked, "docs/decisions/2026-03-04-not-committed.md", "# Not committed\n")
        listed = run(self.linked, "list").stdout
        self.assertEqual(listed, f"{self.OLD}  Use tabs\ndocs/decisions/2026-03-04-not-committed.md  Not committed\n")

    def test_a_hooks_git_environment_does_not_expose_the_main_checkouts_tracked_records(self):
        self.ignore_records()
        self.branch_off()
        self.write(self.main, self.NEW, "# Use spaces\n")
        self.git(self.main, "add", "-f", self.NEW)
        self.commit(self.main)
        git_dir = self.main / ".git/worktrees/linked"
        hook = {**os.environ, "GIT_DIR": str(git_dir), "GIT_INDEX_FILE": str(git_dir / "index")}
        self.assertEqual(run(self.linked, "list", env=hook).stdout, "")

    def test_a_bare_repositorys_worktree_keeps_its_own_ignored_records(self):
        self.ignore_records()
        self.commit(self.main)
        bare = Path(self.temp.name) / "bare.git"
        self.git(self.main, "clone", "-q", "--bare", str(self.main), str(bare))
        self.git(bare, "worktree", "add", "-q", "-b", "linked", str(self.linked))
        self.write(self.linked, self.OLD, "# Use tabs\n")
        self.assertEqual(run(self.linked, "list").stdout, f"{self.OLD}  Use tabs\n")


if __name__ == "__main__":
    unittest.main()

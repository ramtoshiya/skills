import importlib.util
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[3] / "setup/agents/sync.py"
SPEC = importlib.util.spec_from_file_location("agent_sync", SOURCE)
sync = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = sync
SPEC.loader.exec_module(sync)


def git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()


def commit(path, message):
    git(path, "add", ".")
    git(path, "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm", message)
    return git(path, "rev-parse", "HEAD")


def claude_rows(rows):
    return [row for row in rows if row["host"] not in {"antigravity", "hermes"}]


class AgentSyncTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.home = Path(self.temporary.name).resolve()
        self.root = self.home / "repository"
        (self.root / ".claude-plugin").mkdir(parents=True)
        (self.root / "setup/agents").mkdir(parents=True)
        self.marketplace = self.root / ".claude-plugin/marketplace.json"
        commands = self.home / "bin"
        commands.mkdir()
        (commands / "claude").write_text("#!/bin/sh\nexit 99\n")
        (commands / "claude").chmod(0o755)
        self.environment = patch.dict(os.environ, {
            "PATH": str(commands) + os.pathsep + os.environ["PATH"],
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
            "HOME": str(self.home), "XDG_STATE_HOME": str(self.home / "state"),
            "CLAUDE_CONFIG_DIR": str(self.home / ".claude"),
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.upstream = self.home / "upstream"
        (self.upstream / "plugins/example/skills/writing").mkdir(parents=True)
        (self.upstream / "plugins/example/skills/writing/SKILL.md").write_text("original skill\n")
        git(self.upstream, "init", "-q")
        self.first = commit(self.upstream, "Initial")
        self.source = self.install_source(self.first)
        self.entry = {"name": "example", "source": {
            "source": "git-subdir", "url": "example/skills", "path": "plugins/example", "sha": self.first,
        }}
        self.set_entries([self.entry])
        git(self.root, "init", "-q")
        commit(self.root, "Approve source")

    def set_entries(self, entries):
        sync.write_json(self.marketplace, {"name": "example", "plugins": entries})

    def install_source(self, revision):
        target = self.home / "state/ramtoshiya-agents/sources/example/skills" / revision
        target.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "-q", str(self.upstream), str(target)], check=True)
        git(target, "checkout", "--detach", "-q", revision)
        return target / "plugins/example"

    def cache(self):
        return self.home / ".claude/plugins/cache/example/example/local"

    def deploy(self, source):
        cache = shlex.quote(str(self.cache()))
        return f"rm -rf {cache} && mkdir -p {shlex.quote(str(self.cache().parent))} && cp -R {shlex.quote(str(source))} {cache}"

    def fake_cli(self, commands=None, folder=None):
        marketplaces = [{"name": "example", "path": str(self.root)}]
        present = [{"id": "example@example", "scope": "user", "installPath": str(self.cache()), "enabled": True,
                    "readFromFolder": str(folder) if folder else None}]
        cases = "".join(f"  {shlex.quote(call)}) {snippet} ;;\n" for call, snippet in (commands or {}).items())
        script = (
            "#!/bin/sh\n"
            f"printf '%s\\n' \"$*\" >> {shlex.quote(str(self.home / 'claude.log'))}\n"
            'case "$*" in\n'
            f"  'plugin marketplace list --json') printf '%s\\n' {shlex.quote(json.dumps(marketplaces))} ;;\n"
            f"  'plugin list --json') if [ -d {shlex.quote(str(self.cache()))} ]; then printf '%s\\n' {shlex.quote(json.dumps(present))}; "
            "else printf '%s\\n' '[]'; fi ;;\n"
            f"{cases}"
            "  *) exit 98 ;;\n"
            "esac\n"
        )
        (self.home / "bin/claude").write_text(script)

    def changes(self):
        log = self.home / "claude.log"
        calls = log.read_text().splitlines() if log.exists() else []
        return [call for call in calls if not call.startswith(("plugin marketplace list", "plugin list"))]

    def execute(self, apply):
        operation = sync.Sync(self.root)
        return operation, operation.process(apply=apply)

    def use_hook_plugin(self, source):
        for output in sync.hook_binary.OUTPUTS:
            (self.root / output).parent.mkdir(parents=True, exist_ok=True)
        hooks = self.root / "plugins/ramtoshiya/hooks"
        (hooks / "main.go").write_text(source)
        (self.root / ".gitignore").write_text("/plugins/*/hooks/ramtoshiya-hooks\n/plugins/*/hooks/.ramtoshiya-hooks.*\n")
        self.set_entries([{"name": "example", "source": "./plugins/ramtoshiya"}])
        commit(self.root, "Change the hook source")
        for name, script in (
            ("mise", "exit 1\n"),
            ("go", 'while [ $# -gt 1 ]; do [ "$1" = -o ] && out=$2; shift; done\n'
                   'if grep -q broken main.go; then echo "main.go: syntax error" >&2; exit 1; fi\n'
                   'cp main.go "$out"\n'),
        ):
            (self.home / "bin" / name).write_text("#!/bin/sh\n" + script)
            (self.home / "bin" / name).chmod(0o755)
        return hooks

    def test_sync_installs_repeats_without_writes_and_updates_after_a_pin_change(self):
        self.fake_cli({"plugin install example@example --scope user": self.deploy(self.source)})
        operation, rows = self.execute(True)
        self.assertEqual(rows[0]["status"], "updated")
        state_before = operation.state_path.read_bytes(), operation.state_path.stat().st_mtime_ns
        _, rows = self.execute(True)
        self.assertEqual(rows[0]["status"], "ok")
        self.assertEqual((operation.state_path.read_bytes(), operation.state_path.stat().st_mtime_ns), state_before)
        (self.upstream / "plugins/example/skills/writing/SKILL.md").write_text("updated skill\n")
        revision = commit(self.upstream, "Update")
        new = self.install_source(revision)
        self.entry["source"]["sha"] = revision
        self.set_entries([self.entry])
        self.fake_cli({"plugin update example@example --scope user": self.deploy(new)})
        _, rows = self.execute(True)
        self.assertEqual(rows[0]["status"], "updated")
        self.assertEqual((self.cache() / "skills/writing/SKILL.md").read_text(), "updated skill\n")
        self.assertEqual(sync.read_json(operation.state_path)["packages"]["claude:example"]["pin"], revision)
        self.assertEqual(self.changes(), [
            "plugin install example@example --scope user", "plugin update example@example --scope user",
        ])

    def test_plugin_selection_limits_installation_and_retirement(self):
        other = self.upstream / "plugins/other/skills/research/SKILL.md"
        other.parent.mkdir(parents=True)
        other.write_text("other package\n")
        revision = commit(self.upstream, "Add other package")
        self.install_source(revision)
        self.entry["source"]["sha"] = revision
        second = {"name": "other", "source": {**self.entry["source"], "path": "plugins/other"}}
        self.set_entries([self.entry, second])
        example = sync.Sync(self.root).sources.package(self.entry)
        self.fake_cli({
            "plugin install example@example --scope user": self.deploy(example.root),
            "plugin uninstall example@example --scope user --keep-data": "",
        })
        rows = claude_rows(sync.Sync(self.root).process())
        self.assertEqual([row["component"] for row in rows], ["example", "other"])
        rows = claude_rows(sync.Sync(self.root).process(apply=True, selected=["example"]))
        self.assertEqual([(row["component"], row["status"]) for row in rows], [("example", "updated")])
        self.assertEqual(self.changes(), ["plugin install example@example --scope user"])
        operation = sync.Sync(self.root)
        package = operation.sources.package(second)
        installed = self.home / "installed-other"
        shutil.copytree(package.root, installed)
        operation.remember("other", installed, package)
        self.set_entries([])
        rows = claude_rows(sync.Sync(self.root).process(selected=["example"]))
        self.assertEqual([(row["component"], row["status"]) for row in rows], [("example", "drift")])
        operation = sync.Sync(self.root)
        rows = claude_rows(operation.process(apply=True, selected=["example"]))
        self.assertEqual([(row["component"], row["status"]) for row in rows], [("example", "updated")])
        self.assertEqual(self.changes()[1:], ["plugin uninstall example@example --scope user --keep-data"])
        self.assertEqual(set(sync.read_json(operation.state_path)["packages"]), {"claude:other"})
        with self.assertRaisesRegex(sync.Conflict, "Unknown plugins"):
            sync.Sync(self.root).process(apply=True, selected=["typo"])

    def test_status_is_offline_and_does_not_create_state(self):
        self.fake_cli()
        operation = sync.Sync(self.root)
        rows = claude_rows(operation.process())
        self.assertEqual([(row["host"], row["status"]) for row in rows], [("claude", "drift")])
        shutil.rmtree(self.home / "state/ramtoshiya-agents/sources")
        rows = sync.Sync(self.root).process()
        self.assertEqual(rows[0]["status"], "conflict")
        self.assertIn("not cached", rows[0]["detail"])
        self.assertEqual(self.changes(), [])
        self.assertFalse(operation.state_path.exists())

    def test_modified_pinned_source_is_not_installed_or_overwritten(self):
        (self.source / "skills/writing/SKILL.md").write_text("local customization\n")
        self.fake_cli()
        _, rows = self.execute(True)
        self.assertEqual(rows[0]["status"], "conflict")
        self.assertIn("Modified source", rows[0]["detail"])
        self.assertEqual(self.changes(), [])
        self.assertEqual((self.source / "skills/writing/SKILL.md").read_text(), "local customization\n")

    def test_installation_from_an_earlier_approved_pin_is_updated(self):
        shutil.copytree(self.source, self.cache())
        (self.upstream / "plugins/example/skills/writing/SKILL.md").write_text("updated skill\n")
        revision = commit(self.upstream, "Update")
        new = self.install_source(revision)
        self.entry["source"]["sha"] = revision
        self.set_entries([self.entry])
        commit(self.root, "Update pin")
        self.fake_cli({"plugin update example@example --scope user": self.deploy(new)})
        _, rows = self.execute(True)
        self.assertEqual(rows[0]["status"], "updated")
        self.assertEqual(self.changes(), ["plugin update example@example --scope user"])
        self.assertEqual((self.cache() / "skills/writing/SKILL.md").read_text(), "updated skill\n")

    def test_committed_but_unapproved_customization_is_not_adopted(self):
        (self.upstream / "plugins/example/skills/writing/SKILL.md").write_text("committed local customization\n")
        custom = self.install_source(commit(self.upstream, "Customize"))
        shutil.copytree(custom, self.cache())
        self.fake_cli()
        _, rows = self.execute(True)
        self.assertEqual(rows[0]["status"], "conflict")
        self.assertIn("Unrecognized or modified installation", rows[0]["detail"])
        self.assertEqual(self.changes(), [])
        self.assertEqual((self.cache() / "skills/writing/SKILL.md").read_text(), "committed local customization\n")

    def test_locally_changed_installation_is_neither_updated_nor_retired(self):
        self.fake_cli({"plugin install example@example --scope user": self.deploy(self.source)})
        self.execute(True)
        edited = self.cache() / "skills/writing/SKILL.md"
        edited.write_text("local edit\n")
        for declared in (True, False):
            with self.subTest(declared=declared):
                self.set_entries([self.entry] if declared else [])
                operation, rows = self.execute(True)
                self.assertEqual(rows[0]["status"], "conflict")
                self.assertIn("Locally changed", rows[0]["detail"])
                self.assertEqual(self.changes(), ["plugin install example@example --scope user"])
                self.assertEqual(edited.read_text(), "local edit\n")
                self.assertIn("claude:example", sync.read_json(operation.state_path)["packages"])

    def test_retiring_a_package_unregisters_it_and_forgets_its_record(self):
        install = "plugin install example@example --scope user"
        retire = "plugin uninstall example@example --scope user --keep-data"
        self.fake_cli({install: self.deploy(self.source), retire: ""})
        self.execute(True)
        self.set_entries([])
        operation, rows = self.execute(True)
        self.assertEqual([row["status"] for row in claude_rows(rows)], ["updated"])
        self.assertEqual(self.changes(), [install, retire])
        self.assertNotIn("claude:example", sync.read_json(operation.state_path)["packages"])
        self.assertTrue((self.source / "skills/writing/SKILL.md").is_file())

    def test_a_package_whose_directory_left_with_its_entry_is_retired(self):
        install = "plugin install example@example --scope user"
        retire = "plugin uninstall example@example --scope user --keep-data"
        self.fake_cli({install: self.deploy(self.source), retire: ""})
        operation, _ = self.execute(True)
        shutil.rmtree(sync.read_json(operation.state_path)["packages"]["claude:example"]["path"])
        self.set_entries([])
        operation, rows = self.execute(True)
        self.assertEqual([row["status"] for row in claude_rows(rows)], ["updated"])
        self.assertEqual(self.changes(), [install, retire])
        self.assertNotIn("claude:example", sync.read_json(operation.state_path)["packages"])

    def test_native_install_does_not_enable_an_already_enabled_plugin(self):
        self.fake_cli({
            "plugin install example@example --scope user": self.deploy(self.source),
            "plugin enable example@example --scope user": ":",
        })
        operation, rows = self.execute(True)
        self.assertEqual(rows[0]["status"], "updated")
        _, rows = self.execute(True)
        self.assertEqual(rows[0]["status"], "ok")
        self.assertEqual(self.changes(), ["plugin install example@example --scope user"])
        self.assertEqual((self.cache() / "skills/writing/SKILL.md").read_text(), "original skill\n")
        self.assertEqual(sync.read_json(operation.state_path)["packages"]["claude:example"]["pin"], self.first)

    def test_installer_success_is_not_accepted_when_cached_contents_remain_stale(self):
        self.fake_cli({"plugin install example@example --scope user": self.deploy(self.source)})
        operation, rows = self.execute(True)
        self.assertEqual(rows[0]["status"], "updated")
        state_before = operation.state_path.read_bytes()
        (self.upstream / "plugins/example/skills/writing/SKILL.md").write_text("updated skill\n")
        revision = commit(self.upstream, "Update")
        self.install_source(revision)
        self.entry["source"]["sha"] = revision
        self.set_entries([self.entry])
        self.fake_cli({"plugin update example@example --scope user": ":"})
        operation, rows = self.execute(True)
        self.assertEqual(rows[0]["status"], "conflict")
        self.assertIn("Native installer did not reconcile", rows[0]["detail"])
        self.assertEqual(self.changes(), [
            "plugin install example@example --scope user", "plugin update example@example --scope user",
        ])
        self.assertEqual((self.cache() / "skills/writing/SKILL.md").read_text(), "original skill\n")
        self.assertEqual(operation.state_path.read_bytes(), state_before)

    def test_symlinked_state_file_is_not_replaced_or_written_through(self):
        shutil.copytree(self.source, self.cache())
        self.fake_cli()
        target = self.home / "dotfiles/state.json"
        sync.write_json(target, {"version": 1, "packages": {}})
        state = sync.Sync(self.root).state_path
        state.parent.mkdir(parents=True, exist_ok=True)
        state.symlink_to(target)
        before = target.read_bytes()
        _, rows = self.execute(True)
        self.assertEqual(rows[0]["status"], "conflict")
        self.assertIn("symlinked", rows[0]["detail"])
        self.assertTrue(state.is_symlink())
        self.assertEqual(target.read_bytes(), before)

    def test_lock_rejects_concurrent_sync(self):
        first = sync.Sync(self.root)
        second = sync.Sync(self.root)
        with first.lock():
            with self.assertRaisesRegex(sync.Conflict, "Another agent sync"):
                with second.lock():
                    self.fail("concurrent sync acquired the lock")

    def test_sync_builds_the_hook_binary_before_installing_and_status_compares_it_with_its_source(self):
        hooks = self.use_hook_plugin("package main // v1\n")
        installed = self.cache()
        shutil.copytree(self.root / "plugins/ramtoshiya", installed)
        update = "plugin update example@example --scope user"
        self.fake_cli({update: self.deploy(self.root / "plugins/ramtoshiya")})
        steps = [
            (False, [("build", "drift"), ("claude", "ok")]),
            (True, [("build", "updated"), ("claude", "updated")]),
            (True, [("build", "ok"), ("claude", "ok")]),
        ]
        for apply, expected in steps:
            _, rows = self.execute(apply)
            self.assertEqual([(row["host"], row["status"]) for row in claude_rows(rows)], expected)
        self.assertEqual((installed / "hooks/ramtoshiya-hooks").read_text(), "package main // v1\n")

        (hooks / "main.go").write_text("package main // v2\n")
        commit(self.root, "Change the hook")
        _, rows = self.execute(False)
        self.assertEqual([(row["host"], row["status"]) for row in claude_rows(rows)], [("build", "drift"), ("claude", "drift")])
        self.assertEqual(sorted(path.name for path in hooks.iterdir()), ["main.go", "ramtoshiya-hooks"])
        _, rows = self.execute(True)
        self.assertEqual([(row["host"], row["status"]) for row in claude_rows(rows)], [("build", "updated"), ("claude", "updated")])
        self.assertEqual((installed / "hooks/ramtoshiya-hooks").read_text(), "package main // v2\n")
        self.assertEqual(self.changes(), [update, update])

    def test_failed_hook_build_stops_sync_before_any_install(self):
        self.use_hook_plugin("package main // broken\n")
        self.fake_cli({"plugin install example@example --scope user": self.deploy(self.root / "plugins/ramtoshiya")})
        operation, rows = self.execute(True)
        self.assertEqual([(row["host"], row["status"]) for row in rows], [("build", "conflict")])
        self.assertIn("main.go: syntax error", rows[0]["detail"])
        self.assertEqual(self.changes(), [])
        self.assertFalse(operation.state_path.exists())

    def test_git_source_checks_include_untracked_files_and_symlinks(self):
        (self.source / "unexpected").symlink_to(self.home / "private")
        self.fake_cli()
        _, rows = self.execute(True)
        self.assertEqual(rows[0]["status"], "conflict")
        self.assertIn("unexpected", rows[0]["detail"])

    def add_local_packages(self):
        for name in ("local/.antigravity-plugin/plugin.json", "local/skills/own/SKILL.md", "cc/skills/cc/SKILL.md"):
            (self.root / "plugins" / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / "plugins" / name).write_text("{}\n")
        local = [{"name": name, "source": f"./plugins/{name}"} for name in ("local", "cc")]
        self.set_entries([self.entry, *local])
        commit(self.root, "Add local packages")

    def antigravity(self, apply, selected=None):
        rows = sync.Sync(self.root).process(apply=apply, selected=selected)
        return {row["component"]: row["status"] for row in rows if row["host"] == "antigravity"}

    def inherited_paths(self, kind):
        personal = sync.read_json(self.home / f".gemini/config/{kind}.json")
        return [entry["path"] for inherited in personal["inherits"]
                for entry in sync.read_json(Path(inherited["path"]))["entries"]]

    def tree(self):
        return {str(path): path.read_bytes() for directory in (".gemini", "state")
                for path in (self.home / directory).rglob("*") if path.is_file() and "sources" not in path.parts}

    def test_antigravity_loads_local_plugins_and_third_party_skills_and_keeps_user_entries(self):
        self.add_local_packages()
        self.fake_cli()
        personal = self.home / ".gemini/config/plugins.json"
        sync.write_json(personal, {"entries": [{"path": "/mine"}], "inherits": [{"path": "/team.json"}], "other": 1})
        before = self.tree()
        self.assertEqual(self.antigravity(False), {
            "example": "drift", "local": "drift", "cc": "skipped",
            "manifest:plugins": "drift", "manifest:skills": "drift", "bb-skills": "ok",
        })
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.antigravity(True), {
            "example": "updated", "local": "updated", "cc": "skipped",
            "manifest:plugins": "updated", "manifest:skills": "updated", "bb-skills": "updated",
        })
        generated = self.home / "state/ramtoshiya-agents/antigravity/plugins.json"
        self.assertEqual(sync.read_json(personal), {
            "entries": [{"path": "/mine"}],
            "inherits": [{"path": "/team.json"}, {"path": str(generated)}],
            "other": 1,
        })
        self.assertEqual(sync.read_json(generated), {"entries": [{"path": str(self.root / "plugins/local")}]})
        self.assertEqual(self.inherited_paths("skills"), [str(self.source / "skills/writing")])
        bb_skills = self.home / "state/ramtoshiya-agents/antigravity/bb-skills"
        self.assertEqual(sorted(item.name for item in bb_skills.iterdir()), ["own", "writing"])
        self.assertEqual((bb_skills / "own").readlink(), self.root / "plugins/local/skills/own")
        self.assertEqual((bb_skills / "writing").readlink(), self.source / "skills/writing")
        applied = self.tree()
        for apply in (False, True):
            self.assertEqual(self.antigravity(apply), {
                "example": "ok", "local": "ok", "cc": "skipped",
                "manifest:plugins": "ok", "manifest:skills": "ok", "bb-skills": "ok",
            })
        self.assertEqual(self.tree(), applied)

    def test_antigravity_selection_limits_updates_and_retirement(self):
        self.add_local_packages()
        self.fake_cli()
        (self.home / ".gemini").mkdir()
        plugin = [str(self.root / "plugins/local")]
        skills = [str(self.source / "skills/writing")]
        self.antigravity(True, selected=["local"])
        self.assertEqual((self.inherited_paths("plugins"), self.inherited_paths("skills")), (plugin, []))
        self.antigravity(True)
        self.set_entries([])
        self.assertEqual(self.antigravity(True, selected=["example"])["example"], "updated")
        self.assertEqual((self.inherited_paths("plugins"), self.inherited_paths("skills")), (plugin, []))
        self.assertEqual(self.antigravity(False)["local"], "drift")
        self.assertEqual(self.inherited_paths("plugins"), plugin)
        self.assertEqual(self.antigravity(True)["local"], "updated")
        self.assertEqual((self.inherited_paths("plugins"), self.inherited_paths("skills")), ([], []))
        self.set_entries([self.entry])
        self.antigravity(True)
        self.assertEqual(self.inherited_paths("skills"), skills)

    def test_malformed_personal_antigravity_manifest_is_a_conflict_and_is_left_alone(self):
        self.fake_cli()
        personal = self.home / ".gemini/config/skills.json"
        personal.parent.mkdir(parents=True)
        for content in ("[]\n", '{"inherits": {}}\n', "{broken\n"):
            with self.subTest(content=content):
                personal.write_text(content)
                self.assertEqual(self.antigravity(True)["manifest:skills"], "conflict")
                self.assertEqual(personal.read_text(), content)

    def test_antigravity_without_a_gemini_directory_is_absent_and_gets_no_files(self):
        self.fake_cli()
        self.assertEqual(self.antigravity(True), {"host": "absent"})
        self.assertFalse((self.home / ".gemini").exists())
        self.assertFalse((self.home / "state/ramtoshiya-agents/antigravity").exists())

    def test_antigravity_bb_skills_includes_hermes_and_filtered_user_entries_and_prunes_stale(self):
        self.add_local_packages()
        self.fake_cli()
        hermes_profile = self.home / ".hermes/profiles/coder"
        learned = hermes_profile / "claude-skills-plugin/skills/learned-one"
        learned.mkdir(parents=True)
        (learned / "SKILL.md").write_text("learned\n")
        extra_parent = self.home / "extra-skills"
        for name in ("keep-me", "skip-me", "not-included"):
            (extra_parent / name).mkdir(parents=True)
            (extra_parent / name / "SKILL.md").write_text(f"{name}\n")
        direct_skill = self.home / "direct-skill"
        direct_skill.mkdir()
        (direct_skill / "SKILL.md").write_text("direct\n")
        personal = self.home / ".gemini/config/skills.json"
        sync.write_json(personal, {
            "entries": [
                {"path": str(extra_parent), "include_only": ["keep-me", "skip-me"], "exclude": ["skip-me"]},
                {"path": str(direct_skill)},
            ],
        })
        bb_skills = self.home / "state/ramtoshiya-agents/antigravity/bb-skills"
        bb_skills.mkdir(parents=True)
        (bb_skills / "stale-link").symlink_to(self.home / "gone")
        self.assertEqual(self.antigravity(False)["bb-skills"], "drift")
        self.assertEqual(self.antigravity(True)["bb-skills"], "updated")
        self.assertIn(str(hermes_profile / "claude-skills-plugin/skills"), self.inherited_paths("skills"))
        self.assertEqual(sorted(item.name for item in bb_skills.iterdir()),
                         ["direct-skill", "keep-me", "learned-one", "own", "writing"])
        self.assertEqual(self.antigravity(False)["bb-skills"], "ok")
        conflict_dir = bb_skills / "real-dir"
        conflict_dir.mkdir()
        (conflict_dir / "note.txt").write_text("keep")
        self.assertEqual(self.antigravity(True)["bb-skills"], "conflict")
        self.assertEqual((conflict_dir / "note.txt").read_text(), "keep")

    def test_antigravity_cli_settings_reconciles_agent_mode_preserving_other_keys(self):
        cli_dir = self.home / ".gemini/antigravity-cli"
        cli_dir.mkdir(parents=True)
        settings_path = cli_dir / "settings.json"
        sync.write_json(settings_path, {"model": "gemini-helium-high", "trustedWorkspaces": ["/tmp/work"]})
        rows = []
        record = lambda host, name, status, detail: rows.append({"host": host, "component": name, "status": status, "detail": detail})
        sync.antigravity_settings(record, apply=False)
        self.assertEqual(rows[-1]["status"], "drift")
        self.assertNotIn("agentMode", sync.read_json(settings_path))
        sync.antigravity_settings(record, apply=True)
        self.assertEqual(rows[-1]["status"], "updated")
        self.assertEqual(sync.read_json(settings_path), {
            "model": "gemini-helium-high",
            "trustedWorkspaces": ["/tmp/work"],
            "agentMode": "accept-edits",
        })
        sync.antigravity_settings(record, apply=False)
        self.assertEqual(rows[-1]["status"], "ok")

    def read_from_folder(self):
        folder = self.root / "plugins/example"
        (folder / "skills/writing").mkdir(parents=True)
        (folder / "skills/writing/SKILL.md").write_text("current skill\n")
        self.set_entries([{"name": "example", "source": "./plugins/example"}])
        commit(self.root, "Add a plugin that Claude reads from its folder")
        shutil.copytree(self.source, self.cache())
        (self.cache() / "skills/writing/SKILL.md").write_text("stale snapshot\n")
        self.fake_cli(folder=folder)
        return folder

    def test_cache_snapshot_of_a_plugin_read_from_its_folder_becomes_a_link_to_the_folder(self):
        folder = self.read_from_folder()
        self.assertEqual(self.execute(False)[1][0]["status"], "drift")
        self.assertEqual((self.cache() / "skills/writing/SKILL.md").read_text(), "stale snapshot\n")
        operation, rows = self.execute(True)
        self.assertEqual(rows[0]["status"], "updated")
        self.assertTrue(self.cache().is_symlink())
        self.assertEqual(self.cache().resolve(), folder.resolve())
        self.assertEqual((self.cache() / "skills/writing/SKILL.md").read_text(), "current skill\n")
        self.assertEqual([path.name for path in self.cache().parent.iterdir()], [self.cache().name])
        state = operation.state_path.read_bytes(), operation.state_path.stat().st_mtime_ns
        for apply in (False, True):
            self.assertEqual(self.execute(apply)[1][0]["status"], "ok")
        self.assertEqual((operation.state_path.read_bytes(), operation.state_path.stat().st_mtime_ns), state)
        self.assertEqual(self.changes(), [])

    def test_cache_snapshot_outside_the_claude_cache_is_a_conflict_and_is_left_alone(self):
        self.read_from_folder()
        outside = self.home / "elsewhere"
        shutil.move(self.cache(), outside)
        self.cache().parent.rmdir()
        self.fake_cli(folder=self.root / "plugins/example")
        script = self.home / "bin/claude"
        script.write_text(script.read_text().replace(str(self.cache()), str(outside)))
        rows = claude_rows(self.execute(True)[1])
        self.assertEqual(rows[0]["status"], "conflict")
        self.assertTrue(outside.is_dir() and not outside.is_symlink())

    def hermes_skills(self, profile="operator"):
        return self.home / ".hermes/profiles" / profile / "skills"

    def hermes_rows(self, apply):
        return {row["component"]: row["status"] for row in sync.Sync(self.root).process(apply=apply)
                if row["host"] == "hermes"}

    def test_hermes_profile_skills_named_like_declared_skills_are_links_to_their_source(self):
        self.fake_cli()
        skills = self.hermes_skills()
        for name, text in (("writing", "old copy"), ("notes", "profile only")):
            (skills / name).mkdir(parents=True)
            (skills / name / "SKILL.md").write_text(text + "\n")
        self.hermes_skills("empty").mkdir(parents=True)
        self.assertEqual(self.hermes_rows(False), {"profile:operator": "drift"})
        self.assertEqual((skills / "writing/SKILL.md").read_text(), "old copy\n")
        self.assertEqual(self.hermes_rows(True), {"profile:operator": "updated"})
        self.assertTrue((skills / "writing").is_symlink())
        self.assertEqual((skills / "writing").resolve(), (self.source / "skills/writing").resolve())
        self.assertEqual((skills / "writing/SKILL.md").read_text(), "original skill\n")
        self.assertEqual((skills / "notes/SKILL.md").read_text(), "profile only\n")
        self.assertEqual(sorted(path.name for path in skills.iterdir()), ["notes", "writing"])
        for apply in (False, True):
            self.assertEqual(self.hermes_rows(apply), {"profile:operator": "ok"})
        (self.upstream / "plugins/example/skills/writing/SKILL.md").write_text("updated skill\n")
        revision = commit(self.upstream, "Update")
        new = self.install_source(revision)
        self.entry["source"]["sha"] = revision
        self.set_entries([self.entry])
        self.assertEqual(self.hermes_rows(True), {"profile:operator": "updated"})
        self.assertEqual((skills / "writing").resolve(), (new / "skills/writing").resolve())

    def test_hermes_without_profiles_adds_no_rows_and_no_directories(self):
        self.fake_cli()
        self.assertEqual(self.hermes_rows(True), {})
        self.assertFalse((self.home / ".hermes").exists())


if __name__ == "__main__":
    unittest.main()

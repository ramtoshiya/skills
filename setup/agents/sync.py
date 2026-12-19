"""Reconcile agent packages, registered Claude profiles, and Antigravity."""

import argparse
from copy import deepcopy
from contextlib import contextmanager
from dataclasses import dataclass, field
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hook_binary  # noqa: E402
import level  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
IGNORED = {".git", "__pycache__", ".DS_Store", ".in_use"}
CLAUDE_PREFIX = "claude:"
ANTIGRAVITY_PREFIX = "antigravity:"
PREFERENCES_BEGIN = b"<!-- BEGIN ramtoshiya:preferences -->"
PREFERENCES_END = b"<!-- END ramtoshiya:preferences -->"
PREFERENCES_HINT = re.compile(rb"ramtoshiya:preferences|<!--\s*(?:BEGIN|END)\s+ramtoshiya\b", re.IGNORECASE)
CONTEXT_BUDGET_FILE = "setup/agents/context-budget.json"
ANTIGRAVITY_SETTINGS = {"agentMode": "accept-edits"}


class Conflict(Exception):
    pass


ERRORS = (Conflict, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError)


def run(*args):
    result = subprocess.run(args, capture_output=True, text=True, stdin=subprocess.DEVNULL, check=False, timeout=300)
    if result.returncode:
        raise Conflict(f"{args[0]} failed: {(result.stderr or result.stdout).strip()}")
    return result.stdout


def read_json(path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


def write_json(path, data):
    write_bytes(path, (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode())


def write_bytes(path, data):
    if path.is_symlink():
        raise Conflict(f"Refusing to replace a symlinked configuration file: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            temporary.chmod(stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def reconcile_instructions(actual, source, path):
    begins = actual.count(PREFERENCES_BEGIN)
    ends = actual.count(PREFERENCES_END)
    hints = len(PREFERENCES_HINT.findall(actual))
    if not begins and not ends and not hints:
        separator = b"\n" if actual and not actual.endswith(b"\n") else b""
        prefix = actual + separator + PREFERENCES_BEGIN
        suffix = PREFERENCES_END + b"\n"
    elif begins == 1 and ends == 1 and hints == 2 and actual.index(PREFERENCES_BEGIN) < actual.index(PREFERENCES_END):
        start = actual.index(PREFERENCES_BEGIN) + len(PREFERENCES_BEGIN)
        end = actual.index(PREFERENCES_END)
        prefix, suffix = actual[:start], actual[end:]
    else:
        raise Conflict(f"Malformed or duplicate managed instruction markers in {path}")
    body = b"\n" + source + (b"" if source.endswith(b"\n") else b"\n")
    return prefix + body + suffix


def preferences_source(root):
    path = root / "setup/agents/preferences.md"
    try:
        source = path.read_bytes()
    except OSError as error:
        raise Conflict(f"Cannot use instructions source: {path}") from error
    if PREFERENCES_HINT.search(source):
        raise Conflict(f"Cannot use instructions source: {path}")
    return source


def reconcile_instructions_file(path, source, apply):
    try:
        actual = path.read_bytes() if path.exists() or path.is_symlink() else b""
    except OSError as error:
        raise Conflict(f"Cannot read instructions file: {path}") from error
    merged = reconcile_instructions(actual, source, path)
    if merged == actual:
        return "ok"
    if apply:
        write_bytes(path, merged)
        return "updated"
    return "drift"


def settings_json(path, missing=None):
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    def invalid_constant(_value):
        raise ValueError("Invalid JSON constant")

    try:
        if not path.exists() and not path.is_symlink():
            if missing is not None:
                return deepcopy(missing)
            raise Conflict(f"Missing JSON file: {path}")
        data = json.loads(path.read_text(), object_pairs_hook=unique_keys, parse_constant=invalid_constant)
    except (ValueError, UnicodeError) as error:
        raise Conflict(f"Invalid JSON in {path}") from error
    except OSError as error:
        raise Conflict(f"Cannot read JSON file: {path}") from error
    if not isinstance(data, dict):
        raise Conflict(f"Expected a JSON object in {path}")
    return data


def same_value(left, right):
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def overlay_settings(base, layer, prefix=""):
    result = deepcopy(base)
    for key, value in layer.items():
        name = f"{prefix}.{key}" if prefix else key
        old = result.get(key)
        if isinstance(old, dict) and isinstance(value, dict):
            result[key] = overlay_settings(old, value, name)
        elif isinstance(old, list) and isinstance(value, list):
            result[key] = old + [item for item in value if not any(same_value(item, entry) for entry in old)]
        elif name == "permissions" and isinstance(old, dict):
            raise Conflict(f"Expected an object in profile settings: {name}")
        elif name == "permissions.deny" and isinstance(old, list):
            raise Conflict(f"Expected an array in profile settings: {name}")
        else:
            result[key] = deepcopy(value)
    return result


def reconcile_settings(actual, expected, path, prefix=""):
    result = deepcopy(actual)
    changed = []
    for key, required in expected.items():
        name = f"{prefix}.{key}" if prefix else key
        present = key in result
        current = result.get(key)
        if isinstance(required, dict):
            if present and not isinstance(current, dict):
                raise Conflict(f"Expected an object at {path}: {name}")
            merged, nested = reconcile_settings(current if present else {}, required, path, name)
            if nested:
                result[key] = merged
                changed.extend(nested)
        elif isinstance(required, list):
            if present and not isinstance(current, list):
                raise Conflict(f"Expected an array at {path}: {name}")
            merged = deepcopy(current) if present else []
            for item in required:
                if not any(same_value(item, entry) for entry in merged):
                    merged.append(deepcopy(item))
            if not present or not same_value(current, merged):
                result[key] = merged
                changed.append(name)
        else:
            if present and isinstance(current, (dict, list)):
                raise Conflict(f"Expected a scalar at {path}: {name}")
            if not present or not same_value(current, required):
                result[key] = deepcopy(required)
                changed.append(name)
    return result, changed


def config_home():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def context_budget_target():
    return config_home() / "ramtoshiya/context-budget.json"


def hermes_learning_skills_dir():
    profile = Path(os.environ.get("HERMES_LEARNING_HOME") or Path.home() / ".hermes/profiles/coder").expanduser()
    skills = profile / "claude-skills-plugin/skills"
    return skills if profile.is_dir() and skills.is_dir() else None


def reconcile_context_budget(root, record, apply):
    target = context_budget_target()
    try:
        expected = settings_json(root / CONTEXT_BUDGET_FILE)
        actual = settings_json(target, {})
        merged, changed = reconcile_settings(actual, expected, target)
        if apply and changed:
            write_json(target, merged)
        status = ("updated" if apply else "drift") if changed else "ok"
        detail = str(target) + (": " + ", ".join(changed) if changed else "")
        record("shared", "context-budget", status, detail)
    except (Conflict, OSError) as error:
        record("shared", "context-budget", "conflict", str(error))


class ClaudeSettings:
    def __init__(self, root, record):
        self.root = root
        self.record = record
        self.home = Path.home()
        self.registry = config_home() / "ramtoshiya/claude-profiles.json"
        self.default = (self.home / ".claude").resolve()

    def profiles(self):
        profiles = {self.default: ("default", {})}
        registry = settings_json(self.registry, {"version": 1, "profiles": {}})
        if (set(registry) != {"version", "profiles"} or type(registry["version"]) is not int
                or registry["version"] != 1 or not isinstance(registry["profiles"], dict)):
            raise Conflict(f"Invalid registry structure in {self.registry}")
        registered = set()
        for name, entry in registry["profiles"].items():
            if (not name.strip() or not isinstance(entry, dict) or "configDir" not in entry
                    or set(entry) - {"configDir", "overrides"} or not isinstance(entry.get("overrides", {}), dict)):
                raise Conflict(f"Invalid profile in {self.registry}")
            directory = entry["configDir"]
            if (not isinstance(directory, str) or not directory
                    or not (directory.startswith("~/") or Path(directory).is_absolute())):
                raise Conflict(f"Profile configDir must be absolute or start with ~/ in {self.registry}")
            path = Path(directory).expanduser().resolve()
            if path in registered:
                raise Conflict(f"Duplicate profile directory in {self.registry}: {path}")
            registered.add(path)
            profiles[path] = (name, entry.get("overrides", {}))
        return profiles

    def unregistered(self, profiles):
        candidates = {path.parent.resolve() / "settings.json" for path in self.home.glob(".claude*/settings.json")}
        active = os.environ.get("CLAUDE_CONFIG_DIR")
        if active:
            candidates.add(Path(active).expanduser().resolve() / "settings.json")
        managed = {path / "settings.json" for path in profiles}
        return sorted(candidates - managed)

    def process(self, apply=False):
        try:
            profiles = self.profiles()
            budget = settings_json(self.root / CONTEXT_BUDGET_FILE)
            common = overlay_settings(settings_json(self.root / "setup/agents/claude-settings.json"), budget)
            plugin_dirs = common.get("env", {}).get("CLAUDE_CODE_PLUGIN_DIRS")
            if plugin_dirs and not Path(plugin_dirs).expanduser().parent.is_dir():
                del common["env"]["CLAUDE_CODE_PLUGIN_DIRS"]
            terminal = settings_json(self.root / "setup/agents/claude-terminal-settings.json")
            unregistered = self.unregistered(profiles)
        except (Conflict, OSError) as error:
            self.record("claude", "settings", "conflict", str(error))
            return
        expected_profiles = {}
        for directory, (label, overrides) in profiles.items():
            try:
                expected = overlay_settings(common, terminal) if directory == self.default else common
                expected_profiles[directory] = overlay_settings(expected, overrides)
            except Conflict as error:
                self.record("claude", f"settings:{label}", "conflict", str(error))
                return
        try:
            source, source_error = preferences_source(self.root), None
        except Conflict as error:
            source, source_error = None, str(error)
        for directory, (label, overrides) in profiles.items():
            path = directory / "settings.json"
            try:
                actual = settings_json(path, {})
                merged, changed = reconcile_settings(actual, expected_profiles[directory], path)
                if apply and changed:
                    write_json(path, merged)
                status = ("updated" if apply else "drift") if changed else "ok"
                detail = str(path)
                if overrides:
                    _, override_keys = reconcile_settings({}, overrides, path)
                    detail += " (local overrides: " + ", ".join(override_keys) + ")"
                if changed:
                    detail += ": " + ", ".join(changed)
                self.record("claude", f"settings:{label}", status, detail)
            except (Conflict, OSError) as error:
                self.record("claude", f"settings:{label}", "conflict", str(error))
            path = directory / "CLAUDE.md"
            try:
                if source_error:
                    raise Conflict(source_error)
                self.record("claude", f"instructions:{label}", reconcile_instructions_file(path, source, apply), str(path))
            except (Conflict, OSError) as error:
                self.record("claude", f"instructions:{label}", "conflict", str(error))
        for path in unregistered:
            self.record("claude", "settings:unregistered", "drift",
                        f"{path}: register its configDir in {self.registry}")


def without_instructions(actual, path):
    begins = actual.count(PREFERENCES_BEGIN)
    ends = actual.count(PREFERENCES_END)
    hints = len(PREFERENCES_HINT.findall(actual))
    if not begins and not ends and not hints:
        return actual
    if not (begins == 1 and ends == 1 and hints == 2 and actual.index(PREFERENCES_BEGIN) < actual.index(PREFERENCES_END)):
        raise Conflict(f"Malformed or duplicate managed instruction markers in {path}")
    after = actual[actual.index(PREFERENCES_END) + len(PREFERENCES_END):]
    return actual[:actual.index(PREFERENCES_BEGIN)] + after.removeprefix(b"\n")


def antigravity_settings(record, apply):
    cli_dir = Path.home() / ".gemini/antigravity-cli"
    if not cli_dir.is_dir():
        return
    path = cli_dir / "settings.json"
    try:
        actual = settings_json(path, {})
        merged, changed = reconcile_settings(actual, ANTIGRAVITY_SETTINGS, path)
        if apply and changed:
            write_json(path, merged)
        status = ("updated" if apply else "drift") if changed else "ok"
        detail = str(path) + (": " + ", ".join(changed) if changed else "")
        record("antigravity", "settings", status, detail)
    except (Conflict, OSError) as error:
        record("antigravity", "settings", "conflict", str(error))


def skill_matches_entry(skill_dir, entry_root, entry):
    exclude = entry.get("exclude")
    if isinstance(exclude, list):
        for pattern in exclude:
            if not isinstance(pattern, str):
                continue
            if "/" in pattern:
                if str(skill_dir).endswith(pattern):
                    return False
            elif skill_dir.name == pattern:
                return False
    include_only = entry.get("include_only")
    if isinstance(include_only, list):
        valid = {
            pattern for pattern in include_only
            if isinstance(pattern, str) and not pattern.startswith("/") and ".." not in Path(pattern).parts
        }
        rel = skill_dir.relative_to(entry_root).as_posix()
        if rel not in valid and skill_dir.name not in valid:
            return False
    return True


def collect_entry_skills(entry):
    if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
        return []
    raw_path = entry["path"]
    if not (raw_path.startswith("~/") or Path(raw_path).is_absolute()):
        return []
    base = Path(raw_path).expanduser()
    if not base.is_dir():
        return []
    if (base / "SKILL.md").is_file():
        return [base] if skill_matches_entry(base, base, entry) else []
    found = []
    for child in sorted(base.iterdir()):
        if child.is_dir() and (child / "SKILL.md").is_file() and skill_matches_entry(child, base, entry):
            found.append(child)
    return found


def collect_antigravity_skills(stored, personal_skills, hermes_skills):
    desired = {}

    def add(path):
        if not (path / "SKILL.md").is_file():
            return
        existing = desired.get(path.name)
        if existing is not None:
            if existing.resolve() == path.resolve():
                return
            raise Conflict(f"Duplicate Antigravity skill name {path.name}: {existing} and {path}")
        desired[path.name] = path

    for record in stored:
        if "plugin" in record:
            skills_dir = Path(record["plugin"]) / "skills"
            if skills_dir.is_dir():
                for child in sorted(skills_dir.iterdir()):
                    if child.is_dir():
                        add(child)
        for raw in record.get("skills", []):
            add(Path(raw))
    entries = personal_skills.get("entries", [])
    if isinstance(entries, list):
        for entry in entries:
            for path in collect_entry_skills(entry):
                add(path)
    if hermes_skills is not None and hermes_skills.is_dir():
        for child in sorted(hermes_skills.iterdir()):
            if child.is_dir():
                add(child)
    return desired


def reconcile_bb_skills(target_dir, desired, apply):
    if target_dir.is_symlink() or (target_dir.exists() and not target_dir.is_dir()):
        raise Conflict(f"Refusing to replace non-directory at {target_dir}")
    existing = {}
    if target_dir.is_dir():
        for item in sorted(target_dir.iterdir()):
            if not item.is_symlink():
                raise Conflict(f"Refusing to replace non-symlink in {target_dir}: {item}")
            existing[item.name] = item
    stale = [existing[name] for name in sorted(existing.keys() - desired.keys())]
    wrong = [name for name, path in sorted(desired.items())
             if name not in existing or existing[name].readlink() != path]
    if not stale and not wrong:
        return "ok", f"{len(desired)} skills in {target_dir}"
    if apply:
        if desired:
            target_dir.mkdir(parents=True, exist_ok=True)
        for link in stale:
            link.unlink()
        for name in wrong:
            replace_with_link(target_dir / name, desired[name])
        return "updated", f"{len(desired)} skills in {target_dir}"
    return "drift", f"{len(wrong)} missing or retargeted, {len(stale)} stale in {target_dir}"


def antigravity_instructions(record, apply):
    home = Path.home() / ".gemini"
    if not home.is_dir():
        return
    path = home / "GEMINI.md"
    try:
        if not path.exists() and not path.is_symlink():
            record("antigravity", "instructions", "ok", f"{path} is absent")
            return
        if path.is_symlink():
            raise Conflict(f"Refusing to change a symlinked configuration file: {path}")
        actual = path.read_bytes()
        remaining = without_instructions(actual, path)
        if remaining == actual:
            status = "ok"
        elif apply:
            if remaining.strip():
                write_bytes(path, remaining)
            else:
                path.unlink()
            status = "updated"
        else:
            status = "drift"
        record("antigravity", "instructions", status, str(path))
    except (Conflict, OSError) as error:
        record("antigravity", "instructions", "conflict", str(error))


def relative_path(value):
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise Conflict(f"Expected a relative path, got {value!r}")
    return path


def replace_with_link(path, target):
    temporary = path.with_name(f".{path.name}.link")
    retired = path.with_name(f".{path.name}.old")
    for leftover in (temporary, retired):
        if leftover.is_symlink():
            leftover.unlink()
        elif leftover.exists():
            shutil.rmtree(leftover)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary.symlink_to(target)
    moved = path.exists() and not path.is_symlink()
    if moved:
        path.rename(retired)
    os.replace(temporary, path)
    if moved:
        shutil.rmtree(retired)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def files(path):
    if not path.is_dir():
        raise Conflict(f"Missing directory: {path}")
    result = {}
    for item in sorted(path.rglob("*")):
        relative = item.relative_to(path)
        if any(part in IGNORED for part in relative.parts) or item.suffix == ".pyc":
            continue
        if item.is_symlink():
            result[str(relative)] = "link:" + str(item.readlink())
        elif item.is_file():
            result[str(relative)] = digest(item.read_bytes())
    return result


def fingerprint(mapping):
    return digest(json.dumps(mapping, sort_keys=True).encode())


def different(actual, expected):
    return sorted(key for key in actual.keys() | expected.keys() if actual.get(key) != expected.get(key))


def git_files(repository, ref, prefix):
    prefix = str(relative_path(prefix)).rstrip("/")
    result = subprocess.run(
        ["git", "-C", str(repository), "archive", ref, prefix],
        capture_output=True, check=False, timeout=60,
    )
    if result.returncode:
        raise Conflict(f"Cannot read {ref[:12]}:{prefix} from {repository}")
    mapping = {}
    with tarfile.open(fileobj=io.BytesIO(result.stdout)) as archive:
        for member in archive:
            if not member.name.startswith(prefix + "/"):
                continue
            name = member.name[len(prefix) + 1:]
            relative_path(name)
            if member.issym():
                mapping[name] = "link:" + member.linkname
            elif member.isfile():
                mapping[name] = digest(archive.extractfile(member).read())
    return mapping


def build_outputs(prefix):
    return [Path(output).relative_to(prefix) for output in hook_binary.OUTPUTS if Path(output).is_relative_to(prefix)]


@dataclass
class Package:
    entry: dict
    root: Path
    repository: Path
    ref: str
    prefix: str
    generated: dict = field(default_factory=dict)

    @property
    def expected(self):
        return {**git_files(self.repository, self.ref, self.prefix), **self.generated}

    def check(self):
        changed = different(files(self.root), self.expected)
        if changed:
            raise Conflict(f"Modified source {self.root}: {', '.join(changed[:5])}")

    def skills(self):
        selected = self.entry.get("skills")
        if selected is not None:
            paths = [self.root / relative_path(value) for value in selected]
        else:
            paths = sorted((self.root / "skills").glob("*/"))
        for path in paths:
            if not (path / "SKILL.md").is_file():
                raise Conflict(f"Missing skill: {path / 'SKILL.md'}")
        if not paths:
            raise Conflict(f"No skills found in {self.root}")
        return paths

    def antigravity(self):
        if not isinstance(self.entry["source"], str):
            return {"skills": [str(path) for path in self.skills()]}
        if (self.root / ".antigravity-plugin/plugin.json").is_file():
            return {"plugin": str(self.root)}
        return None


class Sources:
    def __init__(self, root, state_dir):
        self.root = root
        self.directory = state_dir / "sources"
        self.history = {}

    def approved_refs(self, entry):
        name = entry["name"]
        if name in self.history:
            return self.history[name]
        source = entry["source"]
        if isinstance(source, str):
            refs = run("git", "-C", str(self.root), "log", "--format=%H", "--", source).splitlines()
            refs.insert(0, run("git", "-C", str(self.root), "rev-parse", "HEAD").strip())
        else:
            refs = [source["sha"]]
            revisions = run("git", "-C", str(self.root), "log", "--format=%H", "--", ".claude-plugin/marketplace.json").splitlines()
            for revision in revisions:
                manifest = json.loads(run("git", "-C", str(self.root), "show", revision + ":.claude-plugin/marketplace.json"))
                for old_entry in manifest["plugins"]:
                    old = old_entry["source"]
                    if old_entry["name"] == name and isinstance(old, dict) and old["url"] == source["url"] and old["path"] == source["path"]:
                        refs.append(old["sha"])
        self.history[name] = list(dict.fromkeys(refs))
        return self.history[name]

    def referenced(self, entry, checkout, ref):
        if ref not in self.approved_refs(entry):
            raise Conflict(f"Source revision {ref} was not approved in the marketplace")
        if run("git", "-C", str(checkout), "rev-parse", "HEAD").strip() != ref:
            raise Conflict(f"Checkout at {checkout} is not pinned to {ref}")
        prefix = str(relative_path(entry["source"]["path"]))
        package = Package(entry, checkout / prefix, checkout, ref, prefix)
        package.check()
        return package

    def package(self, entry, fetch=False, ref=None):
        source = entry["source"]
        if isinstance(source, str):
            prefix = str(relative_path(source))
            directory = self.root / prefix
            if ref:
                return Package(entry, directory, self.root, ref, prefix)
            revision = run("git", "-C", str(self.root), "rev-parse", "HEAD").strip()
            generated = {str(name): digest((directory / name).read_bytes())
                         for name in build_outputs(prefix) if (directory / name).is_file()}
            return Package(entry, directory, self.root, revision, prefix, generated)
        revision = ref or source["sha"]
        repo = source["url"]
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise Conflict("Sources must use a GitHub owner/repository and a full commit SHA")
        prefix = str(relative_path(source["path"]))
        suffix = Path(repo) / revision
        target = self.directory / suffix
        if (target / ".git").exists():
            actual = run("git", "-C", str(target), "rev-parse", "HEAD").strip()
            if actual != revision:
                raise Conflict(f"Checkout at {target} is not pinned to {revision}")
            return Package(entry, target / prefix, target, revision, prefix)
        if not fetch:
            raise Conflict(f"Source {repo}@{revision[:12]} not cached, run agents:sync")
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            raise Conflict(f"Unrecognized source directory: {target}")
        with tempfile.TemporaryDirectory(dir=target.parent) as directory:
            staging = Path(directory) / "checkout"
            run("git", "init", "-q", str(staging))
            run("git", "-C", str(staging), "remote", "add", "origin", f"https://github.com/{repo}.git")
            run("git", "-C", str(staging), "fetch", "--depth=1", "origin", revision)
            run("git", "-C", str(staging), "-c", "core.hooksPath=/dev/null", "checkout", "--detach", revision)
            staging.rename(target)
        return Package(entry, target / prefix, target, revision, prefix)


class Sync:
    def __init__(self, root=ROOT, settings_only=False):
        root = root.resolve()
        self.root = root
        home = Path.home()
        self.claude_home = Path(os.environ.get("CLAUDE_CONFIG_DIR", home / ".claude"))
        self.state_dir = Path(os.environ.get("XDG_STATE_HOME", home / ".local/state")) / "ramtoshiya-agents"
        self.state_path = self.state_dir / "state.json"
        self.settings_only = settings_only
        if not settings_only:
            self.state = read_json(self.state_path, {"version": 1, "packages": {}})
            if self.state.get("version") != 1:
                raise Conflict("Unsupported ownership state version")
            self.marketplace = read_json(root / ".claude-plugin/marketplace.json")
            self.sources = Sources(root, self.state_dir)
        self.results = []

    def record(self, host, name, status, detail):
        self.results.append({"host": host, "component": name, "status": status, "detail": detail})

    def save(self):
        if read_json(self.state_path) != self.state:
            write_json(self.state_path, self.state)

    def owned(self, name):
        return self.state["packages"].get(CLAUDE_PREFIX + name)

    def remember(self, name, path, package, **extra):
        self.state["packages"][CLAUDE_PREFIX + name] = {
            "path": str(path), "fingerprint": fingerprint(files(path)), "pin": package.ref,
            **extra,
        }
        self.save()

    def check_owned(self, name, path):
        previous = self.owned(name)
        if previous and (previous["path"] != str(path) or previous["fingerprint"] != fingerprint(files(path))):
            raise Conflict(f"Locally changed managed installation: {path}")
        return previous

    def adopt_native(self, entry, path, package, installed_ref, fetch):
        expected = package.expected
        if files(path) == expected:
            return
        previous = self.check_owned(entry["name"], path)
        if previous:
            return
        refs = [package.ref]
        refs.extend(self.sources.approved_refs(entry))
        if installed_ref in refs:
            refs.remove(installed_ref)
            refs.insert(0, installed_ref)
        for ref in dict.fromkeys(refs):
            if not ref:
                continue
            try:
                old = self.sources.package(entry, fetch=fetch, ref=ref)
                expected = old.expected
            except Conflict:
                continue
            if files(path) == expected:
                return
        raise Conflict(f"Unrecognized or modified installation: {path}. Preserve local edits before syncing")

    def marketplace_setup(self, apply):
        marketplaces = json.loads(run("claude", "plugin", "marketplace", "list", "--json"))
        existing = next((row for row in marketplaces if row["name"] == self.marketplace["name"]), None)
        location = existing.get("path") or existing.get("installLocation") if existing else None
        if existing and Path(location).resolve() != self.root:
            raise Conflict(f"Marketplace {self.marketplace['name']} is not this checkout: {location}")
        if not existing:
            if not apply:
                raise Conflict("Local marketplace is missing, run agents:sync")
            run("claude", "plugin", "marketplace", "add", str(self.root))
        self.inventory = json.loads(run("claude", "plugin", "list", "--json"))

    def row(self, entry):
        selector = entry["name"] + "@" + self.marketplace["name"]
        return next((row for row in self.inventory if row["id"] == selector and row["scope"] == "user"), None)

    def stale_snapshot(self, entry):
        row = self.row(entry)
        if not row or not row.get("readFromFolder") or not row.get("installPath"):
            return None
        folder, cache = Path(row["readFromFolder"]), Path(row["installPath"])
        if cache == folder or (cache.is_symlink() and cache.resolve() == folder.resolve()):
            return None
        if not cache.is_relative_to(self.claude_home / "plugins/cache"):
            raise Conflict(f"Cache copy of {entry['name']} is outside the Claude cache: {cache}")
        return cache, folder

    def installed(self, entry):
        row = self.row(entry)
        if not row:
            return None, False, None
        selector = entry["name"] + "@" + self.marketplace["name"]
        path = Path(row.get("readFromFolder") or row["installPath"])
        data = read_json(self.claude_home / "plugins/installed_plugins.json", {}).get("plugins", {})
        metadata = next((x for x in data.get(selector, []) if x.get("scope") == "user"), {})
        return path, row["enabled"], metadata.get("gitCommitSha")

    def native(self, entry, package, apply):
        name = entry["name"]
        selector = name + "@" + self.marketplace["name"]
        path, enabled, ref = self.installed(entry)
        expected = package.expected
        matches = path is not None and path.is_dir() and files(path) == expected
        if path and path.exists() and path.resolve() != package.root.resolve():
            self.adopt_native(entry, path, package, ref, apply)
        if not apply:
            if not (matches and enabled):
                return "drift", "missing, disabled, or outdated plugin"
            if self.stale_snapshot(entry):
                return "drift", "cache copy of a plugin read from its folder, run agents:sync"
            return "ok", package.ref[:12]
        changed = not matches or not enabled
        if not matches:
            run("claude", "plugin", "update" if path else "install", selector, "--scope", "user")
            self.marketplace_setup(False)
            path, enabled, _ = self.installed(entry)
        if not enabled:
            run("claude", "plugin", "enable", selector, "--scope", "user")
        if changed:
            self.marketplace_setup(False)
            path, enabled, _ = self.installed(entry)
        if not path or not path.is_dir() or files(path) != expected or not enabled:
            raise Conflict(f"Native installer did not reconcile {selector}. Close active sessions and retry, do not edit caches")
        self.remember(name, path, package)
        snapshot = self.stale_snapshot(entry)
        if snapshot:
            replace_with_link(*snapshot)
            return "updated", "cache copy replaced by a link to " + str(snapshot[1])
        return "updated" if changed else "ok", "restart the agent" if changed else package.ref[:12]

    def managed_names(self, prefix=CLAUDE_PREFIX):
        return [key.removeprefix(prefix) for key in self.state["packages"] if key.startswith(prefix)]

    def retire(self, names, apply, selected=None):
        for name in self.managed_names():
            if name in names or (selected is not None and name not in selected):
                continue
            installed = Path(self.owned(name)["path"])
            try:
                if installed.is_dir():
                    self.check_owned(name, installed)
                if not apply:
                    self.record("claude", name, "drift", "no longer declared in the marketplace")
                    continue
                run("claude", "plugin", "uninstall", name + "@" + self.marketplace["name"], "--scope", "user", "--keep-data")
                del self.state["packages"][CLAUDE_PREFIX + name]
                self.save()
                self.record("claude", name, "updated", "retired managed registration, source checkouts retained")
            except ERRORS as error:
                self.record("claude", name, "conflict", str(error))

    def build_hooks(self, apply):
        try:
            if apply:
                return ("updated", "rebuilt from its Go source") if hook_binary.build(self.root) else ("ok", "matches its Go source")
            return {
                "ok": ("ok", "matches its Go source"),
                "drift": ("drift", "differs from its Go source, run agents:sync"),
                "absent": ("drift", "missing, run agents:sync"),
            }[hook_binary.status(self.root)]
        except (hook_binary.BuildError, OSError, subprocess.SubprocessError) as error:
            return "conflict", str(error)

    def process(self, apply=False, selected=None):
        if selected is not None:
            selected = set(selected)
            known = {entry["name"] for entry in self.marketplace["plugins"]}
            known.update(self.managed_names(), self.managed_names(ANTIGRAVITY_PREFIX))
            if selected - known:
                raise Conflict(f"Unknown plugins: {', '.join(sorted(selected - known))}")
        chosen = [entry for entry in self.marketplace["plugins"] if selected is None or entry["name"] in selected]
        if (self.root / hook_binary.SOURCE).is_dir() and any(
                isinstance(entry["source"], str) and build_outputs(relative_path(entry["source"])) for entry in chosen):
            status, detail = self.build_hooks(apply)
            self.record("build", "ramtoshiya-hooks", status, detail)
            if apply and status == "conflict":
                return self.results
        packages = {}
        for entry in chosen:
            name = entry["name"]
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
                raise Conflict(f"Invalid plugin name: {name}")
            try:
                package = self.sources.package(entry, fetch=apply)
                package.check()
                packages[name] = package
            except ERRORS as error:
                self.record("source", name, "conflict", str(error))
        names = {entry["name"] for entry in chosen}
        self.claude(packages, apply, names, selected)
        self.antigravity(packages, apply, names, selected)
        self.hermes(packages, apply)
        return self.results

    def claude(self, packages, apply, names, selected):
        if not shutil.which("claude"):
            self.record("claude", "host", "absent", "executable not on PATH")
            return
        try:
            self.marketplace_setup(apply)
        except ERRORS as error:
            self.record("claude", "marketplace", "conflict", str(error))
            return
        for name, package in packages.items():
            try:
                self.record("claude", name, *self.native(package.entry, package, apply))
            except ERRORS as error:
                self.record("claude", name, "conflict", str(error))
        self.retire(names, apply, selected)

    def antigravity(self, packages, apply, names, selected):
        home = Path.home() / ".gemini"
        if not home.is_dir():
            self.record("antigravity", "host", "absent", f"{home} is not a directory")
            return
        records = self.state["packages"]
        targets = {name: (None, "no longer declared in the marketplace")
                   for name in self.managed_names(ANTIGRAVITY_PREFIX)
                   if name not in names and (selected is None or name in selected)}
        for name, package in packages.items():
            try:
                target = package.antigravity()
            except ERRORS as error:
                self.record("antigravity", name, "conflict", str(error))
                continue
            if target is None:
                detail = "Claude Code only, no .antigravity-plugin/plugin.json"
            elif "plugin" in target:
                detail = target["plugin"]
            else:
                detail = f"{len(target['skills'])} skills at {package.ref[:12]}"
            targets[name] = target, detail
        for name, (target, detail) in targets.items():
            key = ANTIGRAVITY_PREFIX + name
            status = "ok" if target else "skipped"
            try:
                if records.get(key) != target:
                    status = "drift"
                    if apply:
                        if target:
                            records[key] = target
                        else:
                            del records[key]
                        self.save()
                        status = "updated"
                self.record("antigravity", name, status, detail)
            except ERRORS as error:
                self.record("antigravity", name, "conflict", str(error))
        stored = [records[ANTIGRAVITY_PREFIX + name] for name in self.managed_names(ANTIGRAVITY_PREFIX)]
        hermes_skills = hermes_learning_skills_dir()
        skill_entries = [path for record in stored for path in record.get("skills", [])]
        if hermes_skills is not None:
            skill_entries.append(str(hermes_skills))
        manifests = {
            "plugins": [record["plugin"] for record in stored if "plugin" in record],
            "skills": skill_entries,
        }
        for kind, paths in manifests.items():
            generated = self.state_dir / "antigravity" / f"{kind}.json"
            personal = home / "config" / f"{kind}.json"
            try:
                content = {"entries": [{"path": path} for path in sorted(dict.fromkeys(paths))]}
                outdated = read_json(generated) != content
                if outdated and apply:
                    write_json(generated, content)
                merged, missing = reconcile_settings(
                    settings_json(personal, {}), {"inherits": [{"path": str(generated)}]}, personal)
                if missing and apply:
                    write_json(personal, merged)
                status = ("updated" if apply else "drift") if outdated or missing else "ok"
                self.record("antigravity", f"manifest:{kind}", status, f"{personal} inherits {generated}")
            except ERRORS as error:
                self.record("antigravity", f"manifest:{kind}", "conflict", str(error))
        bb_skills_dir = self.state_dir / "antigravity" / "bb-skills"
        try:
            personal_skills = settings_json(home / "config/skills.json", {})
            desired = collect_antigravity_skills(stored, personal_skills, hermes_skills)
            status, detail = reconcile_bb_skills(bb_skills_dir, desired, apply)
            self.record("antigravity", "bb-skills", status, detail)
        except ERRORS as error:
            self.record("antigravity", "bb-skills", "conflict", str(error))

    def hermes(self, packages, apply):
        profiles = Path.home() / ".hermes/profiles"
        if not profiles.is_dir():
            return
        try:
            declared = {}
            for name, package in packages.items():
                if package.entry.get("skills") is None and not (package.root / "skills").is_dir():
                    continue
                for path in package.skills():
                    if path.name in declared:
                        raise Conflict(f"Skill {path.name} is provided by {declared[path.name][0]} and {name}")
                    declared[path.name] = name, path
        except ERRORS as error:
            self.record("hermes", "skills", "conflict", str(error))
            return
        for profile in sorted(profiles.iterdir()):
            copies = [profile / "skills" / name for name in sorted(declared)
                      if (profile / "skills" / name).exists() or (profile / "skills" / name).is_symlink()]
            if not copies:
                continue
            try:
                stale = [copy for copy in copies
                         if not (copy.is_symlink() and copy.resolve() == declared[copy.name][1].resolve())]
                if stale and apply:
                    for copy in stale:
                        replace_with_link(copy, declared[copy.name][1])
                status = ("updated" if apply else "drift") if stale else "ok"
                self.record("hermes", f"profile:{profile.name}", status,
                            f"{len(copies) - len(stale)} of {len(copies)} skills link to their source")
            except ERRORS as error:
                self.record("hermes", f"profile:{profile.name}", "conflict", str(error))

    @contextmanager
    def lock(self):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        with (self.state_dir / "sync.lock").open("w") as stream:
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise Conflict("Another agent sync is running") from error
            if not self.settings_only:
                self.state = read_json(self.state_path, {"version": 1, "packages": {}})
            yield


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["status", "sync"])
    parser.add_argument("--plugin", action="append", help="check or sync only this plugin (repeatable)")
    parser.add_argument("--settings-only", action="store_true",
                        help="check or sync Claude settings and agent instructions only")
    parser.add_argument("--json", action="store_true", help="print machine-readable results")
    args = parser.parse_args()
    if args.settings_only and args.plugin:
        parser.error("--settings-only cannot be combined with --plugin")
    try:
        sync = Sync(settings_only=args.settings_only)

        def process(apply=False):
            if not args.settings_only:
                sync.process(apply=apply, selected=args.plugin)
            if args.plugin is None:
                ClaudeSettings(sync.root, sync.record).process(apply=apply)
                reconcile_context_budget(sync.root, sync.record, apply=apply)
                antigravity_settings(sync.record, apply)
                antigravity_instructions(sync.record, apply)
            return sync.results

        if args.command == "sync":
            with sync.lock():
                results = process(apply=True)
            warning = level.install_source_warning(sync.root)
            if warning:
                print(f"agents:sync: {warning}", file=sys.stderr)
        else:
            results = process()
        if args.json:
            print(json.dumps(results, indent=2))
        else:
            for row in results:
                print(f"{row['host']:11} {row['component']:25} {row['status']:10} {row['detail']}")
        return int(any(row["status"] in {"drift", "conflict"} for row in results))
    except ERRORS as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

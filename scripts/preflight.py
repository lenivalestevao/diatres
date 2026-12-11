#!/usr/bin/env python3
"""diatres preflight: verifiable facts about whether a project is ready to ship.

Standard library only, Python 3.8+. It never executes project code and never
touches the network. `check` and `changelog` only read; `bump` only writes
when you pass --apply.

Subcommands:
  check      release-readiness score (0-100) with evidence
  changelog  changelog section built from the commits since the last tag
  bump       next version (from commits or --part) and, with --apply, writes it
"""

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import date

VERSION = "0.1.0"

IGNORED_DIRS = {
    ".git", "node_modules", "vendor", "build", "dist", "out", "target", "bin",
    "obj", ".dart_tool", ".venv", "venv", "env", "__pycache__", ".next",
    ".nuxt", "coverage", ".gradle", ".idea", ".vscode", "Pods",
}

SEMVER = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-+][0-9A-Za-z.\-+]*)?$")
CONVENTIONAL = re.compile(r"^(\w+)(?:\(([^)]*)\))?(!)?:\s*(.+)$")

SECTIONS = [
    ("breaking", "Breaking changes"),
    ("feat", "Added"),
    ("fix", "Fixed"),
    ("perf", "Performance"),
    ("refactor", "Changed"),
    ("docs", "Documentation"),
    ("other", "Other"),
]
SKIPPED_TYPES = {"chore", "ci", "build", "style", "test", "revert"}

LOCKFILES = [
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb",
    "composer.lock", "poetry.lock", "Pipfile.lock", "uv.lock", "pubspec.lock",
    "Cargo.lock", "go.sum", "packages.lock.json",
]
ENV_FILES = {".env", ".env.local", ".env.production", ".env.prod"}


# ---------------------------------------------------------------- helpers

def run_git(root, *args):
    """Run git read-only. Returns (ok, stdout)."""
    try:
        proc = subprocess.run(
            ["git", "-C", root] + list(args),
            capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return False, ""
    return proc.returncode == 0, proc.stdout.strip()


def read_text(path, limit=1_000_000):
    try:
        if os.path.getsize(path) > limit:
            return ""
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def walk(root):
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]
        for name in files:
            yield os.path.join(base, name)


def rel(root, path):
    return os.path.relpath(path, root).replace(os.sep, "/")


def parse_version(text):
    match = SEMVER.match(text.strip())
    if not match:
        return None
    return tuple(int(part) for part in match.groups())


def fmt_version(parts):
    return "%d.%d.%d" % parts


# ------------------------------------------------------------ stack facts

def detect_stack(root):
    stacks = []
    commands = {"test": None, "build": None}

    pkg_path = os.path.join(root, "package.json")
    if os.path.isfile(pkg_path):
        stacks.append("Node.js")
        try:
            pkg = json.loads(read_text(pkg_path) or "{}")
        except ValueError:
            pkg = {}
        scripts = pkg.get("scripts", {}) if isinstance(pkg, dict) else {}
        test = scripts.get("test", "")
        if test and "no test specified" not in test:
            commands["test"] = "npm test"
        if scripts.get("build"):
            commands["build"] = "npm run build"
    if os.path.isfile(os.path.join(root, "composer.json")):
        stacks.append("PHP")
        commands["test"] = commands["test"] or (
            "vendor/bin/phpunit" if os.path.isdir(os.path.join(root, "tests")) else None)
    if any(os.path.isfile(os.path.join(root, f))
           for f in ("pyproject.toml", "requirements.txt", "setup.py", "setup.cfg")):
        stacks.append("Python")
        has_tests = os.path.isdir(os.path.join(root, "tests")) or os.path.isdir(os.path.join(root, "test"))
        if has_tests and not commands["test"]:
            commands["test"] = "python -m unittest discover" if not _uses_pytest(root) else "pytest"
    if os.path.isfile(os.path.join(root, "pubspec.yaml")):
        stacks.append("Dart/Flutter")
        if os.path.isdir(os.path.join(root, "test")):
            commands["test"] = commands["test"] or "flutter test"
        commands["build"] = commands["build"] or "flutter build"
    if os.path.isfile(os.path.join(root, "go.mod")):
        stacks.append("Go")
        commands["test"] = commands["test"] or "go test ./..."
        commands["build"] = commands["build"] or "go build ./..."
    if os.path.isfile(os.path.join(root, "Cargo.toml")):
        stacks.append("Rust")
        commands["test"] = commands["test"] or "cargo test"
        commands["build"] = commands["build"] or "cargo build --release"
    top = os.listdir(root) if os.path.isdir(root) else []
    if any(name.endswith((".sln", ".csproj")) for name in top):
        stacks.append(".NET")
        commands["test"] = commands["test"] or "dotnet test"
        commands["build"] = commands["build"] or "dotnet build -c Release"
    if any(name in top for name in ("pom.xml", "build.gradle", "build.gradle.kts")):
        stacks.append("Java/Kotlin")
    if not stacks:
        # No manifest: fall back to the file extensions that really exist.
        by_ext = {".py": "Python", ".js": "JavaScript", ".ts": "TypeScript", ".php": "PHP",
                  ".go": "Go", ".rs": "Rust", ".dart": "Dart/Flutter", ".cs": ".NET", ".java": "Java/Kotlin"}
        for path in walk(root):
            language = by_ext.get(os.path.splitext(path)[1].lower())
            if language and language not in stacks:
                stacks.append(language)
        if "Python" in stacks and os.path.isdir(os.path.join(root, "tests")):
            commands["test"] = "python -m unittest discover"
    return stacks, commands


def _uses_pytest(root):
    blob = read_text(os.path.join(root, "pyproject.toml")) + read_text(os.path.join(root, "requirements.txt"))
    return "pytest" in blob


def has_tests(root):
    for path in walk(root):
        name = os.path.basename(path).lower()
        parts = rel(root, path).lower().split("/")
        if name.startswith("test_") or name.endswith(("_test.py", ".test.js", ".test.ts", ".spec.js",
                                                       ".spec.ts", ".test.tsx", ".spec.tsx",
                                                       "_test.go", "_test.dart", "test.php", "tests.cs")):
            return True
        if parts[0] in ("tests", "test", "__tests__", "spec") and len(parts) > 1:
            return True
    return False


def detect_ci(root):
    found = []
    workflows = os.path.join(root, ".github", "workflows")
    if os.path.isdir(workflows):
        found += [".github/workflows/" + n for n in sorted(os.listdir(workflows))
                  if n.endswith((".yml", ".yaml"))]
    for name in (".gitlab-ci.yml", "azure-pipelines.yml", "Jenkinsfile", ".travis.yml",
                 "bitbucket-pipelines.yml", ".circleci/config.yml"):
        if os.path.isfile(os.path.join(root, name)):
            found.append(name)
    return found


def detect_deploy_files(root):
    names = ["Dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yaml",
             "vercel.json", "netlify.toml", "fly.toml", "Procfile", "app.yaml",
             "render.yaml", "DEPLOY.md", "serverless.yml"]
    return [n for n in names if os.path.isfile(os.path.join(root, n))]


# --------------------------------------------------------------- versions

def find_versions(root):
    """Return a list of (file, version-string) for manifests at the top level."""
    found = []

    text = read_text(os.path.join(root, "package.json"))
    if text:
        try:
            value = json.loads(text).get("version")
            if isinstance(value, str):
                found.append(("package.json", value))
        except (ValueError, AttributeError):
            pass

    for name in ("pyproject.toml", "Cargo.toml"):
        text = read_text(os.path.join(root, name))
        match = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
        if match:
            found.append((name, match.group(1)))

    text = read_text(os.path.join(root, "pubspec.yaml"))
    match = re.search(r"(?m)^version:\s*([^\s#]+)", text)
    if match:
        found.append(("pubspec.yaml", match.group(1)))

    text = read_text(os.path.join(root, "composer.json"))
    if text:
        try:
            value = json.loads(text).get("version")
            if isinstance(value, str):
                found.append(("composer.json", value))
        except (ValueError, AttributeError):
            pass

    plugin = read_text(os.path.join(root, ".claude-plugin", "plugin.json"))
    if plugin:
        try:
            value = json.loads(plugin).get("version")
            if isinstance(value, str):
                found.append((".claude-plugin/plugin.json", value))
        except (ValueError, AttributeError):
            pass

    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        if name.endswith(".csproj"):
            match = re.search(r"<Version>([^<]+)</Version>", read_text(os.path.join(root, name)))
            if match:
                found.append((name, match.group(1)))
    return found


# -------------------------------------------------------------------- git

def git_facts(root):
    facts = {"is_repo": False}
    ok, out = run_git(root, "rev-parse", "--is-inside-work-tree")
    if not ok or out != "true":
        return facts
    facts["is_repo"] = True
    _, branch = run_git(root, "rev-parse", "--abbrev-ref", "HEAD")
    facts["branch"] = branch
    _, status = run_git(root, "status", "--porcelain")
    facts["dirty_files"] = [line[3:] for line in status.splitlines() if line.strip()]
    ok, tag = run_git(root, "describe", "--tags", "--abbrev=0")
    facts["last_tag"] = tag if ok and tag else None
    rng = (facts["last_tag"] + "..HEAD") if facts["last_tag"] else "HEAD"
    ok, log = run_git(root, "log", rng, "--no-merges", "--pretty=format:%h%x1f%s%x1f%b%x1e")
    commits = []
    if ok and log:
        for entry in log.split("\x1e"):
            entry = entry.strip("\n")
            if not entry.strip():
                continue
            parts = entry.split("\x1f")
            if len(parts) < 2:
                continue
            commits.append({
                "hash": parts[0].strip(),
                "subject": parts[1].strip(),
                "body": parts[2] if len(parts) > 2 else "",
            })
    facts["commits"] = commits
    ok, remotes = run_git(root, "remote")
    facts["has_remote"] = bool(ok and remotes)
    _, tracked = run_git(root, "ls-files")
    facts["tracked"] = tracked.splitlines()
    return facts


def classify(commit):
    """Return (kind, scope, description, breaking)."""
    match = CONVENTIONAL.match(commit["subject"])
    breaking = "BREAKING CHANGE" in commit.get("body", "") or "BREAKING-CHANGE" in commit.get("body", "")
    if not match:
        return "other", None, commit["subject"], breaking
    kind, scope, bang, description = match.groups()
    kind = kind.lower()
    if bang:
        breaking = True
    return kind, scope, description, breaking


def suggest_bump(commits):
    """Return ('major'|'minor'|'patch'|None, reason)."""
    if not commits:
        return None, "no commits since the last tag"
    kinds = [classify(c) for c in commits]
    if any(k[3] for k in kinds):
        return "major", "a commit is marked as a breaking change"
    if any(k[0] == "feat" for k in kinds):
        return "minor", "there are feat commits"
    if all(k[0] in SKIPPED_TYPES for k in kinds):
        return "patch", "only maintenance commits (chore, ci, test...); release only if needed"
    return "patch", "fixes and other changes only"


def next_version(current, part):
    major, minor, patch = current
    if part == "major":
        # In 0.y.z the API is not stable yet: a breaking change moves the minor.
        if major == 0:
            return (0, minor + 1, 0)
        return (major + 1, 0, 0)
    if part == "minor":
        return (major, minor + 1, 0)
    return (major, minor, patch + 1)


# ------------------------------------------------------------------ check

def build_checks(root):
    stacks, commands = detect_stack(root)
    git = git_facts(root)
    ci = detect_ci(root)
    versions = find_versions(root)
    tests = has_tests(root)
    deploy_files = detect_deploy_files(root)
    top = set(os.listdir(root)) if os.path.isdir(root) else set()

    checks = []

    def add(key, label, weight, passed, evidence, applies=True):
        checks.append({"key": key, "label": label, "weight": weight, "passed": bool(passed),
                       "evidence": evidence, "applies": applies})

    # Git state
    if git["is_repo"]:
        dirty = git["dirty_files"]
        add("clean_tree", "Working tree is clean", 15, not dirty,
            "no uncommitted changes" if not dirty else "%d uncommitted file(s), e.g. %s" % (
                len(dirty), ", ".join(dirty[:3])))
        on_main = git["branch"] in ("main", "master")
        add("on_main", "On the main branch", 5, on_main, "branch: %s" % git["branch"])
    else:
        add("clean_tree", "Working tree is clean", 15, False, "not a git repository")
        add("on_main", "On the main branch", 5, False, "not a git repository")

    # Tracked env files
    tracked = git.get("tracked", [])
    leaked = [f for f in tracked if os.path.basename(f) in ENV_FILES]
    if not git["is_repo"]:
        leaked = [f for f in top if f in ENV_FILES]
    add("no_env_tracked", "No .env file in version control", 15, not leaked,
        "none tracked" if not leaked else "tracked: " + ", ".join(leaked[:3]))

    # Code-dependent checks
    has_code = bool(stacks)
    add("tests", "Automated tests exist", 15, tests,
        "test files found" if tests else "no test files found", applies=has_code)
    add("ci", "CI pipeline exists", 15, bool(ci),
        ", ".join(ci[:3]) if ci else "no CI configuration found", applies=has_code)

    # Version + changelog
    parsed = [(f, v, parse_version(v)) for f, v in versions]
    valid = [p for p in parsed if p[2]]
    distinct = {p[2] for p in valid}
    if not versions:
        add("version", "One consistent, valid version", 10, False, "no version found in manifests")
    elif len(valid) != len(parsed):
        bad = [p[0] for p in parsed if not p[2]]
        add("version", "One consistent, valid version", 10, False, "not semver in " + ", ".join(bad))
    elif len(distinct) > 1:
        add("version", "One consistent, valid version", 10, False,
            "versions differ: " + ", ".join("%s=%s" % (f, v) for f, v, _ in parsed))
    else:
        add("version", "One consistent, valid version", 10, True,
            "%s in %s" % (parsed[0][1], ", ".join(p[0] for p in parsed)))

    changelog = [n for n in top if n.lower().startswith("changelog")]
    add("changelog", "CHANGELOG exists", 10, bool(changelog),
        changelog[0] if changelog else "no CHANGELOG file")

    add("lockfile", "Dependency lockfile committed", 5,
        any(n in top for n in LOCKFILES), "found" if any(n in top for n in LOCKFILES) else "no lockfile",
        applies=has_code and any(s in stacks for s in ("Node.js", "PHP", "Python", "Dart/Flutter", "Rust", "Go", ".NET")))
    add("license", "LICENSE exists", 5, any(n.upper().startswith("LICENSE") or n.upper().startswith("LICENCE") for n in top),
        "found" if any(n.upper().startswith(("LICENSE", "LICENCE")) for n in top) else "no LICENSE file")
    add("readme", "README exists", 5, any(n.lower().startswith("readme") for n in top),
        "found" if any(n.lower().startswith("readme") for n in top) else "no README")

    return {
        "stacks": stacks, "commands": commands, "git": {
            k: v for k, v in git.items() if k not in ("tracked", "commits")},
        "commits_since_tag": len(git.get("commits", [])),
        "ci": ci, "deploy_files": deploy_files, "versions": versions, "checks": checks,
    }


def score(checks):
    applicable = [c for c in checks if c["applies"]]
    total = sum(c["weight"] for c in applicable)
    earned = sum(c["weight"] for c in applicable if c["passed"])
    value = round(100 * earned / total) if total else 0
    capped = False
    for c in applicable:
        if c["key"] == "no_env_tracked" and not c["passed"]:
            if value > 59:
                value, capped = 59, True
    return value, capped


def grade(value):
    for limit, letter in ((90, "A"), (75, "B"), (60, "C"), (40, "D")):
        if value >= limit:
            return letter
    return "F"


def cmd_check(args):
    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print("error: folder not found: %s" % args.root, file=sys.stderr)
        return 2
    report = build_checks(root)
    value, capped = score(report["checks"])
    report.update({"tool": "diatres", "version": VERSION, "root": root,
                   "score": value, "grade": grade(value), "capped": capped})
    if args.format == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(render_check_md(report))
    if args.fail_under is not None and value < args.fail_under:
        return 1
    return 0


def render_check_md(report):
    lines = ["# Release readiness: %d/100 (%s)" % (report["score"], report["grade"]), ""]
    if report["capped"]:
        lines += ["> Score capped at 59: an environment file is tracked by git.", ""]
    lines.append("Stack: %s" % (", ".join(report["stacks"]) or "none detected"))
    git = report["git"]
    if git.get("is_repo"):
        lines.append("Branch: %s · last tag: %s · commits since tag: %d" % (
            git.get("branch"), git.get("last_tag") or "none", report["commits_since_tag"]))
    lines.append("")
    lines += ["| Check | Result | Evidence |", "|---|---|---|"]
    for c in report["checks"]:
        if not c["applies"]:
            result = "n/a"
        else:
            result = "pass" if c["passed"] else "FAIL"
        lines.append("| %s (%d) | %s | %s |" % (c["label"], c["weight"], result, c["evidence"]))
    return "\n".join(lines)


# -------------------------------------------------------------- changelog

def build_changelog(commits, version, today=None):
    groups = {key: [] for key, _ in SECTIONS}
    for commit in commits:
        kind, scope, description, breaking = classify(commit)
        if breaking:
            groups["breaking"].append(_entry(scope, description, commit))
            continue
        if kind in SKIPPED_TYPES:
            continue
        key = kind if kind in groups else "other"
        groups[key].append(_entry(scope, description, commit))
    lines = ["## %s - %s" % (version, today or date.today().isoformat())]
    empty = True
    for key, title in SECTIONS:
        if groups[key]:
            empty = False
            lines += ["", "### " + title] + ["- " + item for item in groups[key]]
    if empty:
        lines += ["", "- No user-facing changes."]
    return "\n".join(lines)


def _entry(scope, description, commit):
    prefix = "**%s:** " % scope if scope else ""
    return "%s%s (%s)" % (prefix, description, commit["hash"])


def cmd_changelog(args):
    root = os.path.abspath(args.root)
    git = git_facts(root)
    if not git["is_repo"]:
        print("error: not a git repository", file=sys.stderr)
        return 2
    commits = git["commits"]
    version = args.version
    if not version:
        current = _current_version(root, git)
        bump, _ = suggest_bump(commits)
        version = fmt_version(next_version(current, bump or "patch"))
    print(build_changelog(commits, version, args.date))
    return 0


def _current_version(root, git):
    for _, value in find_versions(root):
        parsed = parse_version(value)
        if parsed:
            return parsed
    if git.get("last_tag"):
        parsed = parse_version(git["last_tag"])
        if parsed:
            return parsed
    return (0, 0, 0)


# ------------------------------------------------------------------- bump

def apply_version(root, new_version):
    """Write new_version into top-level manifests. Returns the files changed."""
    changed = []
    for name, _ in find_versions(root):
        path = os.path.join(root, name)
        text = read_text(path)
        if not text:
            continue
        if name.endswith(".json"):
            new_text, count = re.subn(r'("version"\s*:\s*")[^"]+(")', r"\g<1>%s\g<2>" % new_version, text, count=1)
        elif name in ("pyproject.toml", "Cargo.toml"):
            new_text, count = re.subn(r'(?m)^(version\s*=\s*")[^"]+(")', r"\g<1>%s\g<2>" % new_version, text, count=1)
        elif name == "pubspec.yaml":
            new_text, count = re.subn(r"(?m)^(version:\s*)[^\s#]+", r"\g<1>%s" % new_version, text, count=1)
        elif name.endswith(".csproj"):
            new_text, count = re.subn(r"(<Version>)[^<]+(</Version>)", r"\g<1>%s\g<2>" % new_version, text, count=1)
        else:
            continue
        if count and new_text != text:
            with open(path, "w", encoding="utf-8", newline="") as handle:
                handle.write(new_text)
            changed.append(name)
    return changed


def cmd_bump(args):
    root = os.path.abspath(args.root)
    git = git_facts(root)
    versions = find_versions(root)
    if not versions and not git.get("last_tag"):
        print("error: no version found in manifests or tags", file=sys.stderr)
        return 2
    current = _current_version(root, git)
    if args.part == "auto":
        part, reason = suggest_bump(git.get("commits", []) if git["is_repo"] else [])
        if part is None:
            print(json.dumps({"current": fmt_version(current), "next": None, "reason": reason}))
            return 1
    else:
        part, reason = args.part, "chosen with --part"
    new = fmt_version(next_version(current, part))
    result = {"current": fmt_version(current), "part": part, "next": new,
              "reason": reason, "files": [f for f, _ in versions], "applied": False}
    if args.apply:
        result["changed"] = apply_version(root, new)
        result["applied"] = True
    print(json.dumps(result, indent=2))
    return 0


# ------------------------------------------------------------------- main

def main(argv=None):
    parser = argparse.ArgumentParser(prog="preflight", description=__doc__.split("\n\n")[0])
    parser.add_argument("--version", action="version", version="diatres " + VERSION)
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="release-readiness score")
    check.add_argument("--root", default=".")
    check.add_argument("--format", choices=["json", "md"], default="json")
    check.add_argument("--fail-under", type=int, default=None, metavar="N")
    check.set_defaults(func=cmd_check)

    log = sub.add_parser("changelog", help="changelog section from commits since the last tag")
    log.add_argument("--root", default=".")
    log.add_argument("--version", default=None, help="version heading (default: suggested next)")
    log.add_argument("--date", default=None, help="date heading (default: today)")
    log.set_defaults(func=cmd_changelog)

    bump = sub.add_parser("bump", help="next version; writes it only with --apply")
    bump.add_argument("--root", default=".")
    bump.add_argument("--part", choices=["auto", "major", "minor", "patch"], default="auto")
    bump.add_argument("--apply", action="store_true")
    bump.set_defaults(func=cmd_bump)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

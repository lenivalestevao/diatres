import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import preflight  # noqa: E402


class PreflightTestCase(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def read(self, rel):
        with open(os.path.join(self.root, rel), encoding="utf-8") as handle:
            return handle.read()

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def git(self, *args):
        subprocess.run(
            ["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@t.t",
             "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main"] + list(args),
            check=True, capture_output=True)

    def init_repo(self):
        self.git("init", "-q")

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def run_main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = preflight.main(list(args))
        return code, out.getvalue()


class VersionTests(PreflightTestCase):
    def test_parse_and_next(self):
        self.assertEqual(preflight.parse_version("v1.2.3"), (1, 2, 3))
        self.assertEqual(preflight.parse_version("1.2.3-rc.1"), (1, 2, 3))
        self.assertIsNone(preflight.parse_version("1.2"))
        self.assertEqual(preflight.next_version((1, 2, 3), "patch"), (1, 2, 4))
        self.assertEqual(preflight.next_version((1, 2, 3), "minor"), (1, 3, 0))
        self.assertEqual(preflight.next_version((1, 2, 3), "major"), (2, 0, 0))

    def test_breaking_in_zero_major_moves_minor(self):
        self.assertEqual(preflight.next_version((0, 4, 2), "major"), (0, 5, 0))

    def test_find_versions_across_manifests(self):
        self.write("package.json", '{"name": "x", "version": "1.0.0"}')
        self.write("pubspec.yaml", "name: x\nversion: 1.0.0+3\n")
        found = dict(preflight.find_versions(self.root))
        self.assertEqual(found["package.json"], "1.0.0")
        self.assertEqual(found["pubspec.yaml"], "1.0.0+3")

    def test_apply_version_writes_only_first_match(self):
        self.write("package.json", '{"name": "x", "version": "1.0.0", "dependencies": {"a": {"version": "9.9.9"}}}')
        self.write("pyproject.toml", '[project]\nname = "x"\nversion = "1.0.0"\n')
        changed = preflight.apply_version(self.root, "1.1.0")
        self.assertEqual(sorted(changed), ["package.json", "pyproject.toml"])
        pkg = json.loads(self.read("package.json"))
        self.assertEqual(pkg["version"], "1.1.0")
        self.assertEqual(pkg["dependencies"]["a"]["version"], "9.9.9")
        self.assertIn('version = "1.1.0"', self.read("pyproject.toml"))


class CommitTests(PreflightTestCase):
    def commits(self, *subjects):
        return [{"hash": "abc%d" % i, "subject": s, "body": ""} for i, s in enumerate(subjects)]

    def test_classify(self):
        self.assertEqual(preflight.classify({"subject": "feat(api): add x", "body": ""})[:3],
                         ("feat", "api", "add x"))
        self.assertTrue(preflight.classify({"subject": "feat!: drop y", "body": ""})[3])
        self.assertTrue(preflight.classify({"subject": "fix: z", "body": "BREAKING CHANGE: gone"})[3])
        self.assertEqual(preflight.classify({"subject": "Update stuff", "body": ""})[0], "other")

    def test_suggest_bump(self):
        self.assertEqual(preflight.suggest_bump(self.commits("fix: a"))[0], "patch")
        self.assertEqual(preflight.suggest_bump(self.commits("fix: a", "feat: b"))[0], "minor")
        self.assertEqual(preflight.suggest_bump(self.commits("feat: b", "fix!: c"))[0], "major")
        self.assertIsNone(preflight.suggest_bump([])[0])

    def test_changelog_groups_and_skips_maintenance(self):
        text = preflight.build_changelog(
            self.commits("feat(ui): dark mode", "fix: crash on save", "chore: bump deps", "Random message"),
            "1.1.0", "2026-01-02")
        self.assertIn("## 1.1.0 - 2026-01-02", text)
        self.assertIn("### Added\n- **ui:** dark mode", text)
        self.assertIn("### Fixed\n- crash on save", text)
        self.assertIn("### Other\n- Random message", text)
        self.assertNotIn("bump deps", text)

    def test_changelog_empty(self):
        text = preflight.build_changelog(self.commits("chore: x"), "1.0.1", "2026-01-02")
        self.assertIn("No user-facing changes", text)


class CheckTests(PreflightTestCase):
    def ready_project(self):
        self.write("package.json", '{"name": "x", "version": "1.0.0", "scripts": {"test": "jest"}}')
        self.write("package-lock.json", "{}")
        self.write("src/index.js", "module.exports = 1\n")
        self.write("tests/index.test.js", "test('a', () => {})\n")
        self.write(".github/workflows/ci.yml", "name: ci\n")
        self.write("README.md", "# x\n")
        self.write("LICENSE", "MIT\n")
        self.write("CHANGELOG.md", "# Changelog\n")
        self.write(".gitignore", ".env\n")
        self.init_repo()
        self.commit("feat: first")

    def test_ready_project_scores_100(self):
        self.ready_project()
        report = preflight.build_checks(self.root)
        value, capped = preflight.score(report["checks"])
        failed = [c["key"] for c in report["checks"] if c["applies"] and not c["passed"]]
        self.assertEqual(failed, [])
        self.assertEqual(value, 100)
        self.assertFalse(capped)

    def test_dirty_tree_fails(self):
        self.ready_project()
        self.write("new.txt", "x")
        report = preflight.build_checks(self.root)
        check = next(c for c in report["checks"] if c["key"] == "clean_tree")
        self.assertFalse(check["passed"])
        self.assertIn("new.txt", check["evidence"])

    def test_tracked_env_caps_score(self):
        self.ready_project()
        self.write(".env", "SECRET=1\n")
        self.git("add", "-f", ".env")
        self.git("commit", "-q", "-m", "oops")
        report = preflight.build_checks(self.root)
        value, capped = preflight.score(report["checks"])
        self.assertTrue(capped)
        self.assertLessEqual(value, 59)

    def test_inconsistent_versions_fail(self):
        self.ready_project()
        self.write("pubspec.yaml", "name: x\nversion: 2.0.0\n")
        report = preflight.build_checks(self.root)
        check = next(c for c in report["checks"] if c["key"] == "version")
        self.assertFalse(check["passed"])
        self.assertIn("differ", check["evidence"])

    def test_code_checks_not_applicable_without_code(self):
        self.write("README.md", "# docs only\n")
        report = preflight.build_checks(self.root)
        by_key = {c["key"]: c for c in report["checks"]}
        self.assertFalse(by_key["tests"]["applies"])
        self.assertFalse(by_key["ci"]["applies"])

    def test_stack_falls_back_to_file_extensions(self):
        self.write("scripts/tool.py", "print(1)\n")
        self.write("tests/test_tool.py", "")
        stacks, commands = preflight.detect_stack(self.root)
        self.assertEqual(stacks, ["Python"])
        self.assertEqual(commands["test"], "python -m unittest discover")

    def test_cli_fail_under_and_json(self):
        self.write("README.md", "# x\n")
        code, out = self.run_main("check", "--root", self.root, "--fail-under", "90")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["tool"], "diatres")

    def test_missing_folder(self):
        code, _ = self.run_main("check", "--root", os.path.join(self.root, "nope"))
        self.assertEqual(code, 2)


class GitFlowTests(PreflightTestCase):
    def test_commits_since_tag_and_bump(self):
        self.write("package.json", '{"name": "x", "version": "1.0.0"}')
        self.init_repo()
        self.commit("feat: first")
        self.git("tag", "v1.0.0")
        self.write("a.txt", "a")
        self.commit("fix: second")
        self.write("b.txt", "b")
        self.commit("feat(api): third")
        facts = preflight.git_facts(self.root)
        self.assertEqual(facts["last_tag"], "v1.0.0")
        self.assertEqual([c["subject"] for c in facts["commits"]], ["feat(api): third", "fix: second"])
        code, out = self.run_main("bump", "--root", self.root)
        result = json.loads(out)
        self.assertEqual((code, result["next"], result["part"]), (0, "1.1.0", "minor"))
        self.assertFalse(result["applied"])
        self.assertIn('"version": "1.0.0"', self.read("package.json"))

    def test_bump_apply_writes_files(self):
        self.write("package.json", '{"name": "x", "version": "1.0.0"}')
        self.init_repo()
        self.commit("fix: only fix")
        code, out = self.run_main("bump", "--root", self.root, "--apply")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["changed"], ["package.json"])
        self.assertIn('"version": "1.0.1"', self.read("package.json"))

    def test_bump_without_new_commits(self):
        self.write("package.json", '{"name": "x", "version": "1.0.0"}')
        self.init_repo()
        self.commit("feat: first")
        self.git("tag", "v1.0.0")
        code, out = self.run_main("bump", "--root", self.root)
        self.assertEqual(code, 1)
        self.assertIsNone(json.loads(out)["next"])

    def test_changelog_command(self):
        self.write("package.json", '{"name": "x", "version": "0.1.0"}')
        self.init_repo()
        self.commit("feat: hello")
        code, out = self.run_main("changelog", "--root", self.root, "--date", "2026-03-04")
        self.assertEqual(code, 0)
        self.assertIn("## 0.2.0 - 2026-03-04", out)
        self.assertIn("hello", out)


if __name__ == "__main__":
    unittest.main()

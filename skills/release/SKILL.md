---
name: release
description: Prepare a versioned release - verify readiness, choose the next semver from the commits, write the changelog entry, bump the version files, commit and tag locally. Never pushes. Use when the user wants to cut a release or runs /diatres:release. Prepara uma versão com changelog, tag e número certo.
argument-hint: "[major|minor|patch] [--dry-run] [--no-tag] [--lang pt|en]"
disable-model-invocation: true
allowed-tools: Read Grep Glob Edit Write Bash(python3 *) Bash(python *) Bash(git status *) Bash(git log *) Bash(git diff *) Bash(git tag *) Bash(git add *) Bash(git commit *)
---

# Dia Três: release

A release is a promise. Make the version number, the changelog and the tag say the same true thing.

Arguments given with the command, if any: $ARGUMENTS

## Options

| Flag | Effect |
|---|---|
| `major\|minor\|patch` | Force the bump. Default: suggested from the commits. |
| `--dry-run` | Do steps 1 to 4, change nothing. |
| `--no-tag` | Commit the release but do not create the tag. |
| `--lang pt\|en` | Language of the answer and of new changelog text. |

Match the language of the existing CHANGELOG.

## Steps

1. **Readiness.** Run
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/preflight.py" check --root . --format json
   ```
   Stop and report if the working tree is dirty, a `.env` is tracked, or the versions in the manifests disagree. Warn (but continue if the user agrees) about missing tests or CI. Run the project's tests and build and show the result: **do not release on a red build.**
2. **Next version.**
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/preflight.py" bump --root .
   ```
   With a forced part, add `--part <major|minor|patch>`. Explain the reason the script gives. If it reports no commits since the last tag, stop: there is nothing to release. While the major version is 0, a breaking change moves the minor number; say so.
3. **Changelog.**
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/preflight.py" changelog --root . --version <next>
   ```
   Read the commits yourself and improve the draft: merge duplicates, rewrite cryptic subjects in plain words for the people who use the project, move entries to the right section. Never invent a change that is not in the commits. Show the final text to the user.
4. **Plan.** List exactly what you will do: files to change, the commit message (`release: vX.Y.Z`), the tag (`vX.Y.Z`). With `--dry-run`, stop here.
5. **Apply** (only after the user agrees to the plan):
   - Insert the changelog entry at the top of CHANGELOG.md, below the title. Create the file if it does not exist, using the same style as the project.
   - Write the version:
     ```bash
     python3 "${CLAUDE_PLUGIN_ROOT}/scripts/preflight.py" bump --root . --part <part> --apply
     ```
     Then open each file the script reports and confirm that only the version line changed. Update version strings the script does not know about (a constant in code, a README badge) if you find them with Grep.
   - Commit: `git add` the changed files only, then `git commit -m "release: vX.Y.Z"`.
   - Tag, unless `--no-tag`: `git tag -a vX.Y.Z -m "vX.Y.Z"`.
6. **Report** the version, the files changed, the commit and tag, and the exact commands for the user to publish:
   ```bash
   git push origin main
   git push origin vX.Y.Z
   ```

## Hard rules

- **Never push, never force anything, never delete or move an existing tag.** Publishing is the user's decision.
- Never publish to a package registry (`npm publish`, `composer`, `pub publish`, `docker push`...). Tell the user the command; do not run it.
- Never skip hooks (`--no-verify`) and never amend a commit you did not just create.
- If something fails halfway, report the exact state (what was written, committed, tagged) and how to undo it. Do not retry blindly.

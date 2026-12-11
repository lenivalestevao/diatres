---
name: ci
description: Create or improve a CI pipeline (GitHub Actions by default) from the project's real stack - install, lint, test and build with caching, least-privilege permissions and pinned actions. Use when the project has no CI or a weak one, or when the user runs /diatres:ci. Cria o pipeline de integração contínua a partir do código real.
argument-hint: "[folder] [--provider github|gitlab] [--release] [--dry-run] [--lang pt|en]"
allowed-tools: Read Grep Glob Write Edit Bash(python3 *) Bash(python *)
---

# Dia Três: ci

Give the project a pipeline that runs what the project really runs. No generic boilerplate.

Arguments given with the command, if any: $ARGUMENTS

## Options

| Flag | Effect |
|---|---|
| `folder` | Project folder. Default: the current one. |
| `--provider github\|gitlab` | CI provider. Default: `github`. |
| `--release` | Also add a tag-triggered release workflow. |
| `--dry-run` | Show the files you would write; write nothing. |
| `--lang pt\|en` | Language of the answer. |

Use the language of the user's message for explanations. Workflow files stay in English.

## Steps

1. **Detect the stack and commands.** Run
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/preflight.py" check --root . --format json
   ```
   Then confirm in the manifests: package manager, language version (`engines`, `.nvmrc`, `.python-version`, `pubspec.yaml` environment, `global.json`, `composer.json` require), test and build commands, and a lint command if one exists. **Use the commands the project already defines.** Never invent one.
2. **Look at existing CI.** If a pipeline exists, improve it instead of replacing it: show what is missing (tests not run, no cache, no `permissions:`, unpinned actions). Never delete a job without saying so.
3. **Pick the template** in [templates.md](templates.md) for the stack. Adapt versions and commands to what you found in step 1.
4. **Apply the rules** below.
5. **Write** `.github/workflows/ci.yml` (or `.gitlab-ci.yml`). With `--release`, also `.github/workflows/release.yml`. With `--dry-run`, print the content only.
6. **Explain** in a few lines: what runs, on which events, what is cached, and what the user must configure by hand (secrets, branch protection, required checks). Never put secret values in files.

## Rules for every pipeline

- `permissions: contents: read` at the top. Raise permissions per job only when needed, and say why.
- Pin third-party actions to a major version tag at least (`@v4`); recommend pinning to a commit SHA for anything sensitive.
- Cache the package manager through the setup action (`cache: npm`, `cache: pip`, `cache: composer`...).
- Run on `push` to the main branch and on `pull_request`. No `pull_request_target` unless the user asks and you explain the risk.
- Never print secrets, never `echo` them, never pass them to steps that run pull-request code.
- Add `concurrency` with `cancel-in-progress: true` for pull-request runs.
- Set `timeout-minutes` on each job.
- A matrix only when the project really supports several versions or systems.
- No deploy step in `ci.yml`. Deploy belongs to `/diatres:deploy` and, if wanted, to a separate, manual or tag-triggered workflow.

## After writing

Run a syntax check when a tool is available (`python3 -c "import yaml"` is optional; otherwise read the file again). Then suggest `/diatres:check` to confirm the score improved, and say that the pipeline has **not run yet**: it will only be proven by the first push.

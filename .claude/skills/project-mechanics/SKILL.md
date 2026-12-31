---
name: project-mechanics
description: Project-specific build/test/lint/typing commands for this repo. Read this skill at the start of any phase that runs validation (`stoker-work`, `stoker-fixup`, `stoker-rebase`).
---

# Project mechanics

This file is the source of truth for how this repo runs tests, lint,
and type-checking. Profile-shipped phase skills read it at the start
of each phase and use the named commands verbatim.

## Test commands

- `focused_test`: `uv run --only-group=tox tox run -e py -- tests/path/test_file.py::test_name` (tox sets the required `NOTEBURST_*` / `METRICS_*` env vars from `tox.ini`; pass any pytest args after `--`)
- `complete_test`: `uv run --only-group=tox tox run -e py,coverage-report`

## Lint

- `lint_touched`: `uv run --only-group=lint prek run --files {files}`
- `lint_all`: `uv run --only-group=tox tox run -e lint`

Each hook repository in `.pre-commit-config.yaml` is pinned to a commit SHA with a `# frozen: <tag>` comment. Update the pins only with `make update-deps` (`prek autoupdate --freeze --cooldown-days 7`, with the `--exclude-tag` patterns in `PREK_EXCLUDE_TAGS` in the `Makefile` that skip pre-release tags). **Never run a plain `prek autoupdate`**, which puts tags back and takes pre-releases. Dependabot also updates the pins each month (the `pre-commit` entry in `.github/dependabot.yml`).

## Dependency updates

`make update-deps` updates `uv.lock`, the hook pins, and the uv version in the workflows and the `Dockerfile`. It takes the newest release that is at least seven days old, except for the packages in `UV_COOLDOWN_EXEMPT` in the `Makefile` (the ones Rubin publishes), which it updates to their newest release. A locked release that is less than seven days old moves back to an older one unless the package is exempt; `uv lock --upgrade-package <name>` after the target takes it again. If `pyproject.toml` requires a release that is less than seven days old, `make update-deps` fails with "No solution found"; for either case, "When the wait blocks a release you need" in `README.md` describes a temporary exemption with a pin. Don't set `exclude-newer` under `[tool.uv]` in `pyproject.toml`: it would also apply to every `uv sync` and to Dependabot's uv runs.

Dependabot opens monthly grouped pull requests for the GitHub Actions, the Docker base image, `uv` (the dependencies that `pyproject.toml` names, together with `uv.lock`) and `pre-commit` (the hook pins). Each waits seven days before it takes a release; security updates don't wait. A package that is only in `uv.lock` moves with `make update-deps` or a Dependabot security update. `UV_VERSION` in the workflows and the uv image in the `Dockerfile` move **only** with `make update-deps`; nothing compares them with the `uv` pin in `uv.lock` or the `uv-lock` hook, which Dependabot can raise on its own.

## Typing

- `typing`: `uv run --only-group=tox tox run -e typing`

## Final validation

End-of-task validation runs `uv run --only-group=tox tox run -e py,coverage-report` + `uv run --only-group=tox tox run -e lint` + `uv run --only-group=tox tox run -e typing` in that order, in the foreground. This is a single-package repo, so `complete_test` is the full suite; the Docker image build (`build` job in `ci.yaml`) is CI's responsibility, not the in-iteration gate. Plus `uv run --only-group=tox tox run -e docs` for docs changes (files under `docs/`).

<!-- stoker-onboarded-from: builtin:default
     prompt-hash: 348ec538f8f7f6fa42da3569d855eab629174668ef28ea225f8b37511daac9d4
     onboarded-at: 2026-08-25T14:38:02Z -->

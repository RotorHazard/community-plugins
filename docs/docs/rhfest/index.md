---
id: rhfest
title: RHFest
description: Check your RotorHazard plugin locally, in GitHub Actions or before committing
hide:
  - navigation
---

# RHFest

RHFest checks your RotorHazard plugin's structure, `manifest.json` and Python source. Run it locally while developing, then add it to GitHub Actions to catch problems before release. A passing RHFest workflow is required when [submitting a plugin to the community database](../plugin/include.md).

RHFest checks:

| Area | What it checks |
| --- | --- |
| Repository structure | Plugin location and entry-point file |
| Manifest | JSON syntax, supported fields and a `domain` matching the plugin folder |
| Python source | Syntax, `initialize(rhapi)` and access to private RHAPI internals |
| RHAPI compatibility | Known API availability, call signatures and deprecation/removal evidence |
| LED effects | Sleep calls in registered effect handlers |

Errors fail validation. Compatibility and LED-effect warnings help you review possible issues without failing the check. RHFest performs static analysis without executing your plugin; test it in RotorHazard as well, because a passing check does not guarantee runtime compatibility.

## Try it locally

With [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, open a terminal in your plugin repository root and run:

```bash
uvx --python 3.15 rhfest@4.0.0
```

uv runs the pinned RHFest release in an isolated environment and can provision Python if needed. No Docker or project dependency changes are required.

The examples on this page use Python 3.15. RHFest supports Python 3.12 or newer; its interpreter is independent of the Python version running RotorHazard.

## Add GitHub Actions validation

!!! tip "Using the official template?"
    The [plugin template](https://github.com/RotorHazard/plugin-template) already includes an RHFest workflow and pre-commit hook. You can use those configurations directly.

Create `.github/workflows/rhfest.yaml` in an existing plugin repository:

```yaml
name: RHFest

on:
  push:
  pull_request:

jobs:
  validation:
    runs-on: ubuntu-latest
    permissions:
      contents: read
    steps:
      - name: Check out the plugin
        uses: actions/checkout@v7.0.1
      - name: Validate the plugin
        uses: RotorHazard/rhfest-action@v4.0.0
```

This checks pushes to any branch and pull requests. Open the **Actions** tab in GitHub to see the results and any file annotations. When submitting a plugin to the community database, make sure the published release passes too: the database checks the selected release, not just your development branch.

The Action provides its own Python environment through uv. GitHub-hosted Ubuntu runners are supported; custom runners need Bash and must support uv and its provisioned Python runtime.

Keep RHFest pinned to a full release tag or commit, and update it deliberately when a newer release is available. You can add a workflow badge to your README:

```markdown
![RHFest](https://github.com/your-username/your-plugin/actions/workflows/rhfest.yaml/badge.svg)
```

## Check before committing or pushing

To run RHFest automatically on your own machine, install [pre-commit](https://pre-commit.com/#install) and Python 3.15, then add this entry to `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/RotorHazard/rhfest-action
    rev: v4.0.0
    hooks:
      - id: rhfest
        language_version: python3.15
        stages: [pre-commit, pre-push, manual]
```

From the plugin repository root, install both Git hooks and run the first check:

```bash
pre-commit install --hook-type pre-commit --hook-type pre-push
pre-commit run rhfest --all-files
```

RHFest validates the whole plugin repository, including when you commit only a few files. Pre-commit installs RHFest in its own Python environment; Docker is not required. Run `pre-commit autoupdate` when you want to update the pinned hook release.

If your project uses [prek](https://prek.j178.dev/), the same configuration works with `prek` in place of `pre-commit` (or `uv run prek` for a project-managed installation).

## Understand the results

Each finding includes a stable rule code, a file location and guidance. For example, `MAN002` means the manifest's `domain` differs from its plugin folder name. If the folder is `custom_plugins/example/`, the manifest must declare `"domain": "example"`.

| Result | What to do | Exit code |
| --- | --- | --- |
| No errors | Validation passed; review any warnings | `0` |
| Validation errors | Fix the reported plugin files and rerun RHFest | `1` |
| Invalid configuration | Fix the command or selector settings | `2` |

`RH003`–`RH005` report compatibility advice using a bundled API catalog, so they work offline. `RH006` warns about sleep calls in LED effects. These warnings do not change your manifest's minimum API version or require dropping support for older RotorHazard releases.

See the [rule reference](https://github.com/RotorHazard/rhfest-action/blob/main/docs/rules.md) for each check's meaning, suggested fixes and analysis limits.

## Select or ignore checks

All rules run by default. To report a subset, use exact rule codes or complete families: `STR` for repository structure, `MAN` for manifests and `RH` for Python/RHAPI checks. The following examples select structure, manifest and entry-point checks, then ignore the domain/folder check (`MAN002`). Only ignore a rule when you understand and accept the exception.

For the CLI:

```bash
uvx --python 3.15 rhfest@4.0.0 --select STR,MAN,RH002 --ignore MAN002
```

For GitHub Actions, add inputs to the RHFest step:

```yaml
      - name: Validate selected rules
        uses: RotorHazard/rhfest-action@v4.0.0
        with:
          select: STR,MAN,RH002
          ignore: MAN002
```

For pre-commit or prek, add `args` under the existing hook:

```yaml
      - id: rhfest
        language_version: python3.15
        stages: [pre-commit, pre-push, manual]
        args: [--select, 'STR,MAN,RH002', --ignore, MAN002]
```

`ignore` takes precedence over `select`. Unknown or incomplete rule codes are configuration errors and fail the check.

## Upgrade from v3 or Docker

RHFest v4 uses a native Action and Python hook. New Docker images are no longer published; historical images and v3 release refs remain available.

| Previous setup | Change for v4 |
| --- | --- |
| Repository Action | Update the ref to `RotorHazard/rhfest-action@v4.0.0` |
| Direct `uses: docker://ghcr.io/rotorhazard/rhfest-action:...` step | Replace it with `uses: RotorHazard/rhfest-action@v4.0.0` |
| Official pre-commit hook | Install a supported Python interpreter, update `rev` to `v4.0.0` and select that interpreter with `language_version` |
| Local hook running Docker | Replace it with the official Python hook above |
| Local `docker run` command | Use the pinned CLI from the same plugin repository root previously mounted at `/repo` |

Keep your existing selectors and hook stages. Remove the Action's `target` input, CLI `--target` arguments and `RHFEST_TARGET` / `INPUT_TARGET` environment variables: v4 removes these settings with no replacement target option or manifest field. Errors still fail validation and warnings remain non-fatal.

See the [v4.0.0 release notes](https://github.com/RotorHazard/rhfest-action/releases/tag/v4.0.0) for the full migration details.

## Further reading

- [Plugin tutorial](../plugin/tutorial.md)
- [Manifest reference](../plugin/index.md#manifestjson)
- [RHFest repository and CLI installation options](https://github.com/RotorHazard/rhfest-action)
- [RHFest on PyPI](https://pypi.org/project/rhfest/)

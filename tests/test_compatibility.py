"""Verify release discovery, failure recovery, and plugin requirement resolution."""

import base64
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogithubapi import GitHubException
from compatibility import (
    load_catalog,
    read_api_version,
    resolve_requirement,
    update_catalog,
    update_development,
)
from metadata.summary_generator import SummaryGenerator


def entry(version: str, api: str, *, prerelease: bool = False) -> dict:
    """Make a cached release with its provenance."""
    return {
        "version": version,
        "rhapi_version": api,
        "prerelease": prerelease,
        "source": f"https://github.com/RotorHazard/RotorHazard/blob/v{version}/src/server/RHAPI.py",
    }


def github_client(releases: list) -> MagicMock:
    """Mock paginated release discovery and the contents API."""
    github = MagicMock()
    github.repos.get = AsyncMock(
        side_effect=GitHubException("development not configured")
    )
    github.repos.releases.list = AsyncMock(return_value=SimpleNamespace(data=releases))
    source = (
        "raise Exception('must not execute')\n"
        "API_VERSION_MAJOR = 1\nAPI_VERSION_MINOR = 7"
    )
    github.repos.contents.get = AsyncMock(
        return_value=SimpleNamespace(
            data=SimpleNamespace(content=base64.b64encode(source.encode()).decode())
        )
    )
    return github


def release(
    tag: str, *, prerelease: bool = False, draft: bool = False
) -> SimpleNamespace:
    """Make an upstream release."""
    return SimpleNamespace(tag_name=tag, prerelease=prerelease, draft=draft)


@pytest.mark.parametrize("value", [None, "", "1", "1.2.3", "bad", 1.2, "2.0"])
def test_unknown_requirements(value: object) -> None:
    """Missing, invalid, and unreviewed API majors must not yield a version."""
    assert resolve_requirement(value, {"v5.0.0": entry("5.0.0", "2.0")}) == {
        "status": "unknown",
        "minimum_version": None,
    }


def test_numeric_order_skipped_api_and_major_isolation() -> None:
    """Use numeric order and allow higher minors but never other majors."""
    catalog = {
        "v4.10.0": entry("4.10.0", "1.10"),
        "v4.5.1": entry("4.5.1", "1.7"),
        "v4.2.0": entry("4.2.0", "1.2"),
        "v5.0.0": entry("5.0.0", "2.0"),
    }
    assert resolve_requirement("1.6", catalog)["minimum_version"] == "4.5.1"
    assert resolve_requirement("1.10", catalog)["minimum_version"] == "4.10.0"
    assert resolve_requirement("1.2", catalog)["minimum_version"] == "4.2.0"
    assert resolve_requirement("1.11", catalog)["status"] == "unknown"


def test_prefer_stable_and_label_prerelease() -> None:
    """Stable releases take priority; beta.2 precedes beta.10 when needed."""
    catalog = {
        "v4.6.0-beta.10": entry("4.6.0-beta.10", "1.8", prerelease=True),
        "v4.6.0-beta.2": entry("4.6.0-beta.2", "1.8", prerelease=True),
    }
    result = resolve_requirement("1.8", catalog)
    assert result["minimum_version"] == "4.6.0-beta.2"
    assert result["status"] == "prerelease"
    assert result["release_url"].endswith("/v4.6.0-beta.2")
    assert result["source"] == catalog["v4.6.0-beta.2"]["source"]
    catalog["v4.7.0"] = entry("4.7.0", "1.9")
    assert resolve_requirement("1.8", catalog)["minimum_version"] == "4.7.0"
    assert resolve_requirement("1.8", catalog)["status"] == "stable"


@pytest.mark.parametrize(
    "source",
    [
        "API_VERSION_MAJOR = True\nAPI_VERSION_MINOR = 2",
        "API_VERSION_MAJOR = 1\nAPI_VERSION_MINOR = -1",
        "API_VERSION_MAJOR = 1\nAPI_VERSION_MINOR = int('2')",
        "API_VERSION_MAJOR = 1",
    ],
)
def test_invalid_upstream_constants(source: str) -> None:
    """A changed upstream format must fail visibly rather than guess."""
    with pytest.raises(ValueError, match="constants"):
        read_api_version(source)


async def test_catalog_pagination_caching_and_retry(tmp_path: Path) -> None:
    """Fetch beyond page one, skip old/draft releases, cache and retry failures."""
    path = tmp_path / "rotorhazard-releases.json"
    github = github_client([])
    github.repos.releases.list.side_effect = [
        SimpleNamespace(data=[release("v3.2.0")] * 100),
        SimpleNamespace(
            data=[
                release("v4.5.1"),
                release("v4.6.0", draft=True),
                release("v4.0.0-beta.3", prerelease=True),
            ]
        ),
    ]
    catalog = await update_catalog(github, path)
    assert set(catalog) == {"v4.5.1"}
    assert catalog["v4.5.1"]["rhapi_version"] == "1.7"
    assert github.repos.releases.list.call_args_list[1].kwargs["params"]["page"] == 2
    assert load_catalog(path) == catalog

    github.repos.releases.list.side_effect = None
    github.repos.releases.list.return_value = SimpleNamespace(
        data=[release("v4.5.1"), release("v4.6.0-beta.1", prerelease=True)]
    )
    github.repos.contents.get.reset_mock()
    github.repos.contents.get.side_effect = GitHubException("temporary failure")
    assert await update_catalog(github, path) == catalog
    assert github.repos.contents.get.await_count == 1
    github.repos.contents.get.side_effect = None
    updated = await update_catalog(github, path)
    assert updated["v4.6.0-beta.1"]["prerelease"] is True


async def test_outage_retains_catalog_and_empty_bootstrap_fails(tmp_path: Path) -> None:
    """An upstream outage must preserve known releases or stop publication."""
    path = tmp_path / "catalog.json"
    github = github_client([])
    github.repos.releases.list.side_effect = GitHubException("offline")
    with pytest.raises(ValueError, match="No RotorHazard"):
        await update_catalog(github, path)
    assert not path.exists()
    cached = {"v4.5.1": entry("4.5.1", "1.7")}
    path.write_text(json.dumps(cached))
    assert await update_catalog(github, path) == cached
    assert load_catalog(path) == cached


async def test_partial_bootstrap_does_not_publish(tmp_path: Path) -> None:
    """An incomplete first scan must not claim an incorrect earliest release."""
    path = tmp_path / "catalog.json"
    github = github_client([release("v4.5.1"), release("v4.4.0")])
    response = github.repos.contents.get.return_value
    github.repos.contents.get.side_effect = [response, GitHubException("offline")]
    with pytest.raises(ValueError, match="incomplete"):
        await update_catalog(github, path)
    assert not path.exists()


@pytest.mark.parametrize("data", ["invalid JSON", "[]", '{"v4.0.0": {}}'])
def test_corrupt_catalog(tmp_path: Path, data: str) -> None:
    """Corrupt persisted data must not produce misleading requirements."""
    path = tmp_path / "catalog.json"
    path.write_text(data)
    assert load_catalog(path) == {}


async def test_summary_enriches_selected_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mock_github: MagicMock
) -> None:
    """The published database and diff carry the selected plugin requirement."""
    plugin_file = tmp_path / "plugins.json"
    plugin_file.write_text('["owner/repo"]')
    (tmp_path / "diff").mkdir()
    catalog = {"v4.1.0": entry("4.1.0", "1.1")}
    monkeypatch.setattr(
        "metadata.summary_generator.update_catalog", AsyncMock(return_value=catalog)
    )
    monkeypatch.setattr("metadata.summary_generator.GitHubAPI", lambda **_: mock_github)
    monkeypatch.setattr(
        "metadata.summary_generator.PluginMetadataGenerator.fetch_metadata",
        AsyncMock(
            return_value={
                1: {
                    "repository": "owner/repo",
                    "manifest": {"version": "1.0.1", "required_rhapi_version": "1.1"},
                }
            }
        ),
    )
    await SummaryGenerator(str(plugin_file), str(tmp_path)).generate("test")
    data = json.loads((tmp_path / "data.json").read_text())
    requirement = data["1"]["compatibility"]
    assert requirement["minimum_version"] == "4.1.0"
    assert requirement["status"] == "stable"
    diff = json.loads((tmp_path / "diff/after.json").read_text())
    assert diff["1"]["compatibility"] == requirement


def development(api: str = "1.13") -> dict:
    """Immutable official API evidence without a claimed release number."""
    commit = "b" * 40
    return {
        "channel": "development",
        "branch": "main",
        "commit": commit,
        "rhapi_version": api,
        "source": f"https://github.com/RotorHazard/RotorHazard/blob/{commit}/src/server/RHAPI.py",
    }


def test_development_promotes_to_prerelease_then_stable() -> None:
    """New published evidence replaces the development-only requirement."""
    catalog = {"development": development(), "v4.5.1": entry("4.5.1", "1.7")}
    result = resolve_requirement("1.13", catalog)
    assert result["status"] == "development"
    assert result["minimum_version"] is None
    assert result["source"] == catalog["development"]["source"]
    assert resolve_requirement("1.14", catalog)["status"] == "unknown"
    assert resolve_requirement("2.0", catalog)["status"] == "unknown"
    catalog["v4.6.0-beta.1"] = entry("4.6.0-beta.1", "1.13", prerelease=True)
    assert resolve_requirement("1.13", catalog)["status"] == "prerelease"
    catalog["v4.6.0"] = entry("4.6.0", "1.13")
    assert resolve_requirement("1.13", catalog)["status"] == "stable"
    assert resolve_requirement("1.13", catalog)["minimum_version"] == "4.6.0"


async def test_default_branch_pinned_cached_and_outage_safe(tmp_path: Path) -> None:
    """Pin the API-changing commit, avoid duplicate source reads, retain evidence."""
    path = tmp_path / "catalog.json"
    github = github_client([release("v4.5.1")])
    github.repos.get.side_effect = None
    github.repos.get.return_value = SimpleNamespace(
        data=SimpleNamespace(default_branch="main")
    )
    github.repos.list_commits = AsyncMock(
        return_value=SimpleNamespace(data=[SimpleNamespace(sha="b" * 40)])
    )
    source = (
        "raise Exception('never execute')\n"
        "API_VERSION_MAJOR = 1\nAPI_VERSION_MINOR = 13"
    )
    github.repos.contents.get.return_value.data.content = base64.b64encode(
        source.encode()
    ).decode()
    catalog = await update_catalog(github, path)
    assert catalog["development"] == development()
    assert load_catalog(path) == catalog
    assert github.repos.list_commits.call_args.kwargs["path"] == "src/server/RHAPI.py"
    assert github.repos.contents.get.call_args.args[1].endswith("?ref=" + "b" * 40)
    github.repos.contents.get.reset_mock()
    assert await update_catalog(github, path) == catalog
    github.repos.contents.get.assert_not_awaited()
    github.repos.list_commits.side_effect = GitHubException("offline")
    assert await update_catalog(github, path) == catalog


@pytest.mark.parametrize("commit", [None, "main", "", 42])
async def test_bad_development_commits_do_not_replace_cache(commit: object) -> None:
    """An invalid upstream response cannot overwrite the last good evidence."""
    github = github_client([])
    github.repos.get.side_effect = None
    github.repos.get.return_value = SimpleNamespace(
        data=SimpleNamespace(default_branch="main")
    )
    github.repos.list_commits = AsyncMock(
        return_value=SimpleNamespace(data=[SimpleNamespace(sha=commit)])
    )
    catalog = {"development": development()}
    await update_development(github, catalog)
    assert catalog == {"development": development()}


@pytest.mark.parametrize(
    "value",
    [
        None,
        {},
        {**development(), "commit": 42},
        {**development(), "source": "https://example.com"},
    ],
)
def test_invalid_development_cache(tmp_path: Path, value: object) -> None:
    """Development entries require official immutable source provenance."""
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps({"development": value}))
    assert load_catalog(path) == {}


def test_reassigned_api_constants_require_review() -> None:
    """A changed upstream declaration must not silently overwrite evidence."""
    with pytest.raises(ValueError, match="constants"):
        read_api_version(
            "API_VERSION_MAJOR=1\nAPI_VERSION_MINOR=7\nAPI_VERSION_MINOR=compute()"
        )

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

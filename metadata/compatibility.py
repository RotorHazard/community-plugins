"""Derive plugin requirements from API versions in official RotorHazard releases."""

import ast
import base64
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

from aiogithubapi import GitHubAPI, GitHubException
from const import LOGGER

REPOSITORY = "RotorHazard/RotorHazard"
API_PATH = "src/server/RHAPI.py"
# A new API major needs an explicit compatibility review before enabling it.
SUPPORTED_API_MAJORS = {1}
RELEASE_PATTERN = re.compile(r"v?(\d+)\.(\d+)\.(\d+)(?:-([\w.-]+))?")


def api_version(value: Any) -> tuple[int, int] | None:
    """Parse major.minor as integers, never as a float or lexical string."""
    if not isinstance(value, str) or not re.fullmatch(r"\d+\.\d+", value):
        return None
    major, minor = value.split(".")
    return int(major), int(minor)


def read_api_version(source: str) -> str:
    """Read literal API constants without importing or executing upstream code."""
    constants = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    constants[target.id] = node.value.value
    values = [constants.get(f"API_VERSION_{part}") for part in ("MAJOR", "MINOR")]
    if any(type(value) is not int or value < 0 for value in values):
        raise ValueError("Missing or invalid RHAPI version constants")
    return ".".join(map(str, values))


def load_catalog(path: Path) -> dict[str, dict]:
    """Load persisted release information, rejecting malformed cache entries."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise TypeError("Expected a release catalog object")  # noqa: TRY301
        for tag, entry in data.items():
            match = RELEASE_PATTERN.fullmatch(tag)
            if (
                not match
                or not isinstance(entry, dict)
                or entry.get("version") != tag.removeprefix("v")
                or api_version(entry.get("rhapi_version")) is None
                or type(entry.get("prerelease")) is not bool
                or entry.get("source")
                != f"https://github.com/{REPOSITORY}/blob/{tag}/{API_PATH}"
            ):
                raise ValueError("Invalid cached release")  # noqa: TRY301
    except (OSError, ValueError, TypeError) as err:
        LOGGER.warning(f"Cannot load RotorHazard release catalog: {err}")
        return {}
    return data


async def update_catalog(github: GitHubAPI, path: Path) -> dict[str, dict]:
    """Fetch all release pages and cache successful tag reads across runs."""
    catalog = load_catalog(path)
    has_cache = bool(catalog)
    complete = True
    page = 1
    try:
        while True:
            response = await github.repos.releases.list(
                REPOSITORY, params={"per_page": 100, "page": page}
            )
            for release in response.data:
                tag = release.tag_name
                match = RELEASE_PATTERN.fullmatch(tag)
                if not match or int(match[1]) < 4 or getattr(release, "draft", False):
                    continue
                prerelease = bool(release.prerelease or match[4])
                # The supported manifest API starts with stable 4.0.0.
                # Its early betas predate versioned RHAPI (and even RHAPI.py).
                if prerelease and tuple(int(match[i]) for i in (1, 2, 3)) == (4, 0, 0):
                    continue
                if tag in catalog:
                    catalog[tag]["prerelease"] = prerelease
                    continue
                try:
                    content = await github.repos.contents.get(
                        REPOSITORY, f"{API_PATH}?ref={quote(tag, safe='')}"
                    )
                    source = base64.b64decode(content.data.content).decode("utf-8")
                    version = read_api_version(source)
                except (GitHubException, ValueError, SyntaxError, TimeoutError) as err:
                    complete = False
                    LOGGER.warning(f"Cannot read RHAPI for {tag}; will retry: {err}")
                    continue
                catalog[tag] = {
                    "version": tag.removeprefix("v"),
                    "rhapi_version": version,
                    "prerelease": prerelease,
                    "source": f"https://github.com/{REPOSITORY}/blob/{tag}/{API_PATH}",
                }
                if api_version(version)[0] not in SUPPORTED_API_MAJORS:
                    LOGGER.warning(
                        f"RHAPI {version} in {tag} needs a major-version review"
                    )
            if len(response.data) < 100:
                break
            page += 1
    except (GitHubException, TimeoutError) as err:
        complete = False
        LOGGER.warning(
            f"Cannot refresh RotorHazard releases; keeping cached data: {err}"
        )

    if not catalog:
        # Do not publish an empty catalog over the last good remote copy.
        raise ValueError("No RotorHazard release information available")
    if not has_cache and not complete:
        raise ValueError("Initial RotorHazard release discovery is incomplete; retry")
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)
    return catalog


def resolve_requirement(required: Any, catalog: dict[str, dict]) -> dict:
    """Find the earliest suitable stable release within a reviewed API major."""
    result = {"status": "unknown", "minimum_version": None}
    api = api_version(required)
    if api is None or api[0] not in SUPPORTED_API_MAJORS:
        return result
    candidates = []
    for tag, entry in catalog.items():
        offered = api_version(entry["rhapi_version"])
        if offered[0] == api[0] and offered[1] >= api[1]:
            match = RELEASE_PATTERN.fullmatch(tag)
            # Stable first, then numeric release and prerelease components.
            suffix = tuple(
                (0, int(part)) if part.isdigit() else (1, part)
                for part in re.split(r"[.-]", match[4] or "")
            )
            key = (
                entry["prerelease"],
                *(int(match[i]) for i in (1, 2, 3)),
                suffix,
            )
            candidates.append((key, tag, entry))
    if not candidates:
        return result
    _, tag, entry = min(candidates)
    return {
        "status": "prerelease" if entry["prerelease"] else "stable",
        "minimum_version": entry["version"],
        "release_url": f"https://github.com/{REPOSITORY}/releases/tag/{tag}",
        "source": entry["source"],
    }

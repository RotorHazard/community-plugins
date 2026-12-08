# RotorHazard Community Plugins

This project contains the database generation code for the list of community plugins for RotorHazard.

## Documentation

The documentation for this project is available at [RotorHazard Community Plugins](https://rotorhazard.github.io/community-plugins).

### Minimum RotorHazard versions

Metadata generation also maintains `output/plugin/rotorhazard-releases.json`. It reads literal RHAPI version constants from official RotorHazard release tags without executing upstream Python. Release listings are paginated; successfully read tags are cached and failed tag reads are retried on the next run. The scheduled workflow restores this catalog from R2 and publishes it alongside the plugin database.

Each plugin receives a `compatibility` object containing `status` (`stable`, `prerelease`, `development`, or `unknown`), `minimum_version`, and, for known releases, `release_url` and `source`. It is derived from the manifest of the selected plugin release. Stable RotorHazard releases are preferred; only the same API major is considered. New API majors require an explicit review of `SUPPORTED_API_MAJORS` in `metadata/compatibility.py`.

The catalog also contains a `development` entry discovered from the official default branch. The most recent commit that changed `RHAPI.py` is pinned to an immutable SHA and source URL; unrelated upstream commits do not invalidate this cache. If no published release satisfies a requirement but this snapshot does, the card shows **Development build** and its dialog links to the source. It does not infer a future release number. Published releases take precedence automatically as they become available. Development compatibility metadata includes `branch`, `commit`, and `source`, with `minimum_version: null`.

If GitHub is unavailable, the last valid catalog is retained. If no release information can be obtained or restored, generation stops before publishing rather than replacing the catalog with an empty result. Missing or unmatched plugin requirements produce an unknown result and a workflow warning.

### Before submitting

If you apply the [plugin template][plugin-template] to an existing RotorHazard plugin that uses GitHub releases, please note that the community plugins database / plugin install manager is only compatible with published releases that also pass the [RHFest][rhfest-action] checks.

## 🌟 Credits

This project is inspired by the way how [HACS](https://hacs.xyz/) handles the metadata database of custom integrations for Home Assistant.

## License

Distributed under the **MIT** License. See [`LICENSE`](LICENSE) for more information.

<!-- Links -->
[plugin-template]: https://github.com/rotorhazard/plugin-template
[rhfest-action]: https://github.com/rotorhazard/rhfest-action

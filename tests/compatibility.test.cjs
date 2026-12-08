const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");

const scripts = path.join(__dirname, "../docs/assets/js");

function context() {
    const sandbox = vm.createContext({
        URL,
        window: {},
        document$: { subscribe() {} },
        document: {
            addEventListener() {},
            currentScript: { src: "https://example.com/community-plugins/assets/js/dataLoader.js" },
        },
    });
    vm.runInContext(fs.readFileSync(path.join(scripts, "dataLoader.js"), "utf8"), sandbox);
    return sandbox;
}

function render(plugin) {
    const sandbox = context();
    sandbox.plugin = plugin;
    return vm.runInContext("renderPluginCompatibility(plugin)", sandbox);
}

test("stable, prerelease, and unknown requirements are explicit", () => {
    const plugin = { manifest: { required_rhapi_version: "1.7" } };
    assert.match(render(plugin), /Requires RHAPI 1\.7; minimum RotorHazard version unknown/);
    plugin.compatibility = { status: "stable", minimum_version: "4.5.1" };
    assert.match(render(plugin), /Requires RotorHazard 4\.5\.1 or newer/);
    assert.match(render(plugin), /Required API: 1\.7/);
    assert.match(render(plugin), /plugin-compatibility-value">4\.5\.1\+<\/span>/);
    assert.match(render(plugin), /<button type="button" class="plugin-compatibility /);
    assert.match(render(plugin), /aria-haspopup="dialog"/);
    assert.doesNotMatch(render(plugin), /title=/);
    assert.doesNotMatch(render(plugin), /<small>|>About requirements<|>Required API:/);
    plugin.compatibility = { status: "prerelease", minimum_version: "4.6.0-beta.2" };
    assert.match(render(plugin), /Requires RotorHazard 4\.6\.0-beta\.2 \(prerelease\)/);
    assert.match(render(plugin), /plugin-compatibility-status">Prerelease<\/span>/);
    assert.match(render({}), /Minimum RotorHazard version unknown/);
});

test("RaceGOW-style requirements show the known API when no release is mapped", () => {
    const html = render({
        manifest: { required_rhapi_version: "1.13" },
        compatibility: { status: "unknown", minimum_version: null },
    });
    assert.match(html, /plugin-compatibility-label">Requires RHAPI<\/span>/);
    assert.match(html, /plugin-compatibility-value">1\.13<\/span>/);
    assert.match(html, /data-api="1\.13"/);
    assert.match(html, /data-minimum="Not mapped"/);
    assert.match(html, /No matching release is recorded in the catalog yet/);
    assert.doesNotMatch(html, /plugin-compatibility-value">Unknown/);
});

test("malformed metadata is not inserted into requirement HTML", () => {
    const result = render({
        manifest: { required_rhapi_version: '<img src=x onerror="alert(1)">' },
        compatibility: { status: "stable", minimum_version: '<script>alert(1)</script>' },
    });
    assert.doesNotMatch(result, /<img|<script/);
    assert.match(result, /Minimum RotorHazard version unknown/);
});

test("requirements use a modal trigger without inline disclosures", () => {
    assert.match(render({}), /<button type="button" class="plugin-compatibility /);
    assert.doesNotMatch(render({}), /<details|<summary|plugin-compatibility-panel/);
});

for (const script of ["homepage.js", "plugins.js"]) {
    test(`${script} includes the requirement in its cards`, () => {
        const sandbox = context();
        sandbox.document.createElement = () => ({ setAttribute() {}, querySelector() { return null; } });
        sandbox.document.addEventListener = () => {};
        sandbox.window.addEventListener = () => {};
        sandbox.plugin = {
            manifest: { name: "Example", version: "1.0.0", required_rhapi_version: "1.2" },
            compatibility: { status: "stable", minimum_version: "4.2.0" },
            repository: "owner/repo",
            categories: [],
        };
        let rendered;
        sandbox.container = { appendChild(card) { rendered = card; } };
        vm.runInContext(fs.readFileSync(path.join(scripts, script), "utf8"), sandbox);
        vm.runInContext("renderPluginCard(plugin, container)", sandbox);
        assert.match(rendered.innerHTML, /Requires RotorHazard 4\.2\.0 or newer/);
        assert.ok(rendered.innerHTML.indexOf('class="plugin-compatibility ')
            > rendered.innerHTML.indexOf('class="plugin-footer"'));
        assert.match(rendered.innerHTML, /<dl class="plugin-metadata">/);
        assert.match(rendered.innerHTML, /<h2><a href="https:\/\/github.com\/owner\/repo"/);
        const opened = [];
        sandbox.window.open = (...args) => opened.push(args);
        rendered.onclick({ target: { closest: selector => selector === "a, button" ? {} : null } });
        assert.equal(opened.length, 0, "opening requirement details must not open GitHub");
        rendered.onclick({ target: { closest: () => null } });
        assert.equal(opened.length, 1);
    });
}

test("development evidence shows a build requirement and immutable source", () => {
    const source = `https://github.com/RotorHazard/RotorHazard/blob/${"a".repeat(40)}/src/server/RHAPI.py`;
    const plugin = {
        manifest: { required_rhapi_version: "1.13" },
        compatibility: { status: "development", minimum_version: null, source },
    };
    const html = render(plugin);
    assert.match(html, /plugin-compatibility-value">Development build<\/span>/);
    assert.match(html, /data-state="development"/);
    assert.match(html, /data-api="1\.13"/);
    assert.match(html, /its API can still change/);
    assert.ok(html.includes(`data-source="${source}"`));
    assert.doesNotMatch(html, /4\.6|Unknown|Not mapped/);
    plugin.compatibility.source = 'javascript:alert(1)" onclick="alert(1)';
    assert.match(render(plugin), /data-source=""/);
    assert.doesNotMatch(render(plugin), /javascript:|onclick=/);
});

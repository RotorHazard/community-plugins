const PLUGIN_API_URL = "https://rhcp.hazardcreative.com/v1/plugin/data.json";
const CATEGORIES_API_URL = "https://rhcp.hazardcreative.com/v1/plugin/categories.json";
const CACHE_KEY = "pluginDataCache_v2";
const CACHE_TS_KEY = "pluginDataCache_v2_ts";
const CACHE_TTL_MS = 5 * 60 * 1000; // 5 minuten

/** Render the generator's requirement without guessing a RotorHazard release. */
function renderPluginCompatibility(plugin) {
    const requirement = plugin.manifest?.required_rhapi_version;
    const api = typeof requirement === "string" && /^\d+\.\d+$/.test(requirement)
        ? requirement : null;
    const compatibility = plugin.compatibility;
    const version = compatibility?.minimum_version;
    const knownRelease = typeof version === "string"
        && /^\d+\.\d+\.\d+(?:-[\w.-]+)?$/.test(version)
        && ["stable", "prerelease"].includes(compatibility.status);
    const development = api && compatibility?.status === "development";
    const source = typeof compatibility?.source === "string"
        && /^https:\/\/github\.com\/RotorHazard\/RotorHazard\/blob\/[0-9a-f]{40}\/src\/server\/RHAPI\.py$/.test(compatibility.source)
        ? compatibility.source : "";
    let label = api ? "Requires RHAPI" : "Requires RotorHazard";
    let value = api || "Unknown";
    let description = api
        ? `Requires RHAPI ${api}; minimum RotorHazard version unknown. No matching release is recorded in the catalog yet.`
        : "Minimum RotorHazard version unknown.";
    let state = "unknown";
    if (knownRelease) {
        label = "Requires RotorHazard";
        state = compatibility.status;
        value = `${version}${state === "stable" ? "+" : ""}`;
        description = state === "prerelease"
            ? `Requires RotorHazard ${version} (prerelease)`
            : `Requires RotorHazard ${version} or newer`;
        description += api ? `. Required API: ${api}.` : ".";
    }
    if (development) {
        state = "development";
        label = "Requires RotorHazard";
        value = "Development build";
        description = `RHAPI ${api} is observed on the official development branch. No matching stable release or prerelease is known in the catalog. A development build is required; its API can still change.`;
    }
    return `<button type="button" class="plugin-compatibility plugin-compatibility--${state}"
        aria-haspopup="dialog" aria-label="View requirements: ${label} ${value}"
        data-requirement="${description}" data-api="${api || ""}"
        data-minimum="${development ? "Development build" : knownRelease ? value : api ? "Not mapped" : "Unknown"}" data-state="${state}" data-source="${source}">
        <span class="plugin-compatibility-label">${label}</span>
        <span class="plugin-compatibility-value">${value}</span>
        ${state === "prerelease" ? '<span class="plugin-compatibility-status">Prerelease</span>' : ""}
        <span class="plugin-compatibility-action" aria-hidden="true">Info</span>
    </button>`;
}

/** One shared native modal keeps the grid still and supports keyboard focus. */
function openPluginRequirements(trigger) {
    let dialog = document.getElementById("plugin-requirements-dialog");
    if (!dialog) {
        dialog = document.createElement("dialog");
        dialog.id = "plugin-requirements-dialog";
        dialog.className = "plugin-requirements-dialog";
        dialog.setAttribute("aria-labelledby", "plugin-requirements-title");
        dialog.setAttribute("aria-describedby", "plugin-requirements-description");
        dialog.innerHTML = `
            <button type="button" class="requirements-dialog-handle" aria-label="Close requirements"><span></span></button>
            <div class="requirements-dialog-header">
                <div>
                    <h2 id="plugin-requirements-title">RotorHazard requirements</h2>
                    <p class="requirements-dialog-plugin"></p>
                </div>
                <form method="dialog"><button class="requirements-dialog-close" aria-label="Close requirements"><span class="requirements-dialog-close-icon" aria-hidden="true"></span></button></form>
            </div>
            <div class="requirements-dialog-body">
                <div class="requirements-dialog-minimum">
                    <span>Minimum RotorHazard version</span>
                    <strong></strong>
                </div>
                <dl class="requirements-dialog-api"><dt>Required RHAPI</dt><dd></dd></dl>
                <p id="plugin-requirements-description"></p>
                <a class="requirements-dialog-source" hidden>View development snapshot</a>
                <p class="requirements-dialog-note">Based on the plugin author's declared API requirement. Additional software or hardware requirements may apply.</p>
            </div>
            <div class="requirements-dialog-footer">
                <a>How version requirements work</a>
                <form method="dialog"><button class="requirements-dialog-done">Got it</button></form>
            </div>`;
        dialog.querySelector(".requirements-dialog-footer a").href = new URL(
            "faq/general/#plugin-version-requirements", PLUGIN_DOCS_ROOT
        ).href;
        dialog.querySelector(".requirements-dialog-footer a").addEventListener("click", () => dialog.close());
        const handle = dialog.querySelector(".requirements-dialog-handle");
        let dragStart = null;
        handle.addEventListener("click", () => dialog.close());
        handle.addEventListener("pointerdown", event => {
            dragStart = event.clientY;
            handle.setPointerCapture(event.pointerId);
        });
        handle.addEventListener("pointerup", event => {
            if (dragStart !== null && event.clientY - dragStart > 60) dialog.close();
            dragStart = null;
        });
        handle.addEventListener("pointercancel", () => { dragStart = null; });
        dialog.addEventListener("keydown", event => {
            if (event.key !== "Tab") return;
            const controls = [...dialog.querySelectorAll("button, a[href]")]
                .filter(control => control.getClientRects().length > 0);
            const first = controls[0];
            const last = controls[controls.length - 1];
            if (event.shiftKey && document.activeElement === first) {
                event.preventDefault();
                last.focus();
            } else if (!event.shiftKey && document.activeElement === last) {
                event.preventDefault();
                first.focus();
            }
        });
        dialog.addEventListener("click", event => {
            if (event.target !== dialog) return;
            const bounds = dialog.getBoundingClientRect();
            if (event.clientX < bounds.left || event.clientX > bounds.right
                || event.clientY < bounds.top || event.clientY > bounds.bottom) dialog.close();
        });
        dialog.addEventListener("close", () => {
            if (dialog.returnFocusTo?.isConnected) dialog.returnFocusTo.focus({ preventScroll: true });
            dialog.returnFocusTo = null;
        });
        document.body.appendChild(dialog);
    }
    const card = trigger.closest(".plugin-card");
    dialog.querySelector(".requirements-dialog-plugin").textContent = card.querySelector("h2").textContent;
    const sourceLink = dialog.querySelector(".requirements-dialog-source");
    const developmentSource = trigger.dataset.state === "development" && trigger.dataset.source;
    sourceLink.hidden = !developmentSource;
    if (developmentSource) sourceLink.href = developmentSource;
    else sourceLink.removeAttribute("href");
    dialog.querySelector(".requirements-dialog-minimum span").textContent = trigger.dataset.state === "development"
        ? "Required RotorHazard build" : "Minimum RotorHazard version";
    dialog.querySelector(".requirements-dialog-minimum strong").textContent = trigger.dataset.minimum;
    dialog.querySelector(".requirements-dialog-api dd").textContent = trigger.dataset.api || "Not specified";
    dialog.querySelector("#plugin-requirements-description").textContent = trigger.dataset.state === "stable"
        ? "This is the earliest stable RotorHazard release that meets this plugin's API requirement."
        : trigger.dataset.state === "prerelease"
            ? "This requirement currently needs a prerelease of RotorHazard."
            : trigger.dataset.requirement;
    dialog.querySelector(".requirements-dialog-minimum").dataset.state = trigger.dataset.state;
    dialog.returnFocusTo = trigger;
    if (!dialog.open) {
        const scrollbarGap = window.innerWidth - document.documentElement.clientWidth;
        document.documentElement.style.setProperty("--requirements-scrollbar-gap", `${scrollbarGap}px`);
        dialog.showModal();
    }
}

document.addEventListener("click", event => {
    const trigger = event.target.closest(".plugin-compatibility[data-requirement]");
    if (trigger) openPluginRequirements(trigger);
});

// Resolve from the script URL so links work on both home and database pages.
const PLUGIN_DOCS_ROOT = new URL("../../", document.currentScript.src);

/**
 * Fetches and combines plugin data with category mappings.
 */
async function fetchPluginData(onUpdate = null, forceRefresh = false) {
    const now = Date.now();
    const cachedRaw = localStorage.getItem(CACHE_KEY);
    const cachedTs = parseInt(localStorage.getItem(CACHE_TS_KEY), 10);

    const isFresh = cachedRaw && cachedTs && (now - cachedTs < CACHE_TTL_MS);

    if (!forceRefresh && isFresh) {
        try {
            const cached = JSON.parse(cachedRaw);
            window.pluginData = cached;
            if (typeof onUpdate === "function") onUpdate(cached);
            return cached;
        } catch (e) {
            console.warn("⚠️ Cache corrupted, refetching...", e);
        }
    }

    try {
        const [pluginJson, categoryJson] = await Promise.all([
            fetch(PLUGIN_API_URL).then(res => res.ok ? res.json() : Promise.reject(new Error(`Plugin fetch failed: ${res.status}`))),
            fetch(CATEGORIES_API_URL).then(res => res.ok ? res.json() : Promise.reject(new Error(`Category fetch failed: ${res.status}`))),
        ]);

        const repoToCategories = {};
        for (const [category, repos] of Object.entries(categoryJson)) {
            for (const repo of repos) {
                // Use lowercase as key for case-insensitive matching
                const repoLower = repo.toLowerCase();
                if (!repoToCategories[repoLower]) {
                    repoToCategories[repoLower] = [];
                }
                repoToCategories[repoLower].push(category);
            }
        }

        const plugins = Object.values(pluginJson).map(plugin => ({
            ...plugin,
            categories: repoToCategories[plugin.repository.toLowerCase()] || [],
        }));

        localStorage.setItem(CACHE_KEY, JSON.stringify(plugins));
        localStorage.setItem(CACHE_TS_KEY, now.toString());
        window.pluginData = plugins;
        if (typeof onUpdate === "function") onUpdate(plugins);
        return plugins;
    } catch (error) {
        console.error("❌ Failed to fetch plugin data:", error);

        // fallback: serve stale cache if possible
        if (cachedRaw) {
            try {
                const fallback = JSON.parse(cachedRaw);
                console.warn("⚠️ Using stale cache");
                window.pluginData = fallback;
                if (typeof onUpdate === "function") onUpdate(fallback);
                return fallback;
            } catch {
                // corrupted fallback
            }
        }

        window.pluginData = [];
        if (typeof onUpdate === "function") onUpdate([]);
        return [];
    }
}

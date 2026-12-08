---
title: General Questions
description: General questions about RotorHazard plugins
---

# General Questions

## What is a RotorHazard plugin?

A RotorHazard plugin is a modular extension that adds new functionality to the RotorHazard timing system. Plugins can add features like custom race formats, LED control, voice callouts, data export capabilities, and much more.

## How do I install a plugin?

Plugins from the community database can be installed directly through the RotorHazard web interface (UI):

1. Navigate to the **Settings** page in RotorHazard
2. Go to the **Plugins** section
3. Click **Browse Community Plugins** to see the available plugins
4. Click **Install** and restart RotorHazard when prompted

## Are plugins safe to use?

All plugins in the community database are open source and publicly available on GitHub. The code can be reviewed by anyone. However, always review the plugin's code and release notes before installing, especially for critical race events.

## Plugin version requirements

Each plugin card shows the minimum RotorHazard version derived from the plugin author's declared RHAPI requirement. This applies to the plugin version shown on the card; older plugin releases can have different requirements.

The database checks official RotorHazard release tags every two hours and reads the API version from each release. It selects the earliest stable release that provides the required API within the same supported API major version. If only a prerelease is known to satisfy the requirement, the card explicitly labels it as a prerelease.

This is an API requirement, not a guarantee that every later RotorHazard release has been tested. Python dependencies, hardware requirements, and other restrictions may also apply; check the plugin's documentation. A future API major version needs a compatibility review before it is used for these calculations.

If no published stable release or prerelease meets the requirement, the database also checks the official RotorHazard development branch. When the API is observed there, the card shows **Development build**. Open the requirement dialog to see the required API and a link to the exact source snapshot. Development APIs can change, and this does not establish a future RotorHazard release number. Once a matching release is published, the next successful database refresh updates the requirement automatically.

If the requirement is missing, invalid, or cannot be matched to a known release, the minimum version is shown as unknown. If the declared API version is known but cannot be matched, the card shows that API requirement (for example, **Requires RHAPI 1.13**) and the dialog explains that the RotorHazard release has not been mapped. During a temporary GitHub outage, the generator keeps the last successfully read release information.

## Can I use multiple plugins at the same time?

Yes! RotorHazard supports running multiple plugins simultaneously. However, be aware that some plugins might conflict with each other if they modify the same functionality.

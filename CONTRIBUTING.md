# Contributing

[简体中文](CONTRIBUTING.zh-CN.md) · [Setup](FAQ.md#installation)

For a bug, include the version, Windows and iOS versions, connection type, interface, reproduction steps and expected result. Use a public example or synthetic coordinates. Remove device names, IDs, IP addresses, keys, logs with locations and personal tracks. [Report sensitive issues privately](SECURITY.md).

## Local checks

In a source checkout with the project virtual environment installed, run

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
git diff --check
```

For the optional browser suite, use Chrome and Node.js with the `playwright` package available to Node. Run `.\.venv\Scripts\python.exe -m tests.browser_server` from the repository root. It launches headless Chrome, an ephemeral loopback server, simulated device channels and a temporary library. No map key or phone is required. The automatic discovery check waits for a real timer.

Keep changes focused and add a regression test. Web assets are in `trackplayer_assets`. Maintain both languages in `locales.json` and `python.json`. Keep machine-facing errors and existing preset labels compatible. Test keyboard interaction, both themes and both languages for UI changes. Attach sanitized screenshots and distinguish simulated checks from hardware checks.

Use the existing GPL-3.0-or-later license for contributions. Preserve third-party notices.

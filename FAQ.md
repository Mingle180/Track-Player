# Track Player FAQ

[Home](README.md) · [简体中文](FAQ.zh-CN.md)

<a id="installation"></a>
## Installation, upgrades and removal

**Which version do I have?** Check the version in Settings → General, or run `.\.venv\Scripts\python.exe -m pip show track-player`. The instructions here target the 0.12.0 checkout. The GitHub default branch and a release ZIP may differ. Check the source version in `pyproject.toml`. This project is distributed from source.

**Can I install manually?** In the extracted project folder, open PowerShell. For a new installation use the following commands. If the folder already has a project environment, skip the first command.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\trackplayer-web.exe --reuse
```

- If `py` is missing, try `python --version`. Substitute `python` for `py -3` if the version is 3.10+. For missing Tk, install the Tcl/Tk option in Python for Windows. The web app works independently of Tk.
- Setup checks an existing environment without reinstalling it. For an incomplete installation verify you are in the correct folder, check the network, then run the pip command above. Use `-m pip check` to check dependencies. You do not need to activate a PowerShell environment.
- To upgrade, stop simulation, check Maps, then press Ctrl+C in the server window. Back up `%USERPROFILE%\.trackplayer`. Extract the new version in a new folder and run Setup there. For a Git checkout, preserve local changes before updating, then rerun the pip command. Keep the same browser profile and port for drafts.
- To uninstall, close Track Player and remove its dedicated application folder only after backing up any files you added. Removing the project environment leaves the separate user folder and browser storage intact.
- If port 8799 is busy, stop the old server or run `.\.venv\Scripts\trackplayer-web.exe --port 8801`. Closing a browser tab leaves the service running. The launcher reopens a compatible instance.

<a id="connection"></a>
## Connection

**No phone detected?** Make sure Apple Mobile Device Service is running. Use a data-capable USB cable, unlock the phone and accept the trust prompt. Enable Developer Mode in Settings → Privacy & Security and confirm the restart. Refresh the device list. Try USB first. This release targets iOS 17.4+ through [pymobiledevice3](https://github.com/doronz88/pymobiledevice3). Check upstream compatibility before using older iOS versions.

**How do I switch to Wi-Fi?** With the intended trusted phone selected over USB, open Connection settings → Enable Wi-Fi and confirm. Connect both devices to the same LAN. Unplug USB and refresh. If discovery fails, enter the phone's local IPv4 address in Device settings. The last successful address is checked against the paired device. Reconnect by USB if the address changes or pairing fails. USB is preferred for the same phone.

**Why is discovery paused?** Choose 15 seconds, 30 seconds or manual in Device settings. Automatic scans wait while the tab is hidden, a menu or settings is open, or a session is active. They cannot start playback, change Wi-Fi settings or clear simulation. Multiple sessions cannot control the same device concurrently.

**Did GPS recover?** Stop sends a request to the device. If clearing is pending, reconnect the same device and use Clear simulation, then check Maps. Keep the device out of location-dependent tasks until you have verified its position. Pausing, closing a tab and reaching the endpoint do not clear simulation.

## Controls, coordinates and scripts

- **Alt+P** plays, pauses or resumes. **Alt+S** stops. **Alt+R** stops an active session or sends a clear request when idle. In drawing mode Ctrl+Z undoes a point. Escape leaves the current menu or map tool.
- Standard GPX uses WGS-84. Select GCJ-02 in Advanced only for a source already in that coordinate system. The map layer is independent. A rate multiplier needs timestamps on every point. If a preview exceeds one million samples, reduce repeats or increase speed.
- In [a JSON script](examples/legs_demo.json), each move ends at an increasing cumulative `to_m` distance with `speed` in m/s. A stay uses whole `seconds`, optional `jitter` in meters and optional integer `seed`. The last move determines the route extent. Trim keeps stops at either boundary and lists excluded stops. Saving a range creates a separate WGS-84 GPX.
- Run one example at a time on your test device. For multiple phones add `--udid <UDID>` to the action. For trusted Wi-Fi add `--wifi-host <IP>` to devices, play or clear. In interactive playback, press Enter to stop or type p and Enter to pause/resume.

```powershell
.\.venv\Scripts\trackplayer.exe --lang en devices
.\.venv\Scripts\trackplayer.exe play examples/Embarcadero.geojson --preset Run --duration 30
.\.venv\Scripts\trackplayer.exe play examples/pku54_loop.gpx --script examples/legs_demo.json
.\.venv\Scripts\trackplayer.exe clear
.\.venv\Scripts\trackplayer-gui.exe --lang zh-CN
```

**How do I set defaults?** Merge desired keys into `%USERPROFILE%\.trackplayer\config.json`. A preset list replaces the defaults. Legacy Chinese preset names work. Custom labels take precedence over aliases. For the CLI and Tk, a leading `--lang` overrides `TRACKPLAYER_LANG`, then configuration, then OS detection. The web app remembers Settings → General → Language separately and initially uses the browser language.

```json
{
  "language": "en",
  "speed_presets": [{"label": "Walk", "kmh": 5}, {"label": "Run", "kmh": 10}],
  "default_speed_mps": 3.0,
  "default_scale": 2.0,
  "default_repeat": 1,
  "state_save_interval_s": 5
}
```

<a id="privacy"></a>
## Storage, drafts and maps

- Library files, scripts and coordinates live under `.trackplayer/tracks`. Use **Save track** for a new entry. **Update track** writes settings and segments to the current entry after confirmation. Deletion is permanent. Select all targets the filtered list. Check the total across filters. Failed deletions remain selected for retry.
- The last position, connection address and clear status can persist under `.trackplayer`, including `state.json` and `wifi.json`. Treat the folder and logs as private.
- One latest draft per browser origin is stored in IndexedDB after a brief delay. A new edit can replace it. Resume imports a separate copy without starting playback. Save important work in the library. To discard, use the draft banner or General settings. Discarding during an edit also turns off autosave. Private browsing, clearing site data, changing port or changing browser profile can make drafts unavailable.
- Offline mode uses a local grid. Online maps send tile requests for the viewport. Choose Satellite to enter your own MapTiler key. Remove it in the same panel. Keys are stored locally in the browser and sent to MapTiler for tile requests. A failed satellite layer falls back to street tiles or the grid.

For reproducible issues see [Contributing](CONTRIBUTING.md). Use the [security policy](SECURITY.md) for sensitive reports.

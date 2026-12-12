# <img src="trackplayer_assets/logo.svg" width="36" alt=""> Track Player

**Replay a GPX, KML or GeoJSON route on an iPhone from Windows.** Test how your app draws a route, handles a stop or records a trip. No Mac, jailbreak or app changes required.

**English** · [简体中文](README.zh-CN.md)　|　Windows 10/11 · Python 3.10+ · [GPL-3.0-or-later](LICENSE)

[![Windows tests](https://github.com/Mingle180/Track-Player/actions/workflows/windows.yml/badge.svg?branch=master)](https://github.com/Mingle180/Track-Player/actions/workflows/windows.yml)　**[Download 0.12.0 preview (source ZIP)](https://github.com/Mingle180/Track-Player/archive/refs/heads/master.zip)**

![Track Player showing an Embarcadero GeoJSON track, speed controls and a street map](docs/web-012-map-en.png)

*Demo device and a [synthetic San Francisco waterfront track](examples/Embarcadero.geojson). Map © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).*

## Try the map first

You can import, draw, trim and save tracks without connecting a phone. The map workspace runs locally in your browser. These instructions cover the 0.12.0 source tree.

1. Install [Python for Windows](https://www.python.org/downloads/windows/) with the Python launcher and pip. Use Python 3.10 or newer.
2. Choose **Code → Download ZIP** on [GitHub](https://github.com/Mingle180/Track-Player), then extract the entire folder somewhere writable. Check that it contains `Setup Track Player.cmd`.
3. Double-click **Setup Track Player.cmd**. It creates a project-local `.venv` and uses pip to install the project and dependencies. The first install needs internet access. An existing environment is checked and left in place.
4. Double-click **Start Track Player.cmd**. Keep the terminal open. The browser opens [the local workspace](http://127.0.0.1:8799/). Use the same launcher next time.
5. Click **Choose track** and open `examples/Embarcadero.geojson`. Try **Trim**, drag a handle and select **Save as new**. The source file stays intact.

Missing a launcher, using an older release or prefer a terminal? See [installation and upgrades](FAQ.md#installation).

## Connect an iPhone

Install [iTunes for Windows](https://www.apple.com/itunes/) with Apple Mobile Device Support. Target iOS 17.4+ with Developer Mode enabled. Unlock the phone, connect it over USB and trust the computer. Select the intended device if several appear. [Wi-Fi setup and troubleshooting](FAQ.md#connection).

**Simulation changes the location seen by apps across the device.** Use a test device you control. Select a speed and click **Play**. Pause holds the current point. At the end, Track Player holds the last point until you stop or a time limit expires. Click **Stop**, then verify your location in Maps. If clearing is pending, reconnect the same phone and click **Clear simulation**. A sent command alone cannot confirm GPS recovery.

## Build a repeatable test

| Task | In the workspace |
| --- | --- |
| Replay a recorded trip | Open GPX, KML or GeoJSON. Choose a preset, a fixed speed or a multiplier for timestamped tracks. |
| Test a stop | Turn on **Segments & stops**. Add a move, a stop and a move to the end. Click a segment to locate it. |
| Repeat a tricky section | Use **Trim → Play range**. Set repeats, input coordinates and a time limit under **Advanced**. |
| Work offline | Choose **Offline** to replace online tiles with a local grid. Leaflet ships with the app. |
| Come back later | Resume the latest browser draft or save named entries in **Library**. Use Shift to select a range in selection mode. |

![Range preview with draggable endpoints and a stop in the dark workspace](docs/web-012-trim-en.png)

*Simulated device. [See playback in progress](docs/web-012-play-en.png) · [Segment editor](docs/web-012-legs-zh.png) · [Library](docs/web-012-library-zh.png)*

## Scope and privacy

- GPS coordinates only. Steps, motion sensors and other hardware signals are outside the simulation. Earlier iOS versions and iPad compatibility are unverified in this release.
- The local server listens on loopback. Tracks, last coordinates and connection details may persist under `%USERPROFILE%\.trackplayer`. Drafts, preferences and optional MapTiler keys stay in the browser profile. Use a private Windows account and a trusted browser profile.
- Online maps request tiles for the visible area from OpenStreetMap, AMap or MapTiler. Satellite imagery needs your own key. See [map and data settings](FAQ.md#privacy).

## Documentation

[FAQ and CLI examples](FAQ.md) · [Changes](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Report a security concern](SECURITY.md)

Track Player uses [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) and [Leaflet](trackplayer_assets/leaflet/LICENSE). Distributed under [GPL-3.0-or-later](LICENSE). Use only for authorized testing and route playback.

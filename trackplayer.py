#!/usr/bin/env python3
"""Track Player — one-command iPhone GPS track simulation on Windows.

Wraps trackprep (preprocessing) + pymobiledevice3 (DVT LocationSimulation):
prepares a GPX/KML/GeoJSON track, auto-detects the device, plays it over a
persistent DVT location channel that is held open for the whole session, and
automatically sends the stop-simulation command on exit (ENTER / Ctrl+C /
--duration / error). While playing, the current coordinate is re-asserted on a keep-alive
interval to resist iOS fusion-location snap-back; after the track ends the last
position is held until stopped. Playback can be paused (position frozen and
held, duration clock frozen) and resumed from the paused point.

The UI-agnostic core is play_track(); the CLI (cmd_play/clear/devices) and the
Tkinter GUI (trackplayer_gui) are thin wrappers around it.

This module imports pymobiledevice3 (GPL-3.0) directly to hold the location
channel open, so Track Player as a whole is distributed under GPL-3.0. Device
listing still shells out to the pymobiledevice3 CLI — a fast, tunnel-free query.
"""

import argparse
import asyncio
import json
import logging
import subprocess
import sys
import threading
from contextlib import AsyncExitStack, asynccontextmanager
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path

import trackprep
import trackplayer_config as config
import trackplayer_store as store
import trackplayer_i18n as i18n
from trackplayer_i18n import tr

PMD = [sys.executable, '-m', 'pymobiledevice3']
WIFI_NETWORKS = tuple(IPv4Network(cidr) for cidr in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))


def run_pmd(args, **kw):
    return subprocess.run(PMD + args, **kw)


def _mux_devices(*options):
    try:
        r = run_pmd(['usbmux', 'list', *options], capture_output=True, text=True, timeout=7)
    except subprocess.TimeoutExpired:
        raise RuntimeError('error: timed out querying Apple Mobile Device Service') from None
    if r.returncode != 0:
        raise RuntimeError('error: cannot list devices (is iTunes / Apple Mobile Device Support running?):\n'
                           + (r.stderr or r.stdout).strip())
    try:
        devices = json.loads(r.stdout)
        if not isinstance(devices, list):
            raise ValueError
        return devices
    except ValueError:
        raise RuntimeError('error: unexpected `usbmux list` output') from None


_device_key = store.device_key


def list_devices():
    try:
        rows = _mux_devices()
    except RuntimeError as mixed_error:
        # A stale Wi-Fi entry can fail when usbmux enumerates its Lockdown details.
        rows = _mux_devices('--usb')
        if not rows:
            raise mixed_error
    devices = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('Identifier'), str) or not row['Identifier']:
            continue
        key = _device_key(row['Identifier'])
        if key not in devices or row.get('ConnectionType') == 'USB':
            devices[key] = row
    return list(devices.values())


def pick_device(udid):
    return _pick_device(list_devices(), udid)


def _pick_device(devs, udid):
    if udid is not None and not isinstance(udid, str):
        raise ValueError('device identifier must be a string')
    if not devs:
        raise RuntimeError('error: no iPhone detected. Connect by USB to configure Wi-Fi, or check the local network.')
    ids = [d['Identifier'] for d in devs]
    if udid:
        for device_id in ids:
            if _device_key(device_id) == _device_key(udid):
                return device_id
        raise RuntimeError(f'error: device {udid} not found. Connected: ' + ', '.join(ids))
    if len(devs) > 1:
        raise RuntimeError('error: multiple devices detected; pick one with --udid:\n'
                           + '\n'.join('  ' + d.get('Identifier', '?') + '  ' + d.get('DeviceName', '') for d in devs))
    return ids[0]


async def _enable_wifi(serial):
    from pymobiledevice3.lockdown import create_using_usbmux

    async with await create_using_usbmux(serial=serial, connection_type='USB', autopair=False) as device:
        if not device.paired:
            raise RuntimeError('error: unlock the iPhone and trust this computer over USB first')
        await device.set_enable_wifi_connections(True)
        if not await device.get_enable_wifi_connections():
            raise RuntimeError('error: the iPhone did not confirm Wi-Fi connections')


def enable_wifi(udid=None):
    """Enable network access for an iPhone already trusted over USB."""
    from pymobiledevice3.exceptions import PyMobileDevice3Exception

    connected = list_devices()
    devices = [row for row in connected if row.get('ConnectionType') == 'USB']
    if not devices or (udid and all(_device_key(row['Identifier']) != _device_key(udid) for row in devices)):
        raise RuntimeError('error: connect the selected iPhone by USB before enabling Wi-Fi')
    serial = _pick_device(devices, udid)
    try:
        asyncio.run(asyncio.wait_for(_enable_wifi(serial), timeout=10))
    except (PyMobileDevice3Exception, OSError) as e:
        raise RuntimeError('error: could not enable Wi-Fi on the iPhone: ' + (str(e).strip() or type(e).__name__)) from e


def connection_label(kind):
    return 'Wi-Fi' if kind == 'Network' else kind


class WifiConnectionError(RuntimeError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _wifi_address(host):
    if isinstance(host, str):
        try:
            address = IPv4Address(host.strip())
        except ValueError:
            pass
        else:
            if any(address in network for network in WIFI_NETWORKS):
                return str(address)
    raise ValueError('enter a private IPv4 address for the iPhone')


async def _wifi_lockdown(host, serial=None):
    host = _wifi_address(host)
    try:
        from pymobiledevice3.lockdown import create_using_mobdev2
    except ImportError as e:
        raise WifiConnectionError('error', 'update Track Player dependencies to connect by IP') from e

    device = await asyncio.wait_for(create_using_mobdev2(host), timeout=8)
    if not device.paired or not device.udid:
        await device.close()
        raise WifiConnectionError('pairing_failed', 'trust this computer over USB before connecting by IP')
    if serial and _device_key(device.udid) != _device_key(serial):
        await device.close()
        raise WifiConnectionError('device_changed', 'a different device is using this Wi-Fi address')
    return device


async def _wifi_device_info(host, serial):
    async with await _wifi_lockdown(host, serial) as device:
        values = device.all_values
        return {'Identifier': device.udid, 'DeviceName': values.get('DeviceName') or 'iPhone',
                'ProductType': values.get('ProductType', ''), 'ProductVersion': values.get('ProductVersion', ''),
                'ConnectionType': 'Network'}


def wifi_device(host, udid=None):
    """Verify and identify an already trusted iPhone at a local IPv4 address."""
    from pymobiledevice3.exceptions import NoDeviceConnectedError, NotPairedError, PyMobileDevice3Exception

    try:
        return asyncio.run(_wifi_device_info(host, udid))
    except NotPairedError as e:
        raise WifiConnectionError('pairing_failed', 'trust this computer over USB before connecting by IP') from e
    except (NoDeviceConnectedError, OSError, asyncio.TimeoutError) as e:
        raise WifiConnectionError('unreachable', 'iPhone address unreachable') from e
    except PyMobileDevice3Exception as e:
        raise WifiConnectionError('error', 'could not connect to a trusted iPhone at this IP') from e


# ---- persistent DVT location channel (imports pymobiledevice3; GPL-3.0) ----

class _LogForwarder(logging.Handler):
    """Forward pymobiledevice3 log records to the core's on_log callback."""

    def __init__(self, on_log):
        super().__init__(level=logging.INFO)
        self._on_log = on_log
        self.setFormatter(logging.Formatter('%(message)s'))

    def emit(self, record):
        try:
            self._on_log(record.getMessage())
        except Exception:
            pass


def _forward_pmd_logs(on_log):
    logger = logging.getLogger('pymobiledevice3')
    handler = _LogForwarder(on_log)
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    # DTX frame traffic is extremely chatty; keep it out of the UI log.
    logging.getLogger('pymobiledevice3.dtx').setLevel(logging.WARNING)
    return logger, handler


@asynccontextmanager
async def _location_channel(serial, *, wifi_host=None):
    """Open a no-root userspace tunnel + DVT channel and yield LocationSimulation.

    The tunnel and channel stay open for the whole ``async with`` block (the
    persistent channel); closing them drops the simulation. One userspace tunnel
    per process is supported, so callers run this sequentially.
    """
    from pymobiledevice3.remote.userspace_tunnel import UserspaceRsdTunnel
    from pymobiledevice3.services.dvt.instruments.dvt_provider import DvtProvider
    from pymobiledevice3.services.dvt.instruments.location_simulation import LocationSimulation

    async def wifi_provider():
        from pymobiledevice3.remote.tunnel_service import CoreDeviceTunnelProxy
        from pymobiledevice3.remote.userspace_tunnel import TunnelProvider

        device = await _wifi_lockdown(wifi_host, serial)
        try:
            service = await CoreDeviceTunnelProxy.create(device)
        except BaseException:
            await device.close()
            raise
        return TunnelProvider(service, device)

    tunnel = UserspaceRsdTunnel(provider_factory=wifi_provider) if wifi_host else UserspaceRsdTunnel(serial=serial)
    async with tunnel as rsd:
        async with DvtProvider(rsd) as dvt, LocationSimulation(dvt) as ls:
            yield ls


async def _restore_async(udid, *, wifi_host=None):
    options = {'wifi_host': wifi_host} if wifi_host else {}
    async with _location_channel(udid, **options) as ls:
        await ls.clear()


def _send_clear(udid, *, wifi_host=None, session_root=None):
    try:
        store.save_clear_status(udid, 'pending', root=session_root)
        asyncio.run(asyncio.wait_for(_restore_async(udid, wifi_host=wifi_host), timeout=12))
        store.save_clear_status(udid, 'sent', root=session_root)
    except Exception as e:
        print(i18n.localize('warning: location clear is pending; reconnect the iPhone and retry.') + '\n'
              + str(e).strip(), file=sys.stderr)
        return False
    return True


def restore(udid, *, wifi_host=None, session_root=None):
    """Send the stop command. True records dispatch, without reading iOS location."""
    if not udid:
        udid = wifi_device(wifi_host)['Identifier'] if wifi_host else pick_device(None)
    with store.device_session(udid, root=session_root):
        return _send_clear(udid, wifi_host=wifi_host, session_root=session_root)


async def _play_async(points, udid, duration, stop_event, on_log, keepalive, on_point=None,
                      pause_event=None, *, wifi_host=None, session_root=None, on_progress=None):
    loop = asyncio.get_running_loop()

    def stop_set():
        return stop_event is not None and stop_event.is_set()

    def paused():
        return pause_event is not None and pause_event.is_set()

    def stopped():
        if stop_set():
            return True
        # The --duration clock freezes while paused (pause_gate shifts `end`).
        if end is None or paused():
            return False
        return loop.time() >= end

    options = {'wifi_host': wifi_host} if wifi_host else {}
    from pymobiledevice3.exceptions import ConnectionTerminatedError

    class PlaybackStopped(Exception):
        """Stop or duration elapsed during a channel change."""

    async with AsyncExitStack() as channels:
        ls = await channels.enter_async_context(_location_channel(udid, **options))
        retried = False
        end = loop.time() + duration if duration else None
        last = None
        needs_clear = store.clear_status(udid, root=session_root) == 'pending'

        async def inject(lat, lon, *, holding=False):
            nonlocal ls, retried
            try:
                await asyncio.wait_for(ls.set(lat, lon), timeout=8)
                return
            except ConnectionTerminatedError:
                if not wifi_host or retried or stopped():
                    raise

            # Only one userspace tunnel may exist. Revalidate the original
            # serial at the original address before retrying this same sample.
            retried = True
            on_log('Wi-Fi channel closed. Reconnecting to the same iPhone once...')
            ls = None
            await channels.aclose()
            if stopped():
                raise PlaybackStopped
            ls = await asyncio.wait_for(
                channels.enter_async_context(_location_channel(udid, **options)), timeout=10)
            if not holding and paused():
                await pause_gate()
            if stopped():
                raise PlaybackStopped
            await asyncio.wait_for(ls.set(lat, lon), timeout=8)

        async def pause_gate():
            """Freeze track progression while paused, holding the current coordinate.

            Re-asserts the last position on the keep-alive interval so iOS fusion
            location cannot snap back during a pause. Returns the seconds spent
            paused so callers shift their own deadlines; `end` is shifted here.
            """
            nonlocal end
            if not paused():
                return 0.0
            t0 = loop.time()
            on_log('paused; holding current position (keep-alive)...')
            while paused() and not stop_set():
                if last is not None:
                    await inject(*last, holding=True)
                    if on_point is not None:
                        on_point(last[0], last[1])
                deadline = loop.time() + keepalive
                while loop.time() < deadline and paused() and not stop_set():
                    await asyncio.sleep(0.1)
            spent = loop.time() - t0
            if end is not None:
                end += spent
            if not stop_set():
                on_log('resumed.')
            return spent

        async def nap(seconds):
            # Sleep in small slices so stop/pause/duration react promptly.
            deadline = loop.time() + seconds
            while not stopped():
                deadline += await pause_gate()
                if stopped():
                    return
                remaining = deadline - loop.time()
                if remaining <= 0:
                    return
                await asyncio.sleep(min(0.1, remaining))

        try:
            prev_t = None
            for index, (lat, lon, t) in enumerate(points):
                if stopped():
                    break
                if prev_t is not None and t is not None:
                    dt = (t - prev_t).total_seconds()
                    if dt > 0:
                        await nap(dt)
                        if stopped():
                            break
                await pause_gate()
                if stopped():
                    break
                if not needs_clear:
                    store.save_clear_status(udid, 'pending', root=session_root)
                    needs_clear = True
                await inject(lat, lon)
                if on_progress is not None:
                    on_progress(index, points)
                on_log(f'set location to {lat:.6f} {lon:.6f}')
                if on_point is not None:
                    on_point(lat, lon)
                last = (lat, lon)
                prev_t = t
            # Track finished: hold the last position, re-asserting it on the
            # keep-alive interval until stopped (also resists snap-back at rest).
            if last is not None and not stopped():
                on_log(f'track finished; holding {last[0]:.6f} {last[1]:.6f} '
                       f'(keep-alive every {keepalive:g}s)...')
                while not stopped():
                    await inject(*last, holding=True)
                    if on_point is not None:
                        on_point(last[0], last[1])
                    await nap(keepalive)
        except PlaybackStopped:
            pass
        finally:
            # If reopening failed, play_track handles the pending clear.
            if needs_clear and ls is not None:
                on_log('sending stop-simulation command...')
                await asyncio.wait_for(ls.clear(), timeout=8)
                store.save_clear_status(udid, 'sent', root=session_root)
        return needs_clear and ls is not None


def play_track(input_path, *, speed=None, scale=None, repeat=1, from_gcj02=False,
               udid=None, duration=None, output=None, script=None,
               stop_event=None, on_log=None, notice=None, on_point=None, pause_event=None,
               wifi_host=None, session_root=None, on_progress=None):
    """Prepare a track, play it on the device, and stop simulation on exit.

    UI-agnostic core shared by the CLI, the GUI and the Web UI.
    - on_log(line): receives progress/log lines (CLI passes print; GUI passes a
      thread-safe marshaller). Defaults to a no-op.
    - stop_event: threading.Event; setting it stops playback early (GUI stop
      button / CLI ENTER). None plays until the track ends, then holds position
      until Ctrl+C.
    - pause_event: threading.Event; while set, track progression freezes and the
      current coordinate is held (keep-alive re-asserts resist snap-back). The
      --duration clock freezes too. Clearing it resumes from the paused point.
    - notice: optional line logged right after the track summary (CLI uses it
      for the "press ENTER / Ctrl+C" hint).
    - on_progress(index, points): zero-based sample after successful injection,
      excluding keep-alives. Treat the prepared points as read-only.
    - on_point(lat, lon): called with each injected WGS-84 coordinate (feeding,
      pause hold and keep-alive hold), for live map previews. Defaults to a no-op.
    - script: optional movement-script leg list (per-leg speeds + stay points);
      compiled by trackprep and mutually exclusive with speed/scale.
    Validation failures raise ValueError; device/prep failures raise RuntimeError
    (so the GUI can catch and show a dialog instead of exiting).
    Returns True if the stop-simulation command was sent.
    """
    if on_log is None:
        on_log = lambda line: None
    if speed is not None and speed <= 0:
        raise ValueError('error: --speed must be > 0')
    if scale is not None and scale <= 0:
        raise ValueError('error: --scale must be > 0')
    if repeat < 1:
        raise ValueError('error: --repeat must be >= 1')
    if duration is not None and duration <= 0:
        raise ValueError('error: --duration must be > 0')

    wifi_options = {}
    if wifi_host is not None:
        wifi_host = _wifi_address(wifi_host)
        udid = udid or wifi_device(wifi_host)['Identifier']
        wifi_options['wifi_host'] = wifi_host
    else:
        udid = pick_device(udid)
    try:
        points = trackprep.prepare(input_path, speed, scale, repeat, from_gcj02, script)
    except SystemExit as e:
        raise RuntimeError(str(e)) from None
    except trackprep.ET.ParseError as e:
        raise ValueError('invalid track file') from e

    if output:
        trackprep.write_gpx(output, points, Path(input_path).stem)
    dist = sum(trackprep.haversine(a[0], a[1], b[0], b[1]) for a, b in zip(points, points[1:]))
    dur = (points[-1][2] - points[0][2]).total_seconds()
    on_log(f'device {udid} | {len(points)} points | {dist / 1000:.2f} km | {dur:.0f} s track')
    if notice:
        on_log(notice)

    keepalive = float(config.load_config().get('keepalive_interval_s', 1.0))
    from pymobiledevice3.exceptions import PyMobileDevice3Exception
    with store.device_session(udid, root=session_root):
        logger, handler = _forward_pmd_logs(on_log)
        sent = False
        try:
            sent = asyncio.run(_play_async(points, udid, duration, stop_event, on_log, keepalive,
                                          on_point, pause_event, session_root=session_root,
                                          on_progress=on_progress, **wifi_options))
        except KeyboardInterrupt:
            pass
        except (PyMobileDevice3Exception, OSError, asyncio.TimeoutError) as e:
            raise RuntimeError('error: iPhone connection or location clear failed: '
                               + (str(e).strip() or type(e).__name__)) from e
        finally:
            logger.removeHandler(handler)
            if store.clear_status(udid, root=session_root) == 'pending':
                sent = _send_clear(udid, session_root=session_root, **wifi_options)
                if not sent:
                    on_log('warning: location clear is pending; reconnect the iPhone and retry.')
            if sent:
                on_log('done. stop-simulation command sent.')
        return sent


def cmd_play(args):
    speed = args.speed
    script = None
    if args.script:
        try:
            with open(args.script, encoding='utf-8') as f:
                script = json.load(f)
        except (OSError, ValueError) as e:
            sys.exit(tr('cli.scriptRead', path=args.script, reason=e))
        if not isinstance(script, list) or not script:
            sys.exit(tr('error.emptyScript'))
    if args.preset:
        preset = config.find_preset(args.preset)
        if preset is None:
            names = ', '.join(str(i18n.preset(p.get('label', ''))) for p in config.speed_presets())
            sys.exit(tr('cli.unknownPreset', name=args.preset, names=names))
        speed = config.preset_speed_mps(preset)

    interactive = not args.duration and sys.stdin.isatty()
    if args.duration:
        notice = tr('cli.timed', seconds=args.duration)
    elif interactive:
        notice = tr('cli.interactive')
    else:
        notice = tr('cli.ctrlC')

    stop_event = None
    pause_event = None
    if interactive:
        stop_event = threading.Event()
        pause_event = threading.Event()

        def watch_keys():
            while True:
                try:
                    line = input()
                except (EOFError, OSError):
                    break
                if line.strip().lower() in ('p', 'pause', 'resume'):
                    if pause_event.is_set():
                        pause_event.clear()
                    else:
                        pause_event.set()
                else:
                    break
            stop_event.set()
        threading.Thread(target=watch_keys, daemon=True).start()
    elif args.duration:
        stop_event = threading.Event()

    try:
        play_track(args.input, speed=speed, scale=args.scale, repeat=args.repeat,
                   from_gcj02=args.from_gcj02, udid=args.udid, duration=args.duration,
                   output=args.output, script=script, stop_event=stop_event, on_log=lambda line: print(i18n.localize(line)),
                   notice=notice, pause_event=pause_event, wifi_host=args.wifi_host)
    except (ValueError, RuntimeError) as e:
        sys.exit(str(e))


def cmd_clear(args):
    wifi_options = {}
    try:
        if args.wifi_host is not None:
            udid = wifi_device(args.wifi_host, args.udid)['Identifier']
            wifi_options['wifi_host'] = args.wifi_host
        else:
            udid = pick_device(args.udid)
    except (ValueError, RuntimeError) as e:
        sys.exit(str(e))
    try:
        sent = restore(udid, **wifi_options)
    except (OSError, RuntimeError) as e:
        sys.exit(str(e))
    if not sent:
        sys.exit(tr('error.stop'))
    print(tr('cli.stopSent'))


def cmd_devices(args):
    try:
        devs = [wifi_device(args.wifi_host)] if args.wifi_host is not None else list_devices()
    except (ValueError, RuntimeError) as e:
        sys.exit(str(e))
    if not devs:
        print(tr('cli.noDevice'))
        return
    for d in devs:
        print(f"{d.get('Identifier', '?')}  {d.get('DeviceName', '')}  "
              f"{d.get('ProductType', '')}  iOS {d.get('ProductVersion', '')}  {connection_label(d.get('ConnectionType', ''))}")


def cmd_wifi(args):
    try:
        enable_wifi(args.udid)
    except RuntimeError as e:
        sys.exit(str(e))
    print(tr('cli.wifiEnabled'))


def cmd_gui(args):
    import trackplayer_gui
    trackplayer_gui.main(configured=True)


def cmd_web(args):
    import trackplayer_web
    trackplayer_web.serve(port=args.port, open_browser=not args.no_open)


def main():
    ap = i18n.parser(
        prog='trackplayer',
        description='cli.description',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='cli.examples')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p = sub.add_parser('play', help=tr('cli.play'))
    p.add_argument('input', help=tr('cli.input'))
    p.add_argument('-o', '--output', help=tr('cli.output'))
    g = p.add_mutually_exclusive_group()
    g.add_argument('--speed', type=float, metavar='MPS', help=tr('cli.speed'))
    g.add_argument('--scale', type=float, metavar='X', help=tr('cli.scale'))
    g.add_argument('--preset', metavar='NAME', help=tr('cli.preset'))
    g.add_argument('--script', metavar='FILE', help=tr('cli.script'))
    p.add_argument('--repeat', type=int, default=1, metavar='N', help=tr('cli.repeat'))
    p.add_argument('--from-gcj02', action='store_true', help=tr('cli.from_gcj02'))
    p.add_argument('--udid', help=tr('cli.udid'))
    p.add_argument('--duration', type=float, metavar='SEC', help=tr('cli.duration'))
    p.set_defaults(func=cmd_play)

    c = sub.add_parser('clear', help=tr('cli.clear'))
    c.add_argument('--udid', help=tr('cli.udid'))
    c.set_defaults(func=cmd_clear)

    d = sub.add_parser('devices', help=tr('cli.devices'))
    d.set_defaults(func=cmd_devices)

    for command in (p, c, d):
        command.add_argument('--wifi-host', metavar='IP', help=tr('cli.wifi_host'))

    wifi = sub.add_parser('wifi', help=tr('cli.wifi'))
    wifi.add_argument('--udid', help=tr('cli.udid'))
    wifi.set_defaults(func=cmd_wifi)

    w = sub.add_parser('web', help=tr('cli.web'))
    w.add_argument('--port', type=int, default=8799, help=tr('cli.port'))
    w.add_argument('--no-open', action='store_true', help=tr('cli.no_open'))
    w.set_defaults(func=cmd_web)

    gu = sub.add_parser('gui', help=tr('cli.gui'))
    gu.set_defaults(func=cmd_gui)

    args = ap.parse_args()
    try:
        args.func(args)
    except (OSError, SystemExit) as exc:
        if isinstance(exc, SystemExit) and not isinstance(exc.code, str):
            raise
        sys.exit(i18n.localize(exc))


if __name__ == '__main__':
    main()

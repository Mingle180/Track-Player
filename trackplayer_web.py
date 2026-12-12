#!/usr/bin/env python3
"""Track Player Web UI — local map preview + playback control in the browser.

A stdlib-only local web server (http.server + Server-Sent Events) that serves a
Leaflet map with global or AMap tiles and drives the same play_track core as
the CLI and Tkinter GUI. Tracks and device playback use WGS-84, including when
the optional AMap layer applies its display projection.

Run with ``trackplayer web`` (binds 127.0.0.1 only). No third-party web framework
is required; the local service bundles and serves Leaflet.
"""

import json
import math
import os
import socket
import queue
import tempfile
import threading
import time
import uuid
import webbrowser
from datetime import datetime, timedelta
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from xml.etree.ElementTree import ParseError

import trackprep
import trackplayer as tp
import trackplayer_config as config
import trackplayer_store as store
import trackplayer_i18n as i18n
from trackplayer_i18n import tr

MAX_PREVIEW_POINTS = 2000
APP_ID = 'track-player-web'
LAUNCH_REVISION = 6
DEFAULT_PORT = 8799
LEAFLET_PREFIX = '/assets/leaflet/'
LEAFLET_TYPES = {
    'leaflet.css': 'text/css; charset=utf-8',
    'leaflet.js': 'application/javascript; charset=utf-8',
    'leaflet.js.map': 'application/json',
    **dict.fromkeys(('images/layers.png', 'images/layers-2x.png', 'images/marker-icon.png',
                     'images/marker-icon-2x.png', 'images/marker-shadow.png'), 'image/png'),
}


class _HTTPServer(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR lets a second process bind the same port and
    # silently split requests between instances (a play on one, stop on the
    # other leaves a hidden keep-alive holder). Refuse reuse there so a
    # duplicate instance fails fast with the friendly bind error instead.
    allow_reuse_address = os.name != 'nt'

    def server_bind(self):
        if os.name == 'nt':
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Hub:
    """Fan-out playback events to all connected SSE subscribers."""

    def __init__(self):
        self._subs = []
        self._lock = threading.Lock()

    def subscribe(self):
        q = queue.Queue()
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q):
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    def publish(self, event):
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            q.put(event)


class State:
    def __init__(self):
        self.hub = Hub()
        self.lock = threading.Lock()
        self.library_lock = threading.Lock()
        self.upload_path = None
        self.upload_name = None
        self.source_points = None
        self.source_id = None
        self.devices = []
        self.wifi_device = None
        self.wifi_status = None
        self.discovery = 'ok'
        self.last_discovery = None
        self.playing = False
        self.play_udid = None
        self.play_path = None
        self.session = None
        self.progress = None
        self.play_thread = None
        self.last_point = None
        self.last_wgs84 = None
        self.stop_event = None
        self.pause_event = None
        self.store_root = None
        default = config.DEFAULT_CONFIG['state_save_interval_s']
        try:
            interval = float(config.load_config().get('state_save_interval_s', default))
        except (TypeError, ValueError, OverflowError):
            interval = default
        self.save_interval = interval if math.isfinite(interval) and interval > 0 else default
        self._last_save = None

    def refresh_devices(self, *, automatic=False):
        if self.playing:
            return self.devices
        # Requests from multiple tabs share one result. Caller already holds state.lock.
        if automatic and self.last_discovery and time.monotonic() - self.last_discovery < 4:
            return self.devices
        self.discovery = 'ok'
        try:
            devices = _devices()
        except RuntimeError:
            self.discovery = 'unavailable'
            devices = []
        self._refresh_wifi(devices)
        if self.wifi_device is not None:
            key = tp._device_key(self.wifi_device['udid'])
            devices = [self.wifi_device] + [d for d in devices if tp._device_key(d['udid']) != key]
        self.last_discovery = time.monotonic()
        self.devices = devices
        return devices

    def _refresh_wifi(self, devices):
        saved = store.load_wifi(root=self.store_root)
        self.wifi_device = None
        self.wifi_status = None
        if saved is None:
            return
        host, udid = saved
        if any(d['connection'] == 'USB' and tp._device_key(d['udid']) == tp._device_key(udid) for d in devices):
            self.wifi_status = {'host': host, 'status': 'usb_preferred'}
            return
        try:
            device = tp.wifi_device(host, udid)
        except tp.WifiConnectionError as e:
            status = e.status
        except (ValueError, RuntimeError):
            status = 'error'
        else:
            self.wifi_device = dict(_device_info(device), wifi_host=host)
            status = 'ready'
        self.wifi_status = {'host': host, 'status': status}

    def playback_state(self):
        if not self.playing:
            return 'idle'
        if self.stop_event is not None and self.stop_event.is_set():
            return 'stopping'
        return 'paused' if self.pause_event is not None and self.pause_event.is_set() else 'playing'

    def snapshot(self):
        # Subscribe and take the initial snapshot under the same lock.
        return {'type': 'state', 'state': self.playback_state(),
                'session': self.session, 'progress': self.progress, 'source_id': self.source_id}

    def request_stop(self):
        if self.stop_event is not None and not self.stop_event.is_set():
            self.stop_event.set()
            self.hub.publish({'type': 'state', 'state': 'stopping'})

    def wifi_target(self, requested):
        device = self.wifi_device
        if device is not None and (requested is None or (
            isinstance(requested, str) and tp._device_key(requested) == tp._device_key(device['udid'])
        )):
            return device
        return None

    def source(self, path, from_gcj02):
        """Read-only vertices for this upload. Caller holds the state lock."""
        if not from_gcj02 and self.source_points is not None:
            return self.source_points
        return _parse_source(path, from_gcj02)

    def set_upload(self, path, name, points=None):
        with self.lock:
            old = self.upload_path
            self.upload_path = path
            self.upload_name = name
            self.source_points = points
            self.source_id = uuid.uuid4().hex
            if old != path and old != self.play_path:
                _remove_upload(old)
            return self.source_id

    def remember(self, lat, lon, *, wgs84=None):
        """Record the last injected GCJ-02 point; flush at most every save_interval."""
        with self.lock:
            self.last_point = (lat, lon)
            self.last_wgs84 = wgs84
            now = time.monotonic()
            if self._last_save is None or now - self._last_save >= self.save_interval:
                self._last_save = now
                self._flush_locked()

    def flush_last_point(self):
        with self.lock:
            self._flush_locked()

    def _flush_locked(self):
        if self.last_point is not None:
            try:
                store.save_last_point(*self.last_point, root=self.store_root, wgs84=self.last_wgs84)
            except OSError:
                pass

    def _forget_locked(self):
        self.last_point = None
        self.last_wgs84 = None
        self._last_save = None
        store.forget_last_point(root=self.store_root)

    def cleanup(self):
        with self.lock:
            if self.upload_path != self.play_path:
                _remove_upload(self.upload_path)
            self.upload_path = None
            self.source_points = None


def _remove_upload(path):
    if path:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass


def _resolve_speed(params):
    """Return (speed, scale) from request params; preset wins like the CLI."""
    preset = params.get('preset')
    if preset:
        p = config.find_preset(preset)
        if p is None:
            raise ValueError(f'unknown preset {preset!r}')
        return config.preset_speed_mps(p), None
    speed = params.get('speed')
    scale = params.get('scale')
    return _positive(speed), _positive(scale)


def _positive(value):
    if value is None or value == '':
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        number = 0
    if isinstance(value, bool) or not math.isfinite(number) or number <= 0:
        raise ValueError('speed, scale and duration must be positive finite numbers')
    return number


def _truthy(v):
    return str(v if v is not None else '').lower() in ('1', 'true', 'on', 'yes')


def _parse_source(path, from_gcj02):
    try:
        return trackprep.parse_track(path, from_gcj02)
    except SystemExit as e:
        raise ValueError(str(e)) from None


def _prepare_params(params):
    repeat = _positive(params.get('repeat')) or 1.0
    if not repeat.is_integer() or repeat > trackprep.MAX_SCRIPT_POINTS:
        raise ValueError('invalid repeat count')
    script = params.get('script')
    speed, scale = _resolve_speed(params) if script is None else (None, None)
    return {
        'speed': speed,
        'scale': scale,
        'repeat': int(repeat),
        'from_gcj02': _truthy(params.get('from_gcj02')),
        'udid': params.get('udid') or None,
        'duration': _positive(params.get('duration')),
        'script': script,
    }


def _summary(points):
    dist = sum(trackprep.haversine(a[0], a[1], b[0], b[1]) for a, b in zip(points, points[1:]))
    dur = (points[-1][2] - points[0][2]).total_seconds()
    return {'n': len(points), 'km': round(dist / 1000, 3), 'meters': round(dist, 1), 'dur_s': round(dur)}


def _range_distance(value):
    if type(value) in (int, float):
        try:
            distance = float(value)
            if math.isfinite(distance):
                return distance
        except OverflowError:
            pass
    raise ValueError('range distances must be finite numbers')


def _map_uses_wgs84(params):
    crs = params.get('map_crs', 'gcj02')
    if crs not in ('wgs84', 'gcj02'):
        raise ValueError('map_crs must be wgs84 or gcj02')
    return crs == 'wgs84'


def _map_coordinates(body, wgs84):
    try:
        lat, lon = float(body['lat']), float(body['lon'])
    except (KeyError, TypeError, ValueError, OverflowError):
        raise ValueError('lat and lon must be valid coordinates') from None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError('lat and lon must be valid coordinates')
    return (lat, lon) if wgs84 else _unshift_coordinates(lat, lon)


def _unshift_coordinates(lat, lon):
    wgs_lat, wgs_lon = trackprep.gcj02_to_wgs84(lat, lon)
    # A map point originally came from the forward transform. Refine the
    # inverse to avoid shifting a dropped handle by metres along the track.
    for _ in range(2):
        glat, glon = trackprep.wgs84_to_gcj02(wgs_lat, wgs_lon)
        wgs_lat += lat - glat
        wgs_lon += lon - glon
    return wgs_lat, wgs_lon


def _clip_file(points, name):
    fd, path = tempfile.mkstemp(suffix='.gpx', prefix='trackplayer_clip_')
    os.close(fd)
    try:
        trackprep.write_gpx(path, points, name, exact=True)
        return path
    except BaseException:
        _remove_upload(path)
        raise


def _play_worker(state, path, stop, pause, params):
    distance = 0.0

    def on_progress(index, points):
        nonlocal distance
        lat, lon, stamp = points[index]
        speed = None
        if index:
            prev_lat, prev_lon, prev_stamp = points[index - 1]
            step = trackprep.haversine(prev_lat, prev_lon, lat, lon)
            distance += step
            seconds = (stamp - prev_stamp).total_seconds()
            if seconds > 0:
                speed = round(step / seconds, 2)
        progress = {'index': index + 1, 'count': len(points), 'meters': round(distance, 1),
                    'elapsed': (stamp - points[0][2]).total_seconds(),
                    'duration': (points[-1][2] - points[0][2]).total_seconds(),
                    'speed': speed, 'wgs84': [lat, lon]}
        with state.lock:
            state.progress = progress
            if index == 0:
                state.session = dict(state.session, geometry=_display_points(points, wgs84=True))
                state.hub.publish(state.snapshot())

    def on_log(line):
        if line.startswith('set location to '):
            return
        if line.startswith('device '):
            line = 'Playback | ' + line.partition(' | ')[2]
        if line.startswith('track finished;'):
            line = 'Holding at the endpoint.'
        state.hub.publish({'type': 'log', 'line': line})

    def on_point(lat, lon):
        glat, glon = trackprep.wgs84_to_gcj02(lat, lon)
        state.remember(glat, glon, wgs84=(lat, lon))
        state.hub.publish({'type': 'point', 'lat': glat, 'lon': glon, 'wgs84': [lat, lon],
                           'progress': state.progress})

    with state.lock:
        state.hub.publish(state.snapshot())
    try:
        tp.play_track(path, stop_event=stop, pause_event=pause, on_log=on_log,
                      on_point=on_point, on_progress=on_progress, session_root=state.store_root, **params)
    except (OSError, ValueError, RuntimeError, OverflowError, TypeError) as e:
        state.hub.publish({'type': 'play_error', 'line': str(e)})
    finally:
        with state.lock:
            state._flush_locked()
            state.session = state.progress = None
            state.playing = False
            state.play_udid = None
            state.stop_event = None
            state.pause_event = None
            state.play_path = None
            state.play_thread = None
            if path != state.upload_path:
                _remove_upload(path)
            state.hub.publish({'type': 'state', 'state': 'idle'})


def _display_coords(lat, lon, wgs84):
    return (lat, lon) if wgs84 else trackprep.wgs84_to_gcj02(lat, lon)


def _display_points(points, limit=MAX_PREVIEW_POINTS, *, wgs84=False):
    if len(points) > limit:
        step = len(points) / limit
        points = [points[int(i * step)] for i in range(limit)] + [points[-1]]
    return [_display_coords(lat, lon, wgs84) for lat, lon, _ in points]


def _make_handler(state):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def handle(self):
            try:
                super().handle()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                self.close_connection = True

        def log_message(self, *args):
            pass

        # -- helpers --
        def _json(self, obj, code=200):
            if isinstance(obj, dict) and 'error' in obj:
                key = i18n.error_code(obj['error'])
                if key:
                    obj = dict(obj, code=key)
            body = json.dumps(obj).encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _query(self):
            raw = parse_qs(urlparse(self.path).query)
            return {k: v[0] for k, v in raw.items()}

        def _body(self):
            n = int(self.headers.get('Content-Length', 0))
            self._body_read = True
            return self.rfile.read(n) if n else b''

        def _drain(self):
            # keep-alive 下提前报错时也要读完请求体，否则残留字节会被当成下一个请求行
            if getattr(self, '_body_read', False):
                return
            n = int(self.headers.get('Content-Length', 0))
            if n:
                self.rfile.read(n)

        def _json_body(self):
            raw = self._body()
            obj = json.loads(raw) if raw else {}
            if not isinstance(obj, dict):
                raise ValueError('expected a JSON object')
            return obj

        def _source_path(self, body=None):
            # Caller holds state.lock so the current upload cannot be replaced while in use.
            if not state.upload_path:
                raise ValueError('no track uploaded yet')
            if body and 'source_id' in body and body['source_id'] != state.source_id:
                raise ValueError('source changed; reopen track')
            return state.upload_path

        # -- routes --
        def do_GET(self):
            path = urlparse(self.path).path
            try:
                if path == '/':
                    self._html(INDEX_HTML)
                elif path == '/assets/locale.js':
                    self._html(LOCALE_JS, 'application/javascript')
                elif path.startswith('/assets/') and (name := path[8:]) in STATIC_FILES:
                    self._asset(files('trackplayer_assets').joinpath(name).read_bytes(),
                                STATIC_FILES[name] + '; charset=utf-8')
                elif path.startswith(LEAFLET_PREFIX) and (asset := path[len(LEAFLET_PREFIX):]) in LEAFLET_TYPES:
                    data = files('trackplayer_assets').joinpath('leaflet', *asset.split('/')).read_bytes()
                    self._asset(data, LEAFLET_TYPES[asset])
                elif path == '/api/health':
                    self._json({'app': APP_ID, 'launch_revision': LAUNCH_REVISION})
                elif path == '/api/devices':
                    wgs84 = _map_uses_wgs84(self._query())
                    with state.lock:
                        lp = state.last_point
                        if wgs84 and lp is not None:
                            lp = state.last_wgs84 or _unshift_coordinates(*lp)
                        # Do not open a separate Lockdown session while Wi-Fi playback is active.
                        devices = []
                        for device in state.refresh_devices(automatic=self._query().get('auto') == '1'):
                            status = store.clear_status(device['udid'], root=state.store_root)
                            devices.append(dict(device, clear_status=status) if status else device)
                        response = {'devices': devices, 'last_point': list(lp) if lp else None,
                                    'wifi': state.wifi_status, 'discovery': state.discovery,
                                    'clear_pending': store.has_pending_clear(root=state.store_root)}
                    self._json(response)
                elif path == '/api/config':
                    self._json(_config_payload())
                elif path == '/api/tracks':
                    self._tracks_list()
                elif path == '/api/preview':
                    self._preview()
                elif path == '/api/stream':
                    self._sse()
                else:
                    self._json({'error': 'not found'}, 404)
            except (ValueError, RuntimeError) as e:
                self._json({'error': str(e)}, 400)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                self.close_connection = True
            except Exception as e:
                self._json({'error': str(e)}, 500)

        def do_POST(self):
            path = urlparse(self.path).path
            self._body_read = False
            try:
                if path == '/api/track':
                    self._upload()
                elif path == '/api/play':
                    self._play()
                elif path == '/api/stop':
                    self._stop()
                elif path == '/api/pause':
                    self._pause()
                elif path == '/api/drawn':
                    self._drawn()
                elif path == '/api/preview':
                    self._preview(self._json_body())
                elif path == '/api/clip/preview':
                    self._clip_preview()
                elif path == '/api/clip/project':
                    self._clip_project()
                elif path == '/api/clip/save':
                    self._clip_save()
                elif path == '/api/script/project':
                    self._project()
                elif path == '/api/draft/source':
                    body = self._json_body()
                    with state.lock:
                        path = self._source_path(body)
                        if body.get('source_id') != state.source_id:
                            raise ValueError('source changed; reopen track')
                        data = Path(path).read_bytes()
                    self._asset(data, 'application/octet-stream', private=True)
                elif path == '/api/tracks/save':
                    self._tracks_save()
                elif path == '/api/tracks/load':
                    self._tracks_load()
                elif path == '/api/tracks/update':
                    self._tracks_update()
                elif path == '/api/tracks/copy':
                    self._tracks_copy()
                elif path == '/api/tracks/delete':
                    self._tracks_delete()
                elif path == '/api/clear':
                    self._clear()
                elif path == '/api/devices/wifi':
                    self._wifi()
                elif path == '/api/devices/wifi/connect':
                    self._wifi_connect()
                else:
                    self._json({'error': 'not found'}, 404)
            except (ValueError, RuntimeError) as e:
                self._drain()
                self._json({'error': str(e)}, 400)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                self.close_connection = True
            except Exception as e:
                self._drain()
                self._json({'error': str(e)}, 500)

        def _html(self, text, media_type='text/html'):
            self._asset(text.encode('utf-8'), f'{media_type}; charset=utf-8')

        def _asset(self, body, content_type, *, private=False):
            self.send_response(200)
            if private:
                self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _upload(self):
            name = self._query().get('name', 'track.gpx')
            suffix = Path(name).suffix.lower()
            if suffix not in ('.gpx', '.kml', '.geojson', '.json'):
                raise ValueError('only .gpx / .kml / .geojson / .json files are supported')
            data = self._body()
            if not data:
                raise ValueError('empty file')
            source_id = self._install_track(data, suffix, name)
            self._json({'ok': True, 'name': name, 'source_id': source_id, 'suffix': suffix})

        def _install_track(self, data, suffix, name):
            fd, tmp = tempfile.mkstemp(suffix=suffix, prefix='trackplayer_web_')
            try:
                with open(fd, 'wb') as f:
                    f.write(data)
                try:
                    src = _parse_source(tmp, False)
                    if any(not (-90 <= lat <= 90 and -180 <= lon <= 180) for lat, lon, _ in src):
                        raise ValueError('invalid coordinates')
                except (ValueError, TypeError, AttributeError, LookupError, OverflowError,
                        ParseError, RecursionError):
                    raise ValueError('invalid track file') from None
                return state.set_upload(tmp, name, src)
            except BaseException:
                _remove_upload(tmp)
                raise

        def _preview(self, params=None):
            if params is None:
                params = self._query()
                params.pop('script', None)
            include_source = _truthy(params.get('include_source'))
            wgs84 = _map_uses_wgs84(params)
            options = _prepare_params(params)
            script, repeat = options['script'], options['repeat']
            with state.lock:
                src = state.source(self._source_path(params), options['from_gcj02'])
                source_id = state.source_id
                name = state.upload_name
            if script is None:
                self._validate_size(src, options, None)
                try:
                    points = trackprep.prepare_points(src, options['speed'], options['scale'], repeat)
                except SystemExit as e:
                    raise ValueError(str(e)) from None
            else:
                points, source_m, segments = trackprep.compile_script_preview(src, script, repeat)
                points = trackprep.repeat(points, repeat)
            out = {'name': name, 'source_id': source_id, 'points': _display_points(points, wgs84=wgs84), 'summary': _summary(points)}
            if include_source or script is not None:
                out['source_m'] = source_m if script is not None else trackprep.cumulative_lengths(src)[-1]
                out['source_points'] = _display_points(src, wgs84=wgs84)
            if script is not None:
                for segment in segments:
                    segment['points'] = _display_points(segment['points'], limit=400, wgs84=wgs84)
                out['script_segments'] = segments
                out['leg_marks'] = [segment['points'][-1] for segment in segments if segment['type'] == 'move']
            self._json(out)

        def _clip_data(self, selection, params, *, require_id=False):
            # Caller holds state.lock. Persist/play only a preview of the current source.
            path = self._source_path()
            if not isinstance(selection, dict):
                raise ValueError('missing track range')
            if (require_id or 'source_id' in selection) and selection.get('source_id') != state.source_id:
                raise ValueError('the source track changed; preview the range again')
            start = _range_distance(selection.get('start_m', 0))
            raw_end = selection.get('end_m')
            end = None if raw_end is None else _range_distance(raw_end)
            source = state.source(path, params['from_gcj02'])
            points, script, omitted, end, limit = trackprep.clip_track(source, start, end, params['script'])
            name = f'{Path(state.upload_name).stem}（{start:.2f}–{end:.2f} m）'
            return points, {
                'name': name, 'source_id': state.source_id, 'limit_m': limit,
                'start_m': start, 'end_m': end, 'script': script, 'omitted_stays': omitted,
            }

        def _validate_size(self, points, params, script):
            repeat = params['repeat']
            speed, scale = params['speed'], params['scale']
            if repeat < 1:
                raise ValueError('repeat must be >= 1')
            if repeat > trackprep.MAX_SCRIPT_POINTS:
                raise ValueError('selected playback exceeds the point limit')
            if script is not None:
                trackprep.validate_script(points, script, repeat)
            else:
                timed = all(t is not None for _, _, t in points)
                if speed is None and scale is not None and (not scale > 0 or not math.isfinite(scale) or not timed):
                    raise ValueError('valid scale and recorded timestamps required')
                rate = speed if speed is not None else (None if timed else 3.0)
                if rate is not None and (not rate > 0 or not math.isfinite(rate)):
                    raise ValueError('speed must be positive and finite')
                if rate is None:
                    count = len(points)
                    first = points[0][2]
                    previous = first
                    try:
                        for _, _, stamp in points:
                            if stamp < previous:
                                raise ValueError('invalid playback timestamps')
                            previous = stamp
                        span = (previous - first).total_seconds() / (scale or 1)
                        # Check the last repeat's timestamp before allocating the samples.
                        last = (span + 1) * repeat - 1
                        limit = datetime.max.replace(tzinfo=trackprep.BASE_TIME.tzinfo)
                        if last >= (limit - trackprep.BASE_TIME).total_seconds():
                            raise ValueError('invalid playback timestamps')
                    except (TypeError, OverflowError):
                        raise ValueError('invalid playback timestamps') from None
                else:
                    distance = sum(trackprep.haversine(a[0], a[1], b[0], b[1])
                                   for a, b in zip(points, points[1:]))
                    count = distance / rate + 2
                if count * repeat > trackprep.MAX_SCRIPT_POINTS:
                    raise ValueError('selected playback exceeds the point limit')

        def _clip_options(self, points, params, script):
            self._validate_size(points, params, script)
            return dict(params, script=script, from_gcj02=False)

        def _clip_preview(self):
            body = self._json_body()
            wgs84 = _map_uses_wgs84(body)
            params = _prepare_params(body)
            with state.lock:
                self._source_path(body)
                points, info = self._clip_data(body.get('clip'), params)
            options = self._clip_options(points, params, info['script'])
            prepared = trackprep.prepare_points(points, options['speed'], options['scale'],
                                                options['repeat'], options['script'])
            self._json(dict(info, summary=_summary(prepared), geometry=_display_points(points, wgs84=wgs84)))

        def _clip_project(self):
            body = self._json_body()
            which, clip = body.get('which'), body.get('clip')
            if which not in ('start', 'end') or not isinstance(clip, dict):
                raise ValueError('select a range endpoint to move')
            wgs84 = _map_uses_wgs84(body)
            lat, lon = _map_coordinates(body, wgs84)
            start, end = _range_distance(clip.get('start_m')), _range_distance(clip.get('end_m'))
            with state.lock:
                path = self._source_path()
                if clip.get('source_id') != state.source_id:
                    raise ValueError('the source track changed; preview the range again')
                source = state.source(path, _truthy(body.get('from_gcj02')))
            along, slat, slon = trackprep.project_clip_endpoint(source, start, end, which, lat, lon, body.get('script'))
            slat, slon = _display_coords(slat, slon, wgs84)
            self._json({'at_m': along, 'lat': slat, 'lon': slon})

        def _clip_save(self):
            body = self._json_body()
            with state.lock:
                points, info = self._clip_data(body.get('clip'), _prepare_params(body), require_id=True)
            name = info['name']
            path = _clip_file(points, name)
            try:
                with state.library_lock:
                    meta = store.save_track(path, name, script=info['script'], n=len(points),
                                            km=round(trackprep.cumulative_lengths(points)[-1] / 1000, 3),
                                            root=state.store_root)
            finally:
                _remove_upload(path)
            self._json({'ok': True, 'id': meta['id'], 'name': meta['name']})

        def _play(self):
            body = self._json_body()
            params = _prepare_params(body)
            with state.lock:
                path = self._source_path(body)
                if state.playing:
                    raise ValueError('already playing')
                cropped = 'clip' in body
                if cropped:
                    points, info = self._clip_data(body['clip'], params, require_id=True)
                    params = self._clip_options(points, params, info['script'])
                    path = _clip_file(points, info['name'])
                else:
                    src = state.source(path, params['from_gcj02'])
                    self._validate_size(src, params, params['script'])
                wifi = state.wifi_target(params['udid'])
                if wifi is not None:
                    params.update(udid=wifi['udid'], wifi_host=wifi['wifi_host'])
                stop, pause = threading.Event(), threading.Event()
                worker = threading.Thread(target=_play_worker, args=(state, path, stop, pause, params), daemon=True)
                try:
                    worker.start()
                except BaseException:
                    if cropped:
                        _remove_upload(path)
                    raise
                state.stop_event, state.pause_event = stop, pause
                state.playing = True
                state.play_udid = params['udid']
                state.session = {'source_id': state.source_id, 'udid': state.play_udid,
                                 'name': info['name'] if cropped else state.upload_name,
                                 'clip': cropped, 'limit': params['duration']}
                state.play_path = path
                state.play_thread = worker
            self._json({'ok': True})

        def _stop(self):
            self._drain()
            with state.lock:
                state.request_stop()
            self._json({'ok': True})

        def _pause(self):
            want = bool(self._json_body().get('paused'))
            with state.lock:
                ev = state.pause_event
                if state.playback_state() not in ('playing', 'paused') or ev is None:
                    raise ValueError('not playing')
                if want:
                    ev.set()
                else:
                    ev.clear()
                state.hub.publish({'type': 'state', 'state': state.playback_state()})
            self._json({'ok': True, 'paused': want})

        def _drawn(self):
            body = self._json_body()
            wgs84 = _map_uses_wgs84(body)
            raw = body.get('points')
            if not isinstance(raw, list) or len(raw) < 2:
                raise ValueError('draw at least 2 points on the map first')
            if any(not isinstance(p, list) or len(p) != 2 for p in raw):
                raise ValueError('lat and lon must be valid coordinates')
            wgs = [_map_coordinates({'lat': lat, 'lon': lon}, wgs84) for lat, lon in raw]
            points = [(lat, lon, trackprep.BASE_TIME + timedelta(seconds=i))
                      for i, (lat, lon) in enumerate(wgs)]
            fd, tmp = tempfile.mkstemp(suffix='.gpx', prefix='trackplayer_drawn_')
            os.close(fd)
            trackprep.write_gpx(tmp, points, 'drawn track')
            source_id = state.set_upload(tmp, 'drawn track.gpx')
            self._json({'ok': True, 'name': 'drawn track.gpx', 'source_id': source_id, 'summary': _summary(points)})

        def _project(self):
            body = self._json_body()
            wgs84 = _map_uses_wgs84(body)
            lat, lon = _map_coordinates(body, wgs84)
            with state.lock:
                src = state.source(self._source_path(body), _truthy(body.get('from_gcj02')))
            cum = trackprep.cumulative_lengths(src)
            along, slat, slon = trackprep.project_point(src, cum, lat, lon)
            slat, slon = _display_coords(slat, slon, wgs84)
            self._json({'at_m': along, 'lat': slat, 'lon': slon, 'total_m': cum[-1]})

        def _tracks_list(self):
            with state.library_lock:
                tracks = store.list_tracks(root=state.store_root)
            self._json({'tracks': tracks})

        def _tracks_save(self):
            body = self._json_body()
            gcj = _truthy(body.get('from_gcj02'))
            script = body.get('script')
            with state.lock:
                path = self._source_path(body)
                src = state.source(path, gcj)
                if script is not None and script != []:
                    trackprep.validate_script(src, script)
                km = trackprep.cumulative_lengths(src)[-1] / 1000
                with state.library_lock:
                    meta = store.save_track(path, body.get('name') or state.upload_name,
                                            from_gcj02=gcj, script=script,
                                            km=round(km, 3), n=len(src), root=state.store_root)
            self._json({'ok': True, 'id': meta['id'], 'name': meta['name']})

        def _tracks_load(self):
            tid = self._json_body().get('id')
            with state.library_lock:
                meta, src = store.load_track(tid, root=state.store_root)
                data = src.read_bytes()
            source_id = self._install_track(data, meta['suffix'], meta['name'])
            self._json({'ok': True, 'source_id': source_id, 'id': meta['id'], 'name': meta['name'],
                        'suffix': meta['suffix'], 'from_gcj02': meta['from_gcj02'],
                        'script': meta.get('script') or []})

        def _tracks_update(self):
            body = self._json_body()
            tid = body.get('id')
            if 'source_id' in body:
                with state.lock:
                    self._source_path(body)
            with state.library_lock:
                old, path = store.load_track(tid, root=state.store_root)
                gcj = _truthy(body['from_gcj02']) if 'from_gcj02' in body else old['from_gcj02']
                if 'script' in body or gcj != old['from_gcj02']:
                    script = body.get('script', old.get('script'))
                    src = _parse_source(path, gcj)
                    if script is not None and script != []:
                        trackprep.validate_script(src, script)
                    km = round(trackprep.cumulative_lengths(src)[-1] / 1000, 3)
                    meta = store.update_track(tid, name=body.get('name'), from_gcj02=gcj,
                                              script=script, km=km, root=state.store_root)
                else:
                    meta = store.update_track(tid, name=body.get('name'), root=state.store_root)
            self._json({'ok': True, 'id': meta['id'], 'name': meta['name']})

        def _tracks_delete(self):
            tid = self._json_body().get('id')
            with state.library_lock:
                store.delete_track(tid, root=state.store_root)
            self._json({'ok': True})

        def _tracks_copy(self):
            body = self._json_body()
            tid = body.get('id')
            suffix = ' (copy)' if body.get('language') == 'en' else '（副本）'
            with state.library_lock:
                original, path = store.load_track(tid, root=state.store_root)
                meta = store.save_track(path, original['name'] + suffix,
                                        from_gcj02=original['from_gcj02'], script=original.get('script'),
                                        km=original['km'], n=original['n'], root=state.store_root)
            self._json({'ok': True, 'id': meta['id'], 'name': meta['name']})

        def _clear(self):
            requested = self._json_body().get('udid') or None
            if requested is not None and not isinstance(requested, str):
                raise ValueError('device identifier must be a string')
            with state.lock:
                if state.playing:
                    if requested and (not state.play_udid or tp._device_key(requested) != tp._device_key(state.play_udid)):
                        raise ValueError('the selected iPhone is not the active playback device')
                    state.request_stop()
                    status = 'stopping'
                else:
                    wifi = state.wifi_target(requested)
                    udid = wifi['udid'] if wifi else tp.pick_device(requested)
                    options = {'wifi_host': wifi['wifi_host']} if wifi else {}
                    if not tp.restore(udid, session_root=state.store_root, **options):
                        raise RuntimeError('clear is pending; reconnect the iPhone and retry')
                    status = 'sent'
                    try:
                        state._forget_locked()
                    except OSError:
                        state.hub.publish({'type': 'log', 'line': 'warning: could not remove the saved preview point'})
                    state.hub.publish({'type': 'log', 'line': 'stop-simulation command sent.'})
                    state.hub.publish({'type': 'clear', 'udid': udid, 'status': status,
                                       'clear_pending': store.has_pending_clear(root=state.store_root)})
            self._json({'ok': True, 'clear_status': status})

        def _wifi_request(self):
            if self.headers.get_content_type() != 'application/json':
                raise ValueError('Wi-Fi setup expects a JSON request')
            origin = self.headers.get('Origin')
            if origin is not None and origin not in (f'http://127.0.0.1:{self.server.server_port}',
                                                     f'http://localhost:{self.server.server_port}'):
                raise ValueError('Wi-Fi setup must be requested from the local Track Player page')
            return self._json_body()

        def _wifi(self):
            udid = self._wifi_request().get('udid')
            if not isinstance(udid, str) or not udid:
                raise ValueError('select a USB iPhone first')
            with state.lock:
                if state.playing:
                    raise ValueError('stop playback before enabling Wi-Fi')
                tp.enable_wifi(udid)
            self._json({'ok': True})

        def _wifi_connect(self):
            host = self._wifi_request().get('host')
            with state.lock:
                if state.playing:
                    raise ValueError('stop playback before connecting by IP')
                device = _device_info(tp.wifi_device(host))
                host = host.strip()
                store.save_wifi(host, device['udid'], root=state.store_root)
                state.wifi_device = dict(device, wifi_host=host)
                state.wifi_status = {'host': host, 'status': 'ready'}
            self._json({'ok': True, 'udid': device['udid']})

        def _sse(self):
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('Connection', 'keep-alive')
            self.end_headers()
            with state.lock:
                q = state.hub.subscribe()
                playback = state.snapshot()

            def send(ev):
                self.wfile.write(f'data: {json.dumps(ev)}\n\n'.encode('utf-8'))
                self.wfile.flush()

            try:
                send(playback)
                while True:
                    try:
                        ev = q.get(timeout=15)
                    except queue.Empty:
                        self.wfile.write(b': keepalive\n\n')
                        self.wfile.flush()
                        continue
                    send(ev)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                state.hub.unsubscribe(q)

    return Handler


def _device_info(device):
    return {
        'udid': device.get('Identifier', ''),
        'name': device.get('DeviceName', ''),
        'product': device.get('ProductType', ''),
        'ios': device.get('ProductVersion', ''),
        'connection': device.get('ConnectionType', ''),
    }


def _devices():
    return [_device_info(device) for device in tp.list_devices()]


def _config_payload():
    cfg = config.load_config()
    return {
        'presets': config.speed_presets(cfg),
        'default_speed_mps': cfg.get('default_speed_mps', 3.0),
        'default_scale': cfg.get('default_scale', 2.0),
        'default_repeat': cfg.get('default_repeat', 1),
    }


def _existing_service(port):
    conn = HTTPConnection('127.0.0.1', port, timeout=0.5)
    try:
        conn.request('GET', '/api/health')
        response = conn.getresponse()
        payload = json.loads(response.read(256))
        if response.status == 200 and isinstance(payload, dict) and payload.get('app') == APP_ID:
            return payload
    except (OSError, HTTPException, ValueError):
        pass
    finally:
        conn.close()


def serve(port=DEFAULT_PORT, open_browser=True, store_root=None, *, reuse=False):
    state = State()
    state.store_root = store_root
    state.last_point, state.last_wgs84 = store.load_last_points(store_root)
    url = f'http://127.0.0.1:{port}/'
    try:
        server = _HTTPServer(('127.0.0.1', port), _make_handler(state))
    except OSError as e:
        if reuse:
            # A second launch can lose the bind before the first starts accepting.
            for _ in range(4):
                existing = _existing_service(port)
                if existing is not None:
                    if existing.get('launch_revision') != LAUNCH_REVISION:
                        raise SystemExit(tr('web.older', url=url))
                    print(tr('web.reuse', url=url))
                    if open_browser:
                        webbrowser.open(url)
                    return
                time.sleep(0.15)
        raise SystemExit(tr('web.busy', port=port, reason=e.strerror or e))
    print(tr('web.start', url=url))
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print(tr('web.stop'))
    finally:
        with state.lock:
            state.request_stop()
            worker = state.play_thread
        if worker is not None:
            worker.join(timeout=30)
        server.shutdown()
        server.server_close()
        state.flush_last_point()
        state.cleanup()


def main():
    ap = i18n.parser(prog='trackplayer-web',
                                 description='cli.web')
    ap.add_argument('--port', type=int, default=DEFAULT_PORT, help=tr('cli.port'))
    ap.add_argument('--no-open', action='store_true', help=tr('cli.no_open'))
    ap.add_argument('--reuse', action='store_true', help=tr('cli.reuse'))
    args = ap.parse_args()
    serve(port=args.port, open_browser=not args.no_open, reuse=args.reuse)


def _asset_text(name):
    return files("trackplayer_assets").joinpath(name).read_text(encoding="utf-8")


_messages = {key: pair for key, pair in i18n.catalog().items() if key.startswith(('error.', 'log.'))}
_messages.update(i18n.catalog('locales.json'))
LOCALE_JS = 'const messages = ' + json.dumps(_messages, ensure_ascii=False) + ';\n' + _asset_text('locale.js')
INDEX_HTML = _asset_text("index.html")
MAP_JS = _asset_text("map.js")
WIFI_JS = _asset_text("wifi.js")
CLIP_JS = _asset_text("clip.js")
STATIC_FILES = {
    'workspace.css': 'text/css', 'base.css': 'text/css', 'logo.svg': 'image/svg+xml',
    **dict.fromkeys(('workspace.js', 'map.js', 'wifi.js', 'clip.js', 'app.js', 'controls.js',
                     'draft.js', 'locale.js', 'library.js'), 'application/javascript'),
}


if __name__ == '__main__':
    main()

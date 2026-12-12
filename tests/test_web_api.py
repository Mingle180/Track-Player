import json
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import trackprep
import trackplayer_store as store
import trackplayer_web as web
from tests.trackprep_fixtures import north_line, tmp_gpx


class WebApiCase(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='tp_store_')
        self.state = web.State()
        self.state.store_root = self.root
        self._real_devices = web._devices
        web._devices = lambda: []
        self.server = web._HTTPServer(('127.0.0.1', 0), web._make_handler(self.state))
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.state.cleanup()
        web._devices = self._real_devices
        shutil.rmtree(self.root, ignore_errors=True)

    def url(self, path):
        return f'http://127.0.0.1:{self.port}{path}'

    def get(self, path):
        with urllib.request.urlopen(self.url(path), timeout=10) as r:
            return json.loads(r.read())

    def post(self, path, obj=None, raw=None):
        data = raw if raw is not None else json.dumps({} if obj is None else obj).encode('utf-8')
        req = urllib.request.Request(self.url(path), data=data, method='POST',
                                     headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def upload(self, points=None):
        path = tmp_gpx(points if points is not None else north_line(300))
        with open(path, 'rb') as f:
            data = f.read()
        return self.post('/api/track?name=t.gpx', raw=data)


class WorkspaceTest(WebApiCase):
    def test_automatic_discovery_coalesces_tabs_and_pauses_during_playback(self):
        devices = [{'udid': 'test', 'connection': 'USB'}]
        with patch.object(web, '_devices', return_value=devices) as discover:
            self.assertEqual(self.get('/api/devices?auto=1')['devices'], devices)
            self.get('/api/devices?auto=1')
            self.assertEqual(discover.call_count, 1)
            self.state.last_discovery -= 5
            self.state.playing = True
            self.get('/api/devices?auto=1')
            self.assertEqual(discover.call_count, 1)
            self.state.playing = False
            self.get('/api/devices?auto=1')
            self.get('/api/devices')
            self.assertEqual(discover.call_count, 3)

    def test_draft_bytes_require_the_exact_active_source(self):
        _, current = self.upload()
        self.assertEqual(self.post('/api/draft/source')[0], 400)
        url = self.url('/api/draft/source')
        payload = {'source_id': current['source_id']}
        with urllib.request.urlopen(url, data=json.dumps(payload).encode(), timeout=3) as response:
            self.assertEqual(response.headers.get_content_type(), 'application/octet-stream')
            self.assertEqual(response.headers.get('Cache-Control'), 'no-store')
            self.assertEqual(response.read(), Path(self.state.upload_path).read_bytes())
        self.upload(north_line(100))
        status, error = self.post('/api/draft/source', payload)
        self.assertEqual((status, error['code']), (400, 'error.changed'))
        self.assertEqual(self.get('/api/tracks')['tracks'], [])

    def test_copy_preserves_metadata_and_localizes_only_suffix(self):
        _, current = self.upload()
        _, track = self.post('/api/tracks/save', dict(current, name='Morning'))
        for lang, suffix in [('en', ' (copy)'), ('zh-CN', '（副本）')]:
            status, copy = self.post('/api/tracks/copy', {'id': track['id'], 'language': lang})
            self.assertEqual(status, 200)
            self.assertEqual(copy['name'], 'Morning' + suffix)
            self.assertNotEqual(copy['id'], track['id'])
        self.assertEqual(len(self.get('/api/tracks')['tracks']), 3)

    def test_stop_does_not_corrupt_next_request(self):
        conn = HTTPConnection('127.0.0.1', self.port, timeout=3)
        try:
            conn.request('POST', '/api/stop', body=b'{}')
            self.assertTrue(json.loads(conn.getresponse().read())['ok'])
            conn.request('GET', '/api/devices')
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.read())['devices'], [])
        finally:
            conn.close()

    def test_malformed_replacement_keeps_current_source_and_preview(self):
        _, first = self.upload()
        original = self.state.upload_path
        for name, data in [('bad.kml', b'<kml>'), ('bad.json', b'{}'),
                           ('bad.gpx', b'<gpx><trkpt lat="NaN" lon="0"/><trkpt lat="1" lon="0"/></gpx>')]:
            with self.subTest(name=name):
                code, payload = self.post('/api/track?name=' + name, raw=data)
                self.assertEqual((code, payload['error']), (400, 'invalid track file'))
                self.assertEqual(original, self.state.upload_path)
                self.assertTrue(Path(original).is_file())
                self.assertEqual(self.get('/api/preview?speed=3')['source_id'], first['source_id'])

    def test_other_tab_cannot_play_or_save_a_replacement(self):
        _, first = self.upload()
        self.upload(north_line(160))
        with patch.object(web.tp, 'play_track') as play:
            for route in ('preview', 'tracks/save', 'play', 'clip/preview'):
                code, body = self.post('/api/' + route, {'source_id': first['source_id']})
                self.assertEqual((code, body['error']), (400, 'source changed; reopen track'))
            play.assert_not_called()
        self.assertEqual(self.get('/api/tracks')['tracks'], [])

    def test_invalid_parameters_rejected_before_sampling_or_playback(self):
        self.upload()
        cases = [{'speed': 'nan'}, {'speed': 0}, {'duration': 'inf'}, {'repeat': 1.25},
                 {'repeat': 0}, {'speed': .00001}, {'speed': 3, 'repeat': 999999}]
        with patch.object(web.trackprep, 'prepare_points') as sample, patch.object(web.tp, 'play_track') as play:
            for options in cases:
                with self.subTest(options=options):
                    for route in ('preview', 'play'):
                        self.assertEqual(self.post('/api/' + route, options)[0], 400)
            sample.assert_not_called()
            play.assert_not_called()

    def test_snapshot_tracks_successful_samples_across_pause_and_stop(self):
        self.upload()
        ready = threading.Event()
        points = trackprep.prepare(self.state.upload_path, speed=5)

        def player(path, *, on_progress, on_point, stop_event, **kwargs):
            for i in range(2):
                on_progress(i, points)
                on_point(*points[i][:2])
            on_point(*points[1][:2])
            ready.set()
            stop_event.wait(4)

        with patch.object(web.tp, 'play_track', side_effect=player):
            self.assertEqual(self.post('/api/play', {'speed': 5})[0], 200)
            worker = self.state.play_thread
            try:
                self.assertTrue(ready.wait(2))
                self.post('/api/pause', {'paused': True})
                with self.state.lock:
                    snapshot = self.state.snapshot()
                self.assertEqual(snapshot['state'], 'paused')
                self.assertEqual(snapshot['session']['name'], 't.gpx')
                progress = snapshot['progress']
                self.assertEqual(progress['count'], len(points))
                self.assertEqual((progress['index'], progress['meters'], progress['elapsed']), (2, 5, 1))
                self.assertEqual(progress['speed'], 5)
            finally:
                self.post('/api/stop')
                worker.join(timeout=3)
        self.assertIsNone(self.state.snapshot()['progress'])
        self.assertIsNone(self.state.snapshot()['session'])

    def test_workspace_resources_served_locally(self):
        for asset, content_type in [('workspace.js', 'application/javascript'), ('workspace.css', 'text/css')]:
            with urllib.request.urlopen(self.url('/assets/' + asset), timeout=3) as response:
                self.assertEqual(response.headers.get_content_type(), content_type)
                self.assertGreater(len(response.read()), 1000)


class ExistingContractTest(WebApiCase):
    def test_local_leaflet_files_are_served_with_correct_types(self):
        for name, media_type in (('leaflet.js', 'application/javascript'), ('leaflet.css', 'text/css'),
                                 ('images/marker-icon.png', 'image/png')):
            with self.subTest(name=name), urllib.request.urlopen(self.url('/assets/leaflet/' + name), timeout=5) as r:
                self.assertEqual(r.headers.get_content_type(), media_type)
                self.assertGreater(len(r.read()), 100)

    def test_enable_wifi_is_an_explicit_idle_action(self):
        with patch.object(web.tp, 'enable_wifi', create=True) as enable:
            self.assertEqual(self.post('/api/devices/wifi', {'udid': 'test'})[0], 200)
            self.state.playing = True
            self.assertEqual(self.post('/api/devices/wifi', {'udid': 'test'})[0], 400)
        enable.assert_called_once_with('test')

    def test_device_refresh_uses_cached_list_during_playback(self):
        devices = [{'udid': 'wifi-phone', 'connection': 'Network'}]
        with patch.object(web, '_devices', return_value=devices) as discover:
            self.assertEqual(self.get('/api/devices')['devices'], devices)
            self.state.playing = True
            self.assertEqual(self.get('/api/devices')['devices'], devices)
        discover.assert_called_once()

    def test_manual_wifi_drives_playback_and_restore_even_without_automatic_discovery(self):
        device = {'Identifier': 'phone', 'DeviceName': 'iPhone', 'ConnectionType': 'Network'}
        host = '192.168.137.53'
        with patch.object(web.tp, 'wifi_device', return_value=device, create=True) as connect, patch.object(
            web, '_devices', side_effect=RuntimeError('Apple device service unavailable'),
        ), patch.object(web.tp, 'play_track') as play, patch.object(web.tp, 'restore', return_value=True) as restore:
            self.assertEqual(self.post('/api/devices/wifi/connect', {'host': host})[0], 200)
            self.assertEqual(self.get('/api/devices')['devices'][0]['udid'], 'phone')
            self.assertEqual(self.upload()[0], 200)
            events = self.state.hub.subscribe()
            self.assertEqual(self.post('/api/play', {'udid': 'phone', 'speed': 3})[0], 200)
            while events.get(timeout=3) != {'type': 'state', 'state': 'idle'}:
                pass
            self.assertEqual(play.call_args.kwargs['wifi_host'], host)
            self.assertEqual(self.post('/api/clear', {'udid': 'phone'})[0], 200)
        self.assertEqual(connect.call_args_list[0].args, (host,))
        restore.assert_called_once_with('phone', wifi_host=host, session_root=self.root)

    def test_remembered_ip_is_revalidated_and_reports_transport_failures(self):
        host = '192.168.137.53'
        device = {'Identifier': 'phone', 'DeviceName': 'iPhone', 'ConnectionType': 'Network'}
        with patch.object(web.tp, 'wifi_device', return_value=device) as connect:
            self.assertEqual(self.post('/api/devices/wifi/connect', {'host': host})[0], 200)
            self.state.wifi_device = None
            self.assertEqual(self.get('/api/devices')['devices'][0]['udid'], 'phone')
            connect.assert_called_with(host, 'phone')
            connect.side_effect = web.tp.WifiConnectionError('unreachable', 'iPhone address unreachable')
            devices = self.get('/api/devices')
            self.assertEqual(devices['devices'], [])
            self.assertEqual(devices['wifi'], {'host': host, 'status': 'unreachable'})

    def test_one_action_stops_an_active_session_without_opening_another_tunnel(self):
        self.state.playing = True
        self.state.play_udid = 'phone'
        self.state.stop_event = threading.Event()
        self.state.pause_event = threading.Event()
        self.state.pause_event.set()
        with patch.object(web.tp, 'restore') as clear:
            self.assertEqual(self.post('/api/clear', {'udid': 'other'})[0], 400)
            self.assertFalse(self.state.stop_event.is_set())
            code, payload = self.post('/api/clear', {'udid': 'PHONE'})
            self.assertEqual((code, payload.get('clear_status')), (200, 'stopping'))
            self.assertTrue(self.state.stop_event.is_set())
            clear.assert_not_called()

    def test_disconnected_device_pending_clear_is_visible_with_other_devices_connected(self):
        other = {'udid': 'online-phone', 'connection': 'USB'}
        store.save_clear_status('disconnected-phone', 'pending', root=self.root)
        with patch.object(web, '_devices', return_value=[other]):
            result = self.get('/api/devices')
        self.assertEqual(result['devices'], [other])
        self.assertTrue(result['clear_pending'])

    def test_plugging_in_usb_takes_priority_over_the_remembered_wifi_address(self):
        usb = {'udid': '01-abcd', 'connection': 'USB'}
        store.save_wifi('192.168.137.53', '01ABCD', root=self.root)
        wifi = {'Identifier': '01-abcd', 'DeviceName': 'iPhone', 'ConnectionType': 'Network'}
        with patch.object(web, '_devices', return_value=[usb]), patch.object(web.tp, 'wifi_device', return_value=wifi):
            result = self.get('/api/devices')
        self.assertEqual(result['devices'], [usb])
        self.assertEqual(result['wifi']['status'], 'usb_preferred')
        self.assertIsNone(self.state.wifi_target('01-abcd'))

    def test_launcher_reopens_an_existing_track_player(self):
        with patch.object(web.webbrowser, 'open') as opened:
            web.serve(self.port, reuse=True)
        opened.assert_called_once_with(self.url('/'))

    def test_launcher_does_not_open_an_unrelated_listener(self):
        def foreign(handler):
            handler._json({'app': 'other'})

        with patch.object(self.server.RequestHandlerClass, 'do_GET', foreign), patch.object(web.webbrowser, 'open') as opened:
            with self.assertRaisesRegex(SystemExit, 'cannot bind'):
                web.serve(self.port, reuse=True)
        opened.assert_not_called()

    def test_launcher_reports_an_existing_older_track_player(self):
        def old_version(handler):
            handler._json({'app': web.APP_ID})

        with patch.object(self.server.RequestHandlerClass, 'do_GET', old_version), patch.object(web.webbrowser, 'open') as opened:
            with self.assertRaisesRegex(SystemExit, 'older Track Player'):
                web.serve(self.port, reuse=True)
        opened.assert_not_called()

    def test_devices_shape(self):
        j = self.get('/api/devices')
        self.assertEqual(j['devices'], [])
        self.assertIsNone(j['last_point'])

    def test_config_shape(self):
        j = self.get('/api/config')
        self.assertIn('presets', j)
        self.assertIn('default_speed_mps', j)

    def test_preview_without_upload_is_400(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.get('/api/preview?speed=3')
        with cm.exception:
            self.assertEqual(cm.exception.code, 400)

    def test_upload_then_preview(self):
        code, j = self.upload()
        self.assertEqual((code, j['ok']), (200, True))
        p = self.get('/api/preview?speed=3')
        self.assertEqual(p['name'], 't.gpx')
        self.assertGreater(p['summary']['n'], 50)
        self.assertEqual(len(p['points']), p['summary']['n'])

    def test_preview_can_show_source_corners_skipped_by_fast_playback(self):
        route = [(39.99, 116.30), (39.991, 116.302), (39.992, 116.30)]
        self.upload(route)
        result = self.get('/api/preview?speed=1000&include_source=1')
        self.assertEqual(len(result['source_points']), 3)
        self.assertLess(result['summary']['n'], len(result['source_points']))
        self.assertEqual(result['source_points'][1], list(trackprep.wgs84_to_gcj02(*route[1])))

    def test_global_preview_and_draw_keep_exact_wgs84_in_east_asia(self):
        route = [(37.5665, 126.978), (37.5675, 126.979)]
        self.upload(route)
        global_map = self.get('/api/preview?include_source=1&map_crs=wgs84')
        legacy = self.get('/api/preview?include_source=1')
        self.assertEqual(global_map['source_points'], [list(point) for point in route])
        self.assertNotEqual(legacy['source_points'], global_map['source_points'])
        self.assertEqual(self.post('/api/drawn', {'points': route, 'map_crs': 'wgs84'})[0], 200)
        drawn = self.get('/api/preview?include_source=1&map_crs=wgs84')
        self.assertEqual(drawn['source_points'], global_map['source_points'])

    def test_play_without_upload_is_400(self):
        code, j = self.post('/api/play', {})
        self.assertEqual(code, 400)
        self.assertIn('no track uploaded', j['error'])

    def test_pause_when_idle_is_400(self):
        code, j = self.post('/api/pause', {'paused': True})
        self.assertEqual(code, 400)

    def test_clear_without_device_is_400(self):
        with patch.object(web.tp, 'list_devices', return_value=[]):
            code, j = self.post('/api/clear', {})
        self.assertEqual(code, 400)
        self.assertTrue(j['error'])

    def test_drawn_roundtrip(self):
        code, j = self.post('/api/drawn', {'points': [[39.99, 116.30], [39.991, 116.30],
                                                      [39.992, 116.30]]})
        self.assertEqual((code, j['ok']), (200, True))
        p = self.get('/api/preview?speed=3')
        self.assertGreater(p['summary']['n'], 10)

    def test_unknown_route_is_404(self):
        code, j = self.post('/api/nope', {})
        self.assertEqual(code, 404)

    def test_windows_disconnect_does_not_retry_response(self):
        handler = self.server.RequestHandlerClass
        with patch.object(handler, '_json', side_effect=ConnectionAbortedError) as respond:
            # Windows may reset a connection if a request body remains unread.
            with self.assertRaises(ConnectionError):
                self.get('/api/devices')
            with self.assertRaises(ConnectionError):
                self.post('/api/stop')
        self.assertEqual(respond.call_count, 2)


class LastPointPersistenceTest(WebApiCase):
    def test_clear_failure_keeps_the_last_point(self):
        self.state.remember(39.9, 116.4)
        with patch.object(web.tp, 'pick_device', return_value='test'), patch.object(web.tp, 'restore', return_value=False):
            self.assertEqual(self.post('/api/clear', {'udid': 'test'})[0], 400)
        self.assertEqual(self.get('/api/devices')['last_point'], [39.9, 116.4])

    def test_remember_throttles_disk_writes(self):
        self.state.save_interval = 3600.0
        # monotonic() is system uptime here, so prime the throttle clock: otherwise
        # the very first remember() is already "due" and flushes immediately.
        self.state._last_save = time.monotonic()
        self.state.remember(39.99, 116.30)
        self.assertIsNone(store.load_last_point(self.root))
        self.state.remember(39.991, 116.301)
        self.assertIsNone(store.load_last_point(self.root))
        self.assertEqual(self.state.last_point, (39.991, 116.301))

    def test_flush_writes_and_devices_returns_it(self):
        self.state.remember(39.99, 116.30)
        self.state.flush_last_point()
        self.assertEqual(store.load_last_point(self.root), [39.99, 116.30])
        self.assertEqual(self.get('/api/devices')['last_point'], [39.99, 116.30])

    def test_last_point_retrieves_wgs84_without_round_tripping_through_gcj02(self):
        actual = (37.5665, 126.978)
        shifted = trackprep.wgs84_to_gcj02(*actual)
        self.state.remember(*shifted, wgs84=actual)
        self.assertEqual(store.load_last_point(self.root, wgs84=True), list(actual))
        self.assertEqual(self.get('/api/devices?map_crs=wgs84')['last_point'], list(actual))
        self.assertEqual(self.get('/api/devices')['last_point'], list(shifted))

    def test_serve_loads_persisted_point(self):
        store.save_last_point(39.98, 116.31, root=self.root)
        captured = {}
        real = web._HTTPServer

        class Capture(real):
            def __init__(self, addr, handler):
                super().__init__(addr, handler)
                captured['server'] = self

        web._HTTPServer = Capture
        t = threading.Thread(target=web.serve, daemon=True,
                             kwargs={'port': 0, 'open_browser': False, 'store_root': self.root})
        t.start()
        for _ in range(100):
            if 'server' in captured:
                break
            time.sleep(0.02)
        try:
            self.assertIn('server', captured)
            port = captured['server'].server_address[1]
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/devices', timeout=10) as r:
                j = json.loads(r.read())
            self.assertEqual(j['last_point'], [39.98, 116.31])
        finally:
            if 'server' in captured:
                captured['server'].shutdown()
            t.join(timeout=5)
            web._HTTPServer = real

    def test_forget_clears_memory_and_disk(self):
        self.state.remember(39.99, 116.30)
        self.state.flush_last_point()
        with patch.object(web.tp, 'pick_device', return_value='test'), patch.object(web.tp, 'restore') as restore:
            self.assertEqual(self.post('/api/clear'), (200, {'ok': True, 'clear_status': 'sent'}))
        restore.assert_called_once_with('test', session_root=self.root)
        self.assertIsNone(self.state.last_point)
        self.assertIsNone(store.load_last_point(self.root))
        self.assertIsNone(self.get('/api/devices')['last_point'])

    def test_stop_flushes_latest_point_and_releases_replaced_source(self):
        self.upload()
        self.state.save_interval = 3600
        original = Path(self.state.upload_path)
        expected = trackprep.wgs84_to_gcj02(39.991, 116.301)
        ready = threading.Event()
        events = self.state.hub.subscribe()
        session = {}

        def play(path, *, stop_event, pause_event, on_point, **kwargs):
            session['pause'] = pause_event
            on_point(39.99, 116.30)
            on_point(39.991, 116.301)
            ready.set()
            stop_event.wait(5)
            session['source_live_on_stop'] = Path(path).is_file()

        with patch.object(web.tp, 'play_track', side_effect=play):
            self.assertEqual(self.post('/api/play')[0], 200)
            try:
                self.assertTrue(ready.wait(2))
                self.assertEqual(self.post('/api/play')[0], 400)
                self.assertEqual(self.post('/api/pause', {'paused': True})[0], 200)
                self.assertTrue(session['pause'].is_set())
                self.assertEqual(self.post('/api/pause', {'paused': False})[0], 200)
                self.assertFalse(session['pause'].is_set())
                self.assertNotEqual(store.load_last_point(self.root), list(expected))
                self.assertEqual(self.upload(north_line(250))[0], 200)
                self.assertTrue(original.exists())
            finally:
                self.post('/api/stop')
                while events.get(timeout=2).get('state') != 'idle':
                    pass
        self.assertTrue(session['source_live_on_stop'])
        self.assertFalse(original.exists())
        self.assertEqual(store.load_last_point(self.root), list(expected))


class ScriptAndLibraryTest(WebApiCase):
    def clip_drop(self, selection, which, point, **params):
        lat, lon = trackprep.wgs84_to_gcj02(*point[:2])
        return self.post('/api/clip/project', dict(params, clip=selection, which=which, lat=lat, lon=lon))

    def test_drag_on_overlapped_route_stays_near_the_original_endpoint(self):
        route = north_line(300)
        self.upload(route + route[-2::-1])
        _, preview = self.post('/api/clip/preview', {'clip': {'start_m': 0}})
        clip = {k: preview[k] for k in ('start_m', 'end_m', 'source_id')}
        code, start = self.clip_drop(clip, 'start', route[3])
        self.assertEqual(code, 200)
        code, end = self.clip_drop(clip, 'end', route[3])
        self.assertEqual(code, 200)
        self.assertAlmostEqual(start['at_m'], 90, delta=1)
        self.assertAlmostEqual(end['at_m'], 510, delta=1)

    def test_global_clip_preview_and_projection_use_unshifted_coordinates(self):
        route = north_line(300, lat=37.5, lon=126.9)
        self.upload(route)
        coords = {'map_crs': 'wgs84'}
        _, result = self.post('/api/clip/preview', dict(coords, clip={'start_m': 0}))
        self.assertEqual(result['geometry'][0], list(route[0]))
        clip = {k: result[k] for k in ('start_m', 'end_m', 'source_id')}
        lat, lon = route[2]
        code, drop = self.post('/api/clip/project', dict(coords, clip=clip, which='start', lat=lat, lon=lon))
        self.assertEqual(code, 200)
        self.assertAlmostEqual(drop['at_m'], 60, delta=.1)
        self.assertAlmostEqual(drop['lat'], lat, places=6)
        self.assertEqual(drop['lon'], lon)

    def test_drag_rejects_crossing_and_caps_at_the_script_end(self):
        route = north_line(300)
        self.upload(route)
        script = [{'type': 'move', 'to_m': 200, 'speed': 3}, {'type': 'stay', 'seconds': 12}]
        _, preview = self.post('/api/clip/preview', {'clip': {'start_m': 0, 'end_m': 100}, 'script': script})
        clip = {k: preview[k] for k in ('start_m', 'end_m', 'source_id')}
        code, data = self.clip_drop(clip, 'start', route[-2], script=script)
        self.assertEqual(code, 400)
        self.assertIn('start must stay before the end', data['error'])
        code, data = self.clip_drop(clip, 'end', route[-1], script=script)
        self.assertEqual(code, 200)
        self.assertEqual(data['at_m'], 200)
        clip['end_m'] = data['at_m']
        code, result = self.post('/api/clip/preview', {'clip': clip, 'script': script})
        self.assertEqual(code, 200)
        self.assertEqual(result['script'][-1]['seconds'], 12)

    def test_drag_and_followup_preview_reject_a_replaced_source(self):
        route = north_line(300)
        self.upload(route)
        _, preview = self.post('/api/clip/preview', {'clip': {'start_m': 0}})
        clip = {k: preview[k] for k in ('start_m', 'end_m', 'source_id')}
        self.upload(north_line(500))
        self.assertEqual(self.clip_drop(clip, 'end', route[2])[0], 400)
        self.assertEqual(self.post('/api/clip/preview', {'clip': clip})[0], 400)

    def test_clip_rebases_script_keeps_boundary_stays_and_saves_independently(self):
        self.upload(north_line(330))
        original_path = self.state.upload_path
        script = [{'type': 'stay', 'seconds': 3}, {'type': 'move', 'to_m': 50, 'speed': 2},
                  {'type': 'stay', 'seconds': 4}, {'type': 'move', 'to_m': 150, 'speed': 3},
                  {'type': 'stay', 'seconds': 5}, {'type': 'move', 'to_m': 250, 'speed': 6},
                  {'type': 'stay', 'seconds': 6}, {'type': 'move', 'to_m': 300, 'speed': 6},
                  {'type': 'stay', 'seconds': 7}]
        body = {'script': script, 'clip': {'start_m': 50, 'end_m': 250}}
        code, result = self.post('/api/clip/preview', body)
        self.assertEqual(code, 200)
        self.assertEqual([leg['type'] for leg in result['script']], ['stay', 'move', 'stay', 'move', 'stay'])
        self.assertAlmostEqual(result['script'][1]['to_m'], 100, places=5)
        self.assertAlmostEqual(result['script'][3]['to_m'], 200, places=5)
        self.assertEqual([item['index'] for item in result['omitted_stays']], [1, 9])
        self.assertEqual(result['summary']['dur_s'], 66)
        body['clip']['source_id'] = result['source_id']
        code, entry = self.post('/api/clip/save', body)
        self.assertEqual(code, 200)
        self.assertEqual(self.state.upload_path, original_path)
        meta, path = store.load_track(entry['id'], root=self.root)
        self.assertFalse(meta['from_gcj02'])
        self.assertEqual(meta['script'], result['script'])
        trackprep.prepare(path, script=meta['script'])

    def test_clip_play_uses_a_temporary_route_and_rejects_stale_preview(self):
        self.upload()
        clip = {'start_m': 20, 'end_m': 80}
        code, result = self.post('/api/clip/preview', {'clip': clip, 'speed': 5})
        self.assertEqual(code, 200)
        clip['source_id'] = result['source_id']
        completed = threading.Event()
        observed = []

        def play(path, **params):
            observed.append((trackprep.parse_track(path), params))
            completed.set()

        with patch.object(web.tp, 'play_track', side_effect=play):
            self.assertEqual(self.post('/api/play', {'clip': clip, 'speed': 5})[0], 200)
            self.assertTrue(completed.wait(2))
        points, params = observed[0]
        self.assertAlmostEqual(trackprep.cumulative_lengths(points)[-1], 60, places=5)
        self.assertEqual(params['speed'], 5)
        self.upload()
        self.assertEqual(self.post('/api/clip/save', {'clip': clip, 'speed': 5})[0], 400)

    def test_clip_preserves_recorded_timing_and_validates_range(self):
        path = tmp_gpx(north_line(120, steps=3), times=True)
        self.post('/api/track?name=timed.gpx', raw=Path(path).read_bytes())
        clip = {'start_m': 20, 'end_m': 100}
        code, result = self.post('/api/clip/preview', {'clip': clip, 'scale': 2})
        self.assertEqual(code, 200)
        self.assertEqual(result['summary']['dur_s'], 1)
        for start, end in [(80, 20), (-1, 40), (0, 200)]:
            self.assertEqual(self.post('/api/clip/preview', {'clip': {'start_m': start, 'end_m': end}})[0], 400)

    def test_clip_keeps_repeated_timestamped_vertices_at_the_boundaries(self):
        start, end = north_line(100, steps=1)
        path = tmp_gpx([start, start, end, end], times=True)
        self.post('/api/track?name=timed.gpx', raw=Path(path).read_bytes())
        code, result = self.post('/api/clip/preview', {'clip': {'start_m': 0}, 'scale': 1})
        self.assertEqual(code, 200)
        self.assertEqual((result['summary']['n'], result['summary']['dur_s']), (4, 3))

    def test_script_preview_reports_colored_leg_geometry_and_playback_ticks(self):
        self.upload()
        script = [{'type': 'move', 'to_m': 10, 'speed': 3}, {'type': 'stay', 'seconds': 2},
                  {'type': 'move', 'to_m': 20, 'speed': 6}]
        code, result = self.post('/api/preview', {'script': script, 'repeat': 2})
        self.assertEqual(code, 200)
        legs = result.get('script_segments', [])
        self.assertEqual([(leg['type'], leg['duration_s']) for leg in legs],
                         [('move', 4), ('stay', 2), ('move', 2)])
        self.assertEqual(legs[0]['points'][-1], legs[1]['points'][0])
        self.assertEqual(legs[1]['points'][0], legs[2]['points'][0])
        self.assertEqual((legs[2]['distance_m'], legs[2]['speed']), (10, 6))
        self.assertEqual(result['summary']['dur_s'], 17)

    def test_library_copy_preserves_source_script_and_settings_independently(self):
        self.upload()
        script = [{'type': 'move', 'to_m': 10, 'speed': 3}]
        _, original = self.post('/api/tracks/save', {'name': 'route', 'from_gcj02': True, 'script': script})
        code, copied = self.post('/api/tracks/copy', {'id': original['id']})
        self.assertEqual(code, 200)
        self.assertNotEqual(copied['id'], original['id'])
        orig_meta, orig_source = store.load_track(original['id'], root=self.root)
        copy_meta, copy_source = store.load_track(copied['id'], root=self.root)
        self.assertEqual(orig_source.read_bytes(), copy_source.read_bytes())
        self.assertEqual(copy_meta['script'], script)
        self.assertTrue(copy_meta['from_gcj02'])
        self.assertEqual(self.post('/api/tracks/update', {'id': copied['id'], 'name': 'new', 'script': None})[0], 200)
        self.assertEqual(store.load_track(original['id'], root=self.root)[0], orig_meta)

    SCRIPT = [{'type': 'move', 'to_m': 100.0, 'speed': 3.0},
              {'type': 'stay', 'seconds': 5, 'jitter': 0.0},
              {'type': 'move', 'to_m': 300.0, 'speed': 6.0}]

    def test_post_preview_with_script(self):
        self.upload()
        code, j = self.post('/api/preview', {'script': self.SCRIPT})
        self.assertEqual(code, 200)
        self.assertIn('source_m', j)
        self.assertAlmostEqual(j['source_m'], 300.0, delta=2.0)
        self.assertEqual(len(j['leg_marks']), 2)
        self.assertGreater(j['summary']['n'], 40)

    def test_get_preview_unchanged_without_script(self):
        self.upload()
        j = self.get('/api/preview?speed=3')
        self.assertNotIn('source_m', j)
        self.assertNotIn('leg_marks', j)

    def test_preview_rejects_bad_script(self):
        self.upload()
        code, j = self.post('/api/preview', {'script': [{'type': 'move', 'to_m': 9e9, 'speed': 3}]})
        self.assertEqual(code, 400)
        self.assertIn('to_m', j['error'])

    def test_project_snaps_to_track(self):
        self.upload()
        code, j = self.post('/api/script/project', {'lat': 39.9913, 'lon': 116.301, 'from_gcj02': 0})
        self.assertEqual(code, 200)
        self.assertAlmostEqual(j['total_m'], 300.0, delta=2.0)
        self.assertGreaterEqual(j['at_m'], 0.0)
        self.assertLessEqual(j['at_m'], j['total_m'])

    def test_project_without_upload_is_400(self):
        code, j = self.post('/api/script/project', {'lat': 39.99, 'lon': 116.30})
        self.assertEqual(code, 400)

    def test_library_save_list_load_update_delete(self):
        self.upload()
        code, saved = self.post('/api/tracks/save', {'name': 'loop', 'from_gcj02': 0, 'script': self.SCRIPT})
        self.assertEqual(code, 200)
        tid = saved['id']
        listed = self.get('/api/tracks')['tracks']
        self.assertEqual([t['id'] for t in listed], [tid])
        self.assertTrue(listed[0]['has_script'])
        code, loaded = self.post('/api/tracks/load', {'id': tid})
        self.assertEqual(code, 200)
        self.assertEqual(loaded['script'], self.SCRIPT)
        self.assertEqual(self.state.upload_name, 'loop')
        code, _ = self.post('/api/tracks/update', {'id': tid, 'name': 'renamed'})
        self.assertEqual(code, 200)
        self.assertEqual(self.post('/api/tracks/load', {'id': tid})[1]['script'], self.SCRIPT)
        code, _ = self.post('/api/tracks/update', {'id': tid, 'script': None})
        self.assertEqual(code, 200)
        self.assertFalse(self.get('/api/tracks')['tracks'][0]['has_script'])
        code, _ = self.post('/api/tracks/delete', {'id': tid})
        self.assertEqual(code, 200)
        self.assertEqual(self.get('/api/tracks')['tracks'], [])

    def test_library_load_restores_gcj_flag(self):
        self.upload()
        _, saved = self.post('/api/tracks/save', {'name': 'amap', 'from_gcj02': 1})
        _, loaded = self.post('/api/tracks/load', {'id': saved['id']})
        self.assertTrue(loaded['from_gcj02'])

    def test_library_errors_are_400(self):
        self.assertEqual(self.post('/api/tracks/save', {'name': 'x'})[0], 400)
        self.assertEqual(self.post('/api/tracks/load', {'id': 'ffffffffffff'})[0], 400)
        self.assertEqual(self.post('/api/tracks/delete', {'id': '../x'})[0], 400)

    def test_play_accepts_script_param(self):
        self.upload()
        invoked = threading.Event()
        with patch.object(web.tp, 'play_track', side_effect=lambda *args, **kwargs: invoked.set()) as play:
            code, j = self.post('/api/play', {'script': self.SCRIPT, 'duration': 1})
            self.assertTrue(invoked.wait(2))
            self.assertEqual(play.call_args.kwargs['script'], self.SCRIPT)
        self.assertEqual((code, j['ok']), (200, True))

    def test_invalid_script_does_not_replace_saved_script(self):
        self.upload()
        _, saved = self.post('/api/tracks/save', {'script': self.SCRIPT})
        bad = [{'type': 'stay', 'seconds': 1.5}]
        self.assertEqual(self.post('/api/tracks/update', {'id': saved['id'], 'script': bad})[0], 400)
        self.assertEqual(self.post('/api/play', {'script': bad})[0], 400)
        self.assertEqual(self.post('/api/tracks/load', {'id': saved['id']})[1]['script'], self.SCRIPT)

    def test_projected_endpoint_can_be_used_as_a_move_target(self):
        self.upload()
        code, j = self.post('/api/preview', {'include_source': True})
        self.assertEqual(code, 200)
        self.assertEqual(len(j['source_points']), 11)
        code, projected = self.post('/api/script/project', {'lat': 40.01, 'lon': 116.302})
        self.assertEqual(code, 200)
        self.assertEqual(projected['at_m'], j['source_m'])
        script = [{'type': 'move', 'to_m': projected['at_m'], 'speed': 3}]
        code, preview = self.post('/api/preview', {'script': script})
        self.assertEqual(code, 200)
        self.assertEqual(preview['points'][-1], j['source_points'][-1])


if __name__ == '__main__':
    unittest.main()

import asyncio
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

import trackplayer as player
import trackplayer_store as store
import trackprep
from tests.trackprep_fixtures import north_line, tmp_gpx


class DeviceTransportTest(unittest.TestCase):
    def test_wifi_channel_loss_retries_only_the_failed_point_once(self):
        from pymobiledevice3.exceptions import ConnectionTerminatedError
        for case in ('recover', 'stop', 'twice', 'usb', 'changed'):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as root:
                host = None if case == 'usb' else '192.168.137.53'
                stop = threading.Event()
                first, second = AsyncMock(), AsyncMock()
                first.set.side_effect = [None, ConnectionTerminatedError('closed')]
                if case == 'twice':
                    second.set.side_effect = ConnectionTerminatedError('closed')
                visits, progress = [], []

                @asynccontextmanager
                async def channel(serial, *, wifi_host=None):
                    self.assertEqual((serial, wifi_host), ('phone', host))
                    visits.append('open')
                    if len(visits) == 1:
                        try:
                            yield first
                        finally:
                            visits.append('closed')
                        return
                    self.assertEqual(visits, ['open', 'closed', 'open'])
                    if case == 'stop':
                        stop.set()
                    if case == 'changed':
                        raise player.WifiConnectionError('device_changed', 'wrong device')
                    yield second

                def advance(index, points):
                    progress.append(index)
                    if index == 1:
                        stop.set()

                points = [(1, 2, trackprep.BASE_TIME), (3, 4, trackprep.BASE_TIME)]
                with patch.object(player, '_location_channel', channel):
                    run = player._play_async(points, 'phone', 2, stop, lambda _: None, 1,
                                             wifi_host=host, session_root=root, on_progress=advance)
                    if case in ('usb', 'twice', 'changed'):
                        error = player.WifiConnectionError if case == 'changed' else ConnectionTerminatedError
                        with self.assertRaises(error):
                            asyncio.run(run)
                    else:
                        self.assertTrue(asyncio.run(run))
                self.assertEqual(progress, [0, 1] if case == 'recover' else [0])
                if case in ('recover', 'twice'):
                    second.set.assert_awaited_once_with(3, 4)
                else:
                    second.set.assert_not_awaited()
                if case == 'changed':
                    self.assertEqual(store.clear_status('phone', root), 'pending')
                else:
                    self.assertEqual(store.clear_status('phone', root), 'sent')
                    (first if case == 'usb' else second).clear.assert_awaited_once()

    def test_holding_reasserts_position_without_recounting_samples(self):
        stop = threading.Event()
        channel = AsyncMock()
        injections, progress = [], []

        @asynccontextmanager
        async def location(*args, **kwargs):
            yield channel

        def injected(lat, lon):
            injections.append((lat, lon))
            if len(injections) == 3:
                stop.set()

        points = [(1, 2, trackprep.BASE_TIME), (1, 2, trackprep.BASE_TIME)]
        with tempfile.TemporaryDirectory() as root, patch.object(player, '_location_channel', location):
            asyncio.run(player._play_async(points, 'demo', 3, stop, lambda line: None, 1,
                                           on_point=injected, session_root=root,
                                           on_progress=lambda index, pts: progress.append(index)))
            self.assertEqual(store.clear_status('demo', root), 'sent')
        self.assertEqual(injections, [(1, 2)] * 3)
        self.assertEqual(progress, [0, 1])
        channel.clear.assert_awaited_once()

    def test_merged_list_prefers_usb_for_the_same_phone(self):
        wifi = {'Identifier': '00008150ABCD', 'DeviceName': 'Phone', 'ConnectionType': 'Network'}
        usb = dict(wifi, Identifier='00008150-ABCD', ConnectionType='USB')
        with patch.object(player, 'run_pmd') as pmd:
            pmd.return_value.returncode = 0
            pmd.return_value.stdout = json.dumps([wifi, usb])
            self.assertEqual(player.list_devices(), [usb])
            self.assertEqual(player.pick_device(wifi['Identifier']), usb['Identifier'])

    def test_network_only_device_can_be_selected(self):
        device = {'Identifier': 'wifi', 'ConnectionType': 'Network'}
        with patch.object(player, 'list_devices', return_value=[device]):
            self.assertEqual(player.pick_device(None), 'wifi')

    def test_setup_requires_a_usb_device(self):
        with patch.object(player, 'list_devices', return_value=[{'Identifier': 'phone', 'ConnectionType': 'Network'}]):
            with self.assertRaisesRegex(RuntimeError, 'USB'):
                player.enable_wifi('phone')

    def test_enable_wifi_uses_trusted_usb_and_verifies_readback(self):
        phone = {'Identifier': 'phone', 'ConnectionType': 'USB'}
        lockdown = AsyncMock()
        lockdown.__aenter__.return_value = lockdown
        lockdown.get_enable_wifi_connections.return_value = True
        with patch.object(player, 'list_devices', return_value=[phone]), patch(
            'pymobiledevice3.lockdown.create_using_usbmux', new_callable=AsyncMock, return_value=lockdown,
        ) as connect:
            player.enable_wifi('phone')
        connect.assert_awaited_once_with(serial='phone', connection_type='USB', autopair=False)
        lockdown.set_enable_wifi_connections.assert_awaited_once_with(True)
        lockdown.get_enable_wifi_connections.assert_awaited_once()

    def test_manual_wifi_requires_a_private_ip(self):
        for host in ('https://192.168.137.53', '127.0.0.1', '8.8.8.8', 'phone.local', 123):
            with self.subTest(host=host), self.assertRaisesRegex(ValueError, 'private IPv4'):
                player.wifi_device(host)

    def test_manual_wifi_matches_existing_pairing(self):
        lockdown = AsyncMock(paired=True, udid='00008150-ABCD')
        lockdown.__aenter__.return_value = lockdown

        async def close_on_exit(*_):
            await lockdown.close()

        lockdown.__aexit__.side_effect = close_on_exit
        lockdown.all_values = {'DeviceName': 'Phone', 'ProductType': 'iPhone', 'ProductVersion': '27.2.1'}
        with patch('pymobiledevice3.lockdown.create_using_mobdev2', new_callable=AsyncMock,
                   return_value=lockdown, create=True) as connect:
            device = player.wifi_device('192.168.137.53', '00008150abcd')
            self.assertEqual(device['Identifier'], '00008150-ABCD')
            self.assertEqual(device['ConnectionType'], 'Network')
            with self.assertRaisesRegex(RuntimeError, 'different device'):
                player.wifi_device('192.168.137.53', 'other')
        self.assertEqual(connect.await_count, 2)
        self.assertEqual(lockdown.close.await_count, 2)

    def test_playback_and_clear_share_the_device_lock_across_processes(self):
        child = ('import sys; from trackplayer_store import device_session; '
                 's=device_session(sys.argv[1], root=sys.argv[2]); s.__enter__(); s.__exit__(None,None,None)')
        with tempfile.TemporaryDirectory() as root:
            with store.device_session('00008150-ABCD', root=root):
                result = subprocess.run([sys.executable, '-c', child, '00008150abcd', root],
                                        capture_output=True, text=True, timeout=5)
                self.assertIn('DeviceBusyError', result.stderr)
                with store.device_session('other-phone', root=root):
                    pass
            subprocess.run([sys.executable, '-c', child, '00008150abcd', root], check=True, timeout=5)

    def test_failed_clear_stays_pending_until_a_later_clear_is_sent(self):
        phone = 'phone'
        path = tmp_gpx(north_line(300))
        channel = AsyncMock()
        channel.set.side_effect = OSError('disconnected')
        channel.clear.side_effect = OSError('disconnected')

        @asynccontextmanager
        async def location_channel(*args, **kwargs):
            yield channel

        with tempfile.TemporaryDirectory() as root, patch.object(player, '_location_channel', location_channel):
            with self.assertRaises(RuntimeError):
                player.play_track(path, speed=3, udid=phone, wifi_host='192.168.137.53', session_root=root)
            self.assertEqual(store.clear_status(phone, root=root), 'pending')
            channel.clear.side_effect = None
            self.assertTrue(player.restore(phone, wifi_host='192.168.137.53', session_root=root))
            self.assertEqual(store.clear_status(phone, root=root), 'sent')

    def test_busy_device_cannot_be_cleared_by_a_second_session(self):
        with tempfile.TemporaryDirectory() as root, patch.object(player, '_restore_async') as send:
            with store.device_session('phone', root=root):
                with self.assertRaises(store.DeviceBusyError):
                    player.restore('PHONE', session_root=root)
            send.assert_not_called()

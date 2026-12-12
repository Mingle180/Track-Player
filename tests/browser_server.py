"""Isolated integration harness. Run with python -m tests.browser_server."""
import contextlib
import socket
import subprocess
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

import trackplayer as tp
import trackplayer_web as web


def serve(root):
    phone = dict(udid="demo", name="Demo iPhone", ios="18.0", connection="USB")
    tablet = dict(phone, name="Demo iPad", udid="second", connection="Network")

    def devices():
        if (root / 'empty').exists():
            return []
        if (root / 'multi').exists():
            return [phone, tablet]
        return [phone]

    class Channel:
        async def set(self, *args):
            pass

        async def clear(self):
            if (root / 'disconnect').exists():
                raise OSError("simulated disconnect")

    @contextlib.asynccontextmanager
    async def dummy(*args, **kwargs):
        yield Channel()

    state = web.State()
    state.store_root = root

    class Handler(web._make_handler(state)):
        def _sse(self):
            done = threading.Event()

            def disconnect():
                while not done.wait(.1):
                    if (root / 'stream-loss').exists():
                        with contextlib.suppress(OSError):
                            self.connection.shutdown(socket.SHUT_RDWR)
                        return

            threading.Thread(target=disconnect, daemon=True).start()
            try:
                super()._sse()
            finally:
                done.set()

    with (patch.object(web, '_devices', devices),
          patch.object(tp, 'pick_device', lambda udid: udid or "demo"),
          patch.object(tp, 'wifi_device', side_effect=ValueError("iPhone address unreachable")),
          patch.object(tp, 'enable_wifi', return_value=None),
          patch.object(tp, '_location_channel', dummy),
          web._HTTPServer(('127.0.0.1', 0), Handler) as server):
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            subprocess.run(['node', str(Path(__file__).with_name('browser.cjs')),
                            str(server.server_port), str(root)], check=True)
        finally:
            with state.lock:
                state.request_stop()
            server.shutdown()
            thread.join()
            worker = state.play_thread
            if worker:
                worker.join(timeout=5)
            state.cleanup()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        with patch.object(web.config, 'config_path', return_value=Path(directory) / 'config.json'):
            serve(Path(directory))

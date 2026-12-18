"""Exercise the navigation service with synthetic desktop discovery and local unit files."""
import asyncio
import http.client
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'desktop'))
import install
try:
    import adapter
except (ImportError, ValueError):
    adapter = None


class DesktopStub:
    def __init__(self, events):
        self.events = iter(events)
        self.alive = True
        self.validations = 0
        self.wrong_owner = False

    def running(self):
        return self.alive

    def verify(self):
        self.validations += 1
        if self.wrong_owner:
            raise ValueError('different browser')

    def windows(self):
        event = next(self.events, 'end')
        if event == 'end':
            self.alive = False
            raise ConnectionResetError()
        if isinstance(event, Exception):
            raise event
        return event


@unittest.skipIf(adapter is None, 'requires GNOME Python runtime')
class Recovery(unittest.IsolatedAsyncioTestCase):
    async def simulate(self, desktop):
        started, stopped, delays = [], [], []
        yield_loop = asyncio.sleep

        async def serve(_, address):
            started.append(address)
            try:
                await asyncio.Future()
            finally:
                stopped.append(address)

        async def sleep(delay):
            delays.append(delay)
            await yield_loop(0)

        async def inline(fn, *args):
            # The stub performs no I/O. Keep this unit test independent of the
            # desktop executor and the host's cross-thread wakeup sockets.
            await yield_loop(0)
            return fn(*args)

        with patch.object(adapter, 'serve', serve), patch.object(adapter.asyncio, 'sleep', sleep), \
             patch.object(adapter.asyncio, 'to_thread', inline):
            await asyncio.wait_for(adapter.watch(desktop), 3)
        return started, stopped, delays

    async def test_recovery_keeps_current_window_and_recognizes_next(self):
        desktop = DesktopStub([{'1':'A'}, TimeoutError(), ConnectionResetError(),
                               {'1':'A'}, {'1':'A','2':'B'}, http.client.IncompleteRead(b''),
                               {'1':'A','2':'B'}])
        started, stopped, delays = await self.simulate(desktop)
        self.assertEqual(started, ['A','B'])
        self.assertCountEqual(stopped, started)
        self.assertEqual(delays, [3,1,2,3,3,1,3])
        self.assertEqual(desktop.validations, 3)

    async def test_repeated_failure_backs_off_and_recovers(self):
        desktop = DesktopStub([TimeoutError() for _ in range(6)] + [
            json.JSONDecodeError('truncated','',0), {'1':'A'}])
        started, stopped, delays = await self.simulate(desktop)
        self.assertEqual(started, ['A'])
        self.assertEqual(stopped, ['A'])
        self.assertEqual(delays,[1,2,4,8,15,15,15,3])

    async def test_refuse_changed_identity(self):
        desktop = DesktopStub([{'1':'A'}, ConnectionRefusedError(), {'2':'B'}])
        desktop.wrong_owner = True
        started, stopped, delays = await self.simulate(desktop)
        self.assertEqual(started, ['A'])
        self.assertEqual(stopped, ['A'])
        self.assertEqual(delays, [3,1])

    async def test_app_close_exits_without_retry(self):
        self.assertEqual(await self.simulate(DesktopStub([])), ([],[],[]))


class Installation(unittest.TestCase):
    def test_exact_migration_and_no_custom_overwrite(self):
        with TemporaryDirectory() as tmp, patch.object(install,'units',Path(tmp)), \
             patch.object(install,'system'), patch.object(sys,'argv',['install.py','--install']):
            service = install.units/install.service
            target = install.files[install.service]
            service.write_text(target.replace(install.recovery, ''))
            install.main()
            install.main()
            self.assertEqual(service.read_text(),target)
            self.assertIn('Restart=on-failure',target)
            custom = target+'# extra\n'
            service.write_text(custom)
            with self.assertRaises(SystemExit):
                install.main()
            self.assertEqual(service.read_text(),custom)


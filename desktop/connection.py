"""Local link limited to the user's existing Dream Skin desktop and main surface."""
import asyncio
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
import re
import runpy
from urllib.parse import urlsplit

import gi
gi.require_version('Soup', '3.0')
from gi.repository import Gio, GLib, Soup

NAME = 'codex-dream-skin-1.5.26-linux'
PROFILE = Path.home()/'.local/share'/NAME/'profile'
MANAGER = Path.home()/'.local/opt'/NAME/'manager.py'
MANAGER_DIGEST = 'afaf7ddd36d73e4102211bc869a5b80114d37d8440a6c5256c909271cf0d2871'
WORLD = 'local.Codex.TokenMeter'
ALLOWED = {'app://-'}
HOST = '127.0.0.1'


def check(yes):
    if not yes:
        raise ValueError('Unsupported desktop or profile')


def allowed(url):
    try:
        parts = urlsplit(url)
        return (f'{parts.scheme}://{parts.netloc}' in ALLOWED and
                not parts.path.endswith('avatar-overlay-composition-surface.html') and
                'avatar-overlay' not in parts.query)
    except (ValueError, TypeError):
        return False


class Desktop:
    def __init__(self):
        for item in (PROFILE, MANAGER, PROFILE/'DevToolsActivePort'):
            check(item.resolve() == item and item.stat().st_uid == os.getuid()
                  and not item.stat().st_mode & 0o077)
        check(sha256(MANAGER.read_bytes()).hexdigest() == MANAGER_DIGEST)
        skin = runpy.run_path(str(MANAGER))
        self.pid = int(os.readlink(PROFILE/'SingletonLock').rsplit('-', 1)[-1])
        self.proc = Path('/proc')/str(self.pid)
        self.start = self.birthday()
        self.port, self.identity = skin['parse_endpoint'](skin['bounded'](PROFILE/'DevToolsActivePort', 512))
        self.owns = skin['owned_loopback']
        self.verify()

    def birthday(self):
        return (self.proc/'stat').read_text().rsplit(')',1)[1].split()[19]

    def running(self):
        try:
            return self.birthday() == self.start
        except (ValueError, IndexError, OSError):
            return False

    def verify(self):
        check(self.running() and self.owns(self.pid, self.port))
        flags = (self.proc/'cmdline').read_bytes().replace(b'\0', b' ').split()
        check(os.fsencode('--user-data-dir='+str(PROFILE)) in flags and
              b'--remote-debugging-address=127.0.0.1' in flags and b'--remote-debugging-port=0' in flags)
        version = self._get('/json/version')
        check(version.get('webSocketDebuggerUrl') == f'ws://{HOST}:{self.port}/devtools/browser/{self.identity}')

    def _get(self, path):
        check(path in ('/json/version', '/json/list'))
        conn = http.client.HTTPConnection(HOST, self.port, timeout=2)
        try:
            conn.request('GET', path)
            response = conn.getresponse()
            if response.status != 200:
                raise http.client.HTTPException('Desktop discovery unavailable')
            raw = response.read(2097153)
            check(len(raw) <= 2097152)
            return json.loads(raw)
        finally:
            conn.close()

    def windows(self):
        check(self.running())
        windows = {}
        targets = self._get('/json/list')
        if not isinstance(targets, list):
            raise http.client.HTTPException('Incomplete target list')
        for t in targets:
            if not isinstance(t, dict):
                continue
            if t.get('type') != 'page' or not allowed(t.get('url', '')):
                continue
            key = t.get('id','')
            if not re.fullmatch('[A-Za-z0-9_-]{1,128}', key):
                continue
            socket = f'ws://{HOST}:{self.port}/devtools/page/{key}'
            if t.get('webSocketDebuggerUrl') == socket:
                windows[key] = socket
        return windows


class Window:
    """No console, network, input, storage, or application event subscriptions."""
    def __init__(self, desktop, address):
        self.desktop = desktop
        self.address = address
        self.ws = None
        self.n = 0
        self.pending = {}

    async def __aenter__(self):
        self.desktop.verify()
        check(self.address in self.desktop.windows().values())
        session = Soup.Session(proxy_resolver=Gio.SimpleProxyResolver.new(None, None), timeout=4)
        msg = Soup.Message.new('GET', self.address)
        msg.set_flags(Soup.MessageFlags.NO_REDIRECT)
        self.ws = await asyncio.wait_for(session.websocket_connect_async(msg, None, None, GLib.PRIORITY_DEFAULT), 5)
        self.ws.connect('message', self.on_message)
        self.ws.connect('closed', self.closed)
        try:
            frame = (await self.call('Page.getFrameTree'))['frameTree']['frame']
            check(allowed(frame.get('url', '')))
            result = await self.call('Page.createIsolatedWorld', frameId=frame['id'], worldName=WORLD)
            self.context = result['executionContextId']
        except BaseException:
            self.finish()
            raise
        return self

    def closed(self, *_):
        for waiter in self.pending.values():
            if not waiter.done():
                waiter.set_exception(ConnectionError())

    def on_message(self, ws, kind, payload):
        if kind != Soup.WebsocketDataType.TEXT:
            return
        msg = json.loads(payload.get_data())
        waiter = self.pending.get(msg.get('id'))
        if waiter and not waiter.done():
            if 'error' in msg or 'exceptionDetails' in msg.get('result', {}):
                waiter.set_exception(RuntimeError('Window changed or control unavailable'))
            else:
                waiter.set_result(msg['result'])

    async def call(self, method, **params):
        check(method in ('Page.getFrameTree','Page.createIsolatedWorld','Runtime.evaluate','Runtime.callFunctionOn'))
        self.n += 1
        seq = self.n
        wait = self.pending[seq] = asyncio.get_running_loop().create_future()
        try:
            self.ws.send_text(json.dumps(dict(id=seq,method=method,params=params),ensure_ascii=False))
            return await asyncio.wait_for(wait, 14)
        finally:
            self.pending.pop(seq, None)

    async def run(self, source):
        result = await self.call('Runtime.evaluate', expression=source, contextId=self.context,
                                 returnByValue=True, awaitPromise=True, silent=True)
        return result['result'].get('value')

    async def render(self, data):
        await self.call('Runtime.callFunctionOn', executionContextId=self.context,
                        functionDeclaration='function(snapshot){globalThis.localMeter?.display(snapshot)}',
                        arguments=[{'value':data}], returnByValue=True, silent=True)

    def finish(self):
        if self.ws and self.ws.get_state() == Soup.WebsocketState.OPEN:
            self.ws.close(1000, None)

    async def __aexit__(self, *_):
        self.finish()

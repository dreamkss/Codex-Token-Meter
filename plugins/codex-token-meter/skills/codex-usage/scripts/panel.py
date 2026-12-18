#!/usr/bin/env python3
"""On-demand Codex panel. Serve two generated pages, never a directory."""
from __future__ import annotations
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote
import usage
from rollouts import write_private

FILES={'sidebar':'用量侧栏.html','dashboard':'用量看板.html'}
IDLE=30*60
STATE='.meter-panel.json'
PREFIX=b'{"meter_panel":1,'
HOST='127.0.0.1'


class Panel(ThreadingHTTPServer):
    def __init__(self, folder, tz):
        self.lock=threading.Lock()
        self.last_use=time.monotonic()
        self.updated=None
        self.key=secrets.token_urlsafe(32)
        self.args=usage.cli(['--tz',tz,'--quiet','--cache',str(folder/'usage.cache'),
                             '--html',str(folder/FILES['dashboard']),'--sidebar',str(folder/FILES['sidebar'])])
        self.refresh()
        super().__init__((HOST,0), Handler)
        self.timeout=1
        self.host=HOST+':'+str(self.server_port)
        self.prefix='/'+self.key+'/'

    def refresh(self, manual=False):
        with self.lock:
            self.last_use=time.monotonic()
            # Several Codex tabs can be visible. Share automatic scans, always run manual ones.
            if not manual and self.updated and self.last_use-self.updated < 15*60:
                return
            self.views=usage.main(self.args,reuse=not manual,publish=True)
            self.updated=time.monotonic()


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self,*args):
        pass

    def send(self,code,body=b'',mime='text/plain; charset=utf-8'):
        self.send_response(code)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy',"frame-ancestors 'none'; object-src 'none'")
        self.end_headers()
        self.wfile.write(body)

    def route(self):
        if (self.headers.get('Host')!=self.server.host or
                not self.path.startswith(self.server.prefix)):
            return ''
        return self.path[len(self.server.prefix):]

    def do_GET(self):
        path=self.route()
        if path=='ping':
            return self.send(200,b'meter-1.1.0')
        for view,name in FILES.items():
            if path==quote(name):
                self.server.last_use=time.monotonic()
                body=usage.document(self.server.views[view],view)
                body=body.replace(b"connect-src 'none'",b"connect-src 'self'",1)
                return self.send(200,body,'text/html; charset=utf-8')
        return self.send(404)

    def do_POST(self):
        view={'refresh/sidebar':'sidebar','refresh/dashboard':'dashboard'}.get(self.route())
        action=self.headers.get('X-Meter-Refresh')
        if (not view or self.headers.get('Origin')!='http://'+self.server.host or
                action not in ('manual','timer') or self.headers.get('Content-Length','0')!='0'
                or self.headers.get('Transfer-Encoding')):
            return self.send(403)
        try:
            self.server.refresh(manual=action=='manual')
            raw=json.dumps(self.server.views[view],ensure_ascii=False,separators=(',',':')).encode()
        except Exception:
            return self.send(500)
        self.send(200,raw,'application/json; charset=utf-8')


def recent(state):
    # Validate the local pointer before even making a loopback request.
    try:
        if state.is_symlink() or not state.is_file() or state.stat().st_size>500:
            return
        entry=json.loads(state.read_bytes())
        port, key=entry['port'],entry['key']
        if type(port) is not int or not 1024<=port<=65535 or not re.fullmatch('[A-Za-z0-9_-]{43}',key):
            return
        conn=http.client.HTTPConnection(HOST,port,timeout=2)
        try:
            conn.request('GET','/'+key+'/ping')
            resp=conn.getresponse()
            if resp.status==200 and resp.read(32)==b'meter-1.1.0':
                return f'http://{HOST}:{port}/{key}/'
        finally:
            conn.close()
    except (ValueError,KeyError,TypeError,OSError,http.client.HTTPException):
        return


def run(state, tz):
    with Panel(state.parent,tz) as server:
        entry={'meter_panel':1,'port':server.server_port,'key':server.key}
        raw=json.dumps(entry,separators=(',',':')).encode()
        write_private(state,raw,PREFIX)
        try:
            while time.monotonic()-server.last_use<IDLE:
                server.handle_request()
        finally:
            if state.is_file() and state.read_bytes()==raw:
                state.unlink(missing_ok=True)


def open_panel(state, tz):
    url=recent(state)
    if url:
        return url
    args=[sys.executable,'-B',str(Path(__file__).resolve()),'--serve','--dir',str(state.parent),'--tz',tz]
    env=os.environ.copy()
    if sys.platform.startswith('linux') and shutil.which('systemd-run'):
        env.setdefault('XDG_RUNTIME_DIR',f'/run/user/{os.getuid()}')
    if (sys.platform.startswith('linux') and shutil.which('systemd-run') and
            (Path(env['XDG_RUNTIME_DIR'])/'bus').is_socket()):
        service=['systemd-run','--quiet','--user','--collect','--description=刻度 · 本机用量侧栏',
                 '--property=UMask=0077','--property=NoNewPrivileges=yes','--property=RestrictAddressFamilies=AF_INET AF_UNIX']
        if env.get('CODEX_HOME'):
            service+=['--setenv=CODEX_HOME='+str(Path(env['CODEX_HOME']).resolve())]
        subprocess.run(service+['--']+args,env=env,check=True)
        proc=None
    else:
        proc=subprocess.Popen(args,start_new_session=True,stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    for _ in range(300):
        time.sleep(.1)
        url=recent(state)
        if url:
            return url
        if proc and proc.poll() is not None:
            break
    raise RuntimeError('侧栏未启动，请检查本机目录与端口权限。')


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description='打开本机 Codex 用量面板')
    parser.add_argument('--dir',type=Path,default=Path('本机报告'))
    parser.add_argument('--tz',default=os.environ.get('TZ') or 'America/New_York')
    parser.add_argument('--view',choices=FILES,default='sidebar')
    parser.add_argument('--serve',action='store_true',help=argparse.SUPPRESS)
    args=parser.parse_args()
    folder=args.dir.expanduser().resolve()
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    state=folder/STATE
    if args.serve:
        run(state,args.tz)
    else:
        print(open_panel(state,args.tz)+quote(FILES[args.view]))


if __name__=='__main__':
    main()

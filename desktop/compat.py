#!/usr/bin/python3 -I
"""On-demand local compatibility checks. Never launch or restart ChatGPT."""
import asyncio
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT/'plugins/codex-token-meter/skills/codex-usage/scripts')]
import compat_backup as backup
from compat_backup import STATE, DATA, NAV

APP = Path('/usr/lib/chatgpt')
PROFILE = DATA/'profile'
MARKER = PROFILE/'DevToolsActivePort'
PAUSE = DATA/'pause'
STATUS = STATE/'status.json'
USERCTL = ['/usr/bin/systemctl','--user']
NAV_SERVICE = NAV+'.service'
PROBE = (HERE/'compat_probe.js').read_text()
FIELDS = dict(window={'ok','layout-changed','waiting','inactive','unskinned'},
              wallpaper={'ok','unsafe-layer','static','reduced','stalled'},
              navigation={'ok','broken','layout-changed','missing','collapsed'},
              dot={'ok','not-loaded','opaque'}, meterPage={'ok','closed','opaque'})


def version():
    paths = (APP/'resources/linux-package-metadata.json', APP/'resources/app.asar', APP/'ChatGPT')
    info = json.loads(paths[0].read_bytes())
    value = info['version']
    if info['codexAppBrand'] != 'chatgpt' or not re.fullmatch(r'[0-9][0-9A-Za-z.+_-]{0,63}', value):
        raise ValueError('Unrecognized build')
    stats = [path.stat() for path in paths]
    identity = [(s.st_ino, s.st_size, s.st_ctime_ns, s.st_mtime_ns) for s in stats]
    return dict(version=value, revision=sha256(str(identity).encode()).hexdigest()[:16],
                installed=max(s.st_ctime_ns for s in stats)//10**9)


def runtime(build):
    """Use the existing profile only. A port marker may outlive the application."""
    try:
        pid = int(os.readlink(PROFILE/'SingletonLock').rsplit('-',1)[-1])
        exe = Path('/proc')/str(pid)/'exe'
        if not exe.exists():
            return 'offline', None
        if not exe.samefile(APP/'ChatGPT') or MARKER.stat().st_mtime < build['installed']:
            return 'pending-restart', None
        session = MARKER.stat().st_mtime_ns
        if PAUSE.exists():
            return 'paused', session
        if not backup.theme():
            return 'other-theme', session
        return 'ready', session
    except FileNotFoundError:
        return ('unavailable' if (PROFILE/'SingletonLock').is_symlink() else 'offline'), None
    except (OSError, ValueError, TypeError, KeyError):
        return 'unavailable', None


def normalized(data):
    if not isinstance(data,dict) or data.get('window') not in FIELDS['window']:
        return None
    if data['window'] != 'ok':
        return dict(window=data['window'])
    if all(data.get(key) in choices for key,choices in FIELDS.items()):
        return {key:data[key] for key in FIELDS}
    return None


async def inspect_windows():
    from connection import Desktop, Window
    desk = Desktop()
    results = []
    for address in desk.windows().values():
        async with Window(desk, address) as win:
            result = normalized(await win.run(PROBE))
            if result:
                results.append(result)
    live = [r for r in results if r['window']=='ok']
    if not live:
        return results[0] if results else dict(window='unrecognized')
    # Never stop a shared service based on conflicting information from two windows.
    return live[0] if all(r==live[0] for r in live) else dict(window='mixed')


def inspect_once():
    try:
        import gi.events
        return asyncio.run(inspect_windows(), loop_factory=gi.events.GLibEventLoop)
    except Exception:
        return dict(window='unavailable')


def control(*args):
    return subprocess.run([*USERCTL,*args], timeout=12, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def inspect_ui():
    result = inspect_once()
    if result.get('navigation') == 'missing' and not control('is-active','--quiet',NAV_SERVICE):
        result['navigation'] = 'stopped'
    return result


def consistent(data, model):
    for period in model.PERIODS:
        amount, rows, first, last = model.selected(data, period)
        if amount != model.usage.sum_rows(rows):
            return False
        for key,col in (('total',11),('cached',8)):
            if sum(n for _,n in model.trend(rows,first,last,column=col)) != amount[key]:
                return False
    return True


def usage_check(build):
    """Check a known input and actual counters without publishing reports or changing the live index."""
    import settings_data as model
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        logs = folder/'sessions'
        logs.mkdir()
        counts = dict(input_tokens=41, cached_input_tokens=10, output_tokens=7,
                      reasoning_output_tokens=3, total_tokens=48)
        fixture = [
            dict(type='session_meta',payload=dict(id='compatibility',cwd='/tmp',source='cli')),
            dict(type='turn_context',payload=dict(model='gpt-6.2-sol')),
            dict(timestamp=datetime.now(timezone.utc).isoformat(),type='event_msg',
                 payload=dict(type='token_count',info=dict(total_token_usage=counts,last_token_usage=counts)))]
        (logs/'test.jsonl').write_text(''.join(json.dumps(row)+'\n' for row in fixture))
        sample = model.scan(folder,folder/'sample','UTC')
        totals = sample['periods']['all']
        if (totals['total'],totals['cached'],totals['reasoning']) != (48,10,3) or not consistent(sample,model):
            return 'mismatch'
        cache = ROOT/'本机报告/usage.cache'
        if cache.is_file() and not cache.is_symlink():
            shutil.copyfile(cache, folder/'usage.cache')
        data = model.scan(Path.home()/'.codex',folder,'America/New_York')
        if not consistent(data,model):
            return 'mismatch'
        diag = data['diagnostics']
        if any(diag.get(k) for k in ('malformed','unreadable','inconsistent','zstd_missing','cache_disabled')):
            return 'warning'
        if not data['rows']:
            return 'no-data'
        # An old index alone cannot certify a new version of the event format.
        indexed = json.loads((folder/'usage.cache').read_bytes())['files']
        fresh = any(e[0] >= build['installed']*1_000_000
                    for item in indexed.values() for e in item['events'])
        return 'ok' if fresh else 'waiting-for-event'


def statistics(build, session, old):
    prior = old.get('usage',{})
    if (old.get('build') == build and old.get('session') == session and
            prior.get('result') == 'ok' and 0 <= time.time()-prior.get('time',0) < 6*3600):
        return prior
    try:
        result = usage_check(build)
    except Exception:
        result = 'unavailable'
    return dict(result=result, time=int(time.time()))


def issues(ui, usage):
    problems = []
    if ui['window'] == 'unskinned':
        problems.append('壁纸窗口已打开，但外观未加载')
    if ui['window'] in ('unavailable','unrecognized','layout-changed','mixed'):
        problems.append('客户端界面未识别')
    if ui.get('navigation') in ('missing','layout-changed','broken','stopped'):
        problems.append('刻度入口异常')
    if ui.get('wallpaper') in ('unsafe-layer','static','stalled'):
        problems.append('动态壁纸异常')
    if ui.get('dot') == 'opaque' or ui.get('meterPage') == 'opaque':
        problems.append('页面透明效果异常')
    if usage in ('mismatch','unavailable','warning','no-data'):
        problems.append('用量统计需要检查')
    return problems


def passed(ui, usage):
    return (ui.get('window') == 'ok' and ui.get('navigation') == 'ok' and
            ui.get('wallpaper') == 'ok' and ui.get('dot') in ('ok','not-loaded') and
            ui.get('meterPage') in ('ok','closed') and usage == 'ok')


def watcher_running():
    """Do not compete with the launcher or duplicate an existing recovery."""
    injector = os.fsencode(backup.INSTALL/'scripts/injector.mjs')
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if proc.stat().st_uid != os.getuid() or os.readlink(proc/'exe') != '/usr/bin/node':
                continue
            args = (proc/'cmdline').read_bytes().split(b'\0')
            if injector in args and b'--watch' in args:
                return True
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    return False


def recover_wallpaper(build, session):
    """Reattach the verified renderer to an orphaned wallpaper profile only."""
    import connection
    import runpy
    if watcher_running() or PAUSE.exists():
        return False
    desk = connection.Desktop()
    folder = backup.theme()
    if not folder or len(desk.windows()) != 1:
        return False
    # Only run the installed renderer if it still matches a checked working copy.
    known = backup.verified(STATE/'last-good.zip')['sha256']
    for path in backup.sources():
        if path.is_relative_to(backup.INSTALL) or path.is_relative_to(folder) or path == DATA/'selection.json':
            if (path.resolve() != path or path.stat().st_uid != os.getuid() or
                    sha256(path.read_bytes()).hexdigest() != known.get(backup.archive_name(path))):
                return False
    skin = runpy.run_path(str(connection.MANAGER))
    if not skin['check_theme'](folder)['pass']:
        return False
    if (version() != build or runtime(build) != ('ready',session) or
            inspect_once().get('window') != 'unskinned' or watcher_running()):
        return False
    desk.verify()
    # The watcher exits when the original browser identity closes. No new
    # listener, new client, profile change or installed background unit.
    command = ['/usr/bin/systemd-run','--user','--collect',
               '--unit=codex-meter-wallpaper-recovery.service',
               '--description=恢复当前壁纸会话的星隙回声',
               '--property=UMask=0077','--property=NoNewPrivileges=yes',
               '--property=RestrictAddressFamilies=AF_UNIX AF_INET',
               '--property=StandardOutput=null','--property=StandardError=null',
               '--working-directory='+str(skin['ROOT']),'--','/usr/bin/env','-i',
               *[k+'='+v for k,v in skin['node_env']().items()],
               skin['NODE'],str(skin['INJECTOR']),'--watch','--port',str(desk.port),
               '--browser-id',desk.identity,'--theme-dir',str(folder),'--pause-file',str(PAUSE)]
    return subprocess.run(command, timeout=8, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def check_recovery(build, session, usage):
    import install
    for _ in range(6):
        time.sleep(1)
        if version() != build or runtime(build) != ('ready',session):
            return dict(window='waiting')
        ui = inspect_ui()
        if ui.get('wallpaper') in ('ok','reduced'):
            if (ui.get('navigation') == 'stopped' and usage != 'mismatch' and
                    install.matches(install.units/NAV_SERVICE,install.files[NAV_SERVICE]) and
                    control('is-enabled','--quiet',install.trigger) and control('start',NAV_SERVICE)):
                time.sleep(2)
                return inspect_ui()
            return ui
    return ui


def isolate(ui, usage):
    """Act only on confirmed, specific failures; an unknown window is never a target."""
    if ui['window'] != 'ok':
        return None
    if ui.get('wallpaper') == 'unsafe-layer':
        # Dream Skin's own reversible control. Never replace or remove a user's pause.
        try:
            with PAUSE.open('xb') as out:
                out.write(b'paused')
            return '已请求暂停壁纸外观，可在壁纸控制中恢复'
        except FileExistsError:
            return None
    if ui.get('navigation') in ('broken','missing','layout-changed') or usage == 'mismatch':
        import install
        if (install.matches(install.units/NAV_SERVICE,install.files[NAV_SERVICE]) and
                control('is-active','--quiet',NAV_SERVICE) and control('stop',NAV_SERVICE)):
            return '已暂停本次会话的刻度适配器，独立窗口仍保留'
    return None


def measure(build, session, old):
    usage = statistics(build, session, old)
    ui = inspect_ui()
    initial = ui.copy()
    first = usage['result']
    if issues(ui, first):
        for _ in range(2):
            time.sleep(5)
            if version() != build or runtime(build) != ('ready',session):
                return dict(window='waiting'), usage, False
            ui = inspect_ui()
            if first == 'mismatch':
                usage = statistics(build,session,{})
            if ui != initial or usage['result'] != first:
                return ui,usage,False
    return ui,usage,True


def notification(state, old):
    """One local desktop notice per transition. A failed delivery is retried."""
    notice = old.get('notice')
    build = state['build']
    name = build['version'] if build else '待识别版本'
    kind = state['result']
    key = [build,kind,state['problems']]
    if kind == 'failed':
        body = '，'.join(state['problems'])
        if state.get('action'):
            body += '。'+state['action']
    elif kind == 'ok':
        changed = old.get('verified') and old['verified'] != build
        if not (changed or (notice and notice[1] in ('failed','update'))):
            return None
        body = '动态壁纸、刻度入口和本机用量检查通过。'
    elif build and old.get('verified') and build != old['verified']:
        key = [build,'update',[]]
        if notice and notice[0] == build and notice[1] == 'failed':
            return notice
        body = '检测到客户端更新，将在新版壁纸窗口可见且有新用量记录后完成验证。'
    else:
        return notice
    if key == notice:
        return notice
    try:
        sent = subprocess.run(['/usr/bin/notify-send','-a','刻度','-u','normal',
                               'ChatGPT 兼容性检查 · '+name,body],timeout=6,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if sent.returncode == 0:
            return key
    except (OSError,subprocess.TimeoutExpired):
        pass
    print('Desktop notification unavailable')
    return notice


def check(old):
    state = dict(time=datetime.now().astimezone().isoformat(timespec='seconds'),
                 build=None, verified=old.get('verified'), result='waiting', problems=[],
                 session=None, usage=old.get('usage',{}), action=None)
    for attempt in range(3):
        try:
            state['build'] = build = version()
            break
        except (OSError,ValueError,TypeError,KeyError):
            if attempt == 2:
                state.update(result='failed',problems=['无法识别已安装的客户端版本'])
                return state
            time.sleep(5)
    mode, session = runtime(build)
    state.update(session=session,ui=dict(window=mode))
    same = old.get('build') == build and old.get('session') == session
    if same and old.get('recoveryAttempted'):
        state['recoveryAttempted'] = True
    if not same:
        state['usage'] = {}
    if mode != 'ready':
        if mode == 'unavailable':
            state.update(result='failed',problems=['壁纸会话尚未就绪'])
        return state
    if time.time()-session/1e9 < 12:
        time.sleep(12)
    ui,usage,stable = measure(build,session,old)
    if version() != build or runtime(build) != ('ready',session):
        state['ui'] = dict(window='waiting')
        return state
    state.update(ui=ui, usage=usage)
    if not stable:
        return state
    if (ui['window'] == 'unskinned' and not state.get('recoveryAttempted')
            and not (same and old.get('action'))):
        try:
            if recover_wallpaper(build,session):
                state['recoveryAttempted'] = True
                ui = check_recovery(build,session,usage['result'])
                state['ui'] = ui
                if version() != build or runtime(build) != ('ready',session):
                    state['ui'] = dict(window='waiting')
                    return state
                # Never isolate a newly attached renderer on a single observation.
                if issues(ui,usage['result']):
                    state.update(result='failed',problems=issues(ui,usage['result']))
                    return state
        except Exception as exc:
            print('Wallpaper recovery unavailable:',type(exc).__name__)
    problems = issues(ui,usage['result'])
    if problems:
        state.update(result='failed', problems=problems)
        if same and ui.get('navigation') == 'stopped' and old.get('action'):
            state['action'] = old['action']
        else:
            state['action'] = isolate(ui,usage['result'])
        return state
    if passed(ui,usage['result']):
        try:
            backup.save(build)
        except Exception as exc:
            print('Backup failed:',type(exc).__name__)
            state.update(result='failed',problems=['恢复副本校验失败'])
        else:
            state.update(result='ok',verified=build)
            state.pop('recoveryAttempted',None)
    return state


def run():
    os.umask(0o077)
    backup.prepare()
    with (STATE/'check.lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        old = {}
        if STATUS.is_file() and not STATUS.is_symlink():
            try:
                old = json.loads(STATUS.read_bytes())
                if not isinstance(old,dict):
                    old = {}
            except (OSError,ValueError):
                pass
        try:
            state = check(old)
        except Exception as exc:
            print('Compatibility check interrupted:',type(exc).__name__)
            state = dict(time=datetime.now().astimezone().isoformat(timespec='seconds'),
                         build=None,verified=old.get('verified'),result='failed',
                         problems=['本机兼容性检查未完成'])
        state['notice'] = notification(state,old)
        with NamedTemporaryFile('w', dir=STATE, delete_on_close=False) as out:
            json.dump(state,out,ensure_ascii=False,indent=2)
            out.write('\n')
            out.close()
            os.replace(out.name,STATUS)
        print('Compatibility:',state['result'], *state['problems'])


if __name__ == '__main__':
    if sys.argv[1:] == ['--verify-backup']:
        manifest = backup.verified(STATE/'last-good.zip')
        print('Verified',manifest['build']['version'],len(manifest['sha256']),'files')
    elif sys.argv[1:]:
        raise SystemExit('Use --verify-backup or no arguments')
    else:
        run()

#!/usr/bin/python3 -I
"""Optional user-session integration for 刻度. No incoming socket or application patch."""
import asyncio
import http.client
import json
import os
from pathlib import Path
import signal
import sys
import time
import gi.events

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT/'plugins/codex-token-meter/skills/codex-usage/scripts')]
from connection import Desktop, Window, Soup
import settings_data as model
import benchmark
import usage

active = set()
TZ = 'America/New_York'
REPORTS = ROOT/'本机报告'
SHELL = """Boolean(document.documentElement.dataset.dreamSkin &&
    document.querySelector('main[data-app-shell-main-surface]') &&
    document.querySelector('aside.app-shell-left-panel'))"""
STYLE = (HERE/'surface.css').read_text(encoding='utf-8')
SCRIPT = (HERE/'surface.js').read_text(encoding='utf-8').replace('/*STYLE*/', json.dumps(STYLE))


def snapshot(reuse=False):
    return model.scan(Path.home()/'.codex', REPORTS, TZ, reuse=reuse)


def view(data, period, group, page):
    """Only the requested aggregates cross into the desktop window."""
    total, rows, first, last = model.selected(data, period)
    items = usage.summary(rows, group, 0)
    page = max(0, min(page, (len(items)-1)//8))
    parts = [model.trend(rows, first, last, column=col) for col in (11,8)]
    return dict(period=period, group=group, page=page, count=len(items), asOf=data['as_of'],
                first=first.isoformat(), last=last.isoformat(), priceDate=usage.PRICE_DATE,
                total=total, warnings=data['warnings'], rows=items[page*8:page*8+8],
                signals=data.get('signals',[]), bench=benchmark.dashboard(REPORTS,data.get('signals',[]),TZ),
                bars=[[label,value,cache] for (label,value),(_,cache) in zip(*parts)])


def evaluate_test(q,signals):
    try:
        return dict(action=q['kind'],bench=benchmark.submit(REPORTS,signals,TZ,q))
    except ValueError as exc:
        return dict(action=q['kind'],problem=str(exc))
    except (OSError,TypeError,KeyError):
        return dict(action=q['kind'],problem='本机测验文件不可用或正在被使用，请重试。')


def request(q):
    if (not isinstance(q,dict) or not isinstance(q.get('period'),str) or q['period'] not in model.PERIODS or
            q.get('group') not in model.GROUPS or type(q.get('page')) is not int or
            not 0 <= q['page'] <= 1000000 or q.get('kind') not in ('refresh','select')):
        return None
    return q['period'],q['group'],q['page']


async def serve(desk, address):
    async with Window(desk,address) as win:
        if not await win.run(SHELL):
            return False
        if not await win.run(SCRIPT):
            return False
        active.add(win)
        data = None
        status = None
        try:
            while desk.running():
                state = await win.run('globalThis.localMeter?.status()')
                if state != status:
                    print('Meter UI', state, flush=True)
                    status = state
                q = await win.run('globalThis.localMeter?.next()')
                if q == 'idle':
                    continue
                if q == 'closed':
                    data = None
                    continue
                if isinstance(q,dict) and q.get('kind') in ('grade','paper'):
                    await win.render(await asyncio.to_thread(evaluate_test,q,(data or {}).get('signals',[])))
                    continue
                choice = request(q)
                if choice is None:
                    break
                try:
                    if data is None or q['kind']=='refresh':
                        data = await asyncio.to_thread(snapshot,q.get('automatic') is True)
                    result = await asyncio.to_thread(view, data, *choice)
                except Exception as exc:
                    print('Meter snapshot unavailable', type(exc).__name__, flush=True)
                    result = dict(error=True)
                await win.render(result)
        finally:
            active.discard(win)
            if win.ws.get_state() == Soup.WebsocketState.OPEN:
                try:
                    await asyncio.wait_for(win.run('globalThis.localMeter?.remove()'), 1)
                except Exception:
                    pass
    return True


TRANSIENT = (OSError, http.client.HTTPException, json.JSONDecodeError)


def discover(desk, recheck):
    if recheck:
        # Resume only after validating the original process, listener and browser.
        desk.verify()
    return desk.windows()


async def watch(desk):
    pending, retry = {}, {}
    delay = 0
    try:
        while desk.running():
            try:
                # Keep existing window connections and their UI heartbeats alive
                # even if a desktop discovery request stalls or times out.
                addresses = await asyncio.to_thread(discover, desk, bool(delay))
            except TRANSIENT as exc:
                if not desk.running():
                    break
                if not delay:
                    print('Meter discovery interrupted:', type(exc).__name__, flush=True)
                delay = min(15, delay * 2 or 1)
                await asyncio.sleep(delay)
                continue
            except ValueError:
                print('Meter desktop validation failed; detaching', flush=True)
                break
            if delay:
                print('Meter discovery restored', flush=True)
                delay = 0
            for key, task in list(pending.items()):
                if key not in addresses:
                    task.cancel()
                if task.done():
                    try:
                        task.result()
                    except asyncio.CancelledError:
                        pass
                    except Exception as exc:
                        print('Meter reconnect', type(exc).__name__, flush=True)
                    pending.pop(key)
                    retry[key] = time.monotonic()+6
            for key, address in addresses.items():
                if key not in pending and time.monotonic() >= retry.get(key,0):
                    pending[key] = asyncio.create_task(serve(desk,address))
            await asyncio.sleep(3)
    finally:
        for task in pending.values():
            task.cancel()
        await asyncio.gather(*pending.values(), return_exceptions=True)


async def run():
    for _ in range(20):
        try:
            desk = await asyncio.to_thread(Desktop)
            break
        except (OSError, ValueError, IndexError, http.client.HTTPException):
            await asyncio.sleep(.5)
    else:
        return
    await watch(desk)


async def show():
    # Signal from this user's desktop shortcut. No URLs, paths or commands from the renderer.
    for win in tuple(active):
        try:
            if await win.run('!document.hidden && globalThis.localMeter?.show()'):
                return
        except Exception:
            continue


async def main():
    os.umask(0o077)
    task = asyncio.create_task(run())
    loop = asyncio.get_running_loop()
    loop.add_signal_handler(signal.SIGUSR1, lambda: asyncio.create_task(show()))
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig,task.cancel)
    try:
        await task
    except asyncio.CancelledError:
        pass


if __name__=='__main__':
    asyncio.run(main(), loop_factory=gi.events.GLibEventLoop)

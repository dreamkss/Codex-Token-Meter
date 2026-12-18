#!/usr/bin/python3 -I
"""Quarter-hour local usage updates. A user timer starts a single short-lived process."""
import os
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(HERE))
from compat_backup import project_home

UNITS=Path.home()/'.config/systemd/user'
BASE='codex-meter-usage'
SERVICE=BASE+'.service'
TIMER=BASE+'.timer'
FILES={
    SERVICE:f"""[Unit]
Description=刻度 · 本机用量与费用快照
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I -B "{project_home()}/desktop/refresh.py" --run
Nice=15
IOSchedulingClass=idle
UMask=0077
NoNewPrivileges=yes
RestrictAddressFamilies=AF_UNIX
TimeoutStartSec=150
""",
    TIMER:f"""[Unit]
Description=刻度 · 每 15 分钟更新本机用量
[Timer]
OnCalendar=*-*-* *:00/15:00
AccuracySec=5s
Persistent=true
Unit={SERVICE}
[Install]
WantedBy=timers.target
"""}


def refresh(home,folder):
    sys.path.insert(0,str(ROOT/'plugins/codex-token-meter/skills/codex-usage/scripts'))
    import usage
    args=usage.cli(['--home',str(home),'--tz','America/New_York','--quiet',
                    '--cache',str(folder/'usage.cache'),'--html',str(folder/'用量看板.html'),
                    '--sidebar',str(folder/'用量侧栏.html')])
    views=usage.main(args,publish=True)
    if views['dashboard']['diag'].get('cache_disabled'):
        raise OSError('Unable to update the usage index')


def ctl(*args):
    subprocess.run(['/usr/bin/systemctl','--user',*args],check=True)


def install(enable):
    if any(c in str(HERE) for c in '%$"\n\r\\'):
        raise SystemExit('Unsupported checkout directory')
    for unit,content in FILES.items():
        path=UNITS/unit
        if path.is_symlink() or (path.exists() and path.read_text()!=content):
            raise SystemExit('Another unit exists. Nothing changed.')
    if enable:
        UNITS.mkdir(mode=0o700,parents=True,exist_ok=True)
        for unit,content in FILES.items():
            if not (UNITS/unit).exists():
                with (UNITS/unit).open('x') as f:
                    f.write(content)
        ctl('daemon-reload')
        ctl('start',SERVICE)
        ctl('enable','--now',TIMER)
    else:
        if (UNITS/TIMER).exists():
            ctl('disable','--now',TIMER)
        if (UNITS/SERVICE).exists():
            ctl('stop',SERVICE)
        for unit,content in FILES.items():
            path=UNITS/unit
            if not path.is_symlink() and path.is_file() and path.read_text()==content:
                path.unlink()
        ctl('daemon-reload')


if __name__=='__main__':
    os.umask(0o077)
    os.environ.setdefault('XDG_RUNTIME_DIR',f'/run/user/{os.getuid()}')
    if sys.argv[1:]==['--run']:
        try:
            refresh(Path.home()/'.codex',ROOT/'本机报告')
        except Exception as exc:
            print('Local refresh failed',type(exc).__name__)
            try:
                subprocess.run(['/usr/bin/notify-send','-a','刻度','刻度 · 自动刷新失败',
                                '请检查本机统计目录与用户服务。'],timeout=6)
            except (OSError,subprocess.TimeoutExpired):
                pass
            raise SystemExit(1)
    elif sys.argv[1:] in (['--install'],['--remove']):
        install(sys.argv[1]=='--install')
    else:
        raise SystemExit('Use --run, --install or --remove')

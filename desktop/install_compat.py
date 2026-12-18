#!/usr/bin/python3 -I
"""Install the local guard separately from the navigation service."""
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from compat_backup import GUARD, UNITS, SKIN, prepare, project_home
HERE = project_home()/'desktop'

service, trigger, timer = [GUARD+'.'+ext for ext in ('service','path','timer')]
files = {
    service: f"""[Unit]
Description=刻度 · 检查 ChatGPT 更新兼容性
After=codex-meter-navigation.service

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I -B "{HERE}/compat.py"
UMask=0077
Nice=10
TimeoutStartSec=150s
NoNewPrivileges=yes
RestrictAddressFamilies=AF_UNIX AF_INET
""",
    trigger: f"""[Unit]
Description=刻度 · 关注 ChatGPT 更新和壁纸会话启动

[Path]
PathChanged=/usr/lib/chatgpt/resources/linux-package-metadata.json
PathChanged=/usr/lib/chatgpt/resources/app.asar
PathChanged=/usr/lib/chatgpt/ChatGPT
PathChanged=%h/.local/share/{SKIN}/profile/DevToolsActivePort
PathChanged=%h/.local/share/{SKIN}/pause
Unit={service}

[Install]
WantedBy=default.target
""",
    timer: f"""[Unit]
Description=刻度 · 登录后及每 15 分钟复查兼容性

[Timer]
OnActiveSec=90s
OnUnitInactiveSec=15min
AccuracySec=15s
Unit={service}

[Install]
WantedBy=timers.target
"""
}


def system(*args):
    subprocess.run(['/usr/bin/systemctl','--user',*args],check=True)


def main():
    if sys.argv[1:] not in (['--install'],['--remove']):
        raise SystemExit('Specify --install or --remove')
    os.umask(0o077)
    os.environ.setdefault('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')
    if any(c in str(HERE) for c in ['%', '$', '"', '\n', '\r', '\\']):
        raise SystemExit('Unsupported checkout path')
    for name,content in files.items():
        target = UNITS/name
        if target.is_symlink() or (target.exists() and target.read_text() != content):
            raise SystemExit('Existing unit differs. No changes made.')
    if sys.argv[1] == '--install':
        prepare()
        UNITS.mkdir(mode=0o700,parents=True,exist_ok=True)
        for name,content in files.items():
            target = UNITS/name
            if not target.exists():
                with target.open('x') as handle:
                    handle.write(content)
        system('daemon-reload')
        system('enable','--now',trigger,timer)
        system('start',service)
    else:
        existing = [u for u in (trigger,timer) if (UNITS/u).exists()]
        if existing:
            system('disable','--now',*existing)
        if (UNITS/service).exists():
            system('stop',service)
        for name,content in files.items():
            target = UNITS/name
            if not target.is_symlink() and target.is_file() and target.read_text() == content:
                target.unlink()
        system('daemon-reload')


if __name__ == '__main__':
    main()

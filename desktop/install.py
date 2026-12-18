#!/usr/bin/python3 -I
"""Install or detach the optional per-user UI adapter, without changing ChatGPT or Dream Skin."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from compat_backup import project_home

folder = project_home()/'desktop'
units = Path.home()/'.config/systemd/user'
name = 'codex-meter-navigation'
user = ['/usr/bin/systemctl','--user']
service, trigger = name+'.service', name+'.path'
recovery = 'Restart=on-failure\nRestartSec=5s\n'
files = {
    service: f"""[Unit]
Description=刻度 · ChatGPT 本机用量导航
ConditionPathExists=%h/.local/share/codex-dream-skin-1.5.26-linux/profile/DevToolsActivePort

[Service]
Type=simple
{recovery}ExecStart=/usr/bin/python3 -I -B "{folder}/adapter.py"
UMask=0077
NoNewPrivileges=yes
RestrictAddressFamilies=AF_UNIX AF_INET
TimeoutStopSec=5
""",
    trigger: f"""[Unit]
Description=刻度 · 随本机壁纸会话加载导航

[Path]
PathChanged=%h/.local/share/codex-dream-skin-1.5.26-linux/profile/DevToolsActivePort
Unit={service}

[Install]
WantedBy=default.target
"""
}


def system(*args):
    subprocess.run([*user, *args], check=True)


def matches(dst, content):
    # Upgrade only the exact earlier unit for this same checkout.
    return (not dst.is_symlink() and dst.is_file() and
            dst.read_text() in (content, content.replace(recovery, '')))


def main():
    if sys.argv[1:] not in (['--install'], ['--remove']):
        raise SystemExit('Specify --install or --remove')
    os.umask(0o077)
    os.environ.setdefault('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')
    if any(c in str(folder) for c in ['%', '$', '"', '\n', '\r', '\\']):
        raise SystemExit('Unsupported folder name')
    for key, content in files.items():
        dst = units/key
        if dst.is_symlink() or (dst.exists() and not matches(dst, content)):
            raise SystemExit('Existing unit differs. No changes made.')
    if sys.argv[1]=='--install':
        units.mkdir(parents=True, exist_ok=True)
        for key, content in files.items():
            dst = units/key
            if not dst.exists():
                with dst.open('x') as out:
                    out.write(content)
            elif dst.read_text()!=content:
                tmp_path = None
                try:
                    with NamedTemporaryFile('w', dir=units, delete=False) as out:
                        tmp_path = out.name
                        out.write(content)
                    if not matches(dst,content):
                        raise SystemExit('Unit changed during update.')
                    os.replace(tmp_path,dst)
                    tmp_path = None
                finally:
                    if tmp_path and os.path.exists(tmp_path):
                        os.unlink(tmp_path)
        system('daemon-reload')
        system('enable','--now',trigger)
        system('restart',service)
    elif all((units/unit).exists() for unit in files):
        system('disable','--now',trigger)
        system('stop',service)
        for key, content in files.items():
            if matches(units/key,content):
                (units/key).unlink()
        system('daemon-reload')


if __name__=='__main__':
    main()

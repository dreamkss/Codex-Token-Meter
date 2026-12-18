#!/usr/bin/env python3
"""Add a single user-level desktop entry for this checkout. No autostart."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parent
app = 'local.Codex.TokenMeter'
target = Path(os.environ.get('XDG_DATA_HOME') or Path.home()/'.local/share')/'applications'/(app+'.desktop')
os.umask(0o077)
if any(ch in str(root) for ch in '\n\r"%`$\\'):
    raise SystemExit('请放在不含桌面启动器保留字符的路径中。')
if not (root/'打开刻度.sh').is_file():
    raise SystemExit('未找到窗口启动脚本。')
entry = f"""[Desktop Entry]
Version=1.0
Type=Application
Name=刻度 · Codex 用量
Comment=查看 Token 使用量和 API 等价估算
Exec=/usr/bin/sh "{root}/打开刻度.sh"
TryExec=/usr/bin/python3
Icon={root}/plugins/codex-token-meter/assets/icon.svg
Terminal=false
StartupNotify=true
StartupWMClass={app}
Categories=Utility;
Keywords=刻度;Codex;Token;用量;用量统计;ChatGPT;设置;
"""
if target.is_symlink() or (target.exists() and target.read_text(encoding='utf-8') != entry):
    raise SystemExit('发现同名的其他启动器，未覆盖。')
target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
if shutil.which('desktop-file-validate'):
    with tempfile.TemporaryDirectory() as d:
        staged = Path(d)/target.name
        staged.write_text(entry, encoding='utf-8')
        subprocess.run(['desktop-file-validate', str(staged)], check=True)
if not target.exists():
    with target.open('x', encoding='utf-8') as out:
        out.write(entry)
print(target)

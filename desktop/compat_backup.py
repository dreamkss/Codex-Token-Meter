"""Versioned, local-only recovery copies. No user profile, logs, caches or reports."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile, BadZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HOME = Path.home()
STATE = HOME/'.local/state/codex-meter-compat'
SKIN = 'codex-dream-skin-1.5.26-linux'
INSTALL = HOME/'.local/opt'/SKIN
DATA = HOME/'.local/share'/SKIN
UNITS = HOME/'.config/systemd/user'
THEME = 'local-aaa9202b1c722485c656'
NAV = 'codex-meter-navigation'
GUARD = 'codex-meter-compat'


def project_home():
    """Keep existing unit paths when the workspace was moved behind a home link."""
    alias = HOME/'chatGPT'/ROOT.name
    if alias.resolve() == ROOT:
        return alias
    return ROOT


def archive_name(path):
    # Only label files from this exact checkout with its verified home alias.
    # Always read the physical, allowlisted paths, never arbitrary link targets.
    if path.is_relative_to(ROOT):
        path = project_home()/path.relative_to(ROOT)
    return str(path.relative_to(HOME))


def prepare():
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = STATE.lstat()
    if (STATE.resolve() != STATE or not STATE.is_dir() or
            info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise PermissionError('Private state directory required')


def theme():
    key = json.loads((DATA/'selection.json').read_bytes())['key']
    if not re.fullmatch('[0-9a-f]{64}', key):
        raise ValueError('Unknown theme key')
    folder = DATA/'themes'/key
    info = json.loads((folder/'theme.json').read_bytes())
    if info.get('id') != THEME or info.get('image') != 'background.jpg':
        return None
    return folder


def sources():
    # Explicit allowlist, even when unrelated files are stored in the checkout.
    for part in ('README.md', '打开刻度.sh', '刷新看板.sh', '安装插件.sh', '安装窗口入口.py',
                 '打开侧栏.sh', '.agents/plugins/marketplace.json'):
        yield ROOT/part
    for part in ('adapter.py','connection.py','install.py','surface.js','surface.css',
                 'compat.py','compat_backup.py','compat_probe.js','install_compat.py','refresh.py'):
        yield HERE/part
    plugin = ROOT/'plugins/codex-token-meter'
    yield plugin/'plugin.json'
    yield plugin/'assets/icon.svg'
    usage = plugin/'skills/codex-usage'
    for part in ('SKILL.md','agents/openai.yaml','assets/dashboard.html','assets/sidebar.html',
                 'assets/refresh.js','scripts/panel.py','scripts/pricing.py','scripts/rollouts.py',
                 'scripts/usage.py','scripts/settings.py','scripts/settings_data.py','scripts/quality.py',
                 'scripts/benchmark.py','scripts/question_bank.py'):
        yield usage/part
    for unit in ('codex-meter-usage.service','codex-meter-usage.timer'):
        if (UNITS/unit).is_file():
            yield UNITS/unit
    for unit in (NAV+'.service', NAV+'.path', GUARD+'.service', GUARD+'.path', GUARD+'.timer'):
        yield UNITS/unit
    for part in ('manager.py','wallpaper.py','VERSION','LICENSE','NOTICE.md','icon.svg','dragon.svg',
                 'scripts/check-prefs.mjs','scripts/image-metadata.mjs','scripts/injector.mjs',
                 'assets/appearance-presets.json','assets/cdp-json.mjs','assets/dream-skin.css',
                 'assets/renderer-inject.js','assets/renderer-readiness.mjs','assets/safe-css-policy.json',
                 'assets/safe-css-validator.mjs','assets/selectors.json','assets/theme-package-validator.mjs',
                 'assets/theme-preferences.mjs','presets/preset-gothic-void-crusade/theme.json',
                 'presets/preset-gothic-void-crusade/background.jpg'):
        yield INSTALL/part
    folder = theme()
    if not folder:
        raise ValueError('Theme changed')
    yield DATA/'selection.json'
    yield DATA/'theme-preferences.json'
    yield folder/'theme.json'
    yield folder/'background.jpg'


def verified(archive):
    if archive.is_symlink():
        raise ValueError('Invalid backup path')
    with ZipFile(archive) as pack:
        manifest = json.loads(pack.read('manifest.json'))
        files = manifest['sha256']
        if (not files or sorted(pack.namelist()) != sorted([*files,'manifest.json'])
                or manifest.get('format') != 'codex-meter-compat-v1'):
            raise ValueError('Invalid manifest')
        for name, digest in files.items():
            if (Path(name).is_absolute() or '..' in Path(name).parts or
                    sha256(pack.read(name)).hexdigest() != digest):
                raise ValueError('Invalid backup')
        return manifest


def save(build, paths=None):
    content = {}
    for path in sources() if paths is None else paths:
        if (path.resolve() != path or not path.is_file() or
                path.stat().st_uid != os.getuid() or path.stat().st_size > 32*1024*1024):
            raise ValueError('Unexpected input file')
        name = archive_name(path)
        if name in content:
            raise ValueError('Duplicate archive name')
        content[name] = path.read_bytes()
    manifest = dict(format='codex-meter-compat-v1', build=build,
                    sha256={name:sha256(blob).hexdigest() for name,blob in content.items()})
    last, previous = STATE/'last-good.zip', STATE/'previous-good.zip'
    if last.is_symlink() or previous.is_symlink():
        raise ValueError('Invalid recovery path')
    prior = None
    if last.exists():
        try:
            prior = verified(last)
        except (BadZipFile, ValueError, KeyError):
            # A damaged archive must never displace the earlier recovery copy.
            pass
    if prior == manifest:
        return
    with TemporaryDirectory(dir=STATE) as tmp:
        new = Path(tmp)/'checked.zip'
        with ZipFile(new, 'x') as pack:
            for name,blob in content.items():
                pack.writestr(name, blob)
            pack.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
        new.chmod(0o600)
        if verified(new) != manifest:
            raise ValueError('Backup verification failed')
        if prior:
            old = Path(tmp)/'old.zip'
            os.link(last, old)
            os.replace(old, previous)
        os.replace(new, last)

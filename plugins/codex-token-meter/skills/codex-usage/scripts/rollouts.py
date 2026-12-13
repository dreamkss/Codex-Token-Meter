"""Read only local Codex usage counters. No network, messages or credentials in the index."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from pricing import estimate

try:
    from compression import zstd
except ImportError:
    zstd = None

DECODE_ERRORS = (OSError, EOFError, ValueError, RuntimeError) + ((zstd.ZstdError,) if zstd else ())

KEYS = ('input_tokens','cached_input_tokens','output_tokens','reasoning_output_tokens','cache_write_input_tokens','total_tokens')
ZERO = (0,)*len(KEYS)
CACHE_VERSION = 2
MAX_LINE = 4 * 1024 * 1024
UNKNOWN = '未知模型'
PRIV = re.compile(r'[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]')
KINDS = ('主会话','子代理','自动审查')
TAG = b'<!-- codex-token-meter-v1 -->'


def digest(value):
    return hashlib.blake2s(str(value).encode('utf-8','replace'), digest_size=12).hexdigest()


def label(value, fallback='未分类'):
    if not isinstance(value, str):
        return fallback
    return PRIV.sub('',value).encode('utf-8','replace').decode().strip()[:100] or fallback


def write_private(path, data, prefix=b''):
    """Atomic report creation. Do not clobber unrelated user files."""
    path = Path(path).expanduser().absolute()
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    if path.is_symlink():
        raise ValueError('输出位置不能是符号链接')
    if path.exists():
        if not path.is_file() or not prefix:
            raise ValueError('请选择其他输出文件名')
        with path.open('rb') as existing:
            if existing.read(len(prefix)) != prefix:
                raise ValueError('已存在非本插件的同名文件，请换一个输出路径')
    with tempfile.NamedTemporaryFile(mode='wb', dir=path.parent, delete=False) as fp:
        try:
            fp.write(data)
            fp.flush()
            fp.close()
            os.replace(fp.name, path)
        finally:
            Path(fp.name).unlink(missing_ok=True)
    return path


@contextmanager
def decoded(path):
    with path.open('rb') as raw:
        if path.suffix != '.zst':
            yield raw
        elif zstd is not None:
            with zstd.open(raw,'rb') as reader:
                yield reader
        else:
            binary = shutil.which('zstd')
            if not binary:
                raise ModuleNotFoundError('需要 Python 3.14 或 zstd')
            with subprocess.Popen([binary,'-dcq'], stdin=raw, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL) as proc:
                try:
                    yield proc.stdout
                finally:
                    proc.stdout.close()
                if proc.wait():
                    raise OSError('压缩文件不完整')


def relevant(reader, diag):
    """Skip arbitrary-size non-accounting payloads, including embedded images."""
    sequential = 0
    while True:
        raw = reader.readline(MAX_LINE)
        if not raw:
            break
        ordinal = sequential
        sequential += 1
        head = raw[:320]
        wanted = (b'"token_count"' in head or b'"session_meta"' in head or
                  b'"turn_context"' in head or b'"turn_started"' in head or
                  b'"task_started"' in head)
        if len(raw) >= MAX_LINE and not raw.endswith(b'\n'):
            while raw and not raw.endswith(b'\n'):
                raw = reader.readline(MAX_LINE)
            if wanted:
                diag['oversize'] += 1
            continue
        if not wanted:
            if not raw.endswith(b'\n') and raw.strip() and not raw.rstrip().endswith(b'}'):
                diag['partial_lines'] += 1
            continue
        try:
            obj = json.loads(raw)
        except (ValueError, UnicodeError, RecursionError):
            diag['malformed'] += 1
            continue
        if isinstance(obj,dict) and isinstance(obj.get('payload'),dict):
            yield ordinal, obj.get('timestamp'), obj.get('type'), obj['payload']


def usage(value):
    if not isinstance(value,dict) or not any(k in value for k in ('input_tokens','output_tokens','total_tokens')):
        return None
    if not all(type(value.get(k,0)) is int and 0 <= value.get(k,0) < 2**53 for k in KEYS):
        return None
    inp,cached,out,reason,write,total = (value.get(k,0) for k in KEYS)
    if 'total_tokens' not in value:
        total = inp + out
    return (inp,cached,out,reason,write,total)


def parse_time(value):
    if not isinstance(value,str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace('Z','+00:00'))
        if dt.tzinfo:
            return int(dt.timestamp()*1_000_000)
    except (OSError,ValueError,OverflowError):
        pass
    return None


def category(meta):
    source = meta.get('source')
    if isinstance(source,dict) and 'subagent' in source:
        sub = source['subagent']
        if sub=='guardian' or (isinstance(sub,dict) and sub.get('other')=='guardian'):
            return KINDS[2]
        return KINDS[1]
    if meta.get('parent_thread_id') or source=='subagent':
        return KINDS[1]
    return KINDS[0]


def project(cwd):
    if not cwd or not isinstance(cwd,str):
        return '未分类',''
    cleaned = cwd.rstrip('/\\')
    return label(re.split(r'[/\\]',cleaned)[-1], '根目录'), digest(cleaned)


def scan(path):
    diag = Counter()
    file_id = re.sub(r'\.jsonl(?:\.zst)?$', '', path.name)
    thread = root = file_id
    has_header = False
    kind, boundary, created, fork = KINDS[0], 0, None, False
    model, turn = UNKNOWN, ''
    folder, folder_id = project(None)
    projects = {}
    model_set = {}
    events = []
    prev, prev_single = ZERO, None
    with decoded(path) as reader:
        for i, timestamp, typ, p in relevant(reader, diag):
            if typ == 'session_meta':
                if has_header:
                    # A fork may contain a copy of the parent's header.
                    continue
                has_header = True
                thread = str(p.get('id') or p.get('session_id') or file_id)
                root = str(p.get('session_id') or thread)
                kind = category(p)
                fork = bool(p.get('forked_from_id') or p.get('parent_thread_id') or kind!=KINDS[0])
                start = p.get('subagent_history_start_ordinal')
                boundary = start if type(start) is int and start>=0 else 0
                created = parse_time(p.get('timestamp'))
                model = label(p.get('model'),UNKNOWN)
                folder, folder_id = project(p.get('cwd'))
                continue
            if typ == 'turn_context' or (typ=='event_msg' and p.get('type') in ('turn_started','task_started')):
                if p.get('model'):
                    model = label(p.get('model'),UNKNOWN)
                if p.get('cwd') and i>=boundary:
                    folder, folder_id = project(p.get('cwd'))
                turn = str(p.get('turn_id') or turn)
                continue
            if typ!='event_msg' or p.get('type')!='token_count':
                continue
            info = p.get('info')
            if not isinstance(info,dict):
                diag['empty'] += 1
                continue
            total = usage(info.get('total_token_usage'))
            last = usage(info.get('last_token_usage'))
            ts = parse_time(timestamp)
            if total is None and last is None:
                diag['empty'] += 1
                continue
            baseline = prev
            if total is not None:
                prev = total
            if i < boundary or (fork and ts is not None and created is not None and ts < created):
                # Prime the cumulative baseline but never charge copied parent events.
                diag['inherited'] += 1
                continue
            if ts is None:
                diag['malformed'] += 1
                continue
            if total is not None:
                if total[-1] == baseline[-1]:
                    diag['repeated'] += 1
                    continue
                delta = tuple(a-b for a,b in zip(total,baseline))
                if total[-1] < baseline[-1]:
                    diag['resets'] += 1
                    delta = last or total
                elif fork and baseline==ZERO and last and total[-1]>last[-1]:
                    diag['inherited'] += 1
                    delta = last
                elif min(delta)<0 or delta[1]>delta[0] or delta[3]>delta[2]:
                    diag['inconsistent'] += 1
                    if last and last[-1]==delta[-1]:
                        delta = last
                elif last and delta != last:
                    diag['gaps'] += 1
                prev_single = (ts,turn,last)
            else:
                if prev_single==(ts,turn,last):
                    diag['repeated'] += 1
                    continue
                prev_single = (ts,turn,last)
                delta = last
                prev = tuple(a+b for a,b in zip(prev,delta))
                diag['last_only'] += 1
            if delta[-1]<=0:
                continue
            inp,cached,out,reason,write,amount = delta
            if min(inp,out)<0 or not 0<=cached<=inp or not 0<=reason<=out or inp+out!=amount:
                diag['unallocated'] += 1
                # Retain the exact recorded total without inventing an input/output split.
                inp = cached = out = reason = 0
            active = label(p.get('model') or info.get('model'),model)
            mid = model_set.setdefault(active,len(model_set))
            pid = projects.setdefault((folder,folder_id),len(projects))
            events.append((ts,mid,pid,inp,cached,out,reason,write,amount))
    return {'id':digest(thread),'root':digest(root),'short':short_id(thread),'session':short_id(root),
            'kind':kind,'models':list(model_set),'projects':list(projects),'events':events,'diag':diag}


def short_id(s):
    return s[-8:] if re.fullmatch(r'[A-Za-z0-9_-]{8,}',s) else digest(s)[:8]


def filelist(home,diag):
    for root in ('sessions','archived_sessions'):
        base = home / root
        if base.is_symlink():
            diag['skipped_links']+=1
            continue
        if not base.exists():
            continue
        def failed(_):
            diag['unreadable']+=1
        for directory,dirs,files in os.walk(base,onerror=failed,followlinks=False):
            for filename in sorted(files):
                if not filename.endswith(('.jsonl','.jsonl.zst')):
                    continue
                path=Path(directory)/filename
                try:
                    st=path.lstat()
                    if not stat.S_ISREG(st.st_mode):
                        diag['skipped_links']+=1
                        continue
                    yield path, digest((path.relative_to(home),st.st_ino,st.st_dev,st.st_size,st.st_mtime_ns,st.st_ctime_ns))
                except OSError:
                    failed(None)


def collect(home, cache=None):
    old, fresh, by_thread = {},{},{}
    d=Counter()
    prefix=b'{"meter_cache":'
    if cache and cache.is_file() and not cache.is_symlink():
        try:
            raw=json.loads(cache.read_bytes())
            if isinstance(raw,dict) and raw.get('meter_cache')==CACHE_VERSION and isinstance(raw.get('files'),dict):
                old=raw['files']
        except (OSError,ValueError,RecursionError):
            d['cache_rebuilt']+=1
    for path,key in filelist(home,d):
        d['files']+=1
        d['compressed']+=path.suffix=='.zst'
        item=old.get(key)
        if not isinstance(item,dict) or not {'id','kind','events','diag','projects','models','short','session','root'}<=item.keys():
            try:
                item=scan(path)
            except ModuleNotFoundError:
                d['zstd_missing']+=1
                continue
            except DECODE_ERRORS:
                d['unreadable']+=1
                continue
        else:
            d['cached_files']+=1
        fresh[key]=item
        tid=item['id']
        if tid in by_thread:
            d['duplicate_files']+=1
            # When both compressed/archive and plain replicas exist, count a single most complete copy.
            def rank(v):
                return sum(e[-1] for e in v['events']),len(v['events'])
            if rank(item)<=rank(by_thread[tid]):
                continue
        by_thread[tid]=item
    if cache and (fresh.keys()!=old.keys() or d['cache_rebuilt']):
        try:
            write_private(cache,json.dumps({'meter_cache':CACHE_VERSION,'files':fresh},ensure_ascii=False,separators=(',',':')).encode(),prefix)
        except (OSError,ValueError):
            d['cache_disabled']+=1
    for item in by_thread.values():
        d.update(item['diag'])
        d['threads']+=1
        if not item['events']:
            d['empty_threads']+=1
    return list(by_thread.values()),d


def buckets(threads, tz, anonymize=False):
    """One nonoverlapping row per local hour, project, model and thread."""
    names=defaultdict(set)
    for entry in threads:
        for name,ident in entry['projects']:
            names[name].add(ident)
    grouped=defaultdict(lambda:[0]*10)
    for entry in threads:
        folders=[]
        for name,ident in entry['projects']:
            if anonymize and ident:
                name='项目 '+ident[:6]
            elif len(names[name])>1:
                name=name+' · '+ident[:6]
            folders.append(name)
        for ts,mid,pid,inp,cached,out,reason,write,total in entry['events']:
            local=datetime.fromtimestamp(ts/1e6,tz)
            model=entry['models'][mid]
            kind=KINDS[2] if model=='codex-auto-review' else entry['kind']
            key=(local.date().isoformat(),local.hour,model,folders[pid],entry['session'],entry['short'],kind)
            row=grouped[key]
            nano,unpriced,long=estimate(model,inp,cached,write,out,total)
            for j,number in enumerate((inp,cached,out,reason,total,1,nano,unpriced,long,max(0,write))):
                row[j]+=number
    return [(*k,*v) for k,v in sorted(grouped.items())]


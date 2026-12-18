"""Parallel local tests with explicit, per-model reference populations."""
from datetime import datetime
import json
import math
from pathlib import Path
import re
import secrets
import statistics
import unicodedata
from zoneinfo import ZoneInfo

import quality
from question_bank import generate, RUBRIC
from rollouts import write_private

FILE='model-benchmark-v2.json'
HEADER=b'{"meter_benchmark":2,'
BASE=5
KEEP=60
# t_(0.975,4), two-sided CI of the reference mean, never a single-score cutoff.
T_CRITICAL=2.7764451052
N=sum(n for _,n,_ in RUBRIC)
assert sum(w for _,_,w in RUBRIC)==100 and N==20
ID_RE=re.compile(r'K[0-9A-F]{10}')
PROFILE_RE=re.compile(r'[\w./:+-]{1,90}@[a-z_0-9-]{1,20}')
UNASSIGNED='unknown@unknown'
MODES={'fresh':'新会话','context':'已有会话'}


def label(profile):
    if profile==UNASSIGNED:
        return '设置未记录 · 仅供对照'
    model,effort=profile.split('@')
    name=quality.EFFORT.get(effort)
    return f'{model} · {name} ({effort})' if name else f'{model} · {effort}'


def profile_of(item):
    key=f"{item.get('model')}@{item.get('effort')}"
    return key if (item.get('model') and item.get('effort') and
                   'unknown' not in key.split('@') and PROFILE_RE.fullmatch(key)) else UNASSIGNED


def parts(bits):
    start=0
    for name,n,weight in RUBRIC:
        yield name,n,weight,bits[start:start+n].count('1')
        start+=n


def total(bits):
    return sum(weight*correct/n for _,n,weight,correct in parts(bits))


def valid_ticket(value):
    return isinstance(value,str) and bool(ID_RE.fullmatch(value))


def parse(reply):
    if not isinstance(reply,str) or len(reply)>1024:
        raise ValueError('请粘贴本次测验的整行回复')
    line=unicodedata.normalize('NFKC',reply).strip()
    line=re.sub(r'^\x60{3}(?:text|plaintext)?\s*|\s*\x60{3}$','',line,flags=re.I)
    fields=[s.strip() for s in line.split('|')]
    if len(fields)!=N+1 or not valid_ticket(fields[0].upper()):
        raise ValueError('需要卷号和 20 个答案，请用 | 分隔。格式不符未计分。')
    if not all(re.fullmatch(r'[A-Za-z0-9?-]{1,32}',s) for s in fields[1:]):
        raise ValueError('只粘贴卷号与答案，不含解释或题号。未计分。')
    return fields[0].upper(),fields[1:]


def read(path):
    if path.is_symlink():
        raise ValueError('成绩文件不能为链接')
    if not path.exists():
        return {}
    if not path.is_file() or path.stat().st_size>4*1024*1024:
        raise ValueError('成绩文件不可用')
    raw=path.read_bytes()
    try:
        if not raw.startswith(HEADER):
            raise ValueError()
        state=json.loads(raw)['groups']
        if not isinstance(state,dict):
            raise ValueError()
        seen=set()
        for key,group in state.items():
            if not PROFILE_RE.fullmatch(key) or not isinstance(group,dict):
                raise ValueError()
            rows=group['rows']
            if not isinstance(rows,list) or len(rows)>KEEP+BASE:
                raise ValueError()
            pending=group.get('pending')
            for r in rows+([pending] if pending is not None else []):
                if (not isinstance(r,dict) or not valid_ticket(r['id']) or
                        r['id'] in seen or r['mode'] not in MODES):
                    raise ValueError()
                seen.add(r['id'])
                if r is pending:
                    if not re.fullmatch('[0-9a-f]{32}',r['seed']):
                        raise ValueError()
                else:
                    if not re.fullmatch(r'[01]{20}',r['bits']):
                        raise ValueError()
                    if datetime.fromisoformat(r['at']).tzinfo is None:
                        raise ValueError()
        return state
    except (TypeError,KeyError,ValueError,RecursionError,OverflowError):
        raise ValueError('成绩文件格式异常，已保留原文件') from None


def stats(rows,now,known=True):
    """First five fresh forms define the frozen baseline; never include the evaluated form."""
    fresh=[r for r in rows if r['mode']=='fresh'] if known else []
    base=fresh[:BASE]
    trials=fresh[BASE:]
    scores=[total(r['bits']) for r in base]
    calibrated=len(scores)==BASE
    avg=statistics.mean(scores) if scores else None
    sd=statistics.stdev(scores) if len(scores)>1 else None
    ci=None
    line=None
    streak=0
    if calibrated:
        if sd>0:
            radius=T_CRITICAL*sd/math.sqrt(BASE)
            ci=[max(0,avg-radius),min(100,avg+radius)]
        line=avg-max(10,2*sd)
        for item in reversed(trials):
            if total(item['bits'])>line:
                break
            streak+=1
    if not known:
        status='档位未知 · 仅作对照'
    elif not calibrated:
        status=f'建立基准中 · {len(scores)}/{BASE}'
    elif streak>=2:
        status=f'连续 {streak} 次偏低 · 建议复测'
    elif streak:
        status='单次偏低 · 等待复测'
    elif trials:
        status='近期新会话未触发预警'
    else:
        status='基准已建立 · 等待新测验'
    last=rows[-1] if rows else None
    current=total(last['bits']) if last else None
    baseline_entry=bool(last and last in base)
    comparable=calibrated and last and not baseline_entry
    diff=current-avg if comparable else None
    def local(item):
        return datetime.fromisoformat(item['at']).astimezone(now.tzinfo)
    today=[total(r['bits']) for r in trials if local(r).date()==now.date()]
    reference=f'用同一设置完成 {BASE} 次新会话测验后开始比较。'
    if not known:
        reference='没有完整模型及推理档位，成绩不纳入基准。'
    elif scores:
        reference=f'基准均分 {avg:.1f}'
        if sd is not None:
            reference+=f' · 标准差 {sd:.1f}'
        if ci:
            reference+=f' · 均值的近似 95% 置信区间 {ci[0]:.1f}–{ci[1]:.1f}'
        elif calibrated:
            reference+=' · 五次同分，无法估计区间'
        else:
            reference+=' · 采集中，暂不预警'
    daily='今天暂无基准建立后的新会话成绩'
    if today:
        mean=statistics.mean(today)
        daily=f'今天 {len(today)} 次新会话均分 {mean:.1f} · 较基准 {mean-avg:+.1f} 分'
    dims=[]
    for idx,(name,n,weight,hits) in enumerate(parts(last['bits'] if last else '0'*N)):
        ref=None
        if comparable:
            ref=statistics.mean(list(parts(r['bits']))[idx][3]*100/n for r in base)
        dims.append(dict(name=name,weight=weight,n=n,hits=hits if last else None,
                         baseline=round(ref,1) if ref is not None else None))
    history=[]
    for item in rows[-10:]:
        kind='基准' if item in base else MODES[item['mode']]
        history.append(dict(at=local(item).strftime('%m-%d %H:%M'),score=total(item['bits']),kind=kind))
    wrong=[str(i+1) for i,ch in enumerate(last['bits']) if ch=='0'] if last else []
    caption='暂无成绩'
    if last:
        caption=f"{history[-1]['kind']} · {current:g} / 100"
        if diff is not None:
            caption+=f' · 较基准 {diff:+.1f} 分'
        if last['mode']=='context':
            caption+=' · 不计入预警'
    threshold=''
    if calibrated:
        threshold=(f'新会话分数 ≤ {line:.1f} 计为偏低。连续 2 次才提示。' if line>=0
                   else '基准分散或均分过低，当前条件下无法触发偏低预警。')
    return dict(status=status,calibrated=calibrated,baselineCount=len(base),mean=avg,sd=sd,
                ci=ci,cutoff=line,streak=streak,alert=streak>=2,current=current,delta=diff,
                caption=caption,reference=reference,today=daily,threshold=threshold,
                dimensions=dims,history=history,
                errors=('错题 '+ '、'.join(wrong) if wrong else '全部答对') if last else '')


def dashboard(folder,signals,tz):
    try:
        state=read(Path(folder)/FILE)
        keys=list(dict.fromkeys([profile_of(s) for s in signals]+list(state)))
        if not keys:
            keys.append(UNASSIGNED)
        now=datetime.now(ZoneInfo(tz))
        groups=[]
        for key in keys:
            group=state.get(key,{})
            paper=group.get('pending')
            pending=None
            if paper:
                prompt,_=generate(paper['seed'],paper['id'])
                pending=dict(id=paper['id'],mode=paper['mode'],prompt=prompt)
            groups.append(dict(key=key,label=label(key),pending=pending,
                               **stats(group.get('rows',[]),now,key!=UNASSIGNED)))
        old=quality.tests(folder)
        legacy=[old['title'],*old['history']] if old.get('history') or old.get('failed') else []
        return dict(groups=groups,legacy=legacy)
    except (OSError,ValueError,KeyError,OverflowError):
        return dict(groups=[],legacy=[],problem='无法读取测验记录，原文件已保留。用量统计仍可使用。')


def submit(folder,signals,tz,request):
    """Explicit local actions only. Never run the response, store it or send the key to the UI."""
    path=Path(folder)/FILE
    if not isinstance(request,dict):
        raise ValueError('无效的测验操作')
    kind=request.get('kind')
    key=request.get('profile')
    if not isinstance(key,str) or not PROFILE_RE.fullmatch(key):
        raise ValueError('请选择模型和推理档位')
    if kind=='paper' and set(request)=={'kind','profile','mode','previous'} and request['mode'] in ('fresh','context'):
        answer=None
    elif kind=='grade' and set(request)=={'kind','profile','reply'}:
        ticket,answer=parse(request['reply'])
    else:
        raise ValueError('无效的测验操作')
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with quality.locked(path.parent):
        state=read(path)
        allowed={profile_of(s) for s in signals} or {UNASSIGNED}
        if key not in allowed and key not in state:
            raise ValueError('该设置未在最近会话中找到，请刷新后选择')
        group=state.setdefault(key,{'rows':[]})
        pending=group.get('pending')
        if answer is None:
            if request['previous']!=(pending['id'] if pending else None):
                raise ValueError('试卷已变化，请先刷新')
            group['pending']=dict(id='K'+secrets.token_hex(5).upper(),seed=secrets.token_hex(16),
                                  mode=request['mode'])
        else:
            if not pending or pending['id']!=ticket:
                raise ValueError('卷号与当前组不符、试卷已更换或已经评分。未计分。')
            _,expected=generate(pending['seed'],ticket)
            bits=''.join('1' if a==b else '0' for a,b in zip(answer,expected))
            now=datetime.now(ZoneInfo(tz))
            rows=group['rows']
            rows.append(dict(id=ticket,at=now.isoformat(timespec='seconds'),mode=pending['mode'],bits=bits))
            # Preserve the first five fresh references and the most recent sixty attempts.
            keep={r['id'] for r in [e for e in rows if e['mode']=='fresh'][:BASE]}
            keep.update(r['id'] for r in rows[-KEEP:])
            group['rows']=[r for r in rows if r['id'] in keep]
            del group['pending']
        blob=json.dumps(dict(meter_benchmark=2,groups=state),separators=(',',':')).encode()
        if len(blob)>4*1024*1024:
            raise ValueError('成绩文件已满，未写入新记录')
        write_private(path,blob,HEADER)
    return dashboard(folder,signals,tz)

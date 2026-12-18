"""Local, descriptive signals and an explicit, fixed-answer mini test. No chat access."""
from datetime import datetime
from contextlib import contextmanager, nullcontext
import os
from pathlib import Path
import json
import re
import statistics
import unicodedata

PROMPT = """请独立完成这 8 题，不使用搜索、代码、计算器或其他工具。不解释，只返回一行 8 个答案，用半角竖线 | 分隔。数字用十进制整数，字母用大写，不加序号和单位。
1. (137×29−58)÷5 的结果除以 17 的余数是多少？
2. 序列 K2 A7 K4 C2 A1 B9 C8 中每个字母只保留最后一次，再删掉数字小于 4 的项。按数字升序，拼接剩下的字母。
3. 宝石在 A、B、C、D 四盒之一。四句话中只有一句为真。“在 B 或 D”“在 A”“不在 D”“在 C”。写出盒子字母。
4. 把 SABLE 循环左移两位，再反转整个字符串，最后把 A 换成 7、E 换成 4。输出结果。
5. 从 (0,0) 到 (4,3)，每步只向右或向上走一格，不能经过 (2,1)。有几种路线？
6. 初值为 7。每一步若当前值为奇数则乘 3 加 1，否则除以 2。做满 5 步后是多少？
7. 在 1 到 120（含）中，恰能被 4 和 6 中的一个整除，且不能被 5 整除的整数有几个？
8. 五个任务的执行区间为 [1,4)、[2,6)、[4,9)、[5,7)、[7,8)。同一时刻最多有几个任务在执行？"""
KEY = ('1','KCB','D','7S4LB','17','52','24','3')
TOPICS = ('算术','筛选','逻辑','字符变换','路径','迭代','计数','区间')
HEADER = b'{"meter_test_v1":'
EFFORT = {'none':'无','minimal':'最低','low':'低','medium':'中','high':'高','xhigh':'超高','max':'最高'}


def observe(state, ts, typ, p, compactions):
    """At most eight turn settings per thread, no message text, prompts or turn IDs."""
    if not ts:
        return
    event = p.get('type') if typ=='event_msg' else None
    if typ=='compacted' or event=='context_compacted':
        # A compacted record and an event_msg may share a timestamp. Keep only
        # the count and latest time in the persistent index.
        compactions.add(ts)
        state['compact'] = max(ts,state.get('compact',ts))
        state['compact_count'] = len(compactions)
    elif typ=='turn_context':
        collaboration = p.get('collaboration_mode')
        cfg = collaboration.get('settings') if isinstance(collaboration,dict) else None
        cfg = cfg if isinstance(cfg,dict) else {}
        model = p.get('model') or cfg.get('model')
        effort = p.get('effort') or p.get('reasoning_effort') or cfg.get('reasoning_effort')
        if not isinstance(model,str) or not re.fullmatch(r'[\w./:+-]{1,90}',model):
            model = None
        if not isinstance(effort,str) or not re.fullmatch('[a-z_0-9-]{1,20}',effort):
            effort = None
        turns = state.setdefault('turns',[])
        turns.append([ts,model,effort])
        del turns[:-8]
    elif event=='token_count':
        info = p.get('info')
        if not isinstance(info,dict):
            return
        last,limit = info.get('last_token_usage'),info.get('model_context_window')
        value = last.get('input_tokens') if isinstance(last,dict) else None
        if type(limit) is int and type(value) is int and 0 <= value and limit>0:
            state['input'] = [ts,value,limit]


def signals(threads,tz):
    """Compare only within each primary thread, independent of the selected billing dates."""
    rows = []
    def stamp(t):
        return datetime.fromtimestamp(t/1e6,tz).strftime('%m-%d %H:%M')
    def effort(x):
        return EFFORT.get(x,x or '未记录')
    for item in threads:
        if item.get('kind')!='主会话':
            continue
        state=item.get('quality') or {}
        turns=state.get('turns',[])
        if not turns:
            continue
        started,model,level=turns[-1]
        last,used,limit=state.get('input',[0,0,0])
        compact=state.get('compact',0)
        when=max(started,last,compact)
        detail=[]
        for left,right in reversed(list(zip(turns,turns[1:]))):
            t,b,y=right
            _,a,x=left
            if a and b and a!=b:
                detail.append(stamp(t)+'  模型 '+a+' → '+b)
            if x and y and x!=y:
                detail.append(stamp(t)+'  推理档位 '+effort(x)+' → '+effort(y))
        if compact:
            detail.append(f"上下文压缩记录 {state.get('compact_count',1)} 条 · 最近一次 {stamp(compact)}")
        if not detail:
            detail=['可比较的记录不足' if len(turns)<2 or not (model and level) else
                    f'最近 {len(turns)} 条设置记录未见模型或推理档位切换']
        desc=(model or '模型未记录')+' · 推理档位 '+effort(level)
        if limit and last>=max(started,compact):
            desc+=f' · 最近输入 {used:,} / 窗口 {limit:,}'
        rows.append((when,dict(title='主会话 …'+item['short']+' · '+stamp(when),
                               model=model,effort=level,
                               summary=desc,changes=detail[:4] if not compact else detail[:-1][:3]+detail[-1:])))
    return [x for _,x in sorted(rows,key=lambda pair:pair[0],reverse=True)[:5]]


def score(text):
    if not isinstance(text,str) or len(text)>512:
        raise ValueError('请粘贴一行答案')
    value=unicodedata.normalize('NFKC',text).strip()
    fenced=re.fullmatch(r'\x60{3}(?:text|plaintext)?\s*\n([^\n]+)\n\x60{3}',value,re.I)
    if fenced:
        value=fenced.group(1).strip()
    items=[x.strip().upper() for x in value.split('|')]
    if len(items)!=len(KEY) or not all(re.fullmatch('[A-Z0-9?-]{1,24}',x) for x in items):
        raise ValueError('需要 8 个答案，用 | 分隔，不含题号或解释。格式不符不计分。')
    return [v==k for v,k in zip(items,KEY)]


def read_history(path):
    if path.is_symlink():
        raise ValueError('无效的成绩文件')
    if not path.exists():
        return []
    if not path.is_file() or path.stat().st_size>16384:
        raise ValueError('无效的成绩文件')
    raw=path.read_bytes()
    if not raw.startswith(HEADER):
        raise ValueError('无效的成绩文件')
    rows=json.loads(raw)['meter_test_v1']
    if not isinstance(rows,list) or len(rows)>30:
        raise ValueError('无效的成绩文件')
    for item in rows:
        if (not isinstance(item,dict) or not re.fullmatch(r'\d{4}-\d\d-\d\d \d\d:\d\d',str(item.get('time')))
                or not isinstance(item.get('ok'),list) or len(item['ok'])!=len(KEY)
                or not all(type(x) is bool for x in item['ok'])):
            raise ValueError('无效的成绩文件')
    return rows


@contextmanager
def locked(folder):
    if os.name!='posix':
        yield
        return
    import fcntl
    fd=os.open(folder,os.O_RDONLY|os.O_DIRECTORY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def tests(folder, reply=None):
    from rollouts import write_private
    result=score(reply) if reply is not None else None
    path=Path(folder)/'model-tests.json'
    try:
        if reply is not None:
            path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        # Serialize explicit submissions from the integrated and standalone windows.
        with (locked(path.parent) if reply is not None else nullcontext()):
            rows=read_history(path)
            if reply is not None:
                rows=([dict(time=datetime.now().strftime('%Y-%m-%d %H:%M'),ok=result)]+rows)[:30]
                raw=json.dumps(dict(meter_test_v1=rows),separators=(',',':')).encode()
                write_private(path,raw,HEADER)
    except (OSError,ValueError,TypeError,KeyError):
        return dict(title='无法读取或保存成绩，请检查本机报告目录',history=[],errors='',failed=True)
    if not rows:
        return dict(title='暂无成绩',history=[],errors='')
    scores=[sum(r['ok']) for r in rows]
    title=f'最近一次 {scores[0]} / 8'
    if len(rows)>=4:
        avg=statistics.mean(scores[1:4])
        title+=f' · 此前 3 次平均 {avg:.1f} · 本次差值 {scores[0]-avg:+.1f}'
    wrong=[str(i+1)+' '+TOPICS[i] for i,ok in enumerate(rows[0]['ok']) if not ok]
    return dict(title=title,errors='错题  '+'、'.join(wrong) if wrong else '本次全部答对',
                history=[r['time']+'   '+str(s)+' / 8' for r,s in zip(rows[:5],scores)])

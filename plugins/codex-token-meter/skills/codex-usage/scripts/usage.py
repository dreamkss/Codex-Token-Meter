#!/usr/bin/env python3
"""刻度 — local, read-only Codex usage reports."""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, date, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from rollouts import TAG, KINDS, buckets, collect, write_private
from pricing import PRICE_DATE, RATES

METRICS = ('input','cached','output','reasoning','total','records','api_nano_usd','unpriced_tokens','long_requests','cache_write')
GROUPS = {'day':0,'model':2,'project':3,'session':4,'thread':5,'source':6}
TITLES = {'day':'日期','model':'模型','project':'项目','session':'会话','thread':'线程','source':'来源'}
PERIODS = ('today','7d','30d','month','all')
SOURCES = dict(zip(('primary','agent','review'),KINDS))


def cli(argv=None):
    p=argparse.ArgumentParser(description='按本机 Codex 用量事件汇总 token。所有日期均含首尾两天。')
    p.add_argument('--home',type=Path,default=Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex'),help='Codex 数据根目录，默认使用 CODEX_HOME 或 ~/.codex')
    p.add_argument('--tz',default=os.environ.get('TZ') or 'America/New_York',help='IANA 时区，例如 America/New_York')
    p.add_argument('--period',choices=PERIODS,default='7d')
    p.add_argument('--from',dest='since',type=date.fromisoformat,metavar='YYYY-MM-DD')
    p.add_argument('--to',dest='until',type=date.fromisoformat,metavar='YYYY-MM-DD')
    p.add_argument('--group',choices=GROUPS,default='model')
    p.add_argument('--limit',type=int,default=10,help='终端列出的组数，0 表示不限制')
    p.add_argument('--model',help='精确匹配模型名')
    p.add_argument('--project',help='精确匹配项目目录短名')
    p.add_argument('--session',help='会话 ID 或最后 8 位，包含该会话下的子线程')
    p.add_argument('--source',choices=['all','work',*SOURCES],default='all',help='work 排除自动审查')
    p.add_argument('--format',choices=['text','json','csv'],default='text')
    p.add_argument('--html',type=Path,help='写入可筛选的本地快照，内含全部日期，命令行筛选决定初始视图')
    p.add_argument('--sidebar',type=Path,help='写入紧凑的用量侧栏，始终展示本机全部来源')
    p.add_argument('--quiet',action='store_true',help='仅输出统计提示和错误，用于定时更新')
    p.add_argument('--cache',type=Path,help='可选的本地索引路径，用于跳过未变化的日志')
    p.add_argument('--anonymous',action='store_true',help='隐藏目录短名并替换会话与线程短号')
    args=p.parse_args(argv)
    if args.anonymous and (args.project or args.session or args.cache):
        p.error('匿名模式不接受按项目或会话筛选，也不使用本机索引')
    if args.limit<0:
        p.error('--limit 不能小于 0')
    if args.since and args.until and args.since>args.until:
        p.error('起始日期晚于结束日期')
    if any(p and p.suffix.lower()!='.html' for p in (args.html,args.sidebar)):
        p.error('看板输出文件需为 .html')
    if args.html and args.sidebar and args.html.expanduser().resolve()==args.sidebar.expanduser().resolve():
        p.error('完整看板和侧栏不能写入同一文件')
    if args.cache and args.cache.suffix.lower() not in ('.cache','.idx'):
        p.error('索引文件需以 .cache 或 .idx 结尾')
    return args


def sum_rows(rows):
    values=dict.fromkeys(METRICS,0)
    sessions=set()
    for row in rows:
        for column,number in zip(METRICS,row[7:]):
            values[column]+=number
        sessions.add(row[4])
    values['uncached_input']=values['input']-values['cached']
    values['excluding_cache']=values['total']-values['cached']
    values['sessions']=len(sessions)
    nano=values.pop('api_nano_usd')
    values['api_usd']=None if values['total'] and values['unpriced_tokens']==values['total'] else nano/1_000_000_000
    return values


def summary(rows,by,limit):
    grouped=defaultdict(list)
    for row in rows:
        grouped[row[GROUPS[by]]].append(row)
    result=[dict(name=name,**sum_rows(items)) for name,items in grouped.items()]
    if by=='day':
        result.sort(key=lambda item:item['name'],reverse=True)
    else:
        result.sort(key=lambda item:(-item['total'],item['name']))
    return result[:limit or None]


def boundaries(period,today,earliest):
    if period=='month':
        return today.replace(day=1)
    if period=='all':
        return earliest
    return today-timedelta(days={'today':0,'7d':6,'30d':29}[period])


def document(data,view='dashboard'):
    assets=Path(__file__).resolve().parent.parent/'assets'
    template=(assets/(view+'.html')).read_text(encoding='utf-8')
    if '/*METER_REFRESH*/' in template:
        template=template.replace('/*METER_REFRESH*/',(assets/'refresh.js').read_text(encoding='utf-8'))
    safe=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')
    assert template.count('/*METER_DATA*/')==1
    report=template.replace('/*METER_DATA*/',safe)
    return TAG+b'\n'+report.encode('utf-8')


def render(data,filename,view='dashboard'):
    return write_private(filename,document(data,view),TAG)


def money(item):
    usd=item['api_usd']
    cost='暂无报价' if usd is None else ('< $0.01' if 0<usd<0.01 else f'${usd:,.2f}')
    if item['unpriced_tokens']:
        cost+='（另有 {:,} tokens 未计价）'.format(item['unpriced_tokens'])
    return cost


def plain(result):
    total=result['total']
    print('刻度 · Codex 用量   {} — {}   {}'.format(result['from'],result['to'],result['tz']))
    print('共 {:,} tokens     {:,} 个会话    {:,} 条用量增量'.format(total['total'],total['sessions'],total['records']))
    print('输入 {:,}（其中缓存 {:,}）   输出 {:,}（其中推理 {:,}）'.format(total['input'],total['cached'],total['output'],total['reasoning']))
    print('扣除缓存输入后 {:,} tokens'.format(total['excluding_cache']))
    print('API 等价估算 · Standard · 美元  '+money(total))
    print('  ·  '.join(f"{title} {result['periods'][period]['total']:,}" for title,period in [('今天','today'),('近 7 天','7d'),('本月','month'),('累计','all')]))
    if result['groups']:
        print('\n按'+TITLES[result['group']]+'统计')
        for item in result['groups']:
            print("  {:>17,}   {}   {}".format(item['total'],item['name'],money(item)))
    print('\n本机记录快照 · 含已归档记录 · 按 '+PRICE_DATE+' 价格估算，不代表实付费用或套餐额度')
    if result.get('html'):
        print('看板  '+result['html'])
    if result.get('sidebar'):
        print('侧栏  '+result['sidebar'])


def spreadsheet_safe(s):
    return "'"+s if s.lstrip().startswith(('=','+','-','@')) else s


def main(args, *, native=False, reuse=False, publish=False):
    tz=ZoneInfo(args.tz)
    home=args.home.expanduser().resolve()
    if not home.is_dir():
        raise ValueError('Codex 数据根目录不存在')
    for output in (args.html,args.sidebar,args.cache):
        if output and any(output.expanduser().resolve().is_relative_to(home/k) for k in ('sessions','archived_sessions')):
            raise ValueError('请选择会话目录以外的输出位置')
    threads,diagnostics=collect(home,args.cache.expanduser() if args.cache else None,
                                 reuse=reuse,publish=publish)
    if args.anonymous:
        for item in threads:
            item['session']=item['root'][:8]
            item['short']=item['id'][:8]
    rows=buckets(threads,tz,args.anonymous)
    now=(datetime.fromtimestamp(diagnostics['snapshot_epoch'],tz)
         if 'snapshot_epoch' in diagnostics else datetime.now(tz))
    today=now.date()
    first=min(today,date.fromisoformat(rows[0][0])) if rows else today
    session=args.session[-8:] if args.session else None
    def keep(r):
        return (not args.project or r[3]==args.project) and (not args.model or r[2]==args.model) and (
            not session or r[4]==session) and (args.source=='all' or
            (args.source=='work' and r[6]!=KINDS[2]) or SOURCES.get(args.source)==r[6])
    filtered=list(filter(keep,rows))
    def overview(source):
        periods={}
        for period in PERIODS:
            start=boundaries(period,today,first).isoformat()
            periods[period]=sum_rows(row for row in source if start<=row[0]<=today.isoformat())
        return periods
    periods=overview(filtered)
    custom=bool(args.since or args.until)
    end=(args.until or today).isoformat()
    start=(args.since or (min(first,args.until or today) if custom else boundaries(args.period,today,first))).isoformat()
    if end<start:
        raise ValueError('起始日期晚于结束日期')
    chosen=[row for row in filtered if start<=row[0]<=end]
    result={'from':start,'to':end,'tz':tz.key,'as_of':now.isoformat(timespec='seconds'),
            'total':sum_rows(chosen),'periods':periods,'group':args.group,'price_date':PRICE_DATE,
            'groups':summary(chosen,args.group,args.limit),'diagnostics':diagnostics}
    flags={'zstd_missing':'缺少 zstd 支持的文件','unreadable':'未能读取的文件','skipped_links':'跳过的链接或特殊文件',
           'malformed':'损坏的统计记录','partial_lines':'未写完的行','oversize':'超长元数据行',
           'unallocated':'仅计入总数的记录','resets':'计数重置','gaps':'累计差额与单次不符',
           'cache_disabled':'索引未保存','inconsistent':'计数分项不一致'}
    warnings=[f'{title} {diagnostics[key]}' for key,title in flags.items() if diagnostics[key]]
    if not diagnostics['files']:
        warnings.append('未找到本机会话文件')
    if native:
        # Return the same counters in memory, without a server or an HTML export.
        import quality
        return dict(result, rows=rows, today=today, first=first, warnings=warnings,
                    signals=quality.signals(threads,tz) if not args.anonymous else [])
    if warnings:
        print('统计提示 · '+'，'.join(warnings),file=sys.stderr)
    views={}
    if args.html or args.sidebar:
        data={'asOf':result['as_of'],'tz':tz.key,'today':today.isoformat(),'first':first.isoformat(),
              'period':'custom' if custom else args.period,'begin':start,'end':end,'group':args.group,
              'model':args.model or '', 'project':args.project or '', 'session':session or '',
              'source':args.source,'rows':rows,'diag':diagnostics,'warnings':warnings,'priceDate':PRICE_DATE}
        if args.html:
            data['rates']={k:[v/1000 for v in rr] for k,rr in RATES.items()}
            data['hasSidebar']=bool(args.sidebar)
            result['html']=str(render(data,args.html))
            views['dashboard']=data
        if args.sidebar:
            # The compact view needs only time and total for the chart. Omit project & thread identifiers.
            hourly=defaultdict(int)
            for r in rows:
                hourly[(r[0],r[1])]+=r[11]
            side={k:data[k] for k in ('asOf','tz','today','first','warnings','priceDate')}
            side['rows']=[(*k,v) for k,v in hourly.items()]
            side['periods']=periods if len(rows)==len(filtered) else overview(rows)
            result['sidebar']=str(render(side,args.sidebar,'sidebar'))
            views['sidebar']=side
    if args.quiet:
        return views
    if args.format=='json':
        print(json.dumps(result,ensure_ascii=False))
    elif args.format=='csv':
        writer=csv.writer(sys.stdout)
        cols=(*METRICS[:6],'uncached_input','excluding_cache','sessions','api_usd','unpriced_tokens','long_requests','cache_write')
        writer.writerow([args.group,*cols])
        for g in result['groups']:
            writer.writerow([spreadsheet_safe(g['name']),*(g[k] for k in cols)])
    else:
        plain(result)


if __name__=='__main__':
    try:
        main(cli())
    except (ValueError, OSError, ZoneInfoNotFoundError) as exc:
        print(f'未能生成用量报告 · {exc}',file=sys.stderr)
        sys.exit(1)


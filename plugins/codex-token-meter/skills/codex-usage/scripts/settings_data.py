"""Local settings and presentation helpers, independent of the GTK display."""
import csv
import json
from datetime import date, timedelta
from pathlib import Path

import usage
from rollouts import write_private

PERIODS = {'today':'今天', '7d':'近 7 天', '30d':'近 30 天', 'month':'本月', 'all':'累计'}
GROUPS = ('model', 'project', 'source', 'day', 'session', 'thread')
HEADER = b'{"meter_preferences":1,'
DEFAULTS = dict(appearance=0, auto=True, period='today')


def preferences(path):
    try:
        if path.is_symlink() or path.stat().st_size > 1024:
            return DEFAULTS.copy()
        raw = path.read_bytes()
        if raw.startswith(HEADER):
            data = json.loads(raw)
            if (type(data['appearance']) is int and data['appearance'] in range(3)
                    and type(data['auto']) is bool and data['period'] in PERIODS):
                return {key:data[key] for key in DEFAULTS}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return DEFAULTS.copy()


def save_preferences(path, prefs):
    content = json.dumps(dict(meter_preferences=1, **prefs), separators=(',', ':'))
    write_private(path, content.encode(), HEADER)


def scan(home, folder, tz, *, reuse=False):
    args = usage.cli(['--home', str(home), '--cache', str(folder/'usage.cache'),
                      '--period', 'today', '--tz', tz, '--quiet'])
    return usage.main(args, native=True,reuse=reuse,publish=True)


def price(item):
    value = item['api_usd']
    if value is None:
        return '暂无报价'
    return '< $0.01' if 0 < value < .01 else f'${value:,.2f}'


def selected(snapshot, period):
    today = snapshot['today']
    start = usage.boundaries(period, today, snapshot['first'])
    lo, hi = start.isoformat(), today.isoformat()
    rows = [r for r in snapshot['rows'] if lo <= r[0] <= hi]
    return snapshot['periods'][period], rows, start, today


def trend(rows, first, last, column=11):
    """Keep all buckets, including days without requests. Limit the number of bars."""
    hourly = first == last
    count = 24 if hourly else (last-first).days + 1
    size = (count+30)//31
    values = [0] * ((count+size-1)//size)
    for row in rows:
        n = row[1] if hourly else (date.fromisoformat(row[0])-first).days
        values[n//size] += row[column]
    labels = []
    for i in range(len(values)):
        if hourly:
            labels.append(f'{i:02}:00')
        else:
            a = first + timedelta(days=i*size)
            b = min(last, a + timedelta(days=size-1))
            labels.append(a.strftime('%m/%d') + (' – '+b.strftime('%m/%d') if b > a else ''))
    return list(zip(labels, values))


def export_csv(path, rows, by, start, end):
    # Explicit user export. Never overwrite any existing file or follow symlinks.
    keys = ('total','input','cached','output','reasoning','excluding_cache','api_usd','unpriced_tokens')
    with Path(path).open('x', encoding='utf-8-sig', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(['开始日期','结束日期',usage.TITLES[by],'总量','输入','其中缓存','输出',
                         '其中推理','扣除缓存后','API 等价估算 USD','未计价 tokens','价格表日期'])
        for item in usage.summary(rows, by, 0):
            writer.writerow([start, end, usage.spreadsheet_safe(item['name']),
                             *(item[key] for key in keys), usage.PRICE_DATE])

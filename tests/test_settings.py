"""Native view regression tests. No GUI, network, or personal logs."""
import csv
from datetime import datetime, timezone, timedelta
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'plugins/codex-token-meter/skills/codex-usage/scripts'))
import settings_data as view


class SettingsTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.logs = self.root/'sessions'
        self.logs.mkdir()
        self.folder = self.root/'reports'

    def add(self, day, model='gpt-6.2-sol'):
        usage = dict(input_tokens=100, cached_input_tokens=70, output_tokens=10,
                     reasoning_output_tokens=6, total_tokens=110)
        rows = [
            dict(type='session_meta', payload=dict(id=f'local-{day:08}', cwd='/tmp/test', source='cli')),
            dict(type='turn_context', payload=dict(model=model)),
            dict(type='event_msg', timestamp=(datetime.now(timezone.utc)-timedelta(days=day)).isoformat(),
                 payload=dict(type='token_count', info=dict(total_token_usage=usage, last_token_usage=usage))),
        ]
        (self.logs/f'{day}.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))

    def scan(self):
        return view.scan(self.root, self.folder, 'UTC')

    def test_periods(self):
        for i in (0, 1, 6, 7, 25, 29, 30, 700):
            self.add(i)
        data = self.scan()
        self.assertEqual(data['periods']['7d']['total'], 330)
        self.assertEqual(data['periods']['30d']['total'], 660)
        self.assertEqual(data['periods']['all']['total'], 880)
        for period in view.PERIODS:
            amount, rows, first, last = view.selected(data, period)
            self.assertEqual(amount, view.usage.sum_rows(rows))
            trend = view.trend(rows, first, last)
            self.assertLessEqual(len(trend), 31)
            self.assertEqual(sum(n for _, n in trend), amount['total'])
        self.assertFalse(list(self.folder.glob('*.html')))

    def test_empty_and_refresh(self):
        data = self.scan()
        amount, rows, first, last = view.selected(data, 'today')
        self.assertEqual(view.price(amount), '$0.00')
        self.assertEqual(view.trend(rows, first, last), [(f'{i:02}:00',0) for i in range(24)])
        self.add(0,'unpriced')
        self.assertEqual(view.price(self.scan()['periods']['today']), '暂无报价')
        self.add(1)
        week = self.scan()['periods']['7d']
        self.assertEqual(week['unpriced_tokens'], 110)
        self.assertEqual(view.price(week), '< $0.01')

    def test_private_preferences(self):
        path = self.folder/'settings.json'
        self.assertEqual(view.preferences(path), view.DEFAULTS)
        prefs = dict(appearance=2, auto=False, period='30d')
        view.save_preferences(path, prefs)
        self.assertEqual(view.preferences(path), prefs)
        self.assertEqual(path.stat().st_mode & 0o077, 0)
        path.write_text('something else')
        self.assertEqual(view.preferences(path), view.DEFAULTS)
        with self.assertRaises(ValueError):
            view.save_preferences(path, prefs)
        self.assertEqual(path.read_text(), 'something else')

    def test_safe_export(self):
        self.add(0,'=unpriced')
        self.add(1)
        _, rows, a, b = view.selected(self.scan(),'all')
        for key in view.GROUPS:
            out = self.folder/(key+'.csv')
            view.export_csv(out, rows, key, a, b)
            with out.open(encoding='utf-8-sig') as f:
                entries = list(csv.reader(f))[1:]
            self.assertEqual(sum(int(r[3]) for r in entries), 220)
            if key=='model':
                self.assertEqual(next(r for r in entries if r[2]=="'=unpriced")[9], '')
            with self.assertRaises(FileExistsError):
                view.export_csv(out, rows, key, a, b)


if __name__=='__main__':
    unittest.main()

"""End-to-end pricing checks using only synthetic local token counts."""
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

USAGE = Path(__file__).resolve().parents[1] / 'plugins/codex-token-meter/skills/codex-usage/scripts/usage.py'
ASTRA = 'gpt-6.2-astra'
SOL = 'gpt-6.2-sol'


class PriceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        (self.home / 'sessions').mkdir()

    def session(self, model, *requests, repeat=False):
        """Multiple requests in the same hour, with both incremental and cumulative counters."""
        rows = [
            {'type': 'session_meta', 'payload': {'id': 'test-' + model, 'cwd': '/test/project'}},
            {'type': 'turn_context', 'payload': {'model': model}},
        ]
        cumulative = {}
        for sec, (inp, cached, write, out, reasoning) in enumerate(requests):
            last = dict(input_tokens=inp, cached_input_tokens=cached, cache_write_input_tokens=write,
                        output_tokens=out, reasoning_output_tokens=reasoning, total_tokens=inp + out)
            cumulative = {k: cumulative.get(k, 0) + v for k, v in last.items()}
            info = dict(last_token_usage=last, total_token_usage=cumulative)
            rows.append(dict(type='event_msg', timestamp=f'2025-01-01T00:00:{sec:02}Z',
                             payload=dict(type='token_count', info=info)))
        if repeat:
            rows.append(rows[-1])
        path = self.home / 'sessions' / (model + '.jsonl')
        path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')

    def report(self, *args):
        command = [sys.executable, '-B', str(USAGE), '--home', str(self.home), '--tz', 'UTC',
                   '--period', 'all', '--group', 'model', '--format', 'json', *args]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data['total'], data['periods']['all'])
        return data['total'], {item['name']: item for item in data['groups']}

    def check_price(self, row, tokens, usd, *, write=0, long=0, unpriced=0):
        self.assertEqual(row['total'], tokens)
        self.assertEqual(row['cache_write'], write)
        self.assertEqual(row['long_requests'], long)
        self.assertEqual(row['unpriced_tokens'], unpriced)
        if usd is None:
            self.assertIsNone(row['api_usd'])
        else:
            self.assertAlmostEqual(row['api_usd'], usd, places=9)

    def test_standard_categories_and_model_mix(self):
        # Each event has 15k regular inputs, 80k hits, 5k writes and 2k outputs.
        for model in (ASTRA, SOL):
            self.session(model, (100_000, 80_000, 5_000, 2_000, 1_500), repeat=True)
        total, groups = self.report()
        self.check_price(groups[ASTRA], 102_000, .282, write=5_000)
        self.check_price(groups[SOL], 102_000, .0705, write=5_000)
        self.check_price(total, 204_000, .3525, write=10_000)
        self.assertEqual(total['records'], 2)
        self.assertEqual(total['reasoning'], 3_000)

    def test_threshold_counts_all_input_but_no_output(self):
        # 272k inputs stays short. One extra input doubles all input rates and adds 50% to output.
        for model in (ASTRA, SOL):
            self.session(model, (272_000, 250_000, 2_000, 2_000, 1_500),
                         (272_001, 250_000, 2_000, 2_000, 1_500))
        total, groups = self.report()
        self.check_price(groups[ASTRA], 548_001, .36 + .680016, write=4_000, long=1)
        self.check_price(groups[SOL], 548_001, .09 + .170004, write=4_000, long=1)
        self.check_price(total, 1_096_002, 1.30002, write=8_000, long=2)

    def test_hourly_aggregation_and_cache_preserve_request_rates(self):
        request = (150_000, 100_000, 5_000, 2_000, 1_000)
        self.session(ASTRA, request, request)
        for _ in range(2):
            total, groups = self.report('--cache', str(self.home / 'usage.cache'))
            self.check_price(total, 304_000, 1.06, write=10_000)
            self.check_price(groups[ASTRA], 304_000, 1.06, write=10_000)

    def test_partial_unknown_and_empty_filters(self):
        self.session('codex-auto-review', (900, 300, 0, 100, 40))
        self.session(SOL, (11, 3, 1, 4, 3))
        total, groups = self.report()
        self.check_price(groups['codex-auto-review'], 1_000, None, unpriced=1_000)
        self.check_price(groups[SOL], 15, .0000568, write=1)
        self.check_price(total, 1_015, .0000568, write=1, unpriced=1_000)
        unknown, _ = self.report('--model', 'codex-auto-review')
        self.check_price(unknown, 1_000, None, unpriced=1_000)
        empty, groups = self.report('--model', 'no-matching-model')
        self.check_price(empty, 0, 0)
        self.assertEqual(groups, {})


if __name__ == '__main__':
    unittest.main()

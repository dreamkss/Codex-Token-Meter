"""Construct independent accounting examples, in memory or under a disposable home."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'plugins/codex-token-meter/skills/codex-usage/scripts'))
import rollouts
from usage import sum_rows

def token(total, step, at='2026-11-04T05:00:00Z'):
    def record(n):
        return dict(input_tokens=10*n,cached_input_tokens=8*n,output_tokens=2*n,reasoning_output_tokens=n,total_tokens=12*n)
    info={}
    if total is not None: info['total_token_usage']=record(total)
    if step is not None: info['last_token_usage']=record(step)
    return dict(type='event_msg',timestamp=at,payload=dict(type='token_count',info=info))

def header(ident,**kwargs):
    return {'type':'session_meta','payload':{'id':ident,'cwd':'/example/sandbox',**kwargs}}

def model(name):
    return {'type':'turn_context','payload':{'model':name}}

class CountTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)

    def session(self,rows,archived=False,compressed=False):
        folder=self.home/('archived_sessions' if archived else 'sessions/2026/11/04')
        folder.mkdir(parents=True,exist_ok=True)
        p=folder/(rows[0]['payload']['id']+'.jsonl')
        if compressed:p=p.with_suffix('.jsonl.zst')
        with (rollouts.zstd.open if compressed else open)(p,'wb') as f:
            for row in rows:f.write(json.dumps(row).encode()+b'\n')
        return p

    def read(self):
        threads,diag=rollouts.collect(self.home)
        return rollouts.buckets(threads,ZoneInfo('America/New_York')),diag

    def test_inheritance_and_repeat(self):
        self.session([header('parent-a'),model('main'),token(1,1)])
        self.session([header('branch-b',subagent_history_start_ordinal=4,parent_thread_id='parent-a',session_id='parent-a'),header('parent-a'),model('main'),token(1,1),model('other'),token(3,2),token(3,2)])
        rows,d=self.read()
        self.assertEqual((d['inherited'],d['repeated']),(1,1))
        summary=sum_rows(rows)
        self.assertEqual([summary[k] for k in ('total','input','cached','output','reasoning','records','sessions')],[36,30,24,6,3,2,1])
        self.assertEqual({r[2]:r[11] for r in rows},{'main':12,'other':24})

    @unittest.skipUnless(rollouts.zstd,'Requires compression.zstd')
    def test_archive_rollover_and_zones(self):
        sess=[header('archive-test'),model('blue'),token(1,1,'2026-11-04T04:59:59Z'),model('green'),token(5,4)]
        self.session(sess,archived=True,compressed=True)
        self.session(sess[:3])
        rows,d=self.read()
        self.assertEqual([r[:3] for r in rows],[('2026-11-03',23,'blue'),('2026-11-04',0,'green')])
        self.assertEqual(sum_rows(rows)['total'],60)
        self.assertEqual(d['duplicate_files'],1)

    def test_record_fallback(self):
        self.session([header('cli-fallback'),token(3,None),token(7,None),token(None,2),token(10,1)])
        rows,d=self.read()
        self.assertEqual(sum_rows(rows)['total'],120)
        self.assertEqual(d['last_only'],1)

    def test_reset_and_partial(self):
        path=self.session([header('reset-01'),token(4,4),token(1,1),token(2,1)])
        with path.open('ab') as fp:fp.write(b'{"type":"event_msg","payload":{"type":"token_count"')
        rows,d=self.read()
        self.assertEqual(d['resets'],1)
        self.assertEqual(d['malformed'],1)
        self.assertEqual(sum_rows(rows)['total'],72)


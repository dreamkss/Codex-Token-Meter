"""Check shared snapshots and restartable JSONL accounting without touching real logs."""
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'desktop'),str(ROOT/'plugins/codex-token-meter/skills/codex-usage/scripts')]
from test_counts import token, model, header
import refresh
import rollouts
import settings_data

BULK=dict(type='response_item',payload=dict(message='PRIVATE'+'x'*(1024*1024)))
STAMP='2026-11-04T05:02:03Z'
COMPACT=dict(type='compacted',timestamp=STAMP,payload={'content':'PRIVATE'})
CONTEXT=dict(type='turn_context',timestamp=STAMP,payload=dict(model='example',effort='high',turn_id='PRIVATE'))


class Refresh(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.folder=self.home/'reports'
        self.cache=self.folder/'usage.cache'
        self.log=self.home/'sessions'/'a.jsonl'
        self.log.parent.mkdir()

    def append(self,*rows):
        with self.log.open('a') as fp:
            for row in rows:
                fp.write(json.dumps(row)+'\n')

    def snapshot(self,automatic):
        return settings_data.scan(self.home,self.folder,'UTC',reuse=automatic)

    def test_shared_timer_and_manual_bypass(self):
        self.append(header('test-12345678'),model('active'),token(1,1))
        now=time.time()
        with patch.object(rollouts.time,'time',return_value=now) as clock:
            refresh.refresh(self.home,self.folder)
            self.assertTrue((self.folder/'用量看板.html').is_file())
            self.assertTrue((self.folder/'用量侧栏.html').is_file())
            self.append(token(3,2))
            clock.return_value=now+899
            with patch.object(rollouts,'filelist',side_effect=AssertionError('early rescan')):
                x=self.snapshot(True)
                self.assertEqual(x['periods']['all']['total'],12)
                self.assertEqual(x['diagnostics']['snapshot_epoch'],now)
            clock.return_value=now+900
            self.assertEqual(self.snapshot(True)['periods']['all']['total'],36)
            self.append(token(4,1))
            self.assertEqual(self.snapshot(True)['periods']['all']['total'],36)
            self.assertEqual(self.snapshot(False)['periods']['all']['total'],48)
            self.assertEqual(self.snapshot(True)['periods']['all']['total'],48)

    def test_timing_unit(self):
        self.assertIn('OnCalendar=*-*-* *:00/15:00',refresh.FILES[refresh.TIMER])
        self.assertIn('Nice=15',refresh.FILES[refresh.SERVICE])
        self.assertIn('RestrictAddressFamilies=AF_UNIX',refresh.FILES[refresh.SERVICE])

    def verify(self,resumed=True):
        cached,dc=rollouts.collect(self.home,self.cache,publish=True)
        full,df=rollouts.collect(self.home)
        self.assertEqual(dc['resumed_files'],int(resumed))
        self.assertEqual(rollouts.buckets(cached,ZoneInfo('UTC')),rollouts.buckets(full,ZoneInfo('UTC')))
        for name in ('id','root','short','session','kind','quality','diag'):
            self.assertEqual(cached[0][name],full[0][name])
        self.assertNotIn('PRIVATE',self.cache.read_text())

    def test_append_only_matches_full_rebuild(self):
        self.append(header('test-12345678'),BULK,CONTEXT,token(2,2),COMPACT)
        self.verify(False)
        # Duplicate compaction timestamps and cumulative token entries can straddle a snapshot.
        self.append(COMPACT,token(2,2),model('next'),token(6,4),token(1,1),token(None,2))
        self.verify()
        self.append(token(None,2),token(4,1))
        self.verify()
        self.assertEqual(self.snapshot(False)['signals'][0]['changes'][-1].split(' · ')[0],'上下文压缩记录 1 条')

    def test_ordinal_boundary_survives_resume(self):
        self.append(header('test-12345678',parent_thread_id='parent',subagent_history_start_ordinal=4),
                    BULK,model('sub'),token(10,10))
        self.verify(False)
        self.append(token(11,1),token(13,2))
        self.verify()
        self.assertEqual(self.snapshot(False)['periods']['all']['total'],36)

    def test_partial_and_replaced_files(self):
        self.append(header('test-12345678'),BULK,CONTEXT)
        self.verify(False)
        raw=json.dumps(token(1,1))
        with self.log.open('a') as fp:
            fp.write(raw[:60])
        self.verify()
        with self.log.open('a') as fp:
            fp.write(raw[60:]+'\n')
        self.verify(False)
        self.log.write_text('')
        self.append(header('new-98765432'),BULK,CONTEXT,token(42,42),token(43,1))
        self.verify(False)
        self.log.write_text('')
        self.append(header('test-12345678'),model('m'),token(5,5))
        self.verify(False)

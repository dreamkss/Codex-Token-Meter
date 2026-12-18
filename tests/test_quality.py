"""Local signal extraction and user-initiated scoring on synthetic records only."""
import itertools
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'plugins/codex-token-meter/skills/codex-usage/scripts'))
import quality
import rollouts
import settings_data as model


class TestQuality(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.logs=self.root/'sessions'
        self.logs.mkdir()
        self.reports=self.root/'reports'

    def add(self,name,rows):
        with (self.logs/(name+'.jsonl')).open('a') as out:
            for t,kind,payload in rows:
                out.write(json.dumps(dict(timestamp=f'2026-01-10T00:00:{t:02d}Z',type=kind,payload=payload))+'\n')

    def scan(self):
        return model.scan(self.root,self.reports,'UTC')['signals']

    def test_ordinal_compactions_and_latest_in_ui(self):
        self.add('a',[(0,'session_meta',dict(id='main')),
                      (1,'turn_context',dict(model='model',effort='high'))])
        with (self.logs/'a.jsonl').open('a') as out:
            for i in range(2,7):
                rec=dict(timestamp=f'2026-01-10T00:0{i}:11.433Z',ordinal=100+i,
                         type='compacted',payload={'message':'PRIVATE','type':'additional_tools'})
                out.write(json.dumps(rec,separators=(',',':'))+'\n')
        item=rollouts.scan(self.logs/'a.jsonl')
        self.assertEqual(item['quality'].get('compact_count'),5)
        self.assertEqual(item['quality']['compact'],rollouts.parse_time('2026-01-10T00:06:11.433Z'))
        result=self.scan()[0]['changes']
        self.assertIn('00:06',str(result))
        self.assertIn('5 条',str(result))
        self.assertNotIn('PRIVATE',(self.reports/'usage.cache').read_text())

    def test_compaction_header_order_and_large_private_payload(self):
        self.add('a',[(0,'session_meta',dict(id='a')),(1,'turn_context',dict(model='model'))])
        path=self.logs/'a.jsonl'
        with path.open('a') as out:
            record=dict(type='compacted',ordinal=3,timestamp='2026-01-10T00:04:53+00:00',
                        payload=dict(message='PRIVATE'+'x'*rollouts.MAX_LINE))
            out.write(json.dumps(record)+'\n')
        self.add('a',[(4,'response_item',dict(type='compacted',text='PRIVATE')),
                      (5,'turn_context',dict(model='next'))])
        item=rollouts.scan(path)
        self.assertEqual(item['quality'].get('compact'),rollouts.parse_time(record['timestamp']))
        self.assertEqual(item['quality']['turns'][-1][1],'next')
        self.assertFalse(item['diag']['oversize'])
        self.assertNotIn('PRIVATE',str(item))

    def test_event_and_record_at_same_time_are_not_counted_twice(self):
        self.add('a',[(1,'turn_context',dict(model='A')),
                      (6,'compacted',{}),(6,'event_msg',dict(type='context_compacted')),
                      (3,'compacted',{}),(6,'compacted',{})])
        result=rollouts.scan(self.logs/'a.jsonl')['quality']
        self.assertEqual(result.get('compact_count'),2)
        self.assertEqual(result['compact'],rollouts.parse_time('2026-01-10T00:00:06Z'))

    def test_unfinished_record_and_inherited_prefix(self):
        self.add('a',[(0,'session_meta',dict(id='abc',forked_from_id='parent',
                                           timestamp='2026-01-10T00:00:05Z')),
                      (2,'compacted',{}),(6,'turn_context',dict(model='new'))])
        path=self.logs/'a.jsonl'
        with path.open('a') as out:
            out.write('{"timestamp":"2026-01-10T00:00:07Z","ordinal":8,"type":"compacted","payload":{')
        self.assertNotIn('压缩',str(self.scan()))
        with path.open('a') as out:
            out.write('}}\n')
        self.assertIn('压缩记录 1 条',str(self.scan()))

    @unittest.skipUnless(rollouts.zstd,'Needs Zstandard support')
    def test_archived_ordinal_record(self):
        archive=self.root/'archived_sessions'
        archive.mkdir()
        with rollouts.zstd.open(archive/'old.jsonl.zst','wb') as out:
            for i,typ in enumerate(['turn_context','compacted']):
                rec=dict(timestamp=f'2026-01-10T00:0{i}:11.433Z',ordinal=i,type=typ,payload={})
                out.write((json.dumps(rec)+'\n').encode())
        self.assertIn('压缩记录 1 条',str(self.scan()))

    def test_refresh_pre_fix_cache_once_even_when_old_log_is_unchanged(self):
        self.add('a',[(0,'session_meta',dict(id='main')),(1,'turn_context',dict(model='A')),
                      (2,'compacted',{}),(3,'event_msg',dict(type='token_count',info=dict(
                          last_token_usage=dict(input_tokens=70,output_tokens=8,total_tokens=78))))])
        os.utime(self.logs/'a.jsonl',(1000,1000))
        self.add('b',[(0,'session_meta',dict(id='child',source='subagent'))])
        self.scan()
        index=self.reports/'usage.cache'
        data=json.loads(index.read_bytes())
        for entry in data['files'].values():
            entry.pop('quality_version',None)
            entry['quality'].pop('compact',None)
            entry['quality'].pop('compact_count',None)
        index.write_text(json.dumps(data,separators=(',',':')))
        snap=model.scan(self.root,self.reports,'UTC')
        self.assertIn('压缩',str(snap['signals']))
        self.assertEqual(snap['diagnostics']['cached_files'],1)
        self.assertEqual(snap['periods']['all']['total'],78)
        again=model.scan(self.root,self.reports,'UTC')
        self.assertEqual(again['diagnostics']['cached_files'],2)
        self.assertEqual(again['signals'],snap['signals'])

    def test_same_thread_only(self):
        self.add('one',[(0,'session_meta',dict(id='primary-12345678')),
                        (1,'turn_context',dict(model='m1',effort='high',instructions='PRIVATE')),
                        (2,'turn_context',dict(model='m2',effort='low')),
                        (3,'compacted',dict(message='PRIVATE-LOG')),
                        (4,'event_msg',dict(type='token_count',info=dict(model_context_window=100,
                             last_token_usage=dict(input_tokens=70,output_tokens=8,total_tokens=78))))])
        self.add('two',[(5,'session_meta',dict(id='sub-55555555',source='subagent')),
                        (6,'turn_context',dict(model='private-model',effort='low'))])
        result=self.scan()
        self.assertEqual(len(result),1)
        self.assertIn('最近输入 70 / 窗口 100',result[0]['summary'])
        self.assertIn('m1 → m2',str(result))
        self.assertIn('高 → 低',str(result))
        self.assertIn('压缩',str(result))
        self.assertEqual(result,self.scan())
        self.assertNotIn('PRIVATE',(self.reports/'usage.cache').read_text())

    def test_turns_missing_and_changes_in_another_thread(self):
        self.add('a',[(0,'session_meta',dict(id='a')),(1,'turn_context',dict(model='A'))])
        self.add('b',[(0,'session_meta',dict(id='b')),(2,'turn_context',dict(model='B',effort='high'))])
        signals=self.scan()
        self.assertEqual(len(signals),2)
        self.assertNotIn('→',str(signals))
        self.assertIn('未记录',str(signals))
        self.add('a',[(3,'event_msg',dict(type='context_compacted'))])
        self.assertIn('压缩',str(self.scan()[0]))

    def test_recent_only(self):
        self.add('a',[(0,'session_meta',dict(id='abc'))]+[
            (t,'turn_context',dict(model='old' if t<3 else 'recent',effort='low')) for t in range(1,11)])
        self.assertNotIn('old',str(self.scan()))
        self.assertIn('8 条',str(self.scan()))

    def test_reference_answers(self):
        items='K2 A7 K4 C2 A1 B9 C8'.split()
        letters={k:int(n) for k,n in items}
        order=''.join(sorted((k for k,v in letters.items() if v>=4),key=letters.get))
        box=[x for x in 'ABCD' if sum([x in 'BD',x=='A',x!='D',x=='C'])==1]
        s='SABLE'
        trans=(s[2:]+s[:2])[::-1].replace('A','7').replace('E','4')
        ways=sum(len(set(c)&{0,1,2})!=2 for c in itertools.combinations(range(7),4))
        v=7
        for _ in range(5):
            v=v*3+1 if v%2 else v//2
        nums=sum(n%5!=0 and ((n%4==0) != (n%6==0)) for n in range(1,121))
        peak=max(sum(a<=n<b for a,b in [(1,4),(2,6),(4,9),(5,7),(7,8)]) for n in range(10))
        self.assertEqual(tuple(map(str,[(137*29-58)//5%17,order,*box,trans,ways,v,nums,peak])),quality.KEY)

    def test_local_only_results(self):
        perfect=' | '.join(quality.KEY)
        self.assertTrue(all(quality.score(perfect.lower().replace('|','｜'))))
        for _ in range(3):
            quality.tests(self.reports,perfect)
        report=quality.tests(self.reports,perfect.replace('KCB','PRIVATE'))
        self.assertIn('7 / 8',report['title'])
        self.assertIn('-1.0',report['title'])
        self.assertIn('筛选',report['errors'])
        path=self.reports/'model-tests.json'
        self.assertEqual(path.stat().st_mode&0o077,0)
        self.assertNotIn('PRIVATE',path.read_text())
        self.assertNotIn('7S4LB',path.read_text())
        self.assertEqual(len(quality.read_history(path)),4)

    def test_invalid_input_never_becomes_a_score(self):
        for text in ('','a|b','my private data','|||||||','X'*800):
            with self.assertRaises(ValueError):
                quality.tests(self.reports,text)
        self.assertFalse(self.reports.exists())
        self.reports.mkdir()
        path=self.reports/'model-tests.json'
        path.write_text('other')
        self.assertTrue(quality.tests(self.reports,'|'.join(quality.KEY))['failed'])
        self.assertEqual(path.read_text(),'other')

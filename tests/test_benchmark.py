"""Private test data, no model calls, no personal samples."""
import ast
from datetime import datetime,timezone
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'plugins/codex-token-meter/skills/codex-usage/scripts'))
import benchmark as b
import quality
from question_bank import generate

NOW=datetime(2026,12,15,3,0,tzinfo=timezone.utc)


def history(scores):
    return [dict(mode='fresh',at=NOW.isoformat(),bits='1'*(n//5)+'0'*(20-n//5),id=f'K{i:010X}')
            for i,n in enumerate(scores)]


class Stats(unittest.TestCase):
    def test_weighted_dimensions(self):
        self.assertEqual([b.total('0'*i+'1'*n+'0'*(20-i-n)) for i,n in
                          [(0,6),(6,4),(10,3),(13,3),(16,2),(18,2)]],[30,20,15,15,10,10])

    def test_calibration_and_warning(self):
        rows=history([80,85,90,95,100,70,70,95])
        self.assertIsNone(b.stats(rows[:4],NOW)['cutoff'])
        ref=b.stats(rows[:5],NOW)
        self.assertIsNone(ref['delta'])
        self.assertEqual(ref['mean'],90)
        self.assertAlmostEqual(ref['sd'],62.5**.5)
        self.assertAlmostEqual(ref['ci'][0],80.184,2)
        self.assertAlmostEqual(ref['ci'][1],99.816,2)
        self.assertEqual(b.stats(rows[:6],NOW)['streak'],1)
        self.assertFalse(b.stats(rows[:6],NOW)['alert'])
        report=b.stats(rows[:7],NOW)
        self.assertTrue(report['alert'])
        self.assertEqual(report['delta'],-20)
        self.assertIn('今天 2 次',report['today'])
        self.assertEqual(report['dimensions'][-1]['hits'],0)
        self.assertFalse(b.stats(rows,NOW)['alert'])
        self.assertEqual(b.stats(rows,NOW)['mean'],90)

    def test_saturated_baseline_context_and_unknown(self):
        rows=history([100]*5+[95,90,100,90])
        rows[7]['mode']='context'
        report=b.stats(rows[:8],NOW)
        self.assertIsNone(report['ci'])
        self.assertEqual(report['cutoff'],90)
        self.assertEqual(report['streak'],1)
        self.assertIn('不计入预警',report['caption'])
        self.assertTrue(b.stats(rows,NOW)['alert'])
        self.assertFalse(b.stats(rows,NOW,known=False)['calibrated'])
        self.assertFalse(b.stats(rows,NOW,known=False)['alert'])
        self.assertEqual(b.profile_of({'model':'example'}),b.UNASSIGNED)


class Forms(unittest.TestCase):
    def test_questions_are_repeatable_and_checked_independently(self):
        variants=[set() for _ in range(20)]
        for i in range(30):
            seed=f'{i:032x}'
            ticket='K1234567890'
            prompt,answers=generate(seed,ticket)
            self.assertEqual(generate(seed,ticket),(prompt,answers))
            self.assertEqual(len(answers),20)
            self.assertEqual(b.parse('|'.join((ticket,*answers))),(ticket,list(answers)))
            q=[q for q in prompt.splitlines() if re.match(r'^\d+\. ',q)]
            self.assertEqual(len(q),20)
            for xs,answer in zip(variants,answers):
                xs.add(answer)
            nums=ast.literal_eval(re.search(r'\[.*?\]',q[5])[0])
            valid=[sum(n for j,n in enumerate(nums) if mask & (1<<j))
                   for mask in range(1<<len(nums)) if not (mask & (mask<<1))]
            self.assertEqual(int(answers[5]),max(valid))
            claims=re.search('内容为 (.*?)。',q[7])[1].split('、')
            count=int(re.search('恰好 (\\d+) 张',q[7])[1])
            self.assertEqual([c for c in 'ABCDE' if sum(c in claim for claim in claims)==count],[answers[7]])
            w,h,x,y=map(int,re.findall(r'\d+',q[10])[3:])
            grid={(0,0):1}
            for col in range(w+1):
                for row in range(h+1):
                    if (col,row) not in ((0,0),(x,y)):
                        grid[col,row]=grid.get((col-1,row),0)+grid.get((col,row-1),0)
            self.assertEqual(int(answers[10]),grid[w,h])
            latest={}
            log=[line.split() for line in prompt.splitlines() if re.match(r'^R\d{3} ',line)]
            self.assertEqual(len(log),168)
            for key,version,value,flag in sorted(log,key=lambda row:int(row[1])):
                if flag=='Y':
                    latest[key]=int(value)
            a,c,d,e,f,g,h=re.findall('R[0-9]{3}',' '.join(q[13:16]))
            self.assertEqual(list(answers[13:16]),[str(latest[a]),str(latest[c]+latest[d]-latest[e]),
                ''.join(sorted([f,g,h],key=lambda k:(latest[k],k)))])
        self.assertTrue(all(len(v)>1 for v in variants))


class LocalGrades(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.path=self.folder/b.FILE
        self.signals=[dict(model='M',effort='high'),dict(model='M',effort='low'),dict(model='N',effort='high')]

    def request(self,kind,key='M@high',**kwargs):
        return b.submit(self.folder,self.signals,'UTC',dict(kind=kind,profile=key,**kwargs))

    def test_frozen_group_and_duplicate_submissions(self):
        legacy=quality.tests(self.folder,'|'.join(quality.KEY))
        original=(self.folder/'model-tests.json').read_bytes()
        result=self.request('paper',mode='fresh',previous=None)
        self.assertIn(legacy['title'],result['legacy'])
        self.assertEqual(result,b.dashboard(self.folder,self.signals,'UTC'))
        pending=b.read(self.path)['M@high']['pending']
        self.assertNotIn(pending['seed'],str(result))
        first=pending['id']
        with self.assertRaises(ValueError):
            self.request('paper',mode='fresh',previous=None)
        self.request('paper',mode='fresh',previous=first)
        with self.assertRaises(ValueError):
            self.request('grade',reply=first+'|?'*20)
        pending=b.read(self.path)['M@high']['pending']
        _,answers=generate(pending['seed'],pending['id'])
        full='|'.join((pending['id'],*answers))
        for invalid in ('wrong',full+'|extra',full[:-1]+'!',full+'x'*1024):
            with self.assertRaises(ValueError):
                self.request('grade',reply=invalid)
        with self.assertRaises(ValueError):
            self.request('grade',key='M@low',reply=full)
        with self.assertRaises(ValueError):
            self.request('paper',key='other@low',mode='fresh',previous=None)
        done=self.request('grade',reply=full)
        self.assertEqual([g['baselineCount'] for g in done['groups']],[1,0,0])
        self.assertEqual(done['groups'][0]['current'],100)
        with self.assertRaises(ValueError):
            self.request('grade',reply=full)
        self.assertFalse(self.path.stat().st_mode&0o077)
        self.assertNotIn(full,self.path.read_text())
        self.assertNotIn(pending['seed'],self.path.read_text())
        self.assertEqual((self.folder/'model-tests.json').read_bytes(),original)

    def test_retention_and_damaged_files(self):
        with patch.object(b,'generate',return_value=('example',('1',)*20)):
            for i in range(71):
                item=self.request('paper',mode='fresh',previous=None)['groups'][0]['pending']
                result=self.request('grade',reply=item['id']+('|1' if i<5 else '|?')*20)
        self.assertEqual(result['groups'][0]['mean'],100)
        self.assertEqual(len(b.read(self.path)['M@high']['rows']),65)
        self.path.write_bytes(b'broken')
        self.assertTrue(b.dashboard(self.folder,self.signals,'UTC')['problem'])
        with self.assertRaises(ValueError):
            self.request('paper',mode='fresh',previous=None)
        self.assertEqual(self.path.read_bytes(),b'broken')

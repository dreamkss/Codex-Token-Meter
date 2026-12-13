"""Regression tests for local-only storage, source filters and cache behavior."""
from pathlib import Path
from tempfile import TemporaryDirectory
import csv
import json
import os
import subprocess
import sys
import unittest

USAGE = Path(__file__).resolve().parents[1]/'plugins/codex-token-meter/skills/codex-usage/scripts/usage.py'

def event(n, sec, count=0):
    usage={'input_tokens':n,'cached_input_tokens':n//2,'output_tokens':n,'reasoning_output_tokens':n//2,'total_tokens':2*n}
    return {'timestamp':f'2026-01-10T00:00:{sec:02}Z','type':'event_msg','payload':{'type':'token_count','info':{'total_token_usage':usage}}}

class Meter(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name)
        self.logs=self.home/'sessions'
        self.logs.mkdir()
        self.cache=self.home/'local.cache'
        self.out=self.home/'out.html'
        self.file=self.logs/'one.jsonl'
        self.make(self.file,'aaaaaaaa-12345678',100,'vscode')

    def make(self,path,ident,n,src):
        rows=[
         {'type':'session_meta','payload':{'id':ident,'source':src,'session_id':'aaaaaaaa-12345678','cwd':'/secret-space/team','base_instructions':'content-should-be-omitted'}},
         {'type':'turn_context','payload':{'turn_id':'test-turn','model':'=MODEL(12)</script><script>bad()</script>'}},
         {'type':'response_item','payload':{'content':'private-hello'}},event(n,10)]
        path.write_text(''.join(json.dumps(x)+'\n' for x in rows))

    def cmd(self,*args,ok=True,fmt='json'):
        p=subprocess.run([sys.executable,'-B',str(USAGE),'--home',str(self.home),'--tz','UTC','--period','all','--format',fmt,*map(str,args)],capture_output=True,text=True)
        if not ok:
            self.assertNotEqual(p.returncode,0)
            return
        self.assertEqual(p.returncode,0,p.stderr)
        return json.loads(p.stdout) if fmt=='json' else p.stdout

    def test_index_changes(self):
        checks=['--cache',self.cache]
        self.assertEqual(self.cmd(*checks)['total']['total'],200)
        self.assertEqual(self.cmd(*checks)['diagnostics']['cached_files'],1)
        with self.file.open('a') as out:
            out.write(json.dumps(event(200,20))+'\n')
        self.assertEqual(self.cmd(*checks)['total']['total'],400)
        self.file.unlink()
        self.assertEqual(self.cmd(*checks)['total']['total'],0)

    def test_private_files(self):
        self.cmd('--cache',self.cache,'--html',self.out)
        for path in (self.cache,self.out):
            self.assertFalse(path.stat().st_mode&0o077)
            raw=path.read_text()
            for secret in ('private-hello','secret-space','content-should-be-omitted'):
                self.assertNotIn(secret,raw)
        self.assertNotIn('<script>bad()</script>',self.out.read_text())
        self.assertTrue(list(csv.reader(self.cmd(fmt='csv').splitlines()))[1][0].startswith("'="))

    def test_guardian_and_agents(self):
        self.make(self.logs/'agent.jsonl','bbbbbbbb-11111111',30,{'subagent':{'thread_spawn':{}}})
        self.make(self.logs/'review.jsonl','cccccccc-22222222',20,{'subagent':{'other':'guardian'}})
        for choice,n in [('primary',200),('agent',60),('review',40),('work',260),('all',300)]:
            data=self.cmd('--source',choice,'--group','session')
            self.assertEqual(data['total']['total'],n)
            self.assertEqual(data['total']['sessions'],1)
        self.assertEqual(self.cmd('--session','aaaaaaaa-12345678')['total']['total'],300)

    def test_dont_overwrite(self):
        self.out.write_text('do not overwrite')
        self.cmd('--html',self.out,ok=False)
        self.assertEqual(self.out.read_text(),'do not overwrite')
        self.cmd('--html',self.logs/'report.html',ok=False)
        self.cmd('--from','2026-02-15','--to','2025-12-31',ok=False)

    def test_private_mode(self):
        self.cmd('--anonymous','--group','project','--html',self.out)
        self.assertNotIn('team',self.out.read_text())
        self.assertNotIn('12345678',self.out.read_text())
        self.cmd('--anonymous','--session','12345678',ok=False)

    def test_broken_file_and_symlink(self):
        (self.logs/'broken.jsonl.zst').write_bytes(b'not a compressed stream')
        (self.logs/'link.jsonl').symlink_to(self.file)
        data=self.cmd()
        self.assertEqual(data['total']['total'],200)
        self.assertGreater(data['diagnostics'].get('unreadable',0)+data['diagnostics'].get('zstd_missing',0),0)
        self.assertEqual(data['diagnostics']['skipped_links'],1)

if __name__=='__main__':
    unittest.main()

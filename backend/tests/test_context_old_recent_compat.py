"""Exact old recent call permits bounded continuation, never retroactive binding."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
import zipfile
from unittest.mock import patch

from app.db.connection import connect_existing_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.context_repository import ContextRepository
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.recall_repository import RecallRepository
from tests.asgi import request
from tests import test_context_search as fixture

PINNED='c7b2a70f5e0ef4b64eb2324964503b2d49de788d'
TREE='e5951624d7aef55e6781de812e572d73d3a91e96'


class ContextOldRecentCompatibilityTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.ContextSearchTests.setUp
    app=fixture.ContextSearchTests.app
    body=fixture.ContextSearchTests.body
    send=fixture.ContextSearchTests.send

    async def test_real_old_recent_query_continues_without_new_g0_or_rebinding(self):
        root=Path(__file__).resolve().parents[2];temp=Path(self.tmp.name)
        actual=subprocess.run(['git','rev-parse',PINNED+'^{tree}'],cwd=root,check=True,capture_output=True,text=True).stdout.strip()
        self.assertEqual(actual,TREE)
        archive=temp/'old-recent.zip';old=temp/'old-recent'
        subprocess.run(['git','archive','--format=zip','--output='+str(archive),PINNED,'backend'],cwd=root,check=True,capture_output=True)
        with zipfile.ZipFile(archive) as z:
            self.assertTrue(all(n.startswith('backend/') and '..' not in Path(n).parts for n in z.namelist()))
            z.extractall(old)
        self.c.close();self.path=temp/'old-recent.sqlite3'
        paths=[str(old/'backend'),str(old/'backend'/'tests')]+[p for p in os.environ.get('PYTHONPATH','').split(os.pathsep) if p and not Path(p).resolve().is_relative_to(root)]
        child=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('context_old_recent_worker.py')),str(self.path)],
            cwd=old/'backend',env={**os.environ,'PYTHONPATH':os.pathsep.join(paths),'PYTHONIOENCODING':'utf-8'},
            capture_output=True,text=True,encoding='utf-8',timeout=30)
        print('OLD_RECENT_RUNTIME='+PINNED+' '+actual+'\n'+child.stdout+child.stderr,flush=True)
        self.assertEqual(child.returncode,73,child.stderr)
        value=json.loads(next(s.split('=',1)[1] for s in child.stdout.splitlines() if s.startswith('OLD_RECENT_QUERY=')))
        self.c=connect_existing_database(self.path);self.addCleanup(self.c.close)
        sid=value['state']['id']
        before=[tuple(r) for r in self.c.execute('SELECT * FROM mind_scene_events ORDER BY seq')]
        inputs=[tuple(r) for r in self.c.execute('SELECT * FROM mind_scene_inputs ORDER BY scene_id')]
        call=tuple(self.c.execute("SELECT * FROM mind_context_calls WHERE scene_id=? AND phase='g0'",(sid,)).fetchone())
        query=RecallRepository(self.c).read(self.c.execute('SELECT id FROM mind_recall_requests').fetchone()[0])
        with patch('app.whole_mind.context_checks.CheckRuntime',side_effect=AssertionError('C1 constructed')) as engine, \
             patch('app.whole_mind.context_checks.CheckService',side_effect=AssertionError('C1 selected')) as service:
            app=self.app()
            async with app.router.lifespan_context(app):
                code,result=await request(app,'POST',f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{value['body']['client_turn_id']}/retry",{'expected_attempt_no':1})
            self.assertEqual(code,200,result);self.assertEqual(result['data']['turn']['status'],'completed',result)
            self.assertEqual((engine.call_count,service.call_count,self.adapter.calls,self.provider.calls),(0,0,1,0))
        self.assertEqual([w['kind'] for w in self.adapter.received],['g1'])
        self.assertEqual([tuple(r) for r in self.c.execute('SELECT * FROM mind_scene_events ORDER BY seq')][:len(before)],before)
        self.assertEqual([tuple(r) for r in self.c.execute('SELECT * FROM mind_scene_inputs ORDER BY scene_id')],inputs)
        self.assertEqual(tuple(self.c.execute("SELECT * FROM mind_context_calls WHERE scene_id=? AND phase='g0'",(sid,)).fetchone()),call)
        self.assertEqual(RecallRepository(self.c).read(query['id']),query)
        state=json.loads(self.c.execute('SELECT data_json FROM mind_scenes WHERE id=?',(sid,)).fetchone()[0])
        self.assertNotIn('entry_protocol',state);self.assertEqual(state['fence'],2)
        self.assertEqual(ContextRepository(self.c).call(sid,'g1',2)['chain'],query['chain'])
        SceneRepository(self.c).audit_recovery_state()
        print('OLD_RECENT_COMPAT='+json.dumps(dict(scene=sid,query=query['id'],phases=['g1'],old_bytes_unchanged=True,retroactive_binding=False)),flush=True)

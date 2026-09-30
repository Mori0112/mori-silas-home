"""Real API/owners with a bounded protocol responder, not model quality evidence."""
import json
import unittest

from app.whole_mind.formation_runtime import FormationAdapter, FormationComposition
from app.whole_mind.scene_runtime import SceneComposition
from app.whole_mind.formation_repository import FormationRepository
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.scene import SceneId
from app.whole_mind.budget import canonical
from app.whole_mind import formation
from tests import test_scene_dispatch as fixture


class PacketResponder:
    """Deliberately controlled policy: transforms the actual request in this test.

    Its finite choices prove transport/authority/selection, not autonomous
    psychological recognition or a real model's ability to choose good memories.
    """
    max_output_bytes=900

    def __init__(self,choice='create',select=0,interpretation='semantic-content'):
        self.choice,self.select,self.interpretation=choice,select,interpretation
        self.requests=[]

    def respond(self,wire,limit):
        body=json.loads(wire)
        self.requests.append(body)
        inputs=body['formation_input']['sources']
        reply=[] if body['kind']=='formation_review' else [dict(role='silas',type='text',content='收到这次材料。',metadata={})]
        value=dict(contract=formation.OUTPUT,reply=reply,effects=[],reply_basis='independent',speech='ordinary',
                   recognition=dict(choice=self.choice,interpretation=self.interpretation))
        if self.choice in ('create','defer'):
            source=inputs[self.select]
            # Exact adopted text, not an evergreen prefilled test candidate.
            value['effects']=[dict(type='formation-memory-operation-v1',operation=self.choice,target=None,expected=None,
                content=source['slice']['content'],occurred_at_ms=None,premises=[dict(index=self.select,role=source['role'])],
                excluded=[n for n in range(len(inputs)) if n!=self.select])]
            value['reply_basis']='memory' if self.choice=='create' else 'operation'
        raw=canonical(value).encode()
        if len(raw)>min(limit,self.max_output_bytes):
            raise ValueError('Controlled responder refuses unsupported output shape without clipping')
        return raw


class FormationRuntimeTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.SceneDispatchTests.setUp
    body=fixture.SceneDispatchTests.body
    send=fixture.SceneDispatchTests.send

    def app(self,responder=None,**kwargs):
        self.responder=responder or PacketResponder()
        self.adapter=FormationAdapter(self.responder)
        self.formation=FormationComposition(lambda c,s,op,target:True,lambda c,g:True,enabled=True)
        self.scene=SceneComposition(enabled=True,formation=self.formation)
        return fixture.SceneDispatchTests.app(self,adapter=self.adapter,scene=self.scene,**kwargs)

    async def test_actual_same_call_packet_selection_and_memory_commit(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('无情绪、无评分的普通雨声。'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))
        self.assertEqual(self.responder.requests[0]['formation_input']['sources'][0]['slice']['content'],'无情绪、无评分的普通雨声。')
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(),(1,1,0,0,0,1))
        self.assertEqual(FormationRepository(self.c).audit_recovery_state(),(1,1))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_decisions').fetchone()[0],0)

    async def test_no_proposal_is_durable_without_fake_memory_or_commit(self):
        app=self.app(PacketResponder('no_proposal'))
        async with app.router.lifespan_context(app):
            body=self.body('主体本轮没有提议。')
            _,result=await self.send(app,body)
            _,replay=await self.send(app,body)
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(replay['data']['turn']['status'],'completed',replay)
        self.assertEqual(self.adapter.calls,1)
        self.assertEqual(FormationRepository(self.c).audit_recovery_state(),(1,1))
        for table in ('mind_memory_versions','mind_memory_candidates','mind_subjective_commits','mind_decisions'):
            self.assertEqual(self.c.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0],0,table)

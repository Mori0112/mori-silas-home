"""Finite neutral work/progress and named opportunity references, no queue/daemon."""
from dataclasses import dataclass
import uuid

from . import formation as protocol
from .scene import canonical, decode, digest, require
from .identity import SubjectId, SubjectIdentityRepository
from .dependency import decode_pin, pin_value
from .source_lineage import EvidenceVersionPin
from .reply_source import ReplyReference
from .formation_material import FormationMaterialRepository

NAMESPACE=uuid.UUID('f5ee2682-b645-5c47-ace7-2ee561139747')


def source_value(source):
    if type(source) is EvidenceVersionPin: return pin_value(source)
    require(type(source) is ReplyReference,'Unapproved work source')
    return dict(kind='accepted-home-reply',turn=source.turn,message=source.message,version=source.version)


def source_read(value):
    if value.get('kind')=='accepted-home-reply':
        require(set(value)=={'kind','turn','message','version'},'Unknown work reference field')
        return ReplyReference(value['turn'],value['message'],value['version'])
    pin=decode_pin(value)
    require(type(pin) is EvidenceVersionPin,'Unapproved work source owner')
    return pin


@dataclass(frozen=True)
class FormationWork:
    subject: SubjectId
    sources: tuple

    def __post_init__(self):
        require(type(self.subject) is SubjectId and type(self.sources) is tuple
                and 0<=len(self.sources)<=protocol.MAX_WORK_SOURCES,'Unbounded work scope')
        values=[source_value(p) for p in self.sources]
        require(len({canonical(p) for p in values})==len(values),'Duplicate work source')

    @property
    def identity(self):
        return str(uuid.uuid5(NAMESPACE,canonical([self.subject.to_database(),[source_value(p) for p in self.sources]])))


class FormationWorkRepository:
    def __init__(self,connection): self.connection=connection

    def captured_reference(self,subject,reference,scope_work):
        """Exact accepted page proof; not a grant and never a global scan."""
        if type(scope_work) is not str:return False
        if scope_work.startswith('formation-review:'):
            identity=scope_work.removeprefix('formation-review:')
            if not self.connection.execute('SELECT 1 FROM mind_formation_opportunities WHERE id=?',(identity,)).fetchone():
                return False
            opportunity=self.opportunity(identity)
            work=self.read(opportunity['work']);allowed_cursor=opportunity['cursor']
        elif scope_work.startswith('formation-work:'):
            identity=scope_work.removeprefix('formation-work:')
            if not self.connection.execute('SELECT 1 FROM mind_formation_work WHERE id=?',(identity,)).fetchone():return False
            work=self.read(identity);allowed_cursor=None
        else:return False
        require(work['subject']==subject.to_database(),'Foreign captured work')
        pages,_=self.pages(work['id'])
        return any((allowed_cursor is None or page['cursor']==allowed_cursor)
                   and source_value(reference) in work['sources'][page['cursor']:page['end']] for page in pages)

    def read(self,identity):
        row=self.connection.execute('SELECT * FROM mind_formation_work WHERE id=?',(identity,)).fetchone()
        require(row is not None,'Missing formation work')
        v=decode(row['data_json'],65536)
        require(set(v)=={'contract','id','subject','sources','configuration','accepted_at_ms'}
                and v['contract']=='formation-work-v1' and v['id']==identity==row['id']
                and v['subject']==row['subject_id'] and digest(v)==row['digest'],'Corrupt work header')
        request=FormationWork(SubjectId.from_database(v['subject']),tuple(source_read(s) for s in v['sources']))
        require(request.identity==identity and SubjectIdentityRepository(self.connection).resolve_silas().id==request.subject,
                'Foreign work identity')
        return v

    def accept(self,request,configuration,now):
        require(self.connection.in_transaction and type(request) is FormationWork,'Work accepting transaction required')
        old=self.connection.execute('SELECT 1 FROM mind_formation_work WHERE id=?',(request.identity,)).fetchone()
        if old: return self.read(request.identity)
        v=dict(contract='formation-work-v1',id=request.identity,subject=request.subject.to_database(),
               sources=[source_value(s) for s in request.sources],configuration=configuration,accepted_at_ms=now)
        self.connection.execute('INSERT INTO mind_formation_work VALUES(?,?,?,?)',
                                (v['id'],v['subject'],canonical(v),digest(v)))
        return self.read(v['id'])

    def pages(self,identity):
        work=self.read(identity); result=[]; cursor=0
        for row in self.connection.execute('SELECT * FROM mind_formation_pages WHERE work_id=? ORDER BY cursor',(identity,)):
            v=decode(row['data_json'],4096)
            require(set(v)=={'contract','work','cursor','end','material','material_digest'} and v['contract']=='formation-page-v1'
                    and v['work']==identity==row['work_id'] and v['cursor']==cursor==row['cursor']
                    and v['end']==min(cursor+protocol.MAX_SOURCES,len(work['sources'])) and v['end']>cursor
                    and digest(v)==row['digest'],'Corrupt/gapped formation progress')
            material=FormationMaterialRepository(self.connection).read(decode_pin(v['material']))
            require(material is not None and digest(material)==v['material_digest'],'Missing page material')
            # The page's actual pins must map to exactly its original work slice.
            from .reply_source import ReplySourceRepository
            actual=[]
            for item in material['sources']:
                pin=decode_pin(item['pin'])
                if type(pin) is EvidenceVersionPin: actual.append(source_value(pin))
                else:
                    binding,_=ReplySourceRepository(self.connection).read(str(pin.identity),pin.subject)
                    proposed=[p for p in work['sources'][cursor:v['end']] if p.get('kind')=='accepted-home-reply'
                              and p['message']==binding['message'] and p['turn']==binding['turn']]
                    require(len(proposed)==1,'Foreign page expression')
                    actual.append(proposed[0])
            require(sorted(map(canonical,actual))==sorted(map(canonical,work['sources'][cursor:v['end']])),
                    'Page omitted or substituted accepted coverage')
            result.append(v);cursor=v['end']
        return result,cursor

    def append_page(self,work,cursor,packet):
        require(self.connection.in_transaction,'Page transaction required')
        _,actual=self.pages(work['id'])
        require(actual==cursor<len(work['sources']),'Stale work cursor')
        v=dict(contract='formation-page-v1',work=work['id'],cursor=cursor,
               end=min(cursor+protocol.MAX_SOURCES,len(work['sources'])),material=packet['material'],material_digest=packet['material_digest'])
        self.connection.execute('INSERT INTO mind_formation_pages VALUES(?,?,?,?)',(work['id'],cursor,canonical(v),digest(v)))
        self.pages(work['id'])
        return v

    def opportunity(self,identity):
        row=self.connection.execute('SELECT * FROM mind_formation_opportunities WHERE id=?',(identity,)).fetchone()
        require(row is not None,'Missing recognition opportunity')
        v=decode(row['data_json'],4096)
        require(set(v)=={'contract','id','subject','work','cursor','material','reason','issued_at_ms'}
                and v['contract']=='formation-opportunity-v1' and v['id']==identity==row['id']
                and v['subject']==row['subject_id'] and digest(v)==row['digest'],'Corrupt opportunity')
        pages,_=self.pages(v['work'])
        page=next((p for p in pages if p['cursor']==v['cursor']),None)
        require(page is not None and page['material']==v['material']
                and self.read(v['work'])['subject']==v['subject'] and v['reason']=='first-coverage'
                and identity==str(uuid.uuid5(NAMESPACE,'first:'+canonical(v['material']))),'Foreign opportunity coverage')
        material=FormationMaterialRepository(self.connection).read(decode_pin(v['material']))
        require(not FormationCoverage(self.connection).new_sources(material),'Deleted first-offering coverage')
        return v

    def offer(self,work,page,now):
        require(self.connection.in_transaction,'Opportunity transaction required')
        identity=str(uuid.uuid5(NAMESPACE,'first:'+canonical(page['material'])))
        if self.connection.execute('SELECT 1 FROM mind_formation_opportunities WHERE id=?',(identity,)).fetchone():
            return self.opportunity(identity)
        material=FormationMaterialRepository(self.connection).read(decode_pin(page['material']))
        coverage=FormationCoverage(self.connection)
        if not coverage.new_sources(material): return None
        v=dict(contract='formation-opportunity-v1',id=identity,subject=work['subject'],work=work['id'],cursor=page['cursor'],
               material=page['material'],reason='first-coverage',issued_at_ms=now)
        self.connection.execute('INSERT INTO mind_formation_opportunities VALUES(?,?,?,?)',(identity,v['subject'],canonical(v),digest(v)))
        coverage.record(material,'opportunity',identity)
        return self.opportunity(identity)

    def audit_recovery_state(self):
        counts=[0,0,0]
        for row in self.connection.execute('SELECT id FROM mind_formation_work ORDER BY id'):
            pages,_=self.pages(row[0]);counts[0]+=1;counts[1]+=len(pages)
        for row in self.connection.execute('SELECT id FROM mind_formation_opportunities ORDER BY id'):
            self.opportunity(row[0]);counts[2]+=1
        return tuple(counts)


class FormationCoverage:
    """First offered occurrence index; neither a truth rating nor forgetting."""
    def __init__(self,connection): self.connection=connection

    @staticmethod
    def keys(material):
        from .dependency import ReplyExpressionPin
        values=[]
        for item in material['sources']:
            pin=decode_pin(item['pin'])
            values.append(('evidence:'+pin.evidence_id.to_database()) if type(pin) is EvidenceVersionPin
                          else 'expression:'+str(pin.identity) if type(pin) is ReplyExpressionPin else '')
        require(all(values) and len(set(values))==len(values),'Unsupported occurrence coverage')
        return values

    def new_sources(self,material):
        return [key for key in self.keys(material) if not self.connection.execute(
            'SELECT 1 FROM mind_formation_coverage WHERE subject_id=? AND source_key=?',(material['subject'],key)).fetchone()]

    def record(self,material,kind,reference):
        require(self.connection.in_transaction and kind in ('home-result','opportunity'),'Coverage accepting transaction required')
        for key in self.new_sources(material):
            v=dict(contract='formation-first-offering-v1',subject=material['subject'],source=key,
                   material=material['id'],version=1,kind=kind,reference=reference)
            self.connection.execute('INSERT INTO mind_formation_coverage VALUES(?,?,?,?,?,?)',
                (v['subject'],key,v['material'],1,canonical(v),digest(v)))

    def audit_recovery_state(self):
        from .dependency import OwnerPin
        from .formation_material import CONTRACT
        count=0
        for row in self.connection.execute('SELECT * FROM mind_formation_coverage ORDER BY subject_id,source_key'):
            v=decode(row['data_json'],4096)
            require(set(v)=={'contract','subject','source','material','version','kind','reference'}
                    and v['contract']=='formation-first-offering-v1' and v['subject']==row['subject_id']
                    and v['source']==row['source_key'] and v['material']==row['material_id']
                    and v['version']==row['material_version']==1 and digest(v)==row['digest'],'Corrupt first offering')
            material=FormationMaterialRepository(self.connection).read(OwnerPin('formation-material',uuid.UUID(v['material']),1,
                CONTRACT,SubjectId.from_database(v['subject'])))
            require(material is not None and v['source'] in self.keys(material),'Foreign offering source')
            if v['kind']=='opportunity':
                reference=FormationWorkRepository(self.connection).opportunity(v['reference'])
                require(reference['material']['identity']==v['material'],'Foreign first opportunity')
            else:
                require(v['kind']=='home-result','Unknown offering authority')
                from .formation_repository import FormationRepository
                from .scene import SceneId
                from .scene_repository import SceneRepository
                identity=SceneId(uuid.UUID(v['reference']))
                require(FormationRepository(self.connection).result(identity) is not None
                        and SceneRepository(self.connection).read(identity)['home_turn'] is not None
                        and SceneRepository(self.connection).snapshot(identity)['packet']['material']['identity']==v['material'],
                        'Missing accepted Home processing result')
            count+=1
        return count

"""Read-only historical disclosure inventory; never establishes current access.

Pending synchronization/propagation is legal history, not a completed grant.
Every retained projection is checked against the owners and accepted frontier.
Streaming rows avoids a total-history acceptance limit or a second body store.
"""
from .scene import require
from .identity import SubjectIdentityRepository
from .recent_disclosure import DisclosureRepository
from .recent_source_change import read_basis
from .source_lineage_storage import evidence_read_snapshot

TABLES=('home_recent_changes','mind_recent_coverage','mind_recent_edges',
        'mind_recent_pending_coverage','mind_recent_owner_coverage',
        'mind_recent_restrictions','mind_recent_walk','mind_recent_closed','mind_recent_basis_changes')


class RecentAudit:
    def __init__(self, connection): self.c=self.connection=connection

    @evidence_read_snapshot
    def audit_scene(self,scene):
        """Local mandatory completed-use readback; does not audit the whole DB."""
        from .context_repository import ContextRepository
        from .identity import SubjectId
        owner=ContextRepository(self.c);use=owner.use(scene)
        if use is None:return ()
        profile=owner.profile(scene,*use['phases'][0])
        if profile is None:return () # retained old protocol, not a new grant
        repo=DisclosureRepository(self.c)
        _,batch=repo.completion(use['turn'])
        with repo.input_reads():
            for message in batch:
                row=self.c.execute('SELECT * FROM mind_recent_owner_coverage WHERE target=?',(message['id'],)).fetchone()
                require(row is not None and tuple(row)==repo._checked_values(message['id'],use['subject'])+
                        ('recent-owner-coverage-v2',),'Missing/changed completed disclosure acceptance')
        return tuple(r['id'] for r in batch)

    @evidence_read_snapshot
    def audit_recovery_state(self):
        c=self.c; subject=SubjectIdentityRepository(c).resolve_silas().id.to_database()
        repo=DisclosureRepository(c)
        # Read only; no cover(), synchronization, propagation, or live clock.
        for row in c.execute('SELECT * FROM mind_recent_owner_coverage ORDER BY target'):
            with repo.input_reads(): actual=repo._checked_values(row['target'],subject)
            require(tuple(row)==actual+('recent-owner-coverage-v2',),'Corrupt strict owner coverage')
        require(not c.execute('SELECT 1 FROM mind_recent_owner_targets t WHERE NOT EXISTS('
            'SELECT 1 FROM mind_recent_owner_coverage v WHERE v.target=t.target) AND NOT EXISTS('
            'SELECT 1 FROM mind_recent_pending_coverage p WHERE p.target=t.target) LIMIT 1').fetchone(),
            'Lost pending owner verification')
        require(not c.execute('SELECT 1 FROM mind_recent_owner_coverage v LEFT JOIN mind_recent_owner_targets t '
            'ON t.target=v.target WHERE t.target IS NULL LIMIT 1').fetchone(),'Unowned strict coverage')
        require(not c.execute('SELECT 1 FROM mind_recent_pending_coverage p WHERE NOT EXISTS('
            'SELECT 1 FROM mind_recent_owner_targets t WHERE t.target=p.target AND t.subject_id=?) LIMIT 1',
            (subject,)).fetchone(),'Unowned pending coverage')
        for row in c.execute('SELECT * FROM mind_recent_coverage ORDER BY target'):
            expected=c.execute('SELECT ordinal,source,source_version FROM mind_recent_expected_edges '
                               'WHERE target=? ORDER BY ordinal LIMIT 33',(row['target'],)).fetchall()
            edges=c.execute('SELECT ordinal,source,source_version FROM mind_recent_edges '
                            'WHERE target=? ORDER BY ordinal LIMIT 33',(row['target'],)).fetchall()
            require(1<=len(edges)<=32 and len(edges)==row['input_count'] and
                    [tuple(r) for r in edges]==[tuple(r) for r in expected],'Incomplete retained disclosure edges')
        for row in c.execute('SELECT * FROM home_recent_changes ORDER BY sequence'):
            require(row['old_version']>=1 and (row['new_version'] is None or row['new_version']>=1)
                    and row['kind'] in ('restriction','favorite'),'Corrupt Home change history')
        for row in c.execute('SELECT * FROM mind_recent_basis_changes ORDER BY operation_id'):
            source=c.execute('SELECT * FROM mind_evidence_source_lineage WHERE operation_id=?',(row['operation_id'],)).fetchone()
            require(source is not None and read_basis(c,source),'Missing classified source owner')
            import json
            require(json.loads(source['request_json'])['kind']=='revision' and source['replacement_evidence_id'] is not None,
                    'Basis classification changed operation')
        for r in c.execute('SELECT * FROM mind_recent_restrictions ORDER BY id'):
            require(r['subject_id']==subject and r['id']==r['origin']+':'+r['origin_key'], 'Foreign restriction')
            if r['origin']=='home':
                source=c.execute("SELECT message_id FROM home_recent_changes WHERE CAST(sequence AS TEXT)=? AND kind='restriction'",
                                 (r['origin_key'],)).fetchone()
                require(source is not None and source[0]==r['source'] and r['starts']==0 and r['ends'] is None,
                        'Changed Home restriction projection')
            elif r['origin']=='lineage':
                source=c.execute('SELECT e.source_message_id,l.request_json FROM mind_evidence_source_lineage l '
                    'JOIN mind_raw_evidence e ON e.id=l.original_evidence_id WHERE l.operation_id=? AND l.subject_id=?',
                    (r['origin_key'],subject)).fetchone()
                import json
                require(source is not None,'Missing lineage restriction owner')
                scope=json.loads(source[1])['scope']
                require(source[0]==r['source'] and (scope['from_ms'],scope['until_ms'])==(r['starts'],r['ends']),
                        'Changed lineage projection')
                require(not c.execute('SELECT 1 FROM mind_recent_basis_changes WHERE operation_id=?',
                                      (r['origin_key'],)).fetchone(),'Mixed basis/disclosure classification')
            else:
                require(r['origin']=='controlled','Unknown restriction origin')
                if r['origin_key'].startswith('a1-validity:'):
                    source=c.execute('SELECT e.source_message_id FROM mind_raw_evidence_validity_events v '
                        'JOIN mind_raw_evidence e ON e.id=v.evidence_id WHERE v.id=? AND e.subject_id=? '
                        "AND v.to_use_eligibility IN ('ineligible','quarantined')",
                        (r['origin_key'][12:],subject)).fetchone()
                    require(source is not None and source[0]==r['source'] and r['starts']==0 and r['ends'] is None,
                            'Changed A1 historical quarantine')
                else:
                    import uuid
                    require(str(uuid.UUID(r['origin_key']))==r['origin_key'],'Unknown controlled restriction identity')
            require(c.execute('SELECT 1 FROM mind_recent_walk WHERE restriction_id=? AND node=?',
                              (r['id'],r['source'])).fetchone() is not None,'Missing propagation root')
        for w in c.execute('SELECT * FROM mind_recent_walk ORDER BY restriction_id,node'):
            r=c.execute('SELECT source FROM mind_recent_restrictions WHERE id=?',(w['restriction_id'],)).fetchone()
            require(r is not None,'Orphan propagation')
            if w['node']!=r[0]:
                require(c.execute('SELECT 1 FROM mind_recent_walk p JOIN mind_recent_edges e ON e.source=p.node '
                    'WHERE p.restriction_id=? AND e.target=? AND e.target<=p.cursor LIMIT 1',
                    (w['restriction_id'],w['node'])).fetchone() is not None,'Invented propagated node')
            if w['cursor']:
                require(c.execute('SELECT 1 FROM mind_recent_edges WHERE source=? AND target=?',
                    (w['node'],w['cursor'])).fetchone() is not None,'Unknown propagation cursor')
            require(not c.execute('SELECT 1 FROM mind_recent_edges e WHERE e.source=? AND e.target<=? AND NOT EXISTS('
                'SELECT 1 FROM mind_recent_walk q WHERE q.restriction_id=? AND q.node=e.target) LIMIT 1',
                (w['node'],w['cursor'],w['restriction_id'])).fetchone(),'Skipped propagation child')
        for row in c.execute('SELECT restriction_id FROM mind_recent_closed ORDER BY restriction_id'):
            require(not c.execute('SELECT 1 FROM mind_recent_next WHERE restriction_id=? AND next_cursor IS NOT NULL LIMIT 1',
                                  (row[0],)).fetchone(),'False completed propagation')
        return {'home_recent_changes' if t=='home_recent_changes' else 'whole_'+t:
                c.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in TABLES}

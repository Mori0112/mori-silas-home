"""Independent, read-only owner audits. No provider, live quota or current grant.

Foreground pages advance by immutable version; late evidence uses indexed exact
bindings and never has to drain these pages before legitimate settlement.
"""
import uuid
from .action import ActionId, IntentId, CONTRACT, CAPABILITY, identity, transition, MAX_WIRE
from .action_repository import ActionRepository, IntentRepository
from .action_scope import CapabilityScopeRepository, stored
from .budget import issued, UNIT
from .budget_dispatch import FrozenRequest
from .budget_repository import BudgetRepository
from .identity import SubjectIdentityRepository
from .scene import SceneId, canonical, require

CLASSES = (
    "whole_mind_intents", "whole_mind_actions", "whole_mind_outbox_events", "whole_mind_action_outcomes",
    "whole_mind_capability_scope_events", "whole_mind_pending_scope_effects", "whole_mind_provisional_constraints",
    "whole_mind_constraint_resolutions",
)


def check_event(connection, action, row, previous):
    repo = ActionRepository(connection)
    command, state = repo.event(row)
    require(row["action_id"] == action["id"] and state == transition(previous,command), "Outbox history transition mismatch")
    kind, args = command["kind"], command["args"]
    if kind == "reserve":
        request = args["request"]
        require(set(request) == {"contract","mode","provider","action","operation","target","content","configuration","unit","output_limit","call","retry"}
                and request["contract"] == CONTRACT and request["unit"] == UNIT
                and type(request["retry"]) is bool and (request["mode"]=="dispatch" or not request["retry"])
                and request["mode"] == args["mode"] and request["action"] == action["id"]
                and all(request[k] == action[k] for k in ("provider","operation","target","content","configuration"))
                and request["call"] == identity(action["scene"],"dispatch:"+str(state["attempt"])), "Unverifiable final payload")
        frozen = FrozenRequest(canonical(request).encode())
        require(len(frozen.wire)<=MAX_WIRE,"Oversized stored payload")
        attempt = "action:"+action["id"]+":"+str(state["attempt"])
        r = BudgetRepository(connection).read(args["reservation"])
        require(r is not None and r["id"] == issued("reservation",[action["chain"],attempt])
                and r["subject"] == action["subject"] and r["binding"]["chain"] == action["chain"]
                and r["binding"]["attempt"] == attempt and r["binding"]["payload"] == frozen.fingerprint
                and r["binding"]["input"] == len(frozen.wire) and r["binding"]["output"] == request["output_limit"]
                and r["binding"]["epoch"] == state["epoch"],"Outbox/Budget reservation mismatch")
    elif kind == "handoff":
        require(previous["worker"] is not None and command["now"] < previous["deadline"],"Historical delivery holder expired")
        if previous["request"]["mode"] == "dispatch":
            require(not previous["cancelled"] and not previous["conflict"],"Unauthorized historical handoff")
            require(previous["delivery"]=="prepared" or previous["request"]["retry"],"Missing explicit retry obligation")
        op = str(uuid.uuid5(uuid.UUID(action["id"]),args["reservation"]+":handoff"))
        budget = connection.execute("SELECT * FROM mind_budget_events WHERE operation_id=?",(op,)).fetchone()
        require(budget is not None,"Outbox handoff lacks atomic Budget handoff")
        b, _, _ = BudgetRepository.event(budget)
        require(b["action"] == "handoff" and b["subject"] == action["subject"]
                and b["args"]["reservation"] == args["reservation"] and b["args"]["epoch"] == previous["epoch"],"Foreign handoff accounting")
    elif kind in ("release_unsent","retain_unknown"):
        r = BudgetRepository(connection).read(args["reservation"])
        require(r is not None and (r["state"] == "cancelled_unsent" if kind=="release_unsent" else
                r["state"] in ("handed_off","unknown","settled")),"Unsupported reservation cleanup proof")
    elif kind == "observe":
        outcome = repo.outcome(args["reservation"])
        require(outcome is not None and outcome["action"] == action["id"] and outcome["fact"] == args["delivery"],"Missing Outcome sink")
    elif kind == "cancel_unsent":
        sent = connection.execute("SELECT 1 FROM mind_outbox_events WHERE action_id=? AND version<? "
            "AND json_extract(command_json,'$.kind')='handoff' AND json_extract(state_json,'$.request.mode')='dispatch' LIMIT 1",(action["id"],state["version"])).fetchone()
        require(sent is None,"Local cancellation cannot disprove a handoff")
    elif kind == "evidence_conflict":
        require(args["evidence"]["action"] == action["id"] and args["evidence"]["reservation"] == args["reservation"], "Foreign conflict evidence")
    return state


def history_page(connection, action_id, *, after=0, limit=128):
    require(type(after) is int and after>=0 and type(limit) is int and 1<=limit<=128,"Invalid history continuation")
    repo=ActionRepository(connection); action=repo.read(action_id)
    prior=connection.execute("SELECT * FROM mind_outbox_events WHERE action_id=? AND version=?",(action_id.encode(),after)).fetchone() if after else None
    require(not after or prior is not None,"Unknown history cursor")
    state=repo.event(prior)[1] if prior else None
    rows=connection.execute("SELECT * FROM mind_outbox_events WHERE action_id=? AND version>? ORDER BY version LIMIT ?",
        (action_id.encode(),after,limit+1)).fetchall()
    cursor=after
    for row in rows[:limit]:
        state=check_event(connection,action,row,state);cursor=row["version"]
    return dict(action=action_id.encode(),checked_through=cursor,next_cursor=cursor if len(rows)>limit else None)


def current_readback(connection, action):
    """Indexed current facts, not a declaration that all history was scanned."""
    repo=ActionRepository(connection)
    row=connection.execute("SELECT * FROM mind_outbox_events WHERE action_id=? ORDER BY version DESC LIMIT 1",(action["id"],)).fetchone()
    require(row is not None,"Missing Outbox")
    prior=connection.execute("SELECT * FROM mind_outbox_events WHERE action_id=? AND version=?",(action["id"],row["version"]-1)).fetchone()
    require(row["version"]==1 or prior is not None,"Broken Outbox predecessor")
    state=check_event(connection,action,row,repo.event(prior)[1] if prior else None)
    refs=repo.scope_group(action)
    outcome_refs=()
    if state["delivery"] in ("accepted","effect","delivered","terminal_absent"):
        observed=connection.execute("SELECT * FROM mind_outbox_events WHERE action_id=? "
            "AND json_extract(command_json,'$.kind')='observe' AND json_extract(command_json,'$.args.delivery')=? "
            "ORDER BY version DESC LIMIT 1",(action["id"],state["delivery"])).fetchone()
        if observed:
            command,_=repo.event(observed)
            outcome=repo.outcome(command["args"]["reservation"])
            require(outcome is not None and outcome["action"]==action["id"] and outcome["fact"]==state["delivery"],"Missing current external fact")
            outcome_refs=(outcome["id"],)
        else:
            require(state["delivery"]=="terminal_absent" and connection.execute("SELECT 1 FROM mind_outbox_events "
                "WHERE action_id=? AND json_extract(command_json,'$.kind')='cancel_unsent'",(action["id"],)).fetchone() is not None,
                "Current fact lacks owner evidence")
        if action["operation"]=="announce_scope_restriction" and state["delivery"] in ("delivered","terminal_absent") and not state["conflict"]:
            require(len(refs)==3,"Terminal scope fact lacks atomic resolution")
    return state,refs,outcome_refs


def audit(connection):
    """Each owner is read back from canonical sinks; complete history streams."""
    from .subjective_commit import DecisionRepository
    subject=SubjectIdentityRepository(connection).resolve_silas().id.to_database()
    repo=ActionRepository(connection)
    counts=dict.fromkeys(CLASSES,0)
    for row in connection.execute("SELECT id FROM mind_intents ORDER BY id"):
        v=IntentRepository(connection).read(IntentId(uuid.UUID(row[0])))
        require(v["subject"]==subject,"Foreign Intent Subject")
        require(connection.execute("SELECT 1 FROM mind_actions WHERE intent_id=?",(v["id"],)).fetchone() is not None,"Orphan Intent")
        counts[CLASSES[0]]+=1
    for row in connection.execute("SELECT id FROM mind_actions ORDER BY id"):
        a=repo.read(ActionId(uuid.UUID(row[0])))
        require(a["subject"]==subject,"Foreign Action Subject")
        commit=DecisionRepository(connection).commit_for_scene(SceneId(uuid.UUID(a["scene"])))
        require(commit is not None,"Orphan Action")
        repo.for_commit(commit)
        state=None
        for event in connection.execute("SELECT * FROM mind_outbox_events WHERE action_id=? ORDER BY version",(a["id"],)):
            state=check_event(connection,a,event,state);counts[CLASSES[2]]+=1
        require(state is not None,"Missing Outbox history")
        current_readback(connection,a)
        counts[CLASSES[1]]+=1
    require(counts[CLASSES[0]]==counts[CLASSES[1]],"Incomplete T1 group")
    for row in connection.execute("SELECT reservation_id FROM mind_action_outcomes ORDER BY id"):
        v=repo.outcome(row[0]);a=repo.read(ActionId(uuid.UUID(v["action"])))
        require(v["provider"]==a["provider"],"Foreign Outcome provider")
        require(connection.execute("SELECT 1 FROM mind_outbox_events WHERE action_id=? "
            "AND json_extract(command_json,'$.args.reservation')=? AND json_extract(command_json,'$.kind') IN ('observe','evidence_conflict')",
            (v["action"],v["reservation"])).fetchone() is not None,"Outcome lacks atomic observation")
        counts[CLASSES[3]]+=1
    previous=None;key=None
    for row in connection.execute("SELECT * FROM mind_capability_scope_events ORDER BY subject_id,target,generation"):
        v=CapabilityScopeRepository.event(row);newkey=(v["subject"],v["target"])
        if newkey!=key: previous=None;key=newkey
        require(v["subject"]==subject and v["generation"]==(previous["generation"]+1 if previous else 1)
                and (not previous or not previous["blocked"] or v["blocked"]),"Invalid scope history")
        require(v["blocked"] == (bool(previous and previous["blocked"]) or v["reason"] in ("delivered","boundary_restriction","notice_cancel")),"Invalid scope reduction")
        if v["effect"] is not None:
            effect=stored(connection,"mind_pending_scope_effects",v["effect"])
            require(effect is not None and effect["subject"]==subject,"Scope lacks pending owner")
        previous=v;counts[CLASSES[4]]+=1
    for table,cls in (("mind_pending_scope_effects",CLASSES[5]),("mind_provisional_constraints",CLASSES[6]),("mind_constraint_resolutions",CLASSES[7])):
        for row in connection.execute(f"SELECT * FROM {table} ORDER BY id"):
            v=stored(connection,table,row["id"])
            require(v["subject"]==subject==row["subject_id"],"Foreign scope record")
            if table=="mind_pending_scope_effects":
                a=repo.read(ActionId(uuid.UUID(v["action"])))
                require(set(v)=={"contract","id","subject","scene","action","target","operation"}
                    and v["contract"]=="pending-publish-restriction-v1" and v["id"]==identity(a["scene"],"scope-effect")
                    and row["action_id"]==a["id"] and v["target"]==a["target"] and v["scene"]==a["scene"]
                    and v["operation"]=="publish_note" and a["operation"]=="announce_scope_restriction","Invalid pending scope effect")
            elif table=="mind_provisional_constraints":
                e=stored(connection,"mind_pending_scope_effects",v["effect"])
                require(e is not None and set(v)=={"contract","id","subject","effect","action","target","operation","source_owner"}
                    and v["contract"]=="provisional-publish-constraint-v1" and v["source_owner"]=="controlled-capability-scope-v1"
                    and v["id"]==identity(e["scene"],"constraint") and row["effect_id"]==e["id"]
                    and all(v[k]==e[k] for k in ("action","subject","target","operation")),"Invalid constraint provenance")
            else:
                e=stored(connection,"mind_pending_scope_effects",v["effect"])
                require(e is not None and set(v)=={"contract","id","subject","constraint","effect","outcome","disposition"}
                    and v["contract"]=="scope-constraint-resolution-v1" and v["id"]==identity(e["scene"],"resolution")
                    and row["constraint_id"]==v["constraint"]==identity(e["scene"],"constraint"),"Invalid owner resolution")
                if v["outcome"]=="local-unsent:"+e["action"]:
                    require(v["disposition"]=="terminal_nonoccurrence" and connection.execute(
                        "SELECT 1 FROM mind_outbox_events WHERE action_id=? AND json_extract(command_json,'$.kind')='cancel_unsent'",
                        (e["action"],)).fetchone() is not None,"Missing terminal local nonoccurrence")
                else:
                    r=connection.execute("SELECT reservation_id FROM mind_action_outcomes WHERE id=?",(v["outcome"],)).fetchone()
                    o=repo.outcome(r[0]) if r else None
                    require(o is not None and o["action"]==e["action"] and
                        ((o["fact"]=="delivered" and v["disposition"]=="activated") or
                         (o["fact"]=="terminal_absent" and v["disposition"]=="terminal_nonoccurrence")),"Unsupported resolution evidence")
                reason="delivered" if v["disposition"]=="activated" else "nonoccurrence"
                require(connection.execute("SELECT 1 FROM mind_capability_scope_events WHERE subject_id=? AND target=? "
                    "AND json_extract(data_json,'$.effect')=? AND json_extract(data_json,'$.reason')=?",
                    (subject,"publish:"+e["target"],e["id"],reason)).fetchone() is not None,"Resolution lacks atomic owner transition")
            counts[cls]+=1
    require(counts[CLASSES[5]]==counts[CLASSES[6]],"Missing pending protection")
    for cls,table in zip(CLASSES,("mind_intents","mind_actions","mind_outbox_events","mind_action_outcomes",
        "mind_capability_scope_events","mind_pending_scope_effects","mind_provisional_constraints","mind_constraint_resolutions")):
        require(counts[cls]==connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0],"Orphan owner record")
    return counts

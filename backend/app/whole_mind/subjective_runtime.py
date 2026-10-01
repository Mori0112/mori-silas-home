"""Narrow controlled output protocol and same-Scene Home reply continuation."""
from ..db.connection import immediate_transaction
from .budget_dispatch import ControlledFixedAdapter
from .decision_scope import DecisionScopeRepository
from .subjective_commit import CAPABILITY, OUTPUT, SubjectiveCoordinator, DecisionRepository, validate_output
from .scene import require


class ControlledSubjectiveAdapter(ControlledFixedAdapter):
    """Explicit byte fixture, not cognition or a natural-language classifier."""
    capability = CAPABILITY

    def __init__(self, output=None):
        super().__init__(output if output is not None else dict(contract=OUTPUT,
            reply=[dict(role="silas", type="text", content="我在。", metadata={})],
            effects=[], reply_basis="independent", speech="ordinary"))


def prepare(execution):
    require(execution.home is not None, "Subjective capability currently requires the real Home entry")
    with immediate_transaction(execution.connection):
        allowed = execution.accepting("reply")
        if allowed:
            scopes = DecisionScopeRepository(execution.connection)
            scopes.initialize(execution)
            execution.subjective_pins = scopes.snapshot(execution.access.subject, execution.home.id)
    require(allowed, "Subjective input authority restricted")


def accepted(execution):
    if execution.access.capability == 'controlled-recall-v1':
        from .recall_runtime import accepted as accepted_recall
        return accepted_recall(execution)
    if execution.access.capability == 'controlled-formation-v1':
        from .formation_runtime import accepted as accepted_formation
        return accepted_formation(execution)
    if execution.access.capability == 'controlled-memory-v1':
        from .memory_repository import MemoryRepository
        return MemoryRepository(execution.connection).commit_for_scene(execution.permit.scene)
    return DecisionRepository(execution.connection).commit_for_scene(execution.permit.scene)


def accept_output(execution, output):
    if execution.access.capability == 'controlled-recall-v1':
        from .recall_runtime import accept_output as accept_recall
        return accept_recall(execution,output)
    if execution.access.capability == 'controlled-formation-v1':
        from .formation_runtime import accept_output as accept_formation
        return accept_formation(execution,output)
    if execution.access.capability == 'controlled-memory-v1':
        from .memory_runtime import accept_output as accept_memory
        return accept_memory(execution, output)
    output = validate_output(output)
    commit = SubjectiveCoordinator(execution).accept(output)
    require(output["reply_basis"] != "decision" or commit is not None,
            "Dependent reply cannot drop a rejected Decision")
    return output, commit


def complete(execution, home, output, commit, messages):
    if execution.access.capability == 'controlled-recall-v1':
        from .recall_runtime import complete as complete_recall
        return complete_recall(execution,home,output,commit,messages)
    if execution.access.capability == 'controlled-formation-v1':
        from .formation_runtime import complete as complete_formation
        return complete_formation(execution,home,output,commit,messages)
    if execution.access.capability == 'controlled-memory-v1':
        from .memory_runtime import complete as complete_memory
        return complete_memory(execution, home, output, commit, messages)
    coordinator = SubjectiveCoordinator(execution)
    with immediate_transaction(execution.connection):
        def guard(connection, row, operation):
            if not execution.accepting("reply"):
                return False
            if output["reply_basis"] == "decision":
                return commit is not None and coordinator.may_use(commit)
            return True
        result = home.complete(execution.home.id, execution.home.attempt_no, messages, _scene_guard=guard)
        if result.applied:
            if output["reply_basis"] == "decision":
                coordinator.repository.record_use(execution, commit, result.snapshot.silas_messages)
            execution.repo.advance(execution.access, execution.permit, "finish", dict(reason="home_reply_accepted"))
    return result

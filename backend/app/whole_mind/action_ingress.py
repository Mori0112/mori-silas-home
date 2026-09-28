"""Actual application-composed typed entry. No anonymous HTTP Action endpoint."""
from contextlib import closing
from ..db.connection import connect_existing_database
from .runtime_gate import CHAT_TYPED_INGRESS_GATE, WholeMindMode
from .durable_activation import DurableActivationState
from .evidence_admission_repository import EvidenceAdmissionRepository
from .scene import require


class ActionIngress:
    def __init__(self, app):
        self.app = app

    def bind(self, connection):
        state = self.app.state
        scene = state.whole_mind_scene
        require(scene is not None and scene.action is not None, "Action ingress not installed")
        def current(c):
            if (state.whole_mind_runtime_gate.decide(CHAT_TYPED_INGRESS_GATE).mode is not WholeMindMode.ACTIVE
                    or state.whole_mind_durable_activation.state is not DurableActivationState.READY
                    or not state.whole_mind_scene_admitted or not state.whole_mind_budget_admitted
                    or scene.enabled is not True):
                return False
            fence = state.whole_mind_epoch_fence
            if fence is None:
                return False
            repository = EvidenceAdmissionRepository(c)
            return not repository.is_epoch_disabled(fence.epoch_id) and repository.get_epoch(fence.epoch_id).fence() == fence
        require(current(connection), "Action ingress deployment blocked")
        return scene.action.bind(connection, state.whole_mind_budget, current)

    def _invoke(self, method, *args, **kwargs):
        with closing(connect_existing_database(self.app.state.database_path)) as connection:
            return getattr(self.bind(connection), method)(*args, **kwargs)

    def run_delivery_page(self, *, after=""):
        return self._invoke("run_delivery_page", after=after)

    def reconcile_action(self, action):
        return self._invoke("reconcile_action", action)

    def accept_boundary_event(self, command):
        return self._invoke("accept_boundary_event", command)

    def accept_evidence(self, action, reservation, evidence):
        return self._invoke("accept_evidence", action, reservation, evidence)

    def retry_action(self, action):
        return self._invoke("run", action, mode="dispatch", retry=True)

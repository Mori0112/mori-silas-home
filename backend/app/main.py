from __future__ import annotations

import logging
import sqlite3
from threading import Lock
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .api.body_limit import (
    MAX_REQUEST_BODY_BYTES,
    RequestBodyLimitMiddleware,
)
from .api.database import validate_datastore
from .api.errors import ApiProblem
from .api.routes import router as data_router
from .db.connection import database_path_from_env
from .db.connection import connect_existing_database
from .db.message_authority import TurnRepository
from .schemas import ApiError, ApiResponse, ChatData, ChatRequest, HealthData
from .turn_service import FixedTurnProvider, TurnProvider
from .whole_mind.accepted_occurrence_admission import (
    AcceptedOccurrenceAdmissionCoordinator,
)
from .whole_mind.durable_activation import (
    DurableActivationSnapshot,
    DurableActivationState,
    DurableActivationValidity,
    build_durable_activation_snapshot,
)
from .whole_mind.evidence_admission import EvidenceAdmissionError
from .whole_mind.evidence_admission_repository import EvidenceAdmissionRepository
from .whole_mind.ingress import (
    NoOpShadowIngressObserver,
    ShadowIngressObserver,
)
from .whole_mind.runtime_gate import (
    CHAT_TYPED_INGRESS_GATE,
    ConfigurationValidity,
    RuntimeGateSnapshot,
    WholeMindMode,
    build_runtime_gate_snapshot,
)


logger = logging.getLogger(__name__)


def error_response(
    *,
    status_code: int,
    code: str,
    message: str,
) -> JSONResponse:
    response = ApiResponse[None](
        ok=False,
        error=ApiError(code=code, message=message),
    )
    return JSONResponse(status_code=status_code, content=response.model_dump())


def create_app(
    database_path: str | Path | None = None,
    *,
    turn_provider: TurnProvider | None = None,
    whole_mind_runtime_gate: RuntimeGateSnapshot | None = None,
    whole_mind_shadow_observer: ShadowIngressObserver | None = None,
    whole_mind_durable_activation: DurableActivationSnapshot | None = None,
    whole_mind_budget=None,
    whole_mind_scene=None,
) -> FastAPI:
    resolved_database_path = (
        database_path_from_env()
        if database_path is None
        else Path(database_path).expanduser().resolve()
    )
    runtime_gate = whole_mind_runtime_gate or build_runtime_gate_snapshot()
    durable_activation = (
        whole_mind_durable_activation or build_durable_activation_snapshot()
    )
    if runtime_gate.validity is ConfigurationValidity.MALFORMED_EFFECTIVE_OFF:
        logger.error(
            "Whole Mind runtime configuration is invalid; using effective Off "
            "(schema=%s generation=%s error_class=%s).",
            runtime_gate.schema_version,
            runtime_gate.generation,
            runtime_gate.error_class.value,
        )
    if (
        durable_activation.validity
        is DurableActivationValidity.MALFORMED_EFFECTIVE_BLOCKED
    ):
        logger.error(
            "Whole Mind private durable activation configuration is invalid; "
            "using effective Blocked (generation=%s).",
            durable_activation.generation,
        )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        validate_datastore(resolved_database_path)
        connection = connect_existing_database(resolved_database_path)
        try:
            TurnRepository(connection).recover_all_expired()
            decision = runtime_gate.decide(CHAT_TYPED_INGRESS_GATE)
            application.state.whole_mind_admission_initialized = True
            if (
                decision.mode is WholeMindMode.ACTIVE
                and durable_activation.state is DurableActivationState.READY
            ):
                try:
                    coordinator = AcceptedOccurrenceAdmissionCoordinator(
                        connection,
                        runtime_gate_generation=decision.configuration_generation,
                        durable_activation_generation=durable_activation.generation,
                    )
                    application.state.whole_mind_epoch_fence = coordinator.activate_epoch()
                    page = coordinator.recover_matching_prepared()
                    application.state.whole_mind_recovery_cursor = page.next_cursor
                except (EvidenceAdmissionError, sqlite3.DatabaseError):
                    logger.warning(
                        "Whole Mind accepted-occurrence recovery remained fail-closed."
                    )
                if whole_mind_budget is not None and whole_mind_budget.enabled is True:
                    whole_mind_budget.startup(connection)
                    application.state.whole_mind_budget_admitted = True
                    if whole_mind_scene is not None and whole_mind_scene.enabled is True:
                        whole_mind_scene.startup(connection, whole_mind_budget)
                        application.state.whole_mind_scene_admitted = True
                        fence=application.state.whole_mind_epoch_fence
                        def scene_ingress(c):
                            if fence is None:
                                return False
                            repository=EvidenceAdmissionRepository(c)
                            return not repository.is_epoch_disabled(fence.epoch_id) and repository.get_epoch(fence.epoch_id).fence()==fence
                        application.state.whole_mind_scene_recovery_cursor=whole_mind_scene.recover_page(connection,scene_ingress)
            else:
                # Only the authorized startup revocation carve-out runs here.
                # Failure must stop this startup before any Off/Shadow acceptance.
                reason = decision.mode.value if decision.mode is not WholeMindMode.ACTIVE else "blocked"
                EvidenceAdmissionRepository(connection).disable_current_epochs(reason=reason)
        finally:
            connection.close()
        yield

    application = FastAPI(title="Mori & Silas API", lifespan=lifespan)
    application.state.database_path = resolved_database_path
    application.state.turn_provider = turn_provider or FixedTurnProvider()
    application.state.whole_mind_runtime_gate = runtime_gate
    application.state.whole_mind_budget = whole_mind_budget
    application.state.whole_mind_budget_admitted = False
    application.state.whole_mind_scene = whole_mind_scene
    from .whole_mind.action_ingress import ActionIngress
    application.state.whole_mind_action_ingress = ActionIngress(application)
    from .whole_mind.memory_ingress import MemoryIngress
    application.state.whole_mind_memory_ingress = MemoryIngress(application)
    from .whole_mind.recall_ingress import RecallIngress
    application.state.whole_mind_recall_ingress = RecallIngress(application)
    from .whole_mind.formation_ingress import FormationIngress
    application.state.whole_mind_formation_ingress = FormationIngress(application)
    application.state.whole_mind_scene_admitted = False
    application.state.whole_mind_scene_recovery_cursor = None
    application.state.whole_mind_durable_activation = durable_activation
    application.state.whole_mind_recovery_cursor = None
    application.state.whole_mind_epoch_fence = None
    application.state.whole_mind_admission_initialized = False
    application.state.whole_mind_admission_lock = Lock()
    application.state.whole_mind_shadow_observer = (
        whole_mind_shadow_observer or NoOpShadowIngressObserver()
    )
    application.add_middleware(
        RequestBodyLimitMiddleware,
        max_body_bytes=MAX_REQUEST_BODY_BYTES,
    )

    @application.exception_handler(RequestValidationError)
    async def request_validation_error(
        _: Request,
        __: RequestValidationError,
    ) -> JSONResponse:
        return error_response(
            status_code=422,
            code="VALIDATION_ERROR",
            message="请求参数无效。",
        )

    @application.exception_handler(ApiProblem)
    async def api_problem(_: Request, error: ApiProblem) -> JSONResponse:
        return error_response(
            status_code=error.status_code,
            code=error.code,
            message=error.message,
        )

    @application.exception_handler(sqlite3.DatabaseError)
    async def sqlite_error(_: Request, __: sqlite3.DatabaseError) -> JSONResponse:
        return error_response(
            status_code=503,
            code="DATASTORE_UNAVAILABLE",
            message="数据存储暂时不可用。",
        )

    @application.exception_handler(Exception)
    async def internal_error(_: Request, __: Exception) -> JSONResponse:
        return error_response(
            status_code=500,
            code="INTERNAL_ERROR",
            message="服务器暂时无法完成请求。",
        )

    @application.get("/api/health", response_model=ApiResponse[HealthData])
    def health() -> ApiResponse[HealthData]:
        return ApiResponse(ok=True, data=HealthData(status="ok"))

    @application.post("/api/chat", response_model=ApiResponse[ChatData])
    def chat(_: ChatRequest) -> ApiResponse[ChatData]:
        return ApiResponse(ok=True, data=ChatData(reply="我在。"))

    application.include_router(data_router)
    return application


app = create_app()

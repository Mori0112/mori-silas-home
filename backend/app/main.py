from __future__ import annotations

import sqlite3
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
) -> FastAPI:
    resolved_database_path = (
        database_path_from_env()
        if database_path is None
        else Path(database_path).expanduser().resolve()
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        validate_datastore(resolved_database_path)
        connection = connect_existing_database(resolved_database_path)
        try:
            TurnRepository(connection).recover_all_expired()
        finally:
            connection.close()
        yield

    application = FastAPI(title="Mori & Silas API", lifespan=lifespan)
    application.state.database_path = resolved_database_path
    application.state.turn_provider = turn_provider or FixedTurnProvider()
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

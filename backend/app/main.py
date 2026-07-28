from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .schemas import ApiError, ApiResponse, ChatData, ChatRequest, HealthData


app = FastAPI(title="Mori & Silas API")


@app.exception_handler(RequestValidationError)
async def request_validation_error(
    _: Request,
    __: RequestValidationError,
) -> JSONResponse:
    response = ApiResponse[None](
        ok=False,
        error=ApiError(
            code="VALIDATION_ERROR",
            message="请求参数无效。",
        ),
    )
    return JSONResponse(status_code=422, content=response.model_dump())


@app.get("/api/health", response_model=ApiResponse[HealthData])
def health() -> ApiResponse[HealthData]:
    return ApiResponse(ok=True, data=HealthData(status="ok"))


@app.post("/api/chat", response_model=ApiResponse[ChatData])
def chat(_: ChatRequest) -> ApiResponse[ChatData]:
    return ApiResponse(ok=True, data=ChatData(reply="我在。"))

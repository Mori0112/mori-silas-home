from typing import Generic, TypeVar

from pydantic import BaseModel


DataT = TypeVar("DataT")


class ApiError(BaseModel):
    code: str
    message: str


class ApiResponse(BaseModel, Generic[DataT]):
    ok: bool
    data: DataT | None = None
    error: ApiError | None = None


class ChatRequest(BaseModel):
    message: str


class HealthData(BaseModel):
    status: str


class ChatData(BaseModel):
    reply: str

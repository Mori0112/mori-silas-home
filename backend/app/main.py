from fastapi import FastAPI

from .schemas import ChatRequest, ChatResponse


app = FastAPI(title="Mori & Silas API")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/chat", response_model=ChatResponse)
def chat(_: ChatRequest) -> ChatResponse:
    return ChatResponse(reply="我在。")

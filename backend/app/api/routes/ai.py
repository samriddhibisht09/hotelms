from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.rag.rag_service import get_rag_answer

router = APIRouter(prefix="/ai", tags=["AI"])


class AIChatRequest(BaseModel):
    question: str = Field(..., min_length=1)


@router.post("/chat")
def chat_with_ai(payload: AIChatRequest):
    try:
        answer = get_rag_answer(payload.question)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return {
        "question": payload.question,
        "answer": answer,
    }

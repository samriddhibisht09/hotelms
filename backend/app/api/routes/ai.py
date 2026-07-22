from fastapi import APIRouter, Depends, HTTPException
import logging
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.security import ALGORITHM, SECRET_KEY
from backend.app.db.session import get_db
from backend.app.models import User
from backend.app.rag.rag_service import get_rag_answer
from backend.app.schemas import AssistantConfirmRequest, AssistantRequest, AssistantResponse, TravelPlannerRequest, TravelPlannerResponse
from backend.app.services.ai_agent import confirm_assistant_action, handle_assistant_message
from backend.app.services.travel_planner_service import generate_travel_plan

router = APIRouter(prefix="/ai", tags=["AI"])
logger = logging.getLogger(__name__)
optional_security = HTTPBearer(auto_error=False)


class AIChatMessage(BaseModel):
    role: str
    content: str = Field(..., min_length=1)


class AIChatRequest(BaseModel):
    question: str = Field(..., min_length=1)
    hotel_id: int | None = Field(default=None, gt=0)
    history: list[AIChatMessage] = Field(default_factory=list)


def get_optional_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(optional_security),
    db: Session = Depends(get_db),
) -> User | None:
    if credentials is None:
        return None

    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        email: str | None = payload.get("sub")
    except JWTError:
        return None

    if not email:
        return None

    return db.query(User).filter(User.email == email, User.is_active.is_(True)).first()


@router.post("/chat")
def chat_with_ai(payload: AIChatRequest):
    try:
        answer = get_rag_answer(
            payload.question,
            hotel_id=payload.hotel_id,
            history=[message.model_dump() for message in payload.history],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception:
        logger.exception("Unexpected assistant error")
        return AssistantResponse(type="action_error", message="I couldn't process that request right now. Please try again.")

    return {
        "question": payload.question,
        "answer": answer,
    }


@router.post("/assistant", response_model=AssistantResponse)
def chat_with_assistant(
    payload: AssistantRequest,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_current_user),
):
    try:
        return handle_assistant_message(
            db=db,
            message=payload.question,
            current_user=current_user,
            hotel_id=payload.hotel_id,
            history=[message.model_dump() for message in payload.history],
            context=payload.context.model_dump() if payload.context else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception:
        logger.exception("Unexpected assistant request failure")
        return AssistantResponse(type="action_error", message="I couldn't process that request right now. Please try again.")


@router.post("/assistant/confirm", response_model=AssistantResponse)
def confirm_assistant_write_action(
    payload: AssistantConfirmRequest,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_current_user),
):
    try:
        return confirm_assistant_action(db, payload.confirmation_token, current_user)
    except Exception:
        logger.exception("Unexpected assistant confirmation failure")
        return AssistantResponse(type="action_error", message="I couldn't complete that action. No booking was created.")


@router.post("/travel-planner", response_model=TravelPlannerResponse)
def plan_travel_itinerary(payload: TravelPlannerRequest, db: Session = Depends(get_db)):
    try:
        return generate_travel_plan(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Travel planner is temporarily unavailable") from exc

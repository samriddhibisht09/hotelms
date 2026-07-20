import secrets
from datetime import datetime, timedelta
from typing import Any


CONFIRMATION_TTL_MINUTES = 10 #time to live for confirmation tokens
_PENDING_ACTIONS: dict[str, dict[str, Any]] = {}


def create_confirmation(user_id: int, action: str, parameters: dict[str, Any]) -> str:
    token = secrets.token_urlsafe(24)
    _PENDING_ACTIONS[token] = {
        "user_id": user_id,
        "action": action,
        "parameters": parameters,
        "expires_at": datetime.utcnow() + timedelta(minutes=CONFIRMATION_TTL_MINUTES),
    }
    return token


def consume_confirmation(token: str, user_id: int) -> dict[str, Any] | None:
    pending = _PENDING_ACTIONS.pop(token, None)
    if not pending:
        return None

    if pending["user_id"] != user_id:
        return None

    if pending["expires_at"] < datetime.utcnow():
        return None

    return pending

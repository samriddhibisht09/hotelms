import secrets
import logging
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Any


CONFIRMATION_TTL_MINUTES = 10 #time to live for confirmation tokens
_PENDING_ACTIONS: dict[str, dict[str, Any]] = {}
_LOCK = Lock()
logger = logging.getLogger(__name__)


def create_confirmation(user_id: int, action: str, parameters: dict[str, Any], conversation_key: str | None = None) -> str:
    token = secrets.token_urlsafe(24)
    with _LOCK:
        _PENDING_ACTIONS[token] = {
            "user_id": user_id,
            "action": action,
            "parameters": parameters,
            "conversation_key": conversation_key,
            "expires_at": datetime.now(UTC) + timedelta(minutes=CONFIRMATION_TTL_MINUTES),
        }
    logger.info("assistant confirmation_created action=%s user_id=%s", action, user_id)
    return token


def consume_confirmation(token: str, user_id: int) -> dict[str, Any] | None:
    with _LOCK:
        pending = _PENDING_ACTIONS.get(token)
        if not pending:
            return None
        if pending["user_id"] != user_id:
            return None
        if pending["expires_at"] < datetime.now(UTC):
            _PENDING_ACTIONS.pop(token, None)
            return None
        return _PENDING_ACTIONS.pop(token)

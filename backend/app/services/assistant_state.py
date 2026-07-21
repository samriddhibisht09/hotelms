from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Any


STATE_TTL_MINUTES = 15
_STATES: dict[str, dict[str, Any]] = {}
_LOCK = Lock()


def state_key(user_id: int | None, session_id: str | None) -> str:
    return f"user:{user_id}" if user_id is not None else f"anonymous:{session_id or 'none'}"


def get_action_state(key: str) -> dict[str, Any] | None:
    with _LOCK:
        state = _STATES.get(key)
        if not state:
            return None
        if state["expires_at"] < datetime.now(UTC):
            _STATES.pop(key, None)
            return None
        return {**state, "entities": dict(state.get("entities", {}))}


def save_action_state(key: str, intent: str, entities: dict[str, Any], missing_fields: list[str]) -> dict[str, Any]:
    state = {
        "intent": intent,
        "entities": dict(entities),
        "missing_fields": list(missing_fields),
        "expires_at": datetime.now(UTC) + timedelta(minutes=STATE_TTL_MINUTES),
    }
    with _LOCK:
        _STATES[key] = state
    return state


def clear_action_state(key: str) -> None:
    with _LOCK:
        _STATES.pop(key, None)

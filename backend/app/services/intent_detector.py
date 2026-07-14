import json
import re
from typing import Any

from backend.app.services.groq_service import ask_groq


KNOWN_CITIES = {
    "delhi",
    "mumbai",
    "bangalore",
    "bengaluru",
    "hyderabad",
    "goa",
    "jaipur",
    "chennai",
    "pune",
}

POLICY_WORDS = {
    "policy",
    "policies",
    "rule",
    "rules",
    "terms",
    "condition",
    "conditions",
    "cancel",
    "cancellation",
    "refund",
    "pet",
    "pets",
    "pool",
    "amenities",
    "check-in",
    "checkin",
    "check-out",
    "checkout",
}

ALLOWED_INTENTS = {
    "ASK_POLICY",
    "SEARCH_HOTELS",
    "RECOMMEND_HOTELS",
    "SHOW_BOOKINGS",
    "SHOW_ROOMS",
    "BOOK_ROOM",
    "CANCEL_BOOKING",
    "CREATE_HOTEL",
    "UPDATE_HOTEL",
    "DELETE_HOTEL",
    "UPLOAD_DOCUMENT",
    "LIST_DOCUMENTS",
    "DELETE_DOCUMENT",
    "SHOW_USERS",
    "SHOW_REVIEWS",
    "GENERATE_REPORT",
    "UNKNOWN",
}


def _extract_json(text: str) -> dict[str, Any] | None:
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None

    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None

    if not isinstance(data, dict):
        return None
    return data


def _normalise_detection(data: dict[str, Any]) -> dict[str, Any]:
    intent = str(data.get("intent", "UNKNOWN")).strip().upper()
    if intent not in ALLOWED_INTENTS:
        intent = "UNKNOWN"

    entities = data.get("entities", {})
    if not isinstance(entities, dict):
        entities = {}

    return {"intent": intent, "entities": entities}


def _extract_basic_entities(message: str) -> dict[str, Any]:
    lowered = message.lower()
    entities: dict[str, Any] = {}

    for city in KNOWN_CITIES:
        if re.search(rf"\b{re.escape(city)}\b", lowered):
            entities["city"] = "Bangalore" if city == "bengaluru" else city.title()
            break

    booking_match = re.search(r"\bbooking\s*(?:id|number|#)?\s*(\d+)\b", lowered)
    if booking_match:
        entities["booking_id"] = int(booking_match.group(1))

    budget_match = re.search(
        r"(?:under|below|less than|upto|up to|max(?:imum)?)\s*(?:rs\.?|inr)?\s*([0-9,]+)",
        lowered,
    )
    if budget_match:
        entities["max_price"] = int(budget_match.group(1).replace(",", ""))

    hotel_match = re.search(r"\b(?:hotel|at|in)\s+([a-z0-9][a-z0-9 '&.-]{2,})", lowered)
    if hotel_match and "city" not in entities:
        entities["hotel_name"] = hotel_match.group(1).strip(" .")

    return entities


def _rule_based_detection(message: str) -> dict[str, Any]:
    lowered = message.lower()
    entities = _extract_basic_entities(message)

    if "booking" in lowered and any(word in lowered for word in ("show", "list", "my", "view", "upcoming")):
        return {"intent": "SHOW_BOOKINGS", "entities": entities}

    if "cancel" in lowered and "booking" in lowered:
        return {"intent": "CANCEL_BOOKING", "entities": entities}

    if "review" in lowered or "rating" in lowered:
        return {"intent": "SHOW_REVIEWS", "entities": entities}

    if "user" in lowered or "customer" in lowered:
        return {"intent": "SHOW_USERS", "entities": entities}

    if "room" in lowered and any(word in lowered for word in ("show", "list", "type", "available", "price", "cost")):
        return {"intent": "SHOW_ROOMS", "entities": entities}

    if "hotel" in lowered and any(word in lowered for word in ("find", "search", "recommend", "show", "list")):
        intent = "RECOMMEND_HOTELS" if "recommend" in lowered else "SEARCH_HOTELS"
        return {"intent": intent, "entities": entities}

    if any(word in lowered for word in POLICY_WORDS):
        return {"intent": "ASK_POLICY", "entities": entities}

    return {"intent": "UNKNOWN", "entities": entities}


def detect_intent(message: str, history: list[dict] | None = None) -> dict[str, Any]:
    """Classify a user message into an assistant intent.

    Groq is used for flexible language understanding, but a deterministic
    fallback keeps the assistant useful if the model is temporarily unavailable.
    """
    rule_result = _rule_based_detection(message)
    history_text = "\n".join(
        f"{item.get('role', 'user')}: {item.get('content', '')}"
        for item in (history or [])[-4:]
    )

    prompt = f"""Classify this StayNest assistant request.
Return JSON only. Do not add markdown.

Allowed intents:
{", ".join(sorted(ALLOWED_INTENTS))}

Use entities only when the user explicitly provides them.
Do not invent dates, hotel names, booking ids, or city names.

Conversation history:
{history_text or "No previous conversation."}

Latest user message:
{message}

JSON format:
{{"intent":"ASK_POLICY","entities":{{"city":"Goa","hotel_name":"Hotel Name","booking_id":12,"max_price":6000}}}}"""

    try:
        raw = ask_groq(
            prompt,
            system_prompt="You classify hotel-management assistant requests. Return strict JSON only.",
            temperature=0,
        )
        detected = _extract_json(raw)
    except Exception:
        detected = None

    if not detected:
        return rule_result

    normalised = _normalise_detection(detected)
    normalised["entities"] = {**rule_result.get("entities", {}), **normalised.get("entities", {})}
    return normalised

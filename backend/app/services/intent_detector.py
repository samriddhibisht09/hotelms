import json
import re
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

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

AMBIGUOUS_FOLLOW_UPS = {
    "which is better",
    "which one is better",
    "which is best",
    "which one is best",
    "which is good",
    "which one is good",
    "better one",
    "best one",
    "is it good",
    "is this good",
    "is that good",
    "what about it",
    "what about this",
    "what about that",
    "tell me more",
    "more details",
    "explain more",
    "how about this",
    "how about that",
    "what do you think",
    "should i choose it",
    "should i book it",
}

ALLOWED_INTENTS = {
    "GREETING",
    "ACKNOWLEDGEMENT",
    "SMALL_TALK",
    "ASK_POLICY",
    "ASK_HOTEL_POLICY",
    "ASK_CANCELLATION_POLICY",
    "ASK_REFUND_POLICY",
    "ASK_CHECKIN_POLICY",
    "ASK_PET_POLICY",
    "ASK_DOCUMENT",
    "SEARCH_HOTELS",
    "RECOMMEND_HOTELS",
    "SHOW_BOOKINGS",
    "COUNT_BOOKINGS",
    "BOOKING_HISTORY",
    "ASK_BOOKING_STATUS",
    "OWNER_BOOKING_COUNT",
    "OWNER_HOTEL_BOOKINGS",
    "OWNER_REVENUE_SUMMARY",
    "SELECT_HOTEL",
    "SELECT_ROOM",
    "HOTEL_DETAILS",
    "HOTEL_AMENITIES",
    "SHOW_ROOMS",
    "BOOK_ROOM",
    "CONFIRM_BOOKING",
    "ADD_REVIEW",
    "APPLY_COUPON",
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
    "MANAGER_DASHBOARD",
    "LIST_MY_HOTELS",
    "HOTEL_PERFORMANCE",
    "SHOW_TODAY_BOOKINGS",
    "SHOW_UPCOMING_CHECKINS",
    "SHOW_UPCOMING_CHECKOUTS",
    "SHOW_CURRENT_GUESTS",
    "SHOW_AVAILABLE_ROOMS",
    "SHOW_OCCUPANCY",
    "SHOW_REVENUE_SUMMARY",
    "SHOW_CANCELLATIONS",
    "SUMMARIZE_REVIEWS",
    "LIST_ROOMS",
    "LIST_HOTEL_DOCUMENTS",
    "ADMIN_DASHBOARD",
    "PLATFORM_SUMMARY",
    "SEARCH_USERS",
    "LIST_HOTELS",
    "SHOW_PLATFORM_REVENUE",
    "SHOW_BOOKING_TRENDS",
    "SHOW_TOP_HOTELS",
    "SHOW_FAILED_DOCUMENT_INDEXING",
    "LIST_COUPONS",
    "UNKNOWN",
}


class IntentDetection(BaseModel):
    intent: str = "UNKNOWN"
    source: Literal["structured", "unstructured", "conversational", "unknown"] = "unknown"
    entities: dict[str, Any] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)
    requires_confirmation: bool = False
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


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
    try:
        detection = IntentDetection.model_validate(data)
    except ValidationError:
        detection = IntentDetection()

    intent = detection.intent.strip().upper()
    if intent not in ALLOWED_INTENTS:
        intent = "UNKNOWN"

    return {
        "intent": intent,
        "source": detection.source,
        "entities": detection.entities,
        "missing_fields": detection.missing_fields,
        "requires_confirmation": detection.requires_confirmation,
        "confidence": detection.confidence,
    }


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

    number_words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
    spoken = lowered
    for word, value in number_words.items():
        spoken = re.sub(rf"\b{word}\s+thousand\b", str(value * 1000), spoken)
    budget_match = re.search(
        r"(?:under|below|less than|upto|up to|max(?:imum)?)\s*(?:rs\.?|inr)?\s*([0-9,]+)",
        spoken,
    )
    if budget_match:
        entities["max_price"] = int(budget_match.group(1).replace(",", ""))

    star_match = re.search(r"\b([1-5])\s*-?\s*(?:star|stars|starred)\b", spoken)
    if not star_match:
        star_match = re.search(r"\b(one|two|three|four|five)\s*-?\s*(?:star|stars|starred)\b", spoken)
    if star_match:
        entities["star_rating"] = int(star_match.group(1)) if star_match.group(1).isdigit() else number_words[star_match.group(1)]

    selection = re.search(r"\b(first|second|third|fourth|fifth|sixth|seventh|eighth|[1-8](?:st|nd|rd|th)?)\s+(?:one|option|hotel|room)\b", lowered)
    if selection:
        values = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8}
        entities["selection_index"] = values.get(selection.group(1), int(re.sub(r"\D", "", selection.group(1))) if re.search(r"\d", selection.group(1)) else 1)
    elif re.fullmatch(r"\s*[1-8]\s*", lowered):
        entities["selection_index"] = int(lowered.strip())

    room_count = re.search(r"\b(\d+)\s+rooms?\b", lowered)
    if room_count:
        entities["number_of_rooms"] = int(room_count.group(1))

    hotel_match = re.search(r"\b(?:hotel named|hotel called|at)\s+([a-z0-9][a-z0-9 '&.-]{2,})", lowered)
    if hotel_match and "city" not in entities:
        entities["hotel_name"] = hotel_match.group(1).strip(" .")

    email_match = re.search(r"\b[\w.+-]+@[\w.-]+\.\w+\b", lowered)
    if email_match:
        entities["email"] = email_match.group(0)

    rating_match = re.search(r"\b([1-5])\s*(?:star|stars)\b", lowered)
    if rating_match:
        entities["rating"] = int(rating_match.group(1))

    coupon_match = re.search(r"\b(?:coupon|code)\s+([a-z0-9_-]{3,30})\b", message, re.IGNORECASE)
    if coupon_match:
        entities["coupon_code"] = coupon_match.group(1).upper()

    guest_match = re.search(r"\b(?:for\s+)?(\d+)\s+(?:guest|guests|people|persons|adults?)\b", lowered)
    if guest_match:
        entities["guest_count"] = int(guest_match.group(1))
    else:
        word_guest_match = re.search(r"\b(?:for\s+)?(one|two|three|four|five|six|seven|eight)\s+(?:guest|guests|people|persons|adults?)\b", lowered)
        if word_guest_match:
            entities["guest_count"] = {
                "one": 1, "two": 2, "three": 3, "four": 4,
                "five": 5, "six": 6, "seven": 7, "eight": 8,
            }[word_guest_match.group(1)]

    room_id_match = re.search(r"\broom\s*(?:id|#)?\s*(\d+)\b", lowered)
    if room_id_match:
        entities["room_id"] = int(room_id_match.group(1))

    iso_dates = re.findall(r"\b(20\d{2}-\d{2}-\d{2})\b", lowered)
    parsed_dates: list[date] = []
    for raw_date in iso_dates[:2]:
        try:
            parsed_dates.append(date.fromisoformat(raw_date))
        except ValueError:
            pass
    month_dates = re.findall(
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s+(20\d{2}))?\b",
        lowered,
    )
    for day_text, month_text, year_text in month_dates[:2]:
        try:
            month = datetime.strptime(month_text[:3], "%b").month
            year = int(year_text) if year_text else date.today().year
            candidate = date(year, month, int(day_text))
            if not year_text and candidate < date.today():
                candidate = date(year + 1, month, int(day_text))
            parsed_dates.append(candidate)
        except ValueError:
            pass
    if parsed_dates:
        entities["check_in"] = parsed_dates[0].isoformat()
    if len(parsed_dates) > 1:
        entities["check_out"] = parsed_dates[1].isoformat()

    return entities


def _selection_hotel_name(message: str) -> str | None:
    match = re.search(
        r"^\s*(?:select|use|switch to|open)\s+(?:my\s+)?(.+?)(?:\s+hotel)?\s*$",
        message,
        re.IGNORECASE,
    )
    if not match:
        return None

    name = match.group(1).strip(" .")
    return name if len(name) >= 3 else None


def extract_entities(message: str) -> dict[str, Any]:
    """Extract deterministic entities without calling the remote classifier."""
    return _extract_basic_entities(message)


def _rule_based_detection(message: str, role: str = "anonymous") -> dict[str, Any]:
    lowered = message.lower()
    compact = re.sub(r"[^a-z0-9\s]", " ", lowered)
    compact = re.sub(r"\s+", " ", compact).strip()
    entities = _extract_basic_entities(message)

    if compact in {"hi", "hello", "hey", "good morning", "good afternoon", "good evening"}:
        return {"intent": "GREETING", "source": "conversational", "entities": entities, "confidence": 0.98}

    if compact in {"ok", "okay", "thanks", "thank you", "great", "cool", "got it", "fine", "yes", "no", "bye"}:
        return {"intent": "ACKNOWLEDGEMENT", "source": "conversational", "entities": entities, "confidence": 0.98}

    if compact in {"confirm", "confirm booking", "yes book it", "proceed", "complete booking"}:
        return {"intent": "CONFIRM_BOOKING", "source": "structured", "entities": entities, "confidence": 0.99}

    if "selection_index" in entities and re.search(r"\b(?:room|deluxe|suite|standard)\b", lowered):
        return {"intent": "SELECT_ROOM", "source": "structured", "entities": entities, "confidence": 0.96}
    if "selection_index" in entities:
        return {"intent": "SELECT_HOTEL", "source": "structured", "entities": entities, "confidence": 0.96}

    if compact in {"how are you", "what can you do", "who are you"}:
        return {"intent": "SMALL_TALK", "source": "conversational", "entities": entities, "confidence": 0.9}

    if compact in AMBIGUOUS_FOLLOW_UPS:
        return {"intent": "UNKNOWN", "source": "unknown", "entities": entities, "confidence": 0.0, "force_clarification": True}

    selected_name = _selection_hotel_name(message)
    if selected_name:
        entities["hotel_name"] = selected_name
        return {"intent": "SELECT_HOTEL", "source": "structured", "entities": entities, "confidence": 0.95}

    booking_words = ("booking", "bookings", "reservation", "reservations")
    owner_words = ("my hotel", "my hotels", "as a hotel owner", "received")
    count_words = ("how many", "number of", "count", "total")

    if re.search(r"\b(book|reserve)\b", lowered) and not re.search(r"\b(?:booking history|bookings|booking status)\b", lowered):
        return {"intent": "BOOK_ROOM", "source": "structured", "entities": entities, "confidence": 0.97}

    if re.search(r"\b(?:add|write|submit|leave)\b.*\breview\b", lowered):
        return {"intent": "ADD_REVIEW", "source": "structured", "entities": entities, "confidence": 0.95}

    if re.search(r"\b(?:apply|use|validate|check)\b.*\b(?:coupon|code)\b", lowered):
        return {"intent": "APPLY_COUPON", "source": "structured", "entities": entities, "confidence": 0.95}

    if ("best" in lowered or "highest" in lowered) and ("rating" in lowered or "rated" in lowered):
        return {"intent": "RECOMMEND_HOTELS", "source": "structured", "entities": entities, "confidence": 0.94}

    if "cancel" in lowered and any(word in lowered for word in booking_words):
        return {"intent": "CANCEL_BOOKING", "source": "structured", "entities": entities, "confidence": 0.96}

    if any(word in lowered for word in booking_words) and any(word in lowered for word in count_words):
        intent = "OWNER_BOOKING_COUNT" if role == "hotel_owner" or any(phrase in lowered for phrase in owner_words) else "COUNT_BOOKINGS"
        return {"intent": intent, "source": "structured", "entities": entities, "confidence": 0.95}

    if any(phrase in lowered for phrase in ("booking history", "past booking", "past bookings", "previous booking", "previous bookings")):
        return {"intent": "BOOKING_HISTORY", "source": "structured", "entities": entities, "confidence": 0.95}

    if "status" in lowered and "booking" in lowered:
        return {"intent": "ASK_BOOKING_STATUS", "source": "structured", "entities": entities, "confidence": 0.95}

    if any(phrase in lowered for phrase in ("platform summary", "admin dashboard", "today's platform", "todays platform")):
        return {"intent": "ADMIN_DASHBOARD", "source": "structured", "entities": entities, "confidence": 0.95}

    if role == "admin" and any(phrase in lowered for phrase in ("active hotels", "registered users", "active users", "bookings were made today", "today's revenue", "todays revenue", "cancellations happened today")):
        return {"intent": "ADMIN_DASHBOARD", "source": "structured", "entities": entities, "confidence": 0.9}

    if role == "admin" and re.search(r"^(?:find|search)\s+[a-z][a-z\s.'-]{2,}$", lowered) and "hotel" not in lowered:
        entities["user_name"] = re.sub(r"^(?:find|search)\s+", "", message, flags=re.IGNORECASE).strip()
        return {"intent": "SEARCH_USERS", "source": "structured", "entities": entities, "confidence": 0.88}

    if "failed" in lowered and ("index" in lowered or "indexing" in lowered or "document" in lowered):
        return {"intent": "SHOW_FAILED_DOCUMENT_INDEXING", "source": "structured", "entities": entities, "confidence": 0.9}

    if "coupon" in lowered:
        return {"intent": "LIST_COUPONS", "source": "structured", "entities": entities, "confidence": 0.9}

    if "trend" in lowered and "booking" in lowered:
        return {"intent": "SHOW_BOOKING_TRENDS", "source": "structured", "entities": entities, "confidence": 0.9}

    if "top" in lowered and "hotel" in lowered:
        return {"intent": "SHOW_TOP_HOTELS", "source": "structured", "entities": entities, "confidence": 0.9}

    if role in {"hotel_owner", "admin"} and "document" in lowered and any(word in lowered for word in ("hotel", "list", "show", "uploaded")):
        return {"intent": "LIST_HOTEL_DOCUMENTS", "source": "structured", "entities": entities, "confidence": 0.85}

    if "platform" in lowered and "revenue" in lowered:
        return {"intent": "SHOW_PLATFORM_REVENUE", "source": "structured", "entities": entities, "confidence": 0.9}

    if "my hotel" in lowered or "my hotels" in lowered:
        return {"intent": "LIST_MY_HOTELS", "source": "structured", "entities": entities, "confidence": 0.9}

    if "hotel" in lowered and re.search(r"\b(?:list|all)\b", lowered):
        return {"intent": "LIST_HOTELS", "source": "structured", "entities": entities, "confidence": 0.85}

    if any(phrase in lowered for phrase in ("manager dashboard", "owner dashboard", "operation summary", "operations summary")):
        return {"intent": "MANAGER_DASHBOARD", "source": "structured", "entities": entities, "confidence": 0.9}

    if "perform" in lowered or "performance" in lowered:
        return {"intent": "HOTEL_PERFORMANCE", "source": "structured", "entities": entities, "confidence": 0.85}

    if "check" in lowered and "today" in lowered and "in" in lowered:
        return {"intent": "SHOW_UPCOMING_CHECKINS", "source": "structured", "entities": entities, "confidence": 0.85}

    if "check" in lowered and "today" in lowered and "out" in lowered:
        return {"intent": "SHOW_UPCOMING_CHECKOUTS", "source": "structured", "entities": entities, "confidence": 0.85}

    if "today" in lowered and "booking" in lowered:
        return {"intent": "SHOW_TODAY_BOOKINGS", "source": "structured", "entities": entities, "confidence": 0.85}

    if "available" in lowered and "room" in lowered:
        return {"intent": "SHOW_AVAILABLE_ROOMS", "source": "structured", "entities": entities, "confidence": 0.85}

    if "occupancy" in lowered:
        return {"intent": "SHOW_OCCUPANCY", "source": "structured", "entities": entities, "confidence": 0.85}

    if "revenue" in lowered:
        return {"intent": "OWNER_REVENUE_SUMMARY", "source": "structured", "entities": entities, "confidence": 0.9}

    if (
        "hotel" in lowered
        and any(word in lowered for word in POLICY_WORDS)
        and any(key in entities for key in ("city", "star_rating", "max_price"))
    ):
        return {"intent": "SEARCH_HOTELS", "source": "structured", "entities": entities, "confidence": 0.92}

    if "cancellation" in lowered and "policy" not in lowered and any(word in lowered for word in ("show", "list", "summary", "rate")):
        return {"intent": "SHOW_CANCELLATIONS", "source": "structured", "entities": entities, "confidence": 0.85}

    if "complaint" in lowered or ("summarize" in lowered and "review" in lowered):
        return {"intent": "SUMMARIZE_REVIEWS", "source": "structured", "entities": entities, "confidence": 0.85}

    if "booking" in lowered and any(word in lowered for word in ("show", "list", "my", "view", "upcoming")):
        return {"intent": "SHOW_BOOKINGS", "source": "structured", "entities": entities, "confidence": 0.9}

    if "review" in lowered or "rating" in lowered:
        return {"intent": "SHOW_REVIEWS", "source": "structured", "entities": entities, "confidence": 0.85}

    if "user" in lowered or "customer" in lowered:
        return {"intent": "SHOW_USERS", "source": "structured", "entities": entities, "confidence": 0.8}

    if "room" in lowered and any(word in lowered for word in ("show", "list", "type", "available", "price", "cost")):
        return {"intent": "SHOW_ROOMS", "source": "structured", "entities": entities, "confidence": 0.85}

    if "hotel" in lowered and any(word in lowered for word in ("find", "search", "recommend", "show", "list")):
        intent = "RECOMMEND_HOTELS" if "recommend" in lowered else "SEARCH_HOTELS"
        return {"intent": intent, "source": "structured", "entities": entities, "confidence": 0.9}

    if ("amenity" in lowered or "amenities" in lowered) and "hotel" in lowered:
        return {"intent": "HOTEL_AMENITIES", "source": "structured", "entities": entities, "confidence": 0.85}

    if any(word in lowered for word in POLICY_WORDS):
        if "cancel" in lowered:
            intent = "ASK_CANCELLATION_POLICY"
        elif "refund" in lowered:
            intent = "ASK_REFUND_POLICY"
        elif "pet" in lowered:
            intent = "ASK_PET_POLICY"
        elif "check" in lowered:
            intent = "ASK_CHECKIN_POLICY"
        elif "document" in lowered:
            intent = "ASK_DOCUMENT"
        else:
            intent = "ASK_HOTEL_POLICY"
        return {"intent": intent, "source": "unstructured", "entities": entities, "confidence": 0.9}

    if entities and any(key in entities for key in ("city", "star_rating", "max_price")):
        return {"intent": "SEARCH_HOTELS", "source": "structured", "entities": entities, "confidence": 0.75}

    return {"intent": "UNKNOWN", "source": "unknown", "entities": entities, "confidence": 0.0}


def detect_intent(message: str, history: list[dict] | None = None, role: str = "anonymous") -> dict[str, Any]:
    """Classify a user message into an assistant intent.

    Groq is used for flexible language understanding, but a deterministic
    fallback keeps the assistant useful if the model is temporarily unavailable.
    """
    compact = re.sub(r"[^a-z0-9\s]", " ", message.lower())
    compact = re.sub(r"\s+", " ", compact).strip()
    if compact in {"can i cancel it", "cancel it"}:
        prior_text = " ".join(str(item.get("content", "")) for item in (history or [])[-4:])
        prior_entities = _extract_basic_entities(prior_text)
        if prior_entities.get("booking_id"):
            return {
                "intent": "CANCEL_BOOKING",
                "source": "structured",
                "entities": {"booking_id": prior_entities["booking_id"]},
                "missing_fields": [],
                "requires_confirmation": True,
                "confidence": 0.9,
            }

    rule_result = _rule_based_detection(message, role)
    if rule_result.get("force_clarification"):
        return {
            "intent": "UNKNOWN",
            "source": "unknown",
            "entities": rule_result.get("entities", {}),
            "missing_fields": [],
            "requires_confirmation": False,
            "confidence": 0.0,
        }

    if rule_result["intent"] != "UNKNOWN":
        return {
            "intent": rule_result["intent"],
            "source": rule_result.get("source", "unknown"),
            "entities": rule_result.get("entities", {}),
            "missing_fields": [],
            "requires_confirmation": False,
            "confidence": rule_result.get("confidence", 0.8),
        }

    recent_user_context = " ".join(
        str(item.get("content", "")).strip()
        for item in (history or [])[-4:]
        if str(item.get("role", "")).lower() == "user" and str(item.get("content", "")).strip()
    )
    combined_message = f"{recent_user_context} {message}".strip()
    combined_entities = _extract_basic_entities(combined_message)
    if (
        combined_entities
        and re.search(r"\b(hotel|hotels|stay|stays)\b", recent_user_context.lower())
        and re.search(r"\b(find|search|recommend|show|list|under|below|star)\b", message.lower())
    ):
        return {
            "intent": "SEARCH_HOTELS",
            "source": "structured",
            "entities": combined_entities,
            "missing_fields": [],
            "requires_confirmation": False,
            "confidence": 0.7,
        }

    history_text = "\n".join(
        f"{item.get('role', 'user')}: {item.get('content', '')}"
        for item in (history or [])[-4:]
    )

    prompt = f"""Classify this StayNest assistant request.
Return JSON only. Do not add markdown.

Allowed intents:
{", ".join(sorted(ALLOWED_INTENTS))}

Allowed source values: structured, unstructured, conversational, unknown.

Use entities only when the user explicitly provides them.
Do not invent dates, hotel names, booking ids, or city names.
Do not classify unknown text, acknowledgements, greetings, thanks, or bye as hotel search.
Booking count/history/status questions are structured database intents, not hotel search.
Policy, refund, cancellation, check-in, pet, and document questions are unstructured document intents.
Prefer manager/admin operational intents when the message asks about operations, dashboards, revenue, documents, bookings, or users.
Current user role: {role}

Conversation history:
{history_text or "No previous conversation."}

Latest user message:
{message}

JSON format:
{{"intent":"COUNT_BOOKINGS","source":"structured","entities":{{"city":null,"hotel_id":null,"hotel_name":null,"booking_id":12,"max_price":6000,"star_rating":5,"status":null,"time_scope":"past","user_name":null,"email":null}},"confidence":0.95,"missing_fields":[],"requires_confirmation":false}}"""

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

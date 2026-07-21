import logging
import re
from datetime import date
from datetime import datetime
from typing import Any, Callable

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.models import Booking, Coupon, Hotel, Review, Room, User
from backend.app.schemas import BookingCreate, ReviewCreate
from backend.app.services.assistant_confirmation import create_confirmation
from backend.app.services.assistant_state import clear_action_state, get_action_state, save_action_state
from backend.app.services.booking_service import available_room_count, validate_booking

logger = logging.getLogger(__name__)


def action_response(message: str, intent: str, status: str, **kwargs: Any) -> dict[str, Any]:
    response = {
        "type": kwargs.pop("type", status),
        "message": message,
        "data": kwargs.pop("data", None),
        "suggestions": kwargs.pop("suggestions", []),
        "pending_action": kwargs.pop("pending_action", None),
        "confirmation_token": kwargs.get("action_token"),
        "intent": intent,
        "status": status,
        "missing_fields": kwargs.pop("missing_fields", []),
        "options": kwargs.pop("options", []),
        "booking_summary": kwargs.pop("booking_summary", None),
        "action_token": kwargs.pop("action_token", None),
    }
    response.update(kwargs)
    return response


def _room_option(db: Session, room: Room, check_in: date, check_out: date, guests: int) -> dict[str, Any]:
    nights = (check_out - check_in).days
    rooms_needed = max(1, (guests + room.capacity - 1) // room.capacity)
    return {
        "id": room.id,
        "hotel_id": room.hotel_id,
        "room_type": room.room_type,
        "bed_type": room.bed_type,
        "capacity": room.capacity,
        "price_per_night": float(room.price_per_night),
        "number_of_rooms": rooms_needed,
        "available_for_dates": available_room_count(db, room, check_in, check_out),
        "nights": nights,
        "total_price": float(room.price_per_night * rooms_needed * nights),
    }


def handle_book_room(
    db: Session,
    user: User | None,
    entities: dict[str, Any],
    state_key: str,
    message: str,
) -> dict[str, Any]:
    if not user:
        return action_response("Please log in before booking a room.", "BOOK_ROOM", "error", type="auth_required")
    if user.role != "customer":
        return action_response("Only customer accounts can book rooms.", "BOOK_ROOM", "error", type="permission_denied")

    state = get_action_state(state_key)
    collected = dict(state.get("entities", {})) if state and state.get("intent") == "BOOK_ROOM" else {}
    collected.update({key: value for key, value in entities.items() if value is not None})

    if not collected.get("hotel_id"):
        hotel_name_reply = str(collected.get("hotel_name") or message).strip()
        exact_hotel = db.query(Hotel).filter(
            Hotel.name.ilike(hotel_name_reply),
            Hotel.is_active.is_(True),
        ).first()
        if exact_hotel:
            collected["hotel_id"] = exact_hotel.id
            collected["hotel_name"] = exact_hotel.name

    lowered = message.lower().strip()
    if re.search(r"\b(?:first|1st)\b", lowered) and collected.get("room_options"):
        collected["room_id"] = collected["room_options"][0]
    elif re.search(r"\b(?:second|2nd)\b", lowered) and len(collected.get("room_options", [])) > 1:
        collected["room_id"] = collected["room_options"][1]

    required = ["hotel_id", "check_in", "check_out", "guest_count"]
    missing = [field for field in required if not collected.get(field)]
    if missing:
        save_action_state(state_key, "BOOK_ROOM", collected, missing)
        prompts = {
            "hotel_id": "Which hotel would you like to book?",
            "check_in": "What is your check-in date? You can say 2026-07-25 or 25 July 2026.",
            "check_out": "What is your check-out date?",
            "guest_count": "How many guests will stay?",
        }
        logger.info("assistant action intent=BOOK_ROOM user_id=%s missing_fields=%s", user.id, missing)
        return action_response(prompts[missing[0]], "BOOK_ROOM", "needs_input", missing_fields=missing)

    try:
        check_in = date.fromisoformat(str(collected["check_in"]))
        check_out = date.fromisoformat(str(collected["check_out"]))
        guests = int(collected["guest_count"])
    except (TypeError, ValueError):
        save_action_state(state_key, "BOOK_ROOM", collected, ["check_in", "check_out", "guest_count"])
        return action_response("Please provide valid dates and a positive guest count.", "BOOK_ROOM", "needs_input", missing_fields=["check_in", "check_out", "guest_count"])

    if check_in < date.today():
        return action_response("Check-in cannot be in the past. What new check-in date would you like?", "BOOK_ROOM", "needs_input", missing_fields=["check_in"])
    if check_out <= check_in:
        return action_response("Check-out must be after check-in. What new check-out date would you like?", "BOOK_ROOM", "needs_input", missing_fields=["check_out"])
    if guests <= 0:
        return action_response("Guest count must be positive. How many guests will stay?", "BOOK_ROOM", "needs_input", missing_fields=["guest_count"])

    hotel = db.query(Hotel).filter(Hotel.id == int(collected["hotel_id"]), Hotel.is_active.is_(True)).first()
    if not hotel:
        clear_action_state(state_key)
        return action_response("I could not find that hotel.", "BOOK_ROOM", "error")

    rooms = db.query(Room).filter(Room.hotel_id == hotel.id, Room.is_active.is_(True)).order_by(Room.price_per_night, Room.id).all()
    options = [
        _room_option(db, room, check_in, check_out, guests)
        for room in rooms
        if room.capacity > 0
    ]
    options = [option for option in options if option["available_for_dates"] >= option["number_of_rooms"]]
    if not options:
        save_action_state(state_key, "BOOK_ROOM", collected, ["check_in", "check_out"])
        return action_response("No rooms are available for those dates and guest count. Please choose different dates.", "BOOK_ROOM", "needs_input", missing_fields=["check_in", "check_out"])

    if not collected.get("room_id"):
        collected["room_options"] = [option["id"] for option in options]
        save_action_state(state_key, "BOOK_ROOM", collected, ["room_id"])
        return action_response(
            f"Please choose an available room at {hotel.name}.",
            "BOOK_ROOM",
            "needs_selection",
            missing_fields=["room_id"],
            options=options,
        )

    selected = next((option for option in options if option["id"] == int(collected["room_id"])), None)
    if not selected:
        collected.pop("room_id", None)
        save_action_state(state_key, "BOOK_ROOM", collected, ["room_id"])
        return action_response("That room is not available for these dates. Please choose another room.", "BOOK_ROOM", "needs_selection", missing_fields=["room_id"], options=options)

    booking_data = BookingCreate(
        hotel_id=hotel.id,
        room_id=selected["id"],
        check_in_date=check_in,
        check_out_date=check_out,
        number_of_rooms=selected["number_of_rooms"],
        number_of_guests=guests,
    )
    try:
        validate_booking(db, user, booking_data)
    except HTTPException as exc:
        logger.info("assistant action validation_failed intent=BOOK_ROOM user_id=%s detail=%s", user.id, exc.detail)
        return action_response(str(exc.detail), "BOOK_ROOM", "error")

    parameters = booking_data.model_dump(mode="json")
    token = create_confirmation(user.id, "BOOK_ROOM", parameters)
    collected["pending_token"] = token
    summary = {
        "hotel_id": hotel.id,
        "hotel_name": hotel.name,
        "room_id": selected["id"],
        "room_type": selected["room_type"],
        "capacity": selected["capacity"],
        "check_in": check_in.isoformat(),
        "check_out": check_out.isoformat(),
        "guest_count": guests,
        "number_of_rooms": selected["number_of_rooms"],
        "nights": selected["nights"],
        "price_per_night": selected["price_per_night"],
        "total_price": selected["total_price"],
    }
    save_action_state(state_key, "BOOK_ROOM", collected, [])
    logger.info("assistant confirmation_created intent=BOOK_ROOM user_id=%s hotel_id=%s room_id=%s", user.id, hotel.id, selected["id"])
    return action_response(
        "Please review the booking summary and explicitly confirm the booking.",
        "BOOK_ROOM",
        "needs_confirmation",
        type="confirmation_required",
        booking_summary=summary,
        data=summary,
        pending_action={"action": "BOOK_ROOM"},
        action_token=token,
    )


def handle_add_review(db: Session, user: User | None, entities: dict[str, Any], state_key: str, message: str) -> dict[str, Any]:
    if not user:
        return action_response("Please log in before adding a review.", "ADD_REVIEW", "error", type="auth_required")
    state = get_action_state(state_key)
    collected = dict(state.get("entities", {})) if state and state.get("intent") == "ADD_REVIEW" else {}
    collected.update({key: value for key, value in entities.items() if value is not None})
    missing = [field for field in ("booking_id", "rating") if not collected.get(field)]
    if missing:
        save_action_state(state_key, "ADD_REVIEW", collected, missing)
        prompt = "Which completed booking ID should I review?" if missing[0] == "booking_id" else "What rating from 1 to 5 would you like to give?"
        return action_response(prompt, "ADD_REVIEW", "needs_input", missing_fields=missing)
    booking = db.query(Booking).filter(Booking.id == int(collected["booking_id"]), Booking.user_id == user.id).first()
    if not booking:
        return action_response("I could not find that booking in your account.", "ADD_REVIEW", "error")
    if booking.booking_status != "completed":
        return action_response("Only completed stays can be reviewed.", "ADD_REVIEW", "error")
    if db.query(Review).filter(Review.booking_id == booking.id).first():
        return action_response("That booking already has a review.", "ADD_REVIEW", "error")
    rating = int(collected["rating"])
    if rating < 1 or rating > 5:
        return action_response("Rating must be from 1 to 5.", "ADD_REVIEW", "needs_input", missing_fields=["rating"])
    comment = str(collected.get("comment") or "").strip() or None
    parameters = ReviewCreate(hotel_id=booking.hotel_id, booking_id=booking.id, rating=rating, comment=comment).model_dump()
    token = create_confirmation(user.id, "ADD_REVIEW", parameters)
    collected["pending_token"] = token
    save_action_state(state_key, "ADD_REVIEW", collected, [])
    summary = {"booking_id": booking.id, "hotel_name": booking.hotel.name, "rating": rating, "comment": comment}
    return action_response("Please confirm that you want to submit this review.", "ADD_REVIEW", "needs_confirmation", type="confirmation_required", data=summary, action_token=token)


def handle_apply_coupon(db: Session, user: User | None, entities: dict[str, Any], state_key: str, message: str) -> dict[str, Any]:
    state = get_action_state(state_key)
    collected = dict(state.get("entities", {})) if state and state.get("intent") == "APPLY_COUPON" else {}
    collected.update({key: value for key, value in entities.items() if value is not None})
    code = str(collected.get("coupon_code") or "").strip().upper()
    if not code and re.fullmatch(r"[A-Za-z0-9_-]{3,30}", message.strip()):
        code = message.strip().upper()
    if not code:
        save_action_state(state_key, "APPLY_COUPON", collected, ["coupon_code"])
        return action_response("Which coupon code should I validate?", "APPLY_COUPON", "needs_input", missing_fields=["coupon_code"])
    coupon = db.query(Coupon).filter(Coupon.code == code).first()
    now = datetime.utcnow()
    if not coupon or not coupon.is_active or not (coupon.valid_from <= now <= coupon.valid_to):
        clear_action_state(state_key)
        return action_response("That coupon is invalid or expired.", "APPLY_COUPON", "error")
    data = {
        "code": coupon.code,
        "discount_type": coupon.discount_type,
        "discount_value": float(coupon.discount_value),
        "minimum_booking_amount": float(coupon.min_booking_amount),
        "maximum_discount": float(coupon.max_discount) if coupon.max_discount is not None else None,
        "valid_to": coupon.valid_to.isoformat(),
    }
    clear_action_state(state_key)
    return action_response("The coupon is active. Its final discount will be calculated by the backend during a supported checkout flow.", "APPLY_COUPON", "answered", data=data)


ACTION_HANDLERS: dict[str, Callable[..., dict[str, Any]]] = {
    "BOOK_ROOM": handle_book_room,
    "ADD_REVIEW": handle_add_review,
    "APPLY_COUPON": handle_apply_coupon,
}

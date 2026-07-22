import logging
import re
from datetime import date
from datetime import datetime
from decimal import Decimal
from typing import Any, Callable

from fastapi import HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func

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


def _room_option(db: Session, room: Room, check_in: date, check_out: date, guests: int, requested_rooms: int = 1) -> dict[str, Any]:
    nights = (check_out - check_in).days
    rooms_needed = max(requested_rooms, (guests + room.capacity - 1) // room.capacity)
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
    if user and user.role != "customer":
        return action_response("Only customer accounts can book rooms.", "BOOK_ROOM", "error", type="permission_denied")

    state = get_action_state(state_key)
    collected = dict(state.get("entities", {})) if state and state.get("intent") == "BOOK_ROOM" else {}
    collected.update({key: value for key, value in entities.items() if value is not None})

    # A numbered follow-up can only select from the latest options saved by us.
    selection_index = entities.get("selection_index")
    if selection_index:
        index = int(selection_index) - 1
        option_key = "room_options" if collected.get("hotel_id") and collected.get("room_options") else "hotel_options"
        options = collected.get(option_key, [])
        if 0 <= index < len(options):
            collected["room_id" if option_key == "room_options" else "hotel_id"] = options[index]
        else:
            return action_response("Please choose one of the options I most recently showed.", "BOOK_ROOM", "needs_selection", type="form_required")

    if not collected.get("hotel_id") and collected.get("hotel_name"):
        hotel_name_reply = str(collected["hotel_name"]).strip()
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

    if not collected.get("city") and not collected.get("hotel_id") and not collected.get("hotel_name"):
        save_action_state(state_key, "BOOK_ROOM", collected, ["city"])
        return action_response(
            "I can help with that. Which city would you like to stay in?",
            "BOOK_ROOM", "needs_input", type="form_required", missing_fields=["city"],
            data={"missing_fields": ["city"], "booking_state": collected},
            suggestions=["Goa", "Delhi", "Mumbai", "Bangalore"],
        )

    # Search by structured hotel filters and keep the exact result order for follow-ups.
    if not collected.get("hotel_id"):
        min_prices = (
            db.query(Room.hotel_id.label("hotel_id"), func.min(Room.price_per_night).label("min_price"))
            .filter(Room.is_active.is_(True)).group_by(Room.hotel_id).subquery()
        )
        query = db.query(Hotel, min_prices.c.min_price).join(min_prices, min_prices.c.hotel_id == Hotel.id).filter(Hotel.is_active.is_(True))
        if collected.get("city"):
            query = query.filter(Hotel.city.ilike(f"%{collected['city']}%"))
        if collected.get("star_rating"):
            query = query.filter(Hotel.star_rating == int(collected["star_rating"]))
        if collected.get("max_price"):
            query = query.filter(min_prices.c.min_price <= collected["max_price"])
        rows = query.order_by(min_prices.c.min_price, Hotel.name).limit(8).all()
        hotels = [{"id": hotel.id, "name": hotel.name, "city": hotel.city, "star_rating": hotel.star_rating,
                   "hotel_type": hotel.hotel_type, "min_price": float(min_price),
                   "available_room_count": sum(room.total_rooms for room in hotel.rooms if room.is_active)}
                  for hotel, min_price in rows]
        if not hotels:
            save_action_state(state_key, "BOOK_ROOM", collected, ["hotel_id"])
            return action_response("I couldn't find an active hotel matching those filters. Try another city or budget.", "BOOK_ROOM", "error", type="action_error")
        collected["hotel_options"] = [hotel["id"] for hotel in hotels]
        save_action_state(state_key, "BOOK_ROOM", collected, ["hotel_id"])
        return action_response(f"I found {len(hotels)} matching hotel(s). Which one would you like?", "BOOK_ROOM", "needs_selection",
                               type="hotels", data=hotels, options=hotels, missing_fields=["hotel_id"])

    hotel = db.query(Hotel).filter(Hotel.id == int(collected["hotel_id"]), Hotel.is_active.is_(True)).first()
    if not hotel:
        collected.pop("hotel_id", None)
        save_action_state(state_key, "BOOK_ROOM", collected, ["hotel_id"])
        return action_response("That hotel is no longer available. Please choose another hotel.", "BOOK_ROOM", "error", type="action_error")

    # Show rooms before asking dates; live availability is checked once dates exist.
    rooms = db.query(Room).filter(Room.hotel_id == hotel.id, Room.is_active.is_(True)).order_by(Room.price_per_night, Room.id).all()
    if not collected.get("room_id"):
        named_room = next((room for room in rooms if room.room_type.lower() in lowered), None)
        if named_room:
            collected["room_id"] = named_room.id
    if not collected.get("room_id"):
        room_options = [{"id": room.id, "hotel_id": hotel.id, "room_type": room.room_type, "bed_type": room.bed_type,
                         "capacity": room.capacity, "price_per_night": float(room.price_per_night),
                         "total_rooms": room.total_rooms, "availability_pending_dates": True} for room in rooms]
        collected["room_options"] = [room.id for room in rooms]
        collected["hotel_name"] = hotel.name
        save_action_state(state_key, "BOOK_ROOM", collected, ["room_id"])
        return action_response(f"Here are the active rooms at {hotel.name}. Final availability will be checked after you enter dates.",
                               "BOOK_ROOM", "needs_selection", type="room_list", data=room_options,
                               options=room_options, missing_fields=["room_id"])

    required = ["check_in", "check_out", "guest_count", "number_of_rooms"]
    collected.setdefault("number_of_rooms", 1)
    missing = [field for field in required if not collected.get(field)]
    if missing:
        save_action_state(state_key, "BOOK_ROOM", collected, missing)
        prompts = {
            "check_in": "What dates would you like? Enter any future check-in date, or both dates together—for example, 12 August to 15 August.",
            "check_out": "What check-out date would you like? Enter any date after your check-in date.",
            "guest_count": "How many guests will stay?",
        }
        logger.info("assistant action intent=BOOK_ROOM user_id=%s missing_fields=%s", user.id if user else None, missing)
        return action_response(prompts[missing[0]], "BOOK_ROOM", "needs_input", type="form_required", missing_fields=missing,
                               data={"missing_fields": missing, "booking_state": collected})

    try:
        check_in = date.fromisoformat(str(collected["check_in"]))
        check_out = date.fromisoformat(str(collected["check_out"]))
        guests = int(collected["guest_count"])
    except (TypeError, ValueError):
        save_action_state(state_key, "BOOK_ROOM", collected, ["check_in", "check_out", "guest_count"])
        return action_response("Please provide valid dates and a positive guest count.", "BOOK_ROOM", "needs_input", type="form_required", missing_fields=["check_in", "check_out", "guest_count"])

    if check_in < date.today():
        return action_response("Check-in cannot be in the past. What new check-in date would you like?", "BOOK_ROOM", "needs_input", type="form_required", missing_fields=["check_in"])
    if check_out <= check_in:
        return action_response("Check-out must be after check-in. What new check-out date would you like?", "BOOK_ROOM", "needs_input", type="form_required", missing_fields=["check_out"])
    if guests <= 0:
        return action_response("Guest count must be positive. How many guests will stay?", "BOOK_ROOM", "needs_input", type="form_required", missing_fields=["guest_count"])

    options = [
        _room_option(db, room, check_in, check_out, guests, int(collected.get("number_of_rooms", 1)))
        for room in rooms
        if room.capacity > 0
    ]
    options = [option for option in options if option["available_for_dates"] >= option["number_of_rooms"]]
    if not options:
        save_action_state(state_key, "BOOK_ROOM", collected, ["check_in", "check_out"])
        return action_response("No rooms are available for those dates and guest count. Please choose different dates.", "BOOK_ROOM", "error", type="action_error", missing_fields=["check_in", "check_out"])

    selected = next((option for option in options if option["id"] == int(collected["room_id"])), None)
    if not selected:
        collected.pop("room_id", None)
        save_action_state(state_key, "BOOK_ROOM", collected, ["room_id"])
        return action_response("That room is not available for these dates. Please choose another room.", "BOOK_ROOM", "needs_selection", type="room_list", missing_fields=["room_id"], data=options, options=options)

    booking_data = BookingCreate(
        hotel_id=hotel.id,
        room_id=selected["id"],
        check_in_date=check_in,
        check_out_date=check_out,
        number_of_rooms=int(collected.get("number_of_rooms", 1)),
        number_of_guests=guests,
        coupon_code=collected.get("coupon_code"),
    )
    if not user:
        save_action_state(state_key, "BOOK_ROOM", collected, [])
        return action_response("Please log in before confirming the booking. I have kept your selected hotel and room.",
                               "BOOK_ROOM", "error", type="auth_required", data={"booking_state": collected})
    try:
        _validated_hotel, _validated_room, _nights, final_total = validate_booking(db, user, booking_data)
    except HTTPException as exc:
        logger.info("assistant action validation_failed intent=BOOK_ROOM user_id=%s detail=%s", user.id, exc.detail)
        return action_response(str(exc.detail), "BOOK_ROOM", "error", type="action_error")

    parameters = booking_data.model_dump(mode="json")
    token = create_confirmation(user.id, "CREATE_BOOKING", parameters, conversation_key=state_key)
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
        "number_of_rooms": booking_data.number_of_rooms,
        "nights": selected["nights"],
        "price_per_night": selected["price_per_night"],
        "subtotal": selected["total_price"],
        "discount": float(Decimal(str(selected["total_price"])) - final_total),
        "total_price": float(final_total),
        "coupon_code": booking_data.coupon_code,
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
        pending_action={"action": "CREATE_BOOKING", "parameters": parameters},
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

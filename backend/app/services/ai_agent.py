from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
import logging
from typing import Any, Callable #calling any function str, list

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.api.routes.bookings import cancel_booking, complete_finished_bookings
from backend.app.api.routes.reviews import create_review
from backend.app.models import Booking, Coupon, DocumentChunk, Hotel, HotelDocument, Review, Room, User
from backend.app.rag.rag_service import get_rag_answer
from backend.app.schemas import BookingCreate, ReviewCreate
from backend.app.services.assistant_confirmation import consume_confirmation, create_confirmation
from backend.app.services.assistant_actions import ACTION_HANDLERS
from backend.app.services.assistant_state import clear_action_state, get_action_state, save_action_state, state_key
from backend.app.services.booking_service import create_booking_record
from backend.app.services.groq_service import ask_groq
from backend.app.services.intent_detector import detect_intent, extract_entities

logger = logging.getLogger(__name__)
CONFIDENCE_THRESHOLD = 0.65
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


CUSTOMER_INTENTS = {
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
    "SELECT_HOTEL",
    "HOTEL_DETAILS",
    "HOTEL_AMENITIES",
    "SHOW_ROOMS",
    "BOOK_ROOM",
    "ADD_REVIEW",
    "APPLY_COUPON",
    "CANCEL_BOOKING",
    "LIST_COUPONS",
    "SHOW_REVIEWS",
    "UNKNOWN",
}

MANAGER_INTENTS = {
    *CUSTOMER_INTENTS,
    "OWNER_BOOKING_COUNT",
    "OWNER_HOTEL_BOOKINGS",
    "OWNER_REVENUE_SUMMARY",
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
}

ADMIN_INTENTS = {
    *MANAGER_INTENTS,
    "ADMIN_DASHBOARD",
    "PLATFORM_SUMMARY",
    "SEARCH_USERS",
    "LIST_HOTELS",
    "SHOW_USERS",
    "SHOW_PLATFORM_REVENUE",
    "SHOW_BOOKING_TRENDS",
    "SHOW_TOP_HOTELS",
    "SHOW_FAILED_DOCUMENT_INDEXING",
}


def _money(value: Decimal | int | float | None) -> str:
    return f"{Decimal(value or 0):,.0f}"


def _response(
    response_type: str,
    message: str,
    data: Any = None,
    suggestions: list[str] | None = None,
    pending_action: dict[str, Any] | None = None,
    confirmation_token: str | None = None,
) -> dict[str, Any]:
    return {
        "type": response_type,
        "message": message,
        "data": data,
        "suggestions": suggestions or [],
        "pending_action": pending_action,
        "confirmation_token": confirmation_token,    #every API should follow the same structure 
    }


def _role_intents(user: User | None) -> set[str]:
    if not user:
        return CUSTOMER_INTENTS
    if user.role == "admin":
        return ADMIN_INTENTS
    if user.role == "hotel_owner":
        return MANAGER_INTENTS
    return CUSTOMER_INTENTS


def _contextual_message(message: str, history: list[dict] | None) -> str:
    if not history:
        return message

    recent_user_messages = [
        str(item.get("content", "")).strip()
        for item in history[-4:]
        if str(item.get("role", "")).lower() == "user" and str(item.get("content", "")).strip()
    ]
    return " ".join(recent_user_messages + [message])


def _requires_login() -> dict[str, Any]:
    return _response("auth_required", "Please log in first so I can access account-specific information.")


def _clarification() -> dict[str, Any]:
    return _response(
        "clarification",
        "I am not sure whether you want booking details, hotel recommendations, or a policy answer. Could you clarify?",
    )


def _comparison_clarification() -> dict[str, Any]:
    return _response(
        "clarification",
        "I do not have enough specific information to answer that safely. Please tell me which hotels, booking, or policy you mean.",
        suggestions=["Compare these hotels", "Show 5-star hotels", "Find hotels under 5000"],
    )


def _conversational(intent: str) -> dict[str, Any]:
    if intent == "GREETING":
        return _response("message", "Hi! How can I help with your stay today?", suggestions=["My bookings", "Cancellation policy"])
    if intent == "SMALL_TALK":
        return _response("message", "I can help with hotels, bookings, rooms, and hotel policy questions.")
    return _response("message", "Got it.")


def _date_range_this_month() -> tuple[date, date]:
    today = date.today()
    start = today.replace(day=1)
    if today.month == 12:
        end = today.replace(year=today.year + 1, month=1, day=1)
    else:
        end = today.replace(month=today.month + 1, day=1)
    return start, end


def _hotel_summary(db: Session, hotel: Hotel) -> dict[str, Any]:
    min_price = (
        db.query(func.min(Room.price_per_night))
        .filter(Room.hotel_id == hotel.id, Room.is_active.is_(True))
        .scalar()
    )
    return {
        "id": hotel.id,
        "name": hotel.name,
        "city": hotel.city,
        "state": hotel.state,
        "star_rating": hotel.star_rating,
        "hotel_type": hotel.hotel_type,
        "is_active": hotel.is_active,
        "min_price": float(min_price) if min_price is not None else None,
    }


def _booking_summary(booking: Booking) -> dict[str, Any]:
    return {
        "id": booking.id,
        "hotel_id": booking.hotel_id,
        "hotel_name": booking.hotel.name,
        "room_id": booking.room_id,
        "room_type": booking.room.room_type,
        "check_in_date": booking.check_in_date.isoformat(),
        "check_out_date": booking.check_out_date.isoformat(),
        "number_of_guests": booking.number_of_guests,
        "number_of_rooms": booking.number_of_rooms,
        "total_price": float(booking.total_price),
        "status": booking.booking_status,
    }


def _booking_status_counts(bookings: list[Booking]) -> dict[str, int]:
    return dict(Counter(booking.booking_status for booking in bookings))


def _room_summary(room: Room) -> dict[str, Any]:
    return {
        "id": room.id,
        "hotel_id": room.hotel_id,
        "hotel_name": room.hotel.name,
        "room_type": room.room_type,
        "bed_type": room.bed_type,
        "capacity": room.capacity,
        "price_per_night": float(room.price_per_night),
        "total_rooms": room.total_rooms,
        "available_rooms": room.available_rooms,
        "is_active": room.is_active,
    }


def _document_summary(document: HotelDocument) -> dict[str, Any]:
    return {
        "id": document.id,
        "hotel_id": document.hotel_id,
        "hotel_name": document.hotel.name,
        "title": document.title,
        "document_type": document.document_type,
        "filename": document.original_filename,
        "file_size": document.file_size,
        "has_extracted_text": bool(document.extracted_text),
        "created_at": document.created_at.isoformat(),
    }


def _coupon_summary(coupon: Coupon) -> dict[str, Any]:
    return {
        "id": coupon.id,
        "code": coupon.code,
        "discount_type": coupon.discount_type,
        "discount_value": float(coupon.discount_value),
        "min_booking_amount": float(coupon.min_booking_amount),
        "max_discount": float(coupon.max_discount) if coupon.max_discount is not None else None,
        "valid_to": coupon.valid_to.isoformat(),
        "is_active": coupon.is_active,
    }


def _owned_hotels(db: Session, user: User) -> list[Hotel]:
    if user.role == "hotel_owner":
        return db.query(Hotel).filter(Hotel.owner_id == user.id, Hotel.is_active.is_(True)).order_by(Hotel.name).all()
    if user.role == "admin":
        return db.query(Hotel).filter(Hotel.is_active.is_(True)).order_by(Hotel.name).all()
    return []


def _resolve_hotel(
    db: Session,
    user: User | None,
    hotel_id: int | None,
    entities: dict[str, Any],
    message: str,
    require_manager_scope: bool = False,
) -> tuple[Hotel | None, dict[str, Any] | None]:
    query = db.query(Hotel)
    if require_manager_scope and user and user.role == "hotel_owner":
        query = query.filter(Hotel.owner_id == user.id)

    if hotel_id:
        hotel = query.filter(Hotel.id == hotel_id, Hotel.is_active.is_(True)).first()
        if not hotel:
            return None, _response("permission_denied", "That hotel was not found in your allowed scope.")
        return hotel, None

    search_text = " ".join(str(value) for value in [entities.get("hotel_name"), message] if value).lower()
    scoped_hotels = query.filter(Hotel.is_active.is_(True)).all()
    matches = [hotel for hotel in scoped_hotels if hotel.name.lower() in search_text]
    if matches:
        matches.sort(key=lambda hotel: len(hotel.name), reverse=True)
        return matches[0], None

    city = str(entities.get("city") or "").strip().lower()
    if city:
        city_matches = [hotel for hotel in scoped_hotels if hotel.city and hotel.city.lower() == city]
        if len(city_matches) == 1:
            return city_matches[0], None
        if require_manager_scope and len(city_matches) > 1:
            return None, _response(
                "form_required",
                "Which hotel do you mean?",
                [_hotel_summary(db, hotel) for hotel in city_matches],
                suggestions=[hotel.name for hotel in city_matches[:4]],
            )

    if require_manager_scope:
        if len(scoped_hotels) == 1:
            return scoped_hotels[0], None
        if len(scoped_hotels) > 1:
            return None, _response(
                "form_required",
                "Which hotel do you mean?",
                [_hotel_summary(db, hotel) for hotel in scoped_hotels],
                suggestions=[hotel.name for hotel in scoped_hotels[:4]],
            )

    return None, None


def _select_hotel(db: Session, user: User | None, entities: dict[str, Any], message: str) -> dict[str, Any]:
    if not user or user.role not in {"hotel_owner", "admin"}:
        return _response("clarification", "Please open a hotel details page or name the hotel you mean.")

    hotel, follow_up = _resolve_hotel(db, user, None, entities, message, require_manager_scope=True)
    if follow_up:
        return follow_up
    if not hotel:
        return _response("clarification", "I could not match that to a hotel in your allowed scope.")

    return _response(
        "message",
        f"{hotel.name} selected. What would you like to know about it?",
        {
            "selected_hotel_id": hotel.id,
            "hotel_id": hotel.id,
            "hotel": _hotel_summary(db, hotel),
        },
        [
            "Booking count",
            "Today's check-ins",
            "Today's check-outs",
            "Available rooms",
            "Revenue summary",
            "Recent reviews",
            "Documents",
            "Cancellation policy",
        ],
    )


def _bookings_for_hotels(db: Session, hotel_ids: list[int]):
    return db.query(Booking).filter(Booking.hotel_id.in_(hotel_ids)) if hotel_ids else db.query(Booking).filter(False)


def _metric_summary_for_hotels(db: Session, hotels: list[Hotel], start: date, end: date) -> dict[str, Any]:
    hotel_ids = [hotel.id for hotel in hotels]
    bookings = _bookings_for_hotels(db, hotel_ids).filter(
        Booking.check_in_date < end,
        Booking.check_out_date > start,
    ).all()
    confirmed_or_completed = [booking for booking in bookings if booking.booking_status != "cancelled"]
    cancellations = [booking for booking in bookings if booking.booking_status == "cancelled"]
    revenue = sum(booking.total_price for booking in confirmed_or_completed)
    total_rooms = sum(room.total_rooms for room in db.query(Room).filter(Room.hotel_id.in_(hotel_ids), Room.is_active.is_(True)).all())
    period_days = max((end - start).days, 1)
    occupied_room_nights = sum(
        max((min(booking.check_out_date, end) - max(booking.check_in_date, start)).days, 0) * booking.number_of_rooms
        for booking in confirmed_or_completed
    )
    available_room_nights = total_rooms * period_days
    occupancy_rate = round((occupied_room_nights / available_room_nights) * 100, 1) if available_room_nights else 0
    reviews = db.query(Review).filter(Review.hotel_id.in_(hotel_ids)).all() if hotel_ids else []
    average_rating = round(sum(review.rating for review in reviews) / len(reviews), 1) if reviews else None

    return {
        "bookings": len(bookings),
        "confirmed_bookings": len(confirmed_or_completed),
        "revenue": float(revenue),
        "cancellations": len(cancellations),
        "occupancy_rate": occupancy_rate,
        "average_rating": average_rating,
        "hotel_count": len(hotels),
        "date_from": start.isoformat(),
        "date_to": (end - timedelta(days=1)).isoformat(),
    }


def _search_hotels(db: Session, entities: dict[str, Any]) -> dict[str, Any]:
    query = db.query(Hotel).filter(Hotel.is_active.is_(True))
    city = entities.get("city")
    if city:
        query = query.filter(Hotel.city.ilike(f"%{city}%"))
    star_rating = entities.get("star_rating")
    if star_rating:
        query = query.filter(Hotel.star_rating == int(star_rating))
    hotels = query.order_by(Hotel.star_rating.desc().nullslast(), Hotel.name.asc()).all()
    max_price = entities.get("max_price")
    results = []
    for hotel in hotels:
        summary = _hotel_summary(db, hotel)
        if max_price and (summary["min_price"] is None or summary["min_price"] > float(max_price)):
            continue
        results.append(summary)
    message = f"I found {len(results)} matching hotel(s)."
    return _response("hotels", message, results[:8], ["My bookings", "Cancellation policy"])


def _search_hotels_raw(db: Session, entities: dict[str, Any]) -> list[Hotel]:
    query = db.query(Hotel).filter(Hotel.is_active.is_(True))
    city = entities.get("city")
    if city:
        query = query.filter(Hotel.city.ilike(f"%{city}%"))
    star_rating = entities.get("star_rating")
    if star_rating:
        query = query.filter(Hotel.star_rating == int(star_rating))
    hotels = query.order_by(Hotel.star_rating.desc().nullslast(), Hotel.name.asc()).all()
    max_price = entities.get("max_price")
    if not max_price:
        return hotels

    results = []
    for hotel in hotels:
        min_price = (
            db.query(func.min(Room.price_per_night))
            .filter(Room.hotel_id == hotel.id, Room.is_active.is_(True))
            .scalar()
        )
        if min_price is not None and min_price <= Decimal(str(max_price)):
            results.append(hotel)
    return results


def _search_with_policy(db: Session, message: str, entities: dict[str, Any], history: list[dict] | None) -> dict[str, Any]:
    hotels = _search_hotels_raw(db, entities)
    if not hotels:
        return _response("hotels", "I could not find a matching hotel to check policy for.", [])

    hotel = hotels[0]
    policy_answer = get_rag_answer(message, hotel_id=hotel.id, history=history)
    data = {
        "hotel": _hotel_summary(db, hotel),
        "policy_answer": policy_answer,
    }
    return _response(
        "policy_answer",
        f"{hotel.name} matches your hotel filters. {policy_answer}",
        data,
        suggestions=["Show rooms", "My bookings"],
    )


def _list_coupons(db: Session) -> dict[str, Any]:
    coupons = db.query(Coupon).order_by(Coupon.valid_to.desc()).all()
    return _response("coupon_list", f"I found {len(coupons)} coupon(s).", [_coupon_summary(coupon) for coupon in coupons[:10]])


def _show_bookings(db: Session, user: User | None, hotel_id: int | None = None) -> dict[str, Any]:
    if not user:
        return _requires_login()
    complete_finished_bookings(db)
    query = _scoped_booking_query(db, user)
    if hotel_id and user.role in {"hotel_owner", "admin"}:
        hotel, follow_up = _resolve_hotel(db, user, hotel_id, {}, "", require_manager_scope=True)
        if follow_up:
            return follow_up
        if hotel:
            query = query.filter(Booking.hotel_id == hotel.id)
    bookings = query.order_by(Booking.created_at.desc()).limit(10).all()
    return _response("bookings", f"I found {len(bookings)} recent booking(s).", [_booking_summary(item) for item in bookings])


def _scoped_booking_query(db: Session, user: User):
    if user.role == "customer":
        return db.query(Booking).filter(Booking.user_id == user.id)
    if user.role == "hotel_owner":
        return db.query(Booking).join(Hotel, Booking.hotel_id == Hotel.id).filter(Hotel.owner_id == user.id)
    if user.role == "admin":
        return db.query(Booking)
    return db.query(Booking).filter(False)


def _booking_count(db: Session, user: User | None, owner_scope: bool = False, hotel_id: int | None = None) -> dict[str, Any]:
    if not user:
        return _requires_login()

    complete_finished_bookings(db)
    if owner_scope or user.role == "hotel_owner":
        if user.role not in {"hotel_owner", "admin"}:
            return _response("permission_denied", "Only hotel owners or admins can view hotel booking totals.")
        hotel = None
        if hotel_id:
            hotel, follow_up = _resolve_hotel(db, user, hotel_id, {}, "", require_manager_scope=True)
            if follow_up:
                return follow_up
        query = _scoped_booking_query(db, user)
        if hotel:
            query = query.filter(Booking.hotel_id == hotel.id)
            label = f"{hotel.name} has received"
        else:
            label = "Your hotels have received"
    else:
        query = db.query(Booking).filter(Booking.user_id == user.id)
        label = "You have made"

    bookings = query.all()
    counts = _booking_status_counts(bookings)
    if bookings:
        parts = [f"{count} {status}" for status, count in sorted(counts.items())]
        message = f"{label} {len(bookings)} booking(s) in total, including {', '.join(parts)}."
    else:
        message = f"{label} 0 booking(s) so far."

    return _response("booking_count", message, {"total": len(bookings), "by_status": counts})


def _booking_history(db: Session, user: User | None) -> dict[str, Any]:
    if not user:
        return _requires_login()

    complete_finished_bookings(db)
    bookings = (
        _scoped_booking_query(db, user)
        .order_by(Booking.created_at.desc())
        .limit(10)
        .all()
    )
    return _response("bookings", f"I found {len(bookings)} booking(s) in your history.", [_booking_summary(item) for item in bookings])


def _booking_status(db: Session, user: User | None, entities: dict[str, Any]) -> dict[str, Any]:
    if not user:
        return _requires_login()

    booking_id = entities.get("booking_id")
    if not booking_id:
        return _response("clarification", "Which booking ID should I check?")

    booking = _scoped_booking_query(db, user).filter(Booking.id == int(booking_id)).first()
    if not booking:
        return _response("permission_denied", "I could not find that booking in your allowed scope.")

    message = f"Booking #{booking.id} is currently {booking.booking_status}."
    return _response("bookings", message, [_booking_summary(booking)])


def _cancel_booking_request(db: Session, user: User | None, entities: dict[str, Any]) -> dict[str, Any]:
    if not user:
        return _requires_login()
    booking_id = entities.get("booking_id")
    if not booking_id:
        return _response("form_required", "Which booking id should I cancel?")
    booking = db.query(Booking).filter(Booking.id == int(booking_id), Booking.user_id == user.id).first()
    if not booking:
        return _response("action_error", "I could not find that booking in your account.")
    if booking.booking_status != "confirmed":
        return _response("action_error", "Only confirmed bookings can be cancelled.")
    token = create_confirmation(user.id, "CANCEL_BOOKING", {"booking_id": booking.id})
    return _response(
        "confirmation_required",
        f"Confirm cancellation for Booking #{booking.id} at {booking.hotel.name}?",
        _booking_summary(booking),
        pending_action={"action": "CANCEL_BOOKING", "parameters": {"booking_id": booking.id}},
        confirmation_token=token,
    )


def _show_rooms(db: Session, user: User | None, hotel: Hotel | None) -> dict[str, Any]:
    if not hotel:
        return _response("form_required", "Which hotel should I show rooms for?")
    rooms = db.query(Room).filter(Room.hotel_id == hotel.id, Room.is_active.is_(True)).order_by(Room.price_per_night).all()
    return _response("room_list", f"{hotel.name} has {len(rooms)} active room type(s).", [_room_summary(room) for room in rooms])


def _hotel_details(db: Session, user: User | None, entities: dict[str, Any], hotel_id: int | None) -> dict[str, Any]:
    scoped = bool(user and user.role in {"hotel_owner", "admin"})
    hotel, follow_up = _resolve_hotel(db, user if scoped else None, hotel_id, entities, "", require_manager_scope=scoped)
    if follow_up:
        return follow_up
    if not hotel:
        return _response("clarification", "Which hotel should I show details for?")
    return _response("hotels", f"Here are the details for {hotel.name}.", [_hotel_summary(db, hotel)])


def _hotel_amenities(db: Session, user: User | None, entities: dict[str, Any], hotel_id: int | None) -> dict[str, Any]:
    scoped = bool(user and user.role in {"hotel_owner", "admin"})
    hotel, follow_up = _resolve_hotel(db, user if scoped else None, hotel_id, entities, "", require_manager_scope=scoped)
    if follow_up:
        return follow_up
    if not hotel:
        return _response("clarification", "Which hotel should I show amenities for?")

    amenities = [
        {"id": link.amenity.id, "name": link.amenity.name, "category": link.amenity.category}
        for link in hotel.hotel_amenities
    ]
    return _response("message", f"{hotel.name} has {len(amenities)} listed amenity/amenities.", amenities)


def _customer_reviews(db: Session, hotel: Hotel | None) -> dict[str, Any]:
    if not hotel:
        return _response("form_required", "Which hotel should I show reviews for?")
    reviews = db.query(Review).filter(Review.hotel_id == hotel.id).order_by(Review.created_at.desc()).limit(8).all()
    data = [
        {
            "id": item.id,
            "hotel_id": item.hotel_id,
            "hotel_name": item.hotel.name,
            "rating": item.rating,
            "comment": item.comment or "",
            "created_at": item.created_at.isoformat(),
        }
        for item in reviews
    ]
    return _response("review_list", f"I found {len(data)} recent review(s) for {hotel.name}.", data)


def _manager_hotels_required(db: Session, user: User | None) -> list[Hotel] | dict[str, Any]:
    if not user:
        return _requires_login()
    if user.role not in {"hotel_owner", "admin"}:
        return _response("permission_denied", "Only manager or admin accounts can use that operation.")
    hotels = _owned_hotels(db, user)
    if not hotels:
        return _response("metric_summary", "No hotels are assigned to your account yet.", {})
    return hotels


def _manager_dashboard(db: Session, user: User | None, entities: dict[str, Any], message: str, hotel_id: int | None) -> dict[str, Any]:
    hotels_or_response = _manager_hotels_required(db, user)
    if isinstance(hotels_or_response, dict):
        return hotels_or_response
    hotel, follow_up = _resolve_hotel(db, user, hotel_id, entities, message, require_manager_scope=True)
    if follow_up:
        return follow_up
    hotels = [hotel] if hotel else hotels_or_response
    start, end = _date_range_this_month()
    data = _metric_summary_for_hotels(db, hotels, start, end)
    today = date.today()
    hotel_ids = [item.id for item in hotels]
    data["check_ins_today"] = _bookings_for_hotels(db, hotel_ids).filter(Booking.check_in_date == today, Booking.booking_status == "confirmed").count()
    data["check_outs_today"] = _bookings_for_hotels(db, hotel_ids).filter(Booking.check_out_date == today, Booking.booking_status == "confirmed").count()
    return _response("metric_summary", "Here is your manager operations summary.", data, ["Today's check-ins", "Revenue summary", "Recent reviews"])


def _manager_bookings_by_date(db: Session, user: User | None, intent: str, entities: dict[str, Any], message: str, hotel_id: int | None) -> dict[str, Any]:
    hotels_or_response = _manager_hotels_required(db, user)
    if isinstance(hotels_or_response, dict):
        return hotels_or_response
    hotel, follow_up = _resolve_hotel(db, user, hotel_id, entities, message, require_manager_scope=True)
    if follow_up:
        return follow_up
    hotels = [hotel] if hotel else hotels_or_response
    today = date.today()
    query = _bookings_for_hotels(db, [item.id for item in hotels]).filter(Booking.booking_status == "confirmed")
    if intent == "SHOW_UPCOMING_CHECKOUTS":
        query = query.filter(Booking.check_out_date == today)
        label = "checking out today"
    elif intent == "SHOW_CURRENT_GUESTS":
        query = query.filter(Booking.check_in_date <= today, Booking.check_out_date > today)
        label = "currently staying"
    else:
        query = query.filter(Booking.check_in_date == today)
        label = "checking in today"
    bookings = query.order_by(Booking.check_in_date.asc()).all()
    return _response("bookings", f"{len(bookings)} booking(s) are {label}.", [_booking_summary(item) for item in bookings])


def _manager_available_rooms(db: Session, user: User | None, entities: dict[str, Any], message: str, hotel_id: int | None) -> dict[str, Any]:
    hotels_or_response = _manager_hotels_required(db, user)
    if isinstance(hotels_or_response, dict):
        return hotels_or_response
    hotel, follow_up = _resolve_hotel(db, user, hotel_id, entities, message, require_manager_scope=True)
    if follow_up:
        return follow_up
    hotel_ids = [hotel.id] if hotel else [item.id for item in hotels_or_response]
    rooms = db.query(Room).filter(Room.hotel_id.in_(hotel_ids), Room.is_active.is_(True), Room.available_rooms > 0).order_by(Room.hotel_id, Room.room_type).all()
    return _response("room_list", f"I found {len(rooms)} available room type(s).", [_room_summary(room) for room in rooms])


def _manager_documents(db: Session, user: User | None, entities: dict[str, Any], message: str, hotel_id: int | None) -> dict[str, Any]:
    hotels_or_response = _manager_hotels_required(db, user)
    if isinstance(hotels_or_response, dict):
        return hotels_or_response
    hotel, follow_up = _resolve_hotel(db, user, hotel_id, entities, message, require_manager_scope=True)
    if follow_up:
        return follow_up
    hotel_ids = [hotel.id] if hotel else [item.id for item in hotels_or_response]
    documents = db.query(HotelDocument).filter(HotelDocument.hotel_id.in_(hotel_ids)).order_by(HotelDocument.created_at.desc()).all()
    return _response("document_list", f"I found {len(documents)} uploaded document(s).", [_document_summary(item) for item in documents])


def _manager_reviews(db: Session, user: User | None, entities: dict[str, Any], message: str, hotel_id: int | None, summarize: bool = False) -> dict[str, Any]:
    hotels_or_response = _manager_hotels_required(db, user)
    if isinstance(hotels_or_response, dict):
        return hotels_or_response
    hotel, follow_up = _resolve_hotel(db, user, hotel_id, entities, message, require_manager_scope=True)
    if follow_up:
        return follow_up
    hotel_ids = [hotel.id] if hotel else [item.id for item in hotels_or_response]
    reviews = db.query(Review).filter(Review.hotel_id.in_(hotel_ids)).order_by(Review.created_at.desc()).limit(12).all()
    data = [{"id": item.id, "hotel_id": item.hotel_id, "hotel_name": item.hotel.name, "rating": item.rating, "comment": item.comment or "", "created_at": item.created_at.isoformat()} for item in reviews]
    if not summarize:
        return _response("review_list", f"I found {len(data)} recent review(s).", data)
    if not data:
        return _response("review_summary", "There are no recent reviews to summarize.", {"positives": [], "complaints": [], "actions": []})
    review_text = "\n".join(f"{item['rating']} stars: {item['comment']}" for item in data if item["comment"])
    try:
        summary = ask_groq(
            f"Summarize these real hotel reviews into positives, complaints, and suggested actions. Keep it short.\n{review_text}",
            system_prompt="You summarize only the review text provided. Do not invent facts.",
            temperature=0.2,
        )
    except RuntimeError:
        summary = "Review summary is temporarily unavailable, but the recent reviews are shown below."
    return _response("review_summary", summary, data)


def _manager_revenue(db: Session, user: User | None, entities: dict[str, Any], message: str, hotel_id: int | None) -> dict[str, Any]:
    hotels_or_response = _manager_hotels_required(db, user)
    if isinstance(hotels_or_response, dict):
        return hotels_or_response
    hotel, follow_up = _resolve_hotel(db, user, hotel_id, entities, message, require_manager_scope=True)
    if follow_up:
        return follow_up
    hotels = [hotel] if hotel else hotels_or_response
    start, end = _date_range_this_month()
    return _response("metric_summary", "Here is the revenue and occupancy summary for this month.", _metric_summary_for_hotels(db, hotels, start, end))


def _manager_policy(db: Session, user: User | None, message: str, hotel_id: int | None, entities: dict[str, Any], history: list[dict] | None) -> dict[str, Any]:
    if user and user.role in {"hotel_owner", "admin"}:
        hotel, follow_up = _resolve_hotel(db, user, hotel_id, entities, message, require_manager_scope=True)
        if follow_up:
            return follow_up
        scoped_hotel_id = hotel.id if hotel else hotel_id
    else:
        scoped_hotel_id = hotel_id
    try:
        answer = get_rag_answer(message, hotel_id=scoped_hotel_id, history=history)
    except RuntimeError:
        answer = "Policy lookup is temporarily unavailable. Please try again in a moment."
    suggestions = ["Show rooms", "Cancellation policy"]
    if user and user.role in {"hotel_owner", "admin"}:
        suggestions = ["Show rooms", "List documents"]
    return _response("policy_answer", answer, suggestions=suggestions)


def _admin_dashboard(db: Session, user: User | None) -> dict[str, Any]:
    if not user:
        return _requires_login()
    if user.role != "admin":
        return _response("permission_denied", "Only admin accounts can view platform summaries.")
    today = date.today()
    bookings_today = db.query(Booking).filter(Booking.created_at >= today).all()
    revenue_today = sum(item.total_price for item in bookings_today if item.booking_status != "cancelled")
    data = {
        "bookings_today": len(bookings_today),
        "active_hotels": db.query(Hotel).filter(Hotel.is_active.is_(True)).count(),
        "active_users": db.query(User).filter(User.is_active.is_(True)).count(),
        "revenue_today": float(revenue_today),
        "cancellations_today": sum(1 for item in bookings_today if item.booking_status == "cancelled"),
        "new_reviews_today": db.query(Review).filter(Review.created_at >= today).count(),
        "failed_document_indexing": 0,
    }
    return _response("metric_summary", "Here is today's platform summary.", data, ["Booking trends", "Top hotels", "List coupons"])


def _admin_users(db: Session, user: User | None, entities: dict[str, Any]) -> dict[str, Any]:
    if not user:
        return _requires_login()
    if user.role != "admin":
        return _response("permission_denied", "Only admin accounts can search users.")
    search_text = str(entities.get("user_name") or entities.get("email") or "").strip()
    query = db.query(User).filter(User.is_active.is_(True))
    if search_text:
        query = query.filter((User.full_name.ilike(f"%{search_text}%")) | (User.email.ilike(f"%{search_text}%")))
    users = query.order_by(User.created_at.desc()).limit(12).all()
    data = [{"id": item.id, "full_name": item.full_name, "email": item.email, "phone_number": item.phone_number, "role": item.role, "is_active": item.is_active} for item in users]
    return _response("user_list", f"I found {len(data)} user(s).", data)


def _admin_hotels(db: Session, user: User | None) -> dict[str, Any]:
    if not user:
        return _requires_login()
    if user.role != "admin":
        return _response("permission_denied", "Only admin accounts can list platform hotels.")
    hotels = db.query(Hotel).order_by(Hotel.created_at.desc()).limit(20).all()
    return _response("hotels", f"I found {len(hotels)} hotel(s).", [_hotel_summary(db, item) for item in hotels])


def _admin_revenue(db: Session, user: User | None) -> dict[str, Any]:
    if not user:
        return _requires_login()
    if user.role != "admin":
        return _response("permission_denied", "Only admin accounts can view platform revenue.")
    start, end = _date_range_this_month()
    hotels = db.query(Hotel).filter(Hotel.is_active.is_(True)).all()
    data = _metric_summary_for_hotels(db, hotels, start, end)
    return _response("metric_summary", "Here is the platform revenue summary for this month.", data)


def _admin_booking_trends(db: Session, user: User | None) -> dict[str, Any]:
    if not user:
        return _requires_login()
    if user.role != "admin":
        return _response("permission_denied", "Only admin accounts can view booking trends.")
    start = date.today() - timedelta(days=13)
    bookings = db.query(Booking).filter(Booking.created_at >= start).all()
    counts: dict[str, dict[str, int]] = defaultdict(lambda: {"bookings": 0, "cancelled": 0})
    for booking in bookings:
        key = booking.created_at.date().isoformat()
        counts[key]["bookings"] += 1
        if booking.booking_status == "cancelled":
            counts[key]["cancelled"] += 1
    data = [{"date": (start + timedelta(days=offset)).isoformat(), **counts[(start + timedelta(days=offset)).isoformat()]} for offset in range(14)]
    return _response("chart_data", "Here are booking trends for the last 14 days.", data)


def _admin_top_hotels(db: Session, user: User | None) -> dict[str, Any]:
    if not user:
        return _requires_login()
    if user.role != "admin":
        return _response("permission_denied", "Only admin accounts can view top hotels.")
    bookings = db.query(Booking).filter(Booking.booking_status != "cancelled").all()
    totals: dict[int, dict[str, Any]] = {}
    for booking in bookings:
        item = totals.setdefault(booking.hotel_id, {"hotel": booking.hotel, "bookings": 0, "revenue": Decimal("0")})
        item["bookings"] += 1
        item["revenue"] += booking.total_price
    ranked = sorted(totals.values(), key=lambda item: (item["revenue"], item["bookings"]), reverse=True)[:8]
    data = [{"id": item["hotel"].id, "name": item["hotel"].name, "city": item["hotel"].city, "bookings": item["bookings"], "revenue": float(item["revenue"])} for item in ranked]
    return _response("hotels", "These are the top hotels by revenue.", data)


def _admin_failed_indexing(db: Session, user: User | None) -> dict[str, Any]:
    if not user:
        return _requires_login()
    if user.role != "admin":
        return _response("permission_denied", "Only admin accounts can inspect indexing status.")
    indexed_document_ids = {row[0] for row in db.query(DocumentChunk.document_id).filter(DocumentChunk.document_id.isnot(None)).distinct().all()}
    documents = db.query(HotelDocument).filter(HotelDocument.extracted_text.isnot(None)).all()
    failed = [document for document in documents if document.id not in indexed_document_ids]
    return _response("document_list", f"I found {len(failed)} document(s) with extracted text but no indexed chunks.", [_document_summary(item) for item in failed])


def _unknown() -> dict[str, Any]:
    return _response(
        "message",
        "I can help with hotel policies, hotel search, bookings, manager operations, and admin reports.",
        suggestions=["Platform summary", "Today's check-ins", "Show hotels in Goa"],
    )


def _dispatch_customer(intent: str) -> Callable:
    return {
        "SEARCH_HOTELS": lambda db, user, entities, message, hotel_id, history: _search_hotels(db, entities),
        "RECOMMEND_HOTELS": lambda db, user, entities, message, hotel_id, history: _search_hotels(db, entities),
        "SHOW_BOOKINGS": lambda db, user, entities, message, hotel_id, history: _show_bookings(db, user, hotel_id),
        "COUNT_BOOKINGS": lambda db, user, entities, message, hotel_id, history: _booking_count(db, user),
        "BOOKING_HISTORY": lambda db, user, entities, message, hotel_id, history: _booking_history(db, user),
        "ASK_BOOKING_STATUS": lambda db, user, entities, message, hotel_id, history: _booking_status(db, user, entities),
        "SHOW_ROOMS": lambda db, user, entities, message, hotel_id, history: _show_rooms(db, user, _resolve_hotel(db, user, hotel_id, entities, message)[0]),
        "CANCEL_BOOKING": lambda db, user, entities, message, hotel_id, history: _cancel_booking_request(db, user, entities),
        "LIST_COUPONS": lambda db, user, entities, message, hotel_id, history: _list_coupons(db),
        "ASK_POLICY": lambda db, user, entities, message, hotel_id, history: _manager_policy(db, user, message, hotel_id, entities, history),
        "ASK_HOTEL_POLICY": lambda db, user, entities, message, hotel_id, history: _manager_policy(db, user, message, hotel_id, entities, history),
        "ASK_CANCELLATION_POLICY": lambda db, user, entities, message, hotel_id, history: _manager_policy(db, user, message, hotel_id, entities, history),
        "ASK_REFUND_POLICY": lambda db, user, entities, message, hotel_id, history: _manager_policy(db, user, message, hotel_id, entities, history),
        "ASK_CHECKIN_POLICY": lambda db, user, entities, message, hotel_id, history: _manager_policy(db, user, message, hotel_id, entities, history),
        "ASK_PET_POLICY": lambda db, user, entities, message, hotel_id, history: _manager_policy(db, user, message, hotel_id, entities, history),
        "ASK_DOCUMENT": lambda db, user, entities, message, hotel_id, history: _manager_policy(db, user, message, hotel_id, entities, history),
        "SELECT_HOTEL": lambda db, user, entities, message, hotel_id, history: _select_hotel(db, user, entities, message),
        "HOTEL_DETAILS": lambda db, user, entities, message, hotel_id, history: _hotel_details(db, user, entities, hotel_id),
        "HOTEL_AMENITIES": lambda db, user, entities, message, hotel_id, history: _hotel_amenities(db, user, entities, hotel_id),
        "SHOW_REVIEWS": lambda db, user, entities, message, hotel_id, history: _customer_reviews(db, _resolve_hotel(db, user, hotel_id, entities, message)[0]),
    }.get(intent, lambda db, user, entities, message, hotel_id, history: _unknown())


def _dispatch_manager(intent: str) -> Callable:
    manager_handlers = {
        "MANAGER_DASHBOARD": lambda db, user, entities, message, hotel_id, history: _manager_dashboard(db, user, entities, message, hotel_id),
        "HOTEL_PERFORMANCE": lambda db, user, entities, message, hotel_id, history: _manager_dashboard(db, user, entities, message, hotel_id),
        "SHOW_TODAY_BOOKINGS": lambda db, user, entities, message, hotel_id, history: _manager_bookings_by_date(db, user, intent, entities, message, hotel_id),
        "SHOW_UPCOMING_CHECKINS": lambda db, user, entities, message, hotel_id, history: _manager_bookings_by_date(db, user, intent, entities, message, hotel_id),
        "SHOW_UPCOMING_CHECKOUTS": lambda db, user, entities, message, hotel_id, history: _manager_bookings_by_date(db, user, intent, entities, message, hotel_id),
        "SHOW_CURRENT_GUESTS": lambda db, user, entities, message, hotel_id, history: _manager_bookings_by_date(db, user, intent, entities, message, hotel_id),
        "SHOW_AVAILABLE_ROOMS": lambda db, user, entities, message, hotel_id, history: _manager_available_rooms(db, user, entities, message, hotel_id),
        "SHOW_OCCUPANCY": lambda db, user, entities, message, hotel_id, history: _manager_revenue(db, user, entities, message, hotel_id),
        "SHOW_REVENUE_SUMMARY": lambda db, user, entities, message, hotel_id, history: _manager_revenue(db, user, entities, message, hotel_id),
        "OWNER_REVENUE_SUMMARY": lambda db, user, entities, message, hotel_id, history: _manager_revenue(db, user, entities, message, hotel_id),
        "OWNER_BOOKING_COUNT": lambda db, user, entities, message, hotel_id, history: _booking_count(db, user, owner_scope=True, hotel_id=hotel_id),
        "OWNER_HOTEL_BOOKINGS": lambda db, user, entities, message, hotel_id, history: _show_bookings(db, user, hotel_id),
        "SHOW_CANCELLATIONS": lambda db, user, entities, message, hotel_id, history: _manager_revenue(db, user, entities, message, hotel_id),
        "LIST_ROOMS": lambda db, user, entities, message, hotel_id, history: _manager_available_rooms(db, user, entities, message, hotel_id),
        "LIST_HOTEL_DOCUMENTS": lambda db, user, entities, message, hotel_id, history: _manager_documents(db, user, entities, message, hotel_id),
        "SHOW_REVIEWS": lambda db, user, entities, message, hotel_id, history: _manager_reviews(db, user, entities, message, hotel_id),
        "SUMMARIZE_REVIEWS": lambda db, user, entities, message, hotel_id, history: _manager_reviews(db, user, entities, message, hotel_id, summarize=True),
        "LIST_MY_HOTELS": lambda db, user, entities, message, hotel_id, history: _response("hotels", "These are your assigned hotels.", [_hotel_summary(db, hotel) for hotel in _owned_hotels(db, user)]),
    }
    if intent in manager_handlers:
        return manager_handlers[intent]
    return _dispatch_customer(intent)


def _dispatch_admin(intent: str) -> Callable:
    admin_handlers = {
        "ADMIN_DASHBOARD": lambda db, user, entities, message, hotel_id, history: _admin_dashboard(db, user),
        "PLATFORM_SUMMARY": lambda db, user, entities, message, hotel_id, history: _admin_dashboard(db, user),
        "SEARCH_USERS": lambda db, user, entities, message, hotel_id, history: _admin_users(db, user, entities),
        "SHOW_USERS": lambda db, user, entities, message, hotel_id, history: _admin_users(db, user, entities),
        "LIST_HOTELS": lambda db, user, entities, message, hotel_id, history: _admin_hotels(db, user),
        "SHOW_PLATFORM_REVENUE": lambda db, user, entities, message, hotel_id, history: _admin_revenue(db, user),
        "SHOW_BOOKING_TRENDS": lambda db, user, entities, message, hotel_id, history: _admin_booking_trends(db, user),
        "SHOW_TOP_HOTELS": lambda db, user, entities, message, hotel_id, history: _admin_top_hotels(db, user),
        "SHOW_FAILED_DOCUMENT_INDEXING": lambda db, user, entities, message, hotel_id, history: _admin_failed_indexing(db, user),
        "LIST_COUPONS": lambda db, user, entities, message, hotel_id, history: _list_coupons(db),
        "COUNT_BOOKINGS": lambda db, user, entities, message, hotel_id, history: _booking_count(db, user, owner_scope=True, hotel_id=hotel_id),
        "SHOW_BOOKINGS": lambda db, user, entities, message, hotel_id, history: _show_bookings(db, user, hotel_id),
    }
    if intent in admin_handlers:
        return admin_handlers[intent]
    return _dispatch_manager(intent)


def handle_assistant_message(
    db: Session,
    message: str,
    current_user: User | None = None, #not logged in 
    hotel_id: int | None = None,
    history: list[dict] | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    role = current_user.role if current_user else "anonymous"
    context = context or {}
    conversation_key = state_key(current_user.id if current_user else None, context.get("session_id"))
    compact_message = " ".join(message.lower().replace("?", " ").split())
    if compact_message in {"cancel", "stop", "start over", "never mind", "nevermind"}:
        clear_action_state(conversation_key)
        logger.info("assistant action_cancelled user_id=%s", current_user.id if current_user else None)
        return {
            **_response("action_cancelled", "Okay, I cancelled the current action."),
            "intent": None,
            "status": "cancelled",
        }

    active_state = get_action_state(conversation_key)
    if not active_state and current_user and context.get("session_id"):
        anonymous_key = state_key(None, context.get("session_id"))
        anonymous_state = get_action_state(anonymous_key)
        if anonymous_state:
            save_action_state(conversation_key, anonymous_state["intent"], anonymous_state.get("entities", {}), anonymous_state.get("missing_fields", []))
            clear_action_state(anonymous_key)
            active_state = get_action_state(conversation_key)
    if compact_message in {"confirm", "confirm booking", "yes book it", "proceed", "complete booking", "confirm review"} and active_state and active_state.get("entities", {}).get("pending_token"):
        return confirm_assistant_action(db, active_state["entities"]["pending_token"], current_user)

    if active_state and active_state.get("intent") in ACTION_HANDLERS:
        detection = {
            "intent": active_state["intent"],
            "source": "structured",
            "entities": extract_entities(message),
            "confidence": 1.0,
        }
    else:
        detection = detect_intent(message, history, role=role)
    intent = detection["intent"]
    source = detection.get("source", "unknown") #strucutred 
    confidence = float(detection.get("confidence", 0.0) or 0.0)
    entities = detection.get("entities", {})
    if active_state and active_state.get("intent") == "BOOK_ROOM":
        next_missing = (active_state.get("missing_fields") or [None])[0]
        bare_reply = message.strip().lower()
        if next_missing == "guest_count" and not entities.get("guest_count"):
            number_words = {
                "one": 1, "two": 2, "three": 3, "four": 4,
                "five": 5, "six": 6, "seven": 7, "eight": 8,
            }
            if bare_reply.isdigit():
                entities["guest_count"] = int(bare_reply)
            elif bare_reply in number_words:
                entities["guest_count"] = number_words[bare_reply]
    if (
        active_state
        and active_state.get("intent") == "BOOK_ROOM"
        and active_state.get("missing_fields", [None])[0] == "check_out"
        and entities.get("check_in")
        and not entities.get("check_out")
    ):
        entities["check_out"] = entities.pop("check_in")
    if context.get("hotel_id") or hotel_id:
        entities.setdefault("hotel_id", context.get("hotel_id") or hotel_id)
    if context.get("hotel_name"):
        entities.setdefault("hotel_name", context["hotel_name"])
    if context.get("room_id"):
        entities.setdefault("room_id", context["room_id"])

    if active_state and active_state.get("intent") in ACTION_HANDLERS and source != "conversational":
        intent = active_state["intent"]
        source = "structured"
        confidence = 1.0

    if intent in ACTION_HANDLERS:
        logger.info(
            "assistant action_route intent=%s user_id=%s hotel_id=%s room_id=%s missing_fields=%s",
            intent,
            current_user.id if current_user else None,
            entities.get("hotel_id"),
            entities.get("room_id"),
            active_state.get("missing_fields", []) if active_state else [],
        )
        return ACTION_HANDLERS[intent](db, current_user, entities, conversation_key, message)

    if intent == "LIST_HOTELS" and (not current_user or current_user.role != "admin"):
        intent = "SEARCH_HOTELS"  ###

    if current_user and current_user.role in {"hotel_owner", "admin"} and intent == "COUNT_BOOKINGS":
        intent = "OWNER_BOOKING_COUNT"

    if current_user and current_user.role in {"hotel_owner", "admin"}:
        scoped_hotel, _ = _resolve_hotel(db, current_user, None, entities, message, require_manager_scope=True)
        if scoped_hotel and (intent == "SELECT_HOTEL" or source == "unknown" or intent == "UNKNOWN"):
            logger.info(
                "assistant route message=%r intent=%s source=%s confidence=%.2f role=%s resolved_hotel_id=%s handler=select_hotel",
                message,
                intent,
                source,
                confidence,
                role,
                scoped_hotel.id,
            )
            return _select_hotel(db, current_user, {"hotel_name": scoped_hotel.name}, scoped_hotel.name)

    if source == "conversational":
        logger.info(
            "assistant route message=%r intent=%s source=%s confidence=%.2f role=%s handler=conversational",
            message,
            intent,
            source,
            confidence,
            role,
        )
        return _conversational(intent)

    if source == "unknown" or intent == "UNKNOWN" or confidence < CONFIDENCE_THRESHOLD:
        compact_message = " ".join(message.lower().replace("?", " ").split())
        if compact_message in AMBIGUOUS_FOLLOW_UPS:
            logger.info(
                "assistant route message=%r intent=%s source=%s confidence=%.2f role=%s handler=comparison_clarification",
                message,
                intent,
                source,
                confidence,
                role,
            )
            return _comparison_clarification()

        logger.info(
            "assistant route message=%r intent=%s source=%s confidence=%.2f role=%s handler=clarification",
            message,
            intent,
            source,
            confidence,
            role,
        )
        return _clarification()

    if intent not in _role_intents(current_user):
        return _response("permission_denied", "Your account does not have permission to use that assistant action.")

    lowered_message = message.lower()
    asks_policy_with_hotel_search = (
        intent in {"SEARCH_HOTELS", "RECOMMEND_HOTELS"}
        and any(word in lowered_message for word in ("policy", "cancellation", "refund", "check-in", "checkin", "pet", "document"))
        and any(key in entities for key in ("city", "star_rating", "max_price"))
    )
    if asks_policy_with_hotel_search:
        logger.info(
            "assistant route message=%r intent=%s source=%s confidence=%.2f role=%s handler=search_with_policy",
            message,
            intent,
            source,
            confidence,
            role,
        )
        return _search_with_policy(db, message, entities, history)

    if current_user and current_user.role == "admin":
        handler = _dispatch_admin(intent)
    elif current_user and current_user.role == "hotel_owner":
        handler = _dispatch_manager(intent)
    else:
        handler = _dispatch_customer(intent)

    logger.info(
        "assistant route message=%r intent=%s source=%s confidence=%.2f role=%s handler=%s",
        message,
        intent,
        source,
        confidence,
        role,
        getattr(handler, "__name__", "lambda"),
    )
    return handler(db, current_user, entities, _contextual_message(message, history), hotel_id, history)


def confirm_assistant_action(db: Session, token: str, current_user: User | None) -> dict[str, Any]:
    if not current_user:
        return _requires_login()
    pending = consume_confirmation(token, current_user.id)
    if not pending:
        return _response("action_error", "This confirmation is invalid or expired. No action was taken.")

    if pending["action"] == "CANCEL_BOOKING":
        try:
            result = cancel_booking(int(pending["parameters"]["booking_id"]), db=db, current_user=current_user)
        except HTTPException as exc:
            return _response("action_error", str(exc.detail))
        return _response("action_success", result.get("message", "Booking cancelled successfully."))

    if pending["action"] in {"BOOK_ROOM", "CREATE_BOOKING"}:
        try:
            booking_data = BookingCreate.model_validate(pending["parameters"])
            booking = create_booking_record(db, current_user, booking_data)
        except (HTTPException, ValueError) as exc:
            detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
            logger.info("assistant action_failed intent=BOOK_ROOM user_id=%s detail=%s", current_user.id, detail)
            return {
                **_response("action_error", str(detail)),
                "intent": "BOOK_ROOM",
                "status": "error",
            }
        clear_action_state(pending.get("conversation_key") or state_key(current_user.id, None))
        summary = _booking_summary(booking)
        logger.info("assistant action_completed intent=BOOK_ROOM user_id=%s booking_id=%s", current_user.id, booking.id)
        return {
            **_response("action_success", f"Booking #{booking.id} was created successfully.", summary),
            "intent": "BOOK_ROOM",
            "status": "completed",
            "booking_summary": summary,
        }

    if pending["action"] == "ADD_REVIEW":
        try:
            review_data = ReviewCreate.model_validate(pending["parameters"])
            review = create_review(review_data, db=db, current_user=current_user)
        except (HTTPException, ValueError) as exc:
            detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
            return {**_response("action_error", str(detail)), "intent": "ADD_REVIEW", "status": "error"}
        clear_action_state(state_key(current_user.id, None))
        data = {"id": review.id, "booking_id": review.booking_id, "hotel_id": review.hotel_id, "rating": review.rating, "comment": review.comment}
        logger.info("assistant action_completed intent=ADD_REVIEW user_id=%s review_id=%s", current_user.id, review.id)
        return {**_response("action_success", f"Review #{review.id} was submitted successfully.", data), "intent": "ADD_REVIEW", "status": "completed"}

    return _response("action_error", "This action is not supported yet. No action was taken.")

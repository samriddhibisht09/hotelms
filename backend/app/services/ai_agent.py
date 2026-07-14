from decimal import Decimal
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.api.routes.bookings import cancel_booking, complete_finished_bookings
from backend.app.models import Booking, Hotel, Review, Room, User
from backend.app.rag.rag_service import get_rag_answer
from backend.app.services.intent_detector import detect_intent


def _money(value: Decimal | int | float | None) -> str:
    if value is None:
        return "0"
    return f"{Decimal(value):,.0f}"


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
        "min_price": float(min_price) if min_price is not None else None,
    }


def _booking_summary(booking: Booking) -> dict[str, Any]:
    return {
        "id": booking.id,
        "hotel_name": booking.hotel.name,
        "room_type": booking.room.room_type,
        "check_in_date": booking.check_in_date.isoformat(),
        "check_out_date": booking.check_out_date.isoformat(),
        "number_of_guests": booking.number_of_guests,
        "number_of_rooms": booking.number_of_rooms,
        "total_price": float(booking.total_price),
        "status": booking.booking_status,
    }


def _room_summary(room: Room) -> dict[str, Any]:
    return {
        "id": room.id,
        "hotel_id": room.hotel_id,
        "room_type": room.room_type,
        "bed_type": room.bed_type,
        "capacity": room.capacity,
        "price_per_night": float(room.price_per_night),
        "available_rooms": room.available_rooms,
    }


def _resolve_hotel(db: Session, hotel_id: int | None, entities: dict[str, Any], message: str) -> Hotel | None:
    if hotel_id:
        return db.query(Hotel).filter(Hotel.id == hotel_id, Hotel.is_active.is_(True)).first()

    search_text = " ".join(
        str(value)
        for value in [entities.get("hotel_name"), message]
        if value
    ).lower()
    if not search_text:
        return None

    hotels = db.query(Hotel).filter(Hotel.is_active.is_(True)).all()
    matches = [hotel for hotel in hotels if hotel.name.lower() in search_text]
    if not matches:
        return None

    matches.sort(key=lambda hotel: len(hotel.name), reverse=True)
    return matches[0]


def _user_hotels_query(db: Session, user: User | None):
    query = db.query(Hotel)
    if not user:
        return query.filter(Hotel.is_active.is_(True))
    if user.role == "hotel_owner":
        return query.filter(Hotel.owner_id == user.id, Hotel.is_active.is_(True))
    if user.role == "admin":
        return query.filter(Hotel.admin_id == user.id, Hotel.is_active.is_(True))
    return query.filter(Hotel.is_active.is_(True))


def _response(response_type: str, message: str, data: Any = None, suggestions: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": response_type,
        "message": message,
        "data": data,
        "suggestions": suggestions or [],
    }


def _requires_login() -> dict[str, Any]:
    return _response(
        "auth_required",
        "Please log in first so I can access account-specific information.",
        suggestions=["Show hotels in Goa", "What is the cancellation policy?"],
    )


def _search_hotels(db: Session, entities: dict[str, Any]) -> dict[str, Any]:
    query = db.query(Hotel).filter(Hotel.is_active.is_(True))

    city = entities.get("city")
    if city:
        query = query.filter(Hotel.city.ilike(f"%{city}%"))

    hotels = query.order_by(Hotel.star_rating.desc().nullslast(), Hotel.name.asc()).all()
    max_price = entities.get("max_price")
    results = []

    for hotel in hotels:
        summary = _hotel_summary(db, hotel)
        if max_price and (summary["min_price"] is None or summary["min_price"] > float(max_price)):
            continue
        results.append(summary)

    if not results:
        return _response(
            "hotel_search",
            "I could not find matching hotels for that search.",
            [],
            ["Show hotels in Goa", "Find hotels under 6000"],
        )

    city_label = f" in {city}" if city else ""
    price_label = f" under Rs. {_money(max_price)}" if max_price else ""
    return _response(
        "hotel_search",
        f"I found {len(results)} hotel(s){city_label}{price_label}.",
        results[:8],
        ["Show rooms", "What amenities are available?"],
    )


def _show_bookings(db: Session, user: User | None) -> dict[str, Any]:
    if not user:
        return _requires_login()

    complete_finished_bookings(db)
    if user.role == "customer":
        bookings = db.query(Booking).filter(Booking.user_id == user.id).order_by(Booking.created_at.desc()).all()
    elif user.role == "hotel_owner":
        bookings = (
            db.query(Booking)
            .join(Hotel, Booking.hotel_id == Hotel.id)
            .filter(Hotel.owner_id == user.id)
            .order_by(Booking.created_at.desc())
            .all()
        )
    elif user.role == "admin":
        bookings = (
            db.query(Booking)
            .join(Hotel, Booking.hotel_id == Hotel.id)
            .filter(Hotel.admin_id == user.id)
            .order_by(Booking.created_at.desc())
            .all()
        )
    else:
        bookings = []

    data = [_booking_summary(booking) for booking in bookings[:10]]
    return _response(
        "booking_list",
        f"I found {len(bookings)} booking(s) for your account.",
        data,
        ["Cancel booking 12", "Show rooms"],
    )


def _show_rooms(db: Session, user: User | None, hotel: Hotel | None) -> dict[str, Any]:
    if not hotel:
        if user and user.role in {"hotel_owner", "admin"}:
            hotels = _user_hotels_query(db, user).order_by(Hotel.name.asc()).limit(5).all()
            if len(hotels) == 1:
                hotel = hotels[0]
            else:
                names = ", ".join(hotel.name for hotel in hotels) or "a hotel"
                return _response("follow_up", f"Which hotel should I show rooms for? You can ask about {names}.")
        else:
            return _response("follow_up", "Which hotel should I show rooms for?")

    rooms = (
        db.query(Room)
        .filter(Room.hotel_id == hotel.id, Room.is_active.is_(True))
        .order_by(Room.price_per_night.asc())
        .all()
    )
    data = [_room_summary(room) for room in rooms]
    return _response(
        "room_list",
        f"{hotel.name} has {len(rooms)} active room type(s).",
        data,
        ["Book a room", "What amenities are available?"],
    )


def _show_users(db: Session, user: User | None) -> dict[str, Any]:
    if not user:
        return _requires_login()
    if user.role != "admin":
        return _response("permission_denied", "Only admin accounts can view users.")

    admin_hotel_ids = [hotel.id for hotel in db.query(Hotel).filter(Hotel.admin_id == user.id).all()]
    if admin_hotel_ids:
        user_ids = {
            booking.user_id
            for booking in db.query(Booking).filter(Booking.hotel_id.in_(admin_hotel_ids)).all()
        }
        user_ids.add(user.id)
        users = db.query(User).filter(User.id.in_(user_ids)).all()
    else:
        users = [user]

    data = [
        {
            "id": item.id,
            "full_name": item.full_name,
            "email": item.email,
            "role": item.role,
            "is_active": item.is_active,
        }
        for item in users
    ]
    return _response("user_list", f"I found {len(users)} user(s) connected to your admin scope.", data)


def _show_reviews(db: Session, hotel: Hotel | None) -> dict[str, Any]:
    if not hotel:
        return _response("follow_up", "Which hotel should I show reviews for?")

    reviews = db.query(Review).filter(Review.hotel_id == hotel.id).order_by(Review.created_at.desc()).limit(8).all()
    data = [
        {
            "id": review.id,
            "rating": review.rating,
            "comment": review.comment,
            "created_at": review.created_at.isoformat(),
        }
        for review in reviews
    ]
    return _response("review_list", f"{hotel.name} has {len(reviews)} recent review(s).", data)


def _cancel_booking(db: Session, user: User | None, entities: dict[str, Any]) -> dict[str, Any]:
    if not user:
        return _requires_login()

    booking_id = entities.get("booking_id")
    if not booking_id:
        return _response("follow_up", "Which booking id should I cancel?")

    try:
        result = cancel_booking(int(booking_id), db=db, current_user=user)
    except HTTPException as exc:
        return _response("error", str(exc.detail))

    return _response("booking_cancelled", result.get("message", "Booking cancelled successfully."))


def _owner_admin_action(intent: str, user: User | None) -> dict[str, Any]:
    if intent == "BOOK_ROOM":
        return _response(
            "follow_up",
            "I can help you find rooms, but booking still needs the hotel page so dates, guests, and room count are confirmed correctly.",
            suggestions=["Show hotels in Goa", "Show rooms"],
        )

    if not user:
        return _requires_login()
    if user.role not in {"hotel_owner", "admin"}:
        return _response("permission_denied", "Only owner or admin accounts can do that.")

    action_messages = {
        "CREATE_HOTEL": "I can help with hotel management, but creating a hotel needs the dashboard form so required fields are not missed.",
        "UPDATE_HOTEL": "I can help find the hotel details, but updating hotel records should use the dashboard form for now.",
        "DELETE_HOTEL": "For safety, hotel deletion should be done from the dashboard where ownership is clearly checked.",
        "UPLOAD_DOCUMENT": "Use Manage Documents to upload the file. After upload, it will be indexed for RAG automatically.",
        "DELETE_DOCUMENT": "Use Manage Documents to delete the exact document so the wrong policy file is not removed.",
        "LIST_DOCUMENTS": "Open Manage Documents and select a hotel to view its uploaded documents.",
        "GENERATE_REPORT": "Report generation is not available yet, but I can show bookings, rooms, users, and reviews.",
    }
    return _response("follow_up", action_messages.get(intent, "Please use the dashboard for that action."))


def handle_assistant_message(
    db: Session,
    message: str,
    current_user: User | None = None,
    hotel_id: int | None = None,
    history: list[dict] | None = None,
) -> dict[str, Any]:
    detection = detect_intent(message, history)
    intent = detection["intent"]
    entities = detection.get("entities", {})
    hotel = _resolve_hotel(db, hotel_id, entities, message)

    if intent == "ASK_POLICY":
        answer = get_rag_answer(message, hotel_id=hotel.id if hotel else hotel_id, history=history)
        return _response("rag_answer", answer, suggestions=["Show rooms", "Are pets allowed?"])

    if intent in {"SEARCH_HOTELS", "RECOMMEND_HOTELS"}:
        return _search_hotels(db, entities)

    if intent == "SHOW_BOOKINGS":
        return _show_bookings(db, current_user)

    if intent == "SHOW_ROOMS":
        return _show_rooms(db, current_user, hotel)

    if intent == "CANCEL_BOOKING":
        return _cancel_booking(db, current_user, entities)

    if intent == "SHOW_USERS":
        return _show_users(db, current_user)

    if intent == "SHOW_REVIEWS":
        return _show_reviews(db, hotel)

    if intent in {
        "BOOK_ROOM",
        "CREATE_HOTEL",
        "UPDATE_HOTEL",
        "DELETE_HOTEL",
        "UPLOAD_DOCUMENT",
        "LIST_DOCUMENTS",
        "DELETE_DOCUMENT",
        "GENERATE_REPORT",
    }:
        return _owner_admin_action(intent, current_user)

    return _response(
        "unknown",
        "I can help with hotel policies, hotel search, rooms, bookings, reviews, and account-specific admin or owner questions.",
        suggestions=["Show hotels in Goa", "Show my bookings", "What is the cancellation policy?"],
    )

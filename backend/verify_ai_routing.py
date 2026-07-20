import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from backend.app.db.session import SessionLocal
from backend.app.models import Hotel, User
from backend.app.services.ai_agent import handle_assistant_message
from backend.app.services.intent_detector import detect_intent


CUSTOMER_CASES = [
    ("Give me 5-star hotels", "hotel results"),
    ("How many bookings have I made?", "customer booking count"),
    ("What is the cancellation policy?", "document RAG"),
]

UNKNOWN_CASES = [
    ("i", "clarification"),
    ("asdf random text", "clarification"),
    ("List documents", "customer clarification or policy fallback, not permission denied"),
    ("ok", "conversational response"),
    ("which is better", "safe fallback clarification"),
]

ADMIN_CASES = [
    ("Give me today's platform summary", "platform metrics"),
    ("List all hotels", "admin hotel list"),
    ("Find Nandita Suri", "user search"),
    ("Show booking trends", "chart data"),
    ("Which documents failed indexing?", "failed document list"),
]


def _sample_user(db, role: str):
    return db.query(User).filter(User.role == role, User.is_active.is_(True)).first()


def _first_owned_hotel(db, owner: User | None):
    if not owner:
        return None
    return db.query(Hotel).filter(Hotel.owner_id == owner.id, Hotel.is_active.is_(True)).order_by(Hotel.name).first()


def _run(db, message: str, expected: str, user: User | None = None, hotel_id: int | None = None):
    role = user.role if user else "anonymous"
    detection = detect_intent(message, role=role)
    response = handle_assistant_message(db, message, current_user=user, hotel_id=hotel_id)
    selected_id = None
    if isinstance(response.get("data"), dict):
        selected_id = response["data"].get("selected_hotel_id")

    print(f"\nMessage: {message}")
    print(f"Role: {role}")
    print(f"Expected: {expected}")
    print(f"Detected: {detection.get('intent')} / {detection.get('source')} / {detection.get('confidence')}")
    print(f"Response: {response.get('type')} - {response.get('message')}")
    if selected_id:
        print(f"Selected hotel id: {selected_id}")
    return response


def main() -> None:
    with SessionLocal() as db:
        customer = _sample_user(db, "customer")
        owner = _sample_user(db, "hotel_owner")
        admin = _sample_user(db, "admin")
        owner_hotel = _first_owned_hotel(db, owner)

        for message, expected in CUSTOMER_CASES:
            _run(db, message, expected, customer)

        for message, expected in UNKNOWN_CASES:
            _run(db, message, expected, customer)

        if owner and owner_hotel:
            selected = _run(db, owner_hotel.name, "select owned hotel, not permission denied", owner)
            selected_id = selected.get("data", {}).get("selected_hotel_id")
            owner_cases = [
                ("List my hotels", "only owner's hotels", None),
                ("How many bookings does it have?", "booking count for selected hotel", selected_id),
                ("Show today's check-ins", "selected hotel check-ins", selected_id),
                ("Show available rooms", "selected hotel room list", selected_id),
                ("What is my revenue this month?", "selected hotel revenue", selected_id),
                ("Summarize recent reviews", "retrieved reviews then summary", selected_id),
                ("List documents", "selected hotel documents", selected_id),
                ("What is the cancellation policy?", "hotel-scoped RAG", selected_id),
            ]
            for message, expected, hotel_id in owner_cases:
                _run(db, message, expected, owner, hotel_id=hotel_id)

        if admin:
            for message, expected in ADMIN_CASES:
                _run(db, message, expected, admin)

            admin_hotel = db.query(Hotel).filter(Hotel.is_active.is_(True)).order_by(Hotel.name).first()
            if admin_hotel:
                selected = _run(db, f"Select {admin_hotel.name}", "admin selected hotel context", admin)
                selected_id = selected.get("data", {}).get("selected_hotel_id")
                _run(db, "Show its revenue", "selected hotel revenue", admin, hotel_id=selected_id)
                _run(db, "Show its documents", "selected hotel documents", admin, hotel_id=selected_id)


if __name__ == "__main__":
    main()

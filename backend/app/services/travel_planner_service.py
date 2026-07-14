import json
import re
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from backend.app.models import Amenity, Hotel, HotelAmenity, Room
from backend.app.schemas import TravelPlannerRequest, TravelPlannerResponse
from backend.app.services.groq_service import ask_groq


MAX_HOTEL_OPTIONS = 3


def _money(value: Decimal | float | int) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _trip_nights(check_in: date, check_out: date) -> int:
    nights = (check_out - check_in).days
    if nights <= 0:
        raise ValueError("Check-out date must be after check-in date")
    return nights


def _hotel_amenities(db: Session, hotel_id: int) -> list[str]:
    rows = (
        db.query(Amenity.name)
        .join(HotelAmenity, HotelAmenity.amenity_id == Amenity.id)
        .filter(HotelAmenity.hotel_id == hotel_id)
        .order_by(Amenity.name)
        .all()
    )
    return [row[0] for row in rows]


def _style_score(hotel: Hotel, travel_style: str) -> int:
    style = travel_style.lower()
    hotel_type = (hotel.hotel_type or "").lower()
    rating = hotel.star_rating or 0

    score = 0
    if style in hotel_type:
        score += 4
    if style == "luxury" and rating >= 5:
        score += 4
    if style == "business" and ("business" in hotel_type or "suite" in hotel.name.lower()):
        score += 3
    if style == "family" and rating >= 3:
        score += 2
    if style == "budget" and rating <= 3:
        score += 3
    if style == "romantic" and ("resort" in hotel_type or "heritage" in hotel_type):
        score += 2
    if style == "adventure" and ("resort" in hotel_type or "beach" in hotel.name.lower()):
        score += 2
    return score


def _find_hotel_options(db: Session, payload: TravelPlannerRequest, nights: int) -> list[dict[str, Any]]:
    travellers = payload.adults + payload.children
    destination = payload.destination.strip().lower()

    rows = (
        db.query(Hotel, Room)
        .join(Room, Room.hotel_id == Hotel.id)
        .filter(
            Hotel.is_active.is_(True),
            Room.is_active.is_(True),
            Room.available_rooms > 0,
            Room.capacity >= travellers,
            Hotel.city.ilike(destination),
        )
        .all()
    )

    options = []
    for hotel, room in rows:
        stay_cost = _money(room.price_per_night * nights)
        if stay_cost > payload.budget:
            continue

        amenities = _hotel_amenities(db, hotel.id)
        options.append(
            {
                "hotel_id": hotel.id,
                "name": hotel.name,
                "city": hotel.city,
                "star_rating": hotel.star_rating,
                "hotel_type": hotel.hotel_type,
                "description": hotel.description,
                "room_type": room.room_type,
                "room_capacity": room.capacity,
                "room_price_per_night": float(room.price_per_night),
                "estimated_stay_cost": float(stay_cost),
                "amenities": amenities,
                "score": _style_score(hotel, payload.travel_style),
            }
        )

    options.sort(
        key=lambda option: (
            -option["score"],
            option["estimated_stay_cost"],
            -(option["star_rating"] or 0),
        )
    )

    unique_hotels = []
    seen_hotel_ids = set()
    for option in options:
        if option["hotel_id"] in seen_hotel_ids:
            continue
        seen_hotel_ids.add(option["hotel_id"])
        unique_hotels.append(option)
        if len(unique_hotels) == MAX_HOTEL_OPTIONS:
            break

    return unique_hotels


def _extract_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))


def _fallback_plan(payload: TravelPlannerRequest, hotel_options: list[dict[str, Any]], nights: int) -> TravelPlannerResponse:
    hotel = hotel_options[0]
    daily_budget = max(
        _money((payload.budget - _money(hotel["estimated_stay_cost"])) / max(nights, 1)),
        Decimal("0.00"),
    )
    days = [
        {
            "day": day,
            "morning": f"Start with a relaxed local breakfast in {payload.destination} and visit a nearby landmark.",
            "afternoon": "Choose one practical local activity and keep travel time low.",
            "evening": "Return near the hotel area for dinner and rest.",
            "estimated_daily_cost": daily_budget,
        }
        for day in range(1, nights + 1)
    ]

    return TravelPlannerResponse(
        recommended_hotel={
            "hotel_id": hotel["hotel_id"],
            "name": hotel["name"],
            "room_type": hotel["room_type"],
            "estimated_stay_cost": _money(hotel["estimated_stay_cost"]),
            "reason": "This is the best matching StayNest hotel option within your budget and traveller capacity.",
        },
        days=days,
        estimated_total_cost=_money(hotel["estimated_stay_cost"]) + (daily_budget * nights),
        local_transportation=["Use app cabs for longer distances.", "Prefer short walking routes near the hotel."],
        travel_tips=["Keep hotel check-in and check-out times in mind.", "Reserve popular restaurants early."],
        packing_suggestions=["Carry comfortable shoes.", "Keep ID proof and booking details handy."],
        weather_reminder="Check the weather forecast before leaving, because live weather is not connected here.",
    )


def _build_prompt(payload: TravelPlannerRequest, hotel_options: list[dict[str, Any]], nights: int) -> str:
    trip_details = {
        "destination": payload.destination,
        "check_in": payload.check_in.isoformat(),
        "check_out": payload.check_out.isoformat(),
        "nights": nights,
        "budget": float(payload.budget),
        "adults": payload.adults,
        "children": payload.children,
        "travel_style": payload.travel_style,
    }

    return f"""You are StayNest's AI Travel Planner.

Create a practical day-by-day itinerary using the traveller details below.

Only recommend a hotel from the supplied StayNest hotel list.
Never invent a hotel.
Keep the plan within the user's stated budget where possible.
Clearly separate accommodation cost from activity and food estimates.
Do not claim live weather information. Give only a weather reminder unless a real weather API is connected.

Traveller details:
{json.dumps(trip_details, indent=2)}

Available StayNest hotels:
{json.dumps(hotel_options, indent=2)}

Return valid JSON only in exactly this shape:
{{
  "recommended_hotel": {{
    "hotel_id": 0,
    "name": "",
    "room_type": "",
    "estimated_stay_cost": 0,
    "reason": ""
  }},
  "days": [
    {{
      "day": 1,
      "morning": "",
      "afternoon": "",
      "evening": "",
      "estimated_daily_cost": 0
    }}
  ],
  "estimated_total_cost": 0,
  "local_transportation": [],
  "travel_tips": [],
  "packing_suggestions": [],
  "weather_reminder": ""
}}"""


def generate_travel_plan(db: Session, payload: TravelPlannerRequest) -> TravelPlannerResponse:
    nights = _trip_nights(payload.check_in, payload.check_out)
    hotel_options = _find_hotel_options(db, payload, nights)

    if not hotel_options:
        raise ValueError("No matching StayNest hotels were found for this destination and budget.")

    prompt = _build_prompt(payload, hotel_options, nights)

    try:
        raw_answer = ask_groq(prompt)
        parsed = _extract_json(raw_answer)
        return TravelPlannerResponse.model_validate(parsed)
    except (json.JSONDecodeError, ValidationError, RuntimeError):
        return _fallback_plan(payload, hotel_options, nights)

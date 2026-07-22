from datetime import date, datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.models import Booking, Coupon, Hotel, Room, User
from backend.app.schemas import BookingCreate


def overlapping_room_count(db: Session, room_id: int, check_in: date, check_out: date) -> int:
    bookings = db.query(Booking).filter(
        Booking.room_id == room_id,
        Booking.booking_status == "confirmed",
        Booking.check_in_date < check_out,
        Booking.check_out_date > check_in,
    ).all()
    return sum(item.number_of_rooms for item in bookings)


def available_room_count(db: Session, room: Room, check_in: date, check_out: date) -> int:
    return max(room.total_rooms - overlapping_room_count(db, room.id, check_in, check_out), 0)


def validate_booking(db: Session, user: User, data: BookingCreate) -> tuple[Hotel, Room, int, Decimal]:
    if user.role != "customer":
        raise HTTPException(status_code=403, detail="Only customer accounts can book rooms")
    if data.number_of_rooms <= 0 or data.number_of_guests <= 0:
        raise HTTPException(status_code=400, detail="Room and guest counts must be positive")
    if data.check_in_date < date.today():
        raise HTTPException(status_code=400, detail="Check-in date cannot be in the past")
    nights = (data.check_out_date - data.check_in_date).days
    if nights <= 0:
        raise HTTPException(status_code=400, detail="Check-out must be after check-in")

    hotel = db.query(Hotel).filter(Hotel.id == data.hotel_id, Hotel.is_active.is_(True)).first()
    if not hotel:
        raise HTTPException(status_code=404, detail="Hotel not found")
    room = db.query(Room).filter(Room.id == data.room_id, Room.is_active.is_(True)).first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    if room.hotel_id != hotel.id:
        raise HTTPException(status_code=400, detail="Room does not belong to hotel")
    if data.number_of_guests > room.capacity * data.number_of_rooms:
        raise HTTPException(status_code=400, detail="Room capacity exceeded")
    if data.number_of_rooms > available_room_count(db, room, data.check_in_date, data.check_out_date):
        raise HTTPException(status_code=409, detail="The requested room is no longer available for those dates")

    total = Decimal(room.price_per_night * data.number_of_rooms * nights)
    if data.coupon_code:
        coupon = db.query(Coupon).filter(Coupon.code == data.coupon_code.strip().upper()).first()
        now = datetime.utcnow()
        if not coupon or not coupon.is_active or not (coupon.valid_from <= now <= coupon.valid_to):
            raise HTTPException(status_code=400, detail="Coupon is invalid or expired")
        if total < coupon.min_booking_amount:
            raise HTTPException(status_code=400, detail="Booking amount does not meet the coupon minimum")
        if coupon.discount_type.lower() in {"percentage", "percent"}:
            discount = total * coupon.discount_value / Decimal("100")
        else:
            discount = Decimal(coupon.discount_value)
        if coupon.max_discount is not None:
            discount = min(discount, Decimal(coupon.max_discount))
        total = max(total - discount, Decimal("0"))
    return hotel, room, nights, Decimal(total)


def create_booking_record(db: Session, user: User, data: BookingCreate) -> Booking:
    _hotel, _room, _nights, total = validate_booking(db, user, data)
    booking = Booking(
        user_id=user.id,
        hotel_id=data.hotel_id,
        room_id=data.room_id,
        check_in_date=data.check_in_date,
        check_out_date=data.check_out_date,
        number_of_rooms=data.number_of_rooms,
        number_of_guests=data.number_of_guests,
        total_price=total,
        booking_status="confirmed",
    )
    db.add(booking)
    db.commit()
    db.refresh(booking)
    return booking

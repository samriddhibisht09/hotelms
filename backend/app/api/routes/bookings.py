from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.core.security import get_current_active_user
from backend.app.db.session import get_db
from backend.app.models import Booking, Hotel, Room, User
from backend.app.schemas import BookingCreate, BookingDetailOut, BookingOut

router = APIRouter()


def booking_detail(booking: Booking) -> BookingDetailOut:
    return BookingDetailOut(
        id=booking.id,
        user_id=booking.user_id,
        hotel_id=booking.hotel_id,
        room_id=booking.room_id,
        check_in_date=booking.check_in_date,
        check_out_date=booking.check_out_date,
        number_of_rooms=booking.number_of_rooms,
        number_of_guests=booking.number_of_guests,
        total_price=booking.total_price,
        booking_status=booking.booking_status,
        created_at=booking.created_at,
        hotel_name=booking.hotel.name,
        room_type=booking.room.room_type,
        bed_type=booking.room.bed_type,
        has_review=booking.review is not None,
    )


def complete_finished_bookings(db: Session) -> None:
    finished_bookings = db.query(Booking).filter(
        Booking.booking_status == "confirmed",
        Booking.check_out_date <= date.today(),
    ).all()

    if not finished_bookings:
        return

    for booking in finished_bookings:
        booking.booking_status = "completed"

    db.commit()


@router.post("/bookings", response_model=BookingOut)
def create_booking(
    booking_data: BookingCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    if current_user.role != "customer":
        raise HTTPException(status_code=403, detail="Only customer accounts can book rooms")

    room = db.query(Room).filter(Room.id == booking_data.room_id).first()
    if not room or not room.is_active:
        raise HTTPException(status_code=404, detail="Room not found")

    hotel = db.query(Hotel).filter(Hotel.id == booking_data.hotel_id).first()
    if not hotel or not hotel.is_active:
        raise HTTPException(status_code=404, detail="Hotel not found")

    if room.hotel_id != booking_data.hotel_id:
        raise HTTPException(status_code=400, detail="Room does not belong to hotel")
    if booking_data.number_of_rooms > room.available_rooms:
        raise HTTPException(status_code=400, detail="Not enough rooms available")
    if booking_data.number_of_guests > room.capacity * booking_data.number_of_rooms:
        raise HTTPException(status_code=400, detail="Room capacity exceeded")

    nights = (booking_data.check_out_date - booking_data.check_in_date).days
    if nights <= 0:
        raise HTTPException(status_code=400, detail="Invalid date range")
    if booking_data.check_in_date < date.today():
        raise HTTPException(status_code=400, detail="Check-in date cannot be in the past")

    total_price = room.price_per_night * booking_data.number_of_rooms * nights

    booking = Booking(
        user_id=current_user.id,
        hotel_id=booking_data.hotel_id,
        room_id=booking_data.room_id,
        check_in_date=booking_data.check_in_date,
        check_out_date=booking_data.check_out_date,
        number_of_rooms=booking_data.number_of_rooms,
        number_of_guests=booking_data.number_of_guests,
        total_price=total_price,
    )

    room.available_rooms -= booking_data.number_of_rooms
    db.add(booking)
    db.commit()
    db.refresh(booking)
    return booking


@router.get("/bookings/my", response_model=list[BookingDetailOut])
def get_my_bookings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    complete_finished_bookings(db)
    bookings = db.query(Booking).filter(Booking.user_id == current_user.id).all()
    return [booking_detail(booking) for booking in bookings]


@router.get("/bookings/owner", response_model=list[BookingDetailOut])
def get_owner_bookings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    complete_finished_bookings(db)
    bookings = (
        db.query(Booking)
        .join(Hotel, Booking.hotel_id == Hotel.id)
        .filter(Hotel.owner_id == current_user.id)
        .all()
    )
    return [booking_detail(booking) for booking in bookings]


@router.put("/bookings/{booking_id}/cancel")
def cancel_booking(
    booking_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    booking = db.query(Booking).filter(Booking.id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    if booking.booking_status != "confirmed":
        return {"message": "Booking already cancelled"}

    room = db.query(Room).filter(Room.id == booking.room_id).first()
    if room:
        room.available_rooms += booking.number_of_rooms

    booking.booking_status = "cancelled"
    db.commit()
    return {"message": "Booking cancelled successfully"}

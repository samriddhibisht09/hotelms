from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.core.security import get_current_active_user
from backend.app.db.session import get_db
from backend.app.models import Booking, Hotel, Room, User
from backend.app.schemas import BookingCreate, BookingDetailOut, BookingOut
from backend.app.services.booking_service import create_booking_record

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
    return create_booking_record(db, current_user, booking_data)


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

    booking.booking_status = "cancelled"
    db.commit()
    return {"message": "Booking cancelled successfully"}

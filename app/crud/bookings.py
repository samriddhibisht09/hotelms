from datetime import date

from sqlalchemy.orm import Session

from app.models import Booking
from app.schemas import BookingDetailOut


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

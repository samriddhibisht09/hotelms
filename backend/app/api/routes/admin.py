from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.api.routes.bookings import booking_detail, complete_finished_bookings
from backend.app.api.deps import ensure_admin
from backend.app.core.security import get_current_active_user
from backend.app.db.session import get_db
from backend.app.models import Booking, Hotel, User
from backend.app.schemas import BookingDetailOut, HotelOut, UserOut

router = APIRouter()


@router.get("/admin/users", response_model=list[UserOut])
def get_admin_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    ensure_admin(current_user)
    admin_hotels = db.query(Hotel).filter(Hotel.admin_id == current_user.id).all()
    admin_hotel_ids = [hotel.id for hotel in admin_hotels]

    if not admin_hotel_ids:
        return [current_user]

    user_ids = {
        booking.user_id
        for booking in db.query(Booking).filter(Booking.hotel_id.in_(admin_hotel_ids)).all()
    }
    user_ids.add(current_user.id)
    return db.query(User).filter(User.id.in_(user_ids)).all()


@router.get("/admin/hotels", response_model=list[HotelOut])
def get_admin_hotels(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    ensure_admin(current_user)
    return db.query(Hotel).filter(Hotel.admin_id == current_user.id).all()


@router.get("/admin/bookings", response_model=list[BookingDetailOut])
def get_admin_bookings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    ensure_admin(current_user)
    complete_finished_bookings(db)
    bookings = (
        db.query(Booking)
        .join(Hotel, Booking.hotel_id == Hotel.id)
        .filter(Hotel.admin_id == current_user.id)
        .all()
    )
    return [booking_detail(booking) for booking in bookings]

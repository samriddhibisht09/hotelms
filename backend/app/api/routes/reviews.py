from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.core.security import get_current_active_user
from backend.app.db.session import get_db
from backend.app.models import Booking, Hotel, Review, User
from backend.app.schemas import ReviewCreate, ReviewOut

router = APIRouter()


@router.post("/reviews", response_model=ReviewOut)
def create_review(
    review_data: ReviewCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    booking = db.query(Booking).filter(Booking.id == review_data.booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    if booking.hotel_id != review_data.hotel_id:
        raise HTTPException(status_code=400, detail="Review hotel does not match booking")
    if booking.booking_status != "completed":
        raise HTTPException(status_code=400, detail="Only completed bookings can be reviewed")

    existing_review = db.query(Review).filter(Review.booking_id == review_data.booking_id).first()
    if existing_review:
        raise HTTPException(status_code=400, detail="Review already exists for this booking")

    review = Review(
        user_id=current_user.id,
        hotel_id=review_data.hotel_id,
        booking_id=review_data.booking_id,
        rating=review_data.rating,
        comment=review_data.comment,
    )
    db.add(review)
    db.commit()
    db.refresh(review)
    return review


@router.get("/reviews/{hotel_id}", response_model=list[ReviewOut])
def get_reviews(hotel_id: int, db: Session = Depends(get_db)):
    hotel = db.query(Hotel).filter(Hotel.id == hotel_id).first()
    if not hotel:
        raise HTTPException(status_code=404, detail="Hotel not found")
    return db.query(Review).filter(Review.hotel_id == hotel_id).all()

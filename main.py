from datetime import date

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from app.auth import create_access_token, get_current_active_user, get_password_hash, verify_password
from app.database import get_db
from app.models import Amenity, Booking, Coupon, Hotel, HotelAmenity, Review, Room, User
from app.schemas import AmenityCreate, AmenityOut, BookingCreate, BookingDetailOut, BookingOut, CouponCreate, CouponOut, HotelAdminUpdate, HotelCreate, HotelOut, HotelUpdate, OwnerRoomCreate, ReviewCreate, ReviewOut, RoomOut, RoomUpdate, UserCreate, UserLogin, UserOut

app = FastAPI(title="Hotel Management System")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def ensure_admin(user: User) -> None:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")


def ensure_owner_or_admin(user: User) -> None:
    if user.role not in ("hotel_owner", "admin"):
        raise HTTPException(status_code=403, detail="Owner access required")

@app.post("/signup", response_model=UserOut)
def signup(user: UserCreate, db: Session = Depends(get_db)):
    existing_user = db.query(User).filter(User.email == user.email).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="Email already registered")

    new_user = User(
        full_name=user.full_name,
        email=str(user.email),
        phone_number=user.phone_number,
        hashed_password=get_password_hash(user.password),
        role=user.role,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


@app.post("/login")
def login(user: UserLogin, db: Session = Depends(get_db)):
    db_user = db.query(User).filter(User.email == str(user.email)).first()
    if not db_user or not verify_password(user.password, db_user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    access_token = create_access_token(data={"sub": db_user.email})
    return {"access_token": access_token, "token_type": "bearer"}


@app.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_active_user)):
    return current_user


@app.get("/admins", response_model=list[UserOut])
def get_admin_accounts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    ensure_owner_or_admin(current_user)
    return db.query(User).filter(User.role == "admin", User.is_active.is_(True)).all()


@app.post("/hotels", response_model=HotelOut)
def create_hotel(
    hotel: HotelCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    ensure_owner_or_admin(current_user)#so it has to be the owner or admin to create a hotel
    new_hotel = Hotel(owner_id=current_user.id, **hotel.dict())
    db.add(new_hotel)
    db.commit()
    db.refresh(new_hotel)
    return new_hotel


@app.get("/hotels", response_model=list[HotelOut])
def get_hotels(db: Session = Depends(get_db)):
    return db.query(Hotel).filter(Hotel.is_active.is_(True)).all()


@app.get("/hotels/{hotel_id}", response_model=HotelOut)
def get_hotel(hotel_id: int, db: Session = Depends(get_db)):
    hotel = db.query(Hotel).filter(Hotel.id == hotel_id).first()
    if not hotel or not hotel.is_active:
        raise HTTPException(status_code=404, detail="Hotel not found")
    return hotel


@app.put("/hotels/{hotel_id}", response_model=HotelOut)
def update_hotel(
    hotel_id: int,
    hotel_update: HotelUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    hotel = db.query(Hotel).filter(Hotel.id == hotel_id).first()
    if not hotel:
        raise HTTPException(status_code=404, detail="Hotel not found")
    if hotel.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")

    for key, value in hotel_update.dict(exclude_unset=True).items():
        setattr(hotel, key, value)

    db.commit()
    db.refresh(hotel)
    return hotel 


@app.delete("/hotels/{hotel_id}")
def delete_hotel(
    hotel_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    hotel = db.query(Hotel).filter(Hotel.id == hotel_id).first()
    if not hotel:
        raise HTTPException(status_code=404, detail="Hotel not found")
    if hotel.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")

    hotel.is_active = False
    db.commit()
    return {"message": "Hotel deleted successfully"}


@app.put("/hotels/{hotel_id}/admin", response_model=HotelOut)
def assign_hotel_admin(
    hotel_id: int,
    payload: HotelAdminUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    hotel = db.query(Hotel).filter(Hotel.id == hotel_id).first()
    if not hotel:
        raise HTTPException(status_code=404, detail="Hotel not found")
    if hotel.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")

    if payload.admin_id is not None:
        admin = db.query(User).filter(
            User.id == payload.admin_id,
            User.role == "admin",
            User.is_active.is_(True),
        ).first()#whatver first user comes is the one
        if not admin:
            raise HTTPException(status_code=404, detail="Admin account not found")

    hotel.admin_id = payload.admin_id
    db.commit()
    db.refresh(hotel)
    return hotel


@app.post("/rooms", response_model=RoomOut)
def create_room(
    room: OwnerRoomCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    ensure_owner_or_admin(current_user)
    hotel = db.query(Hotel).filter(
        Hotel.id == room.hotel_id,
        Hotel.owner_id == current_user.id,
        Hotel.is_active.is_(True),
    ).first()
    if not hotel or not hotel.is_active:
        raise HTTPException(status_code=404, detail="Hotel not found")

    room_data = room.dict()
    room_data.pop("hotel_id")
    new_room = Room(
        hotel_id=hotel.id,
        available_rooms=room.total_rooms,
        **room_data,
    )
    db.add(new_room)
    db.commit()
    db.refresh(new_room)
    return new_room


@app.get("/admin/users", response_model=list[UserOut])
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


@app.get("/admin/hotels", response_model=list[HotelOut])
def get_admin_hotels(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    ensure_admin(current_user)
    return db.query(Hotel).filter(Hotel.admin_id == current_user.id).all()


@app.get("/admin/bookings", response_model=list[BookingDetailOut])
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


@app.get("/hotels/{hotel_id}/rooms", response_model=list[RoomOut])
def get_rooms(hotel_id: int, db: Session = Depends(get_db)):
    hotel = db.query(Hotel).filter(Hotel.id == hotel_id).first()
    if not hotel or not hotel.is_active:
        raise HTTPException(status_code=404, detail="Hotel not found")
    return db.query(Room).filter(Room.hotel_id == hotel_id, Room.is_active.is_(True)).all()


@app.get("/rooms/{room_id}", response_model=RoomOut)
def get_room(
    room_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    room = db.query(Room).filter(Room.id == room_id).first()
    if not room or not room.is_active:
        raise HTTPException(status_code=404, detail="Room not found")

    hotel = db.query(Hotel).filter(Hotel.id == room.hotel_id).first()
    if not hotel or (hotel.owner_id != current_user.id and current_user.role != "admin"):
        raise HTTPException(status_code=403, detail="Not authorized")

    return room


@app.put("/rooms/{room_id}", response_model=RoomOut)
def update_room(
    room_id: int,
    room_update: RoomUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    room = db.query(Room).filter(Room.id == room_id).first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    hotel = db.query(Hotel).filter(Hotel.id == room.hotel_id).first()
    if not hotel or hotel.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")

    for key, value in room_update.dict(exclude_unset=True).items():
        setattr(room, key, value)

    db.commit()
    db.refresh(room)
    return room


@app.delete("/rooms/{room_id}")
def delete_room(
    room_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    room = db.query(Room).filter(Room.id == room_id).first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    hotel = db.query(Hotel).filter(Hotel.id == room.hotel_id).first()
    if not hotel or hotel.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")

    room.is_active = False
    db.commit()
    return {"message": "Room deleted successfully"}


@app.post("/bookings", response_model=BookingOut)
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


@app.get("/bookings/my", response_model=list[BookingDetailOut])
def get_my_bookings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    complete_finished_bookings(db)
    bookings = db.query(Booking).filter(Booking.user_id == current_user.id).all()
    return [booking_detail(booking) for booking in bookings]


@app.get("/bookings/owner", response_model=list[BookingDetailOut])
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


@app.put("/bookings/{booking_id}/cancel")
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


@app.post("/reviews", response_model=ReviewOut)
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


@app.get("/reviews/{hotel_id}", response_model=list[ReviewOut])
def get_reviews(hotel_id: int, db: Session = Depends(get_db)):
    hotel = db.query(Hotel).filter(Hotel.id == hotel_id).first()
    if not hotel:
        raise HTTPException(status_code=404, detail="Hotel not found")
    return db.query(Review).filter(Review.hotel_id == hotel_id).all()


@app.get("/amenities", response_model=list[AmenityOut])
def get_amenities(db: Session = Depends(get_db)):
    return db.query(Amenity).all()


@app.get("/hotels/{hotel_id}/amenities", response_model=list[AmenityOut])
def get_hotel_amenities(hotel_id: int, db: Session = Depends(get_db)):
    hotel = db.query(Hotel).filter(Hotel.id == hotel_id).first()
    if not hotel or not hotel.is_active:
        raise HTTPException(status_code=404, detail="Hotel not found")

    return (
        db.query(Amenity)
        .join(HotelAmenity, HotelAmenity.amenity_id == Amenity.id)
        .filter(HotelAmenity.hotel_id == hotel_id)
        .all()
    )


@app.post("/hotels/{hotel_id}/amenities", response_model=dict)
def add_hotel_amenity(
    hotel_id: int,
    payload: AmenityCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    ensure_owner_or_admin(current_user)
    hotel = db.query(Hotel).filter(Hotel.id == hotel_id).first()
    if not hotel or not hotel.is_active:
        raise HTTPException(status_code=404, detail="Hotel not found")
    if hotel.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")

    amenity = db.query(Amenity).filter(Amenity.name == payload.name).first()
    if not amenity:
        amenity = Amenity(name=payload.name, category=payload.category)
        db.add(amenity)
        db.flush()

    existing_link = db.query(HotelAmenity).filter(
        HotelAmenity.hotel_id == hotel_id,
        HotelAmenity.amenity_id == amenity.id,
    ).first()
    if existing_link:
        raise HTTPException(status_code=400, detail="Amenity already attached to hotel")

    link = HotelAmenity(hotel_id=hotel_id, amenity_id=amenity.id)
    db.add(link)
    db.commit()
    return {"message": "Amenity added to hotel"}


@app.delete("/hotels/{hotel_id}/amenities/{amenity_id}")
def remove_hotel_amenity(
    hotel_id: int,
    amenity_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    ensure_owner_or_admin(current_user)
    hotel = db.query(Hotel).filter(Hotel.id == hotel_id).first()
    if not hotel or not hotel.is_active:
        raise HTTPException(status_code=404, detail="Hotel not found")
    if hotel.owner_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Not authorized")

    link = db.query(HotelAmenity).filter(
        HotelAmenity.hotel_id == hotel_id,
        HotelAmenity.amenity_id == amenity_id,
    ).first()
    if not link:
        raise HTTPException(status_code=404, detail="Amenity is not attached to this hotel")

    db.delete(link)
    db.commit()
    return {"message": "Amenity removed from hotel"}


@app.post("/coupons", response_model=CouponOut)
def create_coupon(coupon: CouponCreate, db: Session = Depends(get_db)):
    existing = db.query(Coupon).filter(Coupon.code == coupon.code).first()
    if existing:
        raise HTTPException(status_code=400, detail="Coupon code already exists")

    new_coupon = Coupon(**coupon.dict())
    db.add(new_coupon)
    db.commit()
    db.refresh(new_coupon)
    return new_coupon


@app.get("/coupons", response_model=list[CouponOut])
def get_coupons(db: Session = Depends(get_db)):
    return db.query(Coupon).filter(Coupon.is_active.is_(True)).all()


app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")

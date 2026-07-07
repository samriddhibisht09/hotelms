from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.core.security import get_current_active_user
from backend.app.db.session import get_db
from backend.app.api.deps import ensure_owner_or_admin
from backend.app.models import Amenity, Hotel, HotelAmenity, User
from backend.app.schemas import AmenityCreate, AmenityOut

router = APIRouter()


@router.get("/amenities", response_model=list[AmenityOut])
def get_amenities(db: Session = Depends(get_db)):
    return db.query(Amenity).all()


@router.get("/hotels/{hotel_id}/amenities", response_model=list[AmenityOut])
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


@router.post("/hotels/{hotel_id}/amenities", response_model=dict)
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


@router.delete("/hotels/{hotel_id}/amenities/{amenity_id}")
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

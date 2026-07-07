from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.core.security import get_current_active_user
from backend.app.db.session import get_db
from backend.app.api.deps import ensure_owner_or_admin
from backend.app.models import Hotel, User
from backend.app.schemas import HotelAdminUpdate, HotelCreate, HotelOut, HotelUpdate

router = APIRouter()


@router.post("/hotels", response_model=HotelOut)
def create_hotel(
    hotel: HotelCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    ensure_owner_or_admin(current_user)
    new_hotel = Hotel(owner_id=current_user.id, **hotel.dict())
    db.add(new_hotel)
    db.commit()
    db.refresh(new_hotel)
    return new_hotel


@router.get("/hotels", response_model=list[HotelOut])
def get_hotels(db: Session = Depends(get_db)):
    return db.query(Hotel).filter(Hotel.is_active.is_(True)).all()


@router.get("/hotels/{hotel_id}", response_model=HotelOut)
def get_hotel(hotel_id: int, db: Session = Depends(get_db)):
    hotel = db.query(Hotel).filter(Hotel.id == hotel_id).first()
    if not hotel or not hotel.is_active:
        raise HTTPException(status_code=404, detail="Hotel not found")
    return hotel


@router.put("/hotels/{hotel_id}", response_model=HotelOut)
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


@router.delete("/hotels/{hotel_id}")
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


@router.put("/hotels/{hotel_id}/admin", response_model=HotelOut)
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
        ).first()
        if not admin:
            raise HTTPException(status_code=404, detail="Admin account not found")

    hotel.admin_id = payload.admin_id
    db.commit()
    db.refresh(hotel)
    return hotel

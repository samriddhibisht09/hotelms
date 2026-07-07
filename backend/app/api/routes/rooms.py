from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.core.security import get_current_active_user
from backend.app.db.session import get_db
from backend.app.api.deps import ensure_owner_or_admin
from backend.app.models import Hotel, Room, User
from backend.app.schemas import OwnerRoomCreate, RoomOut, RoomUpdate

router = APIRouter()


@router.post("/rooms", response_model=RoomOut)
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


@router.get("/hotels/{hotel_id}/rooms", response_model=list[RoomOut])
def get_rooms(hotel_id: int, db: Session = Depends(get_db)):
    hotel = db.query(Hotel).filter(Hotel.id == hotel_id).first()
    if not hotel or not hotel.is_active:
        raise HTTPException(status_code=404, detail="Hotel not found")
    return db.query(Room).filter(Room.hotel_id == hotel_id, Room.is_active.is_(True)).all()


@router.get("/rooms/{room_id}", response_model=RoomOut)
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


@router.put("/rooms/{room_id}", response_model=RoomOut)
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


@router.delete("/rooms/{room_id}")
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

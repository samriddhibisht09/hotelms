from fastapi import HTTPException

from backend.app.models import User


def ensure_admin(user: User) -> None:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")


def ensure_owner_or_admin(user: User) -> None:
    if user.role not in ("hotel_owner", "admin"):
        raise HTTPException(status_code=403, detail="Owner access required")
    
    #middleware this will be checked in the router to ensure that the user is either an admin or a hotel owner

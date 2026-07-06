from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth import get_current_active_user
from app.database import get_db
from app.dependencies import ensure_owner_or_admin
from app.models import User
from app.schemas import UserOut

router = APIRouter()


@router.get("/admins", response_model=list[UserOut])
def get_admin_accounts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    ensure_owner_or_admin(current_user)
    return db.query(User).filter(User.role == "admin", User.is_active.is_(True)).all()

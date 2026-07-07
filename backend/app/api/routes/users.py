from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.core.security import get_current_active_user
from backend.app.db.session import get_db
from backend.app.api.deps import ensure_owner_or_admin
from backend.app.models import User
from backend.app.schemas import UserOut

router = APIRouter()


@router.get("/admins", response_model=list[UserOut])
def get_admin_accounts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    ensure_owner_or_admin(current_user)
    return db.query(User).filter(User.role == "admin", User.is_active.is_(True)).all()

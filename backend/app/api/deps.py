from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.auth import get_current_clerk_user_id
from app.db.session import get_db
from app.models.user import User
from app.services.users import get_or_create_user


def get_current_user(
    clerk_user_id: str = Depends(get_current_clerk_user_id),
    db: Session = Depends(get_db),
) -> User:
    """The local user for the signed-in caller. Raises 401 if the token is missing or invalid."""
    return get_or_create_user(db, clerk_user_id)

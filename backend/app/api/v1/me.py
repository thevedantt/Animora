from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import get_current_clerk_user_id
from app.db.session import get_db
from app.schemas.user import MeResponse
from app.services.users import get_or_create_user

router = APIRouter(tags=["users"])


@router.get("/me", response_model=MeResponse)
def get_me(
    clerk_user_id: str = Depends(get_current_clerk_user_id),
    db: Session = Depends(get_db),
) -> MeResponse:
    user = get_or_create_user(db, clerk_user_id)
    return MeResponse.model_validate(user, from_attributes=True)

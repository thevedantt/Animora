from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.user import User


def get_or_create_user(db: Session, clerk_user_id: str) -> User:
    """Return the local user for this Clerk ID, creating it on first sign-in.

    ON CONFLICT DO NOTHING makes two simultaneous first requests safe.
    """
    db.execute(
        insert(User)
        .values(clerk_user_id=clerk_user_id)
        .on_conflict_do_nothing(index_elements=["clerk_user_id"])
    )
    db.commit()
    return db.execute(
        select(User).where(User.clerk_user_id == clerk_user_id)
    ).scalar_one()

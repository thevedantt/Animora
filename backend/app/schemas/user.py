import uuid
from datetime import datetime

from pydantic import BaseModel


class MeResponse(BaseModel):
    id: uuid.UUID
    clerk_user_id: str
    created_at: datetime

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class VideoJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    status: str
    error: str | None
    created_at: datetime
    updated_at: datetime

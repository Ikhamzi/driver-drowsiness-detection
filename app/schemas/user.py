from pydantic import BaseModel


class UpdateProfileRequest(BaseModel):
    emergency_contact_number: str | None = None

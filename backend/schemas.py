"""Shared v1 error response."""
from pydantic import BaseModel


class ApiError(BaseModel):
    code: str
    message: str
    request_id: str

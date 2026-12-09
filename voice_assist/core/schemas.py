# core/schemas.py
from typing import Any, Optional
from pydantic import BaseModel, Field

class OperationResult(BaseModel):
    success: bool
    operation: str
    data: Any = None
    error: Optional[str] = None
    requires_confirmation: bool = False
    confirmation_token: Optional[str] = None


class RoutingDecision(BaseModel):
    action: str
    params: dict = Field(default_factory=dict)
    confidence: float = Field(..., ge=0.0, le=1.0)
    source: str
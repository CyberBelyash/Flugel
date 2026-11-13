# core/schemas.py
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field

class OperationResult(BaseModel):
    success: bool
    operation: str
    data: Any = None
    error: Optional[str] = None
    requires_confirmation: bool = False
    confirmation_token: Optional[str] = None

class RoutingDecision(BaseModel):
    action: str = Field(..., description="Имя действия, например 'file_crud', 'web_search'")
    params: Dict[str, Any] = Field(default_factory=dict, description="Параметры для действия")
    confidence: float = Field(..., ge=0.0, le=1.0)
    source: str = Field(..., description="'pattern' или 'llm_fallback'")
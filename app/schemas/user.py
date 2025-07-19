from datetime import datetime
from typing import Optional, List
from uuid import UUID
from pydantic import BaseModel, EmailStr, Field, field_validator
from app.schemas.base import BaseSchema, TimestampMixin, IDMixin
from app.models.user import OAuthProvider


# User schemas
class UserBase(BaseSchema):
    """Base user schema."""
    username: str = Field(..., min_length=3, max_length=50, pattern="^[a-zA-Z0-9_-]+$")
    email: Optional[EmailStr] = None


class UserCreate(UserBase):
    """Schema for creating a user."""
    pass


class UserUpdate(BaseSchema):
    """Schema for updating a user."""
    email: Optional[EmailStr] = None


class UserInDB(UserBase, IDMixin, TimestampMixin):
    """User schema with DB fields."""
    pass


class UserResponse(UserInDB):
    """User response schema."""
    pass


# OAuth schemas
class OAuthLogin(BaseSchema):
    """OAuth login request."""
    provider: OAuthProvider
    token: str  # OAuth token from provider


class OAuthLinkRequest(BaseSchema):
    """Request to link OAuth provider to existing account."""
    provider: OAuthProvider
    token: str


# API Key schemas
class APIKeyCreate(BaseSchema):
    """Schema for creating an API key."""
    name: str = Field(..., min_length=1, max_length=100)


class APIKeyResponse(BaseSchema):
    """API key response schema."""
    id: UUID
    name: str
    key: str  # Only returned on creation
    created_at: datetime


class APIKeyInfo(BaseSchema):
    """API key info without the actual key."""
    id: UUID
    name: str
    created_at: datetime
    last_used_at: Optional[datetime] = None


# Auth schemas
class TokenResponse(BaseSchema):
    """JWT token response."""
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class LoginResponse(BaseSchema):
    """Login response with user and token."""
    user: UserResponse
    token: TokenResponse
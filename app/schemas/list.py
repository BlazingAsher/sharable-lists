from datetime import datetime
from typing import List, Optional, Literal
from uuid import UUID
from pydantic import Field, field_validator, model_validator
from app.schemas.base import BaseSchema, TimestampMixin, IDMixin
from app.models.list import PermissionType


class ListBase(BaseSchema):
    """Base list schema."""
    title: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = Field(None, max_length=1000)


class ListCreate(ListBase):
    """Schema for creating a list."""
    tags: List[str] = Field(default_factory=list, max_length=10)


class ListUpdate(BaseSchema):
    """Schema for updating a list."""
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = Field(None, max_length=1000)


class ListInDB(ListBase, IDMixin, TimestampMixin):
    """List schema with DB fields."""
    owner_id: UUID


class ListResponse(ListInDB):
    """List response schema."""
    tags: List[str] = []
    entry_count: int = 0
    is_owner: bool = False
    permission: Optional[PermissionType] = None


class ListDetailResponse(ListResponse):
    """Detailed list response."""
    permissions: List["ListPermissionInfo"] = []


# Tag schemas
class TagAdd(BaseSchema):
    """Schema for adding a tag."""
    tag_name: str = Field(..., min_length=1, max_length=50, pattern="^[a-zA-Z0-9_-]+$")


class TagRemove(BaseSchema):
    """Schema for removing a tag."""
    tag_name: str


# Permission schemas
class ListPermissionGrant(BaseSchema):
    """Schema for granting list permission."""
    user_id: Optional[UUID] = None
    group_id: Optional[UUID] = None
    permission: PermissionType
    
    @model_validator(mode="after")
    def validate_target(self):
        """Ensure either user_id or group_id is provided."""
        if not self.user_id and not self.group_id:
            raise ValueError("Either user_id or group_id must be provided")
        return self


class ListPermissionRevoke(BaseSchema):
    """Schema for revoking list permission."""
    user_id: Optional[UUID] = None
    group_id: Optional[UUID] = None
    
    @model_validator(mode="after")
    def validate_target(self):
        """Ensure either user_id or group_id is provided."""
        if not self.user_id and not self.group_id:
            raise ValueError("Either user_id or group_id must be provided")
        return self


class ListPermissionInfo(BaseSchema):
    """List permission information."""
    id: UUID
    user_id: Optional[UUID] = None
    username: Optional[str] = None
    group_id: Optional[UUID] = None
    group_name: Optional[str] = None
    permission: PermissionType
    created_at: datetime
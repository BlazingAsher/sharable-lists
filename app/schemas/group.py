from datetime import datetime
from typing import List, Optional
from uuid import UUID
from pydantic import Field
from app.schemas.base import BaseSchema, TimestampMixin, IDMixin


class GroupBase(BaseSchema):
    """Base group schema."""
    name: str = Field(..., min_length=1, max_length=100)


class GroupCreate(GroupBase):
    """Schema for creating a group."""
    pass


class GroupUpdate(BaseSchema):
    """Schema for updating a group."""
    name: Optional[str] = Field(None, min_length=1, max_length=100)


class GroupMemberInfo(BaseSchema):
    """Group member information."""
    user_id: UUID
    username: str
    joined_at: datetime


class GroupInDB(GroupBase, IDMixin, TimestampMixin):
    """Group schema with DB fields."""
    owner_id: UUID


class GroupResponse(GroupInDB):
    """Group response schema."""
    member_count: int = 0
    is_owner: bool = False
    is_member: bool = False


class GroupDetailResponse(GroupResponse):
    """Detailed group response with members."""
    members: List[GroupMemberInfo] = []


class GroupTransferOwnership(BaseSchema):
    """Schema for transferring group ownership."""
    new_owner_id: UUID


class AddGroupMember(BaseSchema):
    """Schema for adding a group member."""
    user_id: UUID


class RemoveGroupMember(BaseSchema):
    """Schema for removing a group member."""
    user_id: UUID
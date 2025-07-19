from datetime import datetime
from typing import List, Optional
from uuid import UUID
from pydantic import Field, field_validator, model_validator
from app.schemas.base import BaseSchema, TimestampMixin, IDMixin
from app.models.list import PermissionType


class EntryBase(BaseSchema):
    """Base entry schema."""
    short_description: str = Field(..., min_length=1, max_length=200)
    long_notes: Optional[str] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    
    @model_validator(mode="after")
    def validate_dates(self):
        """Ensure end_date is after start_date if both are provided."""
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValueError("End date must be after start date")
        return self


class EntryCreate(EntryBase):
    """Schema for creating an entry."""
    pass


class EntryUpdate(BaseSchema):
    """Schema for updating an entry."""
    short_description: Optional[str] = Field(None, min_length=1, max_length=200)
    long_notes: Optional[str] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    
    @model_validator(mode="after")
    def validate_dates(self):
        """Ensure end_date is after start_date if both are provided."""
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValueError("End date must be after start date")
        return self


class EntryInDB(EntryBase, IDMixin, TimestampMixin):
    """Entry schema with DB fields."""
    creator_id: UUID


class EntryResponse(EntryInDB):
    """Entry response schema."""
    list_count: int = 0
    is_creator: bool = False
    permission: Optional[PermissionType] = None


class EntryDetailResponse(EntryResponse):
    """Detailed entry response."""
    lists: List["EntryListInfo"] = []
    permissions: List["EntryPermissionInfo"] = []


# List-Entry association schemas
class AddEntryToList(BaseSchema):
    """Schema for adding an entry to a list."""
    entry_id: UUID


class AddNewEntryToList(EntryCreate):
    """Schema for creating and adding a new entry to a list."""
    pass


class CloneEntryToList(BaseSchema):
    """Schema for cloning an entry to a list."""
    entry_id: UUID


class RemoveEntryFromList(BaseSchema):
    """Schema for removing an entry from a list."""
    entry_id: UUID


class EntryListInfo(BaseSchema):
    """Information about lists an entry belongs to."""
    list_id: UUID
    list_title: str
    added_at: datetime
    added_by_username: Optional[str] = None


# Permission schemas
class EntryPermissionGrant(BaseSchema):
    """Schema for granting entry permission."""
    user_id: Optional[UUID] = None
    group_id: Optional[UUID] = None
    permission: PermissionType
    
    @model_validator(mode="after")
    def validate_target(self):
        """Ensure either user_id or group_id is provided."""
        if not self.user_id and not self.group_id:
            raise ValueError("Either user_id or group_id must be provided")
        return self


class EntryPermissionRevoke(BaseSchema):
    """Schema for revoking entry permission."""
    user_id: Optional[UUID] = None
    group_id: Optional[UUID] = None
    
    @model_validator(mode="after")
    def validate_target(self):
        """Ensure either user_id or group_id is provided."""
        if not self.user_id and not self.group_id:
            raise ValueError("Either user_id or group_id must be provided")
        return self


class EntryPermissionInfo(BaseSchema):
    """Entry permission information."""
    id: UUID
    user_id: Optional[UUID] = None
    username: Optional[str] = None
    group_id: Optional[UUID] = None
    group_name: Optional[str] = None
    permission: PermissionType
    created_at: datetime
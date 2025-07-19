from datetime import datetime
from typing import TYPE_CHECKING, Optional
from sqlalchemy import Column, String, ForeignKey, DateTime, UniqueConstraint, Enum, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.models.base import BaseModel
from app.models.list import PermissionType
from app.database import Base

# Import at top level to avoid circular imports issue
from app.models.group import GroupMember

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.group import Group
    from app.models.list import List


class Entry(BaseModel):
    """Entry model."""
    
    __tablename__ = "entries"
    
    short_description = Column(String(200), nullable=False)
    long_notes = Column(Text, nullable=True)
    start_date = Column(DateTime, nullable=True)
    end_date = Column(DateTime, nullable=True)
    creator_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    
    # Relationships
    creator = relationship("User", back_populates="created_entries")
    lists = relationship("ListEntry", back_populates="entry", lazy="dynamic", cascade="all, delete-orphan")
    permissions = relationship("EntryPermission", back_populates="entry", lazy="dynamic", cascade="all, delete-orphan")
    
    def __repr__(self) -> str:
        return f"<Entry {self.short_description[:30]}...>"
    
    def deep_clone(self) -> "Entry":
        """Create a deep clone of the entry."""
        return Entry(
            short_description=self.short_description,
            long_notes=self.long_notes,
            start_date=self.start_date,
            end_date=self.end_date,
            creator_id=self.creator_id
        )
    
    def grant_permission(
        self, 
        permission: PermissionType, 
        user_id: Optional[UUID] = None, 
        group_id: Optional[UUID] = None
    ) -> "EntryPermission":
        """Grant permission to a user or group."""
        if not user_id and not group_id:
            raise ValueError("Either user_id or group_id must be provided")
        
        perm = self.permissions.filter_by(user_id=user_id, group_id=group_id).first()
        if perm:
            perm.permission = permission
        else:
            perm = EntryPermission(
                entry_id=self.id,
                user_id=user_id,
                group_id=group_id,
                permission=permission
            )
            self.permissions.append(perm)
        return perm
    
    def revoke_permission(self, user_id: Optional[UUID] = None, group_id: Optional[UUID] = None) -> bool:
        """Revoke permission from a user or group."""
        perm = self.permissions.filter_by(user_id=user_id, group_id=group_id).first()
        if perm:
            self.permissions.remove(perm)
            return True
        return False
    
    def has_permission(self, user_id: UUID, permission: PermissionType) -> bool:
        """Check if user has specific permission."""
        # Creator always has all permissions
        if self.creator_id == user_id:
            return True
        
        # Check direct user permission
        user_perm = self.permissions.filter_by(user_id=user_id).first()
        if user_perm and (user_perm.permission == permission or 
                         (user_perm.permission == PermissionType.COLLABORATE and permission == PermissionType.VIEW)):
            return True
        
        # Check group permissions
        user_groups = GroupMember.query.filter_by(user_id=user_id).all()
        for membership in user_groups:
            group_perm = self.permissions.filter_by(group_id=membership.group_id).first()
            if group_perm and (group_perm.permission == permission or 
                              (group_perm.permission == PermissionType.COLLABORATE and permission == PermissionType.VIEW)):
                return True
        
        # For VIEW permission only: check if user has access through any list this entry belongs to
        if permission == PermissionType.VIEW:
            for list_entry in self.lists:
                if list_entry.list.has_permission(user_id, PermissionType.VIEW):
                    # Implicit view permission if user can view any list containing this entry
                    return True
        
        # For COLLABORATE permission: only explicit permissions count (not list permissions)
        return False
    
    def get_list_count(self) -> int:
        """Get the number of lists this entry belongs to."""
        return self.lists.count()


class ListEntry(Base):
    """List-Entry association model."""
    
    __tablename__ = "list_entries"
    
    list_id = Column(UUID(as_uuid=True), ForeignKey("lists.id", ondelete="CASCADE"), primary_key=True)
    entry_id = Column(UUID(as_uuid=True), ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True)
    added_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    added_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    
    # Relationships
    list = relationship("List", back_populates="entries")
    entry = relationship("Entry", back_populates="lists")
    added_by_user = relationship("User", foreign_keys=[added_by])
    
    __table_args__ = (
        UniqueConstraint("list_id", "entry_id", name="uq_list_entries"),
    )
    
    def __repr__(self) -> str:
        return f"<ListEntry list={self.list_id} entry={self.entry_id}>"


class EntryPermission(BaseModel):
    """Entry permission model."""
    
    __tablename__ = "entry_permissions"
    
    entry_id = Column(UUID(as_uuid=True), ForeignKey("entries.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    group_id = Column(UUID(as_uuid=True), ForeignKey("groups.id", ondelete="CASCADE"), nullable=True)
    permission = Column(Enum(PermissionType), nullable=False)
    
    # Relationships
    entry = relationship("Entry", back_populates="permissions")
    user = relationship("User", back_populates="entry_permissions")
    group = relationship("Group", back_populates="entry_permissions")
    
    __table_args__ = (
        UniqueConstraint("entry_id", "user_id", "group_id", name="uq_entry_permissions"),
    )
    
    def __repr__(self) -> str:
        target = f"user={self.user_id}" if self.user_id else f"group={self.group_id}"
        return f"<EntryPermission entry={self.entry_id} {target} {self.permission.value}>"
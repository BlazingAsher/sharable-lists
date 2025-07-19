from datetime import datetime
from typing import TYPE_CHECKING
from sqlalchemy import Column, String, ForeignKey, DateTime, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.models.base import BaseModel
from app.database import Base

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.list import ListPermission
    from app.models.entry import EntryPermission


class Group(BaseModel):
    """Group model."""
    
    __tablename__ = "groups"
    
    name = Column(String(100), nullable=False)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    
    # Relationships
    owner = relationship("User", back_populates="owned_groups", foreign_keys=[owner_id])
    members = relationship("GroupMember", back_populates="group", lazy="dynamic", cascade="all, delete-orphan")
    list_permissions = relationship("ListPermission", back_populates="group", lazy="dynamic")
    entry_permissions = relationship("EntryPermission", back_populates="group", lazy="dynamic")
    
    def __repr__(self) -> str:
        return f"<Group {self.name}>"
    
    def transfer_ownership(self, new_owner_id: UUID) -> None:
        """Transfer ownership to another user."""
        self.owner_id = new_owner_id
    
    def is_member(self, user_id: UUID) -> bool:
        """Check if user is a member of the group."""
        return self.members.filter_by(user_id=user_id).first() is not None
    
    def add_member(self, user_id: UUID) -> "GroupMember":
        """Add a member to the group."""
        if not self.is_member(user_id):
            member = GroupMember(group_id=self.id, user_id=user_id)
            self.members.append(member)
            return member
        return self.members.filter_by(user_id=user_id).first()
    
    def remove_member(self, user_id: UUID) -> bool:
        """Remove a member from the group. Cannot remove owner."""
        if user_id == self.owner_id:
            return False
        
        member = self.members.filter_by(user_id=user_id).first()
        if member:
            self.members.remove(member)
            return True
        return False


class GroupMember(Base):
    """Group member association model."""
    
    __tablename__ = "group_members"
    
    group_id = Column(UUID(as_uuid=True), ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    joined_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    
    # Relationships
    group = relationship("Group", back_populates="members")
    user = relationship("User", back_populates="group_memberships")
    
    __table_args__ = (
        UniqueConstraint("group_id", "user_id", name="uq_group_members"),
    )
    
    def __repr__(self) -> str:
        return f"<GroupMember group={self.group_id} user={self.user_id}>"
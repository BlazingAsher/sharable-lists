from typing import TYPE_CHECKING, Optional
from sqlalchemy import Column, String, ForeignKey, UniqueConstraint, Enum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.models.base import BaseModel
from app.database import Base
import enum

# Import at top level to avoid circular imports issue
from app.models.user import User
from app.models.group import GroupMember

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.group import Group
    from app.models.entry import ListEntry


class PermissionType(enum.Enum):
    """Permission types.
    
    For lists:
    - VIEW: Can see the list and which entries are in it
    - COLLABORATE: Can add/remove entries to/from the list
    
    For entries:
    - VIEW: Can see entry contents (implicit if in viewable list)
    - COLLABORATE: Can modify entry contents (must be explicit)
    """
    VIEW = "view"
    COLLABORATE = "collaborate"


class List(BaseModel):
    """List model."""
    
    __tablename__ = "lists"
    
    title = Column(String(200), nullable=False)
    description = Column(String(1000), nullable=True)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    
    # Relationships
    owner = relationship("User", back_populates="owned_lists")
    tags = relationship("ListTag", back_populates="list", lazy="dynamic", cascade="all, delete-orphan")
    permissions = relationship("ListPermission", back_populates="list", lazy="dynamic", cascade="all, delete-orphan")
    entries = relationship("ListEntry", back_populates="list", lazy="dynamic", cascade="all, delete-orphan")
    
    def __repr__(self) -> str:
        return f"<List {self.title}>"
    
    def add_tag(self, tag_name: str) -> "ListTag":
        """Add a tag to the list."""
        tag = self.tags.filter_by(tag_name=tag_name).first()
        if not tag:
            tag = ListTag(list_id=self.id, tag_name=tag_name)
            self.tags.append(tag)
        return tag
    
    def remove_tag(self, tag_name: str) -> bool:
        """Remove a tag from the list."""
        tag = self.tags.filter_by(tag_name=tag_name).first()
        if tag:
            self.tags.remove(tag)
            return True
        return False
    
    def grant_permission(
        self, 
        permission: PermissionType, 
        user_id: Optional[UUID] = None, 
        group_id: Optional[UUID] = None
    ) -> "ListPermission":
        """Grant permission to a user or group."""
        if not user_id and not group_id:
            raise ValueError("Either user_id or group_id must be provided")
        
        perm = self.permissions.filter_by(user_id=user_id, group_id=group_id).first()
        if perm:
            perm.permission = permission
        else:
            perm = ListPermission(
                list_id=self.id,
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
        # Owner always has all permissions
        if self.owner_id == user_id:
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
        
        return False


class ListTag(Base):
    """List tag model."""
    
    __tablename__ = "list_tags"
    
    list_id = Column(UUID(as_uuid=True), ForeignKey("lists.id", ondelete="CASCADE"), primary_key=True)
    tag_name = Column(String(50), primary_key=True)
    
    # Relationships
    list = relationship("List", back_populates="tags")
    
    __table_args__ = (
        UniqueConstraint("list_id", "tag_name", name="uq_list_tags"),
    )
    
    def __repr__(self) -> str:
        return f"<ListTag {self.tag_name}>"


class ListPermission(BaseModel):
    """List permission model."""
    
    __tablename__ = "list_permissions"
    
    list_id = Column(UUID(as_uuid=True), ForeignKey("lists.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    group_id = Column(UUID(as_uuid=True), ForeignKey("groups.id", ondelete="CASCADE"), nullable=True)
    permission = Column(Enum(PermissionType), nullable=False)
    
    # Relationships
    list = relationship("List", back_populates="permissions")
    user = relationship("User", back_populates="list_permissions")
    group = relationship("Group", back_populates="list_permissions")
    
    __table_args__ = (
        UniqueConstraint("list_id", "user_id", "group_id", name="uq_list_permissions"),
    )
    
    def __repr__(self) -> str:
        target = f"user={self.user_id}" if self.user_id else f"group={self.group_id}"
        return f"<ListPermission list={self.list_id} {target} {self.permission.value}>"
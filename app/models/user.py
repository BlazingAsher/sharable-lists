import uuid
from datetime import datetime
from typing import Optional, TYPE_CHECKING
from sqlalchemy import Column, String, ForeignKey, DateTime, Enum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.models.base import BaseModel
import enum

if TYPE_CHECKING:
    from app.models.group import Group, GroupMember
    from app.models.list import List, ListPermission
    from app.models.entry import Entry, EntryPermission


class OAuthProvider(enum.Enum):
    """OAuth provider types."""
    GOOGLE = "google"
    APPLE = "apple"


class User(BaseModel):
    """User model."""
    
    __tablename__ = "users"
    
    username = Column(String(50), unique=True, nullable=False, index=True)
    email = Column(String(255), nullable=True)
    
    # Relationships
    oauth_providers = relationship("UserOAuthProvider", back_populates="user", lazy="dynamic")
    api_keys = relationship("UserAPIKey", back_populates="user", lazy="dynamic")
    owned_groups = relationship("Group", back_populates="owner", lazy="dynamic", foreign_keys="Group.owner_id")
    group_memberships = relationship("GroupMember", back_populates="user", lazy="dynamic")
    owned_lists = relationship("List", back_populates="owner", lazy="dynamic")
    list_permissions = relationship("ListPermission", back_populates="user", lazy="dynamic")
    created_entries = relationship("Entry", back_populates="creator", lazy="dynamic")
    entry_permissions = relationship("EntryPermission", back_populates="user", lazy="dynamic")
    
    def __repr__(self) -> str:
        return f"<User {self.username}>"


class UserOAuthProvider(BaseModel):
    """User OAuth provider model."""
    
    __tablename__ = "user_oauth_providers"
    
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    provider = Column(Enum(OAuthProvider), nullable=False)
    provider_user_id = Column(String(255), nullable=False)
    
    # Unique constraint on provider + provider_user_id
    __table_args__ = (
        {"postgresql_indexes": [{"columns": ["provider", "provider_user_id"], "unique": True}]},
    )
    
    # Relationships
    user = relationship("User", back_populates="oauth_providers")
    
    def __repr__(self) -> str:
        return f"<UserOAuthProvider {self.provider.value}:{self.provider_user_id}>"


class UserAPIKey(BaseModel):
    """User API key model."""
    
    __tablename__ = "user_api_keys"
    
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    key_hash = Column(String(255), nullable=False, unique=True)
    name = Column(String(100), nullable=False)
    last_used_at = Column(DateTime, nullable=True)
    
    # Relationships
    user = relationship("User", back_populates="api_keys")
    
    def __repr__(self) -> str:
        return f"<UserAPIKey {self.name}>"
    
    def update_last_used(self) -> None:
        """Update last used timestamp."""
        self.last_used_at = datetime.utcnow()
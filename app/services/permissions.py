from typing import Optional, List, Set
from uuid import UUID
from functools import wraps
from flask import g, jsonify
from sqlalchemy.orm import Session
from app.models.user import User
from app.models.group import Group, GroupMember
from app.models.list import List, ListPermission, PermissionType
from app.models.entry import Entry, EntryPermission, ListEntry
from app.flask_deps import get_current_db


class PermissionService:
    """Service for handling permissions.
    
    Important distinction:
    - List permissions control who can view the list and add/remove entries
    - Entry permissions control who can view/modify entry contents
    - List collaborate permission does NOT grant entry modification rights
    """
    
    def get_user_groups(self, db: Session, user_id: UUID) -> List[UUID]:
        """Get all groups a user belongs to."""
        memberships = db.query(GroupMember).filter_by(user_id=user_id).all()
        owned_groups = db.query(Group).filter_by(owner_id=user_id, deleted_at=None).all()
        
        group_ids = [m.group_id for m in memberships]
        group_ids.extend([g.id for g in owned_groups])
        
        return list(set(group_ids))
    
    def check_list_permission(
        self,
        db: Session,
        list_obj: List,
        user: User,
        required_permission: PermissionType
    ) -> bool:
        """Check if user has required permission on a list."""
        # Owner always has all permissions
        if list_obj.owner_id == user.id:
            return True
        
        # Check direct user permission
        user_perm = db.query(ListPermission).filter_by(
            list_id=list_obj.id,
            user_id=user.id
        ).first()
        
        if user_perm and self._has_permission(user_perm.permission, required_permission):
            return True
        
        # Check group permissions
        user_groups = self.get_user_groups(db, user.id)
        for group_id in user_groups:
            group_perm = db.query(ListPermission).filter_by(
                list_id=list_obj.id,
                group_id=group_id
            ).first()
            
            if group_perm and self._has_permission(group_perm.permission, required_permission):
                return True
        
        return False
    
    def check_entry_permission(
        self,
        db: Session,
        entry: Entry,
        user: User,
        required_permission: PermissionType
    ) -> bool:
        """Check if user has required permission on an entry."""
        # Creator always has all permissions
        if entry.creator_id == user.id:
            return True
        
        # Check direct user permission
        user_perm = db.query(EntryPermission).filter_by(
            entry_id=entry.id,
            user_id=user.id
        ).first()
        
        if user_perm and self._has_permission(user_perm.permission, required_permission):
            return True
        
        # Check group permissions
        user_groups = self.get_user_groups(db, user.id)
        for group_id in user_groups:
            group_perm = db.query(EntryPermission).filter_by(
                entry_id=entry.id,
                group_id=group_id
            ).first()
            
            if group_perm and self._has_permission(group_perm.permission, required_permission):
                return True
        
        # For VIEW permission only: check if user has access through any list this entry belongs to
        if required_permission == PermissionType.VIEW:
            list_entries = db.query(ListEntry).filter_by(entry_id=entry.id).all()
            for list_entry in list_entries:
                list_obj = db.query(List).filter_by(id=list_entry.list_id, deleted_at=None).first()
                if list_obj and self.check_list_permission(db, list_obj, user, PermissionType.VIEW):
                    # Implicit view permission if user can view any list containing this entry
                    return True
        
        # For COLLABORATE permission: only explicit permissions count (not list permissions)
        return False
    
    def check_group_permission(
        self,
        db: Session,
        group: Group,
        user: User,
        action: str
    ) -> bool:
        """Check if user can perform action on group."""
        if action == "view":
            # Anyone can view a group they're a member of
            return group.owner_id == user.id or group.is_member(user.id)
        elif action == "manage_members":
            # Owner and members can manage members
            return group.owner_id == user.id or group.is_member(user.id)
        elif action == "transfer_ownership":
            # Only owner can transfer ownership
            return group.owner_id == user.id
        elif action == "delete":
            # Only owner can delete
            return group.owner_id == user.id
        
        return False
    
    def get_user_accessible_lists(
        self,
        db: Session,
        user: User,
        permission: Optional[PermissionType] = None
    ) -> List[List]:
        """Get all lists accessible to a user."""
        # Get owned lists
        owned_lists = db.query(List).filter_by(
            owner_id=user.id,
            deleted_at=None
        ).all()
        
        accessible_lists = list(owned_lists)
        accessible_list_ids = {l.id for l in owned_lists}
        
        # Get lists with direct permissions
        user_perms = db.query(ListPermission).filter_by(user_id=user.id).all()
        for perm in user_perms:
            if perm.list_id not in accessible_list_ids:
                if not permission or self._has_permission(perm.permission, permission):
                    list_obj = db.query(List).filter_by(
                        id=perm.list_id,
                        deleted_at=None
                    ).first()
                    if list_obj:
                        accessible_lists.append(list_obj)
                        accessible_list_ids.add(list_obj.id)
        
        # Get lists with group permissions
        user_groups = self.get_user_groups(db, user.id)
        for group_id in user_groups:
            group_perms = db.query(ListPermission).filter_by(group_id=group_id).all()
            for perm in group_perms:
                if perm.list_id not in accessible_list_ids:
                    if not permission or self._has_permission(perm.permission, permission):
                        list_obj = db.query(List).filter_by(
                            id=perm.list_id,
                            deleted_at=None
                        ).first()
                        if list_obj:
                            accessible_lists.append(list_obj)
                            accessible_list_ids.add(list_obj.id)
        
        return accessible_lists
    
    def _has_permission(self, user_permission: PermissionType, required_permission: PermissionType) -> bool:
        """Check if user permission satisfies required permission."""
        # Collaborate permission includes view permission
        if user_permission == PermissionType.COLLABORATE:
            return True
        # View permission only satisfies view requirement
        return user_permission == required_permission == PermissionType.VIEW


permission_service = PermissionService()


# Flask-compatible decorators
def require_list_permission(permission: PermissionType):
    """Decorator to require specific permission on a list."""
    def decorator(func):
        @wraps(func)
        def wrapper(list_id, *args, **kwargs):
            db = get_current_db()
            current_user = g.get('current_user')
            
            if not current_user:
                return jsonify({"detail": "Authentication required"}), 401
            
            # Get the list
            list_obj = db.query(List).filter_by(id=list_id, deleted_at=None).first()
            if not list_obj:
                return jsonify({"detail": "List not found"}), 404
            
            # Check permission
            if not permission_service.check_list_permission(db, list_obj, current_user, permission):
                return jsonify({"detail": f"Insufficient permissions. Required: {permission.value}"}), 403
            
            # Make list available to the endpoint
            g.list_obj = list_obj
            
            return func(list_id, *args, **kwargs)
        
        return wrapper
    return decorator


def require_entry_permission(permission: PermissionType):
    """Decorator to require specific permission on an entry."""
    def decorator(func):
        @wraps(func)
        def wrapper(entry_id, *args, **kwargs):
            db = get_current_db()
            current_user = g.get('current_user')
            
            if not current_user:
                return jsonify({"detail": "Authentication required"}), 401
            
            # Get the entry
            entry = db.query(Entry).filter_by(id=entry_id, deleted_at=None).first()
            if not entry:
                return jsonify({"detail": "Entry not found"}), 404
            
            # Check permission
            if not permission_service.check_entry_permission(db, entry, current_user, permission):
                return jsonify({"detail": f"Insufficient permissions. Required: {permission.value}"}), 403
            
            # Make entry available to the endpoint
            g.entry_obj = entry
            
            return func(entry_id, *args, **kwargs)
        
        return wrapper
    return decorator


def require_group_permission(action: str):
    """Decorator to require specific permission on a group."""
    def decorator(func):
        @wraps(func)
        def wrapper(group_id, *args, **kwargs):
            db = get_current_db()
            current_user = g.get('current_user')
            
            if not current_user:
                return jsonify({"detail": "Authentication required"}), 401
            
            # Get the group
            group = db.query(Group).filter_by(id=group_id, deleted_at=None).first()
            if not group:
                return jsonify({"detail": "Group not found"}), 404
            
            # Check permission
            if not permission_service.check_group_permission(db, group, current_user, action):
                return jsonify({"detail": f"Insufficient permissions for action: {action}"}), 403
            
            # Make group available to the endpoint
            g.group_obj = group
            
            return func(group_id, *args, **kwargs)
        
        return wrapper
    return decorator
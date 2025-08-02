from typing import Optional
from uuid import UUID
from flask import Blueprint, jsonify, request, g
from pydantic import ValidationError
from sqlalchemy import or_, and_

from app.database import get_current_db
from app.models.entry import Entry, EntryPermission
from app.models.list import List, PermissionType
from app.models.user import User
from app.models.group import Group
from app.schemas.entry import (
    EntryCreate,
    EntryUpdate,
    EntryResponse,
    EntryDetailResponse,
    EntryPermissionGrant,
    EntryPermissionRevoke,
    EntryPermissionInfo,
    EntryListInfo
)
from app.services.auth import require_auth
from app.services.permissions import require_entry_permission

bp = Blueprint('entries', __name__)


@bp.route('/', methods=['POST'])
@require_auth
def create_entry():
    """Create a new entry."""
    try:
        data = EntryCreate(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    current_user = g.current_user
    
    # Create the entry
    entry = Entry(
        short_description=data.short_description,
        long_notes=data.long_notes,
        start_date=data.start_date,
        end_date=data.end_date,
        creator_id=current_user.id
    )
    
    db.add(entry)
    db.commit()
    db.refresh(entry)
    
    # Build response
    response = EntryResponse.model_validate(entry)
    response.list_count = 0
    response.is_creator = True
    response.permission = PermissionType.COLLABORATE
    
    return jsonify(response.model_dump()), 201


@bp.route('/', methods=['GET'])
@require_auth
def list_entries():
    """List all entries the user has access to."""
    db = get_current_db()
    current_user = g.current_user
    query_param = request.args.get('q')
    limit = min(int(request.args.get('limit', 50)), 100)
    offset = int(request.args.get('offset', 0))
    
    # Build base query for entries user has access to
    # User has access if:
    # 1. They are the creator
    # 2. They have explicit permission
    # 3. The entry is in a list they can view
    
    # Subquery for entries in lists user can view
    viewable_lists = db.query(List.id).filter(
        List.deleted_at.is_(None),
        or_(
            List.owner_id == current_user.id,
            List.permissions.any(
                and_(
                    or_(
                        List.permissions.any(user_id=current_user.id),
                        List.permissions.any(
                            Group.members.any(user_id=current_user.id)
                        )
                    )
                )
            )
        )
    ).subquery()
    
    # Main query
    query = db.query(Entry).filter(
        Entry.deleted_at.is_(None),
        or_(
            Entry.creator_id == current_user.id,
            Entry.permissions.any(
                or_(
                    EntryPermission.user_id == current_user.id,
                    EntryPermission.group.has(
                        Group.members.any(user_id=current_user.id)
                    )
                )
            ),
            Entry.lists.any(list_id=viewable_lists.c.id)
        )
    )
    
    # Apply search filter if provided
    if query_param:
        query = query.filter(Entry.short_description.ilike(f"%{query_param}%"))
    
    # Get total count before pagination
    total = query.count()
    
    # Apply pagination
    entries = query.order_by(Entry.updated_at.desc()).offset(offset).limit(limit).all()
    
    # Build responses
    responses = []
    for entry in entries:
        response = EntryResponse.model_validate(entry)
        response.list_count = entry.get_list_count()
        response.is_creator = entry.creator_id == current_user.id
        response.permission = entry.has_permission(current_user, PermissionType.COLLABORATE)
        responses.append(response.model_dump())
    
    return jsonify({
        "entries": responses,
        "total": total,
        "limit": limit,
        "offset": offset
    })


@bp.route('/<uuid:entry_id>', methods=['GET'])
@require_auth
@require_entry_permission(PermissionType.VIEW)
def get_entry(entry_id: UUID):
    """Get entry details."""
    entry = g.entry_obj
    current_user = g.current_user
    db = get_current_db()
    
    # Build detailed response
    response = EntryDetailResponse.model_validate(entry)
    response.is_creator = entry.creator_id == current_user.id
    response.permission = entry.has_permission(current_user, PermissionType.COLLABORATE)
    
    # Get lists this entry belongs to (that user can see)
    response.lists = []
    for list_entry in entry.lists:
        if list_entry.list.deleted_at is None and list_entry.list.has_permission(current_user, PermissionType.VIEW):
            list_info = EntryListInfo(
                id=list_entry.list.id,
                name=list_entry.list.name,
                added_at=list_entry.added_at,
                added_by=list_entry.added_by_user.username if list_entry.added_by_user else None
            )
            response.lists.append(list_info)
    
    # Get permissions if user is creator
    response.permissions = []
    if response.is_creator:
        for perm in entry.permissions:
            if perm.deleted_at is None:
                perm_info = EntryPermissionInfo.model_validate(perm)
                response.permissions.append(perm_info)
    
    return jsonify(response.model_dump())


@bp.route('/<uuid:entry_id>', methods=['PUT'])
@require_auth
@require_entry_permission(PermissionType.COLLABORATE)
def update_entry(entry_id: UUID):
    """Update an entry."""
    try:
        data = EntryUpdate(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    entry = g.entry_obj
    current_user = g.current_user
    
    # Update fields if provided
    if data.short_description is not None:
        entry.short_description = data.short_description
    if data.long_notes is not None:
        entry.long_notes = data.long_notes
    if data.start_date is not None:
        entry.start_date = data.start_date
    if data.end_date is not None:
        entry.end_date = data.end_date
    
    db.commit()
    db.refresh(entry)
    
    # Build response
    response = EntryResponse.model_validate(entry)
    response.list_count = entry.get_list_count()
    response.is_creator = entry.creator_id == current_user.id
    response.permission = PermissionType.COLLABORATE
    
    return jsonify(response.model_dump())


@bp.route('/<uuid:entry_id>', methods=['DELETE'])
@require_auth
@require_entry_permission(PermissionType.COLLABORATE)
def delete_entry(entry_id: UUID):
    """Delete an entry."""
    db = get_current_db()
    entry = g.entry_obj
    current_user = g.current_user
    
    # Only creator can delete
    if entry.creator_id != current_user.id:
        return jsonify({"detail": "Only the creator can delete an entry"}), 403
    
    # Soft delete the entry
    entry.soft_delete()
    db.commit()
    
    return '', 204


@bp.route('/<uuid:entry_id>/clone', methods=['POST'])
@require_auth
@require_entry_permission(PermissionType.VIEW)
def clone_entry(entry_id: UUID):
    """Create a deep clone of an entry."""
    db = get_current_db()
    entry = g.entry_obj
    current_user = g.current_user
    
    # Create the clone
    cloned_entry = entry.deep_clone()
    cloned_entry.creator_id = current_user.id
    
    db.add(cloned_entry)
    db.commit()
    db.refresh(cloned_entry)
    
    # Build response
    response = EntryResponse.model_validate(cloned_entry)
    response.list_count = 0
    response.is_creator = True
    response.permission = PermissionType.COLLABORATE
    
    return jsonify(response.model_dump()), 201


@bp.route('/<uuid:entry_id>/permissions', methods=['POST'])
@require_auth
@require_entry_permission(PermissionType.COLLABORATE)
def grant_entry_permission(entry_id: UUID):
    """Grant permission on an entry."""
    try:
        data = EntryPermissionGrant(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    entry = g.entry_obj
    current_user = g.current_user
    
    # Only creator can grant permissions
    if entry.creator_id != current_user.id:
        return jsonify({"detail": "Only the creator can grant permissions"}), 403
    
    # Validate that either user_id or group_id is provided, but not both
    if (data.user_id is None) == (data.group_id is None):
        return jsonify({"detail": "Either user_id or group_id must be provided, but not both"}), 400
    
    # Verify user or group exists
    if data.user_id:
        user = db.query(User).filter_by(id=data.user_id, deleted_at=None).first()
        if not user:
            return jsonify({"detail": "User not found"}), 404
        
        # Can't grant permission to self
        if user.id == current_user.id:
            return jsonify({"detail": "Cannot grant permission to yourself"}), 400
        
        # Grant permission
        entry.grant_permission(user=user, permission=data.permission)
    else:
        group = db.query(Group).filter_by(id=data.group_id, deleted_at=None).first()
        if not group:
            return jsonify({"detail": "Group not found"}), 404
        
        # Grant permission
        entry.grant_permission(group=group, permission=data.permission)
    
    db.commit()
    
    return jsonify({"detail": "Permission granted successfully"}), 201


@bp.route('/<uuid:entry_id>/permissions', methods=['DELETE'])
@require_auth
@require_entry_permission(PermissionType.COLLABORATE)
def revoke_entry_permission(entry_id: UUID):
    """Revoke permission on an entry."""
    try:
        data = EntryPermissionRevoke(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    entry = g.entry_obj
    current_user = g.current_user
    
    # Only creator can revoke permissions
    if entry.creator_id != current_user.id:
        return jsonify({"detail": "Only the creator can revoke permissions"}), 403
    
    # Validate that either user_id or group_id is provided, but not both
    if (data.user_id is None) == (data.group_id is None):
        return jsonify({"detail": "Either user_id or group_id must be provided, but not both"}), 400
    
    # Revoke permission
    if data.user_id:
        user = db.query(User).filter_by(id=data.user_id, deleted_at=None).first()
        if not user:
            return jsonify({"detail": "User not found"}), 404
        entry.revoke_permission(user=user)
    else:
        group = db.query(Group).filter_by(id=data.group_id, deleted_at=None).first()
        if not group:
            return jsonify({"detail": "Group not found"}), 404
        entry.revoke_permission(group=group)
    
    db.commit()
    
    return '', 204
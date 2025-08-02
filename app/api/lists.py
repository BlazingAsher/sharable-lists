from typing import Optional
from uuid import UUID
from flask import Blueprint, jsonify, request, g
from pydantic import ValidationError
from sqlalchemy import or_, and_

from app.database import get_current_db
from app.models.list import List, ListPermission, PermissionType
from app.models.entry import Entry, ListEntry
from app.models.user import User
from app.models.group import Group, GroupMember
from app.schemas.list import (
    ListCreate,
    ListUpdate,
    ListResponse,
    ListDetailResponse,
    ListPermissionGrant,
    ListPermissionRevoke,
    ListPermissionInfo,
    TagAdd,
    TagRemove
)
from app.schemas.entry import (
    AddEntryToList,
    AddNewEntryToList,
    CloneEntryToList,
    RemoveEntryFromList,
    EntryResponse
)
from app.services.auth import require_auth
from app.services.permissions import require_list_permission

bp = Blueprint('lists', __name__)


@bp.route('/', methods=['POST'])
@require_auth
def create_list():
    """Create a new list."""
    try:
        data = ListCreate(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    current_user = g.current_user
    
    # Create the list
    list_obj = List(
        name=data.name,
        description=data.description,
        owner_id=current_user.id
    )
    
    # Add tags if provided
    if data.tags:
        list_obj.tags = data.tags
    
    db.add(list_obj)
    db.commit()
    db.refresh(list_obj)
    
    # Build response
    response = ListResponse.model_validate(list_obj)
    response.entry_count = 0
    response.is_owner = True
    response.permission = PermissionType.COLLABORATE
    
    return jsonify(response.model_dump()), 201


@bp.route('/', methods=['GET'])
@require_auth
def list_lists():
    """List all lists the user has access to."""
    db = get_current_db()
    current_user = g.current_user
    query_param = request.args.get('q')
    tag = request.args.get('tag')
    limit = min(int(request.args.get('limit', 50)), 100)
    offset = int(request.args.get('offset', 0))
    
    # Build base query for lists user has access to
    query = db.query(List).filter(
        List.deleted_at.is_(None),
        or_(
            List.owner_id == current_user.id,
            List.permissions.any(
                and_(
                    ListPermission.deleted_at.is_(None),
                    or_(
                        ListPermission.user_id == current_user.id,
                        ListPermission.group.has(
                            GroupMember.query.filter_by(
                                user_id=current_user.id,
                                deleted_at=None
                            ).exists()
                        )
                    )
                )
            )
        )
    )
    
    # Apply search filter if provided
    if query_param:
        query = query.filter(
            or_(
                List.name.ilike(f"%{query_param}%"),
                List.description.ilike(f"%{query_param}%")
            )
        )
    
    # Apply tag filter if provided
    if tag:
        query = query.filter(List.tags.contains([tag]))
    
    # Get total count before pagination
    total = query.count()
    
    # Apply pagination
    lists = query.order_by(List.updated_at.desc()).offset(offset).limit(limit).all()
    
    # Build responses
    responses = []
    for list_obj in lists:
        response = ListResponse.model_validate(list_obj)
        response.entry_count = list_obj.get_entry_count()
        response.is_owner = list_obj.owner_id == current_user.id
        response.permission = list_obj.get_user_permission(current_user)
        responses.append(response.model_dump())
    
    return jsonify({
        "lists": responses,
        "total": total,
        "limit": limit,
        "offset": offset
    })


@bp.route('/<uuid:list_id>', methods=['GET'])
@require_auth
@require_list_permission(PermissionType.VIEW)
def get_list(list_id: UUID):
    """Get list details."""
    list_obj = g.list_obj
    current_user = g.current_user
    db = get_current_db()
    
    # Build detailed response
    response = ListDetailResponse.model_validate(list_obj)
    response.entry_count = list_obj.get_entry_count()
    response.is_owner = list_obj.owner_id == current_user.id
    response.permission = list_obj.get_user_permission(current_user)
    
    # Get permissions if user is owner
    response.permissions = []
    if response.is_owner:
        for perm in list_obj.permissions:
            if perm.deleted_at is None:
                perm_info = ListPermissionInfo.model_validate(perm)
                response.permissions.append(perm_info)
    
    return jsonify(response.model_dump())


@bp.route('/<uuid:list_id>', methods=['PUT'])
@require_auth
@require_list_permission(PermissionType.COLLABORATE)
def update_list(list_id: UUID):
    """Update a list."""
    try:
        data = ListUpdate(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    list_obj = g.list_obj
    current_user = g.current_user
    
    # Only owner can update list metadata
    if list_obj.owner_id != current_user.id:
        return jsonify({"detail": "Only the owner can update list details"}), 403
    
    # Update fields if provided
    if data.name is not None:
        list_obj.name = data.name
    if data.description is not None:
        list_obj.description = data.description
    
    db.commit()
    db.refresh(list_obj)
    
    # Build response
    response = ListResponse.model_validate(list_obj)
    response.entry_count = list_obj.get_entry_count()
    response.is_owner = True
    response.permission = PermissionType.COLLABORATE
    
    return jsonify(response.model_dump())


@bp.route('/<uuid:list_id>', methods=['DELETE'])
@require_auth
@require_list_permission(PermissionType.COLLABORATE)
def delete_list(list_id: UUID):
    """Delete a list."""
    db = get_current_db()
    list_obj = g.list_obj
    current_user = g.current_user
    
    # Only owner can delete
    if list_obj.owner_id != current_user.id:
        return jsonify({"detail": "Only the owner can delete a list"}), 403
    
    # Soft delete the list
    list_obj.soft_delete()
    db.commit()
    
    return '', 204


@bp.route('/<uuid:list_id>/tags', methods=['POST'])
@require_auth
@require_list_permission(PermissionType.COLLABORATE)
def add_tag(list_id: UUID):
    """Add a tag to a list."""
    try:
        data = TagAdd(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    list_obj = g.list_obj
    current_user = g.current_user
    
    # Only owner can modify tags
    if list_obj.owner_id != current_user.id:
        return jsonify({"detail": "Only the owner can modify tags"}), 403
    
    # Add tag if not already present
    if list_obj.tags is None:
        list_obj.tags = []
    
    if data.tag not in list_obj.tags:
        list_obj.tags = list_obj.tags + [data.tag]  # PostgreSQL array append
        db.commit()
    
    return jsonify({"detail": "Tag added successfully"}), 201


@bp.route('/<uuid:list_id>/tags', methods=['DELETE'])
@require_auth
@require_list_permission(PermissionType.COLLABORATE)
def remove_tag(list_id: UUID):
    """Remove a tag from a list."""
    try:
        data = TagRemove(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    list_obj = g.list_obj
    current_user = g.current_user
    
    # Only owner can modify tags
    if list_obj.owner_id != current_user.id:
        return jsonify({"detail": "Only the owner can modify tags"}), 403
    
    # Remove tag if present
    if list_obj.tags and data.tag in list_obj.tags:
        new_tags = [tag for tag in list_obj.tags if tag != data.tag]
        list_obj.tags = new_tags if new_tags else None
        db.commit()
    
    return '', 204


# List-Entry relationship endpoints

@bp.route('/<uuid:list_id>/entries', methods=['GET'])
@require_auth
@require_list_permission(PermissionType.VIEW)
def list_entries_in_list(list_id: UUID):
    """List all entries in a list."""
    db = get_current_db()
    list_obj = g.list_obj
    current_user = g.current_user
    limit = min(int(request.args.get('limit', 50)), 100)
    offset = int(request.args.get('offset', 0))
    
    # Query entries in this list
    query = db.query(Entry).join(ListEntry).filter(
        ListEntry.list_id == list_id,
        Entry.deleted_at.is_(None)
    )
    
    # Get total count
    total = query.count()
    
    # Apply pagination
    entries = query.order_by(ListEntry.added_at.desc()).offset(offset).limit(limit).all()
    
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


@bp.route('/<uuid:list_id>/entries', methods=['POST'])
@require_auth
@require_list_permission(PermissionType.COLLABORATE)
def add_entry_to_list(list_id: UUID):
    """Add an existing entry to a list."""
    try:
        data = AddEntryToList(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    list_obj = g.list_obj
    current_user = g.current_user
    
    # Verify entry exists and user has view permission
    entry = db.query(Entry).filter_by(id=data.entry_id, deleted_at=None).first()
    if not entry:
        return jsonify({"detail": "Entry not found"}), 404
    
    if not entry.has_permission(current_user, PermissionType.VIEW):
        return jsonify({"detail": "You don't have permission to view this entry"}), 403
    
    # Check if entry already in list
    existing = db.query(ListEntry).filter_by(
        list_id=list_id,
        entry_id=data.entry_id
    ).first()
    
    if existing:
        return jsonify({"detail": "Entry already in list"}), 400
    
    # Add entry to list
    list_entry = ListEntry(
        list_id=list_id,
        entry_id=data.entry_id,
        added_by=current_user.id
    )
    
    db.add(list_entry)
    db.commit()
    
    return jsonify({"detail": "Entry added to list successfully"}), 201


@bp.route('/<uuid:list_id>/entries/new', methods=['POST'])
@require_auth
@require_list_permission(PermissionType.COLLABORATE)
def create_and_add_entry(list_id: UUID):
    """Create a new entry and add it to the list."""
    try:
        data = AddNewEntryToList(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    list_obj = g.list_obj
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
    db.flush()  # Get entry ID without committing
    
    # Add to list
    list_entry = ListEntry(
        list_id=list_id,
        entry_id=entry.id,
        added_by=current_user.id
    )
    
    db.add(list_entry)
    db.commit()
    db.refresh(entry)
    
    # Build response
    response = EntryResponse.model_validate(entry)
    response.list_count = 1
    response.is_creator = True
    response.permission = PermissionType.COLLABORATE
    
    return jsonify(response.model_dump()), 201


@bp.route('/<uuid:list_id>/entries/clone', methods=['POST'])
@require_auth
@require_list_permission(PermissionType.COLLABORATE)
def clone_entry_to_list(list_id: UUID):
    """Clone an entry and add it to the list."""
    try:
        data = CloneEntryToList(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    list_obj = g.list_obj
    current_user = g.current_user
    
    # Verify source entry exists and user has view permission
    source_entry = db.query(Entry).filter_by(id=data.entry_id, deleted_at=None).first()
    if not source_entry:
        return jsonify({"detail": "Entry not found"}), 404
    
    if not source_entry.has_permission(current_user, PermissionType.VIEW):
        return jsonify({"detail": "You don't have permission to view this entry"}), 403
    
    # Clone the entry
    cloned_entry = source_entry.deep_clone()
    cloned_entry.creator_id = current_user.id
    
    db.add(cloned_entry)
    db.flush()  # Get entry ID without committing
    
    # Add to list
    list_entry = ListEntry(
        list_id=list_id,
        entry_id=cloned_entry.id,
        added_by=current_user.id
    )
    
    db.add(list_entry)
    db.commit()
    db.refresh(cloned_entry)
    
    # Build response
    response = EntryResponse.model_validate(cloned_entry)
    response.list_count = 1
    response.is_creator = True
    response.permission = PermissionType.COLLABORATE
    
    return jsonify(response.model_dump()), 201


@bp.route('/<uuid:list_id>/entries/<uuid:entry_id>', methods=['DELETE'])
@require_auth
@require_list_permission(PermissionType.COLLABORATE)
def remove_entry_from_list(list_id: UUID, entry_id: UUID):
    """Remove an entry from a list."""
    db = get_current_db()
    list_obj = g.list_obj
    current_user = g.current_user
    
    # Find the list-entry association
    list_entry = db.query(ListEntry).filter_by(
        list_id=list_id,
        entry_id=entry_id
    ).first()
    
    if not list_entry:
        return jsonify({"detail": "Entry not found in list"}), 404
    
    # Remove the association
    db.delete(list_entry)
    
    # Check if this was the entry's last list
    entry = list_entry.entry
    if entry.get_list_count() == 1:  # This is the last list
        # Soft delete the entry
        entry.soft_delete()
    
    db.commit()
    
    return '', 204


# List permission endpoints

@bp.route('/<uuid:list_id>/permissions', methods=['GET'])
@require_auth
@require_list_permission(PermissionType.VIEW)
def get_list_permissions(list_id: UUID):
    """Get list permissions."""
    list_obj = g.list_obj
    current_user = g.current_user
    
    # Only owner can view permissions
    if list_obj.owner_id != current_user.id:
        return jsonify({"detail": "Only the owner can view permissions"}), 403
    
    # Build permission list
    permissions = []
    for perm in list_obj.permissions:
        if perm.deleted_at is None:
            perm_info = ListPermissionInfo.model_validate(perm)
            permissions.append(perm_info.model_dump())
    
    return jsonify({
        "permissions": permissions
    })


@bp.route('/<uuid:list_id>/permissions', methods=['POST'])
@require_auth
@require_list_permission(PermissionType.COLLABORATE)
def grant_list_permission(list_id: UUID):
    """Grant permission on a list."""
    try:
        data = ListPermissionGrant(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    list_obj = g.list_obj
    current_user = g.current_user
    
    # Only owner can grant permissions
    if list_obj.owner_id != current_user.id:
        return jsonify({"detail": "Only the owner can grant permissions"}), 403
    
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
        list_obj.grant_permission(user=user, permission=data.permission)
    else:
        group = db.query(Group).filter_by(id=data.group_id, deleted_at=None).first()
        if not group:
            return jsonify({"detail": "Group not found"}), 404
        
        # Grant permission
        list_obj.grant_permission(group=group, permission=data.permission)
    
    db.commit()
    
    return jsonify({"detail": "Permission granted successfully"}), 201


@bp.route('/<uuid:list_id>/permissions', methods=['DELETE'])
@require_auth
@require_list_permission(PermissionType.COLLABORATE)
def revoke_list_permission(list_id: UUID):
    """Revoke permission on a list."""
    try:
        data = ListPermissionRevoke(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    list_obj = g.list_obj
    current_user = g.current_user
    
    # Only owner can revoke permissions
    if list_obj.owner_id != current_user.id:
        return jsonify({"detail": "Only the owner can revoke permissions"}), 403
    
    # Validate that either user_id or group_id is provided, but not both
    if (data.user_id is None) == (data.group_id is None):
        return jsonify({"detail": "Either user_id or group_id must be provided, but not both"}), 400
    
    # Revoke permission
    if data.user_id:
        user = db.query(User).filter_by(id=data.user_id, deleted_at=None).first()
        if not user:
            return jsonify({"detail": "User not found"}), 404
        list_obj.revoke_permission(user=user)
    else:
        group = db.query(Group).filter_by(id=data.group_id, deleted_at=None).first()
        if not group:
            return jsonify({"detail": "Group not found"}), 404
        list_obj.revoke_permission(group=group)
    
    db.commit()
    
    return '', 204


@bp.route('/<uuid:list_id>/transfer-ownership', methods=['PUT'])
@require_auth
@require_list_permission(PermissionType.COLLABORATE)
def transfer_ownership(list_id: UUID):
    """Transfer ownership of a list."""
    data = request.get_json()
    if not data or 'user_id' not in data:
        return jsonify({"detail": "user_id is required"}), 400
    
    db = get_current_db()
    list_obj = g.list_obj
    current_user = g.current_user
    
    # Only owner can transfer ownership
    if list_obj.owner_id != current_user.id:
        return jsonify({"detail": "Only the owner can transfer ownership"}), 403
    
    # Verify new owner exists
    new_owner = db.query(User).filter_by(id=data['user_id'], deleted_at=None).first()
    if not new_owner:
        return jsonify({"detail": "User not found"}), 404
    
    # Can't transfer to self
    if new_owner.id == current_user.id:
        return jsonify({"detail": "Cannot transfer ownership to yourself"}), 400
    
    # Transfer ownership
    list_obj.owner_id = new_owner.id
    
    # Remove any existing permissions for the new owner
    existing_perm = db.query(ListPermission).filter_by(
        list_id=list_id,
        user_id=new_owner.id,
        deleted_at=None
    ).first()
    
    if existing_perm:
        existing_perm.soft_delete()
    
    db.commit()
    
    return jsonify({"detail": "Ownership transferred successfully"})
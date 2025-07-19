from flask import Blueprint, request, jsonify, g
from pydantic import ValidationError
from app.flask_deps import get_current_db, require_auth
from app.schemas.group import (
    GroupCreate, GroupUpdate, GroupResponse, GroupDetailResponse,
    GroupMemberInfo, GroupTransferOwnership, AddGroupMember
)
from app.schemas.user import UserResponse
from app.models.group import Group, GroupMember
from app.models.user import User
from app.services.permissions import require_group_permission

bp = Blueprint('groups', __name__)


@bp.route('', methods=['POST'])
@require_auth
def create_group():
    """Create a new group."""
    try:
        data = GroupCreate(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    current_user = g.current_user
    
    # Create group
    group = Group(
        name=data.name,
        owner_id=current_user.id
    )
    db.add(group)
    db.commit()
    db.refresh(group)
    
    response = GroupResponse.model_validate(group)
    response.is_owner = True
    response.is_member = True
    response.member_count = 0
    
    return jsonify(response.model_dump()), 201


@bp.route('', methods=['GET'])
@require_auth
def list_groups():
    """List groups the user belongs to."""
    db = get_current_db()
    current_user = g.current_user
    
    # Get groups where user is owner
    owned_groups = db.query(Group).filter_by(
        owner_id=current_user.id,
        deleted_at=None
    ).all()
    
    # Get groups where user is member
    memberships = db.query(GroupMember).filter_by(user_id=current_user.id).all()
    member_groups = []
    for membership in memberships:
        group = db.query(Group).filter_by(
            id=membership.group_id,
            deleted_at=None
        ).first()
        if group:
            member_groups.append(group)
    
    # Combine and deduplicate
    all_groups = list(set(owned_groups + member_groups))
    
    responses = []
    for group in all_groups:
        response = GroupResponse.model_validate(group)
        response.is_owner = group.owner_id == current_user.id
        response.is_member = True
        response.member_count = group.members.count()
        responses.append(response.model_dump())
    
    return jsonify(responses)


@bp.route('/<uuid:group_id>', methods=['GET'])
@require_auth
@require_group_permission("view")
def get_group(group_id):
    """Get group details."""
    db = get_current_db()
    current_user = g.current_user
    group = g.group_obj
    
    # Get members
    members = []
    
    # Add owner as a member
    owner = db.query(User).filter_by(id=group.owner_id).first()
    if owner:
        members.append(GroupMemberInfo(
            user_id=owner.id,
            username=owner.username,
            joined_at=group.created_at
        ))
    
    # Add other members
    for membership in group.members:
        user = db.query(User).filter_by(id=membership.user_id).first()
        if user:
            members.append(GroupMemberInfo(
                user_id=user.id,
                username=user.username,
                joined_at=membership.joined_at
            ))
    
    response = GroupDetailResponse.model_validate(group)
    response.is_owner = group.owner_id == current_user.id
    response.is_member = True
    response.member_count = len(members)
    response.members = [m.model_dump() for m in members]
    
    return jsonify(response.model_dump())


@bp.route('/<uuid:group_id>', methods=['PUT'])
@require_auth
@require_group_permission("view")
def update_group(group_id):
    """Update group information."""
    try:
        data = GroupUpdate(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    current_user = g.current_user
    group = g.group_obj
    
    # Update group
    if data.name is not None:
        group.name = data.name
    
    db.commit()
    db.refresh(group)
    
    response = GroupResponse.model_validate(group)
    response.is_owner = group.owner_id == current_user.id
    response.is_member = True
    response.member_count = group.members.count()
    
    return jsonify(response.model_dump())


@bp.route('/<uuid:group_id>', methods=['DELETE'])
@require_auth
@require_group_permission("delete")
def delete_group(group_id):
    """Delete a group."""
    db = get_current_db()
    group = g.group_obj
    
    group.soft_delete()
    db.commit()
    
    return '', 204


@bp.route('/<uuid:group_id>/members', methods=['POST'])
@require_auth
@require_group_permission("manage_members")
def add_group_member(group_id):
    """Add a member to the group."""
    try:
        data = AddGroupMember(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    group = g.group_obj
    
    # Check if user exists
    user = db.query(User).filter_by(id=data.user_id, deleted_at=None).first()
    if not user:
        return jsonify({"detail": "User not found"}), 404
    
    # Check if already a member
    if group.is_member(data.user_id) or group.owner_id == data.user_id:
        return jsonify({"detail": "User is already a member"}), 400
    
    # Add member
    group.add_member(data.user_id)
    db.commit()
    
    return jsonify({"message": "Member added successfully"}), 201


@bp.route('/<uuid:group_id>/members/<uuid:user_id>', methods=['DELETE'])
@require_auth
@require_group_permission("manage_members")
def remove_group_member(group_id, user_id):
    """Remove a member from the group."""
    db = get_current_db()
    current_user = g.current_user
    group = g.group_obj
    
    # Cannot remove owner
    if user_id == group.owner_id:
        return jsonify({"detail": "Cannot remove group owner"}), 400
    
    # Members can remove themselves, otherwise need to be owner
    if user_id != current_user.id and group.owner_id != current_user.id:
        return jsonify({"detail": "Only group owner can remove other members"}), 403
    
    if group.remove_member(user_id):
        db.commit()
        return '', 204
    else:
        return jsonify({"detail": "User is not a member"}), 404


@bp.route('/<uuid:group_id>/transfer-ownership', methods=['PUT'])
@require_auth
@require_group_permission("transfer_ownership")
def transfer_group_ownership(group_id):
    """Transfer group ownership."""
    try:
        data = GroupTransferOwnership(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    group = g.group_obj
    
    # Check if new owner exists
    new_owner = db.query(User).filter_by(id=data.new_owner_id, deleted_at=None).first()
    if not new_owner:
        return jsonify({"detail": "User not found"}), 404
    
    # Transfer ownership
    group.transfer_ownership(data.new_owner_id)
    db.commit()
    
    return jsonify({"message": "Ownership transferred successfully"})
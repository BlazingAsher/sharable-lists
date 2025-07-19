from flask import Blueprint, request, jsonify, g
from pydantic import ValidationError
from app.flask_deps import get_current_db, require_auth
from app.schemas.user import UserResponse, UserUpdate
from app.models.user import User

bp = Blueprint('users', __name__)


@bp.route('/me', methods=['GET'])
@require_auth
def get_current_user():
    """Get current user information."""
    current_user = g.current_user
    return jsonify(UserResponse.model_validate(current_user).model_dump())


@bp.route('/me', methods=['PUT'])
@require_auth
def update_current_user():
    """Update current user information."""
    try:
        data = UserUpdate(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    current_user = g.current_user
    
    # Update user fields
    if data.email is not None:
        current_user.email = data.email
    
    db.commit()
    db.refresh(current_user)
    
    return jsonify(UserResponse.model_validate(current_user).model_dump())


@bp.route('/search', methods=['GET'])
@require_auth
def search_users():
    """Search for users by username."""
    query = request.args.get('username', '')
    if not query:
        return jsonify({"detail": "Username query parameter required"}), 400
    
    db = get_current_db()
    
    # Search for users with matching username (case insensitive)
    users = db.query(User).filter(
        User.username.ilike(f"%{query}%"),
        User.deleted_at.is_(None)
    ).limit(10).all()
    
    return jsonify([
        UserResponse.model_validate(user).model_dump()
        for user in users
    ])
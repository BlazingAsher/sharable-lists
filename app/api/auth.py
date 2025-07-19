import asyncio
from flask import Blueprint, request, jsonify, g
from pydantic import ValidationError
from app.flask_deps import get_current_db, require_auth
from app.schemas.user import (
    OAuthLogin, OAuthLinkRequest, APIKeyCreate, 
    LoginResponse, UserResponse, TokenResponse, APIKeyResponse, APIKeyInfo
)
from app.services.auth import auth_service
from app.services.oauth import oauth_service

bp = Blueprint('auth', __name__)


@bp.route('/oauth/login', methods=['POST'])
def oauth_login():
    """Login or register via OAuth."""
    try:
        data = OAuthLogin(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    
    # Get username from request if provided (for new users)
    username = request.get_json().get('username')
    
    try:
        # Run async function in sync context
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        user, token = loop.run_until_complete(
            auth_service.authenticate_oauth(
                db, 
                data.provider, 
                data.token,
                username
            )
        )
        
        return jsonify(LoginResponse(
            user=UserResponse.model_validate(user),
            token=token
        ).model_dump())
    
    except Exception as e:
        return jsonify({"detail": str(e)}), 400


@bp.route('/oauth/link', methods=['POST'])
@require_auth
def link_oauth_provider():
    """Link an OAuth provider to existing account."""
    try:
        data = OAuthLinkRequest(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    current_user = g.current_user
    
    # Verify the OAuth token
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    user_info = loop.run_until_complete(
        oauth_service.verify_oauth_token(data.provider, data.token)
    )
    if not user_info:
        return jsonify({"detail": "Invalid OAuth token"}), 401
    
    try:
        oauth_link = auth_service.link_oauth_provider(
            db,
            current_user.id,
            data.provider,
            user_info["provider_user_id"]
        )
        
        return jsonify({"message": f"Successfully linked {data.provider.value} account"})
    
    except Exception as e:
        return jsonify({"detail": str(e)}), 400


@bp.route('/api-keys', methods=['POST'])
@require_auth
def create_api_key():
    """Create a new API key."""
    try:
        data = APIKeyCreate(**request.get_json())
    except ValidationError as e:
        return jsonify({"detail": "Invalid request data", "errors": e.errors()}), 400
    
    db = get_current_db()
    current_user = g.current_user
    
    api_key_response = auth_service.create_api_key(
        db,
        current_user.id,
        data.name
    )
    
    return jsonify(api_key_response.model_dump()), 201


@bp.route('/api-keys', methods=['GET'])
@require_auth
def list_api_keys():
    """List user's API keys."""
    db = get_current_db()
    current_user = g.current_user
    
    api_keys = current_user.api_keys.filter_by(deleted_at=None).all()
    
    return jsonify([
        APIKeyInfo(
            id=key.id,
            name=key.name,
            created_at=key.created_at,
            last_used_at=key.last_used_at
        ).model_dump()
        for key in api_keys
    ])


@bp.route('/api-keys/<uuid:key_id>', methods=['DELETE'])
@require_auth
def delete_api_key(key_id):
    """Delete an API key."""
    db = get_current_db()
    current_user = g.current_user
    
    if auth_service.delete_api_key(db, current_user.id, key_id):
        return '', 204
    else:
        return jsonify({"detail": "API key not found"}), 404


@bp.route('/logout', methods=['POST'])
@require_auth
def logout():
    """Logout endpoint (mainly for client-side token clearing)."""
    return jsonify({"message": "Successfully logged out"})
from functools import wraps
from typing import Optional, Callable
from flask import request, g, jsonify
from werkzeug.exceptions import Unauthorized, Forbidden
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.user import User
from app.services.auth import auth_service


def get_current_db() -> Session:
    """Get current database session."""
    if 'db' not in g:
        g.db = next(get_db())
    return g.db


def get_auth_token() -> Optional[str]:
    """Extract auth token from request headers."""
    auth_header = request.headers.get('Authorization')
    if auth_header and auth_header.startswith('Bearer '):
        return auth_header.split(' ', 1)[1]
    return None


def require_auth(f: Callable) -> Callable:
    """Decorator to require authentication."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        token = get_auth_token()
        if not token:
            return jsonify({"detail": "Missing authentication token"}), 401
        
        db = get_current_db()
        
        # Try JWT token first
        user = auth_service.get_current_user_from_token(db, token)
        
        # If not JWT, try API key
        if not user:
            user = auth_service.authenticate_api_key(db, token)
        
        if not user:
            return jsonify({"detail": "Invalid authentication credentials"}), 401
        
        g.current_user = user
        return f(*args, **kwargs)
    
    return decorated_function


def optional_auth(f: Callable) -> Callable:
    """Decorator for optional authentication."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        token = get_auth_token()
        if token:
            db = get_current_db()
            
            # Try JWT token first
            user = auth_service.get_current_user_from_token(db, token)
            
            # If not JWT, try API key
            if not user:
                user = auth_service.authenticate_api_key(db, token)
            
            g.current_user = user
        else:
            g.current_user = None
        
        return f(*args, **kwargs)
    
    return decorated_function


def close_db(error=None):
    """Close database session."""
    db = g.pop('db', None)
    if db is not None:
        db.close()
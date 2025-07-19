from typing import Optional, Tuple
from uuid import UUID
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import or_
from fastapi import HTTPException, status
from app.models.user import User, UserOAuthProvider, UserAPIKey, OAuthProvider
from app.schemas.user import UserCreate, TokenResponse, APIKeyResponse
from app.services.jwt import create_access_token, decode_access_token
from app.services.security import generate_api_key, hash_api_key, verify_api_key
from app.services.oauth import oauth_service
from app.config import get_config

config = get_config()


class AuthService:
    """Service for handling authentication."""
    
    async def authenticate_oauth(
        self, 
        db: Session, 
        provider: OAuthProvider, 
        token: str,
        username: Optional[str] = None
    ) -> Tuple[User, TokenResponse]:
        """Authenticate user via OAuth."""
        # Verify the OAuth token
        user_info = await oauth_service.verify_oauth_token(provider, token)
        if not user_info:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid OAuth token"
            )
        
        provider_user_id = user_info["provider_user_id"]
        email = user_info.get("email")
        
        # Check if OAuth provider is already linked
        oauth_link = db.query(UserOAuthProvider).filter_by(
            provider=provider,
            provider_user_id=provider_user_id
        ).first()
        
        if oauth_link:
            # Existing user
            user = oauth_link.user
            if user.deleted_at:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Account has been deleted"
                )
        else:
            # New user or linking new provider
            if username:
                # Check if username is taken
                existing_user = db.query(User).filter_by(username=username).first()
                if existing_user:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Username already taken"
                    )
                
                # Create new user
                user = User(username=username, email=email)
                db.add(user)
                db.flush()
            else:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Username required for new user"
                )
            
            # Link OAuth provider
            oauth_link = UserOAuthProvider(
                user_id=user.id,
                provider=provider,
                provider_user_id=provider_user_id
            )
            db.add(oauth_link)
        
        # Update email if provided and different
        if email and user.email != email:
            user.email = email
        
        db.commit()
        
        # Create JWT token
        access_token = create_access_token(
            data={"sub": str(user.id), "username": user.username}
        )
        
        return user, TokenResponse(
            access_token=access_token,
            expires_in=config.JWT_ACCESS_TOKEN_EXPIRES
        )
    
    def link_oauth_provider(
        self,
        db: Session,
        user_id: UUID,
        provider: OAuthProvider,
        provider_user_id: str
    ) -> UserOAuthProvider:
        """Link an OAuth provider to an existing user."""
        # Check if provider is already linked to another user
        existing_link = db.query(UserOAuthProvider).filter_by(
            provider=provider,
            provider_user_id=provider_user_id
        ).first()
        
        if existing_link:
            if existing_link.user_id == user_id:
                return existing_link
            else:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="OAuth account already linked to another user"
                )
        
        # Create new link
        oauth_link = UserOAuthProvider(
            user_id=user_id,
            provider=provider,
            provider_user_id=provider_user_id
        )
        db.add(oauth_link)
        db.commit()
        
        return oauth_link
    
    def create_api_key(
        self,
        db: Session,
        user_id: UUID,
        name: str
    ) -> APIKeyResponse:
        """Create a new API key for a user."""
        # Generate API key
        api_key = generate_api_key()
        key_hash = hash_api_key(api_key)
        
        # Create API key record
        api_key_record = UserAPIKey(
            user_id=user_id,
            key_hash=key_hash,
            name=name
        )
        db.add(api_key_record)
        db.commit()
        db.refresh(api_key_record)
        
        return APIKeyResponse(
            id=api_key_record.id,
            name=api_key_record.name,
            key=api_key,
            created_at=api_key_record.created_at
        )
    
    def authenticate_api_key(self, db: Session, api_key: str) -> Optional[User]:
        """Authenticate user via API key."""
        # Get all API keys (we need to check against hashes)
        api_keys = db.query(UserAPIKey).filter(
            UserAPIKey.deleted_at.is_(None)
        ).all()
        
        for key_record in api_keys:
            if verify_api_key(api_key, key_record.key_hash):
                # Update last used
                key_record.update_last_used()
                db.commit()
                
                # Return user if not deleted
                if not key_record.user.deleted_at:
                    return key_record.user
                break
        
        return None
    
    def get_current_user_from_token(self, db: Session, token: str) -> Optional[User]:
        """Get current user from JWT token."""
        payload = decode_access_token(token)
        if not payload:
            return None
        
        user_id = payload.get("sub")
        if not user_id:
            return None
        
        user = db.query(User).filter_by(
            id=user_id,
            deleted_at=None
        ).first()
        
        return user
    
    def delete_api_key(self, db: Session, user_id: UUID, key_id: UUID) -> bool:
        """Delete an API key."""
        api_key = db.query(UserAPIKey).filter_by(
            id=key_id,
            user_id=user_id,
            deleted_at=None
        ).first()
        
        if api_key:
            api_key.soft_delete()
            db.commit()
            return True
        
        return False


auth_service = AuthService()
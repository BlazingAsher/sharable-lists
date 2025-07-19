from typing import Optional, Dict, Any
import httpx
from jose import jwt, JWTError
from app.models.user import OAuthProvider
from app.config import get_config

config = get_config()


class OAuthService:
    """Service for handling OAuth authentication."""
    
    async def verify_google_token(self, token: str) -> Optional[Dict[str, Any]]:
        """Verify Google OAuth token and return user info."""
        try:
            # Google's token info endpoint
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"https://oauth2.googleapis.com/tokeninfo?id_token={token}"
                )
                
                if response.status_code != 200:
                    return None
                
                data = response.json()
                
                # Verify the token is for our app
                if data.get("aud") != config.GOOGLE_CLIENT_ID:
                    return None
                
                return {
                    "provider_user_id": data["sub"],
                    "email": data.get("email"),
                    "name": data.get("name"),
                    "picture": data.get("picture"),
                }
        except Exception:
            return None
    
    async def verify_apple_token(self, token: str) -> Optional[Dict[str, Any]]:
        """Verify Apple OAuth token and return user info."""
        try:
            # Apple's public keys endpoint
            async with httpx.AsyncClient() as client:
                response = await client.get("https://appleid.apple.com/auth/keys")
                if response.status_code != 200:
                    return None
                
                keys = response.json()["keys"]
                
                # Try to decode with each key
                for key in keys:
                    try:
                        # Decode without verification first to get the header
                        unverified = jwt.get_unverified_header(token)
                        
                        # Find the matching key
                        if key["kid"] == unverified["kid"]:
                            # Decode and verify the token
                            payload = jwt.decode(
                                token,
                                key,
                                algorithms=["RS256"],
                                audience=config.APPLE_CLIENT_ID,
                                issuer="https://appleid.apple.com"
                            )
                            
                            return {
                                "provider_user_id": payload["sub"],
                                "email": payload.get("email"),
                            }
                    except JWTError:
                        continue
                
                return None
        except Exception:
            return None
    
    async def verify_oauth_token(self, provider: OAuthProvider, token: str) -> Optional[Dict[str, Any]]:
        """Verify OAuth token based on provider."""
        if provider == OAuthProvider.GOOGLE:
            return await self.verify_google_token(token)
        elif provider == OAuthProvider.APPLE:
            return await self.verify_apple_token(token)
        else:
            return None


oauth_service = OAuthService()
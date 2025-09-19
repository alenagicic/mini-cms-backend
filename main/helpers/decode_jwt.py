import os
import jwt
from typing import Optional, Dict, Any
from jwt.exceptions import ExpiredSignatureError, InvalidTokenError

# --- JWT ENVIRONMENT VARIABLES ---
JWT_SECRET = os.environ.get("JWT_SECRET")
JWT_ALGORITHM = os.environ.get("JWT_ALGORITHM")

def get_authenticated_user_id(event: Dict[str, Any]) -> Optional[str]:
    """
    Extracts the session cookie from the event, validates the JWT, and returns the user's ID.
    
    Returns:
        The authenticated user's ID (str) if the token is valid, otherwise None.
    """
    headers = {k.lower(): v for k, v in event.get("headers", {}).items()}
    cookie_header = headers.get("cookie")
    if not cookie_header:
        print("Authentication failed: No cookie header found.")
        return None

    session_cookie = None
    cookies = cookie_header.split(";")
    for cookie in cookies:
        if "session=" in cookie.strip():
            session_cookie = cookie.split("=", 1)[1].strip()
            break
    
    if not session_cookie:
        print("Authentication failed: Session cookie not found.")
        return None

    if not JWT_SECRET or not JWT_ALGORITHM:
        raise ValueError("JWT environment variables are not set. Check your SAM template.")

    try:
        payload = jwt.decode(session_cookie.strip(), JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = payload.get("sub")
        
        if not user_id:
            print("Authentication failed: Invalid token payload (missing 'sub' claim).")
            return None
        
        return user_id

    except ExpiredSignatureError:
        print("Authentication failed: Token has expired.")
        return None
    except InvalidTokenError:
        print("Authentication failed: Invalid token.")
        return None
    except Exception as e:
        print(f"An unexpected error occurred during JWT validation: {e}")
        return None
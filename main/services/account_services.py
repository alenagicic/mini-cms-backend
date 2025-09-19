from pydantic import BaseModel, EmailStr, Field, ValidationError, field_validator
from datetime import datetime, timezone, timedelta
import bcrypt
import jwt
import os
import json
from adapters.dynamo.dynamodb import DynamoAdapter
from typing import Optional, Dict, Any
from jwt.exceptions import ExpiredSignatureError, InvalidTokenError
import random
import uuid
from boto3.dynamodb.conditions import Key

ACCOUNTS_TABLE_NAME = os.environ.get("ACCOUNTS_TABLE_NAME", "")
dynamo = DynamoAdapter(table_name=ACCOUNTS_TABLE_NAME, primary_key="userId")

class AccountModel(BaseModel):
    userId: Optional[str] = Field(default_factory=lambda: str(uuid.uuid4()))
    email: Optional[EmailStr] = None
    username: Optional[str] = None
    username_prefix: Optional[str] = None
    password: Optional[str] = None
    image: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    model_config = {
        "json_encoders": {
            datetime: lambda v: v.isoformat(),
        }
    }

    @field_validator("password", mode="before")
    @classmethod
    def hash_password(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        if not v.startswith("$2b$"):
            return bcrypt.hashpw(v.encode(), bcrypt.gensalt()).decode()
        return v

def generate_random_username():
    adjectives = ["happy", "sad", "big", "small", "brave", "gentle", "calm", "bright", "cozy", "eager", "fast", "fierce", "fresh", "kind", "lucky", "mighty", "peaceful", "proud", "quiet", "strong", "wise", "swift", "clever", "wild", "golden", "silent", "ancient", "glowing", "frozen", "sunny"]
    nouns = ["cat", "dog", "tree", "river", "mountain", "cloud", "sun", "moon", "star", "flower", "ocean", "forest", "city", "village", "story", "book", "dream", "journey", "whisper", "echo", "spirit", "beacon", "shadow", "stone", "melody", "knight", "dragon", "phoenix", "falcon", "ghost"]
    random_adjective = random.choice(adjectives)
    random_noun = random.choice(nouns)
    random_number = random.randint(10, 99)
    return f"{random_adjective}{random_noun}{random_number}"

def check_username_availability_on_gsi(username: str) -> bool:
    response = dynamo.query(
        IndexName="UsernameIndex",
        KeyConditionExpression=Key('username').eq(username)
    )
    return len(response.get('Items', [])) == 0

def createAccount(data: dict) -> Dict[str, Any]:
    if "password" not in data or "email" not in data:
        raise ValueError("Email and password required")

    existing_email_check = dynamo.query(
        IndexName="EmailIndex",
        KeyConditionExpression=Key('email').eq(data["email"])
    )
    if existing_email_check.get("Items"):
        raise ValueError("An account with this email already exists")

    username = generate_random_username()
    while not check_username_availability_on_gsi(username):
        username = generate_random_username()

    data["username"] = username
    data["username_prefix"] = username.lower()[:3]
    
    account = AccountModel(**data)
    
    dynamo.put_item(serialize_account(account))
    
    if account.userId is None:
        raise ValueError("userId is missing after account creation.")
    
    token = generate_jwt(account.userId)
    
    return {
        "message": "Account created and signed in",
        "userId": account.userId,
        "username": account.username,
        "token": token
    }

def signin_account(data: dict) -> Dict[str, Any]:
    if "email" not in data or "password" not in data:
        raise ValueError("Email and password required")

    response = dynamo.query(
        IndexName="EmailIndex",
        KeyConditionExpression=Key('email').eq(data["email"])
    )
    accounts = response.get('Items', [])
    if not accounts:
        raise ValueError("Invalid credentials")
    
    account = accounts[0]
    if not bcrypt.checkpw(data["password"].encode(), account["password"].encode()):
        raise ValueError("Invalid credentials")

    token = generate_jwt(account["userId"])
    
    response_data = {k: v for k, v in account.items() if k != "password"}

    return {
        "message": "Signed in",
        "user": response_data,
        "token": token
    }

def get_authenticated_user(user_id: str) -> Dict[str, Any]:
    """
    Retrieves user data using an authenticated user ID.
    """
    if not user_id:
        return {"message": "User ID is missing", "user": None}
 
    account = dynamo.get_item({"userId": user_id})
    if not account:
        return {"message": "Account not found for this session", "user": None}
 
    response_data = {k: v for k, v in account.items() if k != "password"}
 
    return {"message": "User authenticated", "user": response_data}

def signout_account() -> Dict[str, Any]:
    return {"message": "Signed out successfully"}

def serialize_account(account: AccountModel) -> dict:
    data = account.model_dump(by_alias=True)
    data["created_at"] = account.created_at.isoformat()
    data["updated_at"] = account.updated_at.isoformat()
    return data

def serviceGet(data: dict) -> Dict[str, Any]:
    if "userId" not in data:
        raise ValueError("Missing userId")

    account = dynamo.get_item({"userId": data["userId"]})
    if not account:
        raise ValueError("Account not found")

    response_data = {
        "userId": account.get("userId"),
        "username": account.get("username"),
        "email": account.get("email"),
        "image": account.get("image"),
        "created_at": account.get("created_at"),
        "updated_at": account.get("updated_at"),
    }
    
    return {"message": "Account retrieved successfully", "data": response_data}

def servicePut(data: dict) -> Dict[str, Any]:
    if "userId" not in data:
        raise ValueError("Missing userId")
    
    existing_account = dynamo.get_item({"userId": data["userId"]})
    if not existing_account:
        raise ValueError("Account not found")

    if "email" in data and data["email"] != existing_account.get("email"):
        existing_email_check = dynamo.query(
            IndexName="EmailIndex",
            KeyConditionExpression=Key('email').eq(data["email"])
        )
        if existing_email_check.get("Items"):
            raise ValueError("An account with this email already exists.")
    
    if "username" in data and data["username"] != existing_account.get("username"):
        new_username = data["username"].lower()
        data["username"] = new_username
        if not check_username_availability_on_gsi(new_username):
            raise ValueError("Username is already taken.")

    updated_data = existing_account.copy()
    updated_data.update(data)
    updated_data["updated_at"] = datetime.now(timezone.utc).isoformat()
    
    if "username" in updated_data:
        updated_data["username_prefix"] = updated_data["username"].lower()[:3]

    account = AccountModel(**updated_data)

    dynamo.put_item(serialize_account(account))
    
    return {"message": "Account updated", "data": serialize_account(account)}

def serviceDelete(data: dict) -> Dict[str, Any]:
    if "userId" not in data:
        raise ValueError("Missing userId")
    dynamo.delete_item({"userId": data["userId"]})
    return {"message": "Account deleted"}

def check_username_availability(username: str):
    if not username:
        raise ValueError("Username is required.")

    response = dynamo.query(
        IndexName="UsernameIndex",
        KeyConditionExpression="#username = :username_val",
        ExpressionAttributeNames={"#username": "username"},
        ExpressionAttributeValues={":username_val": username}
    )
    
    is_available = len(response.get("Items", [])) == 0
    
    return {
        "is_available": is_available,
        "message": "Username is available" if is_available else "Username is already taken"
    }

def lookup_on_username(username: str) -> Optional[dict]:
    if not username:
        raise ValueError("Username is required.")
        
    response = dynamo.query(
        IndexName="UsernameIndex",
        KeyConditionExpression="#username = :username_val",
        ExpressionAttributeNames={"#username": "username"},
        ExpressionAttributeValues={":username_val": username}
    )
    
    items = response.get("Items", [])
    if not items:
        return None
    
    return items[0]

def get_userId_from_username(username: str) -> Dict[str, Any]:
    if not username:
        raise ValueError("Username is required.")
    
    query_prefix = username.lower()[:3]

    response = dynamo.query(
        IndexName="UsernamePrefixIndex",
        KeyConditionExpression=Key('username_prefix').eq(query_prefix) & Key('username').begins_with(username.lower()),
        Limit=5
    )

    items = response.get('Items', [])
    
    users = [
        {"userId": item.get('userId', ''), "username": item.get('username', '')}
        for item in items
    ]
    
    return {"users": users}

JWT_SECRET = os.environ.get("JWT_SECRET")
JWT_ALGORITHM = os.environ.get("JWT_ALGORITHM")
JWT_EXP_DELTA_HOURS = os.environ.get("JWT_EXP_DELTA_HOURS")

def generate_jwt(user_id: str) -> str:
    if not JWT_SECRET:
        raise ValueError("JWT_SECRET environment variable is not set")
    if not JWT_ALGORITHM:
        raise ValueError("JWT_ALGORITHM environment variable is not set")
    if not JWT_EXP_DELTA_HOURS:
        raise ValueError("JWT_EXP_DELTA_HOURS environment variable is not set")

    try:
        jwt_exp_delta_hours_float = float(JWT_EXP_DELTA_HOURS)
    except (ValueError, TypeError):
        raise ValueError(f"Invalid value for JWT_EXP_DELTA_HOURS: '{JWT_EXP_DELTA_HOURS}'. It must be a number.")

    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=jwt_exp_delta_hours_float)).timestamp()),
    }
    
    token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
    return token
import json
import json
from typing import Dict, Any
from helpers.helpers import make_json_serializable

def bad_request_response(message: str) -> Dict[str, Any]:
    """Returns a 400 Bad Request error response."""
    return {
        "statusCode": 400,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
        },
        "body": json.dumps({"error": message}),
    }

def handle_success(data: Dict[str, Any], status_code: int = 200) -> Dict[str, Any]:
    """
    Handles a successful API response, including setting appropriate headers
    and handling tokens for cookies.
    """
    headers = {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Content-Type,Authorization,X-Amz-Date,X-Api-Key",
        "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS"
    }
    
    body = data.copy()
    if "token" in body:
        headers["Set-Cookie"] = f"session={body['token']}; SameSite=None; Secure; Path=/; Max-Age=3600"
        del body["token"]
        
    return {
        "statusCode": status_code,
        "headers": headers,
        "body": json.dumps(make_json_serializable(body)),
    }

def handle_error(message: str, status_code: int) -> Dict[str, Any]:
    """
    Handles an API error response with a consistent format and headers.
    """
    headers = {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Content-Type,Authorization,X-Amz-Date,X-Api-Key",
        "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS"
    }
    return {
        "statusCode": status_code,
        "headers": headers,
        "body": json.dumps({"error": message})
    }

def handle_pagination_response(result: Dict[str, Any]) -> Dict[str, Any]:
    """
    Formats a response for paginated data, including a last_evaluated_key.
    """
    if "error" in result:
        return handle_error(result["error"], 500)
    
    body = {
        "data": result.get("data", []),
        "articles": result.get("articles", [])
    }
    
    if "last_evaluated_key" in result:
        body["last_evaluated_key"] = result["last_evaluated_key"]
    
    return handle_success(body, 200)
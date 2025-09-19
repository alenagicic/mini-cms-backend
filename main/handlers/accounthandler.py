import json
from typing import Dict, Any
from pydantic import ValidationError
from helpers.decode_jwt import get_authenticated_user_id
from responses.return_types import handle_success, handle_error
from services.account_services import (
    createAccount,
    signin_account,
    signout_account,
    get_authenticated_user,
    servicePut,
    check_username_availability,
    lookup_on_username,
    get_userId_from_username,
    serviceGet,
    serviceDelete
)

def accounthandler(event: Dict[str, Any], context=None):
    http_method = event.get("httpMethod", "GET")
    resource = event.get("resource", "")
    path_params = event.get("pathParameters") or {}
    query_string = event.get("queryStringParameters") or {}
    body = event.get("body")

    try:
        parsed_body = json.loads(body) if body else {}

        if http_method == "POST":
            if resource == "/account/signin":
                result = signin_account(parsed_body)
                return handle_success(result)
            elif resource == "/account/signup":
                result = createAccount(parsed_body)
                return handle_success(result, 201)
            elif resource == "/account/signout":
                result = signout_account()
                response = handle_success(result)
                response["headers"]["Set-Cookie"] = "session=; Expires=Thu, 01 Jan 1970 00:00:00 GMT; Max-Age=0; Path=/; Secure; SameSite=None"
                return response

        elif http_method == "GET":
            if resource == "/account":
                user_id = query_string.get("userId")
                if not user_id:
                    return handle_error("Missing userId query parameter", 400)
                result = serviceGet({"userId": user_id})
                return handle_success(result)
            elif resource == "/account/checkusername/{username}":
                username = path_params.get("username", "")
                result = check_username_availability(username)
                return handle_success(result)
            elif resource == "/account/lookupid/{user_id}":
                username = path_params.get("user_id", "")
                result = lookup_on_username(username)
                return handle_success(result, 200) if result else handle_error("User not found", 404)
            elif resource == "/account/checkusername/{username}/returnid":
                username = path_params.get("username", "")
                result = get_userId_from_username(username)
                return handle_success(result)

        authenticated_user_id = get_authenticated_user_id(event)
        if not authenticated_user_id:
            return handle_error("Unauthorized", 401)
 
        # Route: GET /account/checkuser
        if resource == "/account/checkuser" and http_method == "GET":
            result = get_authenticated_user(authenticated_user_id)
            return handle_success(result)

        # Route: PUT /account
        if resource == "/account" and http_method == "PUT":
            requested_user_id = parsed_body.get("userId")
            if not requested_user_id or requested_user_id != authenticated_user_id:
                return handle_error("Forbidden: You can only update your own account", 403)
            
            result = servicePut(parsed_body)
            return handle_success(result)

        # Route: DELETE /account
        if resource == "/account" and http_method == "DELETE":
            requested_user_id = parsed_body.get("userId")
            if not requested_user_id or requested_user_id != authenticated_user_id:
                return handle_error("Forbidden: You can only delete your own account", 403)
            
            result = serviceDelete(parsed_body)
            return handle_success(result, 204)

        return handle_error(f"Method {http_method} for resource {resource} not allowed", 405)

    except json.JSONDecodeError:
        return handle_error("Invalid JSON in request body", 400)
    except ValidationError as e:
        return handle_error(f"Validation error: {e.errors()}", 400)
    except ValueError as e:
        error_message = str(e)
        if "already exists" in error_message or "taken" in error_message:
            return handle_error(error_message, 409)
        elif "Invalid credentials" in error_message:
            return handle_error(error_message, 401)
        elif "not found" in error_message:
            return handle_error(error_message, 404)
        else:
            return handle_error(error_message, 400)
    except Exception as e:
        return handle_error(f"An unexpected internal server error occurred: {str(e)}", 500)


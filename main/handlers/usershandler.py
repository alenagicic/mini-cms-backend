import json
from typing import Dict, Any
from helpers.decode_jwt import get_authenticated_user_id

from responses.return_types import (
    handle_success,
    handle_error,
    handle_pagination_response,
    bad_request_response
)

from services.user_services import (
    _create_notification,
    _get_user_notifications,
    _mark_notification_as_read
)

def usershandler(event: Dict[str, Any], context=None):

    try:
        http_method = event.get("httpMethod")
        resource = event.get("resource", "")
        path_params = event.get("pathParameters") or {}
        body = event.get("body")
        data = json.loads(body) if body else {}
        query_params = event.get("queryStringParameters") or {}

        authenticated_user_id = get_authenticated_user_id(event)
        if not authenticated_user_id:
            return handle_error("Unauthorized", 401)

        # ROUTES FOR NOTIFICATIONS
        if resource == "/users/{user_id}/notifications":
            user_id = path_params.get("user_id")
            if not user_id:
                return bad_request_response("Missing user_id")
            
            if authenticated_user_id != user_id:
                return handle_error("Forbidden: You can only access your own resources.", 403)

            if http_method == "GET":
                last_known_key_str = query_params.get("last_known_key")
                last_known_key = None
                if last_known_key_str:
                    try:
                        last_known_key = json.loads(last_known_key_str)
                    except json.JSONDecodeError:
                        return bad_request_response("Invalid 'last_known_key' format. It must be a valid JSON string.")
                result = _get_user_notifications(user_id=user_id, last_known_key=last_known_key)
                return handle_pagination_response(result)

            elif http_method == "POST":
                if "message" not in data:
                    return bad_request_response("Missing 'message' in request body")
                result = _create_notification(
                    user_id=user_id,
                    message=data.get("message", ""),
                    article_id=data.get("article_id", ""),
                    comment_id=data.get("comment_id", "")
                )
                return handle_success(result, 201)

        if resource == "/users/{user_id}/notifications/{notification_sk}" and http_method == "PUT":
            user_id = path_params.get("user_id")
            notification_sk = path_params.get("notification_sk")
            if not user_id or not notification_sk:
                return bad_request_response("Missing user_id or notification_sk")
            
            if authenticated_user_id != user_id:
                return handle_error("Forbidden: You can only access your own resources.", 403)
            
            return handle_success(_mark_notification_as_read(user_id, notification_sk))

        return handle_error("Not Found", 404)

    except json.JSONDecodeError:
        return handle_error("Invalid JSON in request body", 400)
    except Exception as e:
        print(e)
        return handle_error(str(e), 500)
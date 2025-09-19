import json
from typing import Dict, Any
from urllib.parse import unquote
from helpers.decode_jwt import get_authenticated_user_id
from services.article_services import (
    _get_article,
    _create_article,
    _update_article,
    _delete_article,
    _add_comment,
    _get_comment,
    _update_comment,
    _delete_comment,
    _get_all_articles,
    _get_comments_by_article,
    _get_latest_comment,
    _return_presigned_upload_bucket,
    get_tag_suggestions_by_prefix,
    _get_articles_by_author,
)
from responses.return_types import (
    handle_success,
    handle_error,
    handle_pagination_response,
    bad_request_response,
)

def articleshandler(event: Dict[str, Any], context=None):
    try:
        http_method = event.get("httpMethod")
        resource = event.get("resource", "")
        path_params = event.get("pathParameters") or {}
        body = event.get("body")
        data = json.loads(body) if body else {}
        query_params = event.get("queryStringParameters") or {}

        # Route: GET /articles
        if resource == "/articles" and http_method == "GET":
            page_size = int(query_params.get("pageSize", 10))
            last_evaluated_key_str = query_params.get("lastEvaluatedKey")
            last_evaluated_key = json.loads(last_evaluated_key_str) if last_evaluated_key_str else None
            tag = query_params.get("tag")
            partial_match = query_params.get("partial", "false").lower() == "true"
            result = _get_all_articles(
                page_size=page_size,
                last_evaluated_key=last_evaluated_key,
                tag=tag,
                partial_match=partial_match,
            )
            return handle_pagination_response(result)

        # Route: GET /articles/{article_id}
        if resource == "/articles/{article_id}" and http_method == "GET":
            article_id = path_params.get("article_id")
            if not article_id:
                return bad_request_response("Missing article_id")
            result = _get_article(article_id)
            return handle_success(result)

        # Route: GET /articles/byauthor
        if resource == "/articles/byauthor" and http_method == "GET":
            author_id = query_params.get("author_id")
            if not author_id:
                return bad_request_response("Missing author_id in query string parameters")
            last_evaluated_key_str = query_params.get("last_evaluated_key")
            last_evaluated_key = None
            if last_evaluated_key_str:
                try:
                    decoded_key = unquote(last_evaluated_key_str)
                    last_evaluated_key = json.loads(decoded_key)
                except (json.JSONDecodeError, TypeError):
                    return bad_request_response("Invalid format for last_evaluated_key.")
            articles_result = _get_articles_by_author(author_id, last_evaluated_key)
            return handle_pagination_response(articles_result)

        # Route: GET /articles/{article_id}/comment/latest
        if resource == "/articles/{article_id}/comment/latest" and http_method == "GET":
            article_id = path_params.get("article_id")
            if not article_id:
                return bad_request_response("Missing article_id")
            return handle_success(_get_latest_comment(article_id))

        # Route: GET /articles/{article_id}/comment
        if resource == "/articles/{article_id}/comment" and http_method == "GET":
            article_id = path_params.get("article_id")
            if not article_id:
                return bad_request_response("Missing article_id")
            return handle_success(_get_comments_by_article({"article_id": article_id}))

        # Route: GET PRESIGNED URL FOR IMAGE UPLOAD
        if resource == "/articles/presignedurl" and http_method == "GET":
            return _return_presigned_upload_bucket(event)

        # Route: GET TAG SUGGESTIONS
        if resource == "/articles/tags/suggestions" and http_method == "GET":
            tag_prefix = query_params.get("prefix")
            limit = int(query_params.get("limit", 5))
            if not tag_prefix:
                return bad_request_response("Missing tag prefix for suggestions")
            tags = get_tag_suggestions_by_prefix(tag_prefix=tag_prefix, limit=limit)
            return handle_success({"tags": tags})

        authenticated_user_id = get_authenticated_user_id(event)
        if not authenticated_user_id:
            return handle_error("Unauthorized", 401)
        
        # Route: POST /articles
        if resource == "/articles" and http_method == "POST":
            return handle_success(_create_article(data), 201)

        # Route: PUT /articles/{article_id}
        if resource == "/articles/{article_id}" and http_method == "PUT":
            article_id = path_params.get("article_id")
            if not article_id:
                return bad_request_response("Missing article_id")

            data["article_id"] = article_id
            return handle_success(_update_article(data))

        # Route: DELETE /articles/{article_id}
        if resource == "/articles/{article_id}" and http_method == "DELETE":
            article_id = path_params.get("article_id")
            if not article_id:
                return bad_request_response("Missing article_id")

            article = _get_article(article_id)
            if not article or article.get("author_id") != authenticated_user_id:
                return handle_error("Forbidden: You can only delete your own articles", 403)

            data["article_id"] = article_id
            data["author_id"] = authenticated_user_id
            return handle_success(_delete_article(data), 204)

        # Route: POST /articles/{article_id}/comment
        if resource == "/articles/{article_id}/comment" and http_method == "POST":
            article_id = path_params.get("article_id")
            if not article_id:
                return bad_request_response("Missing article_id")

            data["article_id"] = article_id
            data["author_id"] = authenticated_user_id
            return handle_success(_add_comment(data), 201)

        # Route: GET/PUT/DELETE /articles/{article_id}/comment/{comment_id}
        if resource == "/articles/{article_id}/comment/{comment_id}":
            article_id = path_params.get("article_id")
            comment_id = path_params.get("comment_id")
            if not article_id or not comment_id:
                return bad_request_response("Missing article_id or comment_id")
            data["article_id"] = article_id
            data["comment_id"] = comment_id

            if http_method == "GET":
                return handle_success(_get_comment(data))
            
            elif http_method == "PUT":
                
                return handle_success(_update_comment(data))
            
            elif http_method == "DELETE":
                comment = _get_comment(data)
                if not comment or comment.get("author_id") != authenticated_user_id:
                    return handle_error("Forbidden: You can only delete your own comments", 403)
                
                data["author_id"] = authenticated_user_id
                return handle_success(_delete_comment(data), 204)

        return handle_error("Endpoint not found", 404)

    except json.JSONDecodeError:
        return handle_error("Invalid JSON in request body", 400)
    except Exception as e:
        print(e)
        return handle_error(str(e), 500)
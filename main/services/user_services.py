import uuid
import boto3
import os
from typing import Optional, Dict, Any
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
import urllib.parse

from adapters.dynamo.dynamodb import DynamoAdapter

ARTICLES_COMMENTS_TABLE_NAME = os.environ.get("ARTICLES_COMMENTS_TABLE_NAME", "")
dynamo = DynamoAdapter(table_name=ARTICLES_COMMENTS_TABLE_NAME, primary_key="PK", sort_key="SK")

s3 = boto3.client('s3')

BUCKET_NAME = os.environ.get("IMAGE_UPLOAD_BUCKET_NAME", "")
REGION = os.environ.get("AWS_REGION", "eu-north-1")

# ----------------- NOTIFICATION METHODS ---------------#

def _create_notification(user_id: str, message: str, article_id: Optional[str] = None, comment_id: Optional[str] = None):
    """
    Creates a new notification item, now including an optional comment_id.
    
    Args:
        user_id (str): The ID of the user to notify.
        message (str): The primary message content of the notification.
        article_id (str, optional): The ID of the article the notification is related to.
        comment_id (str, optional): The ID of the specific comment.
    """
    if not user_id or not message:
        return {"status": 400, "error": "User ID and message are required."}

    notification_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    
    pk = f"USER#{user_id}"
    sk = f"NOTIFICATION#{now}#{notification_id}"
    
    notification_item = {
        "PK": pk,
        "SK": sk,
        "notification_id": notification_id,
        "user_id": user_id,
        "message": message,
        "status": "UNREAD",
        "created_at": now,
        "updated_at": now,
    }

    if article_id:
        notification_item["article_id"] = article_id
    if comment_id:
        notification_item["comment_id"] = comment_id

    try:
        dynamo.put_item(notification_item)
        return {"status": 201, "message": "Notification created successfully.", "data": notification_item}
    except Exception as e:
        print(f"Error creating notification: {e}")
        return {"status": 500, "error": str(e)}

def _mark_notification_as_read(user_id: str, notification_sk: str):
    """
    Updates the status of a specific notification to 'READ'.
    Requires both the user's PK and the notification's full SK.
    """
    if not user_id or not notification_sk:
        return {"status": 400, "error": "User ID and notification SK are required."}

    decoded_sk = urllib.parse.unquote(notification_sk)

    pk = f"USER#{user_id}"
    key = {"PK": pk, "SK": decoded_sk}

    try:
        dynamo.update_item(
            key_data=key,
            update_expression="SET #status = :read, updated_at = :updated_at",
            expression_attribute_names={
                "#status": "status"
            },
            expression_attribute_values={
                ":read": "READ",
                ":updated_at": datetime.now(timezone.utc).isoformat()
            }
        )
        return {"status": 200, "message": "Notification marked as read."}
    except Exception as e:
        print(f"Error updating notification: {e}")
        return {"status": 500, "error": str(e)}

def _get_user_notifications(user_id: str, last_known_key: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Retrieves the last 10 notifications for a given user, sorted by creation date (newest first).

    Args:
        user_id (str): The ID of the user whose notifications to fetch.
        last_known_key (dict, optional): The ExclusiveStartKey from the previous query
                                         to paginate through results. Defaults to None.

    Returns:
        A dictionary containing the status and the list of notifications,
        or an error message if the query fails. The dictionary also includes
        the last evaluated key for pagination.
    """
    if not user_id:
        return {"status": 400, "error": "User ID is required."}

    pk = f"USER#{user_id}"
    query_params = {
        'KeyConditionExpression': Key('PK').eq(pk),
        'Limit': 10,
        'ScanIndexForward': False
    }

    if last_known_key:
        query_params['ExclusiveStartKey'] = last_known_key

    try:
        response = dynamo.table.query(**query_params)
        notifications = response.get("Items", [])
        last_evaluated_key = response.get("LastEvaluatedKey")

        return {
            "status": 200,
            "data": notifications,
            "last_evaluated_key": last_evaluated_key
        }
    except Exception as e:
        print(f"Error fetching notifications for user {user_id}: {e}")
        return {"status": 500, "error": str(e)}

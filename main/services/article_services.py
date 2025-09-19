import uuid
import boto3
import os
import json
from pydantic import BaseModel, ValidationError
from typing import List, Optional, Tuple, Dict, Any
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key, Attr
from botocore.exceptions import ClientError

from adapters.dynamo.dynamodb import DynamoAdapter

ARTICLES_COMMENTS_TABLE_NAME = os.environ.get("ARTICLES_COMMENTS_TABLE_NAME", "")
dynamo = DynamoAdapter(table_name=ARTICLES_COMMENTS_TABLE_NAME, primary_key="PK", sort_key="SK")

s3 = boto3.client('s3')

BUCKET_NAME = os.environ.get("IMAGE_UPLOAD_BUCKET_NAME", "")
REGION = os.environ.get("AWS_REGION", "eu-north-1")

# ------------------ MODELS ------------------ #

class CommentModel(BaseModel):
    PK: str
    SK: str

    comment_id: str
    user_id: Optional[str] = None
    author_primary_id: Optional[str] = None
    content: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    parent_comment_id: Optional[str] = None
    children: Optional[List["CommentModel"]] = []

    upvote: Optional[int] = 0
    downvote: Optional[int] = 0
    image: Optional[str] = None 


    class Config:
        arbitrary_types_allowed = True
        extra = "ignore" 

CommentModel.model_rebuild()

class ArticleModel(BaseModel):
    PK: str = "ARTICLE"
    SK: str

    id: Optional[str] = None
    article_id: str 

    TagPK: Optional[str] = None
    TagSearchPK: Optional[str] = None
    TagSearchSK: Optional[str] = None
    
    GSIAuthorPK: Optional[str] = None
    GSIAuthorSK: Optional[str] = None

    heading: str 
    content: str 
    description: str
    tags: Optional[List[str]] = []
    image_links: Optional[List[str]] = []
    author_id: str 
    author_img: Optional[str] = None
    author_primary_id: Optional[str] = None
    published: Optional[bool] = False
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    upvote: Optional[int] = 0
    downvote: Optional[int] = 0
    amountcomment: Optional[int] = 0 

    class Config:
        arbitrary_types_allowed = True
        extra = "ignore" 

def validate_article_data(incoming_data: dict) -> Tuple[Optional[ArticleModel], Optional[str]]:
    try:
        if not incoming_data.get("heading"):
            return None, "Heading is required."
        if not incoming_data.get("content"):
            return None, "Content is required."
        if not incoming_data.get("author_id"):
            return None, "Author ID is required."

        article = ArticleModel(**incoming_data)
        return article, None
    except ValidationError as e:
        return None, e.json()
    except Exception as e:
        return None, str(e)

# ------------------ ARTICLE METHODS ------------------ #

def _get_article(article_id: str) -> dict[str, Any]:
    """Retrieves a single article by its article_id."""
    try:
        response = dynamo.table.query(
            KeyConditionExpression=Key("PK").eq("ARTICLE") & Key("SK").begins_with(f"ARTICLE#"),
            FilterExpression=Attr("article_id").eq(article_id)
        )
        items = response.get("Items", [])
        article_data = next((a for a in items if a.get("article_id") == article_id), None)

        if not article_data:
            return {"error": "No article data"}

        article_data["upvote"] = int(article_data.get("upvote", 0))
        article_data["downvote"] = int(article_data.get("downvote", 0))
        article_data["amountcomment"] = int(article_data.get("amountcomment", 0))

        if "description" not in article_data:
            article_data["description"] = "" 

        return {"data": article_data}

    except Exception as e:
        print(f"Error in _get_article: {e}")
        return {"error": str(e)}

def _create_article(data: dict) -> dict[str, Any]:
    """
    Creates a new article and associated tag entries, populating all GSIs.
    """
    try:
        article_id = data.get("article_id") or str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()

        pk = "ARTICLE"
        sk = f"ARTICLE#{now}#{article_id}"
        
        article_data_for_validation = {
            **data,
            "article_id": article_id,
            "PK": pk,
            "SK": sk,
            "created_at": now,
            "updated_at": now,
            "published": data.get("published", False),
            "upvote": data.get("upvote", 0),
            "downvote": data.get("downvote", 0),
            "amountcomment": data.get("amountcomment", 0),
            "GSIAuthorPK": data.get("author_primary_id"), 
            "GSIAuthorSK": sk, 
            "description": data.get("description", ""),
            "author_primary_id": data.get("author_primary_id"),
        }

        article, error = validate_article_data(article_data_for_validation)
        if error or article is None:
            return {"error": error or "Invalid article data"}

        with dynamo.batch_writer() as batch:
            batch.put_item(Item=article.model_dump(exclude_none=True))
            unique_tags = set(article.tags or [])

            for tag in unique_tags:
                tag_name = tag.strip().lower()
                if not tag_name:
                    continue
                
                tag_item = {
                    "PK": f"TAG#{tag_name}",
                    "SK": sk,
                    "TagPK": f"TAG#{tag_name}",
                    "TagSearchPK": "ALL_TAGS",
                    "TagSearchSK": f"{tag_name}#{sk}",
                    "article_id": article.article_id,
                    "created_at": article.created_at,
                    "heading": article.heading,
                    "author_id": article.author_id,
                    "upvote": article.upvote,
                    "downvote": article.downvote,
                    "amountcomment": article.amountcomment,
                    "tags": article.tags,
                    "image_links": article.image_links,
                    "content": article.content,
                    "description": article.description,
                    "author_img": article.author_img,
                }
                
                batch.put_item(Item=tag_item)

        return article.model_dump(exclude_none=True)
        
    except Exception as e:
        print(f"Error creating article: {e}")
        return {"error": str(e)}

def _update_article(data: dict) -> dict[str, Any]:
    """
    Updates an existing article's upvote/downvote/amountcomment counts and
    ensures all associated tag items are also updated for consistency.
    """
    article_id = data.get("article_id")
    if not article_id:
        return {"error": "Missing article_id for update"}

    try:
        response = dynamo.table.query(
            KeyConditionExpression=Key("PK").eq("ARTICLE") & Key("SK").begins_with("ARTICLE#"),
            FilterExpression=Attr("article_id").eq(article_id)
        )
        items = response.get("Items", [])
        article_item = next((item for item in items if item.get("article_id") == article_id), None)

        if not article_item:
            return {"status": 404, "message": "Article not found"}

        main_pk = article_item["PK"]
        article_sk = article_item["SK"]

        current_upvote = int(article_item.get("upvote", 0))
        current_downvote = int(article_item.get("downvote", 0))
        current_amountcomment = int(article_item.get("amountcomment", 0))
        
        update_expression_parts = ["SET updated_at = :updated_at"]
        expression_attribute_values: Dict[str, Any] = {
            ":updated_at": datetime.now(timezone.utc).isoformat()
        }
        expression_attribute_names = {}
        
        if "upvote" in data:
            change = data["upvote"]
            update_expression_parts.append("#upvote = :new_upvote")
            expression_attribute_values[":new_upvote"] = current_upvote + change
            expression_attribute_names["#upvote"] = "upvote"

        if "downvote" in data:
            change = data["downvote"]
            update_expression_parts.append("#downvote = :new_downvote")
            expression_attribute_values[":new_downvote"] = current_downvote + change
            expression_attribute_names["#downvote"] = "downvote"

        if "amountcomment" in data:
            change = data["amountcomment"]
            update_expression_parts.append("#amountcomment = :new_amountcomment")
            expression_attribute_values[":new_amountcomment"] = current_amountcomment + change
            expression_attribute_names["#amountcomment"] = "amountcomment"
        # ----------------------------
        
        update_expression = ", ".join(update_expression_parts)
        
        dynamo.update_item(
            key_data={"PK": main_pk, "SK": article_sk},
            update_expression=update_expression,
            expression_attribute_values=expression_attribute_values,
            expression_attribute_names=expression_attribute_names
        )

        if 'tags' in article_item and article_item['tags']:
            for tag in article_item['tags']:
                tag_name = tag.lower()
                dynamo.update_item(
                    key_data={"PK": f"TAG#{tag_name}", "SK": article_sk},
                    update_expression=update_expression,
                    expression_attribute_values=expression_attribute_values,
                    expression_attribute_names=expression_attribute_names
                )
        
        updated_response = dynamo.get_item(key_data={"PK": main_pk, "SK": article_sk})

        return {
            "data": updated_response
        }

    except Exception as e:
        print(f"Error in _update_article: {e}")
        return {"error": str(e)}

def _delete_article(data: dict) -> dict[str, Any]:
    """Deletes an article, its associated tag entries (for both GSIs), and all its comments."""
    article_id = data.get("article_id")
    if not article_id:
        return {"error": "Missing article_id for delete"}

    try:
        response = dynamo.table.query(
            KeyConditionExpression=Key("PK").eq("ARTICLE") & Key("SK").begins_with(f"ARTICLE#"),
            FilterExpression=Attr("article_id").eq(article_id)
        )
        items = response.get("Items", [])
        main_article_item = next((item for item in items if item.get("article_id") == article_id), None)

        if not main_article_item:
            return {"error": "Article not found"}

        with dynamo.batch_writer() as batch:
            batch.delete_item(Key={"PK": main_article_item["PK"], "SK": main_article_item["SK"]})

            if 'tags' in main_article_item and main_article_item['tags']:
                article_sk = main_article_item["SK"]
                for tag in main_article_item['tags']:
                    tag_name = tag.lower()

                    batch.delete_item(Key={"PK": f"TAG#{tag_name}", "SK": article_sk})

                    batch.delete_item(Key={"PK": f"ARTICLE#{article_id}", "SK": f"{tag_name}#{article_sk}"})

            comment_pk = f"ARTICLE#{article_id}"
            comment_response = dynamo.table.query(KeyConditionExpression=Key("PK").eq(comment_pk))
            comments_to_delete = comment_response.get("Items", [])
            for comment_item in comments_to_delete:
                batch.delete_item(Key={"PK": comment_item["PK"], "SK": comment_item["SK"]})

        return {"data": "Article, associated tags, and comments deleted"}
    except Exception as e:
        print(f"Error in _delete_article: {e}")
        return {"error": str(e)}

def _get_all_articles(
    page_size: int = 10,
    last_evaluated_key: Optional[dict] = None,
    tag: Optional[str] = None,
    partial_match: bool = False
) -> Dict[str, Any]:
    query_params: Dict[str, Any] = {
        "Limit": page_size,
        "ScanIndexForward": False,
    }

    if last_evaluated_key:
        query_params["ExclusiveStartKey"] = last_evaluated_key

    if tag:
        if partial_match:
            query_params["IndexName"] = "TagSearchGSI"
            query_params["KeyConditionExpression"] = (
                Key("TagSearchPK").eq("ALL_TAGS") &
                Key("TagSearchSK").begins_with(f"{tag.lower()}")
            )
        else:
            query_params["IndexName"] = "ArticleTagsGSI"
            query_params["KeyConditionExpression"] = Key("TagPK").eq(f"TAG#{tag.lower()}")
    else:
        query_params["KeyConditionExpression"] = Key("PK").eq("ARTICLE") & Key("SK").begins_with("ARTICLE#")

    try:
        response = dynamo.table.query(**query_params)
        articles = response.get("Items", [])
        
        processed_articles = []
        for article_item in articles:
            article_item["upvote"] = int(article_item.get("upvote", 0))
            article_item["downvote"] = int(article_item.get("downvote", 0))
            article_item["amountcomment"] = int(article_item.get("amountcomment", 0))
            processed_articles.append(article_item)

        return {
            "articles": processed_articles,
            "last_evaluated_key": response.get("LastEvaluatedKey")
        }

    except Exception as e:
        raise RuntimeError(f"Error retrieving articles: {e}")

def get_tag_suggestions_by_prefix(tag_prefix: str, limit: int = 5) -> List[str]:
    """
    Fetches a list of unique tags that begin with a specified prefix for autocomplete.
    This function now uses the global 'dynamo' adapter instance.
    
    Args:
        tag_prefix (str): The prefix of the tag to search for (e.g., "pyth").
        limit (int): The maximum number of UNIQUE tag suggestions to return.
    
    Returns:
        A list of unique tag names that match the prefix, sorted alphabetically.
        Returns an empty list on error or if no tags match.
    """
    if not isinstance(tag_prefix, str) or not tag_prefix.strip():
        print("Error: Tag prefix must be a non-empty string.")
        return []

    prefix_for_query = tag_prefix.strip().lower()
    
    unique_tags = set()
    last_evaluated_key: Optional[Dict[str, Any]] = None

    try:
        while len(unique_tags) < limit:
            query_params = {
                "IndexName": "TagSearchGSI",
                "KeyConditionExpression": (
                    Key('TagSearchPK').eq('ALL_TAGS') & Key('TagSearchSK').begins_with(prefix_for_query)
                ),
                "ProjectionExpression": "TagSearchSK",
                "Limit": limit 
            }

            if last_evaluated_key:
                query_params["ExclusiveStartKey"] = last_evaluated_key

            response = dynamo.table.query(**query_params)
            
            for item in response.get("Items", []):
                gsi_sort_key = item.get("TagSearchSK")
                if gsi_sort_key:
                    tag_name = gsi_sort_key.split('#', 1)[0]
                    unique_tags.add(tag_name)
                
                if len(unique_tags) >= limit:
                    break

            last_evaluated_key = response.get("LastEvaluatedKey")
            if not last_evaluated_key:
                break

        sorted_tags = sorted(list(unique_tags))
        return sorted_tags[:limit]

    except ClientError as e:
        print(f"DynamoDB ClientError fetching tag suggestions for prefix '{tag_prefix}': {e.response['Error']['Message']}")
        return []
    except Exception as e:
        print(f"Error fetching tag suggestions for prefix '{tag_prefix}': {str(e)}")
        return []

def _get_articles_by_author(
    author_id: str, last_evaluated_key: Optional[Dict[str, Any]] = None
) -> dict[str, Any]:
    query_params = {
        'IndexName': 'AuthorArticlesGSI',
        'KeyConditionExpression': Key('GSIAuthorPK').eq(author_id) & Key('GSIAuthorSK').begins_with('ARTICLE#'),
        'ProjectionExpression': 'PK, SK',
        'Limit': 10,
        'ScanIndexForward': False
    }

    if last_evaluated_key:
        query_params['ExclusiveStartKey'] = last_evaluated_key
    
    try:
        response = dynamo.table.query(**query_params)
        article_keys = response.get("Items", [])
        next_key = response.get('LastEvaluatedKey')

        if not article_keys:
            return {"articles": [], "last_evaluated_key": None}
            
        full_articles = []
        for key in article_keys:
            full_item_response = dynamo.get_item(key_data=key)
            if full_item_response:
                item_data = full_item_response
                item_data['upvote'] = int(item_data.get('upvote', 0))
                item_data['downvote'] = int(item_data.get('downvote', 0))
                item_data['amountcomment'] = int(item_data.get('amountcomment', 0))
                full_articles.append(item_data)
        
        return {"articles": full_articles, "last_evaluated_key": next_key}

    except ClientError as e:
        raise RuntimeError(f"ClientError querying AuthorArticlesGSI: {e.response['Error']['Message']}")
    except Exception as e:
        raise RuntimeError(f"Error getting articles by author: {e}")

# ------------------ COMMENT METHODS ------------------ #

def _add_comment(data: dict) -> dict[str, Any]:
    """Adds a comment and explicitly increments the comment count for the main article and all GSI tag items."""
    article_id = data.get("article_id")
    if not article_id:
        return {"error": "Missing article_id for comment"}

    pk = f"ARTICLE#{article_id}"
    comment_id = data.get("comment_id") or str(uuid.uuid4())
    sk = f"COMMENT#{comment_id}"
    now = datetime.now(timezone.utc).isoformat()

    data.update({
        "PK": pk,
        "SK": sk,
        "comment_id": comment_id,
        "created_at": now,
        "updated_at": now,
        "parent_comment_id": data.get("parent_comment_id", None)
    })

    try:
        comment = CommentModel(**data)
    except ValidationError as e:
        return {"error": e.json()}
    except Exception as e:
        print(f"Error validating comment data: {e}")
        return {"error": str(e)}

    dynamo.put_item(comment.model_dump())

    try:
        article_query_response = dynamo.table.query(
            KeyConditionExpression=Key("PK").eq("ARTICLE") & Key("SK").begins_with(f"ARTICLE#"),
            FilterExpression=Attr("article_id").eq(article_id)
        )
        main_article_item = next((item for item in article_query_response.get("Items", []) if item.get("article_id") == article_id), None)

        if not main_article_item:
            print(f"Warning: Main article {article_id} not found for comment count update.")
            return {"data": comment.model_dump()}

        main_article_pk = main_article_item["PK"]
        main_article_sk = main_article_item["SK"]
        article_tags = main_article_item.get("tags", [])

        update_expression = "SET amountcomment = if_not_exists(amountcomment, :start) + :inc, updated_at = :updated_at"
        expression_attribute_values = {
            ":inc": 1,
            ":start": 0,
            ":updated_at": datetime.now(timezone.utc).isoformat()
        }

        dynamo.update_item(
            key_data={"PK": main_article_pk, "SK": main_article_sk},
            update_expression=update_expression,
            expression_attribute_values=expression_attribute_values
        )

        for tag in article_tags:
            tag_name = tag.lower()
            dynamo.update_item(
                key_data={"PK": f"TAG#{tag_name}", "SK": main_article_sk},
                update_expression=update_expression,
                expression_attribute_values=expression_attribute_values
            )

    except Exception as e:
        print(f"Error updating article comment count and tag items for {article_id}: {e}")

    return {"data": comment.model_dump()}

def _get_comment(data: dict) -> dict[str, Any]:
    """Retrieves a single comment."""
    article_id = data.get("article_id")
    comment_id = data.get("comment_id")
    if not article_id or not comment_id:
        return {"error": "Missing article_id or comment_id"}

    pk = f"ARTICLE#{article_id}"
    sk = f"COMMENT#{comment_id}"

    comment = dynamo.get_item({"PK": pk, "SK": sk})
    if not comment:
        return {"message": "Comment not found"}

    comment["upvote"] = int(comment.get("upvote", 0))
    comment["downvote"] = int(comment.get("downvote", 0))

    return {"data": comment}

def _update_comment(data: dict) -> dict[str, Any]:
    """Updates a comment's upvote/downvote counts and returns the full updated comment."""

    article_id = data.get("article_id")
    comment_id = data.get("comment_id")
    if not article_id or not comment_id:
        return {"error": "Missing article_id or comment_id"}

    try:
        pk = f"ARTICLE#{article_id}"
        sk = f"COMMENT#{comment_id}"

        response = dynamo.get_item(key_data={"PK": pk, "SK": sk})
        comment_item = response

        if not comment_item:
            return {"error": "Comment not found"}

        current_upvote = int(comment_item.get("upvote", 0))
        current_downvote = int(comment_item.get("downvote", 0))

        update_expression_parts = ["SET updated_at = :updated_at"]
        expression_attribute_values = {
            ":updated_at": datetime.now(timezone.utc).isoformat()
        }

        if "upvote" in data:
            upvote_change = data["upvote"]
            update_expression_parts.append("upvote = :new_upvote")
            expression_attribute_values[":new_upvote"] = current_upvote + upvote_change

        if "downvote" in data:
            downvote_change = data["downvote"]
            update_expression_parts.append("downvote = :new_downvote")
            expression_attribute_values[":new_downvote"] = current_downvote + downvote_change

        update_expression = ", ".join(update_expression_parts)

        dynamo.update_item(
            key_data={"PK": pk, "SK": sk},
            update_expression=update_expression,
            expression_attribute_values=expression_attribute_values
        )

        updated_response = dynamo.get_item(key_data={"PK": pk, "SK": sk})

        return {
            "data": updated_response
        }

    except Exception as e:
        print(f"Error in _update_comment: {e}")
        return {"error": str(e)}

def _delete_comment(data: dict) -> dict[str, Any]:
    """Deletes a comment and atomically decrements the article's comment count."""
    article_id = data.get("article_id")
    comment_id = data.get("comment_id")
    if not article_id or not comment_id:
        return {"error": "Missing article_id or comment_id"}

    pk = f"ARTICLE#{article_id}"
    sk = f"COMMENT#{comment_id}"

    existing = dynamo.get_item({"PK": pk, "SK": sk})
    if not existing:
        return {"error": "Comment not found"}

    dynamo.delete_item({"PK": pk, "SK": sk})

    try:
        article_query_response = dynamo.table.query(
            KeyConditionExpression=Key("PK").eq("ARTICLE") & Key("SK").begins_with(f"ARTICLE#"),
            FilterExpression=Attr("article_id").eq(article_id)
        )
        main_article_item = next((item for item in article_query_response.get("Items", []) if item.get("article_id") == article_id), None)

        if main_article_item:
            dynamo.update_item(
                key_data={"PK": main_article_item["PK"], "SK": main_article_item["SK"]},
                update_expression="SET amountcomment = amountcomment - :dec, updated_at = :updated_at",
                condition_expression="amountcomment > :min_val",
                expression_attribute_values={
                    ":dec": 1,
                    ":min_val": 0,
                    ":updated_at": datetime.now(timezone.utc).isoformat()
                }
            )
        else:
            print(f"Warning: Main article {article_id} not found for comment count update.")
    except Exception as e:
        print(f"Error updating article comment count for {article_id}: {e}")

    return {"message": "Comment deleted"}

def _get_comments_by_article(data: dict) -> dict[str, Any]:
    """Retrieves all comments for a given article, nested."""
    empty_response = []

    article_id = data.get("article_id")
    if not article_id:
        return {"error": "Missing article_id"}

    pk = f"ARTICLE#{article_id}"

    try:
        response = dynamo.query(
            KeyConditionExpression=Key("PK").eq(pk) & Key("SK").begins_with("COMMENT#"),
            ScanIndexForward=True
        )
    except Exception as e:
        print(f"DynamoDB query failed for comments: {e}")
        return {"error": f"DynamoDB query failed: {e}"}

    items = response.get("Items", [])
    
    if not items:
        return {"data": empty_response}

    for item in items:
        item["upvote"] = int(item.get("upvote", 0))
        item["downvote"] = int(item.get("downvote", 0))

    comments = sorted(items, key=lambda x: x.get("created_at", ""))

    nested_comments = _nest_comments(comments)

    return {"data": nested_comments}

def _get_latest_comment(article_id: str) -> dict[str, Any]:
    """Retrieves the latest comment for an article."""
    pk = f"ARTICLE#{article_id}"

    try:
        response = dynamo.table.query(
            KeyConditionExpression=Key("PK").eq(pk) & Key("SK").begins_with("COMMENT#"),
            ScanIndexForward=False,
            Limit=1
        )
        
        items = response.get("Items", [])
        if not items:
            return {"data": ""}

        latest_comment = items[0]
        latest_comment["upvote"] = int(latest_comment.get("upvote", 0))
        latest_comment["downvote"] = int(latest_comment.get("downvote", 0))

        return {"data": latest_comment}

    except Exception as e:
        print(f"Error in _get_latest_comment: {e}")
        return {"error": str(e)}

# ----------------- COMMENT NESTING ------------------- #

def _nest_comments(flat_comments: List[dict]) -> List[dict]:
    """Nests flat list of comments into a tree structure."""
    comment_map = {c['comment_id']: {**c, "children": []} for c in flat_comments}
    root_comments = []

    for comment in comment_map.values():
        parent_id = comment.get("parent_comment_id")
        if parent_id and parent_id in comment_map:
            comment_map[parent_id]["children"].append(comment)
        else:
            root_comments.append(comment)
    
    for comment in root_comments:
        comment["children"].sort(key=lambda x: x.get("created_at", ""))
    root_comments.sort(key=lambda x: x.get("created_at", ""))

    return root_comments
 
# ----------------- HELPER METHODS ---------------------#

def _convert_to_comment_models(comments: List[dict]) -> List[CommentModel]:
    """Converts raw comment dictionaries to CommentModel instances, handling nesting."""
    def recurse(comment_dict):
        children = comment_dict.get("children", [])
        return CommentModel(
            **{k: v for k, v in comment_dict.items() if k != "children"},
            children=[recurse(child) for child in children]
        )
    return [recurse(c) for c in comments]

def _return_presigned_upload_bucket(event):
    """Generates a presigned URL for S3 image upload."""
    query = event.get('queryStringParameters') or {}
    file_name = query.get('file_name')
    
    if not file_name:
        return {
            'statusCode': 400,
            'body': json.dumps({"error": "No filename included"})
        }

    unique_filename = f"{uuid.uuid4()}_{file_name}"

    try:
        content_type = 'application/octet-stream'
        if file_name.lower().endswith(('.png', '.jpg', '.jpeg', '.gif', '.webp')):
            if file_name.lower().endswith('.png'): content_type = 'image/png'
            elif file_name.lower().endswith(('.jpg', '.jpeg')): content_type = 'image/jpeg'
            elif file_name.lower().endswith('.gif'): content_type = 'image/gif'
            elif file_name.lower().endswith('.webp'): content_type = 'image/webp'

        upload_url = s3.generate_presigned_url(
            ClientMethod='put_object',
            Params={
                'Bucket': BUCKET_NAME,
                'Key': unique_filename,
                'ContentType': content_type
            },
            ExpiresIn=300
        )

        public_url = f"https://{BUCKET_NAME}.s3.{REGION}.amazonaws.com/{unique_filename}"

        return {
            'statusCode': 200,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*' 
            },
            'body': json.dumps({
                'upload_url': upload_url,
                'public_url': public_url,
                'key': unique_filename
            })
        }

    except Exception as e:
        print(f"Error generating presigned URL: {e}")
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }

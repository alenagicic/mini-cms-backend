from unittest.mock import patch
from services.article_services import _get_article

@patch("services.article_services.dynamo")
def test_get_article_success(mock_dynamo):
    
    # Arrange
    mock_dynamo.table.query.return_value = {
        "Items": [
            {
                "article_id": "abc123",
                "upvote": "5",
                "downvote": "1",
                "amountcomment": "2",
                "description": "Test article"
            }
        ]
    }

    # Act
    result = _get_article("abc123")

    # Assert
    assert "data" in result

@patch("services.article_services.dynamo")
def test_get_article_not_found(mock_dynamo):
    mock_dynamo.table.query.return_value = {"Items": []}

    result = _get_article("nonexistent")

    assert "error" in result
    assert result["error"] == "No article data"

@patch("services.article_services.dynamo")
def test_get_article_exception(mock_dynamo):
    mock_dynamo.table.query.side_effect = Exception("DynamoDB failed")

    result = _get_article("abc123")

    assert "error" in result
    assert "DynamoDB failed" in result["error"]

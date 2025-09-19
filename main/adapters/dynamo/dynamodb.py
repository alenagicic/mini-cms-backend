import boto3
from boto3.resources.factory import ServiceResource
from typing import Optional, List, Dict, Any

class DynamoAdapter:
    def __init__(self, table_name: str, primary_key: str, sort_key: Optional[str] = None):
        self.table_name = table_name
        self.primary_key = primary_key
        self.sort_key = sort_key
        self.dynamodb: ServiceResource = boto3.resource("dynamodb")
        self.table = self.dynamodb.Table(self.table_name) # type: ignore 

    def _build_key(self, key_data: Dict[str, Any]) -> Dict[str, Any]:
        """Build the Key dict with primary and optional sort key."""
        if self.primary_key not in key_data:
            raise ValueError(f"Missing primary key: {self.primary_key}")
        
        key: Dict[str, Any] = {self.primary_key: key_data[self.primary_key]}
        
        if self.sort_key:
            if self.sort_key not in key_data:
                raise ValueError(f"Missing sort key: {self.sort_key}")
            key[self.sort_key] = key_data[self.sort_key]
        return key

    def get_item(self, key_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Retrieves an item by its primary key(s)."""
        key = self._build_key(key_data)
        try:
            response = self.table.get_item(Key=key)
            return response.get("Item", None)
        except Exception as e:
            raise RuntimeError(f"DynamoDB get_item failed: {e}") from e

    def put_item(self, item: Dict[str, Any]):
        """Inserts or replaces an item. `item` must contain at least the primary key."""
        if self.primary_key not in item:
            raise ValueError(f"Missing primary key: {self.primary_key} in item data")
        if self.sort_key and self.sort_key not in item:
            raise ValueError(f"Missing sort key: {self.sort_key} in item data")
        try:
            self.table.put_item(Item=item)
        except Exception as e:
            raise RuntimeError(f"DynamoDB put_item failed: {e}") from e

    def delete_item(self, key_data: Dict[str, Any]):
        """Deletes an item by key."""
        key = self._build_key(key_data)
        try:
            self.table.delete_item(Key=key)
        except Exception as e:
            raise RuntimeError(f"DynamoDB delete_item failed: {e}") from e

    def update_item(
        self,
        key_data: Dict[str, Any],
        update_expression: str,
        expression_attribute_values: Dict[str, Any],
        expression_attribute_names: Optional[Dict[str, str]] = None,
        condition_expression: Optional[str] = None,
        return_values: str = "ALL_NEW"
    ) -> Optional[Dict[str, Any]]:
        """
        Updates an existing item in DynamoDB.
        
        - `key_data`: A dictionary containing the primary and optional sort key to identify the item.
        - `update_expression`: The update expression for the attributes to modify.
        - `expression_attribute_values`: The values to be used in the update expression.
        - `expression_attribute_names`: (Optional) Names for attributes that might conflict with DynamoDB reserved words.
        - `condition_expression`: (Optional) A condition that must be met for the update to proceed.
        - `return_values`: (Optional) Specifies what attributes to return. Default is "ALL_NEW".
        """
        key = self._build_key(key_data)

        try:
            params: Dict[str, Any] = {
                'Key': key,
                'UpdateExpression': update_expression,
                'ExpressionAttributeValues': expression_attribute_values,
                'ReturnValues': return_values
            }
            
            if expression_attribute_names:
                params['ExpressionAttributeNames'] = expression_attribute_names
            if condition_expression:
                params['ConditionExpression'] = condition_expression

            response = self.table.update_item(**params)
            return response.get("Attributes", None)
        except Exception as e:
            raise RuntimeError(f"DynamoDB update_item failed: {e}") from e

    def query(
        self,
        KeyConditionExpression: Any,
        Limit: Optional[int] = None,
        ScanIndexForward: bool = True,
        ExclusiveStartKey: Optional[Dict[str, Any]] = None,
        IndexName: Optional[str] = None,
        FilterExpression: Optional[Any] = None,
        **kwargs: Any
    ) -> Dict[str, Any]:
        """
        Performs a query operation on the DynamoDB table or a GSI.
        Accepts common boto3 query parameters.
        """
        params: Dict[str, Any] = {
            "KeyConditionExpression": KeyConditionExpression,
            "ScanIndexForward": ScanIndexForward,
        }
        if Limit is not None:
            params["Limit"] = Limit
        if ExclusiveStartKey is not None:
            params["ExclusiveStartKey"] = ExclusiveStartKey
        if IndexName is not None:
            params["IndexName"] = IndexName
        if FilterExpression is not None:
            params["FilterExpression"] = FilterExpression

        params.update(kwargs)

        try:
            response = self.table.query(**params)
            return response
        except Exception as e:
            raise RuntimeError(f"DynamoDB query failed: {e}") from e

    def batch_writer(self):
        """
        Returns a context manager for batch writing operations.
        This wraps the boto3 Table.batch_writer() method, allowing for
        efficiently writing multiple items in a single call.
        """
        return self.table.batch_writer()

    def delete_gsi_keys(self, key_data: Dict[str, Any], gsi_keys_to_remove: List[str]):
        """
        Removes attributes from an item that are used as GSI keys.
        This effectively "deletes" the GSI entry without deleting the item itself.

        - `key_data`: A dictionary containing the primary key(s) of the item to update.
        - `gsi_keys_to_remove`: A list of attribute names to remove.
        """
        if not gsi_keys_to_remove:
            return

        key = self._build_key(key_data)
        
        update_expression_parts = []
        expression_attribute_names = {}
        for i, attr_name in enumerate(gsi_keys_to_remove):
            placeholder = f"#key{i}"
            update_expression_parts.append(placeholder)
            expression_attribute_names[placeholder] = attr_name
        
        update_expression = "REMOVE " + ", ".join(update_expression_parts)

        try:
            self.table.update_item(
                Key=key,
                UpdateExpression=update_expression,
                ExpressionAttributeNames=expression_attribute_names
            )
        except Exception as e:
            raise RuntimeError(f"DynamoDB delete_gsi_keys failed: {e}") from e

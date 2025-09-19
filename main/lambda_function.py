import json
from handlers.accounthandler import accounthandler
from handlers.articleshandler import articleshandler
from handlers.usershandler import usershandler

def lambda_handler(event, context):
    resource = event.get("resource", "")

    response = None

    if resource.startswith("/account"):
        response = accounthandler(event)
    elif resource.startswith("/articles"):
        response = articleshandler(event)
    elif resource.startswith("/users"):
        response = usershandler(event)
    else:
        response = {
            "statusCode": 404,
            "body": json.dumps({"error": "Not found"})
        }

    return response
"""
Smart Expense Tracker — Flask API
Runs as a Lambda (via aws-wsgi) behind API Gateway, OR standalone with `flask run`
for local testing. All state lives in DynamoDB; auth is handled by Cognito.
"""
import os
import time
import uuid
import json
import decimal
import logging
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Key
from flask import Flask, request, jsonify
from flask_cors import CORS
from botocore.exceptions import ClientError

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
TABLE_NAME = os.environ.get("EXPENSES_TABLE", "ExpenseTrackerExpenses")
USER_POOL_ID = os.environ.get("COGNITO_USER_POOL_ID", "")
CLIENT_ID = os.environ.get("COGNITO_CLIENT_ID", "")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("expense-tracker")
# CloudWatch automatically captures everything logged here when running in Lambda.

app = Flask(__name__)
CORS(app)

dynamodb = boto3.resource("dynamodb", region_name=AWS_REGION)
cognito = boto3.client("cognito-idp", region_name=AWS_REGION)
cloudwatch = boto3.client("cloudwatch", region_name=AWS_REGION)
table = dynamodb.Table(TABLE_NAME)

NAMESPACE = "SmartExpenseTracker"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
class DecimalEncoder(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, decimal.Decimal):
            return float(o)
        return super().default(o)


def ok(data, status=200):
    return app.response_class(
        response=json.dumps(data, cls=DecimalEncoder),
        status=status,
        mimetype="application/json",
    )


def err(message, status=400):
    logger.warning("Error response: %s", message)
    return ok({"error": message}, status)


def put_metric(metric_name, value, unit="Count", dimensions=None):
    """Publish a custom metric so CloudWatch dashboards/alarms can use it."""
    try:
        cloudwatch.put_metric_data(
            Namespace=NAMESPACE,
            MetricData=[{
                "MetricName": metric_name,
                "Value": value,
                "Unit": unit,
                "Dimensions": dimensions or [],
                "Timestamp": datetime.now(timezone.utc),
            }],
        )
    except ClientError as e:
        logger.error("CloudWatch put_metric_data failed: %s", e)


def get_user_from_token():
    """
    API Gateway (HTTP API) with a Cognito JWT authorizer injects claims into
    request context. When testing locally without API Gateway, we fall back
    to decoding the bearer token directly against Cognito.
    """
    # 1) API Gateway Lambda proxy: claims are attached by serverless-wsgi/awsgi
    claims = request.environ.get("apigw_claims")
    if claims:
        return claims.get("sub"), claims.get("email")

    # 2) Local/dev fallback — verify token via Cognito GetUser
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None, None
    access_token = auth_header.split(" ", 1)[1]
    try:
        resp = cognito.get_user(AccessToken=access_token)
        username = resp["Username"]
        email = next(
            (a["Value"] for a in resp["UserAttributes"] if a["Name"] == "email"),
            None,
        )
        return username, email
    except ClientError:
        return None, None


def require_auth(fn):
    def wrapper(*args, **kwargs):
        user_id, email = get_user_from_token()
        if not user_id:
            return err("Unauthorized. Please log in.", 401)
        request.user_id = user_id
        request.user_email = email
        return fn(*args, **kwargs)
    wrapper.__name__ = fn.__name__
    return wrapper


# ---------------------------------------------------------------------------
# Auth routes (Cognito)
# ---------------------------------------------------------------------------
@app.route("/auth/signup", methods=["POST"])
def signup():
    body = request.get_json(force=True, silent=True) or {}
    email = body.get("email")
    password = body.get("password")
    name = body.get("name", "")
    if not email or not password:
        return err("email and password are required")
    try:
        cognito.sign_up(
            ClientId=CLIENT_ID,
            Username=email,
            Password=password,
            UserAttributes=[
                {"Name": "email", "Value": email},
                {"Name": "name", "Value": name},
            ],
        )
        put_metric("SignUps", 1)
        return ok({"message": "Signup successful. Please check your email for a verification code."})
    except cognito.exceptions.UsernameExistsException:
        return err("An account with this email already exists.", 409)
    except ClientError as e:
        return err(str(e), 400)


@app.route("/auth/confirm", methods=["POST"])
def confirm_signup():
    body = request.get_json(force=True, silent=True) or {}
    email = body.get("email")
    code = body.get("code")
    if not email or not code:
        return err("email and code are required")
    try:
        cognito.confirm_sign_up(ClientId=CLIENT_ID, Username=email, ConfirmationCode=code)
        return ok({"message": "Account verified. You can now log in."})
    except ClientError as e:
        return err(str(e), 400)


@app.route("/auth/login", methods=["POST"])
def login():
    body = request.get_json(force=True, silent=True) or {}
    email = body.get("email")
    password = body.get("password")
    if not email or not password:
        return err("email and password are required")
    try:
        resp = cognito.initiate_auth(
            ClientId=CLIENT_ID,
            AuthFlow="USER_PASSWORD_AUTH",
            AuthParameters={"USERNAME": email, "PASSWORD": password},
        )
        result = resp["AuthenticationResult"]
        put_metric("Logins", 1)
        return ok({
            "access_token": result["AccessToken"],
            "id_token": result["IdToken"],
            "refresh_token": result.get("RefreshToken"),
            "expires_in": result["ExpiresIn"],
        })
    except cognito.exceptions.NotAuthorizedException:
        return err("Incorrect email or password.", 401)
    except cognito.exceptions.UserNotConfirmedException:
        return err("Please verify your email before logging in.", 403)
    except ClientError as e:
        return err(str(e), 400)


@app.route("/auth/logout", methods=["POST"])
@require_auth
def logout():
    auth_header = request.headers.get("Authorization", "")
    access_token = auth_header.split(" ", 1)[1] if " " in auth_header else ""
    try:
        cognito.global_sign_out(AccessToken=access_token)
        return ok({"message": "Logged out successfully."})
    except ClientError as e:
        return err(str(e), 400)


# ---------------------------------------------------------------------------
# Expense routes
# ---------------------------------------------------------------------------
@app.route("/expenses", methods=["POST"])
@require_auth
def add_expense():
    body = request.get_json(force=True, silent=True) or {}
    title = body.get("title")
    amount = body.get("amount")
    category = body.get("category", "Uncategorized")
    note = body.get("note", "")
    date = body.get("date") or datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if not title or amount is None:
        return err("title and amount are required")
    try:
        amount = decimal.Decimal(str(amount))
        if amount <= 0:
            return err("amount must be greater than 0")
    except (decimal.InvalidOperation, ValueError):
        return err("amount must be a valid number")

    expense_id = str(uuid.uuid4())
    item = {
        "user_id": request.user_id,
        "expense_id": expense_id,
        "title": title,
        "amount": amount,
        "category": category,
        "note": note,
        "date": date,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    table.put_item(Item=item)

    put_metric("ExpensesAdded", 1)
    put_metric("ExpenseAmount", float(amount), unit="None",
               dimensions=[{"Name": "Category", "Value": category}])
    logger.info("Expense added user=%s id=%s amount=%s", request.user_id, expense_id, amount)

    return ok({"message": "Expense added.", "expense": item}, 201)


@app.route("/expenses", methods=["GET"])
@require_auth
def view_expenses():
    resp = table.query(KeyConditionExpression=Key("user_id").eq(request.user_id))
    items = sorted(resp.get("Items", []), key=lambda x: x["date"], reverse=True)
    return ok({"count": len(items), "expenses": items})


@app.route("/expenses/<expense_id>", methods=["DELETE"])
@require_auth
def delete_expense(expense_id):
    try:
        resp = table.get_item(Key={"user_id": request.user_id, "expense_id": expense_id})
        if "Item" not in resp:
            return err("Expense not found.", 404)
        table.delete_item(Key={"user_id": request.user_id, "expense_id": expense_id})
        put_metric("ExpensesDeleted", 1)
        return ok({"message": "Expense deleted.", "expense_id": expense_id})
    except ClientError as e:
        return err(str(e), 500)


@app.route("/expenses/total", methods=["GET"])
@require_auth
def total_spending():
    resp = table.query(KeyConditionExpression=Key("user_id").eq(request.user_id))
    items = resp.get("Items", [])
    total = sum((i["amount"] for i in items), decimal.Decimal("0"))

    by_category = {}
    for i in items:
        by_category[i["category"]] = by_category.get(i["category"], decimal.Decimal("0")) + i["amount"]

    put_metric("TotalSpending", float(total), unit="None")
    return ok({
        "total_spent": total,
        "expense_count": len(items),
        "by_category": by_category,
    })


@app.route("/expenses/most-expensive", methods=["GET"])
@require_auth
def most_expensive():
    resp = table.query(KeyConditionExpression=Key("user_id").eq(request.user_id))
    items = resp.get("Items", [])
    if not items:
        return ok({"message": "No expenses recorded yet.", "expense": None})
    top = max(items, key=lambda x: x["amount"])
    return ok({"expense": top})


@app.route("/health", methods=["GET"])
def health():
    return ok({"status": "healthy", "service": NAMESPACE, "time": datetime.now(timezone.utc).isoformat()})


# ---------------------------------------------------------------------------
# Lambda entrypoint (API Gateway HTTP API, payload format 2.0)
# ---------------------------------------------------------------------------
class _ClaimsInjectingApp:
    """Wraps the Flask app so verified Cognito JWT claims (already validated
    by the API Gateway JWT authorizer) are visible to the view functions via
    request.environ['apigw_claims'], without re-verifying the token here."""

    def __init__(self, wsgi_app, claims):
        self.wsgi_app = wsgi_app
        self.claims = claims

    def __call__(self, environ, start_response):
        environ["apigw_claims"] = self.claims
        return self.wsgi_app(environ, start_response)


def lambda_handler(event, context):
    import awsgi

    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )
    wrapped = _ClaimsInjectingApp(app, claims)
    return awsgi.response(wrapped, event, context, base64_content_types={"image/*"})


if __name__ == "__main__":
    app.run(debug=True, port=5000)

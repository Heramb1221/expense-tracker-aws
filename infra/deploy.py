#!/usr/bin/env python3
"""
Smart Expense Tracker — one-shot AWS deployment script.

Creates, end to end, using only boto3:
  1. DynamoDB table              (ExpenseTrackerExpenses)
  2. Cognito User Pool + Client  (signup / login / logout)
  3. IAM execution role          (least-privilege for the Lambda)
  4. Lambda function             (the Flask app, zipped with deps)
  5. API Gateway HTTP API        (all REST routes + Cognito JWT authorizer)
  6. CloudWatch dashboard        (live reports: spend, signups, errors)
  7. S3 static website bucket    (hosts the frontend, wired to the API URL)

Usage:
    cd infra
    pip install -r ../backend/requirements.txt -t ../backend/package --quiet
    python deploy.py --region us-east-1 --app-name smart-expense-tracker

Idempotent: re-running updates existing resources instead of failing.
Run `python destroy.py` to tear everything down.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile

import boto3
from botocore.exceptions import ClientError

ROOT = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.join(ROOT, "..", "backend")
FRONTEND_DIR = os.path.join(ROOT, "..", "frontend")
BUILD_DIR = os.path.join(ROOT, "build")


def log(msg):
    print(f"[deploy] {msg}")


class Deployer:
    def __init__(self, region, app_name):
        self.region = region
        self.app_name = app_name
        self.table_name = f"{app_name}-expenses"
        self.pool_name = f"{app_name}-users"
        self.role_name = f"{app_name}-lambda-role"
        self.function_name = f"{app_name}-api"
        self.api_name = f"{app_name}-http-api"
        self.bucket_name = f"{app_name}-frontend-{boto3.client('sts').get_caller_identity()['Account']}"
        self.dashboard_name = f"{app_name}-dashboard"

        self.dynamodb = boto3.client("dynamodb", region_name=region)
        self.cognito = boto3.client("cognito-idp", region_name=region)
        self.iam = boto3.client("iam", region_name=region)
        self.lambda_client = boto3.client("lambda", region_name=region)
        self.apigw = boto3.client("apigatewayv2", region_name=region)
        self.cloudwatch = boto3.client("cloudwatch", region_name=region)
        self.s3 = boto3.client("s3", region_name=region)
        self.logs = boto3.client("logs", region_name=region)
        self.sts = boto3.client("sts", region_name=region)

    # ---------------------------------------------------------------- #
    # 1. DynamoDB
    # ---------------------------------------------------------------- #
    def create_table(self):
        log(f"Creating DynamoDB table '{self.table_name}'...")
        try:
            self.dynamodb.create_table(
                TableName=self.table_name,
                KeySchema=[
                    {"AttributeName": "user_id", "KeyType": "HASH"},
                    {"AttributeName": "expense_id", "KeyType": "RANGE"},
                ],
                AttributeDefinitions=[
                    {"AttributeName": "user_id", "AttributeType": "S"},
                    {"AttributeName": "expense_id", "AttributeType": "S"},
                ],
                BillingMode="PAY_PER_REQUEST",
            )
            self.dynamodb.get_waiter("table_exists").wait(TableName=self.table_name)
            log("  Table created.")
        except ClientError as e:
            if e.response["Error"]["Code"] == "ResourceInUseException":
                log("  Table already exists, reusing.")
            else:
                raise

    # ---------------------------------------------------------------- #
    # 2. Cognito
    # ---------------------------------------------------------------- #
    def create_user_pool(self):
        log(f"Creating Cognito User Pool '{self.pool_name}'...")
        existing = self.cognito.list_user_pools(MaxResults=60)["UserPools"]
        pool = next((p for p in existing if p["Name"] == self.pool_name), None)
        if pool:
            self.pool_id = pool["Id"]
            log(f"  Reusing existing pool {self.pool_id}")
        else:
            resp = self.cognito.create_user_pool(
                PoolName=self.pool_name,
                AutoVerifiedAttributes=["email"],
                UsernameAttributes=["email"],
                Policies={"PasswordPolicy": {
                    "MinimumLength": 8, "RequireUppercase": True,
                    "RequireLowercase": True, "RequireNumbers": True,
                    "RequireSymbols": False,
                }},
                Schema=[
                    {"Name": "email", "Required": True, "Mutable": True},
                    {"Name": "name", "Required": False, "Mutable": True},
                ],
            )
            self.pool_id = resp["UserPool"]["Id"]
            log(f"  Created pool {self.pool_id}")

        clients = self.cognito.list_user_pool_clients(UserPoolId=self.pool_id, MaxResults=60)["UserPoolClients"]
        client = next((c for c in clients if c["ClientName"] == f"{self.app_name}-client"), None)
        if client:
            self.client_id = client["ClientId"]
        else:
            resp = self.cognito.create_user_pool_client(
                UserPoolId=self.pool_id,
                ClientName=f"{self.app_name}-client",
                ExplicitAuthFlows=["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"],
                GenerateSecret=False,
            )
            self.client_id = resp["UserPoolClient"]["ClientId"]
        log(f"  Client ID: {self.client_id}")

    # ---------------------------------------------------------------- #
    # 3. IAM role for Lambda
    # ---------------------------------------------------------------- #
    def create_role(self):
        log(f"Creating IAM role '{self.role_name}'...")
        trust_policy = {
            "Version": "2012-10-17",
            "Statement": [{
                "Effect": "Allow",
                "Principal": {"Service": "lambda.amazonaws.com"},
                "Action": "sts:AssumeRole",
            }],
        }
        try:
            resp = self.iam.create_role(
                RoleName=self.role_name,
                AssumeRolePolicyDocument=json.dumps(trust_policy),
                Description="Execution role for Smart Expense Tracker Lambda",
            )
            self.role_arn = resp["Role"]["Arn"]
            log("  Role created, waiting for IAM propagation...")
            time.sleep(10)
        except ClientError as e:
            if e.response["Error"]["Code"] == "EntityAlreadyExists":
                self.role_arn = self.iam.get_role(RoleName=self.role_name)["Role"]["Arn"]
                log("  Role already exists, reusing.")
            else:
                raise

        self.iam.attach_role_policy(
            RoleName=self.role_name,
            PolicyArn="arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole",
        )
        account_id = self.sts.get_caller_identity()["Account"]
        inline_policy = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": ["dynamodb:PutItem", "dynamodb:GetItem", "dynamodb:DeleteItem",
                               "dynamodb:Query", "dynamodb:Scan", "dynamodb:UpdateItem"],
                    "Resource": [
                        f"arn:aws:dynamodb:{self.region}:{account_id}:table/{self.table_name}",
                        f"arn:aws:dynamodb:{self.region}:{account_id}:table/{self.table_name}/index/*",
                    ],
                },
                {
                    "Effect": "Allow",
                    "Action": ["cognito-idp:SignUp", "cognito-idp:ConfirmSignUp",
                               "cognito-idp:InitiateAuth", "cognito-idp:GlobalSignOut",
                               "cognito-idp:GetUser"],
                    "Resource": "*",
                },
                {
                    "Effect": "Allow",
                    "Action": ["cloudwatch:PutMetricData"],
                    "Resource": "*",
                },
            ],
        }
        self.iam.put_role_policy(
            RoleName=self.role_name,
            PolicyName=f"{self.app_name}-inline-policy",
            PolicyDocument=json.dumps(inline_policy),
        )
        log("  Policies attached.")

    # ---------------------------------------------------------------- #
    # 4. Package + deploy Lambda
    # ---------------------------------------------------------------- #
    def package_lambda(self):
        log("Packaging Lambda deployment bundle...")
        if os.path.exists(BUILD_DIR):
            shutil.rmtree(BUILD_DIR)
        os.makedirs(BUILD_DIR)

        pkg_dir = os.path.join(BUILD_DIR, "pkg")
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-r",
             os.path.join(BACKEND_DIR, "requirements.txt"),
             "-t", pkg_dir, "--quiet", "--platform", "manylinux2014_x86_64",
             "--only-binary=:all:", "--python-version", "3.12"],
            check=True,
        )
        shutil.copy(os.path.join(BACKEND_DIR, "app.py"), pkg_dir)

        zip_path = os.path.join(BUILD_DIR, "function.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, _, files in os.walk(pkg_dir):
                for f in files:
                    full = os.path.join(root, f)
                    zf.write(full, os.path.relpath(full, pkg_dir))
        log(f"  Bundle ready: {zip_path}")
        return zip_path

    def deploy_lambda(self, zip_path):
        log(f"Deploying Lambda function '{self.function_name}'...")
        with open(zip_path, "rb") as f:
            zip_bytes = f.read()

        env_vars = {
            "Variables": {
                "EXPENSES_TABLE": self.table_name,
                "COGNITO_USER_POOL_ID": self.pool_id,
                "COGNITO_CLIENT_ID": self.client_id,
                "AWS_REGION_NAME": self.region,
            }
        }
        try:
            self.lambda_client.get_function(FunctionName=self.function_name)
            self.lambda_client.update_function_code(FunctionName=self.function_name, ZipFile=zip_bytes)
            self.lambda_client.get_waiter("function_updated").wait(FunctionName=self.function_name)
            self.lambda_client.update_function_configuration(
                FunctionName=self.function_name,
                Environment=env_vars,
                Timeout=30,
                MemorySize=256,
            )
            log("  Existing function updated.")
        except ClientError as e:
            if e.response["Error"]["Code"] == "ResourceNotFoundException":
                resp = self.lambda_client.create_function(
                    FunctionName=self.function_name,
                    Runtime="python3.12",
                    Role=self.role_arn,
                    Handler="app.lambda_handler",
                    Code={"ZipFile": zip_bytes},
                    Timeout=30,
                    MemorySize=256,
                    Environment=env_vars,
                    Publish=True,
                )
                log(f"  Function created: {resp['FunctionArn']}")
            else:
                raise
        self.function_arn = self.lambda_client.get_function(FunctionName=self.function_name)["Configuration"]["FunctionArn"]

    # ---------------------------------------------------------------- #
    # 5. API Gateway HTTP API
    # ---------------------------------------------------------------- #
    def create_api(self):
        log(f"Creating API Gateway HTTP API '{self.api_name}'...")
        apis = self.apigw.get_apis()["Items"]
        api = next((a for a in apis if a["Name"] == self.api_name), None)
        if api:
            self.api_id = api["ApiId"]
            log(f"  Reusing existing API {self.api_id}")
        else:
            resp = self.apigw.create_api(
                Name=self.api_name,
                ProtocolType="HTTP",
                CorsConfiguration={
                    "AllowOrigins": ["*"],
                    "AllowMethods": ["GET", "POST", "DELETE", "OPTIONS"],
                    "AllowHeaders": ["Content-Type", "Authorization"],
                },
            )
            self.api_id = resp["ApiId"]
            log(f"  Created API {self.api_id}")

        # Lambda permission for API Gateway to invoke it
        try:
            self.lambda_client.add_permission(
                FunctionName=self.function_name,
                StatementId=f"{self.api_name}-invoke",
                Action="lambda:InvokeFunction",
                Principal="apigateway.amazonaws.com",
                SourceArn=f"arn:aws:execute-api:{self.region}:{self.sts.get_caller_identity()['Account']}:{self.api_id}/*/*",
            )
        except ClientError as e:
            if e.response["Error"]["Code"] != "ResourceConflictException":
                raise

        # Integration
        integrations = self.apigw.get_integrations(ApiId=self.api_id)["Items"]
        integ = next((i for i in integrations if i["IntegrationUri"] == self.function_arn), None)
        if integ:
            self.integration_id = integ["IntegrationId"]
        else:
            resp = self.apigw.create_integration(
                ApiId=self.api_id,
                IntegrationType="AWS_PROXY",
                IntegrationUri=self.function_arn,
                PayloadFormatVersion="2.0",
                IntegrationMethod="POST",
            )
            self.integration_id = resp["IntegrationId"]

        # Cognito JWT authorizer
        authorizers = self.apigw.get_authorizers(ApiId=self.api_id)["Items"]
        authz = next((a for a in authorizers if a["Name"] == f"{self.app_name}-cognito-authorizer"), None)
        issuer = f"https://cognito-idp.{self.region}.amazonaws.com/{self.pool_id}"
        if authz:
            self.authorizer_id = authz["AuthorizerId"]
        else:
            resp = self.apigw.create_authorizer(
                ApiId=self.api_id,
                AuthorizerType="JWT",
                IdentitySource=["$request.header.Authorization"],
                Name=f"{self.app_name}-cognito-authorizer",
                JwtConfiguration={"Audience": [self.client_id], "Issuer": issuer},
            )
            self.authorizer_id = resp["AuthorizerId"]

        routes = [
            ("POST", "/auth/signup", False),
            ("POST", "/auth/confirm", False),
            ("POST", "/auth/login", False),
            ("POST", "/auth/logout", True),
            ("GET", "/health", False),
            ("POST", "/expenses", True),
            ("GET", "/expenses", True),
            ("DELETE", "/expenses/{expense_id}", True),
            ("GET", "/expenses/total", True),
            ("GET", "/expenses/most-expensive", True),
        ]
        existing_routes = {r["RouteKey"]: r for r in self.apigw.get_routes(ApiId=self.api_id)["Items"]}
        for method, path, needs_auth in routes:
            route_key = f"{method} {path}"
            if route_key in existing_routes:
                continue
            kwargs = dict(
                ApiId=self.api_id,
                RouteKey=route_key,
                Target=f"integrations/{self.integration_id}",
            )
            if needs_auth:
                kwargs["AuthorizationType"] = "JWT"
                kwargs["AuthorizerId"] = self.authorizer_id
            self.apigw.create_route(**kwargs)
            log(f"  Route added: {route_key}")

        # $default stage with auto-deploy
        stages = self.apigw.get_stages(ApiId=self.api_id)["Items"]
        if not any(s["StageName"] == "$default" for s in stages):
            self.apigw.create_stage(ApiId=self.api_id, StageName="$default", AutoDeploy=True)

        self.api_endpoint = f"https://{self.api_id}.execute-api.{self.region}.amazonaws.com"
        log(f"  API endpoint: {self.api_endpoint}")

    # ---------------------------------------------------------------- #
    # 6. CloudWatch dashboard
    # ---------------------------------------------------------------- #
    def create_dashboard(self):
        log(f"Creating CloudWatch dashboard '{self.dashboard_name}'...")
        body = {
            "widgets": [
                {"type": "metric", "x": 0, "y": 0, "width": 12, "height": 6, "properties": {
                    "title": "Total Spending (sum)", "view": "timeSeries", "stacked": False,
                    "metrics": [["SmartExpenseTracker", "TotalSpending"]],
                    "region": self.region, "stat": "Maximum", "period": 300,
                }},
                {"type": "metric", "x": 12, "y": 0, "width": 12, "height": 6, "properties": {
                    "title": "Expenses Added vs Deleted", "view": "timeSeries", "stacked": False,
                    "metrics": [
                        ["SmartExpenseTracker", "ExpensesAdded"],
                        ["SmartExpenseTracker", "ExpensesDeleted"],
                    ],
                    "region": self.region, "stat": "Sum", "period": 300,
                }},
                {"type": "metric", "x": 0, "y": 6, "width": 12, "height": 6, "properties": {
                    "title": "Sign-ups & Logins", "view": "timeSeries", "stacked": False,
                    "metrics": [
                        ["SmartExpenseTracker", "SignUps"],
                        ["SmartExpenseTracker", "Logins"],
                    ],
                    "region": self.region, "stat": "Sum", "period": 300,
                }},
                {"type": "metric", "x": 12, "y": 6, "width": 12, "height": 6, "properties": {
                    "title": "Lambda Errors & Duration", "view": "timeSeries", "stacked": False,
                    "metrics": [
                        ["AWS/Lambda", "Errors", "FunctionName", self.function_name],
                        ["AWS/Lambda", "Duration", "FunctionName", self.function_name],
                    ],
                    "region": self.region, "stat": "Average", "period": 300,
                }},
                {"type": "log", "x": 0, "y": 12, "width": 24, "height": 6, "properties": {
                    "title": "Recent Application Logs",
                    "query": f"SOURCE '/aws/lambda/{self.function_name}' | fields @timestamp, @message | sort @timestamp desc | limit 50",
                    "region": self.region, "view": "table",
                }},
            ]
        }
        self.cloudwatch.put_dashboard(DashboardName=self.dashboard_name, DashboardBody=json.dumps(body))
        log("  Dashboard published.")

    # ---------------------------------------------------------------- #
    # 7. S3 static frontend
    # ---------------------------------------------------------------- #
    def deploy_frontend(self):
        log(f"Deploying frontend to S3 bucket '{self.bucket_name}'...")
        try:
            if self.region == "us-east-1":
                self.s3.create_bucket(Bucket=self.bucket_name)
            else:
                self.s3.create_bucket(
                    Bucket=self.bucket_name,
                    CreateBucketConfiguration={"LocationConstraint": self.region},
                )
        except ClientError as e:
            if e.response["Error"]["Code"] not in ("BucketAlreadyOwnedByYou", "BucketAlreadyExists"):
                raise

        self.s3.put_public_access_block(
            Bucket=self.bucket_name,
            PublicAccessBlockConfiguration={
                "BlockPublicAcls": False, "IgnorePublicAcls": False,
                "BlockPublicPolicy": False, "RestrictPublicBuckets": False,
            },
        )
        self.s3.put_bucket_website(
            Bucket=self.bucket_name,
            WebsiteConfiguration={"IndexDocument": {"Suffix": "index.html"}, "ErrorDocument": {"Key": "index.html"}},
        )
        policy = {
            "Version": "2012-10-17",
            "Statement": [{
                "Sid": "PublicReadGetObject", "Effect": "Allow", "Principal": "*",
                "Action": "s3:GetObject", "Resource": f"arn:aws:s3:::{self.bucket_name}/*",
            }],
        }
        self.s3.put_bucket_policy(Bucket=self.bucket_name, Policy=json.dumps(policy))

        # Inject live config into the frontend before upload
        config_js = (
            "window.APP_CONFIG = {\n"
            f'  apiBaseUrl: "{self.api_endpoint}",\n'
            f'  cognitoClientId: "{self.client_id}",\n'
            f'  region: "{self.region}"\n'
            "};\n"
        )
        build_frontend = os.path.join(BUILD_DIR, "frontend")
        if os.path.exists(build_frontend):
            shutil.rmtree(build_frontend)
        shutil.copytree(FRONTEND_DIR, build_frontend)
        with open(os.path.join(build_frontend, "config.js"), "w") as f:
            f.write(config_js)

        content_types = {".html": "text/html", ".css": "text/css", ".js": "application/javascript"}
        for root, _, files in os.walk(build_frontend):
            for fname in files:
                full_path = os.path.join(root, fname)
                key = os.path.relpath(full_path, build_frontend)
                ext = os.path.splitext(fname)[1]
                self.s3.upload_file(
                    full_path, self.bucket_name, key,
                    ExtraArgs={"ContentType": content_types.get(ext, "application/octet-stream")},
                )
        self.site_url = f"http://{self.bucket_name}.s3-website-{self.region}.amazonaws.com" \
            if self.region == "us-east-1" else \
            f"http://{self.bucket_name}.s3-website.{self.region}.amazonaws.com"
        log(f"  Frontend live at: {self.site_url}")

    # ---------------------------------------------------------------- #
    def run(self):
        self.create_table()
        self.create_user_pool()
        self.create_role()
        zip_path = self.package_lambda()
        self.deploy_lambda(zip_path)
        self.create_api()
        self.create_dashboard()
        self.deploy_frontend()

        print("\n" + "=" * 70)
        print("DEPLOYMENT COMPLETE")
        print("=" * 70)
        print(f"Frontend URL   : {self.site_url}")
        print(f"API endpoint   : {self.api_endpoint}")
        print(f"Cognito Pool   : {self.pool_id}")
        print(f"Cognito Client : {self.client_id}")
        print(f"DynamoDB Table : {self.table_name}")
        print(f"CloudWatch     : https://{self.region}.console.aws.amazon.com/cloudwatch/home?region={self.region}#dashboards:name={self.dashboard_name}")
        print("=" * 70)

        with open(os.path.join(ROOT, "deployment_output.json"), "w") as f:
            json.dump({
                "frontend_url": self.site_url,
                "api_endpoint": self.api_endpoint,
                "cognito_pool_id": self.pool_id,
                "cognito_client_id": self.client_id,
                "dynamodb_table": self.table_name,
                "lambda_function": self.function_name,
                "dashboard": self.dashboard_name,
            }, f, indent=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Deploy Smart Expense Tracker to AWS")
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--app-name", default="smart-expense-tracker")
    args = parser.parse_args()
    Deployer(args.region, args.app_name).run()

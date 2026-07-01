#!/usr/bin/env python3
"""Tear down every resource deploy.py created. Reads infra/deployment_output.json."""
import argparse
import json
import os

import boto3
from botocore.exceptions import ClientError

ROOT = os.path.dirname(os.path.abspath(__file__))


def log(msg):
    print(f"[destroy] {msg}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--app-name", default="smart-expense-tracker")
    args = parser.parse_args()
    region, app_name = args.region, args.app_name

    out_path = os.path.join(ROOT, "deployment_output.json")
    info = {}
    if os.path.exists(out_path):
        with open(out_path) as f:
            info = json.load(f)

    table_name = info.get("dynamodb_table", f"{app_name}-expenses")
    function_name = info.get("lambda_function", f"{app_name}-api")
    pool_id = info.get("cognito_pool_id")
    dashboard = info.get("dashboard", f"{app_name}-dashboard")
    api_endpoint = info.get("api_endpoint", "")

    dynamodb = boto3.client("dynamodb", region_name=region)
    cognito = boto3.client("cognito-idp", region_name=region)
    iam = boto3.client("iam", region_name=region)
    lambda_client = boto3.client("lambda", region_name=region)
    apigw = boto3.client("apigatewayv2", region_name=region)
    cloudwatch = boto3.client("cloudwatch", region_name=region)
    s3 = boto3.client("s3", region_name=region)
    sts = boto3.client("sts", region_name=region)

    # API Gateway
    try:
        api_id = api_endpoint.split("//")[1].split(".")[0] if api_endpoint else None
        if api_id:
            apigw.delete_api(ApiId=api_id)
            log(f"Deleted API {api_id}")
    except ClientError as e:
        log(f"API delete skipped: {e}")

    # Lambda
    try:
        lambda_client.delete_function(FunctionName=function_name)
        log(f"Deleted Lambda {function_name}")
    except ClientError as e:
        log(f"Lambda delete skipped: {e}")

    # IAM role
    role_name = f"{app_name}-lambda-role"
    try:
        iam.delete_role_policy(RoleName=role_name, PolicyName=f"{app_name}-inline-policy")
        iam.detach_role_policy(RoleName=role_name, PolicyArn="arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole")
        iam.delete_role(RoleName=role_name)
        log(f"Deleted IAM role {role_name}")
    except ClientError as e:
        log(f"IAM role delete skipped: {e}")

    # Cognito
    if pool_id:
        try:
            cognito.delete_user_pool(UserPoolId=pool_id)
            log(f"Deleted Cognito pool {pool_id}")
        except ClientError as e:
            log(f"Cognito delete skipped: {e}")

    # DynamoDB
    try:
        dynamodb.delete_table(TableName=table_name)
        log(f"Deleted DynamoDB table {table_name}")
    except ClientError as e:
        log(f"DynamoDB delete skipped: {e}")

    # CloudWatch dashboard
    try:
        cloudwatch.delete_dashboards(DashboardNames=[dashboard])
        log(f"Deleted dashboard {dashboard}")
    except ClientError as e:
        log(f"Dashboard delete skipped: {e}")

    # S3
    bucket_name = f"{app_name}-frontend-{sts.get_caller_identity()['Account']}"
    try:
        objects = s3.list_objects_v2(Bucket=bucket_name).get("Contents", [])
        if objects:
            s3.delete_objects(Bucket=bucket_name, Delete={"Objects": [{"Key": o["Key"]} for o in objects]})
        s3.delete_bucket(Bucket=bucket_name)
        log(f"Deleted S3 bucket {bucket_name}")
    except ClientError as e:
        log(f"S3 delete skipped: {e}")

    log("Teardown complete.")


if __name__ == "__main__":
    main()

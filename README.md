# Ledger — Smart Expense Tracker (AWS-native)

A complete expense tracker with sign-up/login/sign-out, add/view/delete expenses,
running totals, most-expensive-item lookup, and live CloudWatch reporting —
built entirely on managed AWS services.

## Architecture

| Layer            | Service                              | Purpose                                      |
|-------------------|---------------------------------------|-----------------------------------------------|
| Frontend          | **S3** (static website hosting)       | Ledger-styled UI (HTML/CSS/JS, no framework)  |
| Auth              | **Cognito** (User Pool + App Client)  | Sign up, email-code confirm, login, sign out  |
| API               | **API Gateway** (HTTP API)            | All REST routes, JWT authorizer on Cognito    |
| Compute           | **Lambda** (Flask app via `aws-wsgi`) | Business logic, boto3 calls                   |
| Database          | **DynamoDB** (`user_id` + `expense_id`)| Per-user expense storage, on-demand billing  |
| Observability     | **CloudWatch** (metrics, dashboard, logs) | Spend totals, signups/logins, errors, live log table |
| IAM               | **IAM Role** (least privilege)        | Scoped to the one table, Cognito auth actions, metrics |

```
Browser (S3 static site)
   │  fetch() with Cognito JWT
   ▼
API Gateway (HTTP API, JWT authorizer)
   │  AWS_PROXY integration
   ▼
Lambda (Flask app, app.lambda_handler)
   │            │
   ▼            ▼
DynamoDB     Cognito (signup/login/logout)
   │
   ▼
CloudWatch (custom metrics + dashboard + logs)
```

## API routes

| Method | Path                        | Auth | Description                          |
|--------|------------------------------|------|---------------------------------------|
| POST   | `/auth/signup`                | No   | Create account (Cognito)              |
| POST   | `/auth/confirm`                | No   | Confirm email verification code       |
| POST   | `/auth/login`                  | No   | Returns access/id/refresh tokens      |
| POST   | `/auth/logout`                 | Yes  | Global sign-out                       |
| POST   | `/expenses`                    | Yes  | Add an expense                        |
| GET    | `/expenses`                    | Yes  | List all of the user's expenses       |
| DELETE | `/expenses/{expense_id}`       | Yes  | Delete one expense                    |
| GET    | `/expenses/total`               | Yes  | Total spend + breakdown by category   |
| GET    | `/expenses/most-expensive`      | Yes  | Single priciest item                  |
| GET    | `/health`                       | No   | Liveness check                        |

## Project layout

```
expense-tracker/
├── backend/
│   ├── app.py            # Flask app + Lambda handler
│   └── requirements.txt
├── infra/
│   ├── deploy.py         # One-shot boto3 deployment of everything
│   └── destroy.py        # Tears down every resource it created
└── frontend/
    ├── index.html
    ├── style.css
    ├── app.js
    └── config.js          # auto-overwritten by deploy.py with live URLs
```

## Prerequisites

- An AWS account with credentials configured (`aws configure`, or env vars).
- Your IAM user/role needs permissions for DynamoDB, Cognito, IAM (role
  creation), Lambda, API Gateway v2, CloudWatch, and S3.
- Python 3.10+ and `pip` locally to package the Lambda bundle.

## Deploy everything with one command

```bash
cd expense-tracker/infra
python deploy.py --region us-east-1 --app-name smart-expense-tracker
```

This will, in order:
1. Create the DynamoDB table (`user_id` partition key, `expense_id` sort key, pay-per-request).
2. Create a Cognito User Pool + App Client (email as username, password policy enforced).
3. Create an IAM role scoped to exactly that table + Cognito auth actions + `cloudwatch:PutMetricData`.
4. Install backend dependencies, zip the Flask app, create/update the Lambda function.
5. Create an API Gateway HTTP API with a Cognito JWT authorizer and wire up every route.
6. Publish a CloudWatch dashboard (`smart-expense-tracker-dashboard`) with spend totals,
   add/delete counts, signup/login counts, Lambda errors/duration, and a live log table.
7. Create a public S3 static-website bucket, inject the live API URL into `config.js`,
   and upload the frontend.

At the end it prints (and saves to `infra/deployment_output.json`) the frontend URL,
API endpoint, Cognito IDs, and a direct link to the CloudWatch dashboard.

Re-running `deploy.py` is safe — every step checks for existing resources and
updates them instead of failing.

## Tear down

```bash
cd expense-tracker/infra
python destroy.py --region us-east-1 --app-name smart-expense-tracker
```

## Local development (no AWS needed for the UI shell)

```bash
cd expense-tracker/backend
pip install -r requirements.txt
export EXPENSES_TABLE=smart-expense-tracker-expenses
export COGNITO_USER_POOL_ID=<pool-id>
export COGNITO_CLIENT_ID=<client-id>
python app.py   # serves Flask on :5000
```
Then open `frontend/index.html` directly (it defaults to `http://localhost:5000`
in `config.js`) — note local mode falls back to verifying tokens via
`cognito-idp:GetUser` instead of the API Gateway JWT authorizer claims.

## Notes & design choices

- **Why Lambda + `aws-wsgi` instead of EC2/Elastic Beanstalk?** Keeps the whole
  stack serverless and pay-per-use, matches "use AWS services wherever
  possible," and the same `app.py` still runs locally with plain `flask run`.
- **Why DynamoDB single-table per-user partition?** `user_id` as the partition
  key means every query is automatically scoped to the signed-in user — no
  cross-user data leakage is possible even if the API were misused.
- **CloudWatch reporting**: custom metrics (`SmartExpenseTracker` namespace)
  track `TotalSpending`, `ExpensesAdded`, `ExpensesDeleted`, `SignUps`,
  `Logins`, plus per-category spend. The dashboard combines these with
  built-in Lambda metrics and a Logs Insights query for live application logs.
- **S3** hosts the static frontend as a public website bucket (no CloudFront,
  to keep the stack to a single command and free-tier friendly — add
  CloudFront separately if you want HTTPS/CDN on the frontend).

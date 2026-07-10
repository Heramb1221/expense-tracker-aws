# Ledger — Smart Expense Tracker

> An AWS-native expense tracking application with Cognito authentication, JWT-protected APIs, per-user DynamoDB storage, serverless Flask business logic, and live CloudWatch reporting — deployed through a single idempotent Python provisioning workflow.

![AWS](https://img.shields.io/badge/AWS-Cloud_Native-FF9900?style=flat-square&logo=amazonwebservices&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=flat-square&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-Lambda_Backend-000000?style=flat-square&logo=flask&logoColor=white)
![Amazon Cognito](https://img.shields.io/badge/Amazon-Cognito-FF9900?style=flat-square&logo=amazonaws&logoColor=white)
![DynamoDB](https://img.shields.io/badge/Amazon-DynamoDB-4053D6?style=flat-square&logo=amazondynamodb&logoColor=white)
![CloudWatch](https://img.shields.io/badge/Amazon-CloudWatch-FF4F8B?style=flat-square&logo=amazoncloudwatch&logoColor=white)
![Status](https://img.shields.io/badge/Status-Active_Development-success?style=flat-square)

---

## About The Project

Ledger is an AWS-native smart expense tracker that provides account registration, email-code confirmation, login, logout, expense creation, expense listing, expense deletion, running totals, category breakdowns, most-expensive-item lookup, and live operational reporting.

The frontend is a framework-free HTML, CSS, and JavaScript application hosted through Amazon S3 static website hosting. Users authenticate through Amazon Cognito, and protected API requests carry Cognito-issued JWTs to Amazon API Gateway.

API Gateway uses a JWT authorizer for protected routes and forwards accepted requests to an AWS Lambda function. The Lambda runtime hosts the Flask application through `aws-wsgi`, allowing the same application structure to support both AWS Lambda execution and local Flask development.

Expense records are stored in Amazon DynamoDB using a composite key design:

```text
Partition key: user_id
Sort key:      expense_id
```

This makes the signed-in user's identity part of the primary data access pattern. Expense queries are scoped to a user partition instead of reading a shared unpartitioned collection.

The application also publishes custom business metrics to Amazon CloudWatch. A generated CloudWatch dashboard combines expense activity, authentication activity, Lambda operational metrics, and live application logs.

The complete stack is provisioned by a Python `boto3` deployment script that creates or updates the required AWS resources, packages the backend, configures API routes and authorization, injects the live API URL into the frontend configuration, uploads the static site, and saves deployment outputs.

---

## Project Type

**Cloud / Serverless / Full-Stack / FinTech-Style Application** — AWS-native expense tracking system combining Cognito authentication, API Gateway JWT authorization, Lambda-hosted Flask business logic, DynamoDB persistence, CloudWatch observability, S3 static hosting, and automated infrastructure provisioning.

---

## Project Status

**Active Development** — Core authentication, expense management, analytics endpoints, CloudWatch reporting, static frontend hosting, automated deployment, and teardown workflows are implemented.

The current architecture uses:

- Amazon S3 static website hosting
- Amazon Cognito User Pool authentication
- API Gateway HTTP API
- Cognito JWT authorization
- AWS Lambda
- Flask through `aws-wsgi`
- Amazon DynamoDB
- Amazon CloudWatch
- IAM least-privilege scoping for application resources
- Python + `boto3` provisioning

The default deployment example targets:

```text
us-east-1
```

The deployment script accepts a region argument.

---

## Why I Built This

The goal was to build an expense tracker where AWS services are responsible for identity, authorization, compute, persistence, hosting, and observability instead of treating the cloud as only a deployment target.

The technical objectives were:

- Build a complete authentication lifecycle with Cognito
- Protect API routes with JWT authorization
- Keep expense records isolated by authenticated user
- Run Flask business logic inside AWS Lambda
- Preserve local Flask development capability
- Use DynamoDB around a user-scoped access pattern
- Calculate total spending and category breakdowns
- Implement most-expensive-item lookup
- Publish custom business metrics to CloudWatch
- Combine business and operational telemetry in one dashboard
- Host a framework-free frontend on S3
- Inject live deployment configuration automatically
- Provision the stack through Python and `boto3`
- Make deployment safe to re-run
- Automate infrastructure teardown

---

## Features

### Authentication

- **User signup** — Create an account through Amazon Cognito
- **Email confirmation** — Confirm registration with a verification code
- **User login** — Receive Cognito access, ID, and refresh tokens
- **Protected routes** — API Gateway JWT authorizer validates protected requests
- **Global sign-out** — Authenticated logout flow
- **Local development fallback** — Local mode can verify the access token through Cognito `GetUser`

### Expense Management

- **Add expense**
- **View all user expenses**
- **Delete expense by ID**
- **Calculate total spending**
- **Break spending down by category**
- **Find the most expensive item**
- **Per-user data partitioning**

### Observability

- **Custom CloudWatch metrics**
- **Total spending metric**
- **Expense-added count**
- **Expense-deleted count**
- **Signup count**
- **Login count**
- **Per-category spending metrics**
- **Lambda error monitoring**
- **Lambda duration monitoring**
- **Live application log table**
- **Generated CloudWatch dashboard**

### Infrastructure

- **One-command deployment**
- **Idempotent resource creation/update**
- **Automatic backend dependency packaging**
- **Automatic Lambda ZIP generation**
- **Automatic API route wiring**
- **Automatic JWT authorizer configuration**
- **Automatic frontend configuration injection**
- **Automatic S3 frontend upload**
- **Generated deployment output file**
- **Automated teardown**

---

## Tech Stack

| Layer | Technology | Why |
|---|---|---|
| Cloud Platform | AWS | Managed identity, compute, storage, APIs, hosting, and observability |
| Frontend | HTML + CSS + JavaScript | Framework-free Ledger-style UI |
| Frontend Hosting | Amazon S3 Static Website Hosting | Simple static deployment |
| Authentication | Amazon Cognito User Pool | Managed signup, confirmation, login, and sign-out |
| API Layer | API Gateway HTTP API | Public API entry point |
| API Authorization | Cognito JWT Authorizer | Protects authenticated routes |
| Compute | AWS Lambda | Serverless backend execution |
| Web Framework | Flask | Business logic and local development |
| Lambda Adapter | `aws-wsgi` | Adapts Flask WSGI requests to Lambda events |
| Database | Amazon DynamoDB | Per-user expense persistence with on-demand billing |
| Observability | Amazon CloudWatch | Metrics, dashboards, logs, and Logs Insights |
| IAM | AWS IAM | Scoped application permissions |
| Provisioning | Python + `boto3` | Creates, updates, and destroys AWS resources |
| Language | Python 3.10+ | Backend and infrastructure automation |

---

## Architecture

```text
 Browser
 S3 Static Website
      │
      │  signup / confirm / login
      │  expense API requests
      │  Cognito JWT on protected routes
      ▼
 API Gateway (HTTP API)
      │
      ├── Public routes
      │     ├── POST /auth/signup
      │     ├── POST /auth/confirm
      │     ├── POST /auth/login
      │     └── GET  /health
      │
      └── Protected routes
            │
            ▼
      Cognito JWT Authorizer
            │
            ▼
 Lambda
 Flask application via aws-wsgi
      │
      ├──► DynamoDB
      │      user_id + expense_id
      │
      ├──► Cognito
      │      signup / login / logout actions
      │
      └──► CloudWatch
             custom application metrics


 CloudWatch Dashboard
      │
      ├──► Custom business metrics
      ├──► Lambda errors
      ├──► Lambda duration
      └──► Live application logs
```

---

## Request & Processing Flow

### Signup Flow

1. Browser sends `POST /auth/signup`.
2. API Gateway forwards the public request to Lambda.
3. Flask business logic calls Amazon Cognito.
4. Cognito creates the user.
5. Cognito sends an email verification code.
6. The application records the signup metric in CloudWatch.

### Confirmation Flow

1. User enters the email verification code.
2. Browser sends `POST /auth/confirm`.
3. Lambda calls Cognito confirmation APIs.
4. Cognito confirms the account.

### Login Flow

1. Browser sends credentials to `POST /auth/login`.
2. Lambda authenticates through Cognito.
3. Cognito returns access, ID, and refresh tokens.
4. The application returns the authentication result.
5. A login metric is published to CloudWatch.

### Protected Expense Flow

1. Browser sends a request with a Cognito JWT.
2. API Gateway JWT authorizer validates the token.
3. API Gateway forwards an accepted request to Lambda.
4. The application resolves the authenticated user identity.
5. DynamoDB operations use the user's `user_id` partition.
6. The response returns only the relevant user's expense data.

### Reporting Flow

1. Expense operations execute in Lambda.
2. Application metrics are published to the `SmartExpenseTracker` namespace.
3. Lambda automatically emits operational metrics.
4. Application logs are written to CloudWatch Logs.
5. The CloudWatch dashboard combines business and operational signals.

---

## Why Lambda + `aws-wsgi` Instead Of EC2

The backend uses Flask, but the production AWS path runs through Lambda.

```text
API Gateway
    │
    ▼
Lambda Event
    │
    ▼
aws-wsgi
    │
    ▼
Flask Application
```

### Benefits

- No continuously running application server
- Pay-per-use compute model
- Managed scaling
- Same Flask application structure can run locally
- No EC2 patching or instance administration
- Fits the AWS-native architecture

### Tradeoffs

- WSGI adaptation adds an integration layer
- Cold starts remain possible
- Flask is not inherently Lambda-native
- Long-running workloads do not fit Lambda well
- Deployment bundles must include required dependencies

---

## Why Cognito + API Gateway JWT Authorization

Authentication and API authorization are separated into managed responsibilities.

```text
User
  │
  ▼
Cognito Authentication
  │
  ▼
JWT
  │
  ▼
API Gateway JWT Authorizer
  │
  ▼
Protected Lambda Route
```

### Benefits

- Password lifecycle is delegated to Cognito
- Email-code confirmation is managed
- Protected routes reject invalid tokens before normal business logic executes
- Lambda does not need to implement a custom password database
- The API remains stateless

### Tradeoffs

- Cognito configuration adds infrastructure complexity
- Token lifecycle must be handled correctly by the frontend
- Logout and refresh semantics require careful implementation
- API Gateway authorizer configuration must match issuer and audience settings

---

## Why DynamoDB Uses `user_id` + `expense_id`

The table uses:

```text
PK: user_id
SK: expense_id
```

This matches the core application query:

> List the expenses belonging to the authenticated user.

Conceptually:

```text
user-123
├── expense-a
├── expense-b
└── expense-c

user-456
├── expense-d
└── expense-e
```

### Benefits

- Efficient per-user queries
- User identity is part of the primary access pattern
- No full-table scan is required for normal user expense listing
- Expense IDs remain independently addressable inside a user partition
- On-demand billing simplifies capacity management

### Important Security Note

The key design supports user isolation, but the schema alone does not guarantee that cross-user access is impossible. The backend must always derive or validate `user_id` from trusted authenticated identity claims and must not trust a caller-supplied user ID.

---

## CloudWatch Reporting Design

Ledger publishes custom metrics under:

```text
SmartExpenseTracker
```

The described metrics include:

- `TotalSpending`
- `ExpensesAdded`
- `ExpensesDeleted`
- `SignUps`
- `Logins`
- Per-category spending

The generated dashboard also combines built-in Lambda telemetry and application logs.

Conceptually:

```text
Application Activity
       │
       ├──► CloudWatch Custom Metrics
       │       ├── spending
       │       ├── expense operations
       │       └── auth activity
       │
       ├──► Lambda Metrics
       │       ├── errors
       │       └── duration
       │
       └──► CloudWatch Logs
               └── Logs Insights query
```

### Why This Matters

A normal expense tracker only exposes user-facing CRUD behavior. Ledger also exposes operational and business telemetry, making observability part of the application architecture.

---

## AWS Services Used

| AWS Service | Responsibility |
|---|---|
| Amazon S3 | Hosts the static frontend |
| Amazon Cognito | User signup, confirmation, login, and sign-out |
| API Gateway | Exposes HTTP API routes |
| API Gateway JWT Authorizer | Protects authenticated routes |
| AWS Lambda | Runs Flask business logic |
| Amazon DynamoDB | Stores per-user expenses |
| Amazon CloudWatch | Stores metrics, dashboards, and logs |
| AWS IAM | Grants scoped runtime permissions |

---

## API Routes

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/auth/signup` | No | Create account through Cognito |
| `POST` | `/auth/confirm` | No | Confirm email verification code |
| `POST` | `/auth/login` | No | Return access, ID, and refresh tokens |
| `POST` | `/auth/logout` | Yes | Global sign-out |
| `POST` | `/expenses` | Yes | Add an expense |
| `GET` | `/expenses` | Yes | List authenticated user's expenses |
| `DELETE` | `/expenses/{expense_id}` | Yes | Delete one expense |
| `GET` | `/expenses/total` | Yes | Return total spend and category breakdown |
| `GET` | `/expenses/most-expensive` | Yes | Return the most expensive item |
| `GET` | `/health` | No | Liveness check |

---

## Authentication Design

### Signup

```text
POST /auth/signup
        │
        ▼
Lambda / Flask
        │
        ▼
Amazon Cognito
        │
        ▼
Email verification code
```

### Confirmation

```text
POST /auth/confirm
        │
        ▼
Confirm verification code
        │
        ▼
Cognito account confirmed
```

### Login

```text
POST /auth/login
        │
        ▼
Cognito authentication
        │
        ▼
Access Token
ID Token
Refresh Token
```

### Protected Request

```http
Authorization: Bearer <cognito-jwt>
```

API Gateway validates the JWT for protected routes before forwarding accepted requests to Lambda.

---

## Data Storage Design

### DynamoDB Table

The expense table uses a composite primary key:

```text
Partition key: user_id
Sort key:      expense_id
Billing mode:  PAY_PER_REQUEST
```

Conceptual expense item:

```text
{
  user_id,
  expense_id,
  amount,
  category,
  description,
  created_at
}
```

The exact attributes are defined by the repository implementation.

### Access Patterns

The architecture supports the following core operations:

```text
1. Add an expense for a user
2. List all expenses for a user
3. Delete one expense inside a user partition
4. Calculate total spending
5. Group spending by category
6. Find the most expensive expense
```

---

## Project Structure

```text
expense-tracker/
├── backend/
│   ├── app.py
│   │   └── Flask app + Lambda handler
│   └── requirements.txt
│
├── infra/
│   ├── deploy.py
│   │   └── idempotent boto3 deployment
│   ├── destroy.py
│   │   └── infrastructure teardown
│   └── deployment_output.json
│       └── generated deployment outputs
│
└── frontend/
    ├── index.html
    ├── style.css
    ├── app.js
    └── config.js
        └── overwritten by deploy.py with live API URL
```

---

## Prerequisites

- AWS account
- AWS credentials configured locally
- Python 3.10+
- `pip`
- Permissions for:
  - DynamoDB
  - Cognito
  - IAM role creation/configuration
  - Lambda
  - API Gateway v2
  - CloudWatch
  - S3

Configure credentials:

```bash
aws configure
```

> AWS services are usage-based. Review current pricing and your account's Free Tier eligibility before deployment.

---

## Installation

### 1. Clone The Repository

```bash
git clone <your-repository-url>
cd expense-tracker
```

### 2. Verify Python

```bash
python --version
```

Expected:

```text
Python 3.10+
```

### 3. Verify AWS Credentials

```bash
aws sts get-caller-identity
```

If credentials are not configured:

```bash
aws configure
```

---

## Deploy Everything With One Command

From the infrastructure directory:

```bash
cd expense-tracker/infra
python deploy.py --region us-east-1 --app-name smart-expense-tracker
```

The deployment workflow performs the following operations:

1. Creates the DynamoDB table with `user_id` partition key, `expense_id` sort key, and pay-per-request billing.
2. Creates a Cognito User Pool and App Client.
3. Configures email-based account behavior and password policy.
4. Creates an IAM role scoped to required application actions.
5. Installs backend dependencies.
6. Packages the Flask backend.
7. Creates or updates the Lambda function.
8. Creates an API Gateway HTTP API.
9. Creates the Cognito JWT authorizer.
10. Wires public and protected routes.
11. Publishes the CloudWatch dashboard.
12. Creates the S3 static website bucket.
13. Injects the live API URL into `frontend/config.js`.
14. Uploads frontend assets.
15. Writes deployment outputs.

---

## Deployment Output

At completion, the deployment script prints and saves information to:

```text
infra/deployment_output.json
```

The described output includes:

- Frontend URL
- API endpoint
- Cognito identifiers
- CloudWatch dashboard link

> Review generated deployment files before committing them publicly. Even when values are not passwords, environment-specific infrastructure identifiers can reveal deployment details.

---

## Idempotent Deployment

Re-running:

```bash
python deploy.py --region us-east-1 --app-name smart-expense-tracker
```

is designed to be safe.

Each deployment step checks for existing resources and updates or reuses them instead of blindly creating duplicates.

### Benefits

- Recover from partial deployment failures
- Redeploy updated Lambda code
- Refresh frontend configuration
- Reuse existing infrastructure
- Reduce manual cleanup after interrupted runs

---

## Usage

### Create An Account

1. Open the deployed S3 frontend URL.
2. Sign up with an email account.
3. Receive the Cognito verification code.
4. Confirm the account.
5. Log in.

### Add Expenses

1. Enter expense details.
2. Submit the form.
3. The browser sends the Cognito JWT.
4. API Gateway validates the token.
5. Lambda writes the expense to the authenticated user's DynamoDB partition.
6. CloudWatch metrics are updated.

### View Expenses

1. Request `GET /expenses`.
2. The API resolves the authenticated user.
3. DynamoDB queries that user's partition.
4. The frontend renders the result.

### View Analytics

Use:

```text
GET /expenses/total
```

for total spending and category breakdown.

Use:

```text
GET /expenses/most-expensive
```

for the highest-cost expense item.

---

## Local Development

### Backend

```bash
cd expense-tracker/backend
pip install -r requirements.txt
```

Set environment variables:

```bash
export EXPENSES_TABLE=smart-expense-tracker-expenses
export COGNITO_USER_POOL_ID=<pool-id>
export COGNITO_CLIENT_ID=<client-id>
```

Run Flask:

```bash
python app.py
```

The local backend serves on:

```text
http://localhost:5000
```

### Frontend

Open:

```text
frontend/index.html
```

The provided design states that local `config.js` defaults to:

```text
http://localhost:5000
```

### Local Authentication Difference

In AWS:

```text
API Gateway JWT Authorizer
        │
        ▼
Lambda receives authorized request
```

In local development:

```text
Flask
  │
  ▼
Cognito GetUser
  │
  ▼
Token verification fallback
```

This preserves local development without reproducing API Gateway locally.

---

## Frontend Hosting Strategy

The frontend uses S3 static website hosting.

### Why S3

- No frontend server process
- Simple deployment
- Low operational overhead
- Works naturally for HTML, CSS, and JavaScript
- Deployment script can upload assets directly
- `config.js` can be generated with the live API URL

### Current Limitation

S3 static website endpoints do not provide the same HTTPS/CDN architecture as S3 behind CloudFront.

For production, consider:

```text
S3 Private Origin
      │
      ▼
CloudFront
      │
      ▼
HTTPS + CDN
```

---

## Screenshots

Add screenshots after capturing the deployed UI.

| Preview | Description |
|---|---|
| <img width="1917" height="870" alt="image" src="https://github.com/user-attachments/assets/5806f65c-54d4-4608-8190-e1ab8f312fe0" /> | **Signup / Login Interface** |
| <img width="1900" height="867" alt="image" src="https://github.com/user-attachments/assets/ff76490d-708b-46d8-9b2c-1c7beac5a5a1" /> | **Expense Dashboard** |
| <img width="535" height="490" alt="image" src="https://github.com/user-attachments/assets/1f5abc44-68b0-49b3-bff2-d1df11a55319" /> | **Add Expense Flow / Category Breakdown** |

---

## Performance Considerations

**User-partitioned DynamoDB queries** — Normal expense listing targets one `user_id` partition instead of scanning the entire table.

**On-demand billing** — Removes manual read/write capacity provisioning for a variable-load project.

**API Gateway JWT authorization** — Invalid protected requests can be rejected at the API boundary.

**Lambda compute** — Eliminates continuously running backend servers but introduces possible cold starts.

**Flask through WSGI adaptation** — Preserves Flask compatibility at the cost of an adapter layer.

**Aggregation endpoints** — Total, category breakdown, and most-expensive calculations may become increasingly expensive as the number of expenses in a user's partition grows if computed by reading all user expenses per request.

**Custom metrics** — CloudWatch metric publishing improves visibility but adds service calls and can add cost at scale.

**Static frontend** — S3 efficiently serves static assets, but the current website-hosting approach does not provide CloudFront caching or HTTPS CDN delivery.

---


## Tradeoffs & Limitations

| Decision | Tradeoff |
|---|---|
| Cognito authentication | Managed identity; additional AWS configuration complexity |
| API Gateway JWT authorizer | Strong API boundary; issuer/audience configuration must be correct |
| Flask on Lambda | Familiar framework and local development; adapter and cold-start overhead |
| `aws-wsgi` | Reuses WSGI app; adds compatibility layer |
| DynamoDB composite key | Efficient user queries; analytics require deliberate access patterns |
| On-demand billing | Simple capacity management; may cost more at sustained predictable scale |
| S3 static website hosting | Simple and low-ops; no built-in CloudFront HTTPS/CDN architecture |
| Custom CloudWatch metrics | Strong visibility; additional calls and potential cost |
| One-command provisioning | Convenient; custom infrastructure code requires maintenance |
| Runtime aggregation | Simple implementation; cost grows with per-user expense count |

---

## Known Issues

- The S3 static website architecture does not include CloudFront.
- Production HTTPS/CDN delivery is not part of the current frontend design.
- Lambda cold starts may affect some requests.
- Flask requires a WSGI-to-Lambda adapter.
- Total/category/most-expensive calculations may become inefficient for users with large expense histories depending on implementation.
- Custom CloudWatch metrics can create additional cost.
- Local authentication behavior differs from deployed API Gateway authorization.
- Generated deployment files contain environment-specific resource identifiers.
- Production-grade financial applications require stronger validation, auditability, retention, and security controls than a portfolio expense tracker.

---

## Challenges Faced

### Integrating Flask With Lambda

Flask expects WSGI requests while Lambda receives event payloads. The `aws-wsgi` adapter bridges these execution models while preserving local Flask development.

### Managed Authentication

Cognito handles account lifecycle, but the application still needs correct signup, confirmation, login, logout, token handling, and API authorization behavior.

### Identity-Scoped Data Access

The core security requirement is that one user must not access another user's expenses. The data model and backend authorization logic must agree on the trusted user identity.

### Idempotent AWS Provisioning

The deployment workflow creates resources with dependencies across DynamoDB, Cognito, IAM, Lambda, API Gateway, CloudWatch, and S3. Re-runs must update existing infrastructure instead of failing or duplicating resources.

### Observability Beyond Logs

The application tracks both operational telemetry and domain activity. This requires defining meaningful custom metrics rather than relying only on Lambda logs.

### Dynamic Frontend Configuration

The deployed API endpoint is not known until provisioning creates API Gateway. The deployment script therefore updates `config.js` before publishing frontend assets.

---

## What I Learned

- How Amazon Cognito manages signup, confirmation, login, and sign-out
- How API Gateway JWT authorizers protect routes
- How authenticated identity should drive DynamoDB access
- How composite DynamoDB keys support user-scoped queries
- How Flask can run in Lambda through a WSGI adapter
- How Lambda differs from a continuously running web server
- How to publish custom CloudWatch metrics
- How to combine business metrics with Lambda operational metrics
- How CloudWatch Logs Insights supports live log analysis
- How S3 static website hosting works
- How deployment scripts can inject environment-specific frontend configuration
- How idempotent provisioning improves recovery from partial failures
- Why least-privilege IAM design matters
- Why a database key schema supports but does not replace authorization
- How serverless architecture changes performance and cost tradeoffs

---

## Tear Down

From the infrastructure directory:

```bash
cd expense-tracker/infra
python destroy.py --region us-east-1 --app-name smart-expense-tracker
```

After teardown, inspect the AWS console and verify removal of resources created by the deployment workflow.

---

## Contact

**Heramb Chaudhari**

[![GitHub](https://img.shields.io/badge/GitHub-Heramb1221-black?style=for-the-badge&logo=github)](https://github.com/Heramb1221)

[![LinkedIn](https://img.shields.io/badge/LinkedIn-Heramb%20Chaudhari-blue?style=for-the-badge&logo=linkedin)](https://www.linkedin.com/in/heramb-chaudhari/)

[![Email](https://img.shields.io/badge/Email-hchaudhari1221%40gmail.com-red?style=for-the-badge&logo=gmail)](mailto:hchaudhari1221@gmail.com)

---

*Built with Amazon Cognito, API Gateway, AWS Lambda, Flask, DynamoDB, CloudWatch, S3, IAM, Python, and boto3.*

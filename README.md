# Cloud-Based Expense Tracker with Budget Alerts

A Flask web application for recording income and expenses, setting monthly budgets, storing
receipts in **Amazon S3**, and receiving **Amazon SNS** email alerts when spending crosses a budget.
It is deployed on AWS behind an **Application Load Balancer** with an **Auto Scaling group** of
**EC2** instances (Nginx + Gunicorn), a **RDS PostgreSQL** database, least-privilege **IAM**, a
private **VPC** network and **CloudWatch** monitoring — all defined as code in one CloudFormation
template.

> College project — B.Tech CSE (Cloud Computing specialization), UPES Dehradun.
> Viva notes: [`docs/VIVA.md`](docs/VIVA.md) · Costs & shutdown: [`docs/COST_AND_CLEANUP.md`](docs/COST_AND_CLEANUP.md)

---

## Contents
1. [Project overview](#1-project-overview) · 2. [Features](#2-features) · 3. [Technology stack](#3-technology-stack) ·
4. [Architecture](#4-architecture) · 5. [Local installation](#5-local-installation) ·
6. [Environment variables](#6-environment-variables) · 7. [Database setup](#7-database-setup) ·
8. [Running locally](#8-running-locally) · 9. [AWS deployment](#9-aws-deployment) ·
10. [S3](#10-s3-configuration) · 11. [SNS](#11-sns-configuration) · 12. [RDS](#12-rds-configuration) ·
13. [EC2](#13-ec2-deployment) · 14. [Load balancer](#14-load-balancer-configuration) ·
15. [Auto Scaling](#15-auto-scaling) · 16. [IAM](#16-iam-configuration) · 17. [CloudWatch](#17-cloudwatch) ·
18. [Security](#18-security-considerations) · 19. [Testing](#19-testing) ·
20. [Project structure](#20-project-structure) · 21. [Future scope](#21-future-scope)

---

## 1. Project overview

Many people don't know where their money goes each month. This app lets a user log every
income and expense, see category-wise charts, set a monthly spending limit (overall and per
category), keep receipts safely in the cloud, and get **one** email the moment they overspend.

The project's second goal is to demonstrate core cloud-computing concepts on real AWS
infrastructure: virtualization (EC2), IaaS vs managed services, elasticity, horizontal
scaling, load balancing, object storage, managed databases, IAM, network security and monitoring.

## 2. Features

| Area | What it does |
|---|---|
| Accounts | Register, log in, log out, "keep me signed in", password hashing (scrypt), CSRF protection |
| Transactions | Add / edit / delete income and expenses with amount, category, date, note and optional receipt |
| Categories | Expense: Food, Shopping, Transportation, Entertainment, Bills, Healthcare, Education, Rent, Travel, Other · Income: Salary, Freelance, Investment, Gift, Refund, Other (form switches lists automatically) |
| History | Paginated list with search (notes), filter by type, category, month and date range |
| Dashboard | Month income, expenses, net, overall balance, budget, remaining, % used, recent transactions, doughnut chart by category, 6-month income-vs-expense bar chart (Chart.js, real data), month switcher |
| Budgets | Overall monthly budget plus optional per-category budgets; progress bars and states **Safe**, **Approaching limit** (≥ 80 %), **Budget exceeded** — each shown with icon + text, not just colour |
| Alerts | Amazon SNS email when spending crosses a budget — sent once per crossing, never on page reloads |
| Receipts | JPG / JPEG / PNG / PDF up to 5 MB, validated by extension **and** file signature, stored in private S3 with SSE encryption, opened via 5-minute presigned URLs |
| Export | CSV export of the current filtered view (Excel-friendly, formula-injection safe) |
| Ops | `/health` endpoint for the ALB, structured request logs, CloudWatch alarms and dashboard |
| UI | Responsive (desktop + mobile), sidebar navigation, toasts, confirmation dialogs, empty states |

## 3. Technology stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11+, Flask 3, Flask Blueprints, SQLAlchemy 2 (Flask-SQLAlchemy), Flask-Login, Flask-WTF (forms + CSRF) |
| Frontend | HTML5, CSS3, JavaScript, Bootstrap 5.3, Bootstrap Icons, Chart.js 4 (all bundled in `app/static/vendor`, no CDN) |
| Database | PostgreSQL (Amazon RDS) in production · SQLite for quick local development |
| Web server | Gunicorn (gthread workers) behind Nginx reverse proxy, managed by systemd |
| AWS | EC2, Auto Scaling, Application Load Balancer, VPC, Security Groups, RDS, S3, SNS, IAM, Secrets Manager, CloudWatch (logs, metrics, alarms, dashboard), Systems Manager Session Manager, CloudFormation |
| AWS SDK | boto3 |
| Testing | pytest, moto (AWS mocks), Playwright (browser checks) |

## 4. Architecture

```
                               Internet (users)
                                     |
                                     v  HTTP :80
                     +-------------------------------+
                     |  Application Load Balancer    |  public subnets, 2 AZs
                     |  health check: GET /health    |  SG: 80 from 0.0.0.0/0
                     +---------------+---------------+
                                     |  only ALB SG -> port 80
              +----------------------+-----------------------+
              |        Auto Scaling Group (min 1, max 3)     |  target tracking: CPU 50 %
              |                                              |
              |  +------------------+   +------------------+ |
              |  | EC2 t3.micro     |   | EC2 t3.micro     | |  Amazon Linux 2023
              |  | Nginx :80        |   | Nginx :80        | |  IAM role (no keys on disk)
              |  |  -> Gunicorn     |   |  -> Gunicorn     | |  IMDSv2, no SSH
              |  |   -> Flask app   |   |   -> Flask app   | |
              |  +--------+---------+   +---------+--------+ |
              +-----------|-----------------------|----------+
                          |                       |
        +-----------------+------+----------------+-------------------+
        |                        |                |                   |
        v :5432                  v                v                   v
 +---------------+     +-----------------+  +-------------+  +------------------+
 | RDS PostgreSQL|     | S3 bucket       |  | SNS topic   |  | Secrets Manager  |
 | private subnet|     | receipts/user_N |  | budget      |  | DB password,     |
 | SG: app only  |     | private, SSE    |  | alerts ->   |  | Flask SECRET_KEY |
 +---------------+     | presigned URLs  |  | email       |  +------------------+
                       +-----------------+  +-------------+
                                     ^
                                     |  logs, metrics, alarms -> SNS ops topic -> email
                            +--------+---------+
                            |    CloudWatch    |
                            +------------------+
```

Request flow: **Browser → ALB → Nginx → Gunicorn → Flask → RDS / S3 / SNS**.
Every EC2 instance is identical and stateless: users and transactions live in RDS, receipts in
S3, and sessions in signed cookies — so the ALB can send any request to any instance, and the
Auto Scaling group can add, remove or replace instances without losing data.

## 5. Local installation

Prerequisites: Python 3.11+ and Git. (Windows: use PowerShell; macOS/Linux: use a terminal.)

```powershell
cd Documents\cloud-expense-tracker
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env            # macOS/Linux: cp .env.example .env
```

Then edit `.env` and set `SECRET_KEY` (generate one with
`python -c "import secrets; print(secrets.token_hex(32))"`).

## 6. Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `FLASK_CONFIG` | no | `development` (default), `production` or `testing` |
| `SECRET_KEY` | **yes in production** | Signs session cookies and CSRF tokens |
| `DATABASE_URL` | **yes in production** | e.g. `postgresql+psycopg2://user:pass@host:5432/expensetracker`. Empty locally → SQLite in `instance/` |
| `AWS_REGION` | no | Default `ap-south-1` (Mumbai) |
| `S3_BUCKET_NAME` | no | Empty → receipts saved under `instance/uploads` (local dev only) |
| `SNS_TOPIC_ARN` | no | Empty → alerts are written to the log instead of emailed |
| `CURRENCY_SYMBOL` | no | Default `₹` |
| `MAX_RECEIPT_MB` | no | Default `5` |
| `BUDGET_WARNING_PERCENT` | no | Default `80` (when "Approaching limit" starts) |
| `PROXY_COUNT` | no | Reverse proxies in front of Gunicorn (production default 2: ALB + Nginx) |
| `SESSION_COOKIE_SECURE` | no | Set `true` once you serve the site over HTTPS |

`.env` is git-ignored. On AWS, no `.env` file is committed or copied: each instance builds
`/etc/expense-tracker.env` (mode 600) at boot from **Secrets Manager**, and AWS credentials come
from the **IAM instance role**, never from access keys.

## 7. Database setup

Tables are created automatically on start-up (`AUTO_CREATE_DB=true`), or explicitly:

```powershell
flask --app run init-db
flask --app run seed-demo --email demo@example.com   # optional sample data; prompts for a password
```

Schema (foreign keys with `ON DELETE CASCADE`, check constraints for positive amounts and valid types):

| Table | Key columns |
|---|---|
| `users` | id, name, email (unique), password_hash, created_at |
| `transactions` | id, user_id → users, transaction_type (income/expense), amount NUMERIC(12,2), category, transaction_date, note, receipt_key (S3 key), receipt_filename, created_at, updated_at |
| `budgets` | id, user_id → users, year, month, category (NULL = overall), monthly_limit, alert_sent, alert_sent_at — unique per user/month/category |

Switching SQLite → PostgreSQL needs only `DATABASE_URL`; no code changes.

## 8. Running locally

```powershell
python run.py                    # development server on http://127.0.0.1:5000
```

Production-style (Linux/macOS/WSL — Gunicorn does not run on native Windows):

```bash
FLASK_CONFIG=production SECRET_KEY=... DATABASE_URL=... gunicorn -c gunicorn.conf.py wsgi:app
```

Optional Docker (Nginx → Gunicorn → PostgreSQL): set `SECRET_KEY` and `POSTGRES_PASSWORD` in
`.env`, then `docker compose up --build` and open http://localhost:8080.

## 9. AWS deployment

Everything is created by **`infra/cloudformation.yaml`** (VPC, subnets, security groups, ALB,
target group, launch template, Auto Scaling group + scaling policy, RDS, S3, SNS, IAM role,
Secrets Manager secret, CloudWatch log group, alarms and dashboard). The script
`deploy/scripts/deploy.sh` creates or updates that stack, packages the app, uploads it to S3, and
waits until the load balancer reports a healthy instance.

**Recommended: AWS CloudShell** (browser terminal that is already signed in — no access keys on your PC):

1. Sign in to the AWS Console, choose region **Asia Pacific (Mumbai) ap-south-1**, open **CloudShell** (terminal icon in the top bar).
2. **Actions → Upload file** → upload `cloud-expense-tracker.zip` (zip of this folder; git-ignored files are not needed).
3. Run:
   ```bash
   unzip -q cloud-expense-tracker.zip -d cloud-expense-tracker && cd cloud-expense-tracker
   bash deploy/scripts/deploy.sh your-email@example.com
   ```
4. **Confirm the two SNS subscription emails** ("AWS Notification - Subscription Confirmation")
   that arrive a few minutes after the stack starts creating. Budget alerts and alarms are not
   delivered until you click *Confirm subscription*.
5. Open the `AppURL` printed at the end (`http://expense-tracker-alb-....elb.amazonaws.com`).

First deployment takes about 15–20 minutes (RDS is the slow part). Re-running `deploy.sh` after
code changes updates the stack and performs a rolling **instance refresh** with no downtime.

Alternative (Console only): CloudFormation → *Create stack* → upload `infra/cloudformation.yaml`,
enter your email, tick the IAM acknowledgement; when complete, upload the release zip (built with
the `zip` command inside `deploy.sh`) to `s3://<ReceiptsBucketName>/releases/app.zip`.

## 10. S3 configuration

- Bucket `expense-tracker-receipts-<account>-<region>`: **all four Block Public Access settings on**,
  ACLs disabled (BucketOwnerEnforced), default SSE-S3 (AES-256) encryption, bucket policy denying
  non-HTTPS requests, lifecycle rule cleaning incomplete uploads.
- Object keys: `receipts/user_<id>/<yyyy>/<mm>/<uuid>.<ext>` — unique, organised per user, never
  derived from the uploaded filename.
- The database stores only the key. Viewing a receipt checks that the transaction belongs to the
  logged-in user, then redirects to a **presigned URL that expires in 5 minutes**.
- Release artifacts live under `releases/` in the same bucket (instances can only *read* that prefix).

## 11. SNS configuration

- Topic `expense-tracker-budget-alerts`, email subscription to the address given at deploy time.
- Message includes budget amount, current spending, amount over budget and month.
- **Alert-state logic** (`app/services/budget_service.py`): each budget row has `alert_sent`.
  Crossing the limit (on add/edit/delete of a transaction or on saving a budget) publishes once
  and sets `alert_sent=True`; further spending or page reloads send nothing; dropping back under the
  limit re-arms it. A row lock (`SELECT … FOR UPDATE`) prevents two instances double-sending. If
  publishing fails, `alert_sent` stays false so the next change retries.
- Multi-user note: every message carries a `user_email` message attribute. To deliver each user only
  their own alerts, add an email subscription per user with filter policy
  `{"user_email": ["their@email.com"]}` (SNS → Topic → Subscriptions → Edit → Subscription filter policy).
- Topic `expense-tracker-ops-alarms` receives CloudWatch alarms and Auto Scaling launch/terminate events.

## 12. RDS configuration

- PostgreSQL (RDS default version), `db.t4g.micro`, 20 GB gp3, storage encrypted, single-AZ, 1-day backups.
- In **private subnets with no internet route**, `PubliclyAccessible: false`; security group allows
  5432 **only from the app security group**.
- Master password generated by RDS and kept in **Secrets Manager** (`ManageMasterUserPassword`);
  instances read it at boot through their IAM role. Connections use `sslmode=require`.

## 13. EC2 deployment

Each instance (Amazon Linux 2023, `t3.micro`) boots from the launch template's user-data, which
downloads `releases/app.zip` and runs `deploy/scripts/bootstrap-instance.sh`:

1. Installs Python 3.11, Nginx, CloudWatch agent; creates an unprivileged `expense` user.
2. Creates a virtualenv and installs `requirements.txt`.
3. Reads `SECRET_KEY` and DB credentials from Secrets Manager → `/etc/expense-tracker.env` (root, 600).
4. Installs `deploy/nginx/nginx.conf` (static files served by Nginx, everything else proxied to
   Gunicorn on 127.0.0.1:8000) and `deploy/systemd/expense-tracker.service`.
5. `systemctl enable --now` for both services → they **restart on failure and after reboot**.
6. Starts the CloudWatch agent and waits for `/health`.

No SSH port is open; to get a shell use **EC2 → Instance → Connect → Session Manager**.
Logs: `/var/log/expense-tracker/app.log`, `/var/log/nginx/*.log`, `/var/log/user-data.log` (also in CloudWatch).

## 14. Load balancer configuration

- Internet-facing ALB in two public subnets / two AZs, listener HTTP :80 → target group.
- Target group health check `GET /health` every 15 s; healthy after 2 successes, unhealthy after 3
  failures; expects HTTP 200. `/health` runs `SELECT 1` against RDS and returns
  `{"status":"ok","database":"ok"}` or HTTP 503 — no versions, hostnames or secrets.
- Deregistration delay 30 s, no sticky sessions (the app is stateless).
- HTTPS: add an ACM certificate for your domain and a 443 listener, then set `SESSION_COOKIE_SECURE=true`.

## 15. Auto Scaling

- Min 1 / desired 1 / max 3 (kept small for cost), across two AZs, ELB health checks with a 15-minute grace period.
- **Target-tracking policy: keep average CPU at 50 %** — adds instances under load, removes them when idle.
- Demo elasticity: in the console set *Desired capacity* to 2 and watch a second instance launch,
  pass health checks and join the target group; or terminate an instance and watch it be replaced.
  Optional load test from CloudShell: `ab -n 20000 -c 50 http://<alb-dns>/auth/login`.

## 16. IAM configuration

Role `expense-tracker-app-role-<region>` attached to instances through an instance profile
(no access keys anywhere). Inline least-privilege policy:

| Permission | Resource |
|---|---|
| `s3:PutObject`, `s3:GetObject`, `s3:DeleteObject` | `arn:aws:s3:::<bucket>/receipts/*` only |
| `s3:GetObject` | `arn:aws:s3:::<bucket>/releases/*` only |
| `sns:Publish` | the budget-alert topic only |
| `secretsmanager:GetSecretValue` | the Flask secret and the RDS master secret only |

Plus AWS-managed `AmazonSSMManagedInstanceCore` (Session Manager) and `CloudWatchAgentServerPolicy` (logs/metrics).
The instance cannot list buckets, read other buckets, delete the database or change IAM.

## 17. CloudWatch

- **Dashboard** `expense-tracker-dashboard`: EC2 CPU, instances in service vs desired, ALB requests
  and 4xx/5xx, healthy vs unhealthy targets, p90 response time, RDS CPU and connections.
- **Alarms** → email via the ops topic: average CPU > 70 % for 10 min, any unhealthy target for 3 min,
  > 10 target 5xx in 5 min, RDS free storage < 2 GB.
- **Logs** group `/expense-tracker/app` (7-day retention): app, Nginx access/error, bootstrap logs.
  App logs record method, path, status, duration and user id — never passwords, cookies, tokens or request bodies.
- Auto Scaling group metrics (1-minute) and launch/terminate notifications.

## 18. Security considerations

| Check | How it is handled |
|---|---|
| Plaintext passwords | Never stored; Werkzeug scrypt salted hash |
| Secrets in code / Git | None. `.env` git-ignored; production secrets in Secrets Manager; `.env.example` has placeholders only |
| SQL injection | SQLAlchemy ORM with bound parameters everywhere; filter values whitelisted |
| Authorization | Every query filters by `current_user.id`; other users' records return **404** (tested) |
| CSRF | Flask-WTF CSRF on every POST form; logout and delete are POST-only |
| Sessions | HttpOnly, SameSite=Lax cookies, session cleared on login (fixation), strong session protection |
| Open redirect | `?next=` accepts only relative paths |
| File uploads | Extension whitelist + magic-byte check + 5 MB limit; random UUID keys; `secure_filename` for display names |
| S3 | Block Public Access, SSE, HTTPS-only policy, presigned 5-minute URLs |
| Network | DB in private subnets, SG chain ALB → app → DB; no SSH; no 0.0.0.0/0 on 5432 |
| IAM | Instance role, resource-scoped least privilege, IMDSv2 required |
| Debug | `DEBUG=False` in production; production refuses to start without `SECRET_KEY`/`DATABASE_URL` |
| Headers | CSP (self-only), X-Frame-Options DENY, nosniff, Referrer-Policy; Nginx `server_tokens off` |
| CSV export | Cells starting with `= + - @` are prefixed to stop spreadsheet formula injection |

## 19. Testing

```powershell
pytest                                     # 44 tests, SQLite in-memory + moto AWS mocks
```
Run against PostgreSQL (same engine as RDS): set `TEST_DATABASE_URL=postgresql://user:pass@host:5432/db`.

| Area | Tests |
|---|---|
| Auth | registration, hashing, duplicate email, validation, login, logout (POST only), invalid login, protected routes, open-redirect |
| Transactions | add income/expense, validation, edit, delete, **user isolation** (view/edit/delete/receipt/export/API), filters, search, SQL-injection strings, CSV export |
| Dashboard / budgets | income/expense/net/balance maths, category and 6-month chart data, month navigation, budget %, states, alert once / no duplicates on reload / re-arm / failed publish retry / category budgets / month moves |
| AWS (moto) | S3 upload with SSE + metadata, presigned URL, S3 delete, S3 failure handling; SNS publish content, single delivery, SNS failure handling |
| Platform | `/health` OK and 503, persistence across app restart, production config guards, CSRF in production, security headers, 404, real **Gunicorn** boot serving pages and static files |

Also verified manually: full browser flow through **Nginx → Gunicorn → Flask → PostgreSQL**
(register, budget, income, expense with receipt over budget → alert, edit, delete with confirm
dialog, CSV, logout, bad login), desktop 1440 px and iPhone-size layouts with no horizontal
overflow and no console errors, and `cfn-lint` + `shellcheck` on the infrastructure code.

## 20. Project structure

```
cloud-expense-tracker/
├── app/
│   ├── __init__.py            # app factory, logging, security headers, error pages, CLI
│   ├── models.py              # User, Transaction, Budget
│   ├── constants.py           # categories, types, statuses
│   ├── extensions.py          # db, login manager, CSRF
│   ├── filters.py             # money formatting
│   ├── auth/                  # register / login / logout
│   ├── transactions/          # CRUD, filters, receipts, CSV export
│   ├── budgets/               # monthly budgets
│   ├── dashboard/             # summary cards, charts, JSON API
│   ├── main/                  # / and /health
│   ├── services/
│   │   ├── finance.py         # all money calculations (user-scoped)
│   │   ├── budget_service.py  # status + edge-triggered alert logic
│   │   ├── storage.py         # S3 / local receipt storage, validation, presigned URLs
│   │   ├── notifications.py   # SNS publishing
│   │   └── demo.py            # sample data
│   ├── templates/             # Jinja2 pages and partials
│   └── static/                # css, js, img, vendor (Bootstrap, icons, Chart.js, font)
├── deploy/
│   ├── nginx/                 # nginx.conf (EC2), docker.conf (compose)
│   ├── systemd/               # expense-tracker.service
│   ├── cloudwatch-agent.json
│   └── scripts/               # deploy.sh, cleanup.sh, bootstrap-instance.sh
├── infra/cloudformation.yaml  # entire AWS architecture as code
├── docs/                      # VIVA.md, COST_AND_CLEANUP.md
├── tests/                     # pytest suite
├── config.py · run.py · wsgi.py · gunicorn.conf.py
├── requirements.txt · requirements-dev.txt · pytest.ini
├── Dockerfile · docker-compose.yml · .dockerignore
└── .env.example · .gitignore · README.md
```

## 21. Future scope

- **Serverless version**: AWS Lambda + API Gateway + DynamoDB + Amazon Cognito (pay-per-request, no servers).
- **ML expense prediction** (linear regression on monthly totals) and **fraud/anomaly detection** (Isolation Forest / z-score) with SNS alerts.
- **Automated categorisation** of notes (TF-IDF + logistic regression or Amazon Comprehend).
- **OCR receipt scanning** with Amazon Textract (S3 upload → Lambda → Textract → pre-filled transaction).
- **UPI / payment-gateway integration** (e.g. Razorpay) and bank-statement import.
- **Mobile app** (Flutter / React Native) on the existing JSON API.
- HTTPS with ACM + Route 53 domain, AWS WAF, Multi-AZ RDS, per-user SNS filter policies created automatically, PDF monthly reports stored in S3, CI/CD with GitHub Actions + CodeDeploy.

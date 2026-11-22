#!/bin/bash
# Runs on every new EC2 instance (called from the Launch Template user-data).
# Installs the app, pulls secrets from Secrets Manager, and starts Nginx + Gunicorn.
#
# Required environment (set by user-data): AWS_REGION, S3_BUCKET_NAME, SNS_TOPIC_ARN,
# ARTIFACT_KEY, DB_SECRET_ARN, APP_SECRET_ARN, DB_HOST, DB_PORT, DB_NAME
set -euo pipefail

APP_DIR=/opt/expense-tracker
VENV=$APP_DIR/.venv

echo "[bootstrap] installing packages"
dnf install -y -q python3.11 python3.11-pip nginx unzip amazon-cloudwatch-agent

id expense >/dev/null 2>&1 || useradd --system --home-dir $APP_DIR --shell /sbin/nologin expense
mkdir -p /var/log/expense-tracker && chown expense:expense /var/log/expense-tracker

# user-data has already downloaded the release from S3 to /tmp/app.zip
[ -f /tmp/app.zip ] || { echo "[bootstrap] /tmp/app.zip missing"; exit 1; }

rm -rf $APP_DIR.new && mkdir -p $APP_DIR.new && unzip -q /tmp/app.zip -d $APP_DIR.new
rm -rf $APP_DIR && mv $APP_DIR.new $APP_DIR
# Zips built on Windows can carry owner-only (0700) permissions. Make the code
# readable by the unprivileged 'expense' user (but writable by nobody except root).
find $APP_DIR -type d -exec chmod 755 {} +
find $APP_DIR -type f -exec chmod 644 {} +
chmod 755 $APP_DIR/deploy/scripts/*.sh

echo "[bootstrap] creating virtualenv"
python3.11 -m venv $VENV
$VENV/bin/pip install -q --upgrade pip
$VENV/bin/pip install -q -r $APP_DIR/requirements.txt

echo "[bootstrap] fetching secrets from Secrets Manager (values are never printed)"
SECRET_KEY=$(aws secretsmanager get-secret-value --secret-id "$APP_SECRET_ARN" --region "$AWS_REGION" \
  --query SecretString --output text)
DB_SECRET=$(aws secretsmanager get-secret-value --secret-id "$DB_SECRET_ARN" --region "$AWS_REGION" \
  --query SecretString --output text)
DATABASE_URL=$(DB_SECRET="$DB_SECRET" python3.11 - <<'PY'
import json, os, urllib.parse
s = json.loads(os.environ["DB_SECRET"])
u = urllib.parse.quote(s["username"], safe="")
p = urllib.parse.quote(s["password"], safe="")
print(f"postgresql+psycopg2://{u}:{p}@{os.environ['DB_HOST']}:{os.environ['DB_PORT']}/{os.environ['DB_NAME']}?sslmode=require")
PY
)

umask 077
cat > /etc/expense-tracker.env <<EOF
FLASK_CONFIG=production
SECRET_KEY=${SECRET_KEY}
DATABASE_URL=${DATABASE_URL}
AWS_REGION=${AWS_REGION}
S3_BUCKET_NAME=${S3_BUCKET_NAME}
SNS_TOPIC_ARN=${SNS_TOPIC_ARN}
PROXY_COUNT=2
AUTO_CREATE_DB=true
GUNICORN_BIND=127.0.0.1:8000
EOF
chmod 600 /etc/expense-tracker.env
umask 022
unset SECRET_KEY DB_SECRET DATABASE_URL

chown -R root:root $APP_DIR
chmod -R go-w $APP_DIR
# The app runs as 'expense'; give it one writable folder (never the code itself).
mkdir -p $APP_DIR/instance && chown expense:expense $APP_DIR/instance

echo "[bootstrap] configuring Nginx, systemd and CloudWatch agent"
cp $APP_DIR/deploy/nginx/nginx.conf /etc/nginx/nginx.conf
nginx -t
cp $APP_DIR/deploy/systemd/expense-tracker.service /etc/systemd/system/expense-tracker.service
cp $APP_DIR/deploy/cloudwatch-agent.json /opt/aws/amazon-cloudwatch-agent/etc/amazon-cloudwatch-agent.json

systemctl daemon-reload
systemctl enable --now expense-tracker   # enabled = starts again after reboot
systemctl enable --now nginx
/opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl -a fetch-config -m ec2 -s \
  -c file:/opt/aws/amazon-cloudwatch-agent/etc/amazon-cloudwatch-agent.json

for _ in $(seq 1 30); do
  if curl -fsS http://127.0.0.1/health >/dev/null; then echo "[bootstrap] app healthy"; exit 0; fi
  sleep 2
done
echo "[bootstrap] app did not become healthy"; journalctl -u expense-tracker --no-pager | tail -50; exit 1

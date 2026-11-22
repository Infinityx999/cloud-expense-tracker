#!/bin/bash
# Deploy / update the whole stack. Easiest place to run it: AWS CloudShell
# (already signed in, AWS CLI pre-installed, no access keys on your laptop).
#
#   bash deploy/scripts/deploy.sh you@example.com            # region defaults to ap-south-1 (Mumbai)
#   REGION=us-east-1 bash deploy/scripts/deploy.sh you@example.com
#
# Safe to re-run: an existing stack is UPDATED, never duplicated.
set -euo pipefail

EMAIL="${1:-}"
REGION="${REGION:-ap-south-1}"
STACK="${STACK:-expense-tracker}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"

[ -n "$EMAIL" ] || { echo "Usage: bash deploy/scripts/deploy.sh <alert-email>"; exit 1; }
command -v aws >/dev/null || { echo "AWS CLI not found. Run this in AWS CloudShell."; exit 1; }
command -v zip >/dev/null || { echo "zip not found (CloudShell has it)."; exit 1; }

ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
echo "==> Account $ACCOUNT, region $REGION, stack $STACK"

STATUS=$(aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" \
  --query 'Stacks[0].StackStatus' --output text 2>/dev/null || echo "NONE")
echo "==> Existing stack status: $STATUS"
case "$STATUS" in
  ROLLBACK_COMPLETE|ROLLBACK_FAILED|DELETE_FAILED)
    echo "Stack is in $STATUS and cannot be updated. Inspect the Events tab, then delete it with"
    echo "  bash deploy/scripts/cleanup.sh   and run this script again."
    exit 1 ;;
  *_IN_PROGRESS)
    echo "Stack operation already in progress - wait for it to finish."; exit 1 ;;
esac

echo "==> Creating/updating infrastructure (first run takes ~15 minutes, mostly RDS)"
aws cloudformation deploy \
  --region "$REGION" \
  --stack-name "$STACK" \
  --template-file "$ROOT/infra/cloudformation.yaml" \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides "AlertEmail=$EMAIL" \
  --tags Project=expense-tracker \
  --no-fail-on-empty-changeset

out() { aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" \
  --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }
BUCKET=$(out ReceiptsBucketName)
ASG=$(out AutoScalingGroupName)
TG=$(out TargetGroupArn)
URL=$(out AppURL)

echo "==> Packaging application"
TMP=$(mktemp -d)
( cd "$ROOT" && find app deploy -type d -exec chmod 755 {} + && find app deploy -type f -exec chmod 644 {} + \
    && chmod 644 config.py wsgi.py run.py gunicorn.conf.py requirements.txt \
    && zip -qr "$TMP/app.zip" app deploy config.py wsgi.py run.py gunicorn.conf.py requirements.txt \
    -x '*/__pycache__/*' '*.pyc' )
aws s3 cp "$TMP/app.zip" "s3://$BUCKET/releases/app.zip" --region "$REGION" --only-show-errors \
  --sse AES256
rm -rf "$TMP"
echo "==> Uploaded release to s3://$BUCKET/releases/app.zip"

if [ "$STATUS" != "NONE" ]; then
  echo "==> Rolling out the new release (instance refresh, keeps the app available)"
  aws autoscaling start-instance-refresh --region "$REGION" --auto-scaling-group-name "$ASG" \
    --preferences '{"MinHealthyPercentage":100,"MaxHealthyPercentage":200,"InstanceWarmup":120}' \
    >/dev/null || echo "   (an instance refresh is already running)"
fi

echo "==> Waiting for a healthy instance behind the load balancer (up to ~15 min)"
for _ in $(seq 1 90); do
  HEALTHY=$(aws elbv2 describe-target-health --target-group-arn "$TG" --region "$REGION" \
    --query "length(TargetHealthDescriptions[?TargetHealth.State=='healthy'])" --output text)
  if [ "$HEALTHY" -ge 1 ] 2>/dev/null; then
    echo
    echo "=================================================================="
    echo " App is live:  $URL"
    echo " Health check: $URL/health"
    echo
    echo " IMPORTANT: check $EMAIL for TWO 'AWS Notification - Subscription"
    echo " Confirmation' emails and click 'Confirm subscription' in both"
    echo " (budget alerts + infrastructure alarms). Until you do, SNS will"
    echo " not deliver any email."
    echo "=================================================================="
    exit 0
  fi
  printf "."
  sleep 10
done
echo
echo "No healthy target yet. Check CloudWatch Logs group /expense-tracker/app (stream */bootstrap)."
exit 1

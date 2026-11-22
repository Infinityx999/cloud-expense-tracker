#!/bin/bash
# Deletes EVERYTHING the stack created (ALB, EC2/ASG, RDS database and its data,
# S3 receipts, SNS topics, secrets, alarms). Run only after your evaluation.
#
#   bash deploy/scripts/cleanup.sh
set -euo pipefail
REGION="${REGION:-ap-south-1}"
STACK="${STACK:-expense-tracker}"

BUCKET=$(aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" \
  --query "Stacks[0].Outputs[?OutputKey=='ReceiptsBucketName'].OutputValue" --output text 2>/dev/null || true)

echo "This permanently deletes stack '$STACK' in $REGION, including the RDS database,"
echo "all receipts in S3 bucket '${BUCKET:-?}', and all users' data."
read -r -p "Type DELETE to continue: " ANSWER
[ "$ANSWER" = "DELETE" ] || { echo "Cancelled."; exit 1; }

if [ -n "$BUCKET" ] && [ "$BUCKET" != "None" ]; then
  echo "==> Emptying s3://$BUCKET (CloudFormation cannot delete a non-empty bucket)"
  aws s3 rm "s3://$BUCKET" --recursive --region "$REGION" --only-show-errors || true
fi

echo "==> Deleting stack (takes ~10 minutes)"
aws cloudformation delete-stack --stack-name "$STACK" --region "$REGION"
aws cloudformation wait stack-delete-complete --stack-name "$STACK" --region "$REGION"

# Secrets Manager keeps deleted secrets for a recovery window; remove the app one immediately.
aws secretsmanager delete-secret --secret-id "$STACK/flask-secret-key" --force-delete-without-recovery \
  --region "$REGION" >/dev/null 2>&1 || true

echo "==> Done. Verify nothing is left in: EC2 > Load Balancers, RDS > Databases, RDS > Snapshots,"
echo "    S3, and Billing > Bills. CloudWatch log group /expense-tracker/app is deleted with the stack."

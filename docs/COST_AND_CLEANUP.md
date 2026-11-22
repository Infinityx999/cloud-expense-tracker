# Cost and cleanup

Prices are **approximate on-demand rates for ap-south-1 (Mumbai)** and change over time. Check the
[AWS Pricing Calculator](https://calculator.aws/) and your **Billing → Free Tier** page before deploying.
AWS accounts created on or after 15 July 2025 get **up to $200 in Free Tier credits** (on a free
plan lasting up to 6 months) instead of the old 12-month free hours — enough for a demo of this
size if you clean up afterwards. Older accounts may still have 750 free hours/month of
t2/t3.micro EC2 and db.t*.micro RDS for their first 12 months.
Source: https://aws.amazon.com/about-aws/whats-new/2025/07/aws-free-tier-credits-month-free-plan

## What keeps costing money while the stack exists

| Resource | Approx. cost | Notes |
|---|---|---|
| Application Load Balancer | ~$0.6/day (~$18/month) | Charged per hour even with no traffic — **the main cost** |
| RDS db.t4g.micro + 20 GB gp3 | ~$0.6/day (~$18/month) | Free-tier eligible on older accounts |
| EC2 t3.micro (1 instance) | ~$0.27/day (~$8/month) | More if Auto Scaling adds instances (max 3) |
| Public IPv4 addresses | ~$0.12/day each | ALB uses one per AZ (2) + one per EC2 instance |
| Secrets Manager (2 secrets) | ~$0.03/day | $0.40/secret/month |
| S3, SNS email, CloudWatch logs/alarms/dashboard | cents | Small usage, mostly inside free allowances |

**Rough total: about $1.5–2 per day (~$50–60/month) if nothing is covered by free tier.**
No NAT gateway is used (that alone would add ~$35/month).

## Reduce cost between demos (without deleting)

- EC2 → Auto Scaling groups → `expense-tracker-asg` → Edit → set Min **0** and Desired **0**
  (set back to 1 before the demo; ~5 minutes to come back).
- RDS → Databases → `expense-tracker-db` → Actions → **Stop temporarily** (auto-restarts after 7 days).
- The ALB still bills hourly while it exists; only deleting the stack stops that.

## Delete everything after evaluation

From AWS CloudShell, in the project folder:

```bash
bash deploy/scripts/cleanup.sh        # asks you to type DELETE
```

It empties the receipts bucket, deletes the CloudFormation stack (ALB, ASG/EC2, RDS, S3, SNS,
IAM role, alarms, dashboard, log group, VPC) and force-deletes the Flask secret.

Console alternative: S3 → bucket → **Empty**; then CloudFormation → `expense-tracker` → **Delete**.

Afterwards verify in **ap-south-1** that these are empty: EC2 → Instances / Load Balancers / Target
Groups; RDS → Databases and **Snapshots**; S3; Secrets Manager; then check **Billing → Bills** the next day.

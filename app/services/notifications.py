"""Amazon SNS budget-alert notifications.

When SNS_TOPIC_ARN is not configured (local development / tests) the alert is
written to the application log instead, so the rest of the app keeps working.
"""
import boto3
from botocore.exceptions import BotoCoreError, ClientError
from flask import current_app


def _client():
    return boto3.client("sns", region_name=current_app.config["AWS_REGION"])


def build_budget_alert(user, budget, spent, month_label: str) -> tuple[str, str]:
    from ..filters import format_money

    over = spent - budget.monthly_limit
    subject = f"Budget exceeded: {budget.label} - {month_label}"[:100]
    body = (
        f"Hi {user.name},\n\n"
        f"Your {budget.label.lower()} budget for {month_label} has been exceeded.\n\n"
        f"  Budget amount:    {format_money(budget.monthly_limit)}\n"
        f"  Current spending: {format_money(spent)}\n"
        f"  Amount over:      {format_money(over)}\n"
        f"  Month:            {month_label}\n\n"
        f"Review your spending in Cloud Expense Tracker.\n\n"
        f"You will not get another email for this budget this month unless your "
        f"spending drops back under the limit and crosses it again."
    )
    return subject, body


def send_budget_alert(user, budget, spent, month_label: str) -> bool:
    """Publish an alert. Returns True if it was delivered to SNS (or logged locally)."""
    subject, body = build_budget_alert(user, budget, spent, month_label)
    topic_arn = current_app.config["SNS_TOPIC_ARN"]

    if not topic_arn:
        current_app.logger.info("SNS not configured; budget alert for user_id=%s budget_id=%s logged only",
                                user.id, budget.id)
        return True

    try:
        response = _client().publish(
            TopicArn=topic_arn,
            Subject=subject,
            Message=body,
            # Lets each email subscription use a filter policy so a user only
            # receives their own alerts: {"user_email": ["someone@example.com"]}
            MessageAttributes={"user_email": {"DataType": "String", "StringValue": user.email}},
        )
        current_app.logger.info("SNS budget alert published user_id=%s budget_id=%s message_id=%s",
                                user.id, budget.id, response.get("MessageId"))
        return True
    except (BotoCoreError, ClientError) as exc:
        current_app.logger.error("SNS publish failed user_id=%s budget_id=%s error=%s",
                                 user.id, budget.id, exc.__class__.__name__)
        return False

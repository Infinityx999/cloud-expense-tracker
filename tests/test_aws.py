"""S3 and SNS integration tests against moto (in-memory AWS mock).

These exercise the real boto3 calls the app makes in production.
"""
import json
from decimal import Decimal

import boto3
import pytest
from conftest import add_tx, get_user, png, set_budget
from moto import mock_aws

from app.models import Transaction

REGION = "ap-south-1"
BUCKET = "test-expense-receipts"


@pytest.fixture()
def aws(app, monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", REGION)
    with mock_aws():
        s3 = boto3.client("s3", region_name=REGION)
        s3.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION})
        sns = boto3.client("sns", region_name=REGION)
        topic = sns.create_topic(Name="budget-alerts")["TopicArn"]
        sqs = boto3.client("sqs", region_name=REGION)
        queue_url = sqs.create_queue(QueueName="alerts-capture")["QueueUrl"]
        queue_arn = sqs.get_queue_attributes(QueueUrl=queue_url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
        sns.subscribe(TopicArn=topic, Protocol="sqs", Endpoint=queue_arn)
        app.config.update(S3_BUCKET_NAME=BUCKET, SNS_TOPIC_ARN=topic, AWS_REGION=REGION)
        yield {"s3": s3, "sqs": sqs, "queue_url": queue_url}


def _messages(aws):
    resp = aws["sqs"].receive_message(QueueUrl=aws["queue_url"], MaxNumberOfMessages=10)
    return [json.loads(m["Body"]) for m in resp.get("Messages", [])]


def test_s3_upload_presigned_and_delete(user_client, aws):
    assert add_tx(user_client, "100", receipt=png()).status_code == 302
    tx = Transaction.query.one()
    uid = get_user().id
    assert tx.receipt_key.startswith(f"receipts/user_{uid}/")

    head = aws["s3"].head_object(Bucket=BUCKET, Key=tx.receipt_key)
    assert head["ContentType"] == "image/png"
    assert head["ServerSideEncryption"] == "AES256"
    assert head["Metadata"]["user-id"] == str(uid)

    r = user_client.get(f"/transactions/{tx.id}/receipt")
    assert r.status_code == 302
    assert BUCKET in r.location and "X-Amz-Signature" in r.location and "X-Amz-Expires=300" in r.location

    user_client.post(f"/transactions/{tx.id}/delete")
    assert aws["s3"].list_objects_v2(Bucket=BUCKET).get("KeyCount", 0) == 0


def test_s3_failure_is_reported_not_crash(user_client, aws, app):
    app.config["S3_BUCKET_NAME"] = "bucket-that-does-not-exist"
    r = add_tx(user_client, "100", receipt=png())
    assert r.status_code == 400
    assert b"Could not upload the receipt" in r.data
    assert Transaction.query.count() == 0


def test_sns_alert_published_once(user_client, aws):
    set_budget(user_client, "1000")
    add_tx(user_client, "700")
    assert _messages(aws) == []
    add_tx(user_client, "450.50")
    msgs = _messages(aws)
    assert len(msgs) == 1
    body = msgs[0]
    assert body["Subject"].startswith("Budget exceeded: Overall")
    assert "₹1,000.00" in body["Message"] and "₹1,150.50" in body["Message"] and "₹150.50" in body["Message"]
    assert body["MessageAttributes"]["user_email"]["Value"] == "asha@example.com"
    add_tx(user_client, "10")
    user_client.get("/dashboard/")
    assert _messages(aws) == []  # no duplicates


def test_sns_failure_does_not_break_transaction(user_client, aws, app):
    app.config["SNS_TOPIC_ARN"] = f"arn:aws:sns:{REGION}:123456789012:missing"
    set_budget(user_client, "10")
    r = add_tx(user_client, "20")
    assert r.status_code == 302
    assert Transaction.query.one().amount == Decimal("20")

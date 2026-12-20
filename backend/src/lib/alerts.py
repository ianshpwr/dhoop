"""Family alerts via SNS (email subscription). Local mode records to OUTBOX and logs."""
import os

OUTBOX = []  # local mode only: [{"subject", "message"}]


def publish(subject, message):
    """Send an alert. Returns True on success. Never raises (an alert failure must not
    break a check-in)."""
    subject = subject[:99]
    if os.environ.get("DHOOP_LOCAL") == "1":
        OUTBOX.append({"subject": subject, "message": message})
        print("[ALERT local] %s | %s" % (subject, message))
        return True
    arn = os.environ.get("ALERT_TOPIC_ARN")
    if not arn:
        print("[ALERT] ALERT_TOPIC_ARN not set; alert not sent: %s" % subject)
        return False
    try:
        import boto3
        boto3.client("sns", region_name=os.environ.get("AWS_REGION", "us-east-1")).publish(
            TopicArn=arn, Subject=subject, Message=message)
        return True
    except Exception as e:
        print("[ALERT] publish failed: %s" % type(e).__name__)
        return False

import requests
import json
import logging
from src.config import SLACK_WEBHOOK_URL

logger = logging.getLogger(__name__)

def post_message(message, webhook_url=None):
    \"\"\"Sends a message to the configured Slack webhook.\"\"\"
    url = webhook_url or SLACK_WEBHOOK_URL
    if not url:
        logger.warning("SLACK_WEBHOOK_URL not set. Notification skipped.")
        return

    try:
        payload = {'text': message}
        headers = {'Content-Type': 'application/json'}
        response = requests.post(url, data=json.dumps(payload), headers=headers, timeout=10)
        response.raise_for_status()
    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to send Slack notification: {e}")

def send_alert(message):
    \"\"\"Alias for post_message with an alert context.\"\"\"
    post_message(f"🚨 *ALERT*: {message}")

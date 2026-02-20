import os
import sys
import logging

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

def get_required_env(key):
    value = os.getenv(key)
    if not value:
        logger.error(f"FATAL ERROR: Required environment variable '{key}' is not set.")
        # We don't sys.exit(1) here during initialization to allow the module to load,
        # but we will check it before execution in main.
        return None
    return value

# Infrastructure
GCP_PROJECT_ID = os.getenv('GCP_PROJECT_ID', 'tradesmartmaster')
BIGQUERY_DATASET = os.getenv('BIGQUERY_DATASET', 'amzsnapshots')

# Tables
BIGQUERY_SNAPSHOTS_TABLE = os.getenv('BIGQUERY_SNAPSHOTS_TABLE', 'asin_snapshots_py_test')
BIGQUERY_SNAPSHOTS_STAGE_TABLE = os.getenv('BIGQUERY_SNAPSHOTS_STAGE_TABLE', 'asin_snapshots_stage_py_test')
BIGQUERY_TARGETS_TABLE = os.getenv('BIGQUERY_TARGETS_TABLE', 'asin_targets_py_test')
BIGQUERY_RUN_LOG_TABLE = os.getenv('BIGQUERY_RUN_LOG_TABLE', 'run_log_py_test')

# Google Sheet
TARGET_SHEET_ID = os.getenv('TARGET_SHEET_ID', '1pAqhzgJlQGENKdcsOnC5TAtG3nLluh4LR5mFOb6E7EQ')
TARGET_SHEET_NAME = os.getenv('TARGET_SHEET_NAME', 'Targets')

# Secrets - Using get_required_env for safety
# We will use DECODO_API_KEY as the variable name for the token
DECODO_BASIC_TOKEN = get_required_env('DECODO_API_KEY')
SLACK_WEBHOOK_URL = get_required_env('SLACK_WEBHOOK_URL')

# Optional
GOOGLE_CLOUD_API_KEY = os.getenv('GOOGLE_CLOUD_API_KEY')

DEFAULT_MARKETPLACE = os.getenv('DEFAULT_MARKETPLACE', 'amazon.com')
DEFAULT_TIMEZONE = os.getenv('DEFAULT_TIMEZONE', 'America/Los_Angeles')

def validate_config():
    \"\"\"Ensures all critical configuration is present.\"\"\"
    missing = []
    if not DECODO_BASIC_TOKEN: missing.append('DECODO_API_KEY')
    if not SLACK_WEBHOOK_URL: missing.append('SLACK_WEBHOOK_URL')
    
    if missing:
        logger.critical(f"Missing required environment variables: {', '.join(missing)}")
        return False
    return True

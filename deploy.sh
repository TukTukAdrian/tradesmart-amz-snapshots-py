#!/bin/bash

# Configuration
PROJECT_ID="tradesmartmaster"
REGION="us-central1"
JOB_NAME="amz-snapshots-worker"

# 1. Build and push the container image to Artifact Registry
gcloud builds submit --tag gcr.io/$PROJECT_ID/$JOB_NAME

# 2. Create the Cloud Run Job
# This job will use the environment variables configured in the console or passed here
gcloud run jobs deploy $JOB_NAME \
  --image gcr.io/$PROJECT_ID/$JOB_NAME \
  --region $REGION \
  --set-env-vars="GCP_PROJECT_ID=$PROJECT_ID,BIGQUERY_DATASET=amzsnapshots" \
  --max-retries 3

echo "--------------------------------------------------------"
echo "Cloud Run Job '$JOB_NAME' deployed successfully."
echo "You can now schedule this job using Cloud Scheduler."
echo "--------------------------------------------------------"

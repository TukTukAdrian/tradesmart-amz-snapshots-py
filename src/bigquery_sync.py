from google.cloud import bigquery
import time
from src.config import GCP_PROJECT_ID, BIGQUERY_DATASET, DEFAULT_MARKETPLACE, DEFAULT_TIMEZONE

def run_query(sql):
    client = bigquery.Client(project=GCP_PROJECT_ID)
    query_job = client.query(sql)
    results = query_job.result() # Waits for job to complete
    return results

def sync_targets(rows):
    client = bigquery.Client(project=GCP_PROJECT_ID)
    dataset_id = BIGQUERY_DATASET
    table_id = 'asin_targets'
    full_table_id = f"{GCP_PROJECT_ID}.{dataset_id}.{table_id}"

    # In Python, we can just use load_table_from_json for a stage-like behavior 
    # but the original script does a MERGE.
    
    # Let's implement a simple version of the sync logic.
    # We'll stream to a temporary table and then MERGE.
    
    timestamp = int(time.time())
    stage_table_name = f"asin_targets_stage_{timestamp}"
    stage_table_id = f"{GCP_PROJECT_ID}.{dataset_id}.{stage_table_name}"
    
    schema = [
        bigquery.SchemaField("marketplace", "STRING"),
        bigquery.SchemaField("marketplace_timezone", "STRING"),
        bigquery.SchemaField("parent_asin", "STRING"),
        bigquery.SchemaField("child_asin", "STRING"),
        bigquery.SchemaField("enabled", "BOOLEAN"),
        bigquery.SchemaField("portfolio", "STRING"),
        bigquery.SchemaField("ipn", "STRING"),
        bigquery.SchemaField("zip_0800", "STRING"),
        bigquery.SchemaField("zip_1200", "STRING"),
        bigquery.SchemaField("zip_1600", "STRING"),
        bigquery.SchemaField("zip_2000", "STRING"),
    ]
    
    job_config = bigquery.LoadTableFromJSONConfig(schema=schema)
    load_job = client.load_table_from_json(rows, stage_table_id, job_config=job_config)
    load_job.result()
    
    merge_sql = f\"\"\"
    MERGE `{full_table_id}` T
    USING `{stage_table_id}` S
    ON T.marketplace = S.marketplace AND T.child_asin = S.child_asin
    WHEN MATCHED THEN UPDATE SET
      marketplace_timezone = S.marketplace_timezone,
      parent_asin = S.parent_asin,
      enabled = S.enabled,
      portfolio = S.portfolio,
      ipn = S.ipn,
      zip_0800 = S.zip_0800,
      zip_1200 = S.zip_1200,
      zip_1600 = S.zip_1600,
      zip_2000 = S.zip_2000,
      updated_at = CURRENT_TIMESTAMP()
    WHEN NOT MATCHED THEN INSERT (
      marketplace, marketplace_timezone, parent_asin, child_asin, enabled, portfolio, ipn, zip_0800, zip_1200, zip_1600, zip_2000, created_at, updated_at
    ) VALUES (
      S.marketplace, S.marketplace_timezone, S.parent_asin, S.child_asin, S.enabled, S.portfolio, S.ipn, S.zip_0800, S.zip_1200, S.zip_1600, S.zip_2000, CURRENT_TIMESTAMP(), CURRENT_TIMESTAMP()
    )
    WHEN NOT MATCHED BY SOURCE THEN
      DELETE
    \"\"\"
    client.query(merge_sql).result()
    client.delete_table(stage_table_id, not_found_ok=True)

def fetch_enabled_targets():
    sql = f\"\"\"
    SELECT marketplace, marketplace_timezone, parent_asin, child_asin, enabled, portfolio, ipn, zip_0800, zip_1200, zip_1600, zip_2000
    FROM `{GCP_PROJECT_ID}.{BIGQUERY_DATASET}.asin_targets`
    WHERE (enabled = TRUE)
      AND child_asin IS NOT NULL
      AND child_asin != ""
    \"\"\"
    results = run_query(sql)
    
    mapped = []
    for row in results:
        obj = dict(row.items())
        obj['marketplace'] = obj.get('marketplace') or DEFAULT_MARKETPLACE
        obj['marketplace_timezone'] = obj.get('marketplace_timezone') or DEFAULT_TIMEZONE
        obj['child_asin'] = (obj.get('child_asin') or '').upper()
        if obj.get('parent_asin'):
            obj['parent_asin'] = obj['parent_asin'].upper()
        mapped.append(obj)
    return mapped

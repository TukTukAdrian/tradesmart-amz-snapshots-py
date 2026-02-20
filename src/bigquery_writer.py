from google.cloud import bigquery
import time
from src.config import GCP_PROJECT_ID, BIGQUERY_DATASET

def insert_rows(table_name, rows):
    \"\"\"
    Streams rows to BigQuery using insert_rows_json.
    \"\"\"
    if not rows:
        return {'inserted': 0, 'errors': []}

    try:
        client = bigquery.Client(project=GCP_PROJECT_ID)
        table_id = f"{GCP_PROJECT_ID}.{BIGQUERY_DATASET}.{table_name}"
        
        # In Python SDK, insert_rows_json handles batching if needed, 
        # but for very large datasets you might want to chunk it.
        # However, it's generally fine for several hundred rows.
        
        errors = client.insert_rows_json(table_id, rows)
        
        if not errors:
            print(f"Successfully inserted {len(rows)} rows into {table_id}.")
            return {'inserted': len(rows), 'errors': []}
        else:
            print(f"Encountered errors while inserting rows into {table_id}: {errors}")
            return {'inserted': len(rows) - len(errors), 'errors': errors}
            
    except Exception as e:
        print(f"Failed to write to BigQuery: {e}")
        return {'inserted': 0, 'errors': [str(e)]}

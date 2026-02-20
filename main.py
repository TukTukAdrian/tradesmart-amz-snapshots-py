import os
import sys
import datetime
import time
import json
import pytz
import re
import logging
from src.config import (
    DEFAULT_MARKETPLACE, DEFAULT_TIMEZONE, GCP_PROJECT_ID, BIGQUERY_DATASET,
    BIGQUERY_SNAPSHOTS_TABLE, BIGQUERY_SNAPSHOTS_STAGE_TABLE, BIGQUERY_RUN_LOG_TABLE,
    validate_config
)
from src.sheets_reader import get_targets
from src.decodo_client import fetch_product
from src.bigquery_writer import insert_rows
from src.bigquery_sync import sync_targets, fetch_enabled_targets, run_query
from src.slack_reporter import post_message, send_alert
from src import parsers
from google.cloud import bigquery

# Initialize logging
logger = logging.getLogger(__name__)

def derive_domain(marketplace):
    value = (marketplace or '').lower().strip()
    if not value:
        return 'com'
    if 'amazon.' in value:
        return value.split('amazon.')[1]
    return value

def resolve_zip_for_slot(target, slot):
    slot_zip_map = {
        '08:00': 'zip_0800',
        '12:00': 'zip_1200',
        '16:00': 'zip_1600',
        '20:00': 'zip_2000'
    }
    field = slot_zip_map.get(slot)
    if field and target.get(field):
        return target[field]
    return target.get('zip_0800') or target.get('zip_1200') or target.get('zip_1600') or target.get('zip_2000')

class Runner:
    def __init__(self, slot, started_at=None):
        self.slot = slot
        self.run_started_at = started_at or datetime.datetime.now(pytz.utc)
        self.run_started_utc = self.run_started_at.isoformat()
        self.notes = []
        self.attempted = 0
        self.succeeded = 0
        self.failed = 0
        self.bsr_warnings = []
        self.retry_targets = []
        self.retry_target_map = {}

    def execute(self):
        logger.info(f"Starting execution for slot {self.slot}")
        
        # Validate configuration before running
        if not validate_config():
            logger.critical("Configuration validation failed. Aborting run.")
            return

        sheet_targets = get_targets()
        logger.info(f"Sheet rows read: {len(sheet_targets)}")
        
        sync_targets(sheet_targets)
        
        enabled_targets = fetch_enabled_targets()
        logger.info(f"Enabled targets: {len(enabled_targets)}")
        self.attempted = len(enabled_targets)
        
        snapshot_rows = []
        for target in enabled_targets:
            row = self.process_target(target, is_retry=False)
            if row:
                snapshot_rows.append(row)
        
        self.write_snapshot_rows(snapshot_rows)
        
        if self.retry_targets:
            logger.info(f"Retrying {len(self.retry_targets)} targets in 120s...")
            time.sleep(120)
            retry_rows = []
            targets_to_retry = self.retry_targets.copy()
            self.retry_targets = []
            self.retry_target_map = {}
            for target in targets_to_retry:
                row = self.process_target(target, is_retry=True)
                if row:
                    retry_rows.append(row)
            self.write_snapshot_rows(retry_rows)

        # Run Log
        log_row = {
            'run_started_at_utc': self.run_started_utc,
            'scheduled_slot': self.slot,
            'marketplace': DEFAULT_MARKETPLACE,
            'marketplace_timezone': DEFAULT_TIMEZONE,
            'attempted': self.attempted,
            'succeeded': self.succeeded,
            'failed': self.failed,
            'notes': ' | '.join(self.notes)
        }
        insert_rows(BIGQUERY_RUN_LOG_TABLE, [log_row])
        
        if self.bsr_warnings:
            send_alert(f"[Python] Missing BSR: {' | '.join(self.bsr_warnings)}")
        
        post_message(f"✅ [Python] Slot {self.slot} complete. Success: {self.succeeded}, Fail: {self.failed}")

    def process_target(self, target, is_retry=False):
        timezone_str = target.get('marketplace_timezone') or DEFAULT_TIMEZONE
        marketplace = target.get('marketplace') or DEFAULT_MARKETPLACE
        
        tz = pytz.timezone(timezone_str)
        local_dt = self.run_started_at.astimezone(tz)
        
        domain = derive_domain(marketplace)
        location_zip = resolve_zip_for_slot(target, self.slot)
        
        try:
            fetch_result = fetch_product({
                'asin': target['child_asin'],
                'domain': domain,
                'outputFormat': 'json',
                'geo': location_zip
            })
        except Exception as e:
            self.failed += 1
            self.notes.append(f"Fetch failed {target['child_asin']}: {str(e)}")
            return None
            
        if not fetch_result['success']:
            self.failed += 1
            self.notes.append(f"Decodo error {target['child_asin']}: {fetch_result['status']}")
            return None
            
        parsed_result = parsers.extract_result(fetch_result['body'] or {})
        
        parent_from_resp = (parsed_result.get('parent_asin') or parsed_result.get('parentAsin') or '').upper()
        parent = parent_from_resp or target.get('parent_asin')
        
        sale_price = parsers.extract_sale_price(parsed_result)
        list_price = parsers.extract_list_price(parsed_result)
        coupon_info = parsers.extract_coupon_info(parsed_result, marketplace)
        sales_volume_info = parsers.extract_sales_volume(parsed_result)
        delivery_info = parsers.extract_fastest_delivery(parsed_result, local_dt, timezone_str)
        bullets = parsers.extract_bullets(parsed_result)
        category_info = parsers.extract_category_info(parsed_result)
        
        if not category_info['bsr_top_rank'] and not category_info['bsr_leaf_rank']:
            if is_retry:
                self.bsr_warnings.append(f"{target['child_asin']}")
            else:
                self.queue_bsr_retry(target)
                
        badge_info = parsers.extract_badge_info(parsed_result)
        buybox_winner = parsers.extract_buybox_winner(parsed_result)
        
        rating = parsed_result.get('rating') or parsed_result.get('reviews', {}).get('rating')
        try:
            rating = float(rating) if rating else None
        except:
            rating = None
            
        reviews_count = parsed_result.get('reviews_count') or parsed_result.get('reviews', {}).get('count')
        if reviews_count:
            try:
                reviews_count = int(re.sub(r'[^0-9]', '', str(reviews_count)))
            except:
                reviews_count = None
        
        row = {
            'run_started_at_utc': self.run_started_utc,
            'scheduled_slot': self.slot,
            'marketplace': marketplace,
            'marketplace_timezone': timezone_str,
            'run_started_at_marketplace': local_dt.strftime('%Y-%m-%d %H:%M:%S'),
            'record_date': local_dt.strftime('%Y-%m-%d'),
            'child_asin': target['child_asin'],
            'parent_asin': parent,
            'portfolio': target.get('portfolio'),
            'ipn': target.get('ipn'),
            'location_zip': location_zip,
            'search_domain': domain,
            'link': parsed_result.get('url') or parsed_result.get('link'),
            'title': parsed_result.get('title'),
            'currency': parsers.extract_currency(parsed_result, 'USD' if marketplace == 'amazon.com' else None),
            'sale_price': str(sale_price) if sale_price is not None else None,
            'list_price': str(list_price) if list_price is not None else None,
            'rating': rating,
            'reviews_count': reviews_count,
            'buybox_winner': buybox_winner,
            'sales_volume_text': sales_volume_info['sales_volume_text'],
            'bought_in_past_month_min': sales_volume_info['bought_in_past_month_min'],
            'amazon_choice': badge_info['amazon_choice'],
            'badge': badge_info['badge'],
            'category_path': category_info['category_path'],
            'category_top': category_info['category_top'],
            'category_leaf': category_info['category_leaf'],
            'bsr_top_rank': category_info['bsr_top_rank'],
            'bsr_top_category': category_info['bsr_top_category'],
            'bsr_leaf_rank': category_info['bsr_leaf_rank'],
            'bsr_leaf_category': category_info['bsr_leaf_category'],
            'has_coupon': coupon_info['has_coupon'],
            'coupon_text': coupon_info['coupon_text'],
            'coupon_type': coupon_info['coupon_type'],
            'coupon_value': str(coupon_info['coupon_value']) if coupon_info['coupon_value'] is not None else None,
            'coupon_currency': coupon_info['coupon_currency'],
            'fastest_delivery_date': delivery_info['fastest_delivery_date'],
            'fastest_delivery_days': delivery_info['fastest_delivery_days'],
            'bullet_point_1': bullets[0],
            'bullet_point_2': bullets[1],
            'bullet_point_3': bullets[2],
            'bullet_point_4': bullets[3],
            'bullet_point_5': bullets[4],
            'bullet_point_6': bullets[5],
            'parse_status_code': fetch_result['status'],
            'raw_json': fetch_result['rawText'] or json.dumps(fetch_result['body'])
        }
        
        self.succeeded += 1
        return row

    def queue_bsr_retry(self, target):
        key = f"{target.get('marketplace')}|{target['child_asin']}"
        if key not in self.retry_target_map:
            self.retry_target_map[key] = True
            self.retry_targets.append(target)

    def write_snapshot_rows(self, rows):
        if not rows:
            return
            
        client = bigquery.Client(project=GCP_PROJECT_ID)
        dataset_id = BIGQUERY_DATASET
        stage_table_id = f"{GCP_PROJECT_ID}.{dataset_id}.{BIGQUERY_SNAPSHOTS_STAGE_TABLE}"
        final_table_id = f"{GCP_PROJECT_ID}.{dataset_id}.{BIGQUERY_SNAPSHOTS_TABLE}"
        
        # Load into stage
        job_config = bigquery.LoadTableFromJSONConfig(write_disposition="WRITE_APPEND")
        load_job = client.load_table_from_json(rows, stage_table_id, job_config=job_config)
        load_job.result()
        
        # MERGE into final
        merge_sql = f\"\"\"
        MERGE `{final_table_id}` T
        USING `{stage_table_id}` S
        ON T.marketplace = S.marketplace
          AND T.record_date = S.record_date
          AND T.scheduled_slot = S.scheduled_slot
          AND T.child_asin = S.child_asin
        WHEN MATCHED THEN UPDATE SET
          run_started_at_utc = S.run_started_at_utc,
          marketplace_timezone = S.marketplace_timezone,
          run_started_at_marketplace = S.run_started_at_marketplace,
          parent_asin = S.parent_asin,
          portfolio = S.portfolio,
          ipn = S.ipn,
          location_zip = S.location_zip,
          search_domain = S.search_domain,
          link = S.link,
          title = S.title,
          currency = S.currency,
          sale_price = S.sale_price,
          list_price = S.list_price,
          rating = S.rating,
          reviews_count = S.reviews_count,
          buybox_winner = S.buybox_winner,
          sales_volume_text = S.sales_volume_text,
          bought_in_past_month_min = S.bought_in_past_month_min,
          amazon_choice = S.amazon_choice,
          badge = S.badge,
          category_path = S.category_path,
          category_top = S.category_top,
          category_leaf = S.category_leaf,
          bsr_top_rank = S.bsr_top_rank,
          bsr_top_category = S.bsr_top_category,
          bsr_leaf_rank = S.bsr_leaf_rank,
          bsr_leaf_category = S.bsr_leaf_category,
          has_coupon = S.has_coupon,
          coupon_text = S.coupon_text,
          coupon_type = S.coupon_type,
          coupon_value = S.coupon_value,
          coupon_currency = S.coupon_currency,
          fastest_delivery_date = S.fastest_delivery_date,
          fastest_delivery_days = S.fastest_delivery_days,
          bullet_point_1 = S.bullet_point_1,
          bullet_point_2 = S.bullet_point_2,
          bullet_point_3 = S.bullet_point_3,
          bullet_point_4 = S.bullet_point_4,
          bullet_point_5 = S.bullet_point_5,
          bullet_point_6 = S.bullet_point_6,
          parse_status_code = S.parse_status_code,
          raw_json = S.raw_json
        WHEN NOT MATCHED THEN INSERT (
          run_started_at_utc, scheduled_slot, marketplace, marketplace_timezone, run_started_at_marketplace, record_date,
          child_asin, parent_asin, portfolio, ipn, location_zip, search_domain, link, title, currency, sale_price, list_price,
          rating, reviews_count, buybox_winner, sales_volume_text, bought_in_past_month_min, amazon_choice, badge, category_path,
          category_top, category_leaf, bsr_top_rank, bsr_top_category, bsr_leaf_rank, bsr_leaf_category, has_coupon, coupon_text,
          coupon_type, coupon_value, coupon_currency, fastest_delivery_date, fastest_delivery_days, bullet_point_1, bullet_point_2,
          bullet_point_3, bullet_point_4, bullet_point_5, bullet_point_6, parse_status_code, raw_json
        ) VALUES (
          S.run_started_at_utc, S.scheduled_slot, S.marketplace, S.marketplace_timezone, S.run_started_at_marketplace, S.record_date,
          S.child_asin, S.parent_asin, S.portfolio, S.ipn, S.location_zip, S.search_domain, S.link, S.title, S.currency, S.sale_price, S.list_price,
          S.rating, S.reviews_count, S.buybox_winner, S.sales_volume_text, S.bought_in_past_month_min, S.amazon_choice, S.badge, S.category_path,
          S.category_top, S.category_leaf, S.bsr_top_rank, S.bsr_top_category, S.bsr_leaf_rank, S.bsr_leaf_category, S.has_coupon, S.coupon_text,
          S.coupon_type, S.coupon_value, S.coupon_currency, S.fastest_delivery_date, S.fastest_delivery_days, S.bullet_point_1, S.bullet_point_2,
          S.bullet_point_3, S.bullet_point_4, S.bullet_point_5, S.bullet_point_6, S.parse_status_code, S.raw_json
        )
        \"\"\"
        client.query(merge_sql).result()
        
        # Truncate stage
        client.query(f"TRUNCATE TABLE `{stage_table_id}`").result()

def main():
    # Allow slot to be passed as an argument or environment variable (for Cloud Run)
    slot = os.getenv('SCHEDULED_SLOT')
    if len(sys.argv) >= 2:
        slot = sys.argv[1]

    if not slot:
        print("Error: No slot provided. Pass as argument or SCHEDULED_SLOT env var.")
        sys.exit(1)

    alt_slots = {'0800': '08:00', '1200': '12:00', '1600': '16:00', '2000': '20:00'}
    slot = alt_slots.get(slot, slot)

    if slot not in ['08:00', '12:00', '16:00', '20:00']:
        print(f"Error: Invalid slot '{slot}'. Use 08:00, 12:00, 16:00, or 20:00")
        sys.exit(1)

    runner = Runner(slot)
    runner.execute()

if __name__ == "__main__":
    main()

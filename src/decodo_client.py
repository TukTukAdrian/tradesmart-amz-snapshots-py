import requests
import time
import random
import json
from src.config import DECODO_BASIC_TOKEN

BASE_URL = 'https://scraper-api.decodo.com/v2/scrape'
MAX_RETRIES = 3
BASE_DELAY_MS = 1000

def build_amazon_url(domain, asin):
    normalized_domain = domain or 'com'
    if '.' not in normalized_domain:
        normalized_domain = 'amazon.' + normalized_domain
    if not normalized_domain.startswith('amazon.'):
        normalized_domain = 'amazon.' + normalized_domain.replace('amazon.', '', 1)
    return f"https://www.{normalized_domain}/dp/{asin}"

def build_payload(use_geo_target, asin, url, domain, output_format, geo):
    if use_geo_target:
        payload = {
            'target': 'amazon',
            'url': url,
            'query': asin,
            'parse': True,
            'geo': geo
        }
        if output_format:
            payload['output_format'] = output_format
        return payload
    return {
        'target': 'amazon_product',
        'query': asin,
        'url': url,
        'parse': True,
        'domain': domain,
        'output_format': output_format
    }

def fetch_product(params):
    if not params:
        raise ValueError('Missing parameters for Decodo fetch.')
    
    asin = params if isinstance(params, str) else params.get('asin')
    token = DECODO_BASIC_TOKEN
    if not token:
        raise ValueError('Missing DECODO_BASIC_TOKEN.')
    
    domain = (params.get('domain') or '').strip() or 'com'
    output_format = (params.get('outputFormat') or '').strip() or 'json'
    geo = (params.get('geo') or params.get('location') or '').strip()
    url = build_amazon_url(domain, asin)
    use_geo_target = bool(geo)
    
    payload = build_payload(use_geo_target, asin, url, domain, output_format, geo)
    
    headers = {
        'Authorization': f'Basic {token}',
        'Content-Type': 'application/json'
    }
    
    attempt = 0
    response = None
    while attempt < MAX_RETRIES:
        attempt += 1
        try:
            response = requests.post(BASE_URL, json=payload, headers=headers, timeout=60)
            status = response.status_code
            if status == 429 or status >= 500:
                delay = (3 ** (attempt - 1)) * (BASE_DELAY_MS / 1000.0) + (random.random() * 0.3)
                print(f"Retrying Decodo request after status {status} attempt {attempt} (delay {delay:.2f}s)")
                time.sleep(delay)
                continue
            break
        except requests.exceptions.RequestException as e:
            if attempt >= MAX_RETRIES:
                print(f"Decodo request threw error for {asin}: {e}")
                raise e
            delay = (3 ** (attempt - 1)) * (BASE_DELAY_MS / 1000.0) + (random.random() * 0.3)
            print(f"Retrying Decodo request after error attempt {attempt} (delay {delay:.2f}s)")
            time.sleep(delay)

    status_code = response.status_code if response else 0
    raw_text = response.text if response else ''
    body = None
    if raw_text:
        try:
            body = response.json()
        except Exception:
            body = None
            
    success = status_code == 200
    if not success:
        message = (body.get('message') if body else None) or (body.get('status') if body else None) or raw_text
        print(f"Decodo non-200 response for {asin}: status {status_code} message={message}")
        
    return {
        'status': status_code,
        'body': body,
        'rawText': raw_text,
        'success': success
    }

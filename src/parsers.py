import json
import re
from datetime import datetime, date, timedelta
import pytz

def get_product_payload(raw):
    payload = raw or {}
    if raw and isinstance(raw.get('results'), list) and len(raw['results']) > 0:
        first = raw['results'][0]
        if first and first.get('content') and first['content'].get('results'):
            payload = first['content']['results']
    elif raw and raw.get('root') and raw['root'].get('results'):
        payload = raw['root']['results']
    elif raw and raw.get('results') and isinstance(raw['results'], dict):
        payload = raw['results']
    return payload or {}

def unwrap(node):
    if not node:
        return {}
    if isinstance(node, list):
        return unwrap(node[0]) if len(node) > 0 else {}
    if node.get('data'):
        return unwrap(node['data'])
    if node.get('content'):
        content = node['content']
        if isinstance(content, str):
            try:
                content = json.loads(content)
            except Exception:
                content = None
        if content:
            return unwrap(content)
    if node.get('results'):
        return unwrap(node['results'])
    if node.get('result'):
        return unwrap(node['result'])
    return node

def extract_result(payload):
    return unwrap(get_product_payload(payload))

def normalize_ladder(items):
    ladder = []
    if not items:
        return ladder
    if not isinstance(items, list):
        items = [items]
    for entry in items:
        if not entry:
            continue
        if isinstance(entry, str):
            ladder.append(entry.strip())
        elif entry.get('name'):
            ladder.append(str(entry['name']).strip())
        elif entry.get('category'):
            ladder.append(str(entry['category']).strip())
        elif entry.get('title'):
            ladder.append(str(entry['title']).strip())
    return [t for t in ladder if t]

def get_primary_category_ladder(payload):
    if not payload or not payload.get('category') or not isinstance(payload['category'], list) or len(payload['category']) == 0:
        return []
    first = payload['category'][0]
    if not first or not first.get('ladder') or not isinstance(first['ladder'], list):
        return []
    return normalize_ladder(first['ladder'])

def normalize_sales_rank(sales_rank):
    entries = []
    if not sales_rank:
        return entries
    lst = sales_rank if isinstance(sales_rank, list) else [sales_rank]
    for entry in lst:
        if not entry:
            continue
        rank_val = entry.get('rank')
        rank = None
        if rank_val is not None:
            try:
                rank = int(re.sub(r'[^0-9]', '', str(rank_val)))
            except ValueError:
                rank = None
        
        ladder_source = entry.get('ladder') or entry.get('category') or entry.get('category_path') or entry.get('path')
        ladder_names = normalize_ladder(ladder_source)
        if not ladder_names and entry.get('category_name'):
            ladder_names.append(str(entry['category_name']).strip())
        
        entries.append({
            'rank': rank,
            'ladderNames': ladder_names,
            'depth': len(ladder_names) if ladder_names else 1
        })
    return entries

def find_entry_by_depth(entries, prefer_shallow):
    if not entries:
        return None
    selected = None
    for current in entries:
        if selected is None:
            selected = current
            continue
        if prefer_shallow:
            if current['depth'] < selected['depth']:
                selected = current
        else:
            if current['depth'] >= selected['depth']:
                selected = current
    return selected

def extract_category_info(payload):
    info = {
        'category_path': None,
        'category_top': None,
        'category_leaf': None,
        'bsr_top_rank': None,
        'bsr_leaf_rank': None,
        'bsr_top_category': None,
        'bsr_leaf_category': None
    }
    category_ladder = get_primary_category_ladder(payload)
    if category_ladder:
        info['category_path'] = ' > '.join(category_ladder)
    
    sales_ranks = normalize_sales_rank(payload.get('sales_rank'))
    
    top_entry = find_entry_by_depth(sales_ranks, True)
    leaf_entry = find_entry_by_depth(sales_ranks, False)
    
    if top_entry:
        info['category_top'] = top_entry['ladderNames'][0] if top_entry['ladderNames'] else None
        info['bsr_top_rank'] = top_entry['rank']
        info['bsr_top_category'] = info['category_top']
    
    if leaf_entry:
        info['category_leaf'] = leaf_entry['ladderNames'][-1] if leaf_entry['ladderNames'] else None
        info['bsr_leaf_rank'] = leaf_entry['rank']
        info['bsr_leaf_category'] = info['category_leaf'] or (leaf_entry['ladderNames'][0] if leaf_entry['ladderNames'] else None)

    if not top_entry and category_ladder:
        info['category_top'] = category_ladder[0]
    if not leaf_entry and category_ladder:
        info['category_leaf'] = category_ladder[-1]
        
    return info

def parse_price_candidate(candidates):
    for candidate in candidates:
        if candidate is None or candidate == '':
            continue
        if isinstance(candidate, (int, float)):
            return float(candidate)
        if isinstance(candidate, str):
            try:
                num = float(re.sub(r'[^0-9.]', '', candidate))
                return num
            except ValueError:
                continue
        if isinstance(candidate, dict):
            for key in ['amount', 'value', 'price']:
                if candidate.get(key) is not None:
                    try:
                        return float(candidate[key])
                    except ValueError:
                        continue
    return None

def extract_sale_price(result):
    candidates = [
        result.get('sale_price'),
        result.get('price'),
        result.get('price_value'),
        result.get('buybox_price'),
        result.get('buybox', [{}])[0].get('price') if isinstance(result.get('buybox'), list) and len(result['buybox']) > 0 else None,
        result.get('pricing', {}).get('current_price'),
        result.get('pricing', {}).get('buybox_price')
    ]
    return parse_price_candidate(candidates)

def extract_list_price(result):
    candidates = [
        result.get('price_strikethrough'),
        result.get('price_strike'),
        result.get('strike_price'),
        result.get('list_price'),
        result.get('pricing', {}).get('list_price')
    ]
    return parse_price_candidate(candidates)

def extract_currency(result, fallback='USD'):
    return (
        result.get('currency') or
        result.get('price', {}).get('currency') if isinstance(result.get('price'), dict) else None or
        result.get('pricing', {}).get('currency') or
        fallback
    )

def calculate_sales_volume_minimum(text):
    if not text:
        return None
    normalized = str(text).strip()
    if not normalized:
        return None
    multiplier = 1
    if re.search(r'[kK]\+?', normalized):
        multiplier = 1000
    elif re.search(r'[mM]\+?', normalized):
        multiplier = 1000000
    match = re.search(r'([\d,.]+)', normalized)
    if not match:
        return None
    try:
        value = float(match.group(1).replace(',', ''))
        return int(value * multiplier)
    except ValueError:
        return None

def extract_sales_volume(result):
    keys = ['sales_volume', 'sales_volume_text', 'bought_in_past_month', 'recent_sales']
    text = None
    for k in keys:
        if result.get(k):
            text = str(result[k])
            break
    min_vol = calculate_sales_volume_minimum(text)
    return {
        'sales_volume_text': text,
        'bought_in_past_month_min': min_vol
    }

def extract_coupon_info(result, marketplace):
    coupon_node = result.get('coupon') or result.get('coupons') or result.get('promo')
    text = ''
    if isinstance(coupon_node, str):
        text = coupon_node
    elif isinstance(coupon_node, dict):
        text = coupon_node.get('text') or coupon_node.get('description') or ''
    
    text = text.strip() if text else ''
    has_coupon = bool(text)
    coupon_type = None
    coupon_value = None
    coupon_currency = None
    
    if has_coupon:
        percent_match = re.search(r'([\d.]+)\s*%', text)
        amount_match = re.search(r'\$([\d.,]+)', text)
        if percent_match:
            coupon_type = 'PERCENT'
            coupon_value = float(percent_match.group(1))
        elif amount_match:
            coupon_type = 'AMOUNT'
            try:
                coupon_value = float(amount_match.group(1).replace(',', ''))
                if marketplace == 'amazon.com':
                    coupon_currency = 'USD'
            except ValueError:
                pass
                
    return {
        'has_coupon': has_coupon,
        'coupon_text': text if has_coupon else None,
        'coupon_type': coupon_type,
        'coupon_value': coupon_value,
        'coupon_currency': coupon_currency
    }

def parse_amazon_delivery_date(text, reference_date):
    if not text:
        return None
    cleaned = re.sub(r'(Arrives|Get it by|Delivery|Estimated|Estimate|Fastest|Prime members|FREE delivery)', '', str(text), flags=re.IGNORECASE)
    cleaned = re.sub(r'[^A-Za-z0-9 ,]', ' ', cleaned)
    cleaned = ' '.join(cleaned.split()).strip()
    if not cleaned:
        return None
    
    year = reference_date.year
    try:
        # Simple date parsing, might need adjustment for specific Amazon formats
        # e.g., "Monday, Oct 30"
        dt = datetime.strptime(f"{cleaned}, {year}", "%A, %b %d, %Y")
        dt = dt.replace(hour=0, minute=0, second=0, microsecond=0)
        
        ref_start = datetime(reference_date.year, reference_date.month, reference_date.day)
        if dt < ref_start:
            dt = dt.replace(year=year + 1)
        return dt
    except Exception:
        # Try without day of week
        try:
             dt = datetime.strptime(f"{cleaned}, {year}", "%b %d, %Y")
             dt = dt.replace(hour=0, minute=0, second=0, microsecond=0)
             ref_start = datetime(reference_date.year, reference_date.month, reference_date.day)
             if dt < ref_start:
                 dt = dt.replace(year=year+1)
             return dt
        except Exception:
            return None

def extract_fastest_delivery(payload, reference_date, timezone_str):
    candidates = []
    if isinstance(payload.get('delivery'), list):
        for item in payload['delivery']:
            if item and item.get('date') and item['date'].get('by'):
                candidates.append(item['date']['by'])
    
    if isinstance(payload.get('buybox'), list) and len(payload['buybox']) > 0:
        delivery_details = payload['buybox'][0].get('delivery_details')
        if isinstance(delivery_details, list):
            for detail in delivery_details:
                if detail and detail.get('date') and detail['date'].get('by'):
                    candidates.append(detail['date']['by'])
                    
    parsed_dates = [parse_amazon_delivery_date(c, reference_date) for c in candidates]
    parsed_dates = [d for d in parsed_dates if d]
    
    if not parsed_dates:
        return {
            'fastest_delivery_date': None,
            'fastest_delivery_days': None
        }
        
    parsed_dates.sort()
    fastest = parsed_dates[0]
    
    tz = pytz.timezone(timezone_str)
    date_str = fastest.strftime('%Y-%m-%d')
    
    ref_start = datetime(reference_date.year, reference_date.month, reference_date.day)
    diff_days = (fastest - ref_start).days
    if diff_days < 0:
        diff_days = 0
        
    return {
        'fastest_delivery_date': date_str,
        'fastest_delivery_days': diff_days
    }

def extract_bullets(result):
    bullets = []
    source = result.get('bullet_points') or result.get('bullets')
    if isinstance(source, str):
        source = source.split('\n')
    
    if not isinstance(source, list):
        source = []
        
    for entry in source:
        if entry:
            text = str(entry).strip()
            if text:
                bullets.append(text)
        if len(bullets) >= 6:
            break
            
    while len(bullets) < 6:
        bullets.append(None)
    return bullets

def extract_badge_info(payload):
    choice = bool(payload.get('amazon_choice'))
    return {
        'amazon_choice': choice,
        'badge': "Amazon's Choice" if choice else None
    }

def extract_buybox_winner(payload):
    if isinstance(payload.get('buybox'), list) and len(payload['buybox']) > 0:
        bb = payload['buybox'][0]
        seller = bb.get('seller_name') or bb.get('seller') or bb.get('seller_id')
        if seller:
            return str(seller)
    return None

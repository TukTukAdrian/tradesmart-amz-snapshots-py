import gspread
from src.config import TARGET_SHEET_ID, TARGET_SHEET_NAME, DEFAULT_MARKETPLACE, DEFAULT_TIMEZONE

def normalize_asin(value):
    if value is None:
        return ''
    return str(value).strip().upper()

def normalize_string(value):
    if value is None:
        return ''
    return str(value).strip()

def normalize_optional_string(value):
    s = normalize_string(value)
    return s if s else None

def normalize_boolean(value):
    if isinstance(value, bool):
        return value
    s = normalize_string(value).lower()
    return s in ('true', '1', 'yes')

def normalize_row(row_data):
    # Mapping based on HEADER_MAP in SheetsReader.gs
    # row_data is a dictionary from gspread get_all_records()
    # Keys will be the header names.
    
    # Let's assume the headers in the sheet match the keys we want or we can use indices
    # However, get_all_records returns a dict with headers as keys.
    # If headers are different, we might need a mapping.
    # Looking at SheetsReader.gs, it uses indices.
    
    # We will use a more robust way if possible.
    # For now, let's assume we can access them by expected names or provide a mapping.
    
    child = normalize_asin(row_data.get('child_asin')) or normalize_asin(row_data.get('Child ASIN'))
    if not child:
        return None
        
    marketplace = normalize_string(row_data.get('marketplace')) or normalize_string(row_data.get('Marketplace')) or DEFAULT_MARKETPLACE
    parent = normalize_asin(row_data.get('parent_asin')) or normalize_asin(row_data.get('Parent ASIN'))
    timezone = normalize_string(row_data.get('marketplace_timezone')) or normalize_string(row_data.get('Marketplace Timezone')) or DEFAULT_TIMEZONE
    enabled = normalize_boolean(row_data.get('enabled')) or normalize_boolean(row_data.get('Enabled'))
    portfolio = normalize_optional_string(row_data.get('portfolio')) or normalize_optional_string(row_data.get('Portfolio'))
    ipn = normalize_optional_string(row_data.get('ipn')) or normalize_optional_string(row_data.get('IPN'))
    zip0800 = normalize_optional_string(row_data.get('zip_0800')) or normalize_optional_string(row_data.get('Zip 0800'))
    zip1200 = normalize_optional_string(row_data.get('zip_1200')) or normalize_optional_string(row_data.get('Zip 1200'))
    zip1600 = normalize_optional_string(row_data.get('zip_1600')) or normalize_optional_string(row_data.get('Zip 1600'))
    zip2000 = normalize_optional_string(row_data.get('zip_2000')) or normalize_optional_string(row_data.get('Zip 2000'))
    
    return {
        'marketplace': marketplace,
        'marketplace_timezone': timezone,
        'parent_asin': parent,
        'child_asin': child,
        'enabled': enabled,
        'portfolio': portfolio,
        'ipn': ipn,
        'zip_0800': zip0800,
        'zip_1200': zip1200,
        'zip_1600': zip1600,
        'zip_2000': zip2000
    }

def get_targets():
    \"\"\"Fetches target data from the Google Sheet.\"\"\"
    try:
        gc = gspread.service_account()
        spreadsheet = gc.open_by_key(TARGET_SHEET_ID)
        worksheet = spreadsheet.worksheet(TARGET_SHEET_NAME)
        data = worksheet.get_all_records()
        
        normalized_rows = []
        for row in data:
            normalized = normalize_row(row)
            if normalized:
                normalized_rows.append(normalized)
        
        print(f"Successfully fetched {len(normalized_rows)} targets from Google Sheet.")
        return normalized_rows
    except Exception as e:
        print(f"Error reading from Google Sheet: {e}")
        return []

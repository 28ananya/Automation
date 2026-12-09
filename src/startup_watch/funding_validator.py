import re


def normalize_funding_amount(value):
    if not value:
        return None, None
    match = re.search(r"(US\$|USD|EUR|GBP|INR|CAD|AUD|CNY|RMB|JPY|CHF|Rs\.?|[$€£₹¥])", value, re.IGNORECASE)
    currency = match.group(1).upper() if match else "Unknown"
    normalized = re.sub(r"\s+", " ", value).strip()
    return normalized, currency


def classify_funding_status(title, summary):
    text = f"{title} {summary}".casefold()
    if re.search(r"\b(?:reportedly|rumour(?:ed)?|rumored|alleged(?:ly)?|target(?:s|ed)?|seeks? to raise|plans? to raise)\b", text):
        return "Reported or planned"
    if re.search(r"\b(?:raises?|raised|secured?|closed?|received)\b", text):
        return "Confirmed"
    return "Unknown"


def normalize_funding_round(value):
    if not value:
        return None
    round_name = re.sub(r"\s+", " ", value).strip()
    lowered = round_name.casefold()
    if lowered.startswith("seed"):
        return "Seed"
    match = re.fullmatch(r"series\s+([a-f])(?:\s+round)?", lowered)
    if match:
        return f"Series {match.group(1).upper()}"
    if lowered == "pre-seed":
        return "Pre-seed"
    return round_name

def extract_zipcode(address: str) -> str:
    if not address:
        return ""
    parts = address.rsplit(", ", 1)
    return parts[-1].strip() if len(parts) == 2 else address.strip()

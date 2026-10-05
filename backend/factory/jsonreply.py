import json, re

def extract(text: str) -> dict:
    """Pull the fenced ```json block every agent role in this package is asked
    to reply with, and parse it. Raises with the full reply on failure rather
    than guessing at a fallback shape."""
    match = re.search(r'```json\s*(\{.*?\})\s*```', text, re.DOTALL)
    if not match:
        raise ValueError(f"Model did not return a ```json block. Full reply:\n{text}")
    return json.loads(match.group(1))

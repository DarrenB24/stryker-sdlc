import json, re

def extract(text: str) -> dict:
    """Pull the fenced ```json block every agent role in this package is asked
    to reply with, and parse it. Falls back, in order, to an untagged fenced
    block and then to the largest balanced {...} object in the reply, so a model
    that drops the `json` tag or the fence entirely still parses. Raises with the
    full reply only when nothing in it parses as a JSON object."""
    candidates = []
    fenced = re.search(r'```json\s*(\{.*?\})\s*```', text, re.DOTALL)
    if fenced:
        candidates.append(fenced.group(1))
    any_fence = re.search(r'```[a-zA-Z0-9]*\s*(\{.*?\})\s*```', text, re.DOTALL)
    if any_fence:
        candidates.append(any_fence.group(1))
    # The outermost {...} span, as a last resort for a reply with no code fence at all.
    start, end = text.find('{'), text.rfind('}')
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    raise ValueError(f"Model did not return a ```json block. Full reply:\n{text}")

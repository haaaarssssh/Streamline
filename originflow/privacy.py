"""Regex detection + redaction of emails, phone numbers and API keys/tokens in instruction and solution.
Regex sirf andaaza lagate hain: ajeeb formats miss ho sakte hain aur lambe digit strings galat pakde ja sakte hain.
"""
import re
from collections import Counter

from .provenance import transform

# Order important hai: pehle key=value wale secrets, taaki ek secret do patterns se do baar na ginaa jaaye.
PATTERNS = [
    ("secret_assignment", re.compile(r"""(?i)\b(api[_-]?key|secret|token|password|passwd)\b(\s*[:=]\s*)(["'])[^"']{8,}\3"""), r"\1\2\3[REDACTED_SECRET]\3"),
    ("api_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"), "[REDACTED_API_KEY]"),
    ("aws_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_API_KEY]"),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36}\b"), "[REDACTED_API_KEY]"),
    ("bearer_token", re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{20,}"), "Bearer [REDACTED_TOKEN]"),
    ("email", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"), "[REDACTED_EMAIL]"),
    ("phone", re.compile(r"(?<!\w)(?:\+?\d{1,2}[\s.\-]?)?(?:\(\d{3}\)|\d{3})[\s.\-]\d{3}[\s.\-]\d{4}(?!\w)"), "[REDACTED_PHONE]"),
]


def redact(text):
    found = Counter()
    for name, pattern, replacement in PATTERNS:
        text, count = pattern.subn(replacement, text)
        found[name] += count

    # Sirf wahi patterns rakho jinka count 0 se zyada hai
    found_nonzero = {}
    for name in found:
        if found[name] > 0:
            found_nonzero[name] = found[name]
    return text, found_nonzero


def process(rec):
    """Record mein redaction karta hai, lineage likhta hai, aur kitni cheezein mili woh return karta hai."""
    new_text = {}
    total = Counter()
    for field in ["instruction", "solution"]:
        new_text[field], found = redact(rec[field])
        total.update(found)

    count = sum(total.values())
    rec["quality_metrics"]["pii_findings"] = count
    if count > 0:
        transform(rec, "redact_pii", instruction=new_text["instruction"], solution=new_text["solution"],
                  findings=dict(total))
    return count

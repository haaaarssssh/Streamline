"""Regex detection + redaction of emails, phone numbers and API keys/tokens in instruction and solution.
Regexes are heuristics: they miss exotic formats and can false-positive on long digit strings.
"""
import re
from collections import Counter

from .provenance import transform

# Order matters: key=value assignments first, so one secret is counted once, not by two patterns.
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
    for name, pattern, repl in PATTERNS:
        text, n = pattern.subn(repl, text)
        found[name] += n
    return text, {k: v for k, v in found.items() if v}


def process(rec):
    """Redact in place, record lineage, return the number of findings."""
    new = {}
    total = Counter()
    for field in ("instruction", "solution"):
        new[field], found = redact(rec[field])
        total.update(found)
    n = sum(total.values())
    rec["quality_metrics"]["pii_findings"] = n
    if n:
        transform(rec, "redact_pii", **new, findings=dict(total))
    return n

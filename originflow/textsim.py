"""Tiny text-similarity helpers shared by near-duplicate and contamination checks. No ML, no vector DB.
Normalisation (lowercase, alphanumeric tokens) makes case/whitespace/punctuation changes invisible.
"""
import hashlib
import re


def tokens(text):
    return frozenset(re.findall(r"[a-z0-9_]+", str(text).lower()))


def jaccard(a, b):
    return len(a & b) / len(a | b) if (a or b) else 1.0


def normalized_hash(text):
    # Order-preserving token hash: equal for texts that differ only in case/spacing/punctuation.
    return hashlib.sha256(" ".join(re.findall(r"[a-z0-9_]+", str(text).lower())).encode()).hexdigest()

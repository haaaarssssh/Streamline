"""Unit tests per stage: license gate, dedupe, PII redaction, contamination, provenance lineage."""
import pytest

from streamline import contamination, license_gate, privacy, provenance, validate


def rec(i, instruction, solution, **kw):
    raw = {"instruction": instruction, "solution": solution, "function_name": "f",
           "tests": [{"input": [1], "expected": 1}], "source": "s", "owner": "o",
           "license_id": "MIT", "permitted_usage": ["training"], **kw}
    return provenance.attach(raw, i, "v1")


@pytest.mark.parametrize("kw,reason", [
    ({"license_id": None}, "missing_license"),
    ({"license_id": ""}, "missing_license"),
    ({"license_id": "GPL-3.0-restricted"}, "invalid_license:GPL-3.0-restricted"),
    ({"permitted_usage": ["evaluation"]}, "usage_not_permitted"),
    ({"permitted_usage": None}, "usage_not_permitted"),
    ({"permitted_usage": []}, "usage_not_permitted"),
    ({}, None),
])
def test_license_gate(kw, reason):
    assert license_gate.check(rec(0, "a", "b", **kw)) == reason


def test_schema_validation():
    assert validate.schema_error(rec(0, "do x", "def f(a): return a")) is None
    assert "solution" in validate.schema_error({**rec(0, "do x", "y"), "solution": None})
    assert "tests" in validate.schema_error({**rec(0, "do x", "y"), "tests": "oops"})


def test_exact_duplicates_keep_first():
    a, b, c = rec(0, "same", "code"), rec(1, "same", "code"), rec(2, "other", "code")
    assert a["record_id"] != b["record_id"] and a["content_hash"] == b["content_hash"]
    dropped = validate.exact_duplicates([a, b, c])
    assert [(d["record_id"], kept) for d, kept in dropped] == [(b["record_id"], a["record_id"])]


def test_near_duplicates_detect_case_and_spacing_but_not_parameter_siblings():
    a = rec(0, "Write add_3(x) that returns x plus 3.", "def add_3(x):\n    return x + 3\n")
    shouty = rec(1, "  WRITE  ADD_3(X)  THAT  RETURNS  X  PLUS  3. please", "def add_3(x):\n    return x + 3\n")
    sibling = rec(2, "Write add_4(x) that returns x plus 4.", "def add_4(x):\n    return x + 4\n")
    dropped = validate.near_duplicates([a, shouty, sibling])
    assert [d["record_id"] for d, _, _ in dropped] == [shouty["record_id"]]
    assert sibling["quality_metrics"]["nearest_similarity"] < 0.9


@pytest.mark.parametrize("text,label,secret", [
    ("mail alice.smith@example.com now", "[REDACTED_EMAIL]", "alice.smith@example.com"),
    ("call +1 415-555-0132 today", "[REDACTED_PHONE]", "415-555-0132"),
    ("call (415) 555-0132 today", "[REDACTED_PHONE]", "555-0132"),
    ("key sk-AbCdEfGhIjKlMnOpQrStUvWxYz123456 here", "[REDACTED_API_KEY]", "sk-AbCd"),
    ("# AKIAIOSFODNN7EXAMPLE", "[REDACTED_API_KEY]", "AKIAIOSFODNN7EXAMPLE"),
    ("token ghp_" + "a" * 36, "[REDACTED_API_KEY]", "ghp_aaaa"),
    ("Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9", "[REDACTED_TOKEN]", "eyJhbGci"),
    ("password = 'hunter2hunter2'", "[REDACTED_SECRET]", "hunter2"),
])
def test_pii_redaction(text, label, secret):
    out, found = privacy.redact(text)
    assert label in out and secret not in out and found


@pytest.mark.parametrize("clean", [
    "def add(a, b):\n    return a + b\n", "x = 100 - 200 - 3000", "Write a function that returns the sum.",
    "TABLE = {1: 5050, 2: 'ab'}", "password_length = 12",
])
def test_no_false_positives_on_ordinary_code(clean):
    assert privacy.redact(clean) == (clean, {})


def test_redaction_updates_hash_and_lineage():
    r = rec(0, "Contact bob@example.org for help", "def f(x):\n    return x\n")
    h0 = r["content_hash"]
    assert privacy.process(r) == 1
    assert "bob@example.org" not in r["instruction"] and r["content_hash"] != h0
    step = r["transformation_history"][-1]
    assert (step["step"], step["before"], step["after"]) == ("redact_pii", h0, r["content_hash"])
    assert r["quality_metrics"]["pii_findings"] == 1


def test_contamination_exact_case_variant_similar_and_clean():
    evals = [{"instruction": "Write add_3(x) that returns x plus 3.", "solution": "def add_3(x):\n    return x + 3\n"},
             {"instruction": "Reverse a string s.", "solution": "def rev(s):\n    return s[::-1]\n"}]
    exact = rec(0, "Write add_3(x) that returns x plus 3.", "different body entirely")
    shouty = rec(1, "WRITE ADD_3(X) THAT RETURNS X PLUS 3.", "x")
    similar = rec(2, "Reverse a string s, please.", "def rev(s):\n    return s[::-1]\n")
    clean = rec(3, "Write add_104(x) that returns x plus 104.", "def add_104(x):\n    return x + 104\n")
    hits = contamination.find([exact, shouty, similar, clean], evals)
    assert set(hits) == {exact["record_id"], shouty["record_id"], similar["record_id"]}
    assert "exact" in hits[exact["record_id"]] and "similarity" in hits[similar["record_id"]]
    # a record that is only moderately alike (Jaccard ~0.67) must NOT be flagged
    moderate = rec(4, "Reverse the string s please.", "def rev(s):\n    return s[::-1]\n")
    assert contamination.find([moderate], evals) == {}

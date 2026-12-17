"""Validation: schema check, exact-duplicate removal (content hash), near-duplicate removal (Jaccard)."""
from pydantic import ValidationError

from .models import RawRecord
from .textsim import jaccard, tokens

FIELDS = ("instruction", "solution", "function_name", "tests", "source", "owner", "license_id", "permitted_usage")


def schema_error(rec):
    try:
        RawRecord.model_validate({k: rec.get(k) for k in FIELDS})
    except ValidationError as e:
        err = e.errors()[0]
        return f"{'.'.join(map(str, err['loc']))}: {err['msg']}"
    return None


def exact_duplicates(records):
    """First occurrence wins. Returns [(duplicate, kept_record_id)]."""
    seen, dropped = {}, []
    for r in records:
        if r["content_hash"] in seen:
            dropped.append((r, seen[r["content_hash"]]))
        else:
            seen[r["content_hash"]] = r["record_id"]
    return dropped


def near_duplicates(records, threshold=0.9):
    """O(n^2) pairwise Jaccard on instruction+solution tokens; fine for hundreds of records.
    Siblings that differ in a parameter (add_3 vs add_4) stay well below the threshold.
    Returns [(duplicate, kept_record_id, similarity)] and stores each kept record's nearest similarity.
    """
    kept, kept_tokens, dropped = [], [], []
    for r in records:
        t = tokens(f"{r['instruction']} {r['solution']}")
        best, best_id = 0.0, None
        for k, kt in zip(kept, kept_tokens):
            s = jaccard(t, kt)
            if s > best:
                best, best_id = s, k["record_id"]
        if best >= threshold:
            dropped.append((r, best_id, best))
        else:
            r["quality_metrics"]["nearest_similarity"] = round(best, 3)
            kept.append(r)
            kept_tokens.append(t)
    return dropped

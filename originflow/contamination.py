"""Contamination check: does a training record overlap a held-out eval set? Exact (normalised hash) or
similar (Jaccard on instruction+solution tokens). Training on eval data would inflate benchmark scores.
"""
from .textsim import jaccard, normalized_hash, tokens


def find(records, eval_rows, threshold=0.85):
    """Return {record_id: description of the matching eval row}."""
    eval_hashes = {normalized_hash(e["instruction"]): i for i, e in enumerate(eval_rows)}
    eval_tokens = [tokens(f"{e['instruction']} {e['solution']}") for e in eval_rows]
    hits = {}
    for r in records:
        h = normalized_hash(r["instruction"])
        if h in eval_hashes:
            hits[r["record_id"]] = f"exact instruction match with eval row {eval_hashes[h]}"
            continue
        t = tokens(f"{r['instruction']} {r['solution']}")
        scores = [jaccard(t, et) for et in eval_tokens]
        if scores and max(scores) >= threshold:
            hits[r["record_id"]] = f"similarity {max(scores):.2f} with eval row {scores.index(max(scores))}"
    return hits

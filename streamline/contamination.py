"""Contamination check: kya training record held-out eval set se milta-julta hai? Exact (normalised hash)
ya similar (Jaccard). Eval data par train kar diya to benchmark score jhootha ho jaata hai.
"""
from .textsim import jaccard, normalized_hash, tokens


def find(records, eval_rows, threshold=0.85):
    """Return {record_id: kis eval row se match hua uska description}."""
    # Eval rows ka instruction-hash -> row number, aur har eval row ke tokens pehle se bana lo
    eval_hashes = {}
    eval_tokens = []
    for number, eval_row in enumerate(eval_rows):
        eval_hashes[normalized_hash(eval_row["instruction"])] = number
        eval_tokens.append(tokens(eval_row["instruction"] + " " + eval_row["solution"]))

    hits = {}
    for record in records:
        # Pehle exact check: instruction ka normalised hash eval mein hai?
        hash_value = normalized_hash(record["instruction"])
        if hash_value in eval_hashes:
            hits[record["record_id"]] = "exact instruction match with eval row " + str(eval_hashes[hash_value])
            continue

        # Phir similarity check: sabse zyada milta-julta eval row dhundo
        my_tokens = tokens(record["instruction"] + " " + record["solution"])
        best_score = 0.0
        best_row = None
        for number in range(len(eval_tokens)):
            score = jaccard(my_tokens, eval_tokens[number])
            if score > best_score:
                best_score = score
                best_row = number
        if best_row is not None and best_score >= threshold:
            hits[record["record_id"]] = "similarity %.2f with eval row %d" % (best_score, best_row)
    return hits

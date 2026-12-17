"""Validation: schema check, exact duplicate hatana (content hash), near duplicate hatana (Jaccard)."""
from pydantic import ValidationError

from .models import RawRecord
from .textsim import jaccard, tokens

FIELDS = ["instruction", "solution", "function_name", "tests", "source", "owner", "license_id", "permitted_usage"]


def schema_error(rec):
    # Sirf schema ke fields nikaalo (baaki provenance fields schema ka hissa nahi hain).
    data = {}
    for field in FIELDS:
        data[field] = rec.get(field)
    try:
        RawRecord.model_validate(data)
    except ValidationError as error:
        first = error.errors()[0]
        location = ".".join(str(part) for part in first["loc"])
        return location + ": " + first["msg"]
    return None


def exact_duplicates(records):
    """Pehla record rakhte hain, baaki same hash wale duplicate. Return: [(duplicate, kept_record_id)]."""
    seen = {}      # content_hash -> pehle record ki id
    dropped = []
    for record in records:
        hash_value = record["content_hash"]
        if hash_value in seen:
            dropped.append((record, seen[hash_value]))
        else:
            seen[hash_value] = record["record_id"]
    return dropped


def near_duplicates(records, threshold=0.9):
    """Har record ko ab tak rakhe hue records se compare karta hai (Jaccard similarity).
    Hundreds of records ke liye O(n^2) theek hai. add_3 aur add_4 jaise bhai-behen records
    threshold se kaafi neeche rehte hain, isliye galat se nahi hatte.
    Return: [(duplicate, kept_record_id, similarity)]. Rakhe gaye record mein nearest_similarity save hoti hai.
    """
    kept = []
    kept_tokens = []
    dropped = []

    for record in records:
        my_tokens = tokens(record["instruction"] + " " + record["solution"])

        best_similarity = 0.0
        best_id = None
        for i in range(len(kept)):
            similarity = jaccard(my_tokens, kept_tokens[i])
            if similarity > best_similarity:
                best_similarity = similarity
                best_id = kept[i]["record_id"]

        if best_similarity >= threshold:
            dropped.append((record, best_id, best_similarity))
        else:
            record["quality_metrics"]["nearest_similarity"] = round(best_similarity, 3)
            kept.append(record)
            kept_tokens.append(my_tokens)
    return dropped

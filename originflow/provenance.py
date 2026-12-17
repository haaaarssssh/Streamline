"""Attaches provenance to every record and keeps lineage: content_hash is recomputed after each
transformation and the before/after hashes are appended to transformation_history.
"""
import hashlib
import json


def content_hash(instruction, solution):
    payload = json.dumps([str(instruction or "").strip(), str(solution or "").strip()])
    return hashlib.sha256(payload.encode()).hexdigest()


def attach(raw, index, version):
    h = content_hash(raw.get("instruction"), raw.get("solution"))
    return {
        **raw,
        # index keeps ids unique even when two rows have identical content (exact duplicates)
        "record_id": f"rec_{index:05d}_{h[:8]}",
        "source": raw.get("source"), "owner": raw.get("owner"),
        "license_id": raw.get("license_id"), "permitted_usage": raw.get("permitted_usage"),
        "content_hash": h,
        "transformation_history": [{"step": "ingest", "after": h}],
        "reviewer_id": None, "approval_status": "pending", "dataset_version": version,
        "quality_metrics": {}, "rejection": None,
    }


def transform(rec, step, instruction=None, solution=None, **details):
    """Change content and record the lineage step."""
    before = rec["content_hash"]
    if instruction is not None:
        rec["instruction"] = instruction
    if solution is not None:
        rec["solution"] = solution
    rec["content_hash"] = content_hash(rec.get("instruction"), rec.get("solution"))
    rec["transformation_history"].append({"step": step, "before": before, "after": rec["content_hash"], **details})


def set_status(rec, status, stage=None, reason=None):
    rec["approval_status"] = status
    rec["rejection"] = {"stage": stage, "reason": reason} if stage else None

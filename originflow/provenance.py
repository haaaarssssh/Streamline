"""Har record ko provenance deta hai aur lineage rakhta hai: har badlav ke baad content_hash dobara
banta hai aur (pehle, baad) ke hash transformation_history mein jud jaate hain.
"""
import hashlib
import json


def content_hash(instruction, solution):
    # Instruction aur solution dono ka sha256. Content badle to hash badal jaata hai.
    payload = json.dumps([str(instruction or "").strip(), str(solution or "").strip()])
    return hashlib.sha256(payload.encode()).hexdigest()


def attach(raw, index, version):
    hash_value = content_hash(raw.get("instruction"), raw.get("solution"))

    record = dict(raw)  # original row ki copy, usme provenance fields jodte hain
    # index isliye lagaya ki do exact duplicate rows ka hash same hota hai, par id alag honi chahiye
    record["record_id"] = "rec_" + str(index).zfill(5) + "_" + hash_value[:8]
    record["source"] = raw.get("source")
    record["owner"] = raw.get("owner")
    record["license_id"] = raw.get("license_id")
    record["permitted_usage"] = raw.get("permitted_usage")
    record["content_hash"] = hash_value
    record["transformation_history"] = [{"step": "ingest", "after": hash_value}]
    record["reviewer_id"] = None
    record["approval_status"] = "pending"
    record["dataset_version"] = version
    record["quality_metrics"] = {}
    record["rejection"] = None
    return record


def transform(rec, step, instruction=None, solution=None, **details):
    """Content badlo aur lineage mein ek step likh do (pehle ka hash, baad ka hash)."""
    hash_before = rec["content_hash"]
    if instruction is not None:
        rec["instruction"] = instruction
    if solution is not None:
        rec["solution"] = solution

    rec["content_hash"] = content_hash(rec.get("instruction"), rec.get("solution"))

    step_info = {"step": step, "before": hash_before, "after": rec["content_hash"]}
    step_info.update(details)
    rec["transformation_history"].append(step_info)


def set_status(rec, status, stage=None, reason=None):
    rec["approval_status"] = status
    if stage:
        rec["rejection"] = {"stage": stage, "reason": reason}
    else:
        rec["rejection"] = None

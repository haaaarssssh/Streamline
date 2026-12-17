"""Writes datasets/<version>/data.jsonl + manifest.json. Everything is deterministic (sorted, no timestamps)
so the same input + same pipeline always yields byte-identical output and an identical manifest.
"""
import hashlib
import json
from pathlib import Path


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_version(records, out_dir, version, filters, inputs):
    d = Path(out_dir) / "datasets" / version
    d.mkdir(parents=True, exist_ok=True)
    rows = sorted(records, key=lambda r: r["record_id"])
    data = "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows)
    (d / "data.jsonl").write_text(data)
    manifest = {
        "dataset_version": version,
        "record_count": len(rows),
        "data_sha256": hashlib.sha256(data.encode()).hexdigest(),
        "content_hashes_sha256": hashlib.sha256("\n".join(sorted(r["content_hash"] for r in rows)).encode()).hexdigest(),
        "filters_applied": filters,
        "inputs": inputs,
    }
    (d / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest

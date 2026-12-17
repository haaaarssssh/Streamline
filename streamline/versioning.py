"""datasets/<version>/data.jsonl aur manifest.json likhta hai. Sab kuch deterministic hai (sorted, koi
timestamp nahi), isliye same input aur same pipeline se hamesha same bytes aur same manifest banta hai.
"""
import hashlib
import json
from pathlib import Path


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_version(records, out_dir, version, filters, inputs):
    folder = Path(out_dir) / "datasets" / version
    folder.mkdir(parents=True, exist_ok=True)

    # record_id se sort karo taaki order hamesha same rahe
    rows = sorted(records, key=lambda record: record["record_id"])

    data = ""
    content_hashes = []
    for row in rows:
        data += json.dumps(row, sort_keys=True) + "\n"
        content_hashes.append(row["content_hash"])
    (folder / "data.jsonl").write_text(data)

    content_hashes.sort()
    manifest = {
        "dataset_version": version,
        "record_count": len(rows),
        "data_sha256": hashlib.sha256(data.encode()).hexdigest(),
        "content_hashes_sha256": hashlib.sha256("\n".join(content_hashes).encode()).hexdigest(),
        "filters_applied": filters,
        "inputs": inputs,
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest

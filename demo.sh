#!/usr/bin/env bash
# Full demo: generate data -> pipeline v1 -> (simulated) human review -> v2. Needs CodeJudge running (see README).
set -e
PY=${PY:-.venv/bin/python}
rm -rf out
$PY -m originflow.make_dataset
$PY -m originflow.pipeline run --raw data/raw.jsonl --eval data/eval.jsonl --out out --version v1
echo "=== simulated reviewer fills the CSV ==="
$PY -m originflow.simulate_reviewer out/review/review_queue.csv data/ground_truth.json out/review/reviewed.csv
$PY -m originflow.pipeline review-import --out out --csv out/review/reviewed.csv --version v2
echo "=== v1 manifest ==="; cat out/datasets/v1/manifest.json
echo "=== lineage of one corrected record ==="
$PY - <<'PY'
import json
for line in open("out/datasets/v2/data.jsonl"):
    r = json.loads(line)
    if any(h["step"] == "human_correction" for h in r["transformation_history"]):
        print(r["record_id"], r["approval_status"], "reviewer:", r["reviewer_id"])
        for h in r["transformation_history"]: print("  ", {k: (v[:10] if isinstance(v, str) and len(v) > 40 else v) for k, v in h.items()})
        break
PY

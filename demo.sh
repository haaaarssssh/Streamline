#!/usr/bin/env bash
# Full demo: data banao -> pipeline v1 -> (simulated) human review -> v2 -> benchmark. Scorethecode chalna chahiye (README dekho).
# Asli model ke saath benchmark: LLM_MODEL=ollama_chat/qwen2.5-coder:7b ./demo.sh
set -e
# .env mein GROQ_API_KEY jaisi cheezein ho sakti hain (git ignore karta hai). Key kabhi print nahi hoti.
if [ -f .env ]; then set -a; . ./.env; set +a; fi
PY=${PY:-.venv/bin/python}
MODELS="mock:strong,mock:weak"
if [ -n "$LLM_MODEL" ]; then MODELS="$MODELS,$LLM_MODEL"; fi

rm -rf out
$PY -m streamline.make_dataset
$PY -m streamline.pipeline run --raw data/raw.jsonl --eval data/eval.jsonl --out out --version v1
echo "=== simulated reviewer fills the CSV ==="
$PY -m streamline.simulate_reviewer out/review/review_queue.csv data/ground_truth.json out/review/reviewed.csv
$PY -m streamline.pipeline review-import --out out --csv out/review/reviewed.csv --version v2
echo "=== benchmark: 10 hard held-out tasks (30-39), 3 attempts each ==="
$PY -m streamline.pipeline benchmark --eval data/eval.jsonl --out out --models "$MODELS" --tasks 30,31,32,33,34,35,36,37,38,39 --attempts 3 --k 3
echo "=== v1 manifest ==="; cat out/datasets/v1/manifest.json
echo "=== lineage of one corrected record ==="
$PY - <<'PY'
import json
for line in open("out/datasets/v2/data.jsonl"):
    r = json.loads(line)
    if any(h["step"] == "human_correction" for h in r["transformation_history"]):
        print(r["record_id"], r["approval_status"], "reviewer:", r["reviewer_id"])
        for h in r["transformation_history"]:
            print("  ", {k: (v[:10] if isinstance(v, str) and len(v) > 40 else v) for k, v in h.items()})
        break
PY

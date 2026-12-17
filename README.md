# OriginFlow-lite

A provenance and data-quality pipeline for an instruction + Python-solution dataset. Every record carries
lineage metadata, passes licence, validation, privacy, sandboxed-code and contamination checks, and the approved
set is written as a **versioned, reproducible dataset** with a manifest. Failing records go to a human review
loop whose decisions (with `reviewer_id`) produce v2.

## Pipeline

```
raw.jsonl -> ingest + provenance -> licence gate -> schema -> exact dedupe -> near dedupe -> PII redaction
          -> code validation (CodeJudge sandbox) -> contamination vs eval set -> approve
          -> datasets/v1/{data.jsonl, manifest.json} + review/review_queue.csv + report.md
review_queue.csv --(human fills decision, reviewer_id)--> review-import --> datasets/v2/ (+ updated report.md)
```

| File | Role |
|---|---|
| `originflow/provenance.py` | attaches provenance fields; hash recomputed + lineage logged on every transformation |
| `originflow/license_gate.py` | allow-list of licences + requires `training` in `permitted_usage` |
| `originflow/validate.py` | Pydantic schema check, exact dedupe (sha256), near dedupe (Jaccard >= 0.9) |
| `originflow/privacy.py` | regex detect + redact emails, phones, API keys/tokens |
| `originflow/code_check.py` | runs each solution's tests through CodeJudge, flags failures |
| `originflow/review.py` | CSV export of flagged records; decision importer (approve/reject/correct) |
| `originflow/contamination.py` | overlap with the held-out eval set (normalised hash + similarity) |
| `originflow/versioning.py` | deterministic `datasets/<v>/` writer + manifest |
| `originflow/pipeline.py`, `report.py` | orchestration, CLI, report.md |
| `originflow/make_dataset.py` | synthetic dataset with a KNOWN number of planted problems |
| `originflow/simulate_reviewer.py` | demo-only stand-in for a human reviewer |

## Run it

Needs the sibling `codejudge` project (Docker + image built).

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export DOCKER_CONTEXT=default            # if your Docker needs it; see codejudge README
(cd ../codejudge && .venv/bin/uvicorn app.main:app --port 8000) &
./demo.sh                                 # ~30 s: generate, run v1, simulated review, v2
.venv/bin/python -m pytest -q tests       # 32 tests, ~5 s (starts its own CodeJudge for one integration test)
```

## Demo output (real run)

The generator planted these problems: `{"missing_license":12,"invalid_license":10,"usage_not_permitted":10,"schema_invalid":5,"records_with_pii":15,"failing_code":12,"exact_duplicates":8,"near_duplicates":10,"contaminated":15,"total_raw_rows":288}`

Final `report.md` (after review import):

# OriginFlow-lite report

| Stage | In | Out | Change | Note |
|---|---:|---:|---:|---|
| ingest + provenance | 288 | 288 | +0 | 0 unparseable lines |
| license gate | 288 | 256 | -32 | missing/invalid licence or no training permission |
| schema validation | 256 | 251 | -5 |  |
| exact dedupe | 251 | 243 | -8 | sha256 of instruction+solution |
| near dedupe | 243 | 233 | -10 | Jaccard >= 0.9 on normalised tokens |
| PII / secrets redaction | 233 | 233 | +0 | 15 records redacted, 15 findings |
| code validation (CodeJudge) | 233 | 221 | -12 | 12 flagged for human review |
| contamination check | 221 | 206 | -15 | 15 records overlap the eval set (approvable and flagged both checked) |
| human review | 206 | 216 | +10 | approved=2, corrected_and_approved=8, rejected=2 |

## Summary

- **ingested rows**: 288
- **blocked by license**: 32
- **schema invalid**: 5
- **exact duplicates**: 8
- **near duplicates**: 10
- **records with PII**: 15
- **failed code (flagged)**: 12
- **blocked by contamination**: 15
- **approved (v1)**: 206
- **reviewer decisions**: {'corrected_and_approved': 8, 'rejected': 2, 'approved': 2}
- **approved (v2)**: 216

Lineage of one record that a reviewer corrected (hashes shortened):

```
=== lineage of one corrected record ===
rec_00019_c633d400 approved reviewer: reviewer_01
   {'after': 'c633d400de', 'step': 'ingest'}
   {'after': '44760817d3', 'before': 'c633d400de', 'reviewer_id': 'reviewer_01', 'step': 'human_correction'}
   {'decision': 'correct', 'reviewer_id': 'reviewer_01', 'step': 'human_review'}
```

Every count above equals the planted number (license: 12+10+10=32, schema 5, exact dups 8, near dups 10,
PII 15, failing code 12, contaminated 15), and `test_report_counts_match_planted_problems` asserts that.
v1 has 206 approved records; v2 adds 10 reviewed ones (8 corrected and re-verified in the sandbox, 2 approved
as-is; 2 rejected).

## Design choices
- **Records keep their row all the way through.** Each has `approval_status` (pending/approved/flagged/rejected/blocked) and a `rejection` stage+reason, so every report number comes from the data itself.
- **Lineage:** `content_hash` is recomputed after redaction or human correction, and `transformation_history` stores before/after hashes.
- **Failing code is flagged, not dropped,** so a human can fix it; **corrections are re-run in the sandbox** before approval and re-scanned for secrets.
- **Contamination runs before the dataset is written** (the spec lists it after versioning): otherwise v1 would ship contaminated records.
- **Reproducibility:** output is sorted, hashed and has no timestamps, so the same inputs give byte-identical `data.jsonl` and `manifest.json` (tested).
- **Similarity without ML:** lowercase alphanumeric token sets + Jaccard. Parameter siblings (`add_3` vs `add_4`) score well below the 0.9 threshold.

## What went wrong while building
- A contamination test failed because my "similar" example scored Jaccard 0.67 against the 0.85 threshold. The code was right; the test data was wrong. I fixed the example and added a check that a moderately similar record is *not* flagged.

## Limitations (honest)
- `data/raw.jsonl` deliberately contains **fake** secrets (AWS's documented example key, a made-up `sk-` string, an example email/phone) so redaction can be tested; secret scanners may flag them. They are not real credentials.
- Size: ~680 lines of code (about 530 excluding the dataset generator and demo reviewer), over the 500-line target; I preferred readable stages over squeezing.
- **The dataset is synthetic and I wrote both the generator and the detectors.** Counts matching the planted numbers shows the stages are consistent, not that they generalise to messy real data.
- Regex PII detection is heuristic: it misses unusual formats, can false-positive on long digit strings, and only scans instruction and solution (not test values).
- "Tests pass" is the only correctness signal; passing the dataset's own tests does not prove a solution is right.
- Near-dup/contamination use a hand-picked threshold and an O(n^2) comparison; fine for hundreds of records, not millions.
- Licences are trusted from metadata against a hard-coded allow-list; nothing verifies the real licence.
- `reviewer_id` is free text (no authentication). The demo reviewer is a script using ground truth.
- Stage order affects counts (a duplicate of a licence-blocked record is counted under licence, not dedupe).
- Most tests use an in-process FakeJudge for speed; one integration test checks it agrees with the real sandbox on a 30-row slice. Code runs in Docker, which is for demos, not hostile code.

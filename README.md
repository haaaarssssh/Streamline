# OriginFlow-lite

A provenance and data-quality pipeline for an instruction + Python-solution dataset. Every record carries
lineage metadata, passes licence, validation, privacy, sandboxed-code and contamination checks, and the approved
set is written as a **versioned, reproducible dataset** with a manifest. Failing records go to a human review
loop whose decisions (with `reviewer_id`) produce v2. A benchmark step then measures models (Pass@1 / Pass@k) on a held-out task set with the same sandbox.
The code is deliberately plain (simple loops and functions, Hinglish comments) so it is easy to read and explain.

## Pipeline

```
raw.jsonl -> ingest + provenance -> licence gate -> schema -> exact dedupe -> near dedupe -> PII redaction
          -> code validation (CodeJudge sandbox) -> contamination vs eval set -> approve
          -> datasets/v1/{data.jsonl, manifest.json} + review/review_queue.csv + report.md
review_queue.csv --(human fills decision, reviewer_id)--> review-import --> datasets/v2/ (+ updated report.md)
eval.jsonl (40 tasks) --> benchmark: model -> code -> CodeJudge -> label -> Pass@k table (CSV + report.md)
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
| `originflow/benchmark.py` | prompt, code extraction, mock + LiteLLM models (with 429 retry), grading labels, Pass@k, summary table |
| `originflow/pipeline.py`, `report.py` | orchestration, CLI (`run`, `review-import`, `benchmark`), report.md |
| `originflow/textsim.py`, `models.py`, `judge.py` | token/Jaccard helpers, Pydantic schema, CodeJudge HTTP client |
| `originflow/make_dataset.py` | synthetic dataset with a KNOWN number of planted problems |
| `originflow/simulate_reviewer.py` | demo-only stand-in for a human reviewer |

## Run it

Needs the sibling `codejudge` project (Docker + image built).

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export DOCKER_CONTEXT=default            # if your Docker needs it; see codejudge README
(cd ../codejudge && .venv/bin/uvicorn app.main:app --port 8000) &
./demo.sh                                 # ~5 min: generate, run v1, simulated review, v2, benchmark (mock models)
.venv/bin/python -m pytest -q tests       # 47 tests, ~26 s (starts its own CodeJudge for one integration test)
```

The code check runs records one at a time (simple, not fast): about 0.65 s per record, so ~2.5 minutes for the pipeline.

Real models in the benchmark (LiteLLM names):
```bash
LLM_MODEL=ollama_chat/qwen2.5-coder:7b ./demo.sh        # local, no key (needs `ollama serve`)
cp .env.example .env  # put GROQ_API_KEY in .env (git-ignored), then:
LLM_MODEL=groq/openai/gpt-oss-120b ./demo.sh
```
Only the 10 hard tasks are used by the demo; run `python -m originflow.pipeline benchmark --help` for all options.

## Demo output (real run)

The generator planted these problems: `{"missing_license":12,"invalid_license":10,"usage_not_permitted":10,"schema_invalid":5,"records_with_pii":15,"failing_code":12,"exact_duplicates":8,"near_duplicates":10,"contaminated":15,"total_raw_rows":288,"eval_tasks":40}`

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

## Benchmark (real run)

The 40 held-out tasks in `data/eval.jsonl` (each with `function_name` and tests) do two jobs: the contamination check
protects them, and the benchmark runs models on them. Single-shot generation: one prompt, one answer, graded in CodeJudge,
labelled `pass` / `syntax` / `runtime` / `wrong_answer`. Run on the 10 hard tasks (30-39), 3 attempts each:

| Model | Pass@1 | Pass@3 | Syntax | Runtime | Wrong answer | Avg tokens |
|---|---:|---:|---:|---:|---:|---:|
| mock:strong | 0.800 | 0.9 | 0 | 0 | 6 | 47 |
| mock:weak | 0.500 | 0.9 | 4 | 4 | 7 | 44 |
| ollama_chat/qwen2.5-coder:7b (local, CPU) | 0.833 | 0.9 | 0 | 2 | 3 | 117 |
| groq/openai/gpt-oss-120b | 1.000 | 1.0 | 0 | 0 | 0 | 246 |

- **Mock rows only test the harness**; their numbers are their configured rates, not evidence about any model.
- **The two real rows are 30 attempts each**, so this is a smoke test, not an evaluation. qwen scored 0.967 on an earlier identical run and 0.833 on this one (sampling at temperature 0.7), which shows how noisy 30 attempts are.
- qwen's failures were real mistakes visible in `results.csv` (it stores each attempt's code): `s[-1]` crashing on an empty string, `itertools` used without an import, and a `word_count` that did not lowercase before counting.
- The Groq latency column (about 7 s) includes time spent waiting on rate-limit retries (the account allowed 10 requests/minute), so it is **not** model speed.
- Classification was checked against the real sandbox: for 400 mock attempts, the outcome each mock intended matched the label from real CodeJudge responses (0 mismatches).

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
- Size: about 1,280 lines of code (about 1,000 excluding the dataset generator and demo reviewer), well over the 500-line target; I chose plain, spelled-out code (no thread pool, no comprehensions in the pipeline) over squeezing.
- **Benchmark tasks are easy.** A strong model passes all of them (gpt-oss-120b: 30/30), so Pass@k saturates and cannot separate good models. Real signal needs harder or more varied tasks.
- Real-model rows are 30 attempts on 10 tasks: noisy (qwen moved from 0.967 to 0.833 between identical runs).
- The benchmark demo covers the 10 hard tasks only; the 30 contaminated/`add_N` tasks are not benchmarked in the demo.
- A Groq account on a low rate limit (10 requests/minute seen) slows the run; `LiteLLMModel` waits 10 s and retries up to 8 times, then raises.
- No test exercises a live provider; the retry logic is tested with a fake `litellm.completion`.
- **The dataset is synthetic and I wrote both the generator and the detectors.** Counts matching the planted numbers shows the stages are consistent, not that they generalise to messy real data.
- Regex PII detection is heuristic: it misses unusual formats, can false-positive on long digit strings, and only scans instruction and solution (not test values).
- "Tests pass" is the only correctness signal; passing the dataset's own tests does not prove a solution is right.
- Near-dup/contamination use a hand-picked threshold and an O(n^2) comparison; fine for hundreds of records, not millions.
- Licences are trusted from metadata against a hard-coded allow-list; nothing verifies the real licence.
- `reviewer_id` is free text (no authentication). The demo reviewer is a script using ground truth.
- Stage order affects counts (a duplicate of a licence-blocked record is counted under licence, not dedupe).
- Records are graded sequentially (a thread pool was removed for readability), so the pipeline is slower than it could be.
- Most tests use an in-process FakeJudge for speed; one integration test checks it agrees with the real sandbox on a 30-row slice. Code runs in Docker, which is for demos, not hostile code.

# Streamline

A **provenance and data-quality pipeline** for a code dataset (instruction + Python solution), plus a small **model benchmark** on a held-out task set.
Every record carries lineage metadata and passes license, validation, privacy, sandboxed-code and contamination checks. The approved records are written as
a **versioned, reproducible dataset** with a manifest. Failing records go through a human review loop whose decisions (with a `reviewer_id`) produce v2.
A benchmark step then measures models (Pass@1 / Pass@k) with the same sandbox.

It depends on the companion repo **Scorethecode** (a sandboxed code-execution API) to run code safely.

> **Status:** a learning / portfolio project run on **synthetic data**. The detectors were written by the same person who planted the problems, so matching
> counts show the stages are consistent, not that they generalise to messy real data (see [Limitations](#limitations-honest)).

## Contents
[Pipeline](#pipeline) · [Quick start](#quick-start) · [CLI](#cli) · [Input format](#input-format) · [Outputs](#outputs) · [Demo output](#demo-output-real-run) ·
[Benchmark](#benchmark-real-run) · [Tests](#tests) · [Design choices](#design-choices) · [Limitations](#limitations-honest) · [Project layout](#project-layout)

## Pipeline

```
raw.jsonl -> ingest + provenance -> license gate -> schema -> exact dedupe -> near dedupe -> PII redaction
          -> code validation (Scorethecode sandbox) -> contamination vs eval set -> approve
          -> datasets/v1/{data.jsonl, manifest.json} + review/review_queue.csv + report.md
review_queue.csv --(human fills decision, reviewer_id)--> review-import --> datasets/v2/ (+ updated report.md)
eval.jsonl (40 tasks) --> benchmark: model -> code -> Scorethecode -> label -> Pass@k table (CSV + report.md)
```

| Stage | What it does |
|---|---|
| Provenance | every record gets `record_id`, `source`, `owner`, `license_id`, `permitted_usage`, `content_hash` (sha256), `transformation_history`, `reviewer_id`, `approval_status`, `dataset_version`, `quality_metrics` |
| License gate | blocks records with a missing or unknown license, or without `training` in `permitted_usage` |
| Schema validation | Pydantic check of required fields and types |
| Exact dedupe | equal `content_hash`; first occurrence wins |
| Near dedupe | lowercase alphanumeric token sets, Jaccard similarity >= 0.9 |
| PII / secrets | regex detect + redact emails, phone numbers, API keys and tokens |
| Code validation | each solution runs against its own tests in Scorethecode; failures are **flagged for review, not dropped** |
| Contamination | overlap with the held-out eval set: normalised-instruction hash or Jaccard >= 0.85 |
| Human review | CSV export; importer applies approve / reject / correct, requires a `reviewer_id`, re-checks corrections in the sandbox |
| Versioning | deterministic `datasets/<version>/` folder with a manifest |
| Benchmark | models solve held-out tasks, graded in Scorethecode; Pass@1, Pass@k, error breakdown, tokens, latency |

## Quick start

Requirements: Python 3.11+, Docker, and the **Scorethecode** repo running (Streamline calls it over HTTP at `http://localhost:8000`).

```bash
# 1. Scorethecode (separate repo), in one terminal
git clone https://github.com/haaaarssssh/Scorethecode.git scorethecode && cd scorethecode
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
docker build -f sandbox/Dockerfile -t scorethecode-sandbox .
.venv/bin/uvicorn app.main:app --port 8000

# 2. Streamline, in another terminal
git clone https://github.com/haaaarssssh/Streamline.git streamline && cd streamline
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./demo.sh        # about 5 minutes: generate data, run v1, simulated review, v2, benchmark with mock models
```

If your Docker needs it: `export DOCKER_CONTEXT=default`. To use a Scorethecode on another address, set `SCORETHECODE_URL` or pass `--judge-url`.
The pipeline exits with an error if Scorethecode's `/health` is not OK.

Record grading is sequential (about 0.65 s per record), so the pipeline stage takes roughly 2.5 minutes.

## CLI

```bash
python -m streamline.make_dataset                       # data/raw.jsonl, eval.jsonl, ground_truth.json, planted.json

python -m streamline.pipeline run --raw data/raw.jsonl --eval data/eval.jsonl --out out --version v1

python -m streamline.simulate_reviewer out/review/review_queue.csv data/ground_truth.json out/review/reviewed.csv   # demo only
python -m streamline.pipeline review-import --out out --csv out/review/reviewed.csv --version v2

python -m streamline.pipeline benchmark --eval data/eval.jsonl --out out \
    --models mock:strong,mock:weak --tasks 30,31,32,33,34,35,36,37,38,39 --attempts 3 --k 3
```

Benchmark options: `--models` is a comma-separated list of `mock:strong`, `mock:weak` or any [LiteLLM](https://docs.litellm.ai) model name;
`--tasks` selects eval task numbers (default: all 40); `--attempts` is samples per task; `--k` is the k in Pass@k (must be <= attempts).

**Real models** (optional):
```bash
LLM_MODEL=ollama_chat/qwen2.5-coder:7b ./demo.sh          # local, no key (needs `ollama serve`)
cp .env.example .env                                       # put GROQ_API_KEY in .env (git-ignored)
LLM_MODEL=groq/openai/gpt-oss-120b ./demo.sh
```
`.env` is git-ignored; never commit a real key. On a low provider rate limit the client waits 10 s and retries up to 8 times.

## Input format

One JSON object per line in `raw.jsonl`:

| Field | Meaning |
|---|---|
| `instruction`, `solution` | the task text and the Python solution |
| `function_name`, `tests` | function to call and `[{"input": [...], "expected": ...}]` |
| `source`, `owner` | where it came from and who owns it |
| `license_id`, `permitted_usage` | e.g. `"MIT"`, `["training", "evaluation"]` (may be missing: the license gate decides) |

Eval tasks (`eval.jsonl`) additionally carry the reference `solution` (used only for the contamination similarity check; the benchmark never shows it to a model).

## Outputs

| Path | Content |
|---|---|
| `out/report.md` | counts at every stage, summary, and the benchmark table |
| `out/datasets/v1/`, `v2/` | `data.jsonl` + `manifest.json` (hashes, counts, filters applied, input hashes) |
| `out/review/review_queue.csv` | records flagged for a human |
| `out/benchmark/results.csv`, `summary.csv` | every attempt (label, reward, the model's code, tokens, latency) and the per-model table |
| `out/work/` | full records with `transformation_history`, used by `review-import` |

## Demo output (real run)

The generator planted these problems: `{"missing_license":12,"invalid_license":10,"usage_not_permitted":10,"schema_invalid":5,"records_with_pii":15,"failing_code":12,"exact_duplicates":8,"near_duplicates":10,"contaminated":15,"total_raw_rows":288,"eval_tasks":40}`

Final `report.md` (after review import):

**Streamline report**

| Stage | In | Out | Change | Note |
|---|---:|---:|---:|---|
| ingest + provenance | 288 | 288 | +0 | 0 unparseable lines |
| license gate | 288 | 256 | -32 | missing/invalid licence or no training permission |
| schema validation | 256 | 251 | -5 |  |
| exact dedupe | 251 | 243 | -8 | sha256 of instruction+solution |
| near dedupe | 243 | 233 | -10 | Jaccard >= 0.9 on normalised tokens |
| PII / secrets redaction | 233 | 233 | +0 | 15 records redacted, 15 findings |
| code validation (Scorethecode) | 233 | 221 | -12 | 12 flagged for human review |
| contamination check | 221 | 206 | -15 | 15 records overlap the eval set (approvable and flagged both checked) |
| human review | 206 | 216 | +10 | approved=2, corrected_and_approved=8, rejected=2 |

**Summary**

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

Every count above equals the planted number (license: 12+10+10=32, schema 5, exact duplicates 8, near duplicates 10, PII 15, failing code 12,
contaminated 15), and `test_report_counts_match_planted_problems` asserts that. v1 has 206 approved records; v2 adds 10 reviewed ones
(8 corrected and re-verified in the sandbox, 2 approved as-is; 2 rejected).

## Benchmark (real run)

The 40 held-out tasks in `data/eval.jsonl` (each with `function_name` and tests) do two jobs: the contamination check
protects them, and the benchmark runs models on them. Single-shot generation: one prompt, one answer, graded in Scorethecode,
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
- Classification was checked against the real sandbox: for 400 mock attempts, the outcome each mock intended matched the label from real Scorethecode responses (0 mismatches).

## Tests

```bash
.venv/bin/python -m pytest -q tests      # 47 tests, about 26 s
```
Most tests use an in-process fake judge for speed; one integration test starts a real Scorethecode (set `SCORETHECODE_DIR` to the Scorethecode checkout if it is not at `../scorethecode`)
and checks it agrees with the fake on a 30-row slice. Covered: license block, dedupe, PII redaction, contamination, manifest reproducibility, review loop,
Pass@k values, code extraction, error classification, rate-limit retry.

## Design choices
- **Records keep their row all the way through.** Each has `approval_status` (pending / approved / flagged / rejected / blocked) and a `rejection` stage + reason, so every report number comes from the data itself.
- **Lineage:** `content_hash` is recomputed after redaction or human correction, and `transformation_history` stores before/after hashes.
- **Failing code is flagged, not dropped,** so a human can fix it; **corrections are re-run in the sandbox** before approval and re-scanned for secrets.
- **Contamination runs before the dataset is written:** otherwise v1 would ship contaminated records.
- **Reproducibility:** output is sorted, hashed and has no timestamps, so the same inputs give byte-identical `data.jsonl` and `manifest.json` (tested).
- **Similarity without ML:** lowercase alphanumeric token sets + Jaccard. Parameter siblings (`add_3` vs `add_4`) score well below the 0.9 threshold.
- **Plain code on purpose:** simple loops and functions and comments that explain *why*, so the whole pipeline can be read and explained.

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

## Project layout

```
streamline/provenance.py     attach provenance; recompute hash + log lineage on every transformation
streamline/license_gate.py   license allow-list + training permission
streamline/validate.py       schema check, exact dedupe, near dedupe
streamline/privacy.py        regex PII / secrets detection and redaction
streamline/code_check.py     run each solution's tests through Scorethecode
streamline/review.py         CSV export of flagged records; decision importer
streamline/contamination.py  overlap with the held-out eval set
streamline/versioning.py     deterministic datasets/<version>/ writer + manifest
streamline/benchmark.py      prompt, code extraction, mock + LiteLLM models, grading labels, Pass@k, summary
streamline/pipeline.py       orchestration and CLI (run, review-import, benchmark)
streamline/report.py         report.md rendering
streamline/textsim.py, models.py, judge.py   Jaccard helpers, Pydantic schema, Scorethecode HTTP client
streamline/make_dataset.py   synthetic dataset with a KNOWN number of planted problems
streamline/simulate_reviewer.py  demo-only stand-in for a human reviewer
data/                        generated sample data;  out/  sample output of a real run
tests/                       47 tests;  EXPLAIN.md  interview questions and answers
```

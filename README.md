# Streamline

**A data-quality, provenance and evaluation pipeline for code datasets.**

You give it a pile of coding examples (a task description plus a Python solution and tests). It tells you which examples you may legally use, removes duplicates, hides
private information, runs the code to see whether it really works, keeps a human in the loop for the doubtful ones, and writes the result as a **numbered, reproducible
dataset** where every example carries its own history. It can then **measure AI models** on a held-out set of tasks and report how often they get them right.

It relies on the companion project **[Scorethecode](https://github.com/haaaarssssh/Scorethecode)**, a sandboxed code-execution API, to run code safely.

> **Status:** a learning / portfolio project run on **synthetic data**. The detectors were written by the same person who planted the problems, so matching counts show the
> stages are consistent, not that they generalise to messy real data. See [Limitations](#limitations-honest).

## Table of contents
1. [What it does and why it exists](#what-it-does-and-why-it-exists)
2. [Key concepts](#key-concepts)
3. [Architecture and workflows](#architecture-and-workflows)
4. [Prerequisites](#prerequisites)
5. [Installation](#installation)
6. [Quick tour: run the whole demo](#quick-tour-run-the-whole-demo)
7. [Step-by-step tutorial](#step-by-step-tutorial)
8. [Understanding the outputs](#understanding-the-outputs)
9. [The human review loop](#the-human-review-loop)
10. [Using your own data](#using-your-own-data)
11. [The benchmark](#the-benchmark)
12. [CLI reference](#cli-reference)
13. [Configuration](#configuration)
14. [How it works inside](#how-it-works-inside)
15. [Troubleshooting](#troubleshooting)
16. [FAQ](#faq)
17. [Demo output (real run)](#demo-output-real-run) · [Benchmark (real run)](#benchmark-real-run) · [Tests](#tests) · [Design choices](#design-choices) · [Limitations](#limitations-honest) · [Project layout](#project-layout)

---

## What it does and why it exists

Companies that train or evaluate AI models on code need training data that is **licensed, clean, safe and traceable**. Bad data hurts in specific ways:

| Risk | What Streamline does about it |
|---|---|
| You are not allowed to train on an example | **license gate** blocks missing/unknown licenses and examples without training permission |
| Duplicates and near-duplicates bias the model | **exact** (hash) and **near** (text similarity) de-duplication |
| Emails, phone numbers and API keys leak into the model | **regex redaction** replaces them with placeholders and logs the change |
| Some solutions simply do not work | every solution is **run against its own tests** in the sandbox; failures go to a human |
| Training on the exam paper inflates your benchmark | **contamination check** compares training data with the held-out evaluation tasks |
| "Where did this example come from? What was done to it?" | every record carries **provenance** and a **hash-chained history** |
| "Can we reproduce dataset v1?" | output is **deterministic**: same inputs give byte-identical files and manifest |
| "Is the model any good?" | the **benchmark** runs models on held-out tasks and reports Pass@1 / Pass@k |

**What it is not:** it is not a training framework, it does not fix or generate data (apart from the demo generator), and it has only been run on synthetic data of a few hundred records.

## Key concepts

| Term | Plain meaning |
|---|---|
| **Record** | one example: `instruction`, `solution`, `function_name`, `tests`, plus provenance fields |
| **Provenance** | where a record came from and what is known about it: `source`, `owner`, `license_id`, `permitted_usage` |
| **Lineage / `transformation_history`** | the ordered list of everything done to a record (ingest, redaction, human correction, review) |
| **`content_hash`** | a sha256 fingerprint of the instruction and solution. If the content changes, the hash changes |
| **Hash chain** | each history step stores the hash `before` and `after`, so the sequence shows exactly what changed the content |
| **License gate** | a record is allowed only with a known license **and** `training` in `permitted_usage` |
| **Exact duplicate** | identical `content_hash` |
| **Near duplicate** | very similar text: lowercase word-sets with Jaccard similarity of at least 0.9 (`common words / all words`) |
| **PII** | personal or secret data: emails, phone numbers, API keys, tokens |
| **Contamination** | training records that overlap the held-out evaluation tasks |
| **Held-out set / eval set** | tasks kept away from training, used only to measure models |
| **Flagged** | a record whose code failed; it waits for a human instead of being deleted |
| **Human-in-the-loop** | a reviewer approves, rejects or corrects flagged records; every decision is tied to a `reviewer_id` |
| **Manifest** | a JSON file next to each dataset version with counts, hashes, filters applied and input hashes |
| **Pass@1 / Pass@k** | chance that a model's first answer is right / that at least one of k answers is right |
| **Mock model** | a fake, deterministic "model" used to test the benchmark code without a network |

## Architecture and workflows

These diagrams use Mermaid, which GitHub renders automatically. They show the system, what happens to every record, the human review loop, how lineage is chained, and the benchmark.

### System architecture

Streamline is a command-line program. It reads and writes files and calls Scorethecode over HTTP whenever code has to be run.

```mermaid
flowchart LR
    subgraph In["Inputs"]
        RAW["raw.jsonl<br/>records to clean"]
        EV["eval.jsonl<br/>held-out tasks"]
        CSVIN["reviewed.csv<br/>human decisions"]
    end
    subgraph SL["Streamline (CLI)"]
        PIPE["pipeline.py<br/>run / review-import / benchmark"]
        STAGES["stages: provenance, license gate,<br/>validate, privacy, contamination"]
        BENCH["benchmark.py<br/>models, labels, Pass@k"]
        VER["versioning.py<br/>datasets + manifest"]
    end
    SC["Scorethecode<br/>sandboxed code runner<br/>(separate repo)"]
    LLM["Models via LiteLLM<br/>Ollama / Groq / mock"]
    subgraph Out["Outputs in out/"]
        DS["datasets/v1, v2<br/>data.jsonl + manifest.json"]
        REP["report.md"]
        RQ["review_queue.csv"]
        BR["benchmark/*.csv"]
    end
    RAW --> PIPE
    EV --> PIPE
    CSVIN --> PIPE
    PIPE --> STAGES
    PIPE --> BENCH
    STAGES -- "validate each solution" --> SC
    BENCH -- "grade each answer" --> SC
    BENCH -- "ask for code" --> LLM
    STAGES --> VER
    VER --> DS
    PIPE --> REP
    PIPE --> RQ
    BENCH --> BR
```

### Pipeline workflow: what happens to every record

Each stage only sees records that survived the previous one. Nothing is silently deleted: every record ends with a status and a reason.

```mermaid
flowchart TD
    A["raw.jsonl<br/>288 records"] --> B["Ingest + provenance<br/>record_id, content_hash, history"]
    B --> C{"License gate<br/>known license AND<br/>training permitted?"}
    C -- no --> X1["blocked: license"]
    C -- yes --> D{"Schema valid?<br/>Pydantic"}
    D -- no --> X2["rejected: schema"]
    D -- yes --> E{"Exact duplicate?<br/>same sha256"}
    E -- yes --> X3["rejected: exact_duplicate"]
    E -- no --> F{"Near duplicate?<br/>Jaccard >= 0.9"}
    F -- yes --> X4["rejected: near_duplicate"]
    F -- no --> G["PII / secrets redaction<br/>hash recomputed, step logged"]
    G --> H{"Solution passes its<br/>own tests?<br/>Scorethecode"}
    H -- no --> X5["flagged: code_failed<br/>waits for a human"]
    H -- yes --> I{"Overlaps the<br/>eval set?"}
    X5 --> I
    I -- yes --> X6["blocked: contamination"]
    I -- no --> J["approved (passing records)"]
    J --> K["datasets/v1<br/>data.jsonl + manifest.json"]
    X5 --> Q["review_queue.csv"]
```

### Human review loop

Flagged records go to a person. Every decision needs a reviewer_id, and a correction must pass the sandbox before it is approved.

```mermaid
flowchart TD
    Q["review_queue.csv<br/>flagged records"] --> H["Human fills<br/>decision + reviewer_id"]
    H --> I["review-import"]
    I --> R{"reviewer_id and<br/>valid decision?"}
    R -- no --> SK["skipped and counted<br/>never guessed"]
    R -- yes --> D{"decision"}
    D -- reject --> RJ["rejected"]
    D -- approve --> AP["approved as it is"]
    D -- correct --> C["apply corrected_solution<br/>re-scan for secrets"]
    C --> S{"Passes all tests<br/>in Scorethecode?"}
    S -- yes --> OK["approved"]
    S -- no --> FL["stays flagged"]
    AP --> V2["datasets/v2<br/>(v1 is untouched)"]
    OK --> V2
```

### Lineage: how a record's history is chained

Every change recomputes the content hash and appends a step with the hash before and after. A gap in the chain means content changed without being recorded.

```mermaid
flowchart LR
    A["ingest<br/>after: c633d400..."] --> B["human_correction<br/>before: c633d400...<br/>after: 44760817...<br/>reviewer_01"]
    B --> C["human_review<br/>decision: correct<br/>reviewer_01"]
    C --> D["approved in v2<br/>content_hash 44760817..."]
```

### Benchmark workflow

One attempt: a model writes code for a held-out task, the sandbox grades it, the result gets one of four labels. Pass@k is computed from many attempts.

```mermaid
sequenceDiagram
    autonumber
    participant CLI as benchmark command
    participant M as Model (mock / Ollama / Groq)
    participant SC as Scorethecode
    participant T as Results
    loop each model x task x attempt
        CLI->>M: prompt = task instruction only
        M-->>CLI: reply with a code block
        CLI->>CLI: extract the code
        CLI->>SC: run code against the task's tests
        SC-->>CLI: status, reward, per-test results
        CLI->>CLI: label: pass / syntax / runtime / wrong_answer
    end
    CLI->>T: results.csv (every attempt, with the code)
    CLI->>T: summary.csv + report.md (Pass@1, Pass@k, errors, tokens, latency)
```

## Prerequisites

| Requirement | Notes |
|---|---|
| **Python** | developed and tested with Python 3.14; should work on 3.11+ but only 3.14 has been tested |
| **Docker** | installed **and running** (used by Scorethecode). Tested with Docker 29.8 on Linux |
| **Scorethecode** | the companion repo, running at `http://localhost:8000` |
| **git** | to clone |
| **Ollama** | optional, only to benchmark a local model (<https://ollama.com>) |
| **A Groq API key** | optional, only to benchmark a hosted model (<https://console.groq.com>) |

```bash
python3 --version
docker info          # must print server information, not an error
```

## Installation

**Step 1: start Scorethecode** (separate repo, keep this terminal open):
```bash
git clone https://github.com/haaaarssssh/Scorethecode.git
cd Scorethecode
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
docker build -f sandbox/Dockerfile -t scorethecode-sandbox .
.venv/bin/uvicorn app.main:app --port 8000
```
Check it from another terminal: `curl http://localhost:8000/health` should print `{"api":"ok","docker":"ok"}`.
(If `docker info` fails on your machine but another Docker context works, `export DOCKER_CONTEXT=default` first.)

**Step 2: install Streamline** (second terminal):
```bash
git clone https://github.com/haaaarssssh/Streamline.git
cd Streamline
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt     # includes pandas and litellm; the first install takes a few minutes
```

Use the repository root as your working directory for every command below. Always call Python through `.venv/bin/python`, so the installed packages are found.

If Scorethecode runs somewhere else, set `export SCORETHECODE_URL=http://host:port` or pass `--judge-url` to a command. Every command exits with a clear message if Scorethecode's `/health` is not OK.

## Quick tour: run the whole demo

```bash
./demo.sh
```
This takes about 4 to 5 minutes and does everything in order: generate a synthetic dataset, run the pipeline (v1), let a script play the human reviewer, import the decisions (v2),
and run the benchmark with two mock models. It deletes and recreates the `out/` folder each time. Most of the time goes into the code-validation stage: records are graded one by one at about 0.65 s each.

Afterwards open `out/report.md` for the counts at every stage and the benchmark table.

## Step-by-step tutorial

Run these from the repository root. The numbers shown are from a real run.

**1. Generate sample data.**
```bash
.venv/bin/python -m streamline.make_dataset
```
Creates `data/raw.jsonl` (288 records), `data/eval.jsonl` (40 held-out tasks with tests), `data/ground_truth.json` and `data/planted.json`. The generator **plants a known number of problems** so you can
check the pipeline against the truth:

The generator planted these problems: `{"missing_license":12,"invalid_license":10,"usage_not_permitted":10,"schema_invalid":5,"records_with_pii":15,"failing_code":12,"exact_duplicates":8,"near_duplicates":10,"contaminated":15,"total_raw_rows":288,"eval_tasks":40}`

**2. Run the pipeline.**
```bash
.venv/bin/python -m streamline.pipeline run --raw data/raw.jsonl --eval data/eval.jsonl --out out --version v1
```
Takes about 2.5 minutes. It prints the stage report and ends with `12 records exported to out/review/review_queue.csv`. v1 contains 206 approved records.

**3. Look at what needs a human.**
```bash
head -3 out/review/review_queue.csv
```
Twelve records have code that fails its own tests. See [The human review loop](#the-human-review-loop).

**4. Let the demo reviewer decide, then import the decisions.**
```bash
.venv/bin/python -m streamline.simulate_reviewer out/review/review_queue.csv data/ground_truth.json out/review/reviewed.csv
.venv/bin/python -m streamline.pipeline review-import --out out --csv out/review/reviewed.csv --version v2
```
`simulate_reviewer` is a demo-only stand-in for a person. Result: 8 corrected and re-verified in the sandbox, 2 approved as they were, 2 rejected, so **v2 has 216 records**.

**5. Run the benchmark** (mock models, fast, no network):
```bash
.venv/bin/python -m streamline.pipeline benchmark --eval data/eval.jsonl --out out \
    --models mock:strong,mock:weak --tasks 30,31,32,33,34,35,36,37,38,39 --attempts 3 --k 3
```

**6. Read the results** in `out/report.md`, `out/datasets/v1/`, `out/datasets/v2/` and `out/benchmark/`. The next section explains each.

## Understanding the outputs

### Folder overview
| Path | Content |
|---|---|
| `out/report.md` | counts at every stage, a summary, and the benchmark table |
| `out/datasets/v1/`, `out/datasets/v2/` | `data.jsonl` (the approved records) and `manifest.json` |
| `out/review/review_queue.csv` | records waiting for a human; `reviewed.csv` is the filled-in copy |
| `out/benchmark/results.csv` | one row per model attempt (including the model's code) |
| `out/benchmark/summary.csv` | one row per model: Pass@1, Pass@k, error counts, tokens, latency |
| `out/work/` | complete records with history, used by `review-import` to continue where `run` stopped |

### Reading the stage report
Each row shows how many records were still approvable **before** (In) and **after** (Out) a stage.
Records are never silently deleted: each gets a status and a reason, so every number in the report can be recomputed from the data.

| Status | Meaning |
|---|---|
| `pending` | still going through the stages |
| `blocked` | stopped by license or contamination |
| `rejected` | schema error, duplicate, or rejected by a reviewer |
| `flagged` | code failed; waiting for a human |
| `approved` | passed every check (or was approved or corrected by a reviewer) |

### Anatomy of one record
A real record from v2 (hashes shortened, tests shortened to one). This one had a bug (`min` instead of `max`), was flagged, corrected by `reviewer_01`, and re-verified:

```json
{
 "record_id": "rec_00019_c633d400",
 "instruction": "Write clamp_16(x) that limits x to the range 0..16.",
 "solution": "def clamp_16(x):\n    return max(0, min(x, 16))\n",
 "function_name": "clamp_16",
 "tests": [{"input": [-5], "expected": 0}],
 "source": "github-permissive",
 "owner": "team-a",
 "license_id": "CC-BY-4.0",
 "permitted_usage": ["training", "evaluation"],
 "content_hash": "44760817d332...",
 "approval_status": "approved",
 "reviewer_id": "reviewer_01",
 "dataset_version": "v2",
 "quality_metrics": {"code_status": "completed", "code_reward": 1.0, "tests_passed": "4/4",
                     "nearest_similarity": 0.688, "pii_findings": 0},
 "transformation_history": [
  {"step": "ingest", "after": "c633d400deaa..."},
  {"step": "human_correction", "before": "c633d400deaa...", "after": "44760817d332...", "reviewer_id": "reviewer_01"},
  {"step": "human_review", "decision": "correct", "reviewer_id": "reviewer_01"}
 ]
}
```
- `record_id` = row number + first 8 characters of the original hash (the row number keeps ids unique even for exact duplicates).
- `quality_metrics` holds what the checks measured: code result, how similar the nearest kept record was, and how many PII findings were redacted.
- `transformation_history` is the **lineage**: the content hash changed from `c633d400…` to `44760817…` exactly at the human correction, so you can see who changed what.

A record whose text contained a secret shows a `redact_pii` step, for example `{"aws_key": 1}` in its findings, and a new hash.

### The manifest
`out/datasets/<version>/manifest.json` contains: `dataset_version`, `record_count`, `data_sha256` (hash of the whole data file), `content_hashes_sha256` (digest of every record's hash),
`filters_applied` (each stage with the number removed or flagged), and `inputs` (hashes of the raw and eval files). Nothing in it depends on time or machine, so **the same inputs always produce the same manifest**,
and changing any input changes the hashes.

### Benchmark files
`results.csv` columns: `model, task, attempt, label, reward, code, prompt_tokens, completion_tokens, latency_s`.
`label` is `pass`, `syntax`, `runtime` or `wrong_answer`; `task` is the task number in `data/eval.jsonl`; `code` is what the model wrote (handy for seeing why an attempt failed).

## The human review loop

Flagged records are exported to `out/review/review_queue.csv` with these columns:
`record_id, instruction, solution, flag_reason, decision, corrected_solution, reviewer_id`. A real row before review:

```
record_id:     rec_00019_c633d400
instruction:   Write clamp_16(x) that limits x to the range 0..16.
solution:      def clamp_16(x):\n    return min(0, min(x, 16))
flag_reason:   code_failed: status=completed passed 1/4
decision:      (empty)     corrected_solution: (empty)     reviewer_id: (empty)
```

**To review, fill in three columns per row:**

| `decision` | What to also fill | What happens at import |
|---|---|---|
| `approve` | `reviewer_id` | record is approved as it is (for example "the test is wrong, the code is fine") |
| `reject` | `reviewer_id` | record is rejected and stays out of the dataset |
| `correct` | `reviewer_id` and `corrected_solution` (the full fixed function) | the fix is applied, re-scanned for secrets, **re-run in the sandbox**, and approved only if it now passes all tests |

Save the file (any name) and run:
```bash
.venv/bin/python -m streamline.pipeline review-import --out out --csv out/review/reviewed.csv --version v2
```
The importer prints the report with a "human review" row, for example `approved=2, corrected_and_approved=8, rejected=2`. Rows are **skipped, and counted, never guessed** if:

| Counter | Reason |
|---|---|
| `skipped_missing_reviewer` | `reviewer_id` is empty (no accountability, no decision) |
| `skipped_no_decision` | `decision` is empty or not one of approve/reject/correct (case does not matter) |
| `skipped_no_correction` | `decision` is `correct` but `corrected_solution` is empty |
| `skipped_not_flagged` | the id is unknown or the record is not waiting for review |
| `correction_failed` | the fix still fails its tests; the record stays flagged |

v2 is written as a **new version**; v1 is never modified.

## Using your own data

1. **Prepare `raw.jsonl`**: one JSON object per line.

| Field | Meaning |
|---|---|
| `instruction`, `solution` | the task text and the Python solution (required, non-empty) |
| `function_name` | the function to call, letters/digits/underscore (required) |
| `tests` | list of `{"input": [arguments...], "expected": value}` (required, at least one) |
| `source`, `owner` | where it came from and who owns it (required) |
| `license_id` | e.g. `"MIT"`. May be missing; the license gate then blocks the record |
| `permitted_usage` | list such as `["training", "evaluation"]`. Must contain `"training"` |

Allowed licenses: `MIT`, `Apache-2.0`, `BSD-3-Clause`, `CC0-1.0`, `CC-BY-4.0`. Edit `ALLOWED_LICENSES` in `streamline/license_gate.py` to change the list.
Lines that are not valid JSON objects are counted as "unparseable" and skipped; they do not stop the run.

2. **Prepare `eval.jsonl`** (your held-out tasks): each row needs `instruction`, `function_name` and `tests` (used by the benchmark) and `solution` (the reference answer, used only for the contamination check; models never see it).

3. **Run:**
```bash
.venv/bin/python -m streamline.pipeline run --raw my_raw.jsonl --eval my_eval.jsonl --out my_out --version v1
```
Output goes to `my_out/`. Running into an existing `--out` folder overwrites the files that stage produces, so use a new folder (or delete the old one) for a clean run.

Tests must be solvable in a few seconds (each submission gets a 5-second budget) and use JSON-friendly inputs and outputs. See the Scorethecode README for exactly how tests are compared.

## The benchmark

**What it measures.** How often a model writes a correct function for tasks it has not seen. Each model gets only the task text and the instruction to reply with one Python code block. The reply is graded in Scorethecode against the task's tests.

**Labels per attempt:** `pass`, `syntax` (does not compile), `runtime` (crashed, timed out, missing function), `wrong_answer` (ran but gave wrong results).

**Pass@1 and Pass@k, with an example.** Suppose a model makes n = 5 attempts at a task and c = 2 are correct.
- Pass@1 = c / n = **0.4** (one random attempt is right 40% of the time).
- Pass@3 = 1 - C(n-c, k) / C(n, k) = 1 - C(3,3)/C(5,3) = 1 - 1/10 = **0.9** (a set of 3 attempts contains a correct one 90% of the time).
The table averages these over tasks. It is the standard unbiased estimator; it needs `k <= attempts`.

**Models you can use**
- `mock:strong`, `mock:weak`: deterministic fakes (about 80% and 40% correct) that let you test the harness offline. **Their numbers say nothing about any real model.**
- Any [LiteLLM](https://docs.litellm.ai) model name.

**Local model with Ollama** (no key, runs on your machine, slower on CPU):
```bash
ollama pull qwen2.5-coder:7b      # once
ollama serve                      # keep running
.venv/bin/python -m streamline.pipeline benchmark --eval data/eval.jsonl --out out \
    --models ollama_chat/qwen2.5-coder:7b --tasks 30,31,32,33,34 --attempts 3 --k 3
```

**Hosted model with Groq** (needs an API key):
```bash
cp .env.example .env              # then edit .env and put your key after GROQ_API_KEY=
.venv/bin/python -m streamline.pipeline benchmark --eval data/eval.jsonl --out out \
    --models groq/openai/gpt-oss-120b --tasks 30,31,32,33,34,35,36,37,38,39 --attempts 3 --k 3
```
In this setup the key in `.env` is picked up automatically when you run with the repo's `.venv` (importing LiteLLM sets `GROQ_API_KEY` from it; observed, not configured by this project),
and `demo.sh` also loads it. If your key lives elsewhere, simply `export GROQ_API_KEY=...` in your shell. `.env` is git-ignored; never commit a real key. If the provider answers "rate limit" (HTTP 429), the client waits 10 seconds and retries up to 8 times before giving up. A low-limit account (10 requests/minute was seen) therefore slows a run
down, and the latency column then includes those waits.

**Using the demo script with a real model:** `LLM_MODEL=ollama_chat/qwen2.5-coder:7b ./demo.sh` or `LLM_MODEL=groq/openai/gpt-oss-120b ./demo.sh` adds that model to the benchmark table next to the two mocks.

Each run of `benchmark` writes `out/benchmark/results.csv` and `summary.csv` and **replaces** the "Benchmark" section of `out/report.md`; it holds only the models of the latest run.

## CLI reference

All commands: `.venv/bin/python -m streamline.pipeline <command> [options]`. Also available: `python -m streamline.make_dataset` and `python -m streamline.simulate_reviewer <queue.csv> <ground_truth.json> <out.csv>` (demo only).

| Command | Options |
|---|---|
| `run` | `--raw FILE` (required), `--eval FILE` (required), `--out DIR` (default `out`), `--version NAME` (default `v1`), `--judge-url URL` |
| `review-import` | `--csv FILE` (required), `--out DIR` (default `out`, must contain the earlier `run`), `--version NAME` (default `v2`), `--judge-url URL` |
| `benchmark` | `--eval FILE` (required), `--models a,b,c` (default `mock:strong,mock:weak`), `--attempts N` (default 5), `--k K` (default 3), `--tasks 30,31,...` (default all 40), `--out DIR`, `--judge-url URL` |

## Configuration

| Setting | Where |
|---|---|
| Scorethecode address | env `SCORETHECODE_URL` (default `http://localhost:8000`) or `--judge-url` |
| Provider keys, e.g. `GROQ_API_KEY` | environment variables, or `.env` (loaded by `demo.sh`, and picked up by LiteLLM when run from this repo's venv) |
| Allowed licenses | `ALLOWED_LICENSES` in `streamline/license_gate.py` |
| Near-duplicate threshold (0.9) | `near_duplicates(..., threshold=0.9)` in `streamline/validate.py` |
| Contamination threshold (0.85) | `find(..., threshold=0.85)` in `streamline/contamination.py` |
| PII patterns | `PATTERNS` in `streamline/privacy.py` (emails, phones, `sk-` keys, AWS keys, GitHub tokens, bearer tokens, `api_key = "..."` style assignments) |
| Rate-limit retry (8 tries, 10 s) | `LiteLLMModel.MAX_TRIES` and `WAIT_SECONDS` in `streamline/benchmark.py` |

## How it works inside

```
raw.jsonl -> ingest + provenance -> license gate -> schema -> exact dedupe -> near dedupe -> PII redaction
          -> code validation (Scorethecode sandbox) -> contamination vs eval set -> approve
          -> datasets/v1/{data.jsonl, manifest.json} + review/review_queue.csv + report.md
review_queue.csv --(human fills decision, reviewer_id)--> review-import --> datasets/v2/ (+ updated report.md)
eval.jsonl (40 tasks) --> benchmark: model -> code -> Scorethecode -> label -> Pass@k table (CSV + report.md)
```

Each stage only sees records that survived the previous one, which is why stage order affects counts (a duplicate of a license-blocked record is counted under license, not dedupe).

| Stage | File | Notes |
|---|---|---|
| Provenance | `streamline/provenance.py` | attaches the fields; recomputes the hash and appends to the history on every transformation |
| License gate | `streamline/license_gate.py` | allow-list plus `training` in `permitted_usage` |
| Schema | `streamline/validate.py`, `models.py` | Pydantic check |
| Dedupe | `streamline/validate.py`, `textsim.py` | first occurrence wins; near-dup is pairwise Jaccard, O(n^2), fine for hundreds of records |
| Privacy | `streamline/privacy.py` | regex replace with placeholders like `[REDACTED_EMAIL]`; logs findings in the history |
| Code validation | `streamline/code_check.py`, `judge.py` | one HTTP call to Scorethecode per record; failures flagged, not dropped |
| Contamination | `streamline/contamination.py` | exact (normalised instruction hash) or Jaccard >= 0.85 on instruction + solution; runs **before** v1 is written |
| Review | `streamline/review.py` | CSV export and import (see above) |
| Versioning | `streamline/versioning.py` | sorted, no timestamps, so output is reproducible |
| Benchmark | `streamline/benchmark.py` | prompt, code extraction, models, grading labels, Pass@k, summary table |
| Orchestration | `streamline/pipeline.py`, `report.py` | CLI and `report.md` |
| Demo data | `streamline/make_dataset.py`, `simulate_reviewer.py` | planted problems; fake reviewer |

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `Scorethecode not healthy at http://localhost:8000` | the service is not running or Docker is down. Start it (Installation, step 1) and check `curl localhost:8000/health` |
| `ModuleNotFoundError: No module named 'pandas'` or `'streamline'` | you used the system Python. Use `.venv/bin/python` and run from the repository root |
| Pipeline takes minutes | normal: records are graded one at a time (about 0.65 s each) |
| `skipped_missing_reviewer` / `skipped_no_decision` after import | fill `reviewer_id` and `decision` for every row you want applied |
| `FileNotFoundError ... out/work/records.jsonl` on `review-import` | run `run` first, with the same `--out` |
| `AuthenticationError: GroqException - Invalid API Key` | the key is missing or wrong. Check `.env` (or `export GROQ_API_KEY=...`) |
| `RateLimitError` after many retries | your provider limit is too low for the run; use fewer tasks or attempts, or another model |
| `APIConnectionError: Ollama_chatException - [Errno 111] Connection refused` | Ollama is not running: start it with `ollama serve` (and `ollama pull <model>` once) |
| Results differ between two benchmark runs | expected for real models (sampling at temperature 0.7). Mock models are deterministic |
| Tests fail to start the integration test | it needs a Scorethecode checkout at `../scorethecode` (or `SCORETHECODE_DIR=/path`) with its venv and image built |
| Old results in `out/` confuse you | delete `out/` (`demo.sh` does it automatically) |

## FAQ

**Does it change my original data?** No. It reads `raw.jsonl` and writes new files under `--out`.

**Why are failing records flagged instead of deleted?** Many are one small bug away from being useful, and a human can fix them. Corrections are re-verified in the sandbox before approval.

**Why does contamination run before v1 is written?** Otherwise v1 would contain records that overlap the evaluation set. The spec order puts it later; I moved it on purpose.

**Is the output really reproducible?** The dataset files and manifest, yes (a test runs the pipeline twice and compares). Benchmark results with real models are not, because of sampling.

**Can I plug in a different model?** Yes: any LiteLLM model name (`--models provider/model`) with the provider's key in the environment.

**Why is the demo benchmark only 10 tasks?** To keep it quick. The 10 hard tasks (30 to 39) are the ones that can separate models; the other 30 are easy. Use `--tasks` to choose, or omit it for all 40.

**Can it handle millions of records?** No. Near-duplicate detection is O(n^2), grading is sequential, everything is in memory. Production use would need MinHash/LSH, parallel grading and a database.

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
.venv/bin/python -m pytest -q tests      # 47 tests, about 26 s; needs Scorethecode checked out next to this repo with its image built
```
Most tests use an in-process fake judge for speed; one integration test starts a real Scorethecode (set `SCORETHECODE_DIR` if it is not at `../scorethecode`) and checks it agrees with the fake on a 30-row slice.
Covered: license block, dedupe, PII redaction, contamination, manifest reproducibility, the review loop, Pass@k values, code extraction, error classification, rate-limit retry, and that detected counts equal the planted ones.

## Design choices
- **Records keep their row all the way through.** Each has `approval_status` and a `rejection` stage and reason, so every report number comes from the data itself.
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
streamline/provenance.py       attach provenance; recompute hash + log lineage on every transformation
streamline/license_gate.py     license allow-list + training permission
streamline/validate.py         schema check, exact dedupe, near dedupe
streamline/privacy.py          regex PII / secrets detection and redaction
streamline/code_check.py       run each solution's tests through Scorethecode
streamline/review.py           CSV export of flagged records; decision importer
streamline/contamination.py    overlap with the held-out eval set
streamline/versioning.py       deterministic datasets/<version>/ writer + manifest
streamline/benchmark.py        prompt, code extraction, mock + LiteLLM models, labels, Pass@k, summary
streamline/pipeline.py         orchestration and CLI (run, review-import, benchmark)
streamline/report.py           report.md rendering
streamline/textsim.py, models.py, judge.py   Jaccard helpers, Pydantic schema, Scorethecode HTTP client
streamline/make_dataset.py     synthetic dataset with a KNOWN number of planted problems
streamline/simulate_reviewer.py  demo-only stand-in for a human reviewer
data/                          generated sample data
out/                           sample output of a real run
tests/                         47 tests
EXPLAIN.md                     interview-style questions and answers
demo.sh, .env.example          one-command demo; template for provider keys
```

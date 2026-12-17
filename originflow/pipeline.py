"""Pipeline orchestrator + CLI. `run` executes all stages and writes v1; `review-import` applies human
decisions from a CSV and writes v2. State between the two commands lives in <out>/work/.
Usage: python -m originflow.pipeline run --raw data/raw.jsonl --eval data/eval.jsonl --out out --version v1
"""
import argparse
import json
import sys
from pathlib import Path

from . import code_check, contamination, license_gate, privacy, provenance, review, validate, versioning
from .judge import CodeJudgeClient
from .provenance import set_status


def _read_jsonl(path):
    return [line for line in Path(path).read_text().splitlines() if line.strip()]


def _pending(records):
    return [r for r in records if r["approval_status"] == "pending"]


def run(raw_path, eval_path, out_dir, version, judge):
    out = Path(out_dir)
    rows, summary = [], {}

    def stage(name, before, note=""):
        rows.append({"stage": name, "in": before, "out": len(_pending(records)), "note": note})

    # 1-2. ingest + provenance
    records, parse_errors = [], 0
    for idx, line in enumerate(_read_jsonl(raw_path)):
        try:
            raw = json.loads(line)
            assert isinstance(raw, dict)
        except (ValueError, AssertionError):
            parse_errors += 1
            continue
        records.append(provenance.attach(raw, idx, version))
    summary["ingested rows"] = len(records) + parse_errors
    rows.append({"stage": "ingest + provenance", "in": len(records) + parse_errors, "out": len(records), "note": f"{parse_errors} unparseable lines"})

    # 3. licence gate
    before = len(_pending(records))
    for r in _pending(records):
        reason = license_gate.check(r)
        if reason:
            set_status(r, "blocked", "license", reason)
    stage("license gate", before, "missing/invalid licence or no training permission")
    summary["blocked by license"] = before - len(_pending(records))

    # 4. validation: schema, exact duplicates, near duplicates (each only sees records that survived the previous check)
    before = len(_pending(records))
    for r in _pending(records):
        err = validate.schema_error(r)
        if err:
            set_status(r, "rejected", "schema", err)
    stage("schema validation", before)
    summary["schema invalid"] = before - len(_pending(records))
    before = len(_pending(records))
    for dup, kept in validate.exact_duplicates(_pending(records)):
        set_status(dup, "rejected", "exact_duplicate", f"same content_hash as {kept}")
    stage("exact dedupe", before, "sha256 of instruction+solution")
    summary["exact duplicates"] = before - len(_pending(records))
    before = len(_pending(records))
    for dup, kept, sim in validate.near_duplicates(_pending(records)):
        set_status(dup, "rejected", "near_duplicate", f"similarity {sim:.2f} to {kept}")
    stage("near dedupe", before, "Jaccard >= 0.9 on normalised tokens")
    summary["near duplicates"] = before - len(_pending(records))

    # 5. privacy (redaction keeps the record, so in == out)
    before = len(_pending(records))
    findings = [privacy.process(r) for r in _pending(records)]
    stage("PII / secrets redaction", before, f"{sum(1 for n in findings if n)} records redacted, {sum(findings)} findings")
    summary["records with PII"] = sum(1 for n in findings if n)

    # 6. code validation in the sandbox: failures are flagged for review, not dropped
    before = len(_pending(records))
    failed = code_check.run(_pending(records), judge)
    for r, reason in failed:
        set_status(r, "flagged", "code_failed", reason)
    stage("code validation (CodeJudge)", before, f"{len(failed)} flagged for human review")
    summary["failed code (flagged)"] = len(failed)

    # 9. contamination: done BEFORE writing the dataset, otherwise v1 would ship contaminated records
    before = len(_pending(records))
    candidates = [r for r in records if r["approval_status"] in ("pending", "flagged")]
    eval_rows = [json.loads(line) for line in _read_jsonl(eval_path)]
    hits = contamination.find(candidates, eval_rows)
    for r in candidates:
        if r["record_id"] in hits:
            set_status(r, "blocked", "contamination", hits[r["record_id"]])
    stage("contamination check", before, f"{len(hits)} records overlap the eval set (approvable and flagged both checked)")
    summary["blocked by contamination"] = len(hits)

    # approve what survived all automated checks
    for r in _pending(records):
        set_status(r, "approved")
        r["transformation_history"].append({"step": "auto_approve"})
    approved = [r for r in records if r["approval_status"] == "approved"]
    summary[f"approved ({version})"] = len(approved)

    # 8. versioning + review queue + state
    inputs = {"raw_sha256": versioning.sha256_file(raw_path), "eval_sha256": versioning.sha256_file(eval_path)}
    _write_outputs(out, version, records, approved, rows, summary, inputs)
    n_flagged = review.export_queue(records, _mkdir(out / "review") / "review_queue.csv")
    print(f"{n_flagged} records exported to {out / 'review' / 'review_queue.csv'}")
    return summary


def review_import(out_dir, csv_path, version, judge):
    out = Path(out_dir)
    records = [json.loads(line) for line in _read_jsonl(out / "work" / "records.jsonl")]
    state = json.loads((out / "work" / "state.json").read_text())
    outcome = review.import_decisions(records, csv_path, judge)
    approved = [r for r in records if r["approval_status"] == "approved"]
    for r in approved:
        r["dataset_version"] = version
    rows, summary = state["rows"], state["summary"]
    rows.append({"stage": "human review", "in": state["rows"][-1]["out"], "out": len(approved),
                 "note": ", ".join(f"{k}={v}" for k, v in sorted(outcome.items())) or "no decisions"})
    summary["reviewer decisions"] = dict(outcome)
    summary[f"approved ({version})"] = len(approved)
    _write_outputs(out, version, records, approved, rows, summary, state["inputs"], review_csv=csv_path)
    return outcome


def _write_outputs(out, version, records, approved, rows, summary, inputs, review_csv=None):
    from . import report
    filters = [{"stage": r["stage"], "removed_or_flagged": r["in"] - r["out"], "note": r["note"]} for r in rows]
    versioning.write_version(approved, out, version, filters, inputs)
    work = _mkdir(out / "work")
    (work / "records.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in records))
    (work / "state.json").write_text(json.dumps({"rows": rows, "summary": summary, "inputs": inputs}, indent=1))
    text = report.render(rows, summary)
    (out / "report.md").write_text(text)
    print(text)


def _mkdir(p):
    p.mkdir(parents=True, exist_ok=True)
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--raw", required=True); r.add_argument("--eval", required=True)
    r.add_argument("--out", default="out"); r.add_argument("--version", default="v1")
    i = sub.add_parser("review-import")
    i.add_argument("--out", default="out"); i.add_argument("--csv", required=True); i.add_argument("--version", default="v2")
    for p in (r, i):
        p.add_argument("--judge-url", default=None)
    a = ap.parse_args(argv)
    judge = CodeJudgeClient(a.judge_url) if a.judge_url else CodeJudgeClient()
    if not judge.health():
        sys.exit(f"CodeJudge not healthy at {judge.base_url}. Start it first (see README).")
    if a.cmd == "run":
        run(a.raw, a.eval, a.out, a.version, judge)
    else:
        review_import(a.out, a.csv, a.version, judge)


if __name__ == "__main__":
    main()

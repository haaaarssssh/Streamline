"""Pipeline orchestrator + CLI. `run` saare stages chalakar v1 likhta hai; `review-import` CSV ke human
decisions lagakar v2 likhta hai. Dono commands ke beech ka state <out>/work/ mein rehta hai.
Usage: python -m streamline.pipeline run --raw data/raw.jsonl --eval data/eval.jsonl --out out --version v1
"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from . import benchmark, code_check, contamination, license_gate, privacy, provenance, report, review, validate, versioning
from .judge import ScorethecodeClient
from .provenance import set_status


def read_lines(path):
    # File ki non-empty lines
    lines = []
    for line in Path(path).read_text().splitlines():
        if line.strip():
            lines.append(line)
    return lines


def pending_records(records):
    # Jo records abhi tak na blocked hain, na rejected, na flagged
    pending = []
    for record in records:
        if record["approval_status"] == "pending":
            pending.append(record)
    return pending


def add_stage(rows, name, count_before, records, note=""):
    # Report ki ek row: is stage se pehle kitne pending the, ab kitne bache
    rows.append({"stage": name, "in": count_before, "out": len(pending_records(records)), "note": note})


def make_folder(path):
    path.mkdir(parents=True, exist_ok=True)
    return path


def run(raw_path, eval_path, out_dir, version, judge):
    out = Path(out_dir)
    rows = []
    summary = {}

    # Stage 1-2: ingest + provenance. Kharab JSON lines gino, par crash mat karo.
    records = []
    parse_errors = 0
    index = 0
    for line in read_lines(raw_path):
        try:
            raw = json.loads(line)
        except ValueError:
            raw = None
        if not isinstance(raw, dict):
            parse_errors += 1
        else:
            records.append(provenance.attach(raw, index, version))
        index += 1
    summary["ingested rows"] = len(records) + parse_errors
    rows.append({"stage": "ingest + provenance", "in": len(records) + parse_errors, "out": len(records),
                 "note": str(parse_errors) + " unparseable lines"})

    # Stage 3: license gate
    before = len(pending_records(records))
    for record in pending_records(records):
        reason = license_gate.check(record)
        if reason:
            set_status(record, "blocked", "license", reason)
    add_stage(rows, "license gate", before, records, "missing/invalid licence or no training permission")
    summary["blocked by license"] = before - len(pending_records(records))

    # Stage 4a: schema check. Har check sirf unhe dekhta hai jo pichle check se bach gaye.
    before = len(pending_records(records))
    for record in pending_records(records):
        error = validate.schema_error(record)
        if error:
            set_status(record, "rejected", "schema", error)
    add_stage(rows, "schema validation", before, records)
    summary["schema invalid"] = before - len(pending_records(records))

    # Stage 4b: exact duplicates
    before = len(pending_records(records))
    for duplicate, kept_id in validate.exact_duplicates(pending_records(records)):
        set_status(duplicate, "rejected", "exact_duplicate", "same content_hash as " + kept_id)
    add_stage(rows, "exact dedupe", before, records, "sha256 of instruction+solution")
    summary["exact duplicates"] = before - len(pending_records(records))

    # Stage 4c: near duplicates
    before = len(pending_records(records))
    for duplicate, kept_id, similarity in validate.near_duplicates(pending_records(records)):
        set_status(duplicate, "rejected", "near_duplicate", "similarity %.2f to %s" % (similarity, kept_id))
    add_stage(rows, "near dedupe", before, records, "Jaccard >= 0.9 on normalised tokens")
    summary["near duplicates"] = before - len(pending_records(records))

    # Stage 5: privacy. Redaction record ko rakhta hai, isliye in == out.
    before = len(pending_records(records))
    records_redacted = 0
    total_findings = 0
    for record in pending_records(records):
        findings = privacy.process(record)
        if findings > 0:
            records_redacted += 1
        total_findings += findings
    add_stage(rows, "PII / secrets redaction", before, records,
              str(records_redacted) + " records redacted, " + str(total_findings) + " findings")
    summary["records with PII"] = records_redacted

    # Stage 6: sandbox mein code validation. Fail hone wale flag hote hain, drop nahi.
    before = len(pending_records(records))
    failed = code_check.run(pending_records(records), judge)
    for record, reason in failed:
        set_status(record, "flagged", "code_failed", reason)
    add_stage(rows, "code validation (Scorethecode)", before, records, str(len(failed)) + " flagged for human review")
    summary["failed code (flagged)"] = len(failed)

    # Stage 9: contamination, dataset likhne se PEHLE. Warna v1 mein contaminated records chale jaate.
    before = len(pending_records(records))
    candidates = []
    for record in records:
        if record["approval_status"] in ("pending", "flagged"):
            candidates.append(record)
    eval_rows = []
    for line in read_lines(eval_path):
        eval_rows.append(json.loads(line))
    hits = contamination.find(candidates, eval_rows)
    for record in candidates:
        if record["record_id"] in hits:
            set_status(record, "blocked", "contamination", hits[record["record_id"]])
    add_stage(rows, "contamination check", before, records,
              str(len(hits)) + " records overlap the eval set (approvable and flagged both checked)")
    summary["blocked by contamination"] = len(hits)

    # Jo saare automatic checks se bach gaye unhe approve karo
    for record in pending_records(records):
        set_status(record, "approved")
        record["transformation_history"].append({"step": "auto_approve"})
    approved = []
    for record in records:
        if record["approval_status"] == "approved":
            approved.append(record)
    summary["approved (" + version + ")"] = len(approved)

    # Stage 8: versioning, review queue, aur state save karo
    inputs = {"raw_sha256": versioning.sha256_file(raw_path), "eval_sha256": versioning.sha256_file(eval_path)}
    write_outputs(out, version, records, approved, rows, summary, inputs)
    queue_path = make_folder(out / "review") / "review_queue.csv"
    flagged_count = review.export_queue(records, queue_path)
    print(str(flagged_count) + " records exported to " + str(queue_path))
    return summary


def review_import(out_dir, csv_path, version, judge):
    out = Path(out_dir)
    records = []
    for line in read_lines(out / "work" / "records.jsonl"):
        records.append(json.loads(line))
    state = json.loads((out / "work" / "state.json").read_text())

    outcome = review.import_decisions(records, csv_path, judge)

    approved = []
    for record in records:
        if record["approval_status"] == "approved":
            record["dataset_version"] = version
            approved.append(record)

    rows = state["rows"]
    summary = state["summary"]
    outcome_parts = []
    for name in sorted(outcome):
        outcome_parts.append(name + "=" + str(outcome[name]))
    note = ", ".join(outcome_parts)
    if note == "":
        note = "no decisions"
    rows.append({"stage": "human review", "in": rows[-1]["out"], "out": len(approved), "note": note})
    summary["reviewer decisions"] = dict(outcome)
    summary["approved (" + version + ")"] = len(approved)

    write_outputs(out, version, records, approved, rows, summary, state["inputs"])
    return outcome


def write_outputs(out, version, records, approved, rows, summary, inputs):
    # Manifest ke "filters_applied" mein har stage ke counts jaate hain
    filters = []
    for row in rows:
        filters.append({"stage": row["stage"], "removed_or_flagged": row["in"] - row["out"], "note": row["note"]})
    versioning.write_version(approved, out, version, filters, inputs)

    # work/ mein poora state rakho taaki review-import baad mein wahin se aage badh sake
    work = make_folder(out / "work")
    records_text = ""
    for record in records:
        records_text += json.dumps(record, sort_keys=True) + "\n"
    (work / "records.jsonl").write_text(records_text)
    (work / "state.json").write_text(json.dumps({"rows": rows, "summary": summary, "inputs": inputs}, indent=1))

    text = report.render(rows, summary)
    (out / "report.md").write_text(text)
    print(text)


def benchmark_command(eval_path, model_specs, attempts, k, out_dir, task_numbers, judge):
    """Held-out eval tasks par models chalao, CSV likho, aur report.md mein Benchmark section lagao."""
    all_tasks = []
    for line in read_lines(eval_path):
        all_tasks.append(json.loads(line))

    # Har task par uska asli number laga do (eval.jsonl mein position), taaki subset chalane par bhi
    # results.csv mein sahi task number dikhe (warna --tasks 30,31 ka matlab 0,1 ban jaata).
    for position in range(len(all_tasks)):
        all_tasks[position]["number"] = position

    tasks = all_tasks
    if task_numbers:
        tasks = []
        for number in task_numbers:
            tasks.append(all_tasks[number])

    models = []
    for spec in model_specs:
        models.append(benchmark.make_model(spec))

    rows = benchmark.run_benchmark(models, tasks, attempts, judge)
    summary_table = benchmark.summarize(rows, k)

    folder = make_folder(Path(out_dir) / "benchmark")
    pd.DataFrame(rows).to_csv(folder / "results.csv", index=False)
    summary_table.to_csv(folder / "summary.csv", index=False)

    note = ("%d tasks x %d attempts per model. Pass@1 and Pass@%d use the unbiased estimator. "
            "Mock models only test the harness: their numbers reflect their configured rates, not any real model. "
            "Small sample, so treat real-model numbers as a smoke test." % (len(tasks), attempts, k))
    section = report.render_benchmark(summary_table, k, note)

    # report.md mein purana Benchmark section ho to hata do, phir naya jodo (dobara chalane par duplicate na ho)
    report_path = Path(out_dir) / "report.md"
    old_text = ""
    if report_path.exists():
        old_text = report_path.read_text()
    marker = old_text.find("## Benchmark")
    if marker != -1:
        old_text = old_text[:marker]
    report_path.write_text(old_text.rstrip("\n") + "\n\n" + section)

    print(summary_table.to_string(index=False))
    print("wrote", folder / "results.csv", "and summary.csv; updated report.md")
    return summary_table


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="cmd", required=True)

    run_parser = commands.add_parser("run")
    run_parser.add_argument("--raw", required=True)
    run_parser.add_argument("--eval", required=True)
    run_parser.add_argument("--out", default="out")
    run_parser.add_argument("--version", default="v1")
    run_parser.add_argument("--judge-url", default=None)

    import_parser = commands.add_parser("review-import")
    import_parser.add_argument("--out", default="out")
    import_parser.add_argument("--csv", required=True)
    import_parser.add_argument("--version", default="v2")
    import_parser.add_argument("--judge-url", default=None)

    bench_parser = commands.add_parser("benchmark")
    bench_parser.add_argument("--eval", required=True)
    bench_parser.add_argument("--models", default="mock:strong,mock:weak", help="comma separated: mock:strong, mock:weak, or a LiteLLM name")
    bench_parser.add_argument("--attempts", type=int, default=5)
    bench_parser.add_argument("--k", type=int, default=3)
    bench_parser.add_argument("--tasks", default="", help="comma separated task numbers (default: all 40)")
    bench_parser.add_argument("--out", default="out")
    bench_parser.add_argument("--judge-url", default=None)

    args = parser.parse_args(argv)

    if args.judge_url:
        judge = ScorethecodeClient(args.judge_url)
    else:
        judge = ScorethecodeClient()
    if not judge.health():
        sys.exit("Scorethecode not healthy at " + judge.base_url + ". Start it first (see README).")

    if args.cmd == "run":
        run(args.raw, args.eval, args.out, args.version, judge)
    elif args.cmd == "benchmark":
        task_numbers = []
        if args.tasks:
            for text in args.tasks.split(","):
                task_numbers.append(int(text))
        benchmark_command(args.eval, args.models.split(","), args.attempts, args.k, args.out, task_numbers, judge)
    else:
        review_import(args.out, args.csv, args.version, judge)


if __name__ == "__main__":
    main()

"""End-to-end pipeline tests on the generated dataset: counts vs planted ground truth, review loop, manifests."""
import csv
import json
import shutil

from streamline import pipeline, review, simulate_reviewer, versioning


def run_pipeline(dataset, out, judge, version="v1"):
    d, _ = dataset
    return pipeline.run(str(d / "raw.jsonl"), str(d / "eval.jsonl"), str(out), version, judge)


def test_report_counts_match_planted_problems(dataset, fake_judge, tmp_path):
    _, planted = dataset
    s = run_pipeline(dataset, tmp_path, fake_judge)
    assert s["ingested rows"] == planted["total_raw_rows"]
    assert s["blocked by license"] == planted["missing_license"] + planted["invalid_license"] + planted["usage_not_permitted"]
    assert s["schema invalid"] == planted["schema_invalid"]
    assert s["exact duplicates"] == planted["exact_duplicates"]
    assert s["near duplicates"] == planted["near_duplicates"]
    assert s["records with PII"] == planted["records_with_pii"]
    assert s["failed code (flagged)"] == planted["failing_code"]
    assert s["blocked by contamination"] == planted["contaminated"]
    # conservation: every row ends in exactly one place
    total = sum(s[k] for k in ["blocked by license", "schema invalid", "exact duplicates", "near duplicates",
                               "blocked by contamination", "failed code (flagged)", "approved (v1)"])
    assert total == planted["total_raw_rows"]


def test_approved_dataset_is_clean(dataset, fake_judge, tmp_path):
    run_pipeline(dataset, tmp_path, fake_judge)
    rows = [json.loads(l) for l in (tmp_path / "datasets/v1/data.jsonl").read_text().splitlines()]
    assert rows and all(r["approval_status"] == "approved" for r in rows)
    text = json.dumps(rows)
    for leaked in ["alice.smith@example.com", "415-555-0132", "sk-AbCdEf", "AKIAIOSFODNN7EXAMPLE", "eyJhbGci"]:
        assert leaked not in text
    assert all(r["license_id"] and "training" in r["permitted_usage"] for r in rows)
    assert all(r["quality_metrics"]["code_reward"] == 1.0 for r in rows)
    assert len({r["content_hash"] for r in rows}) == len(rows)  # no duplicates survived
    required = {"record_id", "source", "owner", "license_id", "permitted_usage", "content_hash", "transformation_history",
                "reviewer_id", "approval_status", "dataset_version", "quality_metrics"}
    assert required <= set(rows[0])
    assert not any(r["transformation_history"][0]["step"] != "ingest" for r in rows)
    assert sum(any(h["step"] == "redact_pii" for h in r["transformation_history"]) for r in rows) > 0


def test_manifest_is_reproducible(dataset, fake_judge, tmp_path):
    run_pipeline(dataset, tmp_path / "a", fake_judge)
    run_pipeline(dataset, tmp_path / "b", fake_judge)
    for name in ("manifest.json", "data.jsonl"):
        assert (tmp_path / "a/datasets/v1" / name).read_bytes() == (tmp_path / "b/datasets/v1" / name).read_bytes()
    m = json.loads((tmp_path / "a/datasets/v1/manifest.json").read_text())
    assert m["data_sha256"] == versioning.sha256_file(tmp_path / "a/datasets/v1/data.jsonl")
    assert [f["stage"] for f in m["filters_applied"]][:2] == ["ingest + provenance", "license gate"]


def test_manifest_changes_when_input_changes(dataset, fake_judge, tmp_path):
    d, _ = dataset
    run_pipeline(dataset, tmp_path / "a", fake_judge)
    raw2 = tmp_path / "raw2.jsonl"
    lines = (d / "raw.jsonl").read_text().splitlines()
    raw2.write_text("\n".join(lines[1:]) + "\n")  # drop one row
    pipeline.run(str(raw2), str(d / "eval.jsonl"), str(tmp_path / "b"), "v1", fake_judge)
    ma, mb = (json.loads((tmp_path / x / "datasets/v1/manifest.json").read_text()) for x in "ab")
    assert ma["inputs"]["raw_sha256"] != mb["inputs"]["raw_sha256"]


def test_review_loop_records_reviewer_and_creates_v2(dataset, fake_judge, tmp_path):
    d, planted = dataset
    s1 = run_pipeline(dataset, tmp_path, fake_judge)
    queue = tmp_path / "review/review_queue.csv"
    assert len(list(csv.DictReader(open(queue)))) == planted["failing_code"]
    simulate_reviewer.main(str(queue), str(d / "ground_truth.json"), str(tmp_path / "reviewed.csv"), "reviewer_42")
    outcome = pipeline.review_import(str(tmp_path), str(tmp_path / "reviewed.csv"), "v2", fake_judge)
    assert outcome["corrected_and_approved"] == 8 and outcome["rejected"] == 2 and outcome["approved"] == 2
    v1 = [json.loads(l) for l in (tmp_path / "datasets/v1/data.jsonl").read_text().splitlines()]
    v2 = [json.loads(l) for l in (tmp_path / "datasets/v2/data.jsonl").read_text().splitlines()]
    assert len(v2) == len(v1) + 10 and len(v1) == s1["approved (v1)"]
    reviewed = [r for r in v2 if r["reviewer_id"]]
    assert len(reviewed) == 10 and {r["reviewer_id"] for r in reviewed} == {"reviewer_42"}
    corrected = [r for r in reviewed if any(h["step"] == "human_correction" for h in r["transformation_history"])]
    assert len(corrected) == 8 and all(r["quality_metrics"]["code_reward"] == 1.0 for r in corrected)
    assert (tmp_path / "datasets/v1/manifest.json").exists()  # v1 untouched
    assert "human review" in (tmp_path / "report.md").read_text()


def test_review_import_rejects_malformed_rows(dataset, fake_judge, tmp_path):
    run_pipeline(dataset, tmp_path, fake_judge)
    records = [json.loads(l) for l in (tmp_path / "work/records.jsonl").read_text().splitlines()]
    flagged = [r for r in records if r["approval_status"] == "flagged"]
    path = tmp_path / "bad.csv"
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, review.COLUMNS)
        w.writeheader()
        w.writerow({"record_id": flagged[0]["record_id"], "decision": "approve", "reviewer_id": ""})       # no reviewer
        w.writerow({"record_id": flagged[1]["record_id"], "decision": "maybe", "reviewer_id": "r"})        # bad decision
        w.writerow({"record_id": flagged[2]["record_id"], "decision": "correct", "reviewer_id": "r"})      # no correction
        w.writerow({"record_id": flagged[3]["record_id"], "decision": "correct", "reviewer_id": "r",
                    "corrected_solution": "def nope(:"})                                                    # broken fix
        w.writerow({"record_id": "rec_nonexistent", "decision": "approve", "reviewer_id": "r"})
    outcome = review.import_decisions(records, str(path), fake_judge)
    assert dict(outcome) == {"skipped_missing_reviewer": 1, "skipped_no_decision": 1, "skipped_no_correction": 1,
                             "correction_failed": 1, "skipped_not_flagged": 1}
    assert all(r["approval_status"] == "flagged" for r in flagged[:4])  # nothing slipped through


def test_real_scorethecode_integration(dataset, real_judge, tmp_path):
    """Same stages, but code validation runs in the real Docker sandbox, on a small slice."""
    d, _ = dataset
    lines = (d / "raw.jsonl").read_text().splitlines()[:30]
    raw = tmp_path / "raw30.jsonl"
    raw.write_text("\n".join(lines) + "\n")
    s = pipeline.run(str(raw), str(d / "eval.jsonl"), str(tmp_path / "o"), "v1", real_judge)
    fake = pipeline.run(str(raw), str(d / "eval.jsonl"), str(tmp_path / "f"), "v1", __import__("tests.conftest", fromlist=["FakeJudge"]).FakeJudge())
    assert s == fake  # the sandbox and the in-process stand-in agree on every count

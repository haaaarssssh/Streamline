"""Human review loop: export flagged records to CSV; read back approve/reject/correct decisions with reviewer_id.
A correction is re-run through the sandbox before it can be approved.
"""
import csv
from collections import Counter

from . import privacy
from .provenance import set_status, transform

COLUMNS = ["record_id", "instruction", "solution", "flag_reason", "decision", "corrected_solution", "reviewer_id"]


def export_queue(records, path):
    flagged = [r for r in records if r["approval_status"] == "flagged"]
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        for r in flagged:
            w.writerow({"record_id": r["record_id"], "instruction": r["instruction"], "solution": r["solution"],
                        "flag_reason": r["rejection"]["reason"]})
    return len(flagged)


def import_decisions(records, path, judge):
    """Apply decisions in place. Returns a Counter of outcomes (including malformed rows)."""
    by_id = {r["record_id"]: r for r in records}
    outcome = Counter()
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            rec, decision, reviewer = by_id.get(row["record_id"]), (row.get("decision") or "").strip().lower(), (row.get("reviewer_id") or "").strip()
            if rec is None or rec["approval_status"] != "flagged":
                outcome["skipped_not_flagged"] += 1
            elif decision not in {"approve", "reject", "correct"}:
                outcome["skipped_no_decision"] += 1
            elif not reviewer:
                outcome["skipped_missing_reviewer"] += 1  # accountability: no reviewer_id, no decision
            elif decision == "reject":
                set_status(rec, "rejected", "human_review", "reviewer_rejected")
                _record(rec, decision, reviewer)
                outcome["rejected"] += 1
            elif decision == "approve":
                set_status(rec, "approved")
                _record(rec, decision, reviewer)
                outcome["approved"] += 1
            else:  # correct
                fixed = (row.get("corrected_solution") or "").strip("\n")
                if not fixed:
                    outcome["skipped_no_correction"] += 1
                    continue
                transform(rec, "human_correction", solution=fixed + "\n", reviewer_id=reviewer)
                privacy.process(rec)  # a correction must not reintroduce secrets
                r = judge.run(rec["solution"], rec["function_name"], rec["tests"])
                _record(rec, decision, reviewer)
                if r["reward"] == 1.0:
                    set_status(rec, "approved")
                    rec["quality_metrics"].update(code_reward=1.0, tests_passed=f"{r['tests_passed']}/{r['tests_passed'] + r['tests_failed']}")
                    outcome["corrected_and_approved"] += 1
                else:
                    set_status(rec, "flagged", "code_failed", "correction_still_failing")
                    outcome["correction_failed"] += 1
    return outcome


def _record(rec, decision, reviewer):
    rec["reviewer_id"] = reviewer
    rec["transformation_history"].append({"step": "human_review", "decision": decision, "reviewer_id": reviewer})

"""Human review loop: flagged records CSV mein export hote hain; reviewer ke approve/reject/correct
decisions reviewer_id ke saath wapas padhe jaate hain. Correction pehle sandbox mein dobara chalti hai, tabhi approve hoti hai.
"""
import csv
from collections import Counter

from . import privacy
from .provenance import set_status, transform

COLUMNS = ["record_id", "instruction", "solution", "flag_reason", "decision", "corrected_solution", "reviewer_id"]
VALID_DECISIONS = ["approve", "reject", "correct"]


def export_queue(records, path):
    flagged = []
    for record in records:
        if record["approval_status"] == "flagged":
            flagged.append(record)

    with open(path, "w", newline="") as file:
        writer = csv.DictWriter(file, COLUMNS)
        writer.writeheader()
        for record in flagged:
            writer.writerow({"record_id": record["record_id"], "instruction": record["instruction"],
                             "solution": record["solution"], "flag_reason": record["rejection"]["reason"]})
    return len(flagged)


def note_review(record, decision, reviewer_id):
    # Lineage mein likho kisne kya decision liya
    record["reviewer_id"] = reviewer_id
    record["transformation_history"].append({"step": "human_review", "decision": decision, "reviewer_id": reviewer_id})


def apply_correction(record, row, reviewer_id, judge):
    """Correction lagao aur sandbox mein dobara chalao. Return: outcome ka naam."""
    fixed_code = (row.get("corrected_solution") or "").strip("\n")
    if not fixed_code:
        return "skipped_no_correction"

    transform(record, "human_correction", solution=fixed_code + "\n", reviewer_id=reviewer_id)
    privacy.process(record)  # correction mein dobara secret na aa jaaye
    result = judge.run(record["solution"], record["function_name"], record["tests"])
    note_review(record, "correct", reviewer_id)

    if result["reward"] == 1.0:
        set_status(record, "approved")
        total = result["tests_passed"] + result["tests_failed"]
        record["quality_metrics"]["code_reward"] = 1.0
        record["quality_metrics"]["tests_passed"] = str(result["tests_passed"]) + "/" + str(total)
        return "corrected_and_approved"

    set_status(record, "flagged", "code_failed", "correction_still_failing")
    return "correction_failed"


def import_decisions(records, path, judge):
    """Decisions in place lagata hai. Return: outcomes ka Counter (galat rows bhi gine jaate hain)."""
    by_id = {}
    for record in records:
        by_id[record["record_id"]] = record

    outcome = Counter()
    with open(path, newline="") as file:
        for row in csv.DictReader(file):
            record = by_id.get(row["record_id"])
            decision = (row.get("decision") or "").strip().lower()
            reviewer_id = (row.get("reviewer_id") or "").strip()

            if record is None or record["approval_status"] != "flagged":
                outcome["skipped_not_flagged"] += 1
            elif decision not in VALID_DECISIONS:
                outcome["skipped_no_decision"] += 1
            elif reviewer_id == "":
                # Accountability: reviewer_id nahi to decision nahi
                outcome["skipped_missing_reviewer"] += 1
            elif decision == "reject":
                set_status(record, "rejected", "human_review", "reviewer_rejected")
                note_review(record, decision, reviewer_id)
                outcome["rejected"] += 1
            elif decision == "approve":
                set_status(record, "approved")
                note_review(record, decision, reviewer_id)
                outcome["approved"] += 1
            else:
                outcome[apply_correction(record, row, reviewer_id, judge)] += 1
    return outcome

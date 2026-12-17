"""DEMO ONLY: plays the human reviewer. Fills review_queue.csv with decisions so the review loop can run
unattended. Corrections come from ground_truth.json (what a human who knows the answer would type).
"""
import csv
import json
import sys


def main(queue_csv, truth_json, out_csv, reviewer="reviewer_01"):
    truth = json.load(open(truth_json))
    rows = list(csv.DictReader(open(queue_csv, newline="")))
    for i, row in enumerate(rows):
        row["reviewer_id"] = reviewer
        # cycle: 4 corrections, 1 rejection, 1 approval (e.g. "the test is wrong, the code is fine")
        row["decision"] = ["correct", "correct", "correct", "correct", "reject", "approve"][i % 6]
        if row["decision"] == "correct":
            if row["instruction"] in truth:
                row["corrected_solution"] = truth[row["instruction"]]
            else:
                row["decision"] = "reject"
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} decisions to {out_csv}")


if __name__ == "__main__":
    main(*sys.argv[1:4])

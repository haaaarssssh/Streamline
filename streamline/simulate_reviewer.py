"""SIRF DEMO KE LIYE: human reviewer ki jagah script. review_queue.csv mein decisions bhar deta hai taaki
review loop bina insaan ke chal sake. Corrections ground_truth.json se aati hain (jo sahi code ek insaan type karta).
"""
import csv
import json
import sys


def main(queue_csv, truth_json, out_csv, reviewer="reviewer_01"):
    with open(truth_json) as file:
        truth = json.load(file)
    with open(queue_csv, newline="") as file:
        rows = list(csv.DictReader(file))

    # Cycle: 4 correct, 1 reject, 1 approve (jaise "test galat hai, code theek hai")
    pattern = ["correct", "correct", "correct", "correct", "reject", "approve"]
    for number in range(len(rows)):
        row = rows[number]
        row["reviewer_id"] = reviewer
        row["decision"] = pattern[number % len(pattern)]
        if row["decision"] == "correct":
            if row["instruction"] in truth:
                row["corrected_solution"] = truth[row["instruction"]]
            else:
                row["decision"] = "reject"   # sahi code pata nahi to reject

    with open(out_csv, "w", newline="") as file:
        writer = csv.DictWriter(file, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print("wrote " + str(len(rows)) + " decisions to " + out_csv)


if __name__ == "__main__":
    main(*sys.argv[1:4])

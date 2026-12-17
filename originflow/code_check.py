"""Code validation: run each record's solution against its own tests in the CodeJudge sandbox.
Failing records are flagged for human review, not silently dropped.
"""
from concurrent.futures import ThreadPoolExecutor


def run(records, judge, workers=4):
    """Annotate quality_metrics and return the records whose solution does not pass all its tests."""
    def one(rec):
        return judge.run(rec["solution"], rec["function_name"], rec["tests"])

    with ThreadPoolExecutor(workers) as pool:  # CodeJudge caps itself at 4 concurrent containers
        results = list(pool.map(one, records))
    failed = []
    for rec, r in zip(records, results):
        total = r["tests_passed"] + r["tests_failed"]
        rec["quality_metrics"].update(code_status=r["status"], code_reward=r["reward"], tests_passed=f"{r['tests_passed']}/{total}")
        if r["reward"] < 1.0:
            failed.append((rec, f"code_failed: status={r['status']} passed {r['tests_passed']}/{total}"))
    return failed

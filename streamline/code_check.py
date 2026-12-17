"""Code validation: har record ka solution uske apne tests ke saath Scorethecode sandbox mein chalate hain.
Fail hone wale records chupchaap hataye nahi jaate, human review ke liye flag hote hain.
"""


def run(records, judge):
    """quality_metrics mein result likhta hai aur woh records return karta hai jo saare tests pass nahi kar paaye.
    Records ek-ek karke chalte hain (simple rakhne ke liye); thoda slow hai par samajhna aasaan hai.
    """
    failed = []
    for record in records:
        result = judge.run(record["solution"], record["function_name"], record["tests"])

        total = result["tests_passed"] + result["tests_failed"]
        passed_text = str(result["tests_passed"]) + "/" + str(total)
        record["quality_metrics"]["code_status"] = result["status"]
        record["quality_metrics"]["code_reward"] = result["reward"]
        record["quality_metrics"]["tests_passed"] = passed_text

        if result["reward"] < 1.0:
            reason = "code_failed: status=" + result["status"] + " passed " + passed_text
            failed.append((record, reason))
    return failed

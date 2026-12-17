"""Generates a synthetic code dataset with a KNOWN number of planted problems (missing licences, duplicates,
PII, buggy code, contamination), so the pipeline's report can be checked against ground truth.
Writes data/raw.jsonl, data/eval.jsonl, data/ground_truth.json, data/planted.json.
"""
import json
import random
from pathlib import Path

# family name -> (instruction template, code template, test-input builder); {c} is the variant parameter
FAMILIES = {
    "add": ("Write add_{c}(x) that returns x plus {c}.", "def add_{c}(x):\n    return x + {c}\n", lambda c: [[0], [5], [-3], [100]]),
    "mul": ("Write mul_{c}(x) that returns x multiplied by {c}.", "def mul_{c}(x):\n    return x * {c}\n", lambda c: [[1], [2], [-4], [7]]),
    "multiple": ("Write is_multiple_of_{c}(n) that is True when n is divisible by {c}.", "def is_multiple_of_{c}(n):\n    return n % {c} == 0\n", lambda c: [[0], [c], [c + 1], [c * 3]]),
    "clamp": ("Write clamp_{c}(x) that limits x to the range 0..{c}.", "def clamp_{c}(x):\n    return max(0, min(x, {c}))\n", lambda c: [[-5], [0], [c // 2], [c + 9]]),
    "power": ("Write pow_{c}(x) that raises x to the power {c}.", "def pow_{c}(x):\n    return x ** {c}\n", lambda c: [[0], [1], [2], [3]]),
    "greater": ("Write keep_above_{c}(nums) returning the numbers greater than {c}.", "def keep_above_{c}(nums):\n    return [n for n in nums if n > {c}]\n", lambda c: [[[1, c, c + 1, c + 20]], [[]], [[c - 1]]]),
    "total": ("Write total_plus_{c}(nums) returning the sum of nums plus {c}.", "def total_plus_{c}(nums):\n    return sum(nums) + {c}\n", lambda c: [[[1, 2, 3]], [[]], [[10, -4]]]),
    "repeat": ("Write repeat_{c}(s) that repeats the string s {c} times.", "def repeat_{c}(s):\n    return s * {c}\n", lambda c: [["a"], [""], ["xy"]]),
    "tail": ("Write last_{c}(s) that returns the last {c} characters of s.", "def last_{c}(s):\n    return s[-{c}:]\n", lambda c: [["abcdefghijklmnopqrstuvwxyz"], ["ab"], [""]]),
    "negate_if": ("Write flip_below_{c}(x) that returns -x when x is below {c}, else x.", "def flip_below_{c}(x):\n    return -x if x < {c} else x\n", lambda c: [[c - 3], [c], [c + 8]]),
}
PARAMS = list(range(2, 29))  # 27 variants per family -> 270 base records
SOURCES, OWNERS = ["github-permissive", "synthetic-gen-a", "internal-wiki"], ["team-a", "team-b", "vendor-x"]
GOOD_LICENSES = ["MIT", "Apache-2.0", "BSD-3-Clause", "CC0-1.0", "CC-BY-4.0"]
BUG_SWAPS = [("+", "-"), ("*", "+"), (">", "<"), ("<", ">"), ("%", "//"), ("max", "min"), ("**", "*")]


def build_record(fam, c):
    ins, code, tests_fn = FAMILIES[fam]
    ins, code = ins.format(c=c), code.format(c=c)
    fn = code.split("(")[0].removeprefix("def ")
    ns = {}
    exec(code, ns)  # generator-only: trusted template code, never agent code
    tests = [{"input": i, "expected": ns[fn](*i)} for i in tests_fn(c)]
    return {"instruction": ins, "solution": code, "function_name": fn, "tests": tests}


def passes(rec):
    ns = {}
    try:
        exec(rec["solution"], ns)
        return all(ns[rec["function_name"]](*t["input"]) == t["expected"] for t in rec["tests"])
    except Exception:
        return False


def main(out="data", seed=42):
    rng = random.Random(seed)
    recs = [build_record(f, c) for f in FAMILIES for c in PARAMS]
    rng.shuffle(recs)
    for r in recs:
        r.update(source=rng.choice(SOURCES), owner=rng.choice(OWNERS), license_id=rng.choice(GOOD_LICENSES),
                 permitted_usage=["training", "evaluation"])
    free = list(range(len(recs)))  # indices not yet modified, so each planted problem is attributable

    def take(n):
        picked = [free.pop(rng.randrange(len(free))) for _ in range(n)]
        return picked

    planted, truth = {}, {}
    for i in take(12): recs[i]["license_id"] = rng.choice([None, ""])
    planted["missing_license"] = 12
    for i in take(10): recs[i]["license_id"] = rng.choice(["UNKNOWN-EULA", "GPL-3.0-restricted"])
    planted["invalid_license"] = 10
    for i in take(10): recs[i]["permitted_usage"] = rng.choice([["evaluation"], [], None])
    planted["usage_not_permitted"] = 10
    for i in take(5):
        recs[i].pop("solution") if rng.random() < .5 else recs[i].update(tests="not a list")
    planted["schema_invalid"] = 5
    pii = [("email", " Contact alice.smith@example.com for questions."), ("phone", " Call +1 415-555-0132 for access."),
           ("key", "\n# api_key = 'sk-AbCdEfGhIjKlMnOpQrStUvWxYz123456'\n"), ("aws", "\n# AKIAIOSFODNN7EXAMPLE\n"),
           ("token", " Use header Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9abcdef.")]
    for n, i in enumerate(take(15)):
        kind, text = pii[n % len(pii)]
        field = "solution" if text.startswith("\n") else "instruction"
        recs[i][field] = recs[i][field] + text
    planted["records_with_pii"] = 15
    bugged = 0
    for i in list(free):
        if bugged == 12: break
        for a, b in BUG_SWAPS:
            if a in recs[i]["solution"]:
                good = recs[i]["solution"]
                recs[i]["solution"] = good.replace(a, b, 1)
                if not passes(recs[i]):  # keep only mutations that really break a test
                    truth[recs[i]["instruction"]] = good
                    free.remove(i); bugged += 1
                    break
                recs[i]["solution"] = good
    planted["failing_code"] = bugged

    clean = [recs[i] for i in free]
    dup_src = rng.sample(clean, 8)
    near_src = rng.sample([r for r in clean if r not in dup_src], 10)
    extra = [{**r, "owner": "vendor-x"} for r in dup_src]  # exact copies from another owner
    planted["exact_duplicates"] = 8
    for r in near_src:  # case/whitespace/filler changes only
        extra.append({**r, "instruction": "  " + r["instruction"].upper().replace(" ", "  ") + " please"})
    planted["near_duplicates"] = 10

    held_pool = [r for r in clean if r not in dup_src and r not in near_src]
    leaked = rng.sample(held_pool, 15)
    eval_rows = [{"instruction": r["instruction"], "solution": r["solution"]} for r in leaked[:10]]
    eval_rows += [{"instruction": r["instruction"].upper(), "solution": r["solution"]} for r in leaked[10:]]
    for c in range(100, 115):  # 15 unseen eval tasks that must NOT match anything
        b = build_record("add", c)
        eval_rows.append({"instruction": b["instruction"], "solution": b["solution"]})
    planted["contaminated"] = 15

    rows = recs + extra
    rng.shuffle(rows)
    p = Path(out); p.mkdir(exist_ok=True)
    (p / "raw.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (p / "eval.jsonl").write_text("".join(json.dumps(r) + "\n" for r in eval_rows))
    (p / "ground_truth.json").write_text(json.dumps(truth, indent=1))
    planted["total_raw_rows"] = len(rows)
    (p / "planted.json").write_text(json.dumps(planted, indent=1))
    print(json.dumps(planted))


if __name__ == "__main__":
    main()

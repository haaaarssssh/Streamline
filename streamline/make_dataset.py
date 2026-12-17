"""Synthetic code dataset banata hai jisme problems KITNI planted hain yeh pehle se pata hai (missing license,
duplicates, PII, buggy code, contamination), taaki pipeline ke report ko asli count se compare kar sakein.
Files: data/raw.jsonl, data/eval.jsonl (40 benchmark tasks tests ke saath), data/ground_truth.json, data/planted.json.
"""
import json
import random
from pathlib import Path

# family ka naam -> (instruction template, code template, test inputs banane wala function). {c} = variant number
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
PARAMS = list(range(2, 29))  # har family ke 27 variants, yani 270 base records
SOURCES = ["github-permissive", "synthetic-gen-a", "internal-wiki"]
OWNERS = ["team-a", "team-b", "vendor-x"]
GOOD_LICENSES = ["MIT", "Apache-2.0", "BSD-3-Clause", "CC0-1.0", "CC-BY-4.0"]
# Code mein jaan-boojh kar bug daalne ke liye: (sahi cheez, galat cheez)
BUG_SWAPS = [("+", "-"), ("*", "+"), (">", "<"), ("<", ">"), ("%", "//"), ("max", "min"), ("**", "*")]

# 10 mushkil benchmark tasks (strings aur lists). Yeh training data se bilkul alag hain,
# isliye contamination check inhe pakadna nahi chahiye. (instruction, function_name, solution, test inputs)
HARD_TASKS = [
    ("Write reverse_words(s) that reverses the ORDER of the words in s (words are split on spaces).",
     "reverse_words", "def reverse_words(s):\n    return ' '.join(reversed(s.split()))\n",
     [["hello world"], ["a b c d"], [""], ["one"]]),
    ("Write count_vowels(s) that counts the letters a, e, i, o, u (any case) in s.",
     "count_vowels", "def count_vowels(s):\n    return sum(1 for ch in s.lower() if ch in 'aeiou')\n",
     [["Hello World"], [""], ["xyz"], ["AEIOUaeiou"]]),
    ("Write is_palindrome(s) that is True when s reads the same backwards, ignoring case and non-alphanumeric characters.",
     "is_palindrome", "def is_palindrome(s):\n    cleaned = [ch.lower() for ch in s if ch.isalnum()]\n    return cleaned == cleaned[::-1]\n",
     [["A man, a plan, a canal: Panama"], ["hello"], [""], ["No lemon, no melon"]]),
    ("Write second_largest(nums) returning the second largest DISTINCT number, or None if there are fewer than 2 distinct numbers.",
     "second_largest", "def second_largest(nums):\n    distinct = sorted(set(nums))\n    if len(distinct) < 2:\n        return None\n    return distinct[-2]\n",
     [[[3, 1, 4, 1, 5]], [[7, 7, 7]], [[]], [[2, 9]]]),
    ("Write flatten_once(lists) that joins a list of lists into one list (only one level deep).",
     "flatten_once", "def flatten_once(lists):\n    result = []\n    for inner in lists:\n        result.extend(inner)\n    return result\n",
     [[[[1, 2], [3], []]], [[]], [[[1, [2]], [3]]]]),
    ("Write fizzbuzz_list(n) returning a list for 1..n: 'Fizz' for multiples of 3, 'Buzz' for 5, 'FizzBuzz' for both, else the number as a string.",
     "fizzbuzz_list", "def fizzbuzz_list(n):\n    result = []\n    for i in range(1, n + 1):\n        if i % 15 == 0:\n            result.append('FizzBuzz')\n        elif i % 3 == 0:\n            result.append('Fizz')\n        elif i % 5 == 0:\n            result.append('Buzz')\n        else:\n            result.append(str(i))\n    return result\n",
     [[5], [15], [0], [1]]),
    ("Write run_length_encode(s) that turns 'aaabcc' into 'a3b1c2' (each character followed by its run length).",
     "run_length_encode", "def run_length_encode(s):\n    result = ''\n    i = 0\n    while i < len(s):\n        j = i\n        while j < len(s) and s[j] == s[i]:\n            j += 1\n        result += s[i] + str(j - i)\n        i = j\n    return result\n",
     [["aaabcc"], [""], ["abc"], ["zzzzzzzzzzzz"]]),
    ("Write unique_sorted(nums) returning the distinct numbers in ascending order.",
     "unique_sorted", "def unique_sorted(nums):\n    return sorted(set(nums))\n",
     [[[3, 1, 3, 2]], [[]], [[5, 5, 5]], [[-1, 0, -1]]]),
    ("Write merge_sorted(a, b) that merges two already-sorted lists into one sorted list.",
     "merge_sorted", "def merge_sorted(a, b):\n    return sorted(a + b)\n",
     [[[1, 3, 5], [2, 4]], [[], []], [[1], []], [[1, 1], [1]]]),
    ("Write word_count(s) returning a dict of lowercase word -> how many times it appears (words split on spaces).",
     "word_count", "def word_count(s):\n    counts = {}\n    for word in s.lower().split():\n        counts[word] = counts.get(word, 0) + 1\n    return counts\n",
     [["a b a"], [""], ["Hello hello HELLO"], ["x y z"]]),
]


def function_name_of(code):
    # "def add_3(x):" se "add_3" nikalo
    first_part = code.split("(")[0]
    return first_part.replace("def ", "", 1)


def make_tests(code, function_name, inputs):
    # Reference solution ko chalakar expected answers banao. Yeh sirf generator ka trusted code hai.
    namespace = {}
    exec(code, namespace)
    tests = []
    for one_input in inputs:
        tests.append({"input": one_input, "expected": namespace[function_name](*one_input)})
    return tests


def build_record(family, c):
    instruction_template, code_template, inputs_function = FAMILIES[family]
    instruction = instruction_template.format(c=c)
    code = code_template.format(c=c)
    function_name = function_name_of(code)
    tests = make_tests(code, function_name, inputs_function(c))
    return {"instruction": instruction, "solution": code, "function_name": function_name, "tests": tests}


def passes(record):
    namespace = {}
    try:
        exec(record["solution"], namespace)
        for test in record["tests"]:
            if namespace[record["function_name"]](*test["input"]) != test["expected"]:
                return False
        return True
    except Exception:
        return False


def eval_row(instruction, solution, function_name, tests):
    # Eval row mein reference solution bhi hai (contamination similarity ke liye); benchmark use nahi karta.
    return {"instruction": instruction, "solution": solution, "function_name": function_name, "tests": tests}


def main(out="data", seed=42):
    rng = random.Random(seed)

    records = []
    for family in FAMILIES:
        for c in PARAMS:
            records.append(build_record(family, c))
    rng.shuffle(records)

    # Har record ko source, owner aur ek achha license do (baad mein kuch ko kharab karenge)
    for record in records:
        record["source"] = rng.choice(SOURCES)
        record["owner"] = rng.choice(OWNERS)
        record["license_id"] = rng.choice(GOOD_LICENSES)
        record["permitted_usage"] = ["training", "evaluation"]

    # free = ab tak untouched records ke index. Isse har planted problem alag record par rehti hai.
    free = list(range(len(records)))

    def take(n):
        picked = []
        for _ in range(n):
            picked.append(free.pop(rng.randrange(len(free))))
        return picked

    planted = {}
    truth = {}  # kharab code wale record ki instruction -> uska sahi code (simulated reviewer ke liye)

    for i in take(12):
        records[i]["license_id"] = rng.choice([None, ""])
    planted["missing_license"] = 12

    for i in take(10):
        records[i]["license_id"] = rng.choice(["UNKNOWN-EULA", "GPL-3.0-restricted"])
    planted["invalid_license"] = 10

    for i in take(10):
        records[i]["permitted_usage"] = rng.choice([["evaluation"], [], None])
    planted["usage_not_permitted"] = 10

    for i in take(5):
        # Ya to solution hata do, ya tests ko galat type bana do. Dono schema errors hain.
        if rng.random() < 0.5:
            records[i].pop("solution")
        else:
            records[i]["tests"] = "not a list"
    planted["schema_invalid"] = 5

    pii_samples = [
        ("email", " Contact alice.smith@example.com for questions."),
        ("phone", " Call +1 415-555-0132 for access."),
        ("key", "\n# api_key = 'sk-AbCdEfGhIjKlMnOpQrStUvWxYz123456'\n"),
        ("aws", "\n# AKIAIOSFODNN7EXAMPLE\n"),
        ("token", " Use header Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9abcdef."),
    ]
    number = 0
    for i in take(15):
        kind, text = pii_samples[number % len(pii_samples)]
        number += 1
        if text.startswith("\n"):
            field = "solution"   # code comment wale secrets solution mein jaate hain
        else:
            field = "instruction"
        records[i][field] = records[i][field] + text
    planted["records_with_pii"] = 15

    # 12 records mein asli bug daalo. Sirf woh mutation rakho jo sach mein koi test tod de.
    bugged = 0
    for i in list(free):
        if bugged == 12:
            break
        for old_text, new_text in BUG_SWAPS:
            if old_text in records[i]["solution"]:
                good_code = records[i]["solution"]
                records[i]["solution"] = good_code.replace(old_text, new_text, 1)
                if not passes(records[i]):
                    truth[records[i]["instruction"]] = good_code
                    free.remove(i)
                    bugged += 1
                    break
                records[i]["solution"] = good_code
    planted["failing_code"] = bugged

    clean = []
    for i in free:
        clean.append(records[i])

    duplicate_sources = rng.sample(clean, 8)
    not_duplicates = []
    for record in clean:
        if record not in duplicate_sources:
            not_duplicates.append(record)
    near_sources = rng.sample(not_duplicates, 10)

    extra = []
    for record in duplicate_sources:
        copy = dict(record)
        copy["owner"] = "vendor-x"   # bilkul same content, bas owner alag
        extra.append(copy)
    planted["exact_duplicates"] = 8

    for record in near_sources:
        # Sirf case, spaces aur ek filler word badla hai
        copy = dict(record)
        copy["instruction"] = "  " + record["instruction"].upper().replace(" ", "  ") + " please"
        extra.append(copy)
    planted["near_duplicates"] = 10

    held_pool = []
    for record in clean:
        if record not in duplicate_sources and record not in near_sources:
            held_pool.append(record)
    leaked = rng.sample(held_pool, 15)

    # Eval set (40 tasks): 15 leaked (training data se), 15 bilkul naye add tasks, 10 mushkil tasks
    eval_rows = []
    for record in leaked[:10]:
        eval_rows.append(eval_row(record["instruction"], record["solution"], record["function_name"], record["tests"]))
    for record in leaked[10:]:
        # Capital letters mein: normalised hash phir bhi pakad lega
        eval_rows.append(eval_row(record["instruction"].upper(), record["solution"], record["function_name"], record["tests"]))
    for c in range(100, 115):
        fresh = build_record("add", c)   # yeh training mein hain hi nahi, match nahi hone chahiye
        eval_rows.append(eval_row(fresh["instruction"], fresh["solution"], fresh["function_name"], fresh["tests"]))
    for instruction, function_name, solution, inputs in HARD_TASKS:
        eval_rows.append(eval_row(instruction, solution, function_name, make_tests(solution, function_name, inputs)))
    planted["contaminated"] = 15

    rows = records + extra
    rng.shuffle(rows)

    folder = Path(out)
    folder.mkdir(exist_ok=True)
    raw_text = ""
    for row in rows:
        raw_text += json.dumps(row) + "\n"
    eval_text = ""
    for row in eval_rows:
        eval_text += json.dumps(row) + "\n"
    (folder / "raw.jsonl").write_text(raw_text)
    (folder / "eval.jsonl").write_text(eval_text)
    (folder / "ground_truth.json").write_text(json.dumps(truth, indent=1))
    planted["total_raw_rows"] = len(rows)
    planted["eval_tasks"] = len(eval_rows)
    (folder / "planted.json").write_text(json.dumps(planted, indent=1))
    print(json.dumps(planted))


if __name__ == "__main__":
    main()

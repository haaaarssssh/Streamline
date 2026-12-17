"""Benchmark: held-out Python tasks par models ko N baar chalao, Scorethecode se grade karo, aur Pass@1 / Pass@k,
error breakdown, tokens aur latency ki table banao. Yeh single-shot code generation hai (agent loop nahi).
"""
import hashlib
import math
import time

import pandas as pd


def build_prompt(task):
    # Model ko sirf instruction dete hain. Tests ya reference solution kabhi prompt mein nahi jaate.
    return (task["instruction"] + "\n\n"
            "Reply with ONLY the Python code for this function inside one ```python code block. No explanation.")


def extract_code(reply):
    """Model ke reply mein se Python code nikalo. ```python fence ho to uske andar ka, warna poora text."""
    if reply is None:
        return ""
    start = reply.find("```")
    if start == -1:
        return reply.strip()
    # Fence ke baad ki pehli line (jaise "python") hata do
    code_start = reply.find("\n", start)
    if code_start == -1:
        return ""
    end = reply.find("```", code_start)
    if end == -1:
        end = len(reply)   # closing fence nahi aaya (reply beech mein kat gaya), jo mila woh lo
    return reply[code_start + 1:end].strip()


# ---------- Models ----------
# Dono models ka same interface: generate(task, attempt) -> (reply_text, prompt_tokens, completion_tokens)

class MockModel:
    """Offline fake model. Har (model, task, attempt) ke liye result fix hai (hash se), isliye tests repeatable hain.
    Yeh sirf harness ko test karne ke liye hai: iske numbers koi asli model ke baare mein kuch nahi batate.
    """

    # (correct, wrong_answer, syntax_error) ka chance; bacha hua hissa runtime error hai
    PROFILES = {"strong": (0.80, 0.10, 0.05), "weak": (0.40, 0.30, 0.15)}

    def __init__(self, profile):
        self.name = "mock:" + profile
        self.rates = self.PROFILES[profile]

    def pick_outcome(self, task, attempt):
        # hash() Python mein har run par badalta hai, isliye sha256 use kiya (hamesha same number deta hai)
        text = self.name + "|" + task["instruction"] + "|" + str(attempt)
        number = int(hashlib.sha256(text.encode()).hexdigest()[:8], 16) / 16 ** 8   # 0 se 1 ke beech
        correct, wrong, syntax = self.rates
        if number < correct:
            return "correct"
        if number < correct + wrong:
            return "wrong"
        if number < correct + wrong + syntax:
            return "syntax"
        return "runtime"

    def generate(self, task, attempt):
        name = task["function_name"]
        outcome = self.pick_outcome(task, attempt)
        if outcome == "correct":
            code = task["solution"]
        elif outcome == "wrong":
            code = "def " + name + "(*args):\n    return 'wrong answer'\n"
        elif outcome == "syntax":
            code = "def " + name + "(:\n    return 1\n"
        else:
            code = "def " + name + "(*args):\n    raise ValueError('mock crash')\n"
        reply = "```python\n" + code + "```"
        return reply, len(build_prompt(task).split()), len(reply.split())


class LiteLLMModel:
    """Asli model (OpenAI, Anthropic, Ollama...) LiteLLM ke through. Model ka naam jaise 'ollama_chat/qwen2.5-coder:7b'."""

    MAX_TRIES = 8
    WAIT_SECONDS = 10

    def __init__(self, name, temperature=0.7):
        self.name = name
        self.temperature = temperature   # 0 se zyada, warna har attempt same code deta aur Pass@k ka matlab nahi rehta

    def generate(self, task, attempt):
        import litellm   # yahin import kiya taaki mock chalane ke liye litellm install na ho tab bhi file chale
        messages = [{"role": "user", "content": build_prompt(task)}]

        # Rate limit (HTTP 429): API kehta hai "thoda ruko". Free/on_demand tier par limit kam hoti hai
        # (Groq par 10 requests/minute mili thi), isliye ruk kar dobara try karte hain, poora run nahi girate.
        response = None
        for try_number in range(self.MAX_TRIES):
            try:
                response = litellm.completion(model=self.name, temperature=self.temperature, messages=messages)
                break
            except litellm.RateLimitError:
                if try_number == self.MAX_TRIES - 1:
                    raise   # itni baar ruke phir bhi nahi chala: asli error dikhao
                time.sleep(self.WAIT_SECONDS)
        reply = response.choices[0].message.content
        return reply, response.usage.prompt_tokens, response.usage.completion_tokens


def make_model(spec):
    # "mock:strong" / "mock:weak" ya koi bhi LiteLLM model naam
    if spec.startswith("mock:"):
        return MockModel(spec.split(":", 1)[1])
    return LiteLLMModel(spec)


# ---------- Grading ----------

def classify(result):
    """Scorethecode ke result ko 4 mein se ek label do: pass, syntax, runtime, wrong_answer."""
    status = result["status"]
    if status == "syntax_error":
        return "syntax"
    if status != "completed":
        # runtime_error, timeout, output_limit, rejected: sab "code chal nahi paaya" wale hain
        return "runtime"
    if result["reward"] == 1.0:
        return "pass"
    for test_result in result["results"]:
        if test_result["error"]:
            return "runtime"   # kisi test mein exception aayi
    return "wrong_answer"      # sab chala, par jawab galat


def pass_at_k(n, c, k):
    """Unbiased estimator: n attempts mein se c sahi, to k attempts mein kam se kam ek sahi hone ki probability.
    = 1 - C(n-c, k) / C(n, k). Simple 'k baar try karo' se behtar hai kyunki n > k attempts ka poora data use karta hai.
    """
    if k > n:
        raise ValueError("k cannot be bigger than the number of attempts n")
    if n - c < k:
        return 1.0   # galat attempts k se kam hain, to k attempts mein ek sahi hona pakka hai
    return 1.0 - math.comb(n - c, k) / math.comb(n, k)


# ---------- Runner ----------

def run_benchmark(models, tasks, attempts, judge):
    """Har model x task x attempt chalao. Return: ek row per attempt (list of dict)."""
    rows = []
    grade_cache = {}   # (task number, code) -> classify result. Same code ka grade hamesha same hota hai, to dobara sandbox kyun chalayein
    for model in models:
        for position in range(len(tasks)):
            task = tasks[position]
            task_number = task.get("number", position)   # asli eval task number (subset ho tab bhi)
            for attempt in range(attempts):
                start = time.time()
                reply, prompt_tokens, completion_tokens = model.generate(task, attempt)
                latency = time.time() - start

                code = extract_code(reply)
                key = (task_number, code)
                if key not in grade_cache:
                    result = judge.run(code, task["function_name"], task["tests"])
                    grade_cache[key] = (classify(result), result["reward"])
                label, reward = grade_cache[key]

                # code bhi save karte hain, taaki koi attempt fail ho to dekh sakein ki model ne kya likha tha
                rows.append({"model": model.name, "task": task_number, "attempt": attempt, "label": label,
                             "reward": reward, "code": code, "prompt_tokens": prompt_tokens,
                             "completion_tokens": completion_tokens, "latency_s": round(latency, 3)})
    return rows


def summarize(rows, k):
    """Attempt-level rows se model-level table: Pass@1, Pass@k, error counts, tokens, latency."""
    table = pd.DataFrame(rows)
    summary_rows = []
    for model_name in table["model"].unique():
        model_rows = table[table["model"] == model_name]

        pass1_values = []
        passk_values = []
        for task_number in model_rows["task"].unique():
            task_rows = model_rows[model_rows["task"] == task_number]
            n = len(task_rows)
            c = int((task_rows["label"] == "pass").sum())
            pass1_values.append(pass_at_k(n, c, 1))
            passk_values.append(pass_at_k(n, c, k))

        failures = len(model_rows) - int((model_rows["label"] == "pass").sum())
        summary_rows.append({
            "model": model_name,
            "tasks": len(pass1_values),
            "attempts_per_task": len(model_rows) // len(pass1_values),
            "pass@1": round(sum(pass1_values) / len(pass1_values), 3),
            "pass@" + str(k): round(sum(passk_values) / len(passk_values), 3),
            "syntax_errors": int((model_rows["label"] == "syntax").sum()),
            "runtime_errors": int((model_rows["label"] == "runtime").sum()),
            "wrong_answers": int((model_rows["label"] == "wrong_answer").sum()),
            "failures": failures,
            "avg_tokens": round((model_rows["prompt_tokens"] + model_rows["completion_tokens"]).mean(), 1),
            "avg_latency_s": round(model_rows["latency_s"].mean(), 3),
        })
    return pd.DataFrame(summary_rows)

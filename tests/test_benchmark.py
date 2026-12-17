"""Benchmark ke offline tests: Pass@k formula, code extraction, error classification, mock model, runner.
Scorethecode ki jagah FakeJudge use hota hai, isliye yeh tests tez hain aur Docker nahi maangte.
"""
import json
from pathlib import Path

import pytest

from streamline import benchmark
from streamline.benchmark import MockModel, classify, extract_code, pass_at_k


def load_tasks():
    path = Path(__file__).resolve().parents[1] / "data" / "eval.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()]


# --- Pass@k ---
def test_pass_at_k_known_values():
    # 5 attempts, 2 sahi. Pass@1 = 2/5. Pass@3 = 1 - C(3,3)/C(5,3) = 1 - 1/10 = 0.9
    assert pass_at_k(5, 2, 1) == pytest.approx(0.4)
    assert pass_at_k(5, 2, 3) == pytest.approx(0.9)


def test_pass_at_k_edges():
    assert pass_at_k(4, 0, 2) == 0.0    # kuch sahi nahi
    assert pass_at_k(4, 4, 2) == 1.0    # sab sahi
    assert pass_at_k(5, 3, 3) == 1.0    # galat attempts (2) k (3) se kam hain
    with pytest.raises(ValueError):
        pass_at_k(2, 1, 3)              # k > n allowed nahi


# --- code extraction ---
def test_extract_code_variants():
    assert extract_code("```python\nx = 1\n```") == "x = 1"
    assert extract_code("Sure!\n```\ny = 2\n```\nDone.") == "y = 2"
    assert extract_code("z = 3") == "z = 3"                       # fence nahi: poora text
    assert extract_code("```python\nw = 4\n") == "w = 4"          # closing fence nahi aaya
    assert extract_code(None) == ""


# --- error classification ---
@pytest.mark.parametrize("result,label", [
    ({"status": "completed", "reward": 1.0, "results": []}, "pass"),
    ({"status": "syntax_error", "reward": 0.0, "results": []}, "syntax"),
    ({"status": "timeout", "reward": 0.0, "results": []}, "runtime"),
    ({"status": "runtime_error", "reward": 0.0, "results": []}, "runtime"),
    ({"status": "completed", "reward": 0.5, "results": [{"error": "ValueError: x"}]}, "runtime"),
    ({"status": "completed", "reward": 0.0, "results": [{"error": None}, {"error": None}]}, "wrong_answer"),
])
def test_classify(result, label):
    assert classify(result) == label


# --- mock model ---
def test_mock_model_is_deterministic_and_has_all_outcomes():
    task = load_tasks()[0]
    model = MockModel("weak")
    assert model.generate(task, 0) == model.generate(task, 0)
    outcomes = set()
    for task in load_tasks():
        for attempt in range(5):
            outcomes.add(model.pick_outcome(task, attempt))
    assert outcomes == {"correct", "wrong", "syntax", "runtime"}


# --- runner + summary (FakeJudge compile/run ko in-process karta hai, to hum yahan status ko khud set karte hain) ---
class StatusJudge:
    """FakeJudge jaisa, par syntax/runtime errors ka status bhi sahi se deta hai (Scorethecode ke format mein)."""

    def run(self, code, function_name, tests, timeout_seconds=5):
        try:
            compiled = compile(code, "solution.py", "exec")
        except SyntaxError:
            return {"status": "syntax_error", "reward": 0.0, "results": []}
        namespace = {}
        exec(compiled, namespace)
        results = []
        passed = 0
        for test in tests:
            try:
                ok = namespace[function_name](*test["input"]) == test["expected"]
                results.append({"error": None})
                passed += ok
            except Exception as error:
                results.append({"error": str(error)})
        return {"status": "completed", "reward": passed / len(tests), "results": results}


def test_run_and_summarize_counts_add_up():
    tasks = load_tasks()[:12]
    rows = benchmark.run_benchmark([MockModel("strong"), MockModel("weak")], tasks, attempts=5, judge=StatusJudge())
    assert len(rows) == 2 * 12 * 5

    summary = benchmark.summarize(rows, k=3)
    assert list(summary["model"]) == ["mock:strong", "mock:weak"]
    for _, row in summary.iterrows():
        assert row["failures"] == row["syntax_errors"] + row["runtime_errors"] + row["wrong_answers"]
        assert 0.0 <= row["pass@1"] <= row["pass@3"] <= 1.0
    # strong model ko weak se behtar hona chahiye (rates ke hisaab se)
    assert summary.loc[0, "pass@1"] > summary.loc[1, "pass@1"]


def test_eval_tasks_are_valid():
    tasks = load_tasks()
    assert len(tasks) == 40
    for task in tasks:
        assert task["function_name"] and task["tests"]
        # Reference solution apne hi tests pass kare
        assert StatusJudge().run(task["solution"], task["function_name"], task["tests"])["reward"] == 1.0


def test_benchmark_command_writes_csvs_and_report_section(tmp_path):
    from streamline import pipeline
    eval_path = Path(__file__).resolve().parents[1] / "data" / "eval.jsonl"
    (tmp_path / "report.md").write_text("# existing report\n")

    # Do baar chalao: report.md mein Benchmark section sirf EK hona chahiye (duplicate nahi)
    for _ in range(2):
        pipeline.benchmark_command(str(eval_path), ["mock:strong"], 3, 2, str(tmp_path), [30, 31, 32], StatusJudge())

    import pandas as pd
    # Rows pandas se gino: code column mein multi-line text hai, isliye text lines gino to galat aayega
    assert len(pd.read_csv(tmp_path / "benchmark" / "results.csv")) == 3 * 3
    report_text = (tmp_path / "report.md").read_text()
    assert report_text.count("## Benchmark") == 1
    assert report_text.startswith("# existing report")
    # Subset chalane par results.csv mein ASLI task numbers aane chahiye (30,31,32), 0,1,2 nahi
    import pandas as pd
    assert sorted(pd.read_csv(tmp_path / "benchmark" / "results.csv")["task"].unique()) == [30, 31, 32]
    # results.csv mein model ka code bhi hona chahiye (debugging ke liye)
    assert "code" in pd.read_csv(tmp_path / "benchmark" / "results.csv").columns


# --- rate limit retry (asli API ki jagah fake litellm.completion) ---
class FakeUsage:
    prompt_tokens = 5
    completion_tokens = 7


class FakeResponse:
    usage = FakeUsage()

    class FakeChoice:
        class FakeMessage:
            content = "```python\nx = 1\n```"
        message = FakeMessage()
    choices = [FakeChoice()]


def test_litellm_model_retries_on_rate_limit(monkeypatch):
    import litellm
    calls = []

    def fake_completion(**kwargs):
        calls.append(1)
        if len(calls) < 3:
            raise litellm.RateLimitError("slow down", "groq", "fake-model")   # pehli 2 calls 429
        return FakeResponse()

    monkeypatch.setattr(litellm, "completion", fake_completion)
    monkeypatch.setattr(benchmark.time, "sleep", lambda seconds: None)   # test mein sach mein ruke nahi
    reply, prompt_tokens, completion_tokens = benchmark.LiteLLMModel("fake-model").generate(load_tasks()[0], 0)
    assert len(calls) == 3 and "x = 1" in reply and (prompt_tokens, completion_tokens) == (5, 7)


def test_litellm_model_gives_up_after_max_tries(monkeypatch):
    import litellm

    def always_limited(**kwargs):
        raise litellm.RateLimitError("slow down", "groq", "fake-model")

    monkeypatch.setattr(litellm, "completion", always_limited)
    monkeypatch.setattr(benchmark.time, "sleep", lambda seconds: None)
    with pytest.raises(litellm.RateLimitError):
        benchmark.LiteLLMModel("fake-model").generate(load_tasks()[0], 0)

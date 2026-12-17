"""Shared fixtures: a FakeJudge (fast, offline) for pipeline logic, and a real Scorethecode for one integration test."""
import os
import subprocess
import time
from pathlib import Path

import pytest

from streamline.judge import ScorethecodeClient

CJ_DIR = Path(os.environ.get("SCORETHECODE_DIR", Path(__file__).resolve().parents[2] / "scorethecode"))


class FakeJudge:
    """Runs trusted generated code in-process. Mirrors the Scorethecode response shape. Test double only."""

    def run(self, code, function_name, tests, timeout_seconds=5):
        ns, passed = {}, 0
        try:
            exec(code, ns)
            for t in tests:
                try:
                    passed += ns[function_name](*t["input"]) == t["expected"]
                except Exception:
                    pass
        except Exception:
            pass
        return {"status": "completed", "reward": passed / len(tests), "tests_passed": passed,
                "tests_failed": len(tests) - passed, "error": None, "results": []}


@pytest.fixture()
def fake_judge():
    return FakeJudge()


@pytest.fixture(scope="session")
def real_judge(tmp_path_factory):
    env = {**os.environ, "SCORETHECODE_DB": str(tmp_path_factory.mktemp("cj") / "cj.db")}
    proc = subprocess.Popen([str(CJ_DIR / ".venv/bin/uvicorn"), "app.main:app", "--port", "8792", "--log-level", "warning"],
                            cwd=CJ_DIR, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    client = ScorethecodeClient("http://localhost:8792")
    for _ in range(50):
        if client.health():
            break
        time.sleep(0.2)
    else:
        proc.kill()
        pytest.fail("Scorethecode did not become healthy")
    yield client
    proc.terminate()
    proc.wait(timeout=10)


@pytest.fixture(scope="session")
def dataset(tmp_path_factory):
    """The generated dataset + its planted-problem counts (ground truth for the report)."""
    from streamline import make_dataset
    d = tmp_path_factory.mktemp("data")
    make_dataset.main(out=str(d))
    import json
    return d, json.loads((d / "planted.json").read_text())

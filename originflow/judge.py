"""Thin HTTP client for the CodeJudge sandbox service (same contract as in the other projects)."""
import os

import httpx

DEFAULT_URL = os.environ.get("CODEJUDGE_URL", "http://localhost:8000")


class JudgeError(RuntimeError):
    pass


class CodeJudgeClient:
    def __init__(self, base_url=DEFAULT_URL):
        self.base_url = base_url
        self._http = httpx.Client(timeout=60)

    def health(self):
        try:
            return self._http.get(f"{self.base_url}/health").json().get("docker") == "ok"
        except httpx.HTTPError:
            return False

    def run(self, code, function_name, tests, timeout_seconds=5):
        try:
            r = self._http.post(f"{self.base_url}/run", json={
                "language": "python", "code": code, "function_name": function_name,
                "test_cases": tests, "timeout_seconds": timeout_seconds})
        except httpx.HTTPError as e:
            raise JudgeError(f"CodeJudge unreachable at {self.base_url}: {e}") from e
        if r.status_code == 422:  # input rejected (e.g. oversized code): this record fails, the run goes on
            return {"status": "rejected", "reward": 0.0, "error": r.text[:200], "tests_passed": 0, "tests_failed": len(tests), "results": []}
        if r.status_code != 200:
            raise JudgeError(f"CodeJudge returned {r.status_code}: {r.text[:200]}")
        return r.json()

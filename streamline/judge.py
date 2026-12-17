"""Scorethecode sandbox service ka chhota HTTP client (wahi API jo scorethecode project mein hai)."""
import os

import httpx

DEFAULT_URL = os.environ.get("SCORETHECODE_URL", "http://localhost:8000")


class JudgeError(RuntimeError):
    pass


class ScorethecodeClient:
    def __init__(self, base_url=DEFAULT_URL):
        self.base_url = base_url
        self.http = httpx.Client(timeout=60)

    def health(self):
        try:
            response = self.http.get(self.base_url + "/health")
            return response.json().get("docker") == "ok"
        except httpx.HTTPError:
            return False

    def run(self, code, function_name, tests, timeout_seconds=5):
        body = {"language": "python", "code": code, "function_name": function_name,
                "test_cases": tests, "timeout_seconds": timeout_seconds}
        try:
            response = self.http.post(self.base_url + "/run", json=body)
        except httpx.HTTPError as error:
            raise JudgeError("Scorethecode unreachable at " + self.base_url + ": " + str(error)) from error

        if response.status_code == 422:
            # Input reject hua (jaise bahut bada code): sirf yeh record fail hoga, poora run nahi rukega
            return {"status": "rejected", "reward": 0.0, "error": response.text[:200],
                    "tests_passed": 0, "tests_failed": len(tests), "results": []}
        if response.status_code != 200:
            raise JudgeError("Scorethecode returned " + str(response.status_code) + ": " + response.text[:200])
        return response.json()

"""AchiCaptcha API solver cho reCAPTCHA v2 / Enterprise V2 checkbox.

Doc: https://docs.achicaptcha.com/docs/recaptcha/recaptcha-token
- POST createTask  → taskId
- POST getTaskResult (poll) → solution = gRecaptchaResponse token
"""
import os
import time
from typing import Optional

import requests


API_BASE = "https://api.achicaptcha.com"


class CaptchaApiError(RuntimeError):
    pass


class AchiCaptchaApi:
    def __init__(self, client_key: Optional[str] = None, timeout: int = 180):
        self.client_key = client_key or os.environ.get("ACHICAPTCHA_KEY", "").strip()
        if not self.client_key:
            raise CaptchaApiError("Thiếu ACHICAPTCHA_KEY trong .env")
        self.timeout = timeout

    def solve_recaptcha_v2(
        self,
        website_url: str,
        website_key: str,
        is_enterprise: bool = False,
        attempts: int = 3,
    ) -> str:
        last_err: Optional[Exception] = None
        for i in range(1, attempts + 1):
            try:
                task_id = self._create_task(website_url, website_key, is_enterprise)
                return self._poll_result(task_id)
            except CaptchaApiError as e:
                # Code 5 (invalid key) hoặc 6 (insufficient balance) — không retry
                if "error 5" in str(e) or "error 6" in str(e):
                    raise
                last_err = e
                time.sleep(3)
        raise last_err if last_err else CaptchaApiError("Unknown error")

    def _create_task(self, url: str, sitekey: str, enterprise: bool) -> str:
        payload = {
            "clientKey": self.client_key,
            "task": {
                "type": "RecaptchaV2TaskProxyless",
                "websiteURL": url,
                "websiteKey": sitekey,
            },
        }
        if enterprise:
            payload["task"]["isEnterprise"] = True
        r = requests.post(f"{API_BASE}/createTask", json=payload, timeout=30)
        r.raise_for_status()
        data = r.json()
        if data.get("errorId", 1) != 0:
            raise CaptchaApiError(
                f"createTask error {data.get('errorId')}: {data.get('errorDescription') or data.get('errorCode')}"
            )
        tid = data.get("taskId")
        if not tid:
            raise CaptchaApiError(f"createTask không trả taskId: {data}")
        return str(tid)

    def _poll_result(self, task_id: str) -> str:
        deadline = time.time() + self.timeout
        time.sleep(5)
        while time.time() < deadline:
            r = requests.post(
                f"{API_BASE}/getTaskResult",
                json={"clientKey": self.client_key, "taskId": task_id},
                timeout=30,
            )
            r.raise_for_status()
            data = r.json()
            err = data.get("errorId", 0)
            status = data.get("status") or data.get("errorDescription")
            # errorId=1 hoặc status="processing" = task chưa xong, poll tiếp
            if err == 1 or (isinstance(status, str) and status.lower() == "processing"):
                time.sleep(3)
                continue
            if err not in (0, None):
                raise CaptchaApiError(
                    f"getTaskResult error {err}: {data.get('errorDescription') or data.get('errorCode')}"
                )
            if status == "ready":
                sol = data.get("solution")
                if isinstance(sol, dict):
                    sol = sol.get("gRecaptchaResponse") or sol.get("token")
                if not sol:
                    raise CaptchaApiError(f"solution rỗng: {data}")
                return str(sol)
            time.sleep(3)
        raise TimeoutError(f"AchiCaptcha API timeout {self.timeout}s")

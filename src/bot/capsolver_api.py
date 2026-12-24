"""CapSolver API solver cho reCAPTCHA v2 / Enterprise V2 checkbox.

Fallback khi AchiCaptcha lỗi (xem captcha_api.py).
Doc: https://docs.capsolver.com/en/guide/captcha/ReCaptchaV2/

- Enterprise V2  → task type "ReCaptchaV2EnterpriseTaskProxyLess"
- V2 thường       → task type "ReCaptchaV2TaskProxyLess"
- POST createTask  → taskId
- POST getTaskResult (poll) → solution.gRecaptchaResponse token
"""
import os
import time
from typing import Optional

import requests


API_BASE = "https://api.capsolver.com"


class CaptchaApiError(RuntimeError):
    pass


class CapSolverApi:
    def __init__(self, client_key: Optional[str] = None, timeout: int = 180):
        self.client_key = client_key or os.environ.get("CAPSOLVER_KEY", "").strip()
        if not self.client_key:
            raise CaptchaApiError("Thiếu CAPSOLVER_KEY trong .env")
        self.timeout = timeout

    def solve_recaptcha_v2(
        self,
        website_url: str,
        website_key: str,
        is_enterprise: bool = False,
        attempts: int = 3,
        page_action: Optional[str] = None,
    ) -> str:
        last_err: Optional[Exception] = None
        for _ in range(1, attempts + 1):
            try:
                task_id = self._create_task(website_url, website_key, is_enterprise, page_action)
                return self._poll_result(task_id)
            except CaptchaApiError as e:
                msg = str(e).lower()
                # invalid key / insufficient balance — không retry
                if "balance" in msg or "key" in msg:
                    raise
                last_err = e
                time.sleep(3)
            except (TimeoutError, requests.RequestException) as e:
                last_err = e
                time.sleep(3)
        raise last_err if last_err else CaptchaApiError("Unknown error")

    def _create_task(self, url: str, sitekey: str, enterprise: bool,
                     page_action: Optional[str] = None) -> str:
        task_type = (
            "ReCaptchaV2EnterpriseTaskProxyLess"
            if enterprise
            else "ReCaptchaV2TaskProxyLess"
        )
        payload = {
            "clientKey": self.client_key,
            "task": {
                "type": task_type,
                "websiteURL": url,
                "websiteKey": sitekey,
            },
        }
        if page_action:  # = data-action của widget (tham số sa= trong anchor)
            payload["task"]["pageAction"] = page_action
        r = requests.post(f"{API_BASE}/createTask", json=payload, timeout=30)
        r.raise_for_status()
        data = r.json()
        if data.get("errorId", 1) != 0:
            raise CaptchaApiError(
                f"createTask error: {data.get('errorCode')} {data.get('errorDescription')}"
            )
        tid = data.get("taskId")
        if not tid:
            raise CaptchaApiError(f"createTask không trả taskId: {data}")
        return str(tid)

    def _poll_result(self, task_id: str) -> str:
        deadline = time.time() + self.timeout
        time.sleep(3)
        while time.time() < deadline:
            r = requests.post(
                f"{API_BASE}/getTaskResult",
                json={"clientKey": self.client_key, "taskId": task_id},
                timeout=30,
            )
            r.raise_for_status()
            data = r.json()
            if data.get("errorId", 0) not in (0, None):
                raise CaptchaApiError(
                    f"getTaskResult error: {data.get('errorCode')} {data.get('errorDescription')}"
                )
            status = data.get("status")
            if status == "ready":
                sol = data.get("solution") or {}
                tok = sol.get("gRecaptchaResponse") or sol.get("token")
                if not tok:
                    raise CaptchaApiError(f"solution rỗng: {data}")
                return str(tok)
            # status == "processing" → poll tiếp
            time.sleep(3)
        raise TimeoutError(f"CapSolver API timeout {self.timeout}s")

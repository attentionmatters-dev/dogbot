"""Minimal client for the OpenAI Responses API, standard library only (no SDK, #16).

Used by the agent core and the evaluation; one POST per call keeps the image small.
"""

import http.client
import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable

URL = "https://api.openai.com/v1/responses"
RETRY_STATUS = {429, 500, 502, 503, 504}
# HTTP 429 codes for an exhausted budget (docs/openai.md): retrying does not help.
BUDGET_CODES = {
    "credit_balance_exhausted",
    "project_spend_limit_exceeded",
    "api_key_spend_limit_exceeded",
    "insufficient_quota",
}

# Sends a request body, returns the response and the seconds it took.
Client = Callable[[dict], tuple[dict, float]]


class CallFailed(RuntimeError):
    def __init__(self, text: str, lost_attempts: int = 0):
        super().__init__(text)
        self.lost_attempts = lost_attempts


def api_key() -> str:
    """The key without surrounding white space, which a header must not contain."""
    return os.environ["OPENAI_API_KEY"].strip()


def error_detail(error: urllib.error.HTTPError) -> dict:
    """The `error` object of a refusal; {} if a gateway answered with something else."""
    try:
        detail = json.loads(error.read() or b"{}")["error"]
    except (ValueError, KeyError, TypeError, OSError, http.client.HTTPException):
        return {}
    return detail if isinstance(detail, dict) else {}


def create_response(body: dict, attempts: int = 5, timeout: float = 180) -> tuple[dict, float]:
    """POST a request with retries. Never logs the key or a response body.

    An attempt whose answer never arrived may still be billed. Their number is in
    `lost_attempts`, a key of the response or an attribute of the error raised.
    """
    headers = {
        "Authorization": f"Bearer {api_key()}",
        "Content-Type": "application/json",
    }
    data = json.dumps(body).encode("utf-8")
    lost = 0
    for attempt in range(attempts):
        request = urllib.request.Request(URL, data=data, headers=headers, method="POST")
        start = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                answer = json.load(response)
            return {**answer, "lost_attempts": lost}, time.monotonic() - start
        except urllib.error.HTTPError as error:
            detail = error_detail(error)
            code = detail.get("code") or detail.get("type") or ""
            budget = code in BUDGET_CODES
            if error.code in RETRY_STATUS and not budget and attempt < attempts - 1:
                time.sleep(2**attempt * 3)
                continue
            label = f" {code}" if budget else ""
            if error.code in (401, 403):  # the text may quote the key
                text = f"HTTP {error.code}: {code or 'no code'}"
            else:
                text = f"HTTP {error.code}{label}: {detail.get('message', 'no message')}"
            raise CallFailed(text, lost) from None
        except (OSError, ValueError, http.client.HTTPException) as error:
            # urllib wraps errors before the request is sent in URLError; after any other
            # one the request had arrived.
            lost += not isinstance(error, urllib.error.URLError)
            if attempt == attempts - 1:
                raise CallFailed(type(error).__name__, lost) from None
            time.sleep(2**attempt * 3)
    raise RuntimeError("unreachable")


def output_text(response: dict) -> str:
    return "".join(
        part.get("text", "")
        for item in response.get("output", [])
        if item.get("type") == "message"
        for part in item.get("content", [])
        if part.get("type") == "output_text"
    ).strip()

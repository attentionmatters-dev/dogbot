"""Can the chat's model be reached with the key in use (#125)?

Asks OpenAI for the model's entry, which costs nothing, instead of for an answer. The
platform probes `GET /model-check` from outside; the health check stays separate, so a
problem at OpenAI does not restart the pod. An exhausted budget does not show here: OpenAI
reports it only for a real answer, which the log line "model call failed" covers.
"""

import logging
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import PlainTextResponse

from .openai_api import api_key

log = logging.getLogger("dogbot")

URL = "https://api.openai.com/v1/models/"
TIMEOUT_SECONDS = 5
# The endpoint is public: however often it is called, OpenAI is asked once in this time.
CACHE_SECONDS = 120


def fetch_model(model: str) -> None:
    """Raises an OSError if OpenAI does not return the model's entry for the key in use."""
    headers = {"Authorization": f"Bearer {api_key()}"}
    request = urllib.request.Request(URL + model, headers=headers)
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS):
        pass


class ModelCheck:
    def __init__(
        self,
        model: str,
        fetch: Callable[[str], None] = fetch_model,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.model = model
        self.fetch = fetch
        self.clock = clock
        self.lock = threading.Lock()
        self.checked: float | None = None
        self.reachable = False

    def ok(self) -> bool:
        """The latest result; asks again once it is CACHE_SECONDS old."""
        # While one request waits for OpenAI, others get the last result: a slow OpenAI
        # must not take the worker threads the chat needs.
        if self.lock.acquire(blocking=False):
            try:
                now = self.clock()
                if self.checked is None or now - self.checked >= CACHE_SECONDS:
                    self.reachable = self._ask()
                    self.checked = now
            finally:
                self.lock.release()
        return self.reachable

    def _ask(self) -> bool:
        try:
            self.fetch(self.model)
        # KeyError: no key in the environment; ValueError: a key no header can hold
        except (OSError, KeyError, ValueError) as exc:
            # Status or error type only: the response text may quote the key.
            status = exc.code if isinstance(exc, urllib.error.HTTPError) else type(exc).__name__
            log.warning("model check failed: %s", status)
            return False
        return True

    async def endpoint(self, request: Request) -> PlainTextResponse:
        if await run_in_threadpool(self.ok):
            return PlainTextResponse("ok")
        return PlainTextResponse("model not reachable", status_code=503)

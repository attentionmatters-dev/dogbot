"""Model check (#125) with a simulated OpenAI."""

import logging
import urllib.error
import urllib.request
from email.message import Message
from typing import Any

import pytest
from dogbot import model_check
from dogbot.agent import Agent
from dogbot.api import create_app
from dogbot.model_check import CACHE_SECONDS, ModelCheck
from starlette.testclient import TestClient

from tests.test_api import FakeModel


class FakeOpenAI:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.asked: list[str] = []
        self.now = 1000.0

    def fetch(self, model: str) -> None:
        self.asked.append(model)
        if self.error:
            raise self.error

    def clock(self) -> float:
        return self.now


def client(openai: FakeOpenAI, chat: FakeModel | None = None) -> TestClient:
    check = ModelCheck("some-model", openai.fetch, openai.clock)
    return TestClient(create_app(Agent(), chat or FakeModel(), model_check=check))


def test_reports_a_reachable_model_without_asking_for_an_answer() -> None:
    openai, chat = FakeOpenAI(), FakeModel()
    response = client(openai, chat).get("/model-check")
    assert (response.status_code, response.text) == (200, "ok")
    assert openai.asked == ["some-model"]
    assert chat.requests == []


@pytest.mark.parametrize(
    "error",
    [
        urllib.error.HTTPError("https://x", 401, "bad key sk-secret", Message(), None),
        urllib.error.URLError("no route"),
        TimeoutError("sk-secret"),
        KeyError("OPENAI_API_KEY"),
    ],
)
def test_reports_a_failure_without_details(
    error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    api = client(FakeOpenAI(error))
    with caplog.at_level(logging.WARNING, "dogbot"):
        response = api.get("/model-check")
    assert (response.status_code, response.text) == (503, "model not reachable")
    assert "model check failed" in caplog.text
    assert "sk-secret" not in caplog.text
    # The pod must not restart because OpenAI has a problem.
    assert api.get("/healthz").status_code == 200


def test_asks_openai_only_once_per_interval() -> None:
    openai = FakeOpenAI()
    api = client(openai)
    for _ in range(5):
        api.get("/model-check")
    assert len(openai.asked) == 1
    openai.error = TimeoutError()
    openai.now += CACHE_SECONDS - 1
    assert api.get("/model-check").status_code == 200
    openai.now += 1
    assert api.get("/model-check").status_code == 503
    assert len(openai.asked) == 2


def test_does_not_wait_for_a_check_that_is_still_running() -> None:
    openai = FakeOpenAI()
    check = ModelCheck("some-model", openai.fetch, openai.clock)
    assert check.ok()
    openai.now += CACHE_SECONDS
    with check.lock:  # another request is asking OpenAI right now
        assert check.ok()
    assert len(openai.asked) == 1


def test_fetch_sends_the_key_to_the_models_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[Any] = []

    class Response:
        def __enter__(self) -> None: ...
        def __exit__(self, *args: object) -> None: ...

    def urlopen(request: Any, timeout: float) -> Response:
        sent.append((request.get_method(), request.full_url, request.get_header("Authorization")))
        return Response()

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    model_check.fetch_model("some-model")
    assert sent == [("GET", "https://api.openai.com/v1/models/some-model", "Bearer test-key")]


def test_a_key_that_no_header_can_hold_is_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    openai = FakeOpenAI(ValueError("Invalid header value b'Bearer sk-secret'"))
    assert client(openai).get("/model-check").status_code == 503
    assert "ValueError" in caplog.text and "sk-secret" not in caplog.text

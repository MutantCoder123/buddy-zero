"""Shared test fixtures. Tests never call a real LLM: FakeLLM plays every role, including failures."""
import json

import litellm
import pytest

from buddy.engine import Buddy
from buddy.kb import DATA_DIR, load_kb
from buddy.llm import LLM
from buddy.store import Store


class FakeLLM:
    """Stands in for the network call. `script` is a list; each item is returned or raised in turn:
    a str (model text), an Exception (raised), or ("text", (prompt_tokens, completion_tokens))."""

    def __init__(self, script=()):
        self.script = list(script)
        self.calls = []

    def __call__(self, model, messages, json_mode, timeout):
        self.calls.append(messages)
        if not self.script:
            raise AssertionError("FakeLLM called more times than scripted")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, tuple):
            return item
        return item, (100, 20)


def rate_limit():
    return litellm.RateLimitError(message="429 Too Many Requests", llm_provider="groq", model="fake")


def timeout():
    return litellm.Timeout(message="timed out", model="fake", llm_provider="groq")


def auth_error():
    return litellm.AuthenticationError(message="bad key", llm_provider="groq", model="fake")


@pytest.fixture
def kb():
    return load_kb()


@pytest.fixture
def store():
    return Store(":memory:")


@pytest.fixture
def student():
    with open(DATA_DIR / "student.json", encoding="utf-8") as f:
        return json.load(f)


def make_llm(store, script=()):
    fake = FakeLLM(script)
    return LLM(store, call=fake, model="fake-model", sleep=lambda s: None), fake


@pytest.fixture
def buddy(kb, store, student):
    llm = LLM(store, model="")  # LLM disabled: code fallbacks only
    b = Buddy(kb, store, llm)
    b.start(student)
    return b


def load_event(name):
    with open(DATA_DIR / "events" / name, encoding="utf-8") as f:
        return json.load(f)

"""The only place that talks to an LLM. Retries, JSON repair, cache, token log, fallback.

Why this exists (decisions B3-B8, B12):
- Provider-agnostic through LiteLLM; configured only by env vars LLM_MODEL, LLM_API_KEY,
  LLM_API_BASE (optional), LLM_TIMEOUT. Nothing is hard-coded.
- Free tiers rate-limit (HTTP 429) and time out. We retry those up to 3 times, waiting the
  provider's `retry-after` if it sends one, else 2 -> 4 -> 8 s plus a little jitter.
  Auth errors and bad requests are NOT retried (retrying can't fix them).
- Models return broken JSON. We strip code fences, take the outermost {...}, parse, validate,
  then try ONE repair call, and finally fall back to code. The app never crashes on LLM output.
- Every call is logged with its tokens (from the provider, or estimated and marked so).
- Answers are cached by sha256(model + messages + params): same input -> same output, and re-runs
  cost zero tokens.
- The real call is passed in as a parameter (`call`), so tests use a fake LLM with no network.
"""
import hashlib
import json
import os
import random
import re
import time

import litellm

litellm.drop_params = True  # silently drop params a provider doesn't support (e.g. seed)

RETRYABLE = (litellm.RateLimitError, litellm.Timeout, litellm.APIConnectionError,
             litellm.ServiceUnavailableError, litellm.InternalServerError)
NOT_RETRYABLE = (litellm.AuthenticationError, litellm.BadRequestError, litellm.NotFoundError)
MAX_ATTEMPTS = 3
SEED = 42
MAX_WAIT = 30.0


def litellm_call(model, messages, json_mode, timeout):
    """The real network call. Returns (text, (prompt_tokens, completion_tokens) or None)."""
    kwargs = {"model": model, "messages": messages, "temperature": 0, "seed": SEED, "timeout": timeout,
              "api_key": os.getenv("LLM_API_KEY") or None}
    if os.getenv("LLM_API_BASE"):
        kwargs["api_base"] = os.getenv("LLM_API_BASE")
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    response = litellm.completion(**kwargs)
    text = response.choices[0].message.content or ""
    usage = getattr(response, "usage", None)
    tokens = (usage.prompt_tokens, usage.completion_tokens) if usage and usage.prompt_tokens is not None else None
    return text, tokens


def extract_json(text):
    """Parse a JSON object out of messy model output. Raises ValueError if there is none."""
    cleaned = re.sub(r"```(?:json)?", "", text or "").strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object found")
    data = json.loads(cleaned[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("JSON is not an object")
    return data


def _retry_after(exc):
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None) or {}
    try:
        return min(float(headers.get("retry-after")), MAX_WAIT)
    except (TypeError, ValueError):
        return None


def _estimate_tokens(model, messages, text):
    try:
        prompt = litellm.token_counter(model=model, messages=messages)
        completion = litellm.token_counter(model=model, text=text or "")
    except Exception:
        prompt = sum(len(m["content"]) for m in messages) // 4
        completion = len(text or "") // 4
    return prompt, completion


class LLM:
    def __init__(self, store, call=None, model=None, timeout=None, sleep=time.sleep):
        self.store = store
        self.model = model if model is not None else os.getenv("LLM_MODEL", "")
        self.timeout = timeout or float(os.getenv("LLM_TIMEOUT", "45"))
        self.call = call or litellm_call
        self.sleep = sleep
        self.enabled = bool(self.model)

    def _cache_key(self, messages, json_mode):
        blob = json.dumps({"model": self.model, "messages": messages, "json": json_mode,
                           "temperature": 0, "seed": SEED}, sort_keys=True)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    def _run(self, name, messages, json_mode):
        """One logical call with cache + retries. Returns text, or None if every attempt failed."""
        key = self._cache_key(messages, json_mode)
        cached = self.store.cache_get(key)
        if cached:
            self._log(name, cached["prompt_tokens"], cached["completion_tokens"], False, 0, 0, True, "ok")
            return cached["response"]

        start = time.monotonic()
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                text, tokens = self.call(self.model, messages, json_mode, self.timeout)
            except NOT_RETRYABLE as e:
                self._log(name, 0, 0, False, start, attempt, False, f"error:{type(e).__name__}")
                return None
            except RETRYABLE as e:
                if attempt == MAX_ATTEMPTS:
                    self._log(name, 0, 0, False, start, attempt, False, f"error:{type(e).__name__}")
                    return None
                wait = _retry_after(e) or (2 ** attempt + random.uniform(0, 0.5))
                self.sleep(wait)
                continue
            except Exception as e:  # anything unexpected: never crash the buddy
                self._log(name, 0, 0, False, start, attempt, False, f"error:{type(e).__name__}")
                return None
            estimated = tokens is None
            prompt_t, completion_t = tokens if tokens else _estimate_tokens(self.model, messages, text)
            self._log(name, prompt_t, completion_t, estimated, start, attempt, False, "ok")
            if text:
                self.store.cache_put(key, text, prompt_t, completion_t)
            return text
        return None

    def _log(self, name, prompt_t, completion_t, estimated, start, attempts, cache_hit, outcome):
        latency = int((time.monotonic() - start) * 1000) if start else 0
        self.store.log_llm_call({"name": name, "model": self.model, "prompt_tokens": prompt_t,
                                 "completion_tokens": completion_t, "estimated": estimated, "latency_ms": latency,
                                 "attempts": attempts, "cache_hit": cache_hit, "outcome": outcome})

    def json(self, name, messages, validate, fallback):
        """Ask for JSON. validate(data) returns a list of problems. Returns (data, source)."""
        if not self.enabled:
            return fallback(), "fallback"
        text = self._run(name, messages, json_mode=True)
        if text is None:
            return fallback(), "fallback"
        problems = None
        try:
            data = extract_json(text)
            problems = validate(data)
            if not problems:
                return data, "llm"
        except (ValueError, json.JSONDecodeError) as e:
            problems = [str(e)]
        repair = messages + [{"role": "assistant", "content": text},
                             {"role": "user", "content": "That was not valid. Problems: " + "; ".join(problems)
                              + ". Reply with ONLY the corrected JSON object."}]
        text = self._run(name + "_repair", repair, json_mode=True)
        try:
            data = extract_json(text)
            if not validate(data):
                return data, "llm_repaired"
        except (ValueError, json.JSONDecodeError, TypeError):
            pass
        return fallback(), "fallback"

    def text(self, name, messages, fallback, check=None):
        """Ask for plain text. check(text) -> True if acceptable. Returns (text, source)."""
        if not self.enabled:
            return fallback(), "fallback"
        text = self._run(name, messages, json_mode=False)
        if not text or not text.strip() or (check and not check(text)):
            return fallback(), "fallback"
        return text.strip(), "llm"

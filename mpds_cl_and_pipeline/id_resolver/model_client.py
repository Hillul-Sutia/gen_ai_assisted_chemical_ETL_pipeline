"""Standard-library HTTP transport; the model runs outside the chemistry env."""

import json
import math
import os
import re
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


class ModelHTTPError(RuntimeError):
    """HTTP failure with a bounded, sanitized diagnostic safe for pipeline logs."""


def http_diagnostic(error, key):
    hints = {
        400: "Check the model name and request compatibility.",
        401: "Check MODEL_API_KEY; the credential was rejected.",
        403: "Check provider/model permissions and access restrictions.",
        404: "Check MODEL_API_BASE and MODEL_NAME.",
        429: "Provider rate limit or quota reached; check usage and retry later.",
    }
    detail = ""
    try:
        # Never print raw bodies: proxy HTML and headers may contain credentials.
        body = json.loads(error.read(16_384))
        provider_error = body.get("error") if isinstance(body, dict) else None
        message = provider_error.get("message") if isinstance(provider_error, dict) else provider_error
        if isinstance(message, str):
            if key:
                message = message.replace(key, "[REDACTED]")
            message = re.sub(r"(?i)\b(?:gsk_|sk-)[a-z0-9_-]+", "[REDACTED]", message)
            message = re.sub(r"(?i)bearer\s+\S+", "Bearer [REDACTED]", message)
            detail = " ".join(message.split())[:500]
    except Exception:
        pass
    finally:
        error.close()
    text = "Model API HTTP {}. {}".format(
        error.code, hints.get(error.code, "Check provider availability and API configuration."))
    return text + (" Provider message: " + detail if detail else "")


def chat(messages, schema):
    """Return model text using Ollama or an OpenAI-compatible chat endpoint.

    Raises on invalid configuration or failed requests; the resolver converts
    these to an unavailable result. No retries or cross-provider fallbacks.
    """
    backend = os.getenv("MODEL_BACKEND", "disabled").strip().lower()
    if backend not in {"ollama", "openai"}:
        raise ValueError("MODEL_BACKEND must be ollama or openai")
    model = os.getenv("MODEL_NAME", "").strip()
    if not model:
        raise ValueError("MODEL_NAME is required")
    timeout = float(os.getenv("MODEL_TIMEOUT", "120"))
    if not math.isfinite(timeout) or not 0 < timeout <= 600:
        raise ValueError("MODEL_TIMEOUT must be greater than 0 and at most 600")
    default = "http://localhost:11434" if backend == "ollama" else "https://api.openai.com/v1"
    base = os.getenv("MODEL_API_BASE", "").strip().rstrip("/") or default
    url = urlsplit(base)
    if (url.scheme not in {"http", "https"} or not url.hostname
            or url.username or url.password or url.query or url.fragment):
        raise ValueError("Invalid MODEL_API_BASE")
    payload = {"model": model, "messages": messages, "stream": False}
    if backend == "ollama":
        payload.update(format=schema, options={"temperature": 0})
        endpoint = base + "/api/chat"
    else:
        # Prompt-only JSON for compatibility with servers lacking schema support.
        endpoint = base + "/chat/completions"
    headers = {
        "Content-Type": "application/json",
        'Accept': "application/json",
        "User-Agent": "mpds-cl-pipeline/1.0",
    }

    key = os.getenv("MODEL_API_KEY", "").strip()
    if key:
        headers["Authorization"] = "Bearer " + key
    request = Request(endpoint, data=json.dumps(payload).encode("utf-8"),
                      headers=headers, method="POST")
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read(1_000_001)
    except HTTPError as exc:
        raise ModelHTTPError(http_diagnostic(exc, key)) from None
    if len(raw) > 1_000_000:
        raise ValueError("Model response too large")
    envelope = json.loads(raw)
    if backend == "ollama":
        content = envelope["message"]["content"]
    else:
        content = envelope["choices"][0]["message"]["content"]
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Empty model response")
    return content

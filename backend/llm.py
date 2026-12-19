"""
OpenAI-compatible LLM client for the credit-analyst chat.

Uses the Inception Labs `mercury-3` model (same endpoint the data-analyzer
project uses). The key is read from INCEPTION_API_KEY in a local .env file.

All calls are bounded by a hard timeout and retried with exponential backoff
so a hung endpoint can't block the request.
"""
import os
import time
from functools import lru_cache

# Read a local .env if present (backend/.env) without requiring python-dotenv
def _load_env_file() -> None:
    from pathlib import Path

    p = Path(__file__).resolve().parent / ".env"
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


_load_env_file()

MODEL = "mercury-3"
BASE_URL = "https://api.inceptionlabs.ai/v1"
REQUEST_TIMEOUT_SEC = 60
MAX_RETRIES = 3
BASE_BACKOFF_SEC = 1.0
MAX_BACKOFF_SEC = 8.0


@lru_cache
def _client():
    from openai import OpenAI

    api_key = os.getenv("INCEPTION_API_KEY")
    if not api_key:
        raise RuntimeError(
            "INCEPTION_API_KEY is not set. Create backend/.env with "
            "INCEPTION_API_KEY=sk_... (see the data-analyzer project)."
        )
    return OpenAI(api_key=api_key, base_url=BASE_URL,
                  timeout=REQUEST_TIMEOUT_SEC, max_retries=0)


def ask(prompt: str, system: str | None = None) -> str:
    """Single-turn completion with retry/backoff. Raises on final failure."""
    client = _client()
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    last_exc = None
    for attempt in range(MAX_RETRIES):
        try:
            resp = client.chat.completions.create(
                model=MODEL, messages=messages, temperature=0.2
            )
            return resp.choices[0].message.content or ""
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt < MAX_RETRIES - 1:
                time.sleep(min(MAX_BACKOFF_SEC, BASE_BACKOFF_SEC * (2 ** attempt)))
    raise last_exc


def available() -> bool:
    return bool(os.getenv("INCEPTION_API_KEY"))

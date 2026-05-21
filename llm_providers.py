"""LLM backends + meeting JSON parsing."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import requests

PROVIDERS = ("hooshyar", "groq")


def get_llm_provider() -> str:
    name = os.environ.get("LLM_PROVIDER", "hooshyar").strip().lower()
    if name not in PROVIDERS:
        raise RuntimeError(
            f"LLM_PROVIDER must be one of {PROVIDERS}, got: {name!r}"
        )
    return name


def _post_chat(
    url: str,
    *,
    headers: dict[str, str],
    model: str,
    messages: list[dict[str, str]],
    timeout: float,
    verify_ssl: bool = True,
    **extra: Any,
) -> str:
    payload: dict[str, Any] = {"model": model, "messages": messages, **extra}
    try:
        response = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=timeout,
            verify=verify_ssl,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"Cannot reach LLM at {url}: {exc}") from exc

    if not response.ok:
        raise RuntimeError(
            f"LLM error {response.status_code} for {url}: {response.text[:500]}"
        )

    data = response.json()
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"Unexpected LLM response: {data}") from exc


def _chat_url(base: str) -> str:
    base = base.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return f"{base}/chat/completions"


# --- Hooshyar


def _hooshyar_config() -> dict[str, Any]:
    token = os.environ.get("GPT_API_TOKEN") or os.environ.get("OPENAI_API_KEY")
    if not token:
        raise RuntimeError("Hooshyar: set GPT_API_TOKEN in .env")

    header_name = os.environ.get("GPT_AUTH_HEADER", "Authorization")
    prefix = os.environ.get("GPT_AUTH_PREFIX", "Bearer").strip()
    value = f"{prefix} {token}".strip() if prefix else token

    headers = {"Content-Type": "application/json", header_name: value}
    extra_hdr = os.environ.get("GPT_EXTRA_HEADERS", "").strip()
    if extra_hdr:
        headers.update(json.loads(extra_hdr))

    base = os.environ.get(
        "GPT_API_BASE_URL"
    )
    url = os.environ.get("GPT_CHAT_URL", "").strip() or _chat_url(base)
    model = os.environ.get("GPT_MODEL")
    verify = os.environ.get("GPT_SSL_VERIFY", "true").lower() not in (
        "0",
        "false",
        "no",
    )
    timeout = float(os.environ.get("GPT_TIMEOUT", "120"))
    return {"url": url, "headers": headers, "model": model, "timeout": timeout, "verify": verify}


def chat_hooshyar(messages: list[dict[str, str]], **extra: Any) -> str:
    cfg = _hooshyar_config()
    return _post_chat(
        cfg["url"],
        headers=cfg["headers"],
        model=cfg["model"],
        messages=messages,
        timeout=cfg["timeout"],
        verify_ssl=cfg["verify"],
        **extra,
    )

# --- Groq 

def _groq_config() -> dict[str, Any]:
    token = os.environ.get("GROQ_API_KEY", "").strip()
    if not token:
        raise RuntimeError(
            "Groq: set GROQ_API_KEY in .env (free at https://console.groq.com)"
        )

    base = os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
    model = os.environ.get("GROQ_MODEL", "llama-3.1-8b-instant")
    timeout = float(os.environ.get("GROQ_TIMEOUT", "120"))
    return {
        "url": _chat_url(base),
        "headers": {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
        "model": model,
        "timeout": timeout,
        "verify": True,
    }


def chat_groq(messages: list[dict[str, str]], **extra: Any) -> str:
    cfg = _groq_config()
    return _post_chat(
        cfg["url"],
        headers=cfg["headers"],
        model=cfg["model"],
        messages=messages,
        timeout=cfg["timeout"],
        verify_ssl=cfg["verify"],
        **extra,
    )


def chat_completion(messages: list[dict[str, str]], **extra: Any) -> str:
    provider = get_llm_provider()
    if provider == "hooshyar":
        return chat_hooshyar(messages, **extra)
    return chat_groq(messages, **extra)


def describe_active_provider() -> str:
    p = get_llm_provider()
    if p == "hooshyar":
        c = _hooshyar_config()
        return f"hooshyar | {c['url']} | model={c['model']}"
    c = _groq_config()
    return f"groq (free cloud) | {c['url']} | model={c['model']}"


def _parse_json(text: str) -> dict[str, Any]:
    text = text.strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text, re.I)
    if m:
        text = m.group(1).strip()
    dec = json.JSONDecoder()
    for i in range(len(text)):
        s = text.find("{", i)
        if s < 0:
            break
        try:
            obj, _ = dec.raw_decode(text, s)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            continue
    raise ValueError(f"Invalid JSON from LLM: {text[:300]!r}")


def _meeting_system_prompt(now: datetime, tz: str) -> str:
    """All date logic lives in the prompt — LLM must compute real calendar dates."""
    return f"""You extract calendar meeting details into one JSON object.

REFERENCE (use for all date math):
- Right now: {now.strftime("%A, %Y-%m-%d %H:%M")} in {tz}
- timezone field must be: {tz}

DATE RULES — you must apply these yourself (no shortcuts):
1. Never use today's date ({now.date()}) unless the user explicitly says "today".
2. "tomorrow" = the calendar day after today.
3. "next Saturday", "Saturday", or any weekday name = the soonest that weekday strictly after today (if today is that weekday, use the same weekday next week).
4. "next week" = a day in the week after the current week, unless a specific weekday is named.
5. If only a time is given (e.g. "at 2pm") with no day, ask in missing_info — do not assume today.
6. If duration is given (e.g. "30 min", "1 hour") without end time, compute end_datetime from start.
7. start_datetime and end_datetime must be ISO local strings like 2026-05-24T14:00:00 (no +offset).

OUTPUT fields:
subject, body, start_datetime, end_datetime, timezone, location, attendee_emails (array),
is_online (bool), missing_info (array — use [] only when subject, start, end, timezone are certain).

Return JSON only. No markdown. No text outside the JSON object."""


def parse_meeting(user_text: str) -> dict[str, Any]:
    tz = os.environ.get("DEFAULT_TIMEZONE", "Asia/Tehran")
    now = datetime.now(ZoneInfo(tz))
    system = _meeting_system_prompt(now, tz)
    extra: dict[str, Any] = {"temperature": 0}
    if get_llm_provider() in ("hooshyar", "groq"):
        extra["response_format"] = {"type": "json_object"}
    try:
        raw = chat_completion(
            [{"role": "system", "content": system}, {"role": "user", "content": user_text}],
            **extra,
        )
    except RuntimeError:
        extra.pop("response_format", None)
        raw = chat_completion(
            [{"role": "system", "content": system}, {"role": "user", "content": user_text}],
            **extra,
        )
    return _parse_json(raw or "")

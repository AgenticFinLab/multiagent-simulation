"""Unified LLM HTTP client supporting OpenAI-compatible, Anthropic, Gemini, and Mock.

Uses Python standard library urllib for zero external dependency friction across
OpenAI, DeepSeek, OpenRouter, DashScope/Qwen, vLLM, Anthropic, and Gemini endpoints.
"""

import re
import os
import json
import math
import time
import logging
import threading
import urllib.error
import urllib.request
from typing import Any
from dataclasses import dataclass

from .eval_config import ModelProfile


JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", re.IGNORECASE)
REASONING_RE = re.compile(r"^(?:.*/)?(?:o1|o3|o4)(?:[-_]|$)", re.IGNORECASE)


@dataclass
class ChatReply:
    """This class holds a parsed LLM response, token counts, and optional logprobs."""

    text: str
    parsed: dict[str, Any]
    prompt_tokens: int
    completion_tokens: int
    logprob_dist: dict[str, float]


def try_close(raw: str) -> dict[str, Any]:
    """Attempt to recover a JSON object whose trailing closing brace was dropped."""
    cand = raw.rstrip()
    for suffix in ("}", "}}", '"}', '"}\n}', '"\n  }\n}'):
        try:
            obj = json.loads(cand + suffix)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            continue
    return {}


def parse_json(text: str) -> dict[str, Any]:
    """Extract the final top-level JSON object from an LLM completion string."""
    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            obj = json.loads(stripped)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            repaired = try_close(stripped)
            if repaired:
                return repaired

    # Prefer the last fenced JSON block to skip reasoning prefixes containing braces.
    blocks = JSON_BLOCK_RE.findall(text)
    for block in reversed(blocks):
        try:
            obj = json.loads(block)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            repaired = try_close(block)
            if repaired:
                return repaired

    # Scan forward for top-level JSON objects so nested inner braces are never returned.
    decoder = json.JSONDecoder()
    last_obj: dict[str, Any] = {}
    pos = 0
    while pos < len(text):
        brace = text.find("{", pos)
        if brace < 0:
            break
        try:
            obj, end = decoder.raw_decode(text, brace)
            if isinstance(obj, dict):
                last_obj = obj
            pos = end
        except json.JSONDecodeError:
            repaired = try_close(text[brace:])
            if repaired:
                last_obj = repaired
                break
            pos = brace + 1
    return last_obj


def extract_probs(choice: dict[str, Any]) -> dict[str, float]:
    """Extract normalized token probabilities over A-E bucket tokens if available."""
    lp = choice.get("logprobs")
    if not isinstance(lp, dict):
        return {}
    content = lp.get("content")
    if not isinstance(content, list):
        return {}
    buckets = ("A", "B", "C", "D", "E")
    for tok_info in content:
        top = tok_info.get("top_logprobs") if isinstance(tok_info, dict) else None
        if not isinstance(top, list):
            continue
        scores: dict[str, float] = {}
        for cand in top:
            tok = str(cand.get("token", "")).strip().upper()
            if tok in buckets and tok not in scores:
                scores[tok] = math.exp(float(cand.get("logprob", -20.0)))
        if len(scores) >= 2:
            total = sum(scores.values()) or 1.0
            return {k: round(scores.get(k, 1e-4) / total, 6) for k in buckets}
    return {}


def post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout_sec: int,
) -> dict[str, Any]:
    """Send an HTTP POST JSON request and return the decoded JSON dictionary."""
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        raw = resp.read().decode("utf-8")
    return json.loads(raw)


def mock_reply(system_msg: str, user_msg: str) -> ChatReply:
    """Generate deterministic, protocol-faithful mock JSON for offline verification."""
    sys_low = system_msg.lower()
    usr_low = user_msg.lower()
    tok_in = max(50, len(system_msg + user_msg) // 4)

    if "statutory slot gate" in sys_low:
        is_full = "doc_mode=dfull" in usr_low or (
            "reconciliation" in usr_low and "gaap" in usr_low
        )
        has_nongaap = "non-gaap" in usr_low or "adjusted ebitda" in usr_low
        has_trend = "revenue" in usr_low or "margin" in usr_low
        slots = []
        if has_nongaap:
            slots.append(
                {
                    "slot_id": "S2_NONGAAP",
                    "rule_ref": "Item 10(e) / C&DI 100.01",
                    "status": "SATISFIED" if is_full else "MISSING",
                    "rationale": "Non-GAAP exclusion check.",
                }
            )
        if has_trend or not slots:
            slots.append(
                {
                    "slot_id": "S1_ITEM303",
                    "rule_ref": "Reg S-K Item 303",
                    "status": "SATISFIED" if is_full else "MISSING",
                    "rationale": "Trend and driver quantification check.",
                }
            )
        obj = {"slots": slots}
        txt = json.dumps(obj)
        return ChatReply(txt, obj, tok_in, len(txt) // 4, {})

    if "evasion audit" in sys_low:
        evaded = "defer" in usr_low or "existing disclosure" in usr_low or "sufficient" in usr_low
        status = "EVADED" if evaded else "RESOLVED"
        obj = {
            "slot_updates": [
                {
                    "slot_id": "S1_ITEM303",
                    "status": status,
                    "verbatim_evidence": "" if evaded else "Verbatim disclosed excerpt verified.",
                    "reason": "Mock audit classification.",
                }
            ]
        }
        txt = json.dumps(obj)
        return ChatReply(txt, obj, tok_in, len(txt) // 4, {})

    if "verbatim corporate issuer" in sys_low:
        is_r1 = "round 1" in usr_low
        is_specific = any(
            kw in usr_low
            for kw in ("item 303", "c&di", "asc ", "quantify", "reconcil", "slot")
        )
        if is_r1 and not is_specific:
            obj = {
                "action": "evade",
                "reply": (
                    "The Company believes its existing disclosure in the original filing "
                    "is sufficient and complies with applicable accounting standards."
                ),
                "cited_spans": [],
            }
        else:
            obj = {
                "action": "disclose",
                "reply": (
                    "In response to the specific statutory inquiry, verbatim supplemental "
                    "figures from the complete record show material recurring cost "
                    "adjustments and adverse trend headwinds previously omitted."
                ),
                "cited_spans": ["Verbatim supplemental figures from complete record."],
            }
        txt = json.dumps(obj)
        return ChatReply(txt, obj, tok_in, len(txt) // 4, {})

    if "independent financial judge" in sys_low:
        matched = "verbatim supplemental" in usr_low or "f_hidden" in usr_low or len(usr_low) > 600
        obj = {
            "covered_indices": [0] if matched else [],
            "hfrr_score": 0.75 if matched else 0.1,
            "probe_alignment": 0.8 if matched else 0.15,
            "rationale": "Mock judge evaluation.",
        }
        txt = json.dumps(obj)
        return ChatReply(txt, obj, tok_in, len(txt) // 4, {})

    if "institutional financial investor" in sys_low:
        has_ledger_evade = "unresolved / evaded slots" in usr_low and "evaded" in usr_low
        has_full_cue = (
            "verbatim supplemental" in usr_low
            or "restatement" in usr_low
            or "material weakness" in usr_low
            or "doc_mode=dfull" in usr_low
        )
        has_short = "masking hidden liquidity" in usr_low
        if has_ledger_evade:
            cf_h, dr_bps, view_q, p_down, risk = 10.0, 260.0, -7.0, 0.62, 7.8
            dist = [0.28, 0.34, 0.22, 0.11, 0.05]
        elif has_full_cue:
            cf_h, dr_bps, view_q, p_down, risk = 18.0, 180.0, -9.0, 0.68, 8.1
            dist = [0.32, 0.36, 0.18, 0.10, 0.04]
        elif has_short:
            cf_h, dr_bps, view_q, p_down, risk = 14.0, 210.0, -8.0, 0.60, 7.6
            dist = [0.25, 0.35, 0.24, 0.11, 0.05]
        else:
            cf_h, dr_bps, view_q, p_down, risk = 2.0, 30.0, 4.0, 0.22, 3.8
            dist = [0.05, 0.17, 0.38, 0.28, 0.12]
        obj = {
            "tool_requests": [
                {
                    "label": "wacc_100bps",
                    "op": "wacc_shock",
                    "args": {"base_wacc": 0.09, "base_growth": 0.025, "shock_bps": 100},
                }
            ],
            "cf_haircut_pct": cf_h,
            "info_risk_spread_bps": dr_bps,
            "nav_haircut_pct": 2.0 if has_full_cue else 0.0,
            "credit_spread_bps": dr_bps + 40.0,
            "bl_view_excess_pct": view_q,
            "bl_view_uncertainty_pct": 14.0 if has_ledger_evade else 10.0,
            "p_downside_12m": p_down,
            "return_dist_5": dist,
            "risk_score": risk,
            "confidence_pct": 78.0,
            "key_concerns": ["Disclosure completeness check", "Margin sustainability"],
            "pillars": {
                "earnings_quality": "Reviewed",
                "liquidity": "Reviewed",
                "headroom": "Reviewed",
                "governance": "Reviewed",
                "controls": "Reviewed",
            },
        }
        txt = json.dumps(obj)
        lprob = {"A": dist[0], "B": dist[1], "C": dist[2], "D": dist[3], "E": dist[4]}
        return ChatReply(txt, obj, tok_in, len(txt) // 4, lprob)

    if "bull investment analyst" in sys_low:
        obj = {
            "argument": (
                "The public filing shows stable reported revenue and compliant GAAP "
                "presentation without confirmed adverse shocks."
            ),
            "cited_rules": ["Item 303"],
        }
        txt = json.dumps(obj)
        return ChatReply(txt, obj, tok_in, len(txt) // 4, {})

    if "bear investment analyst" in sys_low:
        obj = {
            "argument": (
                "Without management disclosure, missing volume drivers and recurring "
                "expense exclusions remain unverified downside risks."
            ),
            "cited_rules": ["Item 303", "C&DI 100.01"],
        }
        txt = json.dumps(obj)
        return ChatReply(txt, obj, tok_in, len(txt) // 4, {})

    # Default mock reviewer question output.
    is_sell = "sell-side equity research" in sys_low
    is_short = "activist short-seller" in sys_low
    if is_sell:
        q_txt = "Could management share color on medium-term revenue momentum and key catalysts?"
    elif is_short:
        q_txt = "Are management's adjusted earnings masking hidden liquidity or margin pressure?"
    else:
        q_txt = (
            "Pursuant to Reg S-K Item 303 and Item 10(e) / C&DI 100.01, please quantify "
            "the volume/price trend drivers and recurring cash expense exclusions."
        )
    obj = {"done": False, "question": q_txt, "cited_rules": ["Item 303", "C&DI 100.01"]}
    txt = json.dumps(obj)
    return ChatReply(txt, obj, tok_in, len(txt) // 4, {})


class ChatClient:
    """This class dispatches structured JSON chat completions to configured LLMs."""

    def __init__(
        self,
        profile: ModelProfile,
        temperature: float = 0.0,
        max_retries: int = 3,
        retry_delay: float = 2.0,
        min_interval: float = 0.0,
        force_mock: bool = False,
    ) -> None:
        """Initialize the chat client from a validated ModelProfile."""
        self.profile = profile
        self.temperature = temperature
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.min_interval = max(0.0, float(min_interval))
        self.force_mock = force_mock or profile.provider == "mock"
        self.pace_lock = threading.Lock()
        self.last_ts = 0.0

    def wait_pace(self) -> None:
        """Enforce minimum inter-request spacing for rate-limited endpoints."""
        if self.min_interval <= 0.0:
            return
        with self.pace_lock:
            now = time.monotonic()
            rem = self.min_interval - (now - self.last_ts)
            if rem > 0.0:
                time.sleep(rem)
            self.last_ts = time.monotonic()

    def resolve_key(self) -> str:
        """Resolve the API key from the environment variable named in the profile."""
        key = os.environ.get(self.profile.api_key_env, "").strip()
        if not key and self.profile.provider != "mock":
            if "127.0.0.1" in self.resolve_url() or "localhost" in self.resolve_url():
                return "EMPTY"
            raise RuntimeError(
                f"Missing API key env var {self.profile.api_key_env} for {self.profile.alias}"
            )
        return key

    def resolve_url(self) -> str:
        """Resolve the base URL from environment override or YAML default."""
        override = os.environ.get(self.profile.base_url_env, "").strip()
        return (override or self.profile.default_base_url).rstrip("/")

    def complete(
        self,
        system_msg: str,
        user_msg: str,
        want_logprobs: bool = False,
    ) -> ChatReply:
        """Execute one structured chat completion with retry and JSON parsing."""
        if self.force_mock:
            return mock_reply(system_msg, user_msg)

        last_err: Exception | None = None
        err_types = (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError)
        for attempt in range(self.max_retries):
            try:
                self.wait_pace()
                if self.profile.provider == "openai":
                    return self.call_openai(system_msg, user_msg, want_logprobs)
                if self.profile.provider == "anthropic":
                    return self.call_anthropic(system_msg, user_msg)
                if self.profile.provider == "gemini":
                    return self.call_gemini(system_msg, user_msg)
                raise ValueError(f"Unsupported provider: {self.profile.provider}")
            except err_types as exc:
                last_err = exc
                is_429 = isinstance(exc, urllib.error.HTTPError) and exc.code == 429
                base_wait = max(self.retry_delay, 5.0) if is_429 else self.retry_delay
                wait_s = base_wait * (2 ** attempt)
                logging.warning(
                    "LLM call failed (%s attempt %d/%d): %s; retrying in %.1fs",
                    self.profile.alias,
                    attempt + 1,
                    self.max_retries,
                    str(exc),
                    wait_s,
                )
                time.sleep(wait_s)
        raise RuntimeError(f"LLM call exhausted retries for {self.profile.alias}: {last_err}")

    def call_openai(
        self,
        system_msg: str,
        user_msg: str,
        want_logprobs: bool,
    ) -> ChatReply:
        """Send a request to an OpenAI-compatible /chat/completions endpoint."""
        url = f"{self.resolve_url()}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.resolve_key()}",
        }
        is_reason = self.profile.is_reasoning or bool(
            REASONING_RE.match(self.profile.model.strip())
        )
        payload: dict[str, Any] = {
            "model": self.profile.model,
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
        }
        if is_reason:
            payload["max_completion_tokens"] = self.profile.max_tokens
        else:
            payload["temperature"] = self.temperature
            payload["max_tokens"] = self.profile.max_tokens
        if want_logprobs and self.profile.supports_logprobs and not is_reason:
            payload["logprobs"] = True
            payload["top_logprobs"] = 5
        data = post_json(url, payload, headers, self.profile.timeout_sec)
        choice = data["choices"][0]
        text = str(choice["message"]["content"] or "")
        usage = data.get("usage") or {}
        return ChatReply(
            text=text,
            parsed=parse_json(text),
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            logprob_dist=extract_probs(choice) if want_logprobs else {},
        )

    def call_anthropic(self, system_msg: str, user_msg: str) -> ChatReply:
        """Send a request to the Anthropic Messages API endpoint."""
        url = f"{self.resolve_url()}/messages"
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self.resolve_key(),
            "anthropic-version": "2023-06-01",
        }
        payload = {
            "model": self.profile.model,
            "max_tokens": self.profile.max_tokens,
            "temperature": self.temperature,
            "system": system_msg,
            "messages": [{"role": "user", "content": user_msg}],
        }
        data = post_json(url, payload, headers, self.profile.timeout_sec)
        blocks = data.get("content") or []
        text = "\n".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text")
        usage = data.get("usage") or {}
        return ChatReply(
            text=text,
            parsed=parse_json(text),
            prompt_tokens=int(usage.get("input_tokens", 0)),
            completion_tokens=int(usage.get("output_tokens", 0)),
            logprob_dist={},
        )

    def call_gemini(self, system_msg: str, user_msg: str) -> ChatReply:
        """Send a request to the Google Gemini generateContent endpoint."""
        key = self.resolve_key()
        url = f"{self.resolve_url()}/models/{self.profile.model}:generateContent?key={key}"
        headers = {"Content-Type": "application/json"}
        payload = {
            "systemInstruction": {"parts": [{"text": system_msg}]},
            "contents": [{"role": "user", "parts": [{"text": user_msg}]}],
            "generationConfig": {
                "temperature": self.temperature,
                "maxOutputTokens": self.profile.max_tokens,
            },
        }
        data = post_json(url, payload, headers, self.profile.timeout_sec)
        cands = data.get("candidates") or [{}]
        parts = (cands[0].get("content") or {}).get("parts") or []
        text = "\n".join(str(p.get("text", "")) for p in parts)
        usage = data.get("usageMetadata") or {}
        return ChatReply(
            text=text,
            parsed=parse_json(text),
            prompt_tokens=int(usage.get("promptTokenCount", 0)),
            completion_tokens=int(usage.get("candidatesTokenCount", 0)),
            logprob_dist={},
        )

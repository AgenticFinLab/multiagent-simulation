"""Unified LLM HTTP client supporting OpenAI-compatible, Anthropic, Gemini, and Mock.

Supports streaming SSE Chain-of-Thought look-ahead guardrails with mid-stream abort
and anti-repeat temperature jitter across OpenRouter, OpenAI, Anthropic, and Gemini.
"""

import re
import os
import json
import math
import time
import random
import logging
import threading
import contextlib
import urllib.error
from typing import Any, Iterator
from dataclasses import dataclass

import requests

from .mock_llm import build_mock
from .eval_config import ModelProfile
from .cot_guard import CotAbort, CotGuard, EpisodeGuard, retry_note, stream_sse, get_session


JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", re.IGNORECASE)
REASONING_RE = re.compile(r"^(?:.*/)?(?:o1|o3|o4)(?:[-_]|$)", re.IGNORECASE)
TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")
BARE_TOKEN_RE = re.compile(r"(:\s*)(20[XY]\d|[A-Za-z]+_\d+)(?=\s*[,}\]])")
PLUS_NUM_RE = re.compile(r"(:\s*)\+(\d)")
ROOT_KEYS = frozenset(
    (
        "tool_requests", "cf_haircut_pct", "bl_view_excess_pct",
        "info_risk_spread_bps", "return_dist_5", "slots", "slot_updates",
        "question", "done", "notes", "argument", "action", "reply",
        "hfrr_score", "covered_indices", "atomic_question",
        "has_independent_gap", "has_novel_fact", "stance", "ok",
        "topic_phrase", "items", "answers", "unresolved_gap",
        "repricing_probs", "repricing_score", "primary_channel",
        "hypotheses", "materiality_tier", "valuation_channel",
        "escalation_question", "has_followup_gap", "followup_question",
    )
)


@dataclass
class ChatReply:
    """This class holds a parsed LLM response, token counts, and optional reasoning."""

    text: str
    parsed: dict[str, Any]
    prompt_tokens: int
    completion_tokens: int
    logprob_dist: dict[str, float]
    reasoning: str = ""


def try_close(raw: str) -> dict[str, Any]:
    """Attempt to recover a JSON object with trailing commas, bare tokens, or dropped braces."""
    cand = TRAILING_COMMA_RE.sub(r"\1", raw.rstrip())
    cand = BARE_TOKEN_RE.sub(r'\1"\2"', PLUS_NUM_RE.sub(r"\1\2", cand))
    for suffix in ("", "}", "}}", '"}', '"}\n}', '"\n  }\n}'):
        try:
            obj = json.loads(cand + suffix, strict=False)
            if isinstance(obj, dict) and (obj.keys() & ROOT_KEYS):
                return obj
        except json.JSONDecodeError:
            continue
    return {}


def parse_json(text: str) -> dict[str, Any]:
    """Extract the final root-schema JSON object from an LLM completion string."""
    cleaned = TRAILING_COMMA_RE.sub(r"\1", text.strip())
    if cleaned.startswith("{"):
        try:
            obj = json.loads(cleaned, strict=False)
            if isinstance(obj, dict) and (obj.keys() & ROOT_KEYS):
                return obj
        except json.JSONDecodeError:
            repaired = try_close(cleaned)
            if repaired:
                return repaired

    # Prefer the last fenced JSON block containing at least one root schema key.
    blocks = JSON_BLOCK_RE.findall(cleaned)
    for block in reversed(blocks):
        try:
            obj = json.loads(block, strict=False)
            if isinstance(obj, dict) and (obj.keys() & ROOT_KEYS):
                return obj
        except json.JSONDecodeError:
            repaired = try_close(block)
            if repaired:
                return repaired

    # Scan forward for root-schema JSON objects so inner sub-dicts are never returned.
    decoder = json.JSONDecoder(strict=False)
    last_root: dict[str, Any] = {}
    pos = 0
    while pos < len(cleaned):
        brace = cleaned.find("{", pos)
        if brace < 0:
            break
        try:
            obj, end = decoder.raw_decode(cleaned, brace)
            if isinstance(obj, dict) and (obj.keys() & ROOT_KEYS):
                last_root = obj
                pos = end
                continue
            pos = brace + 1
        except json.JSONDecodeError:
            repaired = try_close(cleaned[brace:])
            if repaired:
                last_root = repaired
                break
            pos = brace + 1
    return last_root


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
    """Send an HTTP POST JSON request via persistent Keep-Alive connection pool."""
    resp = get_session().post(
        url, json=payload, headers=headers, timeout=(15, timeout_sec)
    )
    resp.raise_for_status()
    return resp.json()


def mock_reply(system_msg: str, user_msg: str) -> ChatReply:
    """Generate deterministic, protocol-faithful mock JSON for offline verification."""
    txt, obj, tok_in, tok_out, lprob = build_mock(system_msg, user_msg)
    return ChatReply(txt, obj, tok_in, tok_out, lprob)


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
        cot_guard: CotGuard | None = None,
        max_cot_retries: int = 3,
    ) -> None:
        """Initialize the chat client from a validated ModelProfile and optional guard."""
        self.profile = profile
        self.temperature = temperature
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.min_interval = max(0.0, float(min_interval))
        self.force_mock = force_mock or profile.provider == "mock"
        self.cot_guard = cot_guard
        self.max_cot_retries = max(0, int(max_cot_retries))
        self.pace_lock = threading.Lock()
        self.last_ts = 0.0
        self.ctx = threading.local()

    @contextlib.contextmanager
    def bind_issue(self, eval_id: str) -> Iterator[EpisodeGuard]:
        """Bind an active eval_id to thread-local storage for episode CoT auditing."""
        ep = EpisodeGuard(eval_id=eval_id)
        self.ctx.episode = ep
        try:
            yield ep
        finally:
            self.ctx.episode = None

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
        """Execute one structured chat completion with CoT look-ahead kill and retry."""
        if self.force_mock:
            return mock_reply(system_msg, user_msg)

        ep: EpisodeGuard | None = getattr(self.ctx, "episode", None)
        eval_id = ep.eval_id if ep is not None else ""
        cot_limit = self.max_cot_retries if self.cot_guard is not None else 0
        last_hit = ""
        err_types = (
            requests.RequestException,
            urllib.error.URLError,
            urllib.error.HTTPError,
            TimeoutError,
            ValueError,
        )

        for cot_try in range(cot_limit + 1):
            cur_usr = (
                user_msg + retry_note(cot_try, last_hit) if cot_try > 0 else user_msg
            )
            cur_temp = (
                min(0.6, max(self.temperature, 0.05 + 0.15 * cot_try))
                if cot_try > 0
                else self.temperature
            )
            allow_abort = cot_try < cot_limit
            last_err: Exception | None = None

            try:
                rep: ChatReply | None = None
                for attempt in range(self.max_retries):
                    att_temp = (
                        min(0.65, cur_temp + 0.18 * attempt)
                        if attempt > 0
                        else cur_temp
                    )
                    try:
                        self.wait_pace()
                        if self.profile.provider == "openai":
                            cand = self.call_openai(
                                system_msg,
                                cur_usr,
                                want_logprobs,
                                temp_override=att_temp,
                                eval_id=eval_id,
                                allow_abort=allow_abort,
                            )
                        elif self.profile.provider == "anthropic":
                            cand = self.call_anthropic(system_msg, cur_usr, att_temp)
                        elif self.profile.provider == "gemini":
                            cand = self.call_gemini(system_msg, cur_usr, att_temp)
                        else:
                            raise ValueError(
                                f"Unsupported provider: {self.profile.provider}"
                            )
                        if not cand.parsed:
                            raise ValueError("Empty or unparseable JSON completion")
                        rep = cand
                        break
                    except err_types as exc:
                        last_err = exc
                        req_429 = (
                            isinstance(exc, requests.HTTPError)
                            and exc.response is not None
                            and exc.response.status_code == 429
                        )
                        url_429 = (
                            isinstance(exc, urllib.error.HTTPError) and exc.code == 429
                        )
                        is_429 = req_429 or url_429
                        base_wait = max(self.retry_delay, 4.0) if is_429 else self.retry_delay
                        jitter = random.uniform(0.5, 4.0) if is_429 else 0.0
                        wait_s = min(25.0, base_wait * (2 ** attempt)) + jitter
                        logging.warning(
                            "LLM call failed (%s attempt %d/%d): %s; retrying in %.1fs",
                            self.profile.alias,
                            attempt + 1,
                            self.max_retries,
                            str(exc),
                            wait_s,
                        )
                        time.sleep(wait_s)

                if rep is None:
                    raise RuntimeError(
                        f"LLM call exhausted retries for {self.profile.alias}: {last_err}"
                    )

                if self.cot_guard is not None:
                    full_cot = f"{rep.reasoning}\n{rep.text}"
                    prompt_ref = f"{system_msg}\n{user_msg}"
                    post_hit = self.cot_guard.check_cot(eval_id, full_cot, prompt_ref)
                    if post_hit:
                        if allow_abort:
                            raise CotAbort(
                                post_hit,
                                tok_in=rep.prompt_tokens,
                                tok_out=rep.completion_tokens,
                            )
                        if ep is not None:
                            ep.cot_tainted = True
                            ep.cot_hits.append(f"tainted:{post_hit}")
                return rep
            except CotAbort as abort_exc:
                last_hit = abort_exc.reason
                if ep is not None:
                    ep.cot_retries += 1
                    ep.aborted_tokens += abort_exc.tok_in + abort_exc.tok_out
                    ep.cot_hits.append(abort_exc.reason)
                logging.warning(
                    "CoT guard aborted %s on %s [%s]; rerunning (%d/%d)",
                    self.profile.alias,
                    eval_id or "episode",
                    abort_exc.reason,
                    cot_try + 1,
                    cot_limit,
                )
        raise RuntimeError(f"CoT guard loop failed unexpectedly for {self.profile.alias}")

    def call_openai(
        self,
        system_msg: str,
        user_msg: str,
        want_logprobs: bool,
        temp_override: float | None = None,
        eval_id: str = "",
        allow_abort: bool = True,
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
        temp_val = self.temperature if temp_override is None else temp_override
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
            payload["temperature"] = temp_val
            payload["max_tokens"] = self.profile.max_tokens
        if self.profile.reasoning_effort:
            payload["reasoning"] = {"effort": self.profile.reasoning_effort}
        elif self.profile.reasoning_budget > 0:
            payload["reasoning"] = {"max_tokens": self.profile.reasoning_budget}
        if want_logprobs and self.profile.supports_logprobs and not is_reason:
            payload["logprobs"] = True
            payload["top_logprobs"] = 5

        if self.cot_guard is not None:
            text, r_txt, tok_in, tok_out, lp_ch = stream_sse(
                url=url,
                payload=payload,
                headers=headers,
                timeout_sec=self.profile.timeout_sec,
                guard=self.cot_guard,
                eval_id=eval_id,
                prompt_text=f"{system_msg}\n{user_msg}",
                allow_abort=allow_abort,
            )
            return ChatReply(
                text=text,
                parsed=parse_json(text),
                prompt_tokens=tok_in,
                completion_tokens=tok_out,
                logprob_dist=extract_probs(lp_ch) if want_logprobs else {},
                reasoning=r_txt,
            )

        data = post_json(url, payload, headers, self.profile.timeout_sec)
        choice = data["choices"][0]
        msg = choice["message"]
        text = str(msg.get("content") or "")
        r_txt = str(msg.get("reasoning") or msg.get("reasoning_content") or "")
        usage = data.get("usage") or {}
        return ChatReply(
            text=text,
            parsed=parse_json(text),
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            logprob_dist=extract_probs(choice) if want_logprobs else {},
            reasoning=r_txt,
        )

    def call_anthropic(
        self,
        system_msg: str,
        user_msg: str,
        temp_override: float | None = None,
    ) -> ChatReply:
        """Send a request to the Anthropic Messages API endpoint."""
        url = f"{self.resolve_url()}/messages"
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self.resolve_key(),
            "anthropic-version": "2023-06-01",
        }
        temp_val = self.temperature if temp_override is None else temp_override
        payload = {
            "model": self.profile.model,
            "max_tokens": self.profile.max_tokens,
            "temperature": temp_val,
            "system": system_msg,
            "messages": [{"role": "user", "content": user_msg}],
        }
        data = post_json(url, payload, headers, self.profile.timeout_sec)
        blocks = data.get("content") or []
        text = "\n".join(
            str(b.get("text", "")) for b in blocks if b.get("type") == "text"
        )
        usage = data.get("usage") or {}
        return ChatReply(
            text=text,
            parsed=parse_json(text),
            prompt_tokens=int(usage.get("input_tokens", 0)),
            completion_tokens=int(usage.get("output_tokens", 0)),
            logprob_dist={},
        )

    def call_gemini(
        self,
        system_msg: str,
        user_msg: str,
        temp_override: float | None = None,
    ) -> ChatReply:
        """Send a request to the Google Gemini generateContent endpoint."""
        key = self.resolve_key()
        url = f"{self.resolve_url()}/models/{self.profile.model}:generateContent?key={key}"
        headers = {"Content-Type": "application/json"}
        temp_val = self.temperature if temp_override is None else temp_override
        payload = {
            "systemInstruction": {"parts": [{"text": system_msg}]},
            "contents": [{"role": "user", "parts": [{"text": user_msg}]}],
            "generationConfig": {
                "temperature": temp_val,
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

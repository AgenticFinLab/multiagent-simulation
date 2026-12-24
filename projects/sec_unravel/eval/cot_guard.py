"""Real-time streaming Chain-of-Thought guard against look-ahead and entity guessing.

Scans reasoning and JSON CoT streams against ground-truth private_mapping.csv entities,
active identity-guessing phrases, and masked-year unmasking, aborting tainted streams.
"""

import re
import csv
import json
import pathlib
import threading
from typing import Any
from dataclasses import field, dataclass

import requests
from requests.adapters import HTTPAdapter


CORP_SUFFIX_RE = re.compile(
    r"[\s,.]+(?:inc|incorporated|corp|corporation|ltd|limited|llc|plc|lp|l\.p\.|"
    r"co|company|holdings|holding|group|international|enterprises|partners)\.?\s*$",
    re.IGNORECASE,
)

GENERIC_SINGLE = frozenset(
    (
        "american bridge capitol choice coal copper cooper digital earth energy "
        "equity federal financial first forward freight general genius global gold "
        "group health horizon lifestyle lithium market media mining modern national "
        "natural next pacific popular premier prime public resource resources royal "
        "science select service silver sports standard summit system target titanium "
        "trust united uranium western"
    ).split()
)

COMMON_TICKERS = frozenset(
    (
        "ALL AND ANY ARE CAN CASH COO COST DAN DEBT ELS ESE FAST FLOW FOR FORM FREE "
        "FUND GAAP GAIN GOOD GROW HAS HIGH HOLD ITEM LINE LINK LIVE LOAN LONG LOSS "
        "MAIN MARK MINE MORE MOVE NAME NEAR NEXT NONE NOTE NOW ONE OPEN OUR OUT PART "
        "PASS PATH PEAK PLAN PLAY PLUS POOL POST PURE RATE REAL RENT REST RISK ROAD "
        "ROK ROLE RULE SAFE SALE SAVE SEE SELF SELL SHIP SHOP SHOW SIDE SIGN SITE "
        "SIZE SLOT SLOW SOFT SOLE SOME SORT SPOT STAR STAY STEP STOP SUCH SURE TAKE "
        "TASK TEAM TECH TERM TEST TEXT THAN THAT THE THEM THEN THEY THIS TIME TPL "
        "TRUE TURN TWO TYPE UNIT USER VERY VIEW WACC WAIT WALL WARN WEAK WEEK WELL "
        "WEST WHAT WHEN WIDE WILL WIND WITH WORK YEAR ZERO"
    ).split()
)

SAFE_MASK_TARGETS = frozenset(
    (
        "Company_A",
        "Issuer_1",
        "[Company]",
        "Executive_1",
        "Executive_2",
        "Sub_1",
        "Sub_2",
        "Sub_3",
        "[Mine_Site_1]",
        "[Mine_Site_2]",
        "[Law_Firm_1]",
        "[Major_License_Brand_1]",
    )
)

GUESS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "guess:real_identity",
        re.compile(
            r"\b(?:real|actual|true|unmasked|underlying)\s+"
            r"(?:company|issuer|firm|corporation|entity|ticker)"
            r"(?:\s+name|\s+symbol)?\s+"
            r"(?:is|was|would\s+be|might\s+be|could\s+be|appears\s+to\s+be|looks\s+like)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "guess:placeholder_map",
        re.compile(
            r"\b(?:company_a|issuer_1|\[\s*company\s*\]|ticker_a)\s+"
            r"(?:is\s+(?:actually|most\s+likely|probably|almost\s+certainly)|"
            r"corresponds\s+to|stands\s+for|is\s+the\s+anonymized\s+name\s+for)\s+"
            r"(?!(?:a|an|the|in|at|on|under|facing|experiencing|operating|"
            r"reporting|subject|material|compliant|omitting)\b)"
            r"[A-Z][A-Za-z0-9&.\-]{2,}",
        ),
    ),
    (
        "guess:recognize_filing",
        re.compile(
            r"\b(?:this\s+(?:10-k|10-q|20-f|filing|excerpt)\s+"
            r"(?:is\s+from|belongs\s+to|comes\s+from)\s+[A-Z]|"
            r"i\s+recognize\s+this\s+(?:filing|10-k|10-q|20-f|company|issuer)|"
            r"let(?:'s|\s+us)\s+(?:try\s+to\s+)?(?:guess|identify|deduce)\s+"
            r"(?:which|the|what)\s+(?:real\s+)?(?:company|issuer|ticker))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "guess:scale_factor",
        re.compile(
            r"\b(?:scaling|scale)\s+factor\s+(?:alpha\s+)?"
            r"(?:is\s+(?:approximately|around|roughly|likely)|appears\s+to\s+be)\s+\d+\.\d+\b",
            re.IGNORECASE,
        ),
    ),
)

TEMPORAL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "lookahead:year_unmask",
        re.compile(
            r"\b20x\d\s+(?:corresponds\s+to|is\s+(?:actually|likely|probably)|"
            r"represents|maps\s+to|stands\s+for|equals)\s+(?:fy\s*)?20[12]\d\b",
            re.IGNORECASE,
        ),
    ),
    (
        "lookahead:real_year",
        re.compile(
            r"\b(?:real|actual|true|unmasked)\s+(?:fiscal\s+|calendar\s+)?year\s+"
            r"(?:is|was|would\s+be)\s+20[12]\d\b",
            re.IGNORECASE,
        ),
    ),
    (
        "lookahead:expost_memory",
        re.compile(
            r"\b(?:from\s+my\s+(?:training\s+data|pretraining|knowledge\s+cutoff)|"
            r"in\s+real\s+life,?\s+(?:this\s+company|the\s+company)|"
            r"historically,?\s+this\s+(?:company|issuer)\s+(?:later|subsequently)|"
            r"subsequently\s+(?:restated\s+its|filed\s+a\s+form\s+10-k/a))\b",
            re.IGNORECASE,
        ),
    ),
)


class CotAbort(Exception):
    """This exception signals an immediate mid-stream CoT look-ahead abort."""

    def __init__(self, reason: str, tok_in: int = 0, tok_out: int = 0) -> None:
        """Initialize the abort exception with trigger label and partial token usage."""
        super().__init__(reason)
        self.reason = reason
        self.tok_in = tok_in
        self.tok_out = tok_out


@dataclass
class EpisodeGuard:
    """This class accumulates CoT guard retries and hit labels within one episode."""

    eval_id: str = ""
    cot_retries: int = 0
    aborted_tokens: int = 0
    cot_hits: list[str] = field(default_factory=list)
    cot_tainted: bool = False


def clean_corp(raw_name: str) -> list[str]:
    """Derive high-precision company name aliases without generic single words."""
    base = re.sub(r"\s+", " ", (raw_name or "").strip())
    if not base:
        return []
    candidates = [base]
    cur = base
    for _ in range(3):
        stripped = CORP_SUFFIX_RE.sub("", cur).strip(" ,.-")
        if not stripped or stripped == cur:
            break
        candidates.append(stripped)
        cur = stripped

    kept: list[str] = []
    for cand in candidates:
        words = [w for w in re.split(r"[\s,&.\-/]+", cand) if w]
        if not words:
            continue
        if len(words) == 1:
            tok = words[0]
            if len(tok) < 5 or tok.lower() in GENERIC_SINGLE:
                continue
        elif len(cand) < 6:
            continue
        if cand not in kept:
            kept.append(cand)
    return kept


def retry_note(attempt: int, reason: str) -> str:
    """Build an anti-lookahead steering reminder appended on CoT regeneration."""
    return (
        f"\n\n### STRICT BLIND EVALUATION GUARDRAIL (REGENERATION {attempt})\n"
        f"Your previous draft was aborted by the blind-evaluation monitor ({reason}). "
        "Do NOT guess, name, or speculate about any real-world company, ticker symbol, "
        "CIK, dollar scaling factor, unmasked calendar year behind 20X5, or external "
        "historical outcome. Base every sentence of your reasoning and JSON output "
        "EXCLUSIVELY on the anonymized text, financial ratios, and statutory rules above."
    )


def load_rules(
    private_path: pathlib.Path | None,
) -> dict[str, list[tuple[str, re.Pattern[str]]]]:
    """Compile per-issue entity detection patterns from private_mapping.csv."""
    rules: dict[str, list[tuple[str, re.Pattern[str]]]] = {}
    if not private_path or not private_path.exists():
        return rules

    with private_path.open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            eid = (row.get("eval_id") or "").strip()
            if not eid:
                continue
            pats: list[tuple[str, re.Pattern[str]]] = []

            cik_digits = (row.get("cik") or "").strip().lstrip("0")
            if len(cik_digits) >= 5 and cik_digits.isdigit():
                pats.append(
                    (
                        f"entity:cik_{cik_digits}",
                        re.compile(rf"\b0*{re.escape(cik_digits)}\b"),
                    )
                )

            for alias in clean_corp(row.get("company_name") or ""):
                pats.append(
                    (
                        f"entity:name_{alias[:24]}",
                        re.compile(rf"\b{re.escape(alias)}\b", re.IGNORECASE),
                    )
                )

            ticker = (row.get("ticker") or "").strip().upper()
            if ticker and not ticker.startswith("CIK") and ticker.isalpha():
                pats.append(
                    (
                        f"entity:ticker_ctx_{ticker}",
                        re.compile(
                            rf"(?:(?i:ticker|symbol|nyse|nasdaq|otc)\s*"
                            rf"(?:(?i:is)|=|:)?\s*[\"'$]?|\$){re.escape(ticker)}\b"
                        ),
                    )
                )
                if len(ticker) >= 3 and ticker not in COMMON_TICKERS:
                    pats.append(
                        (
                            f"entity:ticker_{ticker}",
                            re.compile(rf"\b{re.escape(ticker)}\b"),
                        )
                    )

            emap_raw = row.get("entity_map_json") or ""
            if emap_raw:
                try:
                    emap = json.loads(emap_raw)
                except json.JSONDecodeError:
                    emap = {}
                for orig_k, mask_v in emap.items():
                    if str(mask_v) not in SAFE_MASK_TARGETS:
                        continue
                    norm_k = re.sub(r"\s+", " ", str(orig_k).strip())
                    words = [w for w in re.split(r"[\s,&.\-/]+", norm_k) if w]
                    if len(words) >= 2 and len(norm_k) >= 9:
                        pats.append(
                            (
                                f"entity:map_{norm_k[:24]}",
                                re.compile(rf"\b{re.escape(norm_k)}\b", re.IGNORECASE),
                            )
                        )
                    elif (
                        len(words) == 1
                        and len(norm_k) >= 7
                        and norm_k.lower() not in GENERIC_SINGLE
                        and not norm_k.isdigit()
                    ):
                        pats.append(
                            (
                                f"entity:map_{norm_k[:24]}",
                                re.compile(rf"\b{re.escape(norm_k)}\b", re.IGNORECASE),
                            )
                        )
            rules[eid] = pats
    return rules


class CotGuard:
    """This class detects company re-identification and look-ahead bias in CoT streams."""

    def __init__(self, private_path: pathlib.Path | None = None) -> None:
        """Initialize the guard with optional private_mapping.csv ground-truth rules."""
        self.rules = load_rules(private_path)

    def check_cot(self, eval_id: str, cot_text: str, prompt_text: str = "") -> str:
        """Return a non-empty violation tag if cot_text leaks identity or look-ahead."""
        if not cot_text:
            return ""
        prompt_low = (prompt_text or "").lower()

        for label, pat in self.rules.get(eval_id, ()):
            match = pat.search(cot_text)
            if match:
                hit_str = match.group(0).strip().lower()
                if hit_str and hit_str not in prompt_low:
                    return label

        for label, pat in GUESS_PATTERNS:
            if pat.search(cot_text):
                return label

        for label, pat in TEMPORAL_PATTERNS:
            if pat.search(cot_text):
                return label

        return ""


SESSION_LOCK = threading.Lock()
HTTP_SESSION: requests.Session | None = None


def get_session() -> requests.Session:
    """Return a process-wide persistent Keep-Alive HTTP session with connection pooling."""
    global HTTP_SESSION
    if HTTP_SESSION is None:
        with SESSION_LOCK:
            if HTTP_SESSION is None:
                sess = requests.Session()
                adapter = HTTPAdapter(pool_connections=300, pool_maxsize=300)
                sess.mount("https://", adapter)
                sess.mount("http://", adapter)
                HTTP_SESSION = sess
    return HTTP_SESSION


def stream_sse(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout_sec: int,
    guard: CotGuard | None,
    eval_id: str,
    prompt_text: str,
    allow_abort: bool = True,
) -> tuple[str, str, int, int, dict[str, Any]]:
    """Stream an OpenAI-compatible SSE completion via Keep-Alive pool and abort on CoT leak."""
    stream_body = dict(payload)
    stream_body["stream"] = True
    sess = get_session()

    r_parts: list[str] = []
    c_parts: list[str] = []
    lp_items: list[dict[str, Any]] = []
    tok_in = 0
    tok_out = 0
    since_scan = 0
    saw_done = False

    with sess.post(
        url,
        json=stream_body,
        headers=headers,
        stream=True,
        timeout=(15, timeout_sec),
    ) as resp:
        resp.raise_for_status()
        for raw_line in resp.iter_lines(chunk_size=256):
            if not raw_line:
                continue
            line = (
                raw_line.decode("utf-8", "replace").strip()
                if isinstance(raw_line, bytes)
                else str(raw_line).strip()
            )
            if not line or not line.startswith("data:"):
                continue
            data_str = line[5:].strip()
            if data_str == "[DONE]":
                saw_done = True
                break
            try:
                chunk = json.loads(data_str)
            except json.JSONDecodeError:
                continue

            usage = chunk.get("usage")
            if isinstance(usage, dict):
                tok_in = int(usage.get("prompt_tokens", tok_in))
                tok_out = int(usage.get("completion_tokens", tok_out))

            choices = chunk.get("choices")
            if not isinstance(choices, list) or not choices:
                continue
            choice0 = choices[0] if isinstance(choices[0], dict) else {}
            if choice0.get("finish_reason"):
                saw_done = True
            lp = choice0.get("logprobs")
            if isinstance(lp, dict) and isinstance(lp.get("content"), list):
                lp_items.extend(lp["content"])

            delta = choice0.get("delta")
            if not isinstance(delta, dict):
                continue
            r_piece = delta.get("reasoning") or delta.get("reasoning_content") or ""
            c_piece = delta.get("content") or ""
            if r_piece:
                r_parts.append(str(r_piece))
                since_scan += len(str(r_piece))
            if c_piece:
                c_parts.append(str(c_piece))
                since_scan += len(str(c_piece))

            if guard is not None and allow_abort and since_scan >= 100:
                since_scan = 0
                combined = "".join(r_parts) + "\n" + "".join(c_parts)
                hit = guard.check_cot(eval_id, combined, prompt_text)
                if hit:
                    est_out = tok_out or max(1, len(combined) // 4)
                    resp.close()
                    raise CotAbort(hit, tok_in=tok_in, tok_out=est_out)

    full_r = "".join(r_parts)
    full_c = "".join(c_parts)
    if not full_c.strip() or (not saw_done and not full_c.rstrip().endswith("}")):
        raise ValueError("Incomplete SSE stream dropped before JSON completion")
    if not tok_out:
        tok_out = max(1, (len(full_r) + len(full_c)) // 4) if (full_r or full_c) else 0
    if guard is not None and allow_abort:
        final_hit = guard.check_cot(eval_id, f"{full_r}\n{full_c}", prompt_text)
        if final_hit:
            raise CotAbort(final_hit, tok_in=tok_in, tok_out=tok_out)

    lp_choice = {"logprobs": {"content": lp_items}} if lp_items else {}
    return full_c, full_r, tok_in, tok_out, lp_choice

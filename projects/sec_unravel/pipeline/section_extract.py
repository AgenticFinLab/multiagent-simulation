"""Extract structured SEC comments, audit signals, and original 10-K/10-Q excerpts.

This module parses numbered comment blocks from UPLOAD letters, computes
quantitative screening features, and slices targeted D_0 sections from the
referenced periodic filing without retaining full multi-megabyte HTML dumps.
"""

import re
import logging

from .edgar_client import EdgarClient
from .config_loader import FilterConfig


logger = logging.getLogger("sec_unravel.extract")

COMMENT_NUM_PAT = re.compile(r"(?m)^\s*(\d{1,2})\.\s+")
DOLLAR_PAT = re.compile(r"\$\s?\d[\d,]*(?:\.\d+)?\s*(?:million|billion|thousand|M|B|K)?", re.I)

ARCHETYPE_RULES = {
    "nongaap_recurring": (
        "question 100.01",
        "normal, recurring",
        "item 10(e)",
        "non-gaap",
    ),
    "item303_trend_cliff": (
        "item 303",
        "known trends",
        "uncertainties",
        "quantify",
    ),
    "goodwill_impairment": (
        "goodwill",
        "impairment",
        "reporting unit",
        "headroom",
    ),
    "liquidity_contingency": (
        "asc 450",
        "loss contingencies",
        "going concern",
        "liquidity",
        "covenant",
    ),
    "segment_masking": (
        "asc 280",
        "operating segments",
        "reportable segment",
        "aggregation",
    ),
    "icfr_restatement": (
        "material weakness",
        "icfr",
        "internal control",
        "restat",
        "10-k/a",
        "10-q/a",
    ),
}

SECTION_ANCHORS = (
    ("mda_overview", r"item\s+7\.\s+management['’]?s\s+discussion"),
    ("results_ops", r"results\s+of\s+operations"),
    ("liquidity", r"liquidity\s+and\s+capital\s+resources"),
    ("critical_est", r"critical\s+accounting\s+(?:policies|estimates)"),
    ("nongaap", r"non-gaap\s+financial\s+measures"),
    ("goodwill", r"goodwill\s+and\s+(?:other\s+)?intangible"),
    ("segments", r"segment\s+(?:information|reporting)"),
)


def split_comments(text: str) -> list[dict]:
    """Split an UPLOAD or CORRESP letter into numbered comment blocks."""
    matches = list(COMMENT_NUM_PAT.finditer(text))
    if not matches:
        return []

    blocks = []
    for idx, match in enumerate(matches):
        num = int(match.group(1))
        if num > 25:
            continue
        start = match.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        if len(body) < 80:
            continue
        blocks.append({"number": num, "char_len": len(body), "text": body})
    return blocks


def tag_archetypes(combined_text: str) -> list[str]:
    """Assign disclosure omission archetype tags based on substantive SEC cues."""
    low = combined_text.lower()
    tags = []
    for label, cues in ARCHETYPE_RULES.items():
        hits = sum(1 for cue in cues if cue in low)
        if hits >= 2 or (label == "nongaap_recurring" and "normal, recurring" in low):
            tags.append(label)
    return tags


def compute_signals(case: dict) -> dict:
    """Compute structured screening statistics across a cleaned comment thread."""
    uploads = [x for x in case["letters"] if x["kind"] == "substantive_upload"]
    corresps = [x for x in case["letters"] if x["kind"] == "substantive_corresp"]

    upload_text = "\n\n".join(x["text"] for x in uploads)
    corresp_text = "\n\n".join(x["text"] for x in corresps)
    upload_blocks = split_comments(upload_text)
    corresp_dollars = DOLLAR_PAT.findall(corresp_text)
    upload_dollars = DOLLAR_PAT.findall(upload_text)

    foia_redacted = "[***]" in corresp_text or "rule 83" in corresp_text.lower()
    revises_future = any(
        cue in corresp_text.lower()
        for cue in (
            "in future filings",
            "will revise",
            "will expand",
            "will refrain from",
            "will remove",
            "amended",
        )
    )

    return {
        "upload_comment_blocks": len(upload_blocks),
        "upload_total_chars": len(upload_text),
        "corresp_total_chars": len(corresp_text),
        "upload_dollar_mentions": len(upload_dollars),
        "corresp_dollar_mentions": len(corresp_dollars),
        "foia_redacted": foia_redacted,
        "signals_concession": revises_future,
        "has_amendment": bool(case["has_amendment"]),
        "is_multi_round": bool(case["is_multi_round"]),
        "archetype_tags": tag_archetypes(upload_text),
    }


def slice_sections(
    filing_text: str,
    archetypes: list[str],
    max_total_chars: int,
) -> dict[str, str]:
    """Slice relevant D_0 disclosure sections from a full 10-K/10-Q filing text."""
    if not filing_text:
        return {}

    wanted = {"mda_overview", "results_ops", "liquidity", "critical_est"}
    if "nongaap_recurring" in archetypes:
        wanted.add("nongaap")
    if "goodwill_impairment" in archetypes:
        wanted.add("goodwill")
    if "segment_masking" in archetypes:
        wanted.add("segments")

    slices: dict[str, str] = {}
    per_slice = max(1800, max_total_chars // max(len(wanted), 1))
    # Skip the table of contents by searching after the first 5% of the filing.
    search_start = min(len(filing_text) // 20, 12000)

    for key, pattern in SECTION_ANCHORS:
        if key not in wanted:
            continue
        match = re.search(pattern, filing_text[search_start:], flags=re.IGNORECASE)
        if not match:
            continue
        pos = search_start + match.start()
        slices[key] = filing_text[pos : pos + per_slice].strip()
    return slices


def enrich_case(
    client: EdgarClient,
    flt: FilterConfig,
    case: dict,
    fetch_d0: bool = True,
) -> dict:
    """Attach parsed comments, screening signals, and targeted D_0 filing slices."""
    signals = compute_signals(case)
    parsed_uploads = [
        {
            "date": ltr["date"],
            "adsh": ltr["adsh"],
            "blocks": split_comments(ltr["text"]),
        }
        for ltr in case["letters"]
        if ltr["kind"] == "substantive_upload"
    ]

    d0_excerpts: dict[str, str] = {}
    d0_source: dict | None = None
    if fetch_d0 and flt.fetch_d0_excerpts and case["target_filings"]:
        primary = case["target_filings"][0]
        d0_source = primary
        try:
            full_text = client.read_url(primary["url"])
            d0_excerpts = slice_sections(
                full_text,
                signals["archetype_tags"],
                flt.max_d0_excerpt_chars,
            )
        except Exception as exc:
            logger.warning(
                "Failed D_0 extraction for %s (%s): %s",
                case["ticker"],
                primary["url"],
                exc,
            )

    enriched = dict(case)
    enriched["signals"] = signals
    enriched["parsed_uploads"] = parsed_uploads
    enriched["d0_source"] = d0_source
    enriched["d0_excerpts"] = d0_excerpts
    return enriched

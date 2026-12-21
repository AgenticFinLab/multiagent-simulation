"""Mask corporate identities and calendar dates to eliminate look-ahead bias.

This module builds deterministic entity aliases (company name variants, ticker,
and CIK), shifts calendar years into relative fiscal periods (FY_T, FY_T-1),
and runs a post-mask leakage audit to verify zero residual entity exposure.
"""

import re

from .config_loader import MaskConfig


LEGAL_SUFFIXES = (
    r"\bincorporated\b",
    r"\bcorporation\b",
    r"\benterprises\b",
    r"\bholdings\b",
    r"\bcompany\b",
    r"\bgroup\b",
    r"\bcorp\.?\b",
    r"\binc\.?\b",
    r"\bltd\.?\b",
    r"\bllc\.?\b",
    r"\bplc\.?\b",
    r"\bco\.?\b",
)

MONTH_DATE_PAT = re.compile(
    r"\b(January|February|March|April|May|June|July|August|September|"
    r"October|November|December)\s+(\d{1,2}),\s+(20\d{2})\b",
    re.IGNORECASE,
)
ISO_DATE_PAT = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
YEAR_PAT = re.compile(r"\b(20(?:1\d|2\d))\b")


def build_aliases(company: str, ticker: str, cik: str) -> list[tuple[str, str]]:
    """Build ordered (pattern, replacement_kind) aliases from entity metadata."""
    aliases: list[tuple[str, str]] = []
    clean_name = re.sub(r"\s+", " ", company).strip()
    if clean_name:
        aliases.append((clean_name, "company"))

    stripped = clean_name
    for suf in LEGAL_SUFFIXES:
        stripped = re.sub(suf, "", stripped, flags=re.IGNORECASE)
    stripped = re.sub(r"[,\s]+$", "", stripped).strip()
    stripped = re.sub(r"\s+", " ", stripped)
    if len(stripped) >= 4 and stripped.lower() != clean_name.lower():
        aliases.append((stripped, "company"))

    # Add first distinctive token if it is long enough to avoid common English words.
    tokens = [tok.strip(".,()") for tok in stripped.split() if len(tok.strip(".,()")) >= 6]
    if tokens and tokens[0].lower() not in {
        "global",
        "united",
        "american",
        "national",
        "energy",
        "century",
        "applied",
        "general",
        "capital",
        "financial",
        "holdings",
    }:
        aliases.append((tokens[0], "company"))

    clean_ticker = ticker.strip()
    if clean_ticker and not clean_ticker.startswith("CIK") and len(clean_ticker) >= 2:
        aliases.append((clean_ticker, "ticker"))

    cik_digits = str(int(cik)) if cik.isdigit() else cik
    if cik_digits:
        aliases.append((cik.zfill(10), "cik"))
        aliases.append((cik_digits, "cik"))

    # Sort longest first so multi-word company names replace before shorter stems.
    aliases.sort(key=lambda item: len(item[0]), reverse=True)
    return aliases


def shift_dates(text: str, anchor_year: int) -> str:
    """Shift calendar dates and 4-digit years into relative period tokens."""

    def replace_year(year_val: int) -> str:
        delta = year_val - anchor_year
        if delta == 0:
            return "FY_T"
        sign = "+" if delta > 0 else ""
        return f"FY_T{sign}{delta}"

    def repl_month(match: re.Match) -> str:
        month = match.group(1)[:3].upper()
        year_tok = replace_year(int(match.group(3)))
        return f"[{month}_{year_tok}]"

    def repl_iso(match: re.Match) -> str:
        year_tok = replace_year(int(match.group(1)))
        return f"[{year_tok}-{match.group(2)}]"

    def repl_bare(match: re.Match) -> str:
        return replace_year(int(match.group(1)))

    out = MONTH_DATE_PAT.sub(repl_month, text)
    out = ISO_DATE_PAT.sub(repl_iso, out)
    out = YEAR_PAT.sub(repl_bare, out)
    return out


def mask_text(
    text: str,
    aliases: list[tuple[str, str]],
    anchor_year: int,
    msk: MaskConfig,
) -> str:
    """Apply entity and date masking rules to a single financial text block."""
    out = text
    if msk.mask_entity:
        for surface, kind in aliases:
            if kind == "company":
                token = msk.company_token
                flags = re.IGNORECASE
            elif kind == "ticker":
                token = msk.ticker_token
                flags = 0
            else:
                token = msk.cik_token
                flags = 0
            pattern = r"(?<![A-Za-z0-9])" + re.escape(surface) + r"(?![A-Za-z0-9])"
            out = re.sub(pattern, token, out, flags=flags)

    if msk.mask_dates:
        out = shift_dates(out, anchor_year)
    return out


def verify_mask(
    masked_blobs: list[str],
    aliases: list[tuple[str, str]],
) -> dict:
    """Verify whether any raw company alias, ticker, or CIK leaked after masking."""
    joined = "\n".join(masked_blobs)
    leaks = []
    for surface, kind in aliases:
        flags = re.IGNORECASE if kind == "company" else 0
        pattern = r"(?<![A-Za-z0-9])" + re.escape(surface) + r"(?![A-Za-z0-9])"
        hits = re.findall(pattern, joined, flags=flags)
        if hits:
            leaks.append({"surface": surface, "kind": kind, "count": len(hits)})
    return {"passed": len(leaks) == 0, "leaks": leaks}


def mask_case(case: dict, msk: MaskConfig) -> dict:
    """Produce a masked case copy with reversible mask metadata and leakage audit."""
    anchor_year = int(case["first_upload_date"][:4])
    aliases = build_aliases(case["company"], case["ticker"], case["cik"])

    masked_letters = []
    masked_blobs = []
    for ltr in case["letters"]:
        m_text = mask_text(ltr["text"], aliases, anchor_year, msk)
        masked_blobs.append(m_text)
        masked_letters.append(
            {
                "form": ltr["form"],
                "kind": ltr["kind"],
                "rel_date": shift_dates(ltr["date"], anchor_year)
                if msk.mask_dates
                else ltr["date"],
                "char_len": len(m_text),
                "text": m_text,
            }
        )

    masked_d0 = {}
    for sec_key, sec_text in case.get("d0_excerpts", {}).items():
        m_sec = mask_text(sec_text, aliases, anchor_year, msk)
        masked_d0[sec_key] = m_sec
        masked_blobs.append(m_sec)

    audit = verify_mask(masked_blobs, aliases)
    return {
        "case_key": f"{case['split']}_{case['theme']}_{case['cik']}",
        "split": case["split"],
        "theme": case["theme"],
        "sic_code": case["sic_code"],
        "sic_description": case["sic_description"],
        "reviewed_forms": case["reviewed_forms"],
        "substantive_uploads": case["substantive_uploads"],
        "substantive_corresps": case["substantive_corresps"],
        "is_multi_round": case["is_multi_round"],
        "has_amendment": case["has_amendment"],
        "signals": case["signals"],
        "d0_excerpts": masked_d0,
        "letters": masked_letters,
        "mask_audit": audit,
        "mask_map": {
            "anchor_year": anchor_year,
            "company_token": msk.company_token,
            "ticker_token": msk.ticker_token,
            "alias_count": len(aliases),
        },
    }

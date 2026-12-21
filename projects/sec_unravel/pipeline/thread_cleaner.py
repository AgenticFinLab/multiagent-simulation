"""Pair and clean SEC UPLOAD/CORRESP comment-letter threads for periodic filings.

This module removes registration-statement (S-1/S-3/S-4) procedural noise,
labels closure notices and deadline-extension letters separately from
substantive rounds, and links reviewed 10-K/10-Q/20-F filings and amendments.
"""

import re
import logging
from datetime import date

from .edgar_client import EdgarClient
from .config_loader import FilterConfig


logger = logging.getLogger("sec_unravel.cleaner")

RE_FORM_PAT = re.compile(
    r"Form\s+(10-K/A|10-Q/A|10-K|10-Q|20-F|8-K|S-1|S-3|S-4|F-1|F-3)",
    re.IGNORECASE,
)
RE_DATE_PAT = re.compile(
    r"Filed\s+([A-Z][a-z]+\s+\d{1,2},\s+\d{4})",
    re.IGNORECASE,
)


def classify_letter(form: str, text: str, flt: FilterConfig) -> str:
    """Classify a letter into substantive, closure, extension, or procedural noise."""
    low = text.lower()
    head = text[:1600]
    head_low = head.lower()

    # Strip unrelated registration statement acceleration and no-review letters.
    is_reg = any(pat.lower() in head_low for pat in flt.excluded_re_forms)
    has_periodic = any(
        tag in head_low for tag in ("form 10-k", "form 10-q", "form 20-f")
    )
    if is_reg and not has_periodic:
        return "procedural_reg"
    if "rule 461" in low or "acceleration request" in low:
        if len(text) < flt.max_extension_chars:
            return "procedural_reg"
    if "not review" in low and "registration statement" in low:
        return "procedural_reg"

    if form == "UPLOAD":
        if len(text) <= flt.max_closure_chars and "completed our review" in low:
            return "closure"
        if len(text) < flt.min_substantive_chars:
            return "short_noise"
        return "substantive_upload"

    if len(text) <= flt.max_extension_chars:
        ext_hits = (
            "extension of time",
            "additional time to respond",
            "respond on or before",
            "respond by",
            "requesting an extension",
            "intends to provide its response",
            "will provide its response",
            "confirms receipt of",
            "no later than",
        )
        if any(phrase in low for phrase in ext_hits) and "comment 1" not in low:
            return "extension"
    if len(text) < flt.min_substantive_chars:
        return "short_noise"
    return "substantive_corresp"


def parse_header(upload_text: str) -> dict:
    """Extract reviewed periodic form labels and filed dates from an UPLOAD header."""
    head = upload_text[:1800]
    forms = sorted({m.group(1).upper() for m in RE_FORM_PAT.finditer(head)})
    filed_dates = [m.group(1) for m in RE_DATE_PAT.finditer(head)]
    return {
        "reviewed_forms": forms,
        "header_dates": filed_dates,
    }


def match_filings(
    periodic_list: list[dict],
    first_upload: str,
    last_letter: str,
    reviewed_forms: list[str],
) -> tuple[list[dict], list[dict]]:
    """Link target periodic filings preceding UPLOAD and subsequent amendments."""
    first_dt = date.fromisoformat(first_upload)
    last_dt = date.fromisoformat(last_letter)
    targets = []
    amendments = []

    want_base = {f.replace("/A", "") for f in reviewed_forms} or {"10-K", "10-Q", "20-F"}
    for filing in periodic_list:
        fdt = date.fromisoformat(filing["date"])
        form = filing["form"].upper()

        if form.endswith("/A"):
            if 0 <= (fdt - first_dt).days <= 180 or abs((fdt - last_dt).days) <= 60:
                amendments.append(filing)
            continue

        if form in want_base and 0 <= (first_dt - fdt).days <= 540:
            targets.append(filing)

    targets.sort(key=lambda item: item["date"], reverse=True)
    amendments.sort(key=lambda item: item["date"])
    return targets[:4], amendments[:4]


def search_candidates(
    client: EdgarClient,
    query: str,
    start_date: str,
    end_date: str,
    max_pages: int = 3,
) -> list[dict]:
    """Search SEC EDGAR EFTS and return deduplicated candidate CIK entries."""
    seen = set()
    candidates = []

    for page in range(max_pages):
        offset = page * client.spec.efts_page_size
        hits = client.search_efts(
            query=query,
            start_date=start_date,
            end_date=end_date,
            forms="UPLOAD",
            offset=offset,
        )
        if not hits:
            break

        for hit in hits:
            src = hit.get("_source", {})
            ciks = src.get("ciks") or []
            if not ciks:
                continue
            cik = str(ciks[0]).zfill(10)
            if cik in seen:
                continue
            seen.add(cik)
            names = src.get("display_names") or [cik]
            candidates.append(
                {
                    "cik": cik,
                    "display_name": str(names[0]),
                    "hit_date": str(src.get("file_date", "")),
                    "hit_adsh": str(src.get("adsh", "")),
                }
            )
    return candidates


def collect_thread(
    client: EdgarClient,
    flt: FilterConfig,
    cik: str,
    hit_date: str,
    theme: str,
    split_name: str,
) -> dict | None:
    """Collect a lossless, noise-filtered UPLOAD/CORRESP thread for one CIK."""
    sub = client.fetch_submissions(cik)
    rec = sub.get("filings", {}).get("recent", {})
    forms = rec.get("form", [])
    dates = rec.get("filingDate", [])
    adshs = rec.get("accessionNumber", [])
    docs = rec.get("primaryDocument", [])

    cik_int = int(cik)
    tickers = sub.get("tickers") or []
    ticker = str(tickers[0]) if tickers else f"CIK{cik_int}"
    company = str(sub.get("name") or ticker)
    sic_code = str(sub.get("sic") or "")
    sic_desc = str(sub.get("sicDescription") or "")

    # Gather all UPLOAD/CORRESP within the review window around hit_date.
    hit_dt = date.fromisoformat(hit_date) if len(hit_date) == 10 else None
    raw_letters = []
    periodic = []
    allowed = set(flt.allowed_forms)

    for form, fdate, adsh, pdoc in zip(forms, dates, adshs, docs):
        if len(fdate) != 10:
            continue
        fdt = date.fromisoformat(fdate)
        if form in ("UPLOAD", "CORRESP"):
            if hit_dt is None or abs((fdt - hit_dt).days) <= flt.window_days:
                raw_letters.append(
                    {"form": form, "date": fdate, "adsh": adsh, "doc": pdoc}
                )
        elif form in allowed:
            nodash = adsh.replace("-", "")
            periodic.append(
                {
                    "form": form,
                    "date": fdate,
                    "adsh": adsh,
                    "primary_doc": pdoc,
                    "url": f"{client.spec.archive_base}/{cik_int}/{nodash}/{pdoc}",
                }
            )

    raw_letters.sort(key=lambda item: (item["date"], 0 if item["form"] == "UPLOAD" else 1))

    # If no hit_date was supplied (targeted CIK mode), scope to the latest review cluster.
    if hit_dt is None and raw_letters:
        latest_dt = date.fromisoformat(raw_letters[-1]["date"])
        raw_letters = [
            item
            for item in raw_letters
            if (latest_dt - date.fromisoformat(item["date"])).days <= flt.window_days
        ]

    cleaned_letters = []
    sub_uploads = 0
    sub_corresps = 0
    dropped_noise = 0
    reviewed_forms: list[str] = []
    header_dates: list[str] = []

    for item in raw_letters:
        text, doc_url = client.read_accession(cik_int, item["adsh"], item["doc"])
        if not text:
            continue
        kind = classify_letter(item["form"], text, flt)
        if kind in ("procedural_reg", "short_noise"):
            dropped_noise += 1
            continue
        if kind == "substantive_upload":
            sub_uploads += 1
            hdr = parse_header(text)
            for frm in hdr["reviewed_forms"]:
                if frm not in reviewed_forms:
                    reviewed_forms.append(frm)
            header_dates.extend(hdr["header_dates"])
        elif kind == "substantive_corresp":
            sub_corresps += 1

        cleaned_letters.append(
            {
                "form": item["form"],
                "kind": kind,
                "date": item["date"],
                "adsh": item["adsh"],
                "url": doc_url,
                "char_len": len(text),
                "text": text,
            }
        )

    if sub_uploads == 0 or sub_corresps == 0:
        logger.info("Skipped CIK=%s (%s): no paired periodic letters", cik, ticker)
        return None

    first_upload = next(
        ltr["date"] for ltr in cleaned_letters if ltr["kind"] == "substantive_upload"
    )
    last_letter = cleaned_letters[-1]["date"]
    targets, amendments = match_filings(
        periodic,
        first_upload,
        last_letter,
        reviewed_forms,
    )
    if not targets:
        logger.info("Skipped CIK=%s (%s): no matching periodic filing found", cik, ticker)
        return None

    return {
        "cik": str(cik_int).zfill(10),
        "ticker": ticker,
        "company": company,
        "sic_code": sic_code,
        "sic_description": sic_desc,
        "split": split_name,
        "theme": theme,
        "first_upload_date": first_upload,
        "last_letter_date": last_letter,
        "reviewed_forms": reviewed_forms,
        "header_dates": sorted(set(header_dates)),
        "substantive_uploads": sub_uploads,
        "substantive_corresps": sub_corresps,
        "is_multi_round": sub_uploads >= 2,
        "dropped_noise_letters": dropped_noise,
        "has_amendment": len(amendments) > 0,
        "target_filings": targets,
        "amendment_filings": amendments,
        "letters": cleaned_letters,
    }

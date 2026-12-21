"""CLI entrypoint for the SEC-Unravel data-cleaning and masking pipeline.

This script runs end-to-end EDGAR discovery, lossless UPLOAD/CORRESP pairing,
periodic-filing filtering, D_0 section slicing, anti-lookahead masking, and
descriptive statistics export.
"""

import json
import logging
import pathlib
import argparse
from collections import Counter

from .mask_entity import mask_case
from .edgar_client import EdgarClient
from .config_loader import load_pipeline
from .section_extract import enrich_case
from .thread_cleaner import collect_thread
from .thread_cleaner import search_candidates


logger = logging.getLogger("sec_unravel.runner")


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for the SEC-Unravel data-cleaning pipeline."""
    parser = argparse.ArgumentParser(
        description="Fetch, clean, align, and mask SEC Comment Letter omission threads."
    )
    parser.add_argument(
        "--config",
        default="projects/sec_unravel/configs/pipeline.yml",
        help="Path to pipeline YAML configuration.",
    )
    parser.add_argument(
        "--split",
        default="post_cutoff",
        help="Split key defined under splits in pipeline.yml.",
    )
    parser.add_argument(
        "--max-per-theme",
        type=int,
        default=None,
        help="Optional override for max cleaned cases per theme.",
    )
    parser.add_argument(
        "--ciks",
        default="",
        help="Optional comma-separated CIK list for targeted lossless ingestion.",
    )
    parser.add_argument(
        "--skip-d0",
        action="store_true",
        help="Skip downloading and slicing original 10-K/10-Q D_0 excerpts.",
    )
    return parser.parse_args()


def write_jsonl(records: list[dict], out_path: pathlib.Path) -> None:
    """Write a list of dictionaries as UTF-8 JSON Lines.

    :param records: Sequence of JSON-serializable case records.
    :param out_path: Target ``.jsonl`` file path.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(rec, ensure_ascii=False) for rec in records]
    out_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def write_markdown(case: dict, out_dir: pathlib.Path, index: int) -> pathlib.Path:
    """Export one lossless cleaned case as a human-auditable Markdown dossier.

    :param case: Enriched cleaned case record.
    :param out_dir: Destination folder for Markdown dossiers.
    :param index: 1-based sequential case number.
    :return: Saved Markdown file path.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_tk = "".join(ch for ch in case["ticker"] if ch.isalnum()) or case["cik"]
    path = out_dir / f"case_{index:03d}_{case['theme']}_{safe_tk}.md"

    sig = case["signals"]
    lines = [
        f"# Case {index:03d}: {case['company']} ({case['ticker']})",
        "",
        f"- **CIK**: `{case['cik']}` | **Split**: `{case['split']}` | "
        f"**Theme**: `{case['theme']}`",
        f"- **Industry (SIC)**: `{case['sic_code']}` {case['sic_description']}",
        f"- **Reviewed Forms**: {', '.join(case['reviewed_forms'])}",
        f"- **Substantive Rounds**: {case['substantive_uploads']} UPLOAD / "
        f"{case['substantive_corresps']} CORRESP (Multi-round: `{case['is_multi_round']}`)",
        f"- **Amendment Filed**: `{case['has_amendment']}` | "
        f"**Archetypes**: {', '.join(sig['archetype_tags']) or 'untagged'}",
        f"- **Signals**: {sig['upload_comment_blocks']} comment blocks | "
        f"{sig['corresp_dollar_mentions']} CORRESP dollar mentions | "
        f"FOIA redacted: `{sig['foia_redacted']}`",
        "",
        "## Target Periodic Filings",
    ]

    for pf in case["target_filings"]:
        lines.append(f"- `{pf['date']}` **{pf['form']}** (`{pf['adsh']}`): {pf['url']}")

    if case["amendment_filings"]:
        lines.append("")
        lines.append("## Subsequent Amendments")
        for af in case["amendment_filings"]:
            lines.append(f"- `{af['date']}` **{af['form']}** (`{af['adsh']}`): {af['url']}")

    if case["d0_excerpts"]:
        lines.append("")
        lines.append("## Extracted Original Filing Excerpts (D_0)")
        for sec_name, sec_text in case["d0_excerpts"].items():
            lines.append(f"### Section: `{sec_name}` ({len(sec_text)} chars)")
            lines.append("```text")
            lines.append(sec_text)
            lines.append("```")

    lines.append("")
    lines.append("## Lossless Comment Letter Thread")
    for idx, ltr in enumerate(case["letters"], start=1):
        lines.append("")
        lines.append(
            f"### Letter {idx}: {ltr['date']} {ltr['form']} [{ltr['kind']}] "
            f"(`{ltr['adsh']}`, {ltr['char_len']} chars)"
        )
        lines.append(f"- **URL**: {ltr['url']}")
        lines.append("```text")
        lines.append(ltr["text"])
        lines.append("```")

    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def summarize_stats(cleaned: list[dict], masked: list[dict]) -> dict:
    """Compute descriptive statistics across cleaned and masked case collections."""
    total = len(cleaned)
    theme_counts = Counter(c["theme"] for c in cleaned)
    archetype_counts = Counter(
        tag for c in cleaned for tag in c["signals"]["archetype_tags"]
    )
    multi_round = sum(1 for c in cleaned if c["is_multi_round"])
    amended = sum(1 for c in cleaned if c["has_amendment"])
    with_d0 = sum(1 for c in cleaned if bool(c["d0_excerpts"]))
    mask_passed = sum(1 for m in masked if m["mask_audit"]["passed"])
    dropped_noise = sum(c["dropped_noise_letters"] for c in cleaned)

    avg_up = (
        round(sum(c["substantive_uploads"] for c in cleaned) / total, 2)
        if total
        else 0.0
    )
    avg_co = (
        round(sum(c["substantive_corresps"] for c in cleaned) / total, 2)
        if total
        else 0.0
    )

    return {
        "total_cases": total,
        "multi_round_cases": multi_round,
        "amendment_cases": amended,
        "cases_with_d0_excerpts": with_d0,
        "mask_audit_passed": mask_passed,
        "dropped_noise_letters": dropped_noise,
        "avg_substantive_uploads": avg_up,
        "avg_substantive_corresps": avg_co,
        "by_theme": dict(theme_counts),
        "by_archetype": dict(archetype_counts),
    }


def run_job() -> None:
    """Execute the full SEC-Unravel data-cleaning and masking pipeline."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = parse_args()
    spec = load_pipeline(args.config)
    client = EdgarClient(spec.edgar)
    fetch_d0 = not args.skip_d0

    out_root = pathlib.Path(spec.output.root_dir) / args.split
    clean_dir = out_root / spec.output.cleaned_subdir
    mask_dir = out_root / spec.output.masked_subdir

    cleaned_records = []
    masked_records = []
    seen_ciks = set()

    if args.ciks.strip():
        cik_list = [tok.strip().zfill(10) for tok in args.ciks.split(",") if tok.strip()]
        for cik in cik_list:
            thread = collect_thread(
                client=client,
                flt=spec.filters,
                cik=cik,
                hit_date="",
                theme="targeted",
                split_name=args.split,
            )
            if thread is None:
                continue
            enriched = enrich_case(client, spec.filters, thread, fetch_d0=fetch_d0)
            masked = mask_case(enriched, spec.masking)
            cleaned_records.append(enriched)
            masked_records.append(masked)
            if spec.output.write_markdown:
                write_markdown(enriched, clean_dir, len(cleaned_records))
            logger.info(
                "Processed targeted CIK=%s (%s): %dU/%dC, d0_sections=%d, mask_ok=%s",
                cik,
                enriched["ticker"],
                enriched["substantive_uploads"],
                enriched["substantive_corresps"],
                len(enriched["d0_excerpts"]),
                masked["mask_audit"]["passed"],
            )
    else:
        split_win = spec.splits[args.split]
        limit = (
            args.max_per_theme
            if args.max_per_theme is not None
            else spec.filters.max_per_theme
        )

        for theme in spec.themes:
            logger.info(
                "Querying split=%s theme=%s (%s..%s)",
                split_win.name,
                theme.name,
                split_win.start_date,
                split_win.end_date,
            )
            candidates = search_candidates(
                client=client,
                query=theme.query,
                start_date=split_win.start_date,
                end_date=split_win.end_date,
            )
            theme_saved = 0
            for cand in candidates:
                cik = cand["cik"]
                if cik in seen_ciks:
                    continue
                try:
                    thread = collect_thread(
                        client=client,
                        flt=spec.filters,
                        cik=cik,
                        hit_date=cand["hit_date"],
                        theme=theme.name,
                        split_name=split_win.name,
                    )
                except Exception as exc:
                    logger.warning("Thread error CIK=%s: %s", cik, exc)
                    continue
                if thread is None:
                    continue

                seen_ciks.add(cik)
                enriched = enrich_case(client, spec.filters, thread, fetch_d0=fetch_d0)
                masked = mask_case(enriched, spec.masking)
                cleaned_records.append(enriched)
                masked_records.append(masked)
                theme_saved += 1

                if spec.output.write_markdown:
                    write_markdown(enriched, clean_dir, len(cleaned_records))
                logger.info(
                    "Saved %s (%s): %dU/%dC, amend=%s, d0=%d, mask_ok=%s",
                    enriched["ticker"],
                    theme.name,
                    enriched["substantive_uploads"],
                    enriched["substantive_corresps"],
                    enriched["has_amendment"],
                    len(enriched["d0_excerpts"]),
                    masked["mask_audit"]["passed"],
                )
                if theme_saved >= limit:
                    break

    write_jsonl(cleaned_records, out_root / "cleaned_cases.jsonl")
    write_jsonl(masked_records, mask_dir / "masked_cases.jsonl")
    stats = summarize_stats(cleaned_records, masked_records)
    stats_path = out_root / "stats.json"
    stats_path.write_text(
        json.dumps(stats, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("Pipeline complete: %d cases -> %s", len(cleaned_records), stats_path)


if __name__ == "__main__":
    run_job()

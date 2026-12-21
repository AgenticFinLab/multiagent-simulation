# SEC-Unravel Data Cleaning & Anti-Lookahead Masking Pipeline

Domain-isolated data pipeline for the **SEC-Unravel** project on top of `multiagent-simulation` (`simu-improve`). This package lives entirely under `projects/sec_unravel/` and does not modify the domain-agnostic `masim/` core.

## What the Pipeline Does

1. **High-Yield EDGAR Discovery** (`edgar_client.py`, `thread_cleaner.py`):
   - Queries SEC EDGAR EFTS across six substantive periodic-filing omission themes (`item303_trends`, `nongaap_q100`, `goodwill_headroom`, `amend_restatement`, `contingency_liquidity`, `segment_agg`) for `post_cutoff` (2025–2026) and `full_horizon` (2024) splits.
   - Reads full, **lossless** `UPLOAD` and `CORRESP` plain text (no truncation cap), preferring text/HTML over PDF.
2. **Thread Hygiene & Filing Alignment** (`thread_cleaner.py`):
   - Strips unrelated `Form S-1/S-3/S-4` registration-statement and Rule 461 acceleration letters.
   - Separates substantive `UPLOAD`/`CORRESP` rounds from brief `closure` notices and deadline `extension` letters so multi-round counts are exact.
   - Links reviewed `10-K`/`10-Q`/`20-F` filings and flags subsequent `10-K/A`/`10-Q/A` amendments.
3. **Structured Extraction & $D_0$ Slicing** (`section_extract.py`):
   - Parses numbered SEC comment blocks, computes screening signals (multi-round flag, FOIA redactions, dollar mentions, archetype tags), and slices targeted sections (`MD&A`, `Liquidity`, `Critical Accounting Estimates`, `Non-GAAP`, `Goodwill`, `Segments`) from the original reviewed filing ($D_0$).
4. **Anti-Lookahead Masking & Leakage Audit** (`mask_entity.py`):
   - Deterministically masks company names/stems, tickers, and CIKs, shifts calendar dates/years into relative periods (`FY_T`, `FY_T-1`), and audits every masked case for residual entity leaks.

## Usage

All parameters live in [`configs/pipeline.yml`](configs/pipeline.yml).

```bash
# Targeted lossless verification on specific CIKs (e.g., Zynex ZYXI & Energy Fuels UUUU)
python -X utf8 -m projects.sec_unravel.pipeline.run_pipeline \
  --config projects/sec_unravel/configs/pipeline.yml \
  --split post_cutoff \
  --ciks 0000846475,0001385849

# Small multi-theme sample (2 cases per theme, 2025-2026 post-cutoff split)
python -X utf8 -m projects.sec_unravel.pipeline.run_pipeline \
  --config projects/sec_unravel/configs/pipeline.yml \
  --split post_cutoff \
  --max-per-theme 2

# Full-horizon 2024 split
python -X utf8 -m projects.sec_unravel.pipeline.run_pipeline \
  --config projects/sec_unravel/configs/pipeline.yml \
  --split full_horizon \
  --max-per-theme 20
```

Generated datasets are written to `projects/sec_unravel/data/<split>/` (gitignored).

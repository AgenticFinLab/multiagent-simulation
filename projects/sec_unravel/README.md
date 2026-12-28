# SEC-Unravel: Data Cleaning, Blind Masking, and Dual-Ruler Evaluation Suite

Domain-isolated data pipeline and zero-cache dual-ruler evaluation suite for **SEC-Unravel** on top of `multiagent-simulation`. All project code, documentation, figures, and frozen statistical summaries live under `projects/sec_unravel/` without modifying the domain-agnostic `masim/` core.

## 1. Data Cleaning and Anti-Lookahead Masking Pipeline (`pipeline/`)

1. **EDGAR Comment-Letter Discovery & Alignment** (`edgar_client.py`, `thread_cleaner.py`):
   - Extracts periodic `10-K`, `10-Q`, and `20-F` comment-letter threads across six accounting omission themes, linking pre-inquiry filings ($D_0$) to subsequent `10-K/A` or `10-Q/A` amendments ($n=64$) or verbatim `CORRESP` supplemental disclosures ($n=100$) with zero LLM rewriting.
2. **Blind Masking and Streaming CoT Guard** (`section_extract.py`, `mask_entity.py`, `eval/cot_guard.py`):
   - Masks company names, tickers, CIKs, counsel signatures, and geographic identifiers, scales monetary figures by a constant positive factor preserving financial ratios, shifts calendar years to relative periods (`20X4`, `20X5`), and enforces mid-stream Chain-of-Thought look-ahead interception.

---

## 2. Dual-Ruler Evaluation, Sufficiency Filter, and Frozen Tables (`eval/`)

Research narrative, experimental protocol, and complete main + appendix tables live in:
- [`docs/01-research-idea.md`](docs/01-research-idea.md) — Research Questions and Core Evidence
- [`docs/02-experiment-design.md`](docs/02-experiment-design.md) — Dual-Ruler Protocol and Pre-Freeze Statistical Design
- [`docs/03-long-pitch.md`](docs/03-long-pitch.md) — Long Research Pitch with Figures 1–3 and Tables 1–3
- [`docs/04-short-pitch.md`](docs/04-short-pitch.md) — Concise Five-Paragraph Research Pitch
- [`docs/05-tables-and-appendix.md`](docs/05-tables-and-appendix.md) — Frozen Main Tables (Holm-Corrected) and Full Appendix Analyses

Core modules:
- `eval/quiz_build.py`, `eval/quiz_eval.py`, & `eval/blind_quiz.py`: **Ruler 1 (585-Item Objective Fact Quiz)** measuring incomplete-filing true-fact recall and complete-filing false alarm rates.
- `eval/reprice_build.py` & `eval/reprice_eval.py`: **Ruler 2 (Anchored 7-Level Ordinal Repricing Ruler)** building the cross-family order-swapped reference anchor ($\alpha = 0.7153$) and evaluating zero-cache Ranked Probability Score (`d0_RPS`, `dfull_RPS`, `sym_RPS`).
- `eval/filter_prompts.py`, `eval/freesec_filter.py`, `eval/filter_audit.py`, & `eval/filter_stats.py`: **Interrogator-Agnostic Sufficiency Filter (`+Filter`)** auditing multi-round transcripts (`free_sec`, `short_seller`, `oracle_full`) relative to $(D, C_{t-1})$.
- `archive/`: Quarantined archival exploratory scripts not imported by the frozen release pipeline or test suite.
- `eval/freeze_tables.py`: Deterministic generator for `results/frozen_tables.json` (`5,000`-iteration CIK-clustered paired bootstrap with `3 x 3` Holm-Bonferroni corrections, strict blind `n=47`, historical evasion `n=58`, `30/134` dev/test split, non-empty supplement check, and order-consistent reference check).
- `eval/build_fig1.py`, `eval/plot_fig2.py`, & `eval/plot_fig3.py`: Reproducible generators for Figures 1–3 under `docs/figures/`.

### Quickstart

```bash
# 1. Offline unit and integration tests (zero API cost)
python -X utf8 -m unittest discover -s projects/sec_unravel/tests -p "test_*.py" -v

# 2. Recompute frozen main + appendix statistical summary (5,000-iter bootstrap + Holm)
python -X utf8 -m projects.sec_unravel.eval.freeze_tables --iters 5000

# 3. Regenerate publication Figures 1, 2, and 3
python -X utf8 -m projects.sec_unravel.eval.build_fig1
python -X utf8 -m projects.sec_unravel.eval.plot_fig2
python -X utf8 -m projects.sec_unravel.eval.plot_fig3
```

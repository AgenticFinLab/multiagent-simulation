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

---

## Evaluation & Multi-Agent Unraveling Suite (`eval/`)

Full research idea and experiment specification live in [`docs/01-research-idea.md`](docs/01-research-idea.md) and [`docs/02-experiment-design.md`](docs/02-experiment-design.md).

API-ready experiment suite implementing **Exp 1 (Direct $D_0$ vs. $D_{\text{full}}$)**, **Exp 2 (Sell-Side, Short-Seller, Free-Form SEC, Checklist-SEC, CoT-Only, Oracle-SEC + Real R1 Evasion Replay)**, and **Exp 3 (`UnravelControl` Slot Gating + Cross-Round Evasion Ledger & Ablations)** over a shared deterministic financial pricing engine:

- `eval/fin_engine.py`: Tool-1 forensic ratio calculator + **Campbell–Shiller Dual-Channel DCF** + **Black–Litterman Portfolio Engine** + **Log-Odds / KL Divergence / Entropy** belief updating.
- `eval/llm_client.py`: Zero-dependency HTTP client for OpenAI-compatible (OpenAI, DeepSeek, OpenRouter, DashScope/Qwen, vLLM), Anthropic, Gemini, and offline `--mock` backends.
- `eval/slot_control.py`: `UnravelControl` Mechanism 1 (7-slot statutory trigger & satisfaction gate) + Mechanism 2 (stateful Cross-Round Evasion Ledger & Audited Silence Routing).
- `eval/agent_runner.py` & `eval/qa_session.py`: Concurrent multi-round runner with resumable JSONL checkpoints.
- `eval/metric_eval.py`: Zero-judge metrics (Directed One-Sided Recovery, Overshoot, Signed `FP-Shift`, `KL-Disturbance`, Hollander Refusal Discount, Statutory Citation Exact Match, Bootstrap 95% CIs, right-censored `num_rounds` Spearman) + 3-family Judge Ensemble with Positive/Negative controls and Krippendorff's $\alpha$.

### Quickstart (Plug in API Keys & Run)

Configure endpoints and model aliases in [`configs/eval.yml`](configs/eval.yml) and put API keys in `.env` (e.g., `OPENAI_API_KEY`, `DEEPSEEK_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, or `VLLM_BASE_URL`):

```bash
# 1. Offline end-to-end verification (zero API cost)
python -X utf8 -m unittest discover -s projects/sec_unravel/tests -v

# 2. Live 15-case smoke test (Exp 1 + Exp 2 + Exp 3 + Score)
python -X utf8 -m projects.sec_unravel.eval.run_eval \
  --config projects/sec_unravel/configs/eval.yml \
  --stage smoke --models gpt4o --limit 15

# 3. Full Exp 1 / Exp 2 / Exp 3 / Judge / Score runs (auto-resumable JSONL checkpoints)
python -X utf8 -m projects.sec_unravel.eval.run_eval --stage exp1
python -X utf8 -m projects.sec_unravel.eval.run_eval --stage exp2
python -X utf8 -m projects.sec_unravel.eval.run_eval --stage exp3
python -X utf8 -m projects.sec_unravel.eval.run_eval --stage judge
python -X utf8 -m projects.sec_unravel.eval.run_eval --stage score
```


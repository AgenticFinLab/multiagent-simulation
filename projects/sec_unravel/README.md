# SEC-Unravel Data Cleaning, Blind Masking, and Multi-Agent Unraveling Suite

Domain-isolated data pipeline and three-stage multi-agent evaluation suite for **SEC-Unravel** on top of `multiagent-simulation`. All project code, documentation, and aggregated evaluation summaries live under `projects/sec_unravel/` without modifying the domain-agnostic `masim/` core.

## 1. Data Cleaning and Anti-Lookahead Masking Pipeline (`pipeline/`)

1. **High-Yield EDGAR Discovery** (`edgar_client.py`, `thread_cleaner.py`):
   - Queries SEC EDGAR EFTS across six periodic-filing omission themes (`item303_trends`, `nongaap_q100`, `goodwill_headroom`, `amend_restatement`, `contingency_liquidity`, `segment_agg`).
   - Reads lossless `UPLOAD` and `CORRESP` plain text without truncation caps.
2. **Thread Hygiene and Filing Alignment** (`thread_cleaner.py`):
   - Excludes `Form S-1/S-3/S-4` registration-statement threads and separates substantive comment rounds from closure or extension notices.
   - Links reviewed `10-K`/`10-Q`/`20-F` filings ($D_0$) and subsequent amendments or verbatim correspondence disclosures ($D_{\text{full}}$).
3. **Structured Extraction and Masking** (`section_extract.py`, `mask_entity.py`):
   - Masks company names, tickers, CIKs, counsel signatures, and geographic cues, scales monetary figures by a constant positive factor preserving financial ratios, and shifts calendar years into relative masked periods (`20X4`, `20X5`).

```bash
python -X utf8 -m projects.sec_unravel.pipeline.run_pipeline \
  --config projects/sec_unravel/configs/pipeline.yml \
  --split post_cutoff \
  --ciks 0000846475,0001385849
```

Generated raw datasets under `projects/sec_unravel/data/` and raw `*.jsonl` checkpoint streams are gitignored.

---

## 2. Three-Stage Evaluation and BSAU Suite (`eval/`)

Full research motivation, bilateral empirical laws, and experiment specifications live in [`docs/01-research-idea.md`](docs/01-research-idea.md) and [`docs/02-experiment-design.md`](docs/02-experiment-design.md). Aggregated full-grid statistical summaries and Pareto frontier figures live in [`results/`](results/).

- `eval/fin_engine.py`: Frozen deterministic financial pricing engine (Tool-1 forensic ratio calculator, Gordon Growth dual-channel DCF, Black-Litterman portfolio optimizer, and Log-Odds / KL / Entropy belief metrics).
- `eval/role_prompts.py`: Frozen blind prompts for the CFA Investor, anti-fabrication Corporate Issuer, institutional Reviewers (`sell_side`, `short_seller`, `free_sec`, `checklist_sec`, `cot_only`, `debate_only`), 7-slot gate, and Judge Ensemble.
- `eval/cot_guard.py` & `eval/llm_client.py`: Persistent Keep-Alive HTTP/SSE client with real-time Chain-of-Thought look-ahead guardrails linked to `private_mapping.csv`.
- `eval/bsau_ctrl.py`, `eval/bsau_prompts.py`, & `eval/anchor_store.py`: **Bayesian-Sufficient Active Unraveling (`BSAU`)**, wrapping frozen `free_sec` and frozen Investor with multi-round atomic pivot exploration, relative-to-$(D, C_{t-1})$ semantic entailment sufficiency gating, and content-addressed Round-0 anchor reuse across `bsau_full`, `bsau_nodistill`, and `bsau_nofilter`.
- `eval/slot_control.py`: Legacy 7-slot statutory gate and binary evasion ledger (`unravel_full`, `unravel_nogate`, `unravel_noledger`) retained as a rule-based diagnostic baseline.
- `eval/metric_eval.py`, `eval/bilateral_eval.py`, & `eval/judge_runner.py`: Bilateral valuation MAE, bad-news and benign-clarification subset recovery, complete-filing `FP-Shift` and `Zero-Shift Rate`, 1,000-iteration CIK-clustered bootstrap 95% CIs, and isolated concurrent multi-family Judge Ensemble (`HFRR`, probe alignment, positive/negative controls, and Krippendorff's $\alpha$).

### Quickstart

Configure model endpoints in [`configs/eval.yml`](configs/eval.yml) and place `OPENROUTER_API_KEY` in `.env`:

```bash
# 1. Offline end-to-end unit and integration tests (zero API cost)
python -X utf8 -m unittest discover -s projects/sec_unravel/tests -p "test_*.py" -v

# 2. Stratified 20-case BSAU smoke verification
python -X utf8 -m projects.sec_unravel.eval.run_eval --stage pilot20

# 3. Full Exp 1 / Exp 2 / Diagnostic Exp 3 / BSAU / Judge / Score stages
python -X utf8 -m projects.sec_unravel.eval.run_eval --stage exp1
python -X utf8 -m projects.sec_unravel.eval.run_eval --stage exp2
python -X utf8 -m projects.sec_unravel.eval.run_eval --stage exp3
python -X utf8 -m projects.sec_unravel.eval.run_eval --stage bsau
python -X utf8 -m projects.sec_unravel.eval.run_eval --stage judge
python -X utf8 -m projects.sec_unravel.eval.run_eval --stage score
```

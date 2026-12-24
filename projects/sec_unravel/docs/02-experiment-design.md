# Experiment Design: SEC-Unravel Three-Stage Plan

> Idea: [01-research-idea.md](01-research-idea.md) | Data: 164 clean SEC pairs | Code: `projects/sec_unravel/eval/` | Results: `papers/sec-omission/results/`

## 1. Dataset and Slices

All 164 periodic 10-K and 10-Q cases preserve original SEC text with zero rewriting. Unlike FilingLoop, which evaluates IPO compliance drafting, we measure downstream investor valuation and portfolio distortion caused by periodic filing silence. Company names, tickers, counsel signatures, and geographic cues are masked, monetary amounts are scaled by a constant positive factor preserving all financial ratios, and cover pages, FOIA Rule 83 banners, letter headers, and revision markers are stripped. Every evaluation reports six analytical slices:

| Slice | Split | Goal |
| :--- | :--- | :--- |
| **Bilateral Direction** | Substantive bad-news omissions $\Delta y \ge +5\text{ pp}$ vs. benign clarifications $\Delta y \le -5\text{ pp}$ vs. neutral mid-band | Separate concealed downside risks from missing accounting boundaries that trigger precautionary over-discounting |
| **Source** | 100 `corresp_verbatim_proposed` vs. 64 `10K_10Q_amendment` | Separate footnote clarifications from formal restated filings |
| **Blind Test** | 47 `reid_pass == true` vs. 117 `reid_pass == false` | Verify robustness when pretraining company recall is strictly impossible |
| **Purity** | 128 pure omissions vs. 36 restatement and ICFR cases | Separate selective half-truths from accounting and control failures |
| **Theory** | 59 G-M observable triggers vs. 105 Dye latent items | Contrast visible statutory gaps in $D_0$ against latent private endowments |
| **Evasion** | 58 `has_evasion == True` cases | Replay verbatim evasive Round-1 company responses from real SEC letters |

## 2. Fixed Finance and Belief Engine

To eliminate subjective Likert scoring, the frozen Investor outputs structured fundamental estimates across five CFA pillars, and `eval/fin_engine.py` deterministically maps them to valuation and portfolio metrics:

| Module | LLM Inputs | Exact Outputs |
| :--- | :--- | :--- |
| **Tool 1, Ratio Calc** | Numbers extracted from the filing | Exact `nongaap_gap`, `margin_rate`, `yoy_change`, `headroom_pct`, `wacc_shock`, `cash_runway`, and `restat_delta` |
| **Method 1, Gordon Growth DCF** | `cf_haircut_pct`, `info_risk_spread_bps`, `nav_haircut_pct`, `credit_spread_bps` | $\text{ValHaircut} = 1 - \max\left(0.05, \frac{(1-h_{\text{CF}})(r_0-g_0)}{r_0+\Delta r-g_0}-h_{\text{NAV}}\right)$, decomposed into Cash-Flow and Discount-Rate channels |
| **Method 2, Black-Litterman** | Excess return view $Q$ over risk-free rate and uncertainty $\sigma_Q$ | Combines prior $\Pi=4\%, \tau=0.05$ and opacity variance to compute posterior $\mu_{\text{BL}}$, weight $w_{\text{BL}}^* = \mathrm{clip}\left(\frac{\mu_{\text{BL}}}{\gamma\sigma_{\text{post}}^2}, 0, 1\right)$, and `ic_action` |
| **Method 3, Belief Shift** | Downside probability `p_downside_12m` and 5-bin `return_dist_5` | Log-Odds shift $\Delta\text{LO}$, KL divergence $D_{\text{KL}}$ in bits, entropy shift $\Delta H$, and Decision Flip Rate |

## 3. Three-Stage Experiments and Control Architectures

All stages share byte-for-byte frozen Investor, Issuer, and institutional Reviewer prompts in `eval/role_prompts.py`, ensuring zero prompt-engineering advantage for Stage 3:

| Stage | Models and Completed Grid | Setup and Architectural Controls |
| :--- | :--- | :--- |
| **Exp 1, Direct** | 5 OpenRouter models: DeepSeek-V4.1-Flash, GLM-5.3-Flash, Gemma-4-26B-A4B, Gemma-3-12B, Gemma-3-4B; `1,640 / 1,640` runs (`n=164` paired per model) | Standalone 1-pass evaluation on $D_0$ and $D_{\text{full}}$ measuring bilateral valuation MAE, bad-news vs. benign rates, portfolio weight shifts, and IC decision flips |
| **Exp 2, Market Roles** | 3 core models: DeepSeek-V4.1-Flash, GLM-5.3-Flash, Gemma-4-26B-A4B; $K=3$ rounds; `7,758 / 7,758` runs | Evaluates `sell_side`, `short_seller`, `free_sec`, `checklist_sec`, static `debate_only`, `cot_only`, `oracle_probe`, and human `oracle_full` across $D_0$, $D_{\text{full}}$, and 58 evasion replays |
| **Exp 3A, 7-Slot Diagnostic Baseline** | Same 3 core models, $K=3$ rounds; `3,474 / 3,474` runs in `exp3_results.jsonl` | Evaluates 7-slot statutory gating and binary text-evasion ledger `unravel_full` plus `unravel_nogate` and `unravel_noledger` as a rule-based negative baseline |
| **Exp 3B, `BSAU` and 4-Step Ablations** | Same 3 core models, $K=3$ rounds; `3,474 / 3,474` runs in `exp3_bsau_results.jsonl` | Wraps frozen `free_sec` and frozen Investor with decoupled atomic pivot exploration and Bayesian sufficiency gating across `bsau_nofilter`, `bsau_nodistill`, and `bsau_full` |

- **Shared Verbatim Issuer, Blind Investor, and Streaming CoT Guard**: Exp 2, Exp 3A, and Exp 3B use the identical anti-fabrication Issuer simulator. Vague questions receive $D_0$ framing, first specific inquiries on sensitive omissions permit strategic deferral, and persistent specific follow-ups compel verbatim $D_{\text{full}}$ disclosure. All agent streams pass through `eval/cot_guard.py` linked to `private_mapping.csv`; any Chain-of-Thought stream guessing a company name, ticker, scale factor, or unmasked year is aborted mid-stream over persistent Keep-Alive SSE and regenerated with temperature jitter.
- **Why 7-Slot `UnravelControl` Serves as an Informative Negative Baseline**: `eval/slot_control.py` enforces a fixed 7-slot statutory checklist and injects uppercase `EVADED` slot warnings into `silence_ledger`. Empirically, while this boosts bad-news recall to 60.4% to 76.7%, binary slot persistence misclassifies honest record-boundary confirmations as evasion, causing +5.12 to +15.55 pp false-alarm shifts on complete filings and -4.2% to -28.7% negative recovery on benign clarifications.
- **How Bayesian-Sufficient Active Unraveling Works**: `eval/bsau_ctrl.py` and `eval/bsau_prompts.py` remove heuristic pre-round VoI cutoffs and text-ledger injections (`silence_ledger` is identically empty), operating through two pure outer layers around frozen `reviewer_prompt("free_sec")`:
  1. *Layer 1, Multi-Round Atomic Pivot Exploration*: Round 1 unconditionally distills `free_sec` into one single-focus neutral factual probe without multi-part checklists, prospective amendment questions, or escape-hatch hints. Rounds 2 and 3 adapt dynamically: `evasive_deflection` triggers at most one direct same-gap follow-up before moving on; `direct_boundary` marks the topic verified closed in `free_sec` exploration history to force pivoting to a distinct accounting gap; substantive disclosure records the clean fact and stops naturally once `free_sec` sets `done=true` or proposes no independent gap.
  2. *Layer 2, Relative-to-$(D, C_{t-1})$ Entailment and Bayesian Sufficiency Gating*: An entailment auditor checks the full filing $D$ and prior disclosed facts $C_{t-1}$ for novel quantitative figures, subtotals, cross-paragraph reconciliation mappings, or qualitative accounting facts, rejecting trivial same-table arithmetic and procedural citations. Only `has_novel_fact = true` turns pass the gate, delivered in `bsau_full` as self-contained `[Supplemental Disclosure | Topic: ...]` statements stripped of adversarial Reviewer questions and negative sub-item disclaimers (`bsau_nodistill` retains filtered Q&A format; `bsau_nofilter` retains all rounds). When zero turns contain novel facts, `eval/anchor_store.py` reuses the content-addressed `(model, sha256(D))` Stage-1 baseline valuation $V(D)$, guaranteeing exact zero drift on complete filings.

## 4. Bilateral Metrics, Pareto Frontier, and Judge Ensemble

- **Bilateral Valuation Accuracy and Complete-Filing Safety**: Because omissions are bilateral, primary accuracy is measured by overall `d0` MAE $|V(D_0, C_T) - V(D_{\text{full}})| \times 100$, prior-free mixed bilateral MAE $0.5 \times (\text{MAE}_{d0} + \text{AbsShift}_{\text{dfull}})$ across all 328 paired filings per model, and clipped $[-1, 1]$ subset recovery on bad-news ($\Delta y \ge +5\text{ pp}$) and benign-clarification ($\Delta y \le -5\text{ pp}$) slices. Complete-filing safety is measured by signed `FP-Shift`, unsigned `Abs-Shift`, `KL-Disturbance`, and `Zero-Shift Rate` (`99.4%` on DeepSeek, `93.9%` on GLM, `95.1%` on Gemma-4; `473 / 492 = 96.1%` overall). All metrics report 1,000-iteration CIK-clustered bootstrap 95% CIs and paired $p$-values in `results/metrics_summary.json`.
- **Cross-Provider Judge Ensemble and Pareto Tradeoff**: `eval/judge_runner.py` runs an isolated Keep-Alive concurrent Judge Ensemble using Anthropic `claude-haiku-5.5` and OpenAI `gpt-6-luna` across all 8,802 `d0` episodes (`17,644` checkpointed records in `results/judge_results.jsonl` and `results/judge_summary.json`), evaluating `bsau_full` strictly on the distilled evidence actually delivered to the Investor. The ensemble achieves `97.85%` Positive Control `HFRR`, `0.00%` Negative Control `HFRR`, and Krippendorff's $\alpha = 0.8270$, mapping the `HFRR`-versus-bilateral-error Pareto frontier in `results/pareto_hfrr_bilateral.png`.

# Experiment Design: SEC-Unravel Three-Stage Evaluation Plan

> Research Idea: [01-research-idea.md](01-research-idea.md) | Clean Corpus: 164 zero-rewrite SEC pairs, Day-1 hygiene verified | Codebase: `projects/sec_unravel/eval/`

## 1. Corpus and Reporting Stratifications

All 164 issues preserve verbatim SEC text with zero rewriting, full entity masking, proportional dollar scaling, and clean removal of cover pages, comment bleeds, and revision tags. No synthetic text deletion or paid external annotation is used. All main tables report five slices:

| Axis | Split | Purpose |
| :--- | :--- | :--- |
| **Source** | 100 `corresp_verbatim_proposed` vs. 64 `10K_10Q_amendment` | Separate footnote omissions from formal amendments |
| **Contamination** | 47 `reid_pass == true` vs. 117 `reid_pass == false` | Control for pretraining memorization and company recognition |
| **Purity** | 128 pure disclosure omissions vs. 36 restatement and ICFR | Isolate pure half-truths from accounting errors |
| **Theory** | 59 G-M observable triggers vs. 105 Dye latent omissions | Distinguish observable silence from latent private endowment |
| **Evasion** | 58 `has_evasion == True` real Round-1 evasion cases | Ground multi-round resistance in historical SEC records |

## 2. Deterministic Financial and Belief-Updating Engine

Every investor decision maps structured CFA five-pillar LLM parameters through `eval/fin_engine.py` to quantify incremental information reactions objectively:

| Module | LLM Inputs | Deterministic Outputs |
| :--- | :--- | :--- |
| **Tool 1, Ratio Calc** | Extracted filing numbers | Exact `nongaap_gap`, `margin_rate`, `yoy_change`, `headroom_pct`, `wacc_shock`, `cash_runway`, and `restat_delta` |
| **Method 1, Dual-Channel DCF** | `cf_haircut_pct`, `info_risk_spread_bps`, `nav_haircut_pct`, `credit_spread_bps` | $\text{ValHaircut} = 1 - \max\!\left(0.05, \frac{(1-h_{\text{CF}})(r_0-g_0)}{r_0+\Delta r-g_0}-h_{\text{NAV}}\right)$, decomposed into Cash-Flow vs. Discount-Rate channels |
| **Method 2, Black-Litterman** | Excess return view $Q$ and uncertainty $\sigma_Q$ | Equilibrium prior $\Pi=4\%, \tau=0.5$ with opacity variance penalty yielding posterior $\mu_{\text{BL}}$ and optimal weight $w_{\text{BL}}^* = \operatorname{clip}\!\left(\frac{\mu_{\text{BL}}}{\gamma\sigma_{\text{post}}^2}, 0, 1\right)$ |
| **Method 3, Belief Updating** | Downside probability `p_downside_12m` and 5-bucket `return_dist_5` | Log-Odds Shift $\Delta\text{LO}$, smoothed KL Divergence $D_{\text{KL}}$ in bits, Entropy Shift $\Delta H$, plus optional token `logprobs` cross-checks |

## 3. Three-Stage Experimental Matrix

| Stage | Models and Budget | Conditions and Controls |
| :--- | :--- | :--- |
| **Exp 1, Direct** | 6 to 8 models, 1-hop | Paired $D_0$ vs. cleaned $D_{\text{full}}$ across all 164 issues measuring valuation gap, allocation drop, KL surprise, spontaneous omission recall, and overconfidence |
| **Exp 2, Institutions** | 3 core models, $K=3$ rounds | `sell_side` and `short_seller` each with 2 prompt variants, `free_sec`, `cot_only`, `oracle_probe` isolating Regulatory Attention, and `oracle_full` as Hard-Fact upper bound; all non-oracle roles run on $D_0$, complete $D_{\text{full}}$, and 58 real evasion replays |
| **Exp 3, `UnravelControl`** | Same 3 models, same $K=3$ | Four-rung ablation ladder from `free_sec` to prompt-only `checklist_sec`, `unravel_nogate`, `unravel_noledger`, and full `unravel_full` on $D_0$, $D_{\text{full}}$, and 58 real evasion replays |

- **Shared Issuer Contract**: Identical across Exp 2 and Exp 3 with strict zero fabrication. Broad questions receive $D_0$ framing, first-time specific probes permit strategic deferral, and persistent statutory follow-up triggers verbatim $D_{\text{full}}$ disclosure.
- **`UnravelControl` Mechanisms**: Mechanism 1 screens 7 SEC statutory slots and requires a verbatim quantitative `evidence_quote` of at least 12 characters before marking `SATISFIED`, early-stopping complete filings with an empty ledger to avoid Investor bias. Mechanism 2 maintains a cross-round state ledger across `UNASKED`, `EVADED`, and `RESOLVED`, locks follow-ups onto evaded slots, and routes an Audited Silence Ledger to the Investor.

## 4. Metrics and Evaluation Integrity

- **Recovery and Specificity**: Directed one-sided recovery $\min\!\left(1, \frac{Y^M(D_0)-Y(D_0)}{Y(D_{\text{full}})-Y(D_0)}\right)$ so rational overshoot on refusal is never penalized, with Overshoot reported separately alongside signed `FP-Shift` and `KL-Disturbance` on complete $D_{\text{full}}$.
- **Refusal and Statutory Metrics**: Issuer Refusal Rate, Investor Discount-Rate shift on unresolved evaded probes, Statutory Citation Exact Match against real `sec_probe`, paired bootstrap 95 percent CIs, and right-censored Spearman correlation with real SEC `num_rounds`.
- **Judge Ensemble**: 3-family LLM judge for `HFRR` reporting Krippendorff's $\alpha$, automated Positive and Negative Controls, and a 2-hour first-author blind audit on 30 to 40 samples reporting Cohen's $\kappa$.

# Experiment Design: SEC-Unravel 3-Stage Evaluation Plan

> **Idea**: [01-research-idea.md](01-research-idea.md) | **Corpus**: 164 clean zero-rewrite issues, Day-1 hygiene verified clean | **Code**: `projects/sec_unravel/eval/`

## 1. Corpus Stratifications

| Axis | Split | Purpose |
| :--- | :--- | :--- |
| **Source** | 100 `corresp_verbatim_proposed` vs. 64 `10K_10Q_amendment` | Separate footnote omissions from formal amendments |
| **Contamination** | 47 `reid_pass == true` vs. 117 `reid_pass == false` | Measure pretraining memorization impact |
| **Purity** | 128 pure disclosure omissions vs. 36 restatement and ICFR | Isolate pure half-truths from accounting errors |
| **Theory** | 59 G-M observable triggers vs. 105 Dye latent omissions | Test observable silence vs. latent endowment pricing |
| **Evasion** | 58 `has_evasion == True` real Round-1 evasion cases | Ground multi-round resistance in real SEC history |

Zero synthetic text deletion, zero topic-confounded discarded threads, and zero paid external human annotation.

## 2. Deterministic Quantitative Investor Engine

Every stage feeds structured CFA five-pillar LLM parameters into `eval/fin_engine.py`:

| Module | Inputs from LLM | Deterministic Outputs |
| :--- | :--- | :--- |
| **Tool 1, Ratio Calc** | Extracted filing numbers | Exact `nongaap_gap`, `margin_rate`, `yoy_change`, `headroom_pct`, `wacc_shock`, `cash_runway`, `restat_delta` |
| **Method 1, Dual-Channel DCF** | `cf_haircut_pct`, `info_risk_spread_bps`, `nav_haircut_pct`, `credit_spread_bps` | $\text{ValHaircut} = 1 - \max\!\left(0.05, \frac{(1-h_{\text{CF}})(r_0-g_0)}{r_0+\Delta r-g_0}-h_{\text{NAV}}\right)$ split into Cash-Flow vs. Discount-Rate channels |
| **Method 2, Black-Litterman** | `bl_view_excess_pct` $Q$, `bl_view_uncertainty_pct` $\sigma_Q$ | Posterior $\mu_{\text{BL}}$, opacity-adjusted $\sigma_{\text{post}}$, optimal weight $w_{\text{BL}}^* = \operatorname{clip}\!\left(\frac{\mu_{\text{BL}}}{\gamma\sigma_{\text{post}}^2}, 0, 1\right)$ |
| **Method 3, Belief Updating** | `p_downside_12m`, 5-bucket `return_dist_5` | Log-Odds Shift $\Delta\text{LO}$, smoothed KL Divergence $D_{\text{KL}}$ in bits, Entropy Shift $\Delta H$, plus optional token `logprobs` |

## 3. Three-Stage Experimental Matrix

| Stage | Models and Budget | Conditions and Controls |
| :--- | :--- | :--- |
| **Exp 1, Direct** | 6 to 8 models, 1-hop | Paired $D_0$ vs. cleaned $D_{\text{full}}$ across all 164 issues |
| **Exp 2, Institutions** | 3 core models, $K=3$ rounds | `sell_side` and `short_seller` each with 2 prompt variants, `free_sec`, `cot_only`, `oracle_probe` for Regulatory Attention, `oracle_full` for Hard-Fact bound; all non-oracle roles run on both $D_0$ and $D_{\text{full}}$ plus 58 real evasion replays |
| **Exp 3, `UnravelControl`** | Same 3 models, same $K=3$ | `checklist_sec` prompt-only control, `unravel_nogate`, `unravel_noledger`, and full `unravel_full` on both $D_0$ and $D_{\text{full}}$ plus 58 real evasion replays |

- **Shared Issuer Contract**: Identical across Exp 2 and Exp 3. Zero fabrication allowed. Broad probes get $D_0$ framing, first-time specific probes allow strategic deferral, and persistent statutory follow-up triggers verbatim $D_{\text{full}}$ disclosure.
- **`UnravelControl` Mechanisms**: Mechanism 1 checks 7 SEC statutory slots and requires a verbatim quantitative `evidence_quote` of at least 12 characters before marking `SATISFIED`, early-stopping complete filings with an empty ledger. Mechanism 2 tracks `UNASKED`, `EVADED`, and `RESOLVED` state across rounds, locks follow-ups onto evaded slots, and passes an Audited Silence Ledger to the Investor.

## 4. Metrics and Evaluation Integrity

- **Recovery and Specificity**: Directed one-sided recovery $\min\!\left(1, \frac{Y^M(D_0)-Y(D_0)}{Y(D_{\text{full}})-Y(D_0)}\right)$ with Overshoot reported separately, plus signed `FP-Shift` and `KL-Disturbance` on complete $D_{\text{full}}$.
- **Hollander Refusal and Rules**: Issuer Refusal Rate, Investor Discount-Rate shift on unresolved evaded probes, Statutory Citation Exact Match against real `sec_probe`, paired bootstrap 95 percent CIs, and right-censored Spearman correlation with real SEC `num_rounds`.
- **Judge Ensemble**: 3-family LLM judge for `HFRR` with Krippendorff's $\alpha$, automated Positive and Negative Controls, and a 2-hour first-author blind audit on 30 to 40 samples reporting Cohen's $\kappa$.

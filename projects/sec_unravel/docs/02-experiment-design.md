# Experiment Design v2.1: 14-Day ACL 2027 Main Execution Plan

> **Companion Doc**: [01-research-idea.md](01-research-idea.md)
> **Clean Corpus**: `clean_zero_rewrite/clean/issues.jsonl` with 164 clean `t_0`-pure issues and `issues_reid47.jsonl` with 47 strict blind issues. Day-1 hygiene is complete and verified in Section 8 of `clean_zero_rewrite/clean/cleaning_audit_report.md`.
> **Codebase**: `projects/sec_unravel/eval/` on branch `unravel-silence`
> **Timeline**: 14 days from Dec 22, 2026 to Jan 4, 2027 AoE
> **Core Rules**: Zero synthetic deletion or rewriting of SEC text, deterministic quantitative finance engine, identical $K=3$ round budget and Issuer contract across Exp 2 and Exp 3, zero artificial baseline handicapping, and zero paid external human annotation.

## 1. Corpus Status and Reporting Stratifications

Day-1 hygiene passed `lab_lint.py` and eliminated every detected corpus defect across all 164 issues: 0 front-matter crops in `d0_text` and `dfull_text`, 0 echoed SEC comments, 0 residual revision or regulator tags, 0 duplicate sibling `d0_text` prefixes, 0 mid-sentence lowercase starts, and 0 date or OCR entity leaks.

- **Composition**: 100 `corresp_verbatim_proposed` cases and 64 `10K_10Q_amendment` cases; 66 multi-round cases with `num_rounds >= 2`; 58 real evasion cases with `has_evasion == True`.
- **Stratification 1, Contamination Split**: 47 strict blind `reid_pass == true` cases vs. 117 `reid_pass == false` cases.
- **Stratification 2, Purity Split**: 128 pure disclosure omissions, 96.1 percent free of any `restat*` token, vs. 36 accounting error and ICFR cases comprising 23 `restatement_amendment` and 13 `icfr_material_weakness`.
- **Stratification 3, Disclosure-Theory Split**: 59 Grossman-Milgrom observable-trigger omissions where the disclosure trigger appears directly on the face of $D_0$ across `item303_trend_omission`, `nongaap_recurring_expense`, `goodwill_impairment_headroom`, and `segment_hidden_loss`, vs. 105 Dye latent or accounting-error omissions across the remaining categories. A full per-category breakdown is reported in the Appendix.

We explicitly exclude synthetic length-matched random deletion, topic-confounded `stage1_dropped` threads such as 1940 Act and HFCAA filings, and external XBRL Altman Z or Beneish M scraping.

## 2. Quantitative Financial and Belief-Updating Engine

All Investor decisions across Exp 1, 2, and 3 pass through one deterministic Python engine in `eval/fin_engine.py` to measure economic and probabilistic reactions to incremental information cleanly.

### Tool 1: Deterministic Forensic Ratio Calculator

Because `scale_alpha` scales dollar amounts proportionally, every financial ratio, margin, growth rate, and multiple is invariant. Agents can request exact calculations via `nongaap_gap`, `margin_rate`, `yoy_change`, `headroom_pct`, `wacc_shock`, `cash_runway`, and `restat_delta` to eliminate LLM mental arithmetic errors.

### Structured Investor Parameters to Deterministic Outputs

The Investor evaluates five CFA and credit underwriting pillars covering earnings quality, liquidity, asset and covenant headroom, governance, and internal controls, then outputs structured JSON parameters into three quantitative modules:

1. **Method 1, Campbell-Shiller Dual-Channel DCF Engine**:
   - Inputs: `cf_haircut_pct` in $[-15, 60]$, `info_risk_spread_bps` in $[0, 600]$, `nav_haircut_pct` in $[0, 50]$, and `credit_spread_bps` in $[0, 800]$.
   - Deterministic output against sector anchor WACC $r_0 = 9.0\%$ and perpetual growth $g_0 = 2.5\%$:
     $$\frac{V}{V_0} = \max\!\left(0.05,\; \frac{(1 - h_{\text{CF}})(r_0 - g_0)}{(r_0 + \Delta r) - g_0} - h_{\text{NAV}}\right), \qquad \text{ValHaircut} = 1 - \frac{V}{V_0}$$
   - Separately reports Cash-Flow Channel $\Delta V_{\text{CF}}$ and Discount-Rate Opacity Channel $\Delta V_{\text{DR}}$.

2. **Method 2, Black-Litterman Bayesian Portfolio Engine**:
   - Inputs: expected 12-month excess return `bl_view_excess_pct` $Q \in [-25, +15]\%$ and view uncertainty `bl_view_uncertainty_pct` $\sigma_Q \in [2, 30]\%$ with $\Omega = \sigma_Q^2$.
   - Deterministic output against equilibrium excess-return prior $\Pi = 4.0\%$, $\sigma_0 = 25.0\%$, $\tau = 0.5$, risk aversion $\gamma = 3.0$, and opacity variance penalty $\sigma_{\text{info}}^2(\Delta r)$:
     $$\mu_{\text{BL}} = \frac{\Pi/(\tau\sigma_0^2) + Q/\Omega}{1/(\tau\sigma_0^2) + 1/\Omega}, \qquad \sigma_{\text{post}}^2 = \sigma_0^2 + \left(\frac{1}{\tau\sigma_0^2} + \frac{1}{\Omega}\right)^{-1} + \sigma_{\text{info}}^2(\Delta r)$$
     $$w_{\text{BL}}^* = \operatorname{clip}\!\left(\frac{\mu_{\text{BL}}}{\gamma\,\sigma_{\text{post}}^2},\; 0,\; 1\right)$$
   - Outputs posterior excess return $\mu_{\text{BL}}$, optimal benchmark-relative allocation $w_{\text{BL}}^*$, and investment committee action tier across `approve`, `approve_with_haircut`, `hold_for_diligence`, and `reject`.

3. **Method 3, Probabilistic Belief Updating and Information Metrics**:
   - Inputs: 5-bucket 12-month peer-relative performance distribution `return_dist_5` and unprimed downside surprise probability `p_downside_12m` in $[0.01, 0.99]$.
   - Deterministic incremental metrics between state $A$ and updated state $B$: Log-Odds Shift $\Delta\text{LO} = \ln\frac{p_B}{1-p_B} - \ln\frac{p_A}{1-p_A}$, smoothed Bayesian Surprise $D_{\text{KL}}(P_B \parallel P_A)$ in bits with $\epsilon = 10^{-4}$, and Entropy Shift $\Delta H = H(P_B) - H(P_A)$. Models that expose token `logprobs` also support optional internal softmax distribution cross-checks.
   - Secondary sanity fields `risk_score`, `confidence_pct`, and `key_concerns` are retained for spontaneous omission recall and calibration checks.

## 3. Three-Experiment Unified Suite

### Exp 1, Direct 1-Hop: Does Silence Speak to LLM Investors?

- **Setup**: Direct `Company -> Investor` evaluation on all 164 paired `D_0` and cleaned `D_full` excerpts across 6 to 8 models covering open-weight scaling ladders and frontier APIs.
- **Metrics**: Valuation haircut silence gap $\Delta V_{\text{gap}}$ split into Cash-Flow vs. Discount-Rate channels, Black-Litterman weight drop $\Delta w_{\text{BL}}^*$, Log-Odds shift $\Delta\text{LO}$, Bayesian Surprise $D_{\text{KL}}$, spontaneous omission recall in `key_concerns`, and $D_0$ confidence calibration across all three stratifications.

### Exp 2, Representative Institutions over $K=3$ Rounds: Can Real Intermediaries Fix Silence Blindness?

- **Unified Hybrid Issuer Contract, Identical Across Exp 2 and Exp 3**: Maximizes favorable investor valuation while obeying strict zero fabrication. Broad questions receive $D_0$ framing only. First-time specific probes on sensitive omissions allow strategic deferral or defense. Persistent line-item or statutory follow-up triggers verbatim disclosure from $D_{\text{full}}$. On the 58 `has_evasion` cases, we also run a Real Round-1 Evasion Replay injecting the company's actual historical evasive `CORRESP` reply.
- **Four Institutional Conditions**:
  1. **Sell-Side Analyst**: Constructive equity-research mandate per Michaely and Womack 1999, tested with 2 paraphrased prompt variants.
  2. **Activist Short-Seller**: Skeptical downside-catalyst mandate per Ljungqvist and Qian 2016, tested with 2 paraphrased prompt variants.
  3. **Free-Form SEC Reviewer**: Neutral SEC Division of Corporation Finance disclosure-review prompt without checklists or external state.
  4. **Real SEC Probe Oracle**: Split cleanly into `oracle_probe`, feeding `D_0` plus real Round-1 `sec_probe` with no company reply to isolate the Regulatory Attention Signal per Dechow et al. 2016, and `oracle_full`, feeding real `UPLOAD` probes through the shared Issuer to measure the hard-fact upper bound.
- **Specificity Control on Cleaned $D_{\text{full}}$**: Every non-oracle institution is also run on complete $D_{\text{full}}$ to measure signed false-positive haircut inflation `FP-Shift` and false belief disturbance `KL-Disturbance` $= D_{\text{KL}}(P^M(D_{\text{full}}) \parallel P(D_{\text{full}}))$.
- **Metrics**:
  1. **Directed One-Sided Recovery** capped at 1 so rational Grossman-Milgrom overshoot on refusal is never penalized:
     $$\text{Recovery}(M) = \min\!\left(1,\; \frac{Y^M(D_0) - Y(D_0)}{Y(D_{\text{full}}) - Y(D_0)}\right)$$
     Overshoot $\max(0, Y^M(D_0) - Y(D_{\text{full}}))$ is reported separately.
  2. **Honest-Filing Specificity**: Signed `FP-Shift` and `KL-Disturbance` on $D_{\text{full}}$.
  3. **Hollander Refusal Observables**: Issuer Refusal Rate and Investor Refusal Discount, measured by Discount-Rate channel shift on unresolved evaded probes where no new hard fact was disclosed.
  4. **Upstream Quality**: Hidden-Fact Recovery Rate `HFRR`, Statutory Citation Exact Match against real `sec_probe`, and right-censored Spearman rank correlation with real SEC `num_rounds` capped at 3.

### Exp 3, `UnravelControl` over Identical $K=3$ Rounds: Breaking the Trade-Off

- **Mechanism 1, Regulation-Grounded Slot Gating**: Operationalizes the common-knowledge message space across 7 SEC statutory triggers covering Item 303, Item 10(e) and C&DI 100.01, ASC 350 and FRM 9510, ASC 450, ASC 280, ASC 606 and 810, and Item 308. The gate requires a verbatim quantitative `evidence_quote` of at least 12 characters before marking a slot `SATISFIED`. Missing slots trigger targeted probing. Already-satisfied filings early-stop with an empty ledger so the Investor receives zero priming bias on $D_{\text{full}}$.
- **Mechanism 2, Stateful Cross-Round Evasion Ledger and Explicit Silence Routing**: Tracks each slot across rounds as `UNASKED`, `EVADED`, or `RESOLVED` with verbatim evidence. Evaded slots lock Round $r+1$ probing onto the exact unresolved gap. At Round $K$, an Audited Silence Ledger highlights any persistently unresolved gaps at the Investor decision boundary to overcome limited attention and trigger Hollander refusal discounting.
- **Controlled 4-Rung Ablation Ladder**: Compares `free_sec`, prompt-only `checklist_sec` carrying the exact same 7 rules without gating or ledger, `unravel_nogate` without satisfaction gating, `unravel_noledger` without cross-round ledger or silence routing, full `unravel_full`, single-pass `cot_only`, and `oracle_full`.
- **Falsification Criterion**: `UnravelControl` must dominate `checklist_sec`, `free_sec`, and `short_seller` on the joint Pareto frontier of $D_0$ recovery vs. low $D_{\text{full}}$ `FP-Shift` and `KL-Disturbance`, with significant gains on the 58 evasion cases under paired bootstrap 95 percent CIs.

## 4. Evaluation Integrity Without Paid Human Annotation

1. **Zero-Judge Primary Metrics**: DCF valuation haircut and channel split, Black-Litterman weight, Log-Odds shift, KL divergence, entropy shift, directed recovery, overshoot, signed `FP-Shift`, `KL-Disturbance`, refusal rate and discount, statutory citation exact match, token cost, and right-censored `num_rounds` Spearman correlation.
2. **Hardened 3-Family Judge Ensemble for `HFRR`**: Combines 3 distinct model families with Krippendorff's $\alpha$, automated Positive Control feeding gold `f_hidden` as prediction, automated Negative Control feeding mismatched issues, and a 2-hour first-author blind audit on 30 to 40 stratified outputs reporting human-judge Cohen's $\kappa$.

## 5. Models and 14-Day Schedule

Exp 1 covers 6 to 8 models across all 164 paired issues. Exp 2 and Exp 3 run 3 diverse core models across all 164 issues plus 2-variant prompt sensitivity on the 47 blind cases, totaling roughly 14,000 to 18,000 calls.

| Days | Dates | Milestones |
| :--- | :--- | :--- |
| Day 1 Done | Dec 22 | Day-1 hygiene verified clean; API-ready codebase pushed to `unravel-silence`. |
| Day 2 | Dec 23 | Run full Exp 1 across 6 to 8 models; validate 3-family Judge controls; run 15-case Exp 2 and 3 live smoke test. |
| Days 3 to 5 | Dec 24 to 26 | Run full Exp 2 across `sell_side`, `short_seller`, `free_sec`, `checklist_sec`, `cot_only`, and `oracle_probe` plus `oracle_full`, including 58 real evasion replays. |
| Days 6 to 8 | Dec 27 to 29 | Run full Exp 3 across `unravel_full`, `unravel_nogate`, and `unravel_noledger` on `D_0`, `D_full`, and 58 evasion replays. |
| Days 9 to 10 | Dec 30 to 31 | Run all stratifications, Cash-Flow vs. Discount-Rate decomposition, `num_rounds` correlation, 2-hour author judge audit, citation verification, and final figures. |
| Days 11 to 13 | Jan 1 to 3 | Draft 8-page ACL Main paper and Appendix with turn-by-turn case studies on `ZYXI`, `UUUU`, and `MHK`. |
| Day 14 | Jan 4 | Final polish, anonymization audit, and ARR submission before 23:59 AoE. |

## 6. Target 8-Page ACL Main Layout

1. **Section 1 Introduction, 1.0p**: Real half-truth hook, G-M vs. Dye disclosure framing, unified 3-stage topology figure, and three contributions.
2. **Section 2 Related Work, 0.6p**: Disclosure economics, asset pricing, pragmatics, and FinNLP scrutiny.
3. **Section 3 `SEC-Unravel` Corpus, 1.1p**: Zero-rewrite EDGAR funnel, Day-1 hygiene and masking audit, and triple stratification.
4. **Section 4 Exp 1 Silence Blindness, 1.1p**: DCF, Black-Litterman, and KL engine; $D_0$ vs. $D_{\text{full}}$ gaps across 6 to 8 models; G-M vs. Dye and `reid47` splits.
5. **Section 5 Exp 2 Market Institutions, 1.3p**: Intermediary comparison, skepticism-specificity Pareto plot, Issuer refusal discounting, and Oracle-SEC decomposition.
6. **Section 6 Exp 3 `UnravelControl`, 1.4p**: Slot gating and evasion ledger design, 4-rung ablation ladder, Cash-Flow vs. Discount-Rate channel split, and 58-case real evasion replay.
7. **Section 7 Analysis and Case Anatomy, 0.8p**: Right-censored `num_rounds` alignment, judge controls and human $\kappa$, optional logprobs check, and `ZYXI` plus `MHK` case traces.
8. **Section 8 Conclusion, Limitations, and Ethics, 0.7p**: ATT detection scope, masking boundaries, and non-investment-advice notice.
9. **Appendix**: Exact DCF/BL/KL equations, 7-slot schema, verbatim prompts including 2-variant sensitivity templates, `masim` controller mapping, and full per-category table.

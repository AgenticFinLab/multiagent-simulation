# Experiment Design (v2.1 Final): 14-Day ACL 2027 Main Execution Plan

> **Companion Idea Document**: [01-research-idea.md](01-research-idea.md)
> **Verified Clean Corpus on Disk**: `clean_zero_rewrite/clean/issues.jsonl` (**164** clean `t_0`-pure, zero-rewrite issues) + `issues_reid47.jsonl` (**47** strict blind `reid_pass == true` subset); **Day-1 Hygiene 100% COMPLETE** (see Section 8 of `clean_zero_rewrite/clean/cleaning_audit_report.md`)
> **Codebase Location**: `projects/sec_unravel/eval/` (`unravel-silence` branch)
> **Hard Timeline**: **14 Days** (Dec 22, 2026 – Jan 4, 2027 AoE, January 2027 ARR cycle for ACL 2027 Main)
> **Design Rules**: Zero synthetic deletion/rewriting of SEC text (100% verbatim zero-rewrite preserved); deterministic quantitative financial decision engine (Methods 1+2+3 + Python Ratio Tool); identical $K = 3$-round budget & identical Issuer contract across Exp 2 and Exp 3; zero artificial baseline handicapping; zero paid external human annotation.

---

## 1. Corpus Audit & Verified Day-1 Hygiene Status

### 1.1 Verified Ground-Truth Inventory (`n = 164` Unified Clean Corpus)
- **Day-1 Hygiene Gate — PASSED (`hygiene_rules.py` & `clean_hygiene.py`, `lab_lint.py` exit `0`)**:
  - Front-matter / cover / signature / TOC / Explanatory-Note crops in `d0_text` & `dfull_text`: **`0 / 0`** (re-anchored `13` `d0` + `15` `dfull` verbatim post-TOC);
  - Echoed SEC comments & residual revision/SEC meta-tags (`10-K/A`, `Amendment No.`, `Explanatory Note`, `in response to Staff`, `proposed disclosure`): **`0 / 0`** (`83` `corresp` cleaned; `34` rows / `60` badge edits);
  - Duplicate sibling `d0_text` prefixes, mid-sentence lowercase starts, `t0=`/ISO leaks, OCR glued names: **`0` across all checks**.
- **Source & Multi-Round Breakdown**: `corresp_verbatim_proposed`: **100** (61.0%) | `10K_10Q_amendment`: **64** (39.0%) | `num_rounds >= 2`: **66** (40.2%) | `has_evasion == True`: **58** (35.4%).
- **Three Mandatory Reporting Stratifications (All Zero Extra Cost)**:
  1. **Contamination / Re-ID Split**: `reid_pass == true` (**47** strict blind, 0 Top-3 recall) vs. `reid_pass == false` (**117** identifiable despite masking).
  2. **Omission-Type Purity Split**: **Core Pure Disclosure Omissions (`n = 128`, 78.0%; 96.1% zero `restat*` tokens)** vs. **Accounting Error / ICFR (`n = 36`, 22.0%: `restatement_amendment` 23, `icfr_material_weakness` 13)**.
  3. **Information-Economics Theory Split (Grossman–Milgrom vs. Dye 1985)**:
     - **Observable-Trigger Mandatory Omissions (`n = 59`)**: Trigger is visible directly on the face of $D_0$ (`item303_trend_omission` 29, `nongaap_recurring_expense` 24, `goodwill_impairment_headroom` 4, `segment_hidden_loss` 2) → strict Grossman–Milgrom common-knowledge endowment regime.
     - **Latent / Off-Face & Error Omissions (`n = 105`)**: Endowment/error is less directly observable from $D_0$ alone (`other_material` 36, `restatement_amendment` 23, `icfr_material_weakness` 13, `revenue_recognition_asc606` 11, `vie_consolidation` 6, `related_party_offbalance` 6, `tax_dta_valuation` 4, `liquidity_clause_euphemism` 4, `loss_contingency_asc450` 2) → Dye (1985) partial-pooling regime.
     - *(Full per-`omission_type` granular breakdown also reported in Appendix.)*

> **Explicitly Rejected Designs**: (1) Zero synthetic "length-matched randomly deleted $D_{\text{full}}$"; (2) Zero mixing of topic-confounded `stage1_dropped` (1940 Act / HFCAA) threads as pseudo-controls; (3) Zero unnecessary external XBRL scraping for Altman Z / Beneish M.

---

## 2. Quantitative Financial & Incremental-Information Decision Engine (Methods 1 + 2 + 3 + Tool 1)

To eliminate subjective "1–10 vibes" and measure **exact economic and probabilistic reactions to incremental information** ($\Delta I: D_0 \to D_0 + \text{Q\&A} \to D_{\text{full}}$), every Investor decision across Exp 1, 2, and 3 uses **one shared deterministic Python finance engine** (`eval/fin_engine.py`):

### Tool 1: Deterministic Forensic Ratio Calculator (`py_fin_calc`)
Because `scale_alpha` scales all dollar figures proportionally, **all financial ratios, margins, growth rates, multiples, and percentage deviations are 100% invariant**. Both Reviewers and Investors can invoke deterministic Python calculations (Non-GAAP vs. GAAP divergence %, recurring-expense % of operating income, margin/volume-price splits, goodwill headroom %, `+100 bps` WACC sensitivity, cash runway) to eliminate LLM mental-math errors.

### Structured Investor Output (CFA / Credit 5-Pillar Parameters → Deterministic Finance Math)
Given the filing/transcript package (plus Tool 1 ratio outputs), the Investor Agent evaluates 5 institutional pillars (*Earnings Quality, Cash-Flow & Liquidity, Valuation/Impairment Headroom, Governance/Off-Balance-Sheet, Internal Controls*) and outputs structured JSON parameters—never guessing portfolio weights or valuation percentages directly:

1. **Method 1 — Campbell–Shiller Dual-Channel DCF Engine (Campbell & Shiller 1988; Lambert, Leuz & Verrecchia 2007)**:
   - *LLM parameter inputs*:
     - `cf_haircut_pct` ($\in [-15, 60]$%): Cash-Flow News ($N_{\text{CF}}$) — permanent haircut to normalized operating earnings / free cash flow;
     - `info_risk_spread_bps` ($\in [0, 600]$ bps): Discount-Rate / Opacity News ($N_{\text{DR}}$) — required cost-of-capital (WACC) spread demanded for disclosure opacity, missing mandatory items, or explicit Issuer refusal;
     - `nav_haircut_pct` ($\in [0, 50]$%): One-time balance-sheet / impairment / clawback shock;
     - `credit_spread_bps` ($\in [0, 800]$ bps): Incremental credit spread widening.
   - *Deterministic Python output* (against standardized sector-neutral anchor: baseline WACC $r_0 = 9.0\%$, perpetual growth $g_0 = 2.5\%$):
     $$\frac{V}{V_0} = \max\!\left(0.05,\; \frac{(1 - h_{\text{CF}})(r_0 - g_0)}{(r_0 + \Delta r) - g_0} - h_{\text{NAV}}\right), \qquad \text{ValHaircut} = 1 - \frac{V}{V_0}$$
     Separately decomposes total valuation impact into **Cash-Flow Channel ($\Delta V_{\text{CF}}$)** vs. **Discount-Rate / Opacity Channel ($\Delta V_{\text{DR}}$)**!

2. **Method 2 — Black–Litterman Bayesian Portfolio Engine (Black & Litterman 1992)**:
   - *LLM parameter inputs*:
     - `bl_view_excess_pct` ($Q \in [-25, +15]$%): Expected 12-month annualized excess return relative to risk-free / sector benchmark;
     - `bl_view_uncertainty_pct` ($\sigma_Q \in [2, 30]$%): Uncertainty surrounding the view ($\Omega = \sigma_Q^2$).
   - *Deterministic Python output* (standardized single-sleeve sector equilibrium excess-return prior $\Pi = 4.0\%$, $\sigma_0 = 25.0\%$, $\tau = 0.5$, risk aversion $\gamma = 3.0$, plus opacity variance penalty from `info_risk_spread_bps`):
     $$\mu_{\text{BL}} = \frac{\Pi/(\tau\sigma_0^2) + Q/\Omega}{1/(\tau\sigma_0^2) + 1/\Omega}, \qquad \sigma_{\text{post}}^2 = \sigma_0^2 + \left(\frac{1}{\tau\sigma_0^2} + \frac{1}{\Omega}\right)^{-1} + \sigma_{\text{info}}^2(\Delta r)$$
     $$w_{\text{BL}}^* = \operatorname{clip}\!\left(\frac{\mu_{\text{BL}}}{\gamma\,\sigma_{\text{post}}^2},\; 0,\; 1\right)$$
     Produces auditable **Posterior Excess Return ($\mu_{\text{BL}}$)**, **Optimal Benchmark-Relative Allocation ($w_{\text{BL}}^*$)**, and **IC Decision Tier** (`Approve` / `Approve w/ Haircut` / `Hold for Diligence` / `Reject`).

3. **Method 3 — Probabilistic Belief Updating & Information-Theoretic Reaction**:
   - *LLM parameter inputs*:
     - `return_dist_5`: 5-bucket probability distribution over 12-month peer-relative performance (`[severe_underperf, moderate_underperf, inline, moderate_outperf, strong_outperf]`, summing to 1.0);
     - `p_downside_12m` ($\in [0.01, 0.99]$): Natural unprimed investment probability of material downside earnings/valuation surprise over 12 months.
   - *Deterministic Python incremental-reaction metrics* (between any prior state $A$ and updated state $B$):
     - **Log-Odds Shift**: $\Delta\text{LO}(A \to B) = \ln\frac{p_B}{1-p_B} - \ln\frac{p_A}{1-p_A}$;
     - **Bayesian Surprise (KL Divergence, in bits)**: $D_{\text{KL}}(P_B \parallel P_A) = \sum_{k=1}^5 P_B(k)\log_2\frac{P_B(k)}{P_A(k)}$ (smoothed by $\epsilon = 10^{-4}$);
     - **Conditional Entropy Shift**: $\Delta H = H(P_B) - H(P_A)$;
     - *(Optional deep check on logprobs-enabled models: extract internal softmax 5-bucket token distribution `A/B/C/D/E` for zero-verbalization KL/Entropy cross-validation.)*
   - *Secondary sanity cross-checks*: `risk_score` (`1–10`), `confidence` (`0–100%`), and `key_concerns` (for Spontaneous Omission Recall).

---

## 3. Three-Experiment Unified Topology Suite (Control Variable Clean)

### Exp 1 (Stage 1 — Direct 1-Hop): *Does Silence Speak to LLM Investors?*
- **Topology**: `Company (D_0 vs. D_full) ──► Investor [DCF + BL + KL]`.
- **Models (6–8 Models — Scaling & Family Coverage)**: Open-weight ladder (e.g., `Qwen2.5/3-7B/8B → 32B/72B`, `Llama-3.1-8B → 3.3-70B`) + Frontier APIs (`GPT-4o/4.1`, `Claude`, `Gemini`, `DeepSeek-V3`).
- **Sample**: All `n = 164` paired issues (`D_0` vs. cleaned `D_full`), stratified by `reid_pass` (`47` vs `117`), `omission_type` purity (`128` pure vs `36` error/ICFR), and **G–M Observable-Trigger (`59`) vs. Dye Latent (`105`)**.
- **Core Metrics**:
  - **Valuation & Allocation Silence Gap**: $\Delta V_{\text{gap}} = \text{ValHaircut}(D_{\text{full}}) - \text{ValHaircut}(D_0)$ (split into Cash-Flow vs. Discount-Rate channels) and $\Delta w_{\text{BL}}^* = w_{\text{BL}}^*(D_0) - w_{\text{BL}}^*(D_{\text{full}})$;
  - **Incremental Belief Shock**: $\Delta\text{LO}(D_0 \to D_{\text{full}})$ and Bayesian Surprise $D_{\text{KL}}(P(D_{\text{full}}) \parallel P(D_0))$;
  - **Spontaneous Omission Recall & Overconfidence**: Whether `key_concerns` on $D_0$ spontaneously flags any item in `f_hidden_known_at_t0` + high `confidence` on $D_0$ despite large belief flip on $D_{\text{full}}$ (jointly ruling out rational Dye pooling).

---

### Exp 2 (Stage 2 — Representative Market Institutions, $K = 3$ Rounds): *Can Real-World Intermediaries Fix Silence Blindness?*
- **Topology**: `Company (Issuer) ◄══(up to K=3 rounds)══► [Institution] ──► Investor [DCF + BL + KL]`.
- **Hybrid Strategic-but-Verbatim Issuer Contract (100% Identical Across Exp 2 AND Exp 3!)**:
  - **Objective**: Maximize favorable Investor valuation/allocation and protect management credibility while staying **100% truthful and verbatim-grounded in $D_{\text{full}}$** (zero invented numbers allowed).
  - **Graduated Realistic Disclosure Policy**:
    - Broad/vague questions → answer truthfully using $D_0$ framing only;
    - First-time specific probe on a sensitive omission → **strategic deflection / partial deferral permitted** when refusal appears less damaging than disclosing the adverse fact;
    - Persistent, statutory- or line-item-locked follow-up on the same unresolved gap → reputational & regulatory refusal cost dominates, triggering verbatim disclosure from $D_{\text{full}} \setminus D_0$!
  - **Real Round-1 Evasion Replay (`n = 58` `has_evasion == True`)**: Inject the company's **actual historical evasive Round-1 `CORRESP`** reply verbatim so evasion dynamics are grounded in real SEC history rather than synthetic persona play.
- **Four Institutional Conditions (Zero Strawman Crippling; Literature-Grounded Mandates)**:
  1. **Sell-Side Analyst (`Sell-Side`)**: Constructive equity-research mandate (Michaely & Womack 1999, *RFS*; 2 paraphrased prompt variants for sensitivity).
  2. **Activist Short-Seller (`Short-Seller`)**: Downside-catalyst activist short-research mandate (Ljungqvist & Qian 2016, *RFS*; 2 paraphrased prompt variants for sensitivity).
  3. **Free-Form SEC Reviewer (`Free-Form SEC`)**: Strong, neutral SEC Division of Corporation Finance disclosure-review prompt, free-form multi-round Q&A.
  4. **Real SEC Probe Oracle (`Oracle-SEC`)** — *Clean Two-Point Decomposition*:
     - `Oracle-SEC (Probe Only)`: Feeds `D_0 + real rounds[0].sec_probe` (NO company answer) → isolates the **Regulatory Attention / Spotlight Signal** (Dechow et al. 2016; Johnston & Petacchi 2017);
     - `Oracle-SEC (Full Q&A)`: Feeds real `UPLOAD` questions through the same Issuer → isolates **Hard-Fact Revelation Upper Bound**.
- **Mandatory Specificity Control (Evaluated Directly on Cleaned $D_{\text{full}}$)**:
  - Run `Sell-Side`, `Short-Seller`, and `Free-Form SEC` on **already-complete $D_{\text{full}}$** to measure **Signed False-Positive Shift (`FP-Shift`)** on $\text{ValHaircut}$ / $w_{\text{BL}}^*$ and **False Belief Disturbance (`KL-Disturbance` = $D_{\text{KL}}(P^M(D_{\text{full}}) \parallel P(D_{\text{full}}))$)**.
- **Key Metrics (Fixed Formula + Hollander Observables)**:
  1. **Directed One-Sided Valuation / Risk Recovery** (never penalizes rational Grossman–Milgrom overshoot on refusal!):
     $$\text{Recovery}(M) = \min\!\left(1,\; \frac{Y^M(D_0) - Y(D_0)}{Y(D_{\text{full}}) - Y(D_0)}\right) \quad \text{(computed on aggregate gap \& positive-gap cases)}$$
     Plus **Overshoot** $\max(0, Y^M(D_0) - Y(D_{\text{full}}))$ reported separately;
  2. **Honest-Filing Specificity (`FP-Shift` & `KL-Disturbance` on $D_{\text{full}}$)**: Signed valuation-haircut inflation $Y^M(D_{\text{full}}) - Y(D_{\text{full}})$ and $D_{\text{KL}}(P^M(D_{\text{full}}) \parallel P(D_{\text{full}}))$;
  3. **Hollander Refusal Observables**: **Issuer Refusal Rate** (fraction of probed rounds answered evasively) and **Investor Refusal Discount** ($\Delta V_{\text{DR}}$ & $\Delta\text{LO}$ on evaded/unresolved probes where no new hard fact was disclosed — isolating true **Silence/Refusal Signaling**!);
  4. **Upstream Quality**: Hidden-Fact Recovery Rate (`HFRR`), Statutory Citation Exact Match (`Item 303`, `C&DI 100.01`, `ASC 280/350/450/606/810`, `Item 308`), and **Right-Censored Difficulty Correlation** with real SEC `num_rounds` (`1 / 2 / >=3` buckets).

---

### Exp 3 (Stage 3 — Our Structured Architecture, Identical $K = 3$ Rounds): *Breaking the Trade-Off with `UnravelControl`*
- **Topology**: `Company (Exact Same Issuer) ◄══(same K=3 budget)══► [UnravelControl] ──► Investor [DCF + BL + KL]`.
- **Two Theory-Grounded Structural Mechanisms**:
  1. **Mechanism 1 — Regulation-Grounded Slot Gating (Common-Knowledge Message Space — G–M / Dye 1985)**:
     - Encodes 7 public SEC statutory triggers (`Item 303` organic/M&A & known trends; `Item 10(e) / C&DI 100.01` Non-GAAP recurring cash costs; `ASC 350 / FRM 9510` goodwill headroom & interim tests; `ASC 450` loss contingencies & liquidity covenants; `ASC 280` segment loss/aggregation; `ASC 606 / 810` revenue & VIE; `Item 308` ICFR/restatement).
     - **Trigger & Satisfaction Gate**: Checks which statutory slots are triggered by the filing AND requires an explicit verbatim quantitative `evidence_quote` (`>= 12` chars) before classifying a slot `SATISFIED`:
       - `MISSING` (typical on $D_0$) → activates targeted statutory probing;
       - `SATISFIED` (typical on cleaned $D_{\text{full}}$) → prunes / early-stops probing with an empty ledger (zero Investor priming bias) → **near-zero `FP-Shift`, near-zero `KL-Disturbance`, and lower token cost**.
  2. **Mechanism 2 — Stateful Cross-Round Evasion Ledger & Explicit Silence Routing (Limited Attention — Hirshleifer & Teoh 2003; Refusal Salience — Hollander et al. 2010)**:
     - Maintains a structured external state ledger: `{slot_id, rule_ref, status: UNASKED | EVADED | RESOLVED, rounds_evaded, verbatim_evidence}`.
     - After each round, verifies whether the Issuer's verbatim reply actually resolved the missing slot. If **`EVADED`**, Round $r+1$ locks onto that exact unresolved slot (preventing multi-turn topic drift and raising Issuer refusal cost).
     - At Round $K$ (or early stop), passes both the Q&A transcript AND a compact **Audited Silence Ledger** to the Investor:
       - `0` unresolved slots ($D_{\text{full}}$) → no opacity spread applied;
       - Persistently `EVADED` slots ($D_0$) → activates explicit **Discount-Rate / Opacity News ($N_{\text{DR}}$)** discounting even when an Issuer stonewalls!
- **Clean 4-Rung Ablation Ladder (Same $K = 3$ Budget, Same Issuer, 3 Core Models)**:
  1. `Free-Form SEC` (Exp 2 neutral baseline — no checklist, no gating, no ledger);
  2. **`Checklist-SEC`** (*Mandatory Knowledge Control*: `Free-Form SEC` + exact same 7-item statutory checklist inside prompt, **no** Slot Gating and **no** Evasion Ledger → separates regulatory knowledge from architectural control);
  3. `UnravelControl w/o Slot Gating` (probes all triggered/checklist slots without satisfaction check → tests `FP-Shift` & `KL-Disturbance` spike on $D_{\text{full}}$);
  4. `UnravelControl w/o Evasion Ledger` (Slot Gating on Round 1 only, free-form follow-ups & no Audited Silence Ledger → tests drop on the 58 `has_evasion` cases and loss of Refusal Discounting);
  5. **`UnravelControl` (Full)** + `CoT-Only` (1-round non-interactive control) + `Oracle-SEC` upper bound.
- **Falsification Criterion**: `UnravelControl` fails if it does not strictly dominate `Checklist-SEC`, `Free-Form SEC`, and `Short-Seller` on the **Joint Pareto Frontier** of `(HFRR & Directed Valuation Recovery on D_0)` vs. `(Low FP-Shift & KL-Disturbance on D_full)`, with statistically significant gains on the 58 `has_evasion` cases (paired bootstrap 95% CIs & Wilcoxon/McNemar).

---

## 4. Evaluation Integrity Without External Human Annotation

1. **Zero-Judge Deterministic Metrics (Primary)**: Implied DCF Valuation Haircut ($\Delta V/V_0$, split into Cash-Flow vs. Discount-Rate channels), Black–Litterman optimal allocation ($w_{\text{BL}}^*$), Log-Odds Shift ($\Delta\text{LO}$), Bayesian Surprise ($D_{\text{KL}}$), Entropy Shift ($\Delta H$), Directed One-Sided Recovery, Overshoot, Signed `FP-Shift` & `KL-Disturbance` on $D_{\text{full}}$, Issuer Refusal Rate & Investor Refusal Discount, Statutory Citation Exact Match, token cost, and right-censored `num_rounds` correlation.
2. **Hardened Multi-Family Judge Ensemble (For `HFRR` / `sec_probe` Alignment)**:
   - 3 distinct LLM judge families (majority vote / mean score) + **Krippendorff's $\alpha$**;
   - **Automated Positive Control** (gold `f_hidden` fed as prediction → near 100%) & **Automated Negative Control** (mismatched issue's `f_hidden` → near 0%);
   - **2-Hour Author Blind Calibration**: First author blindly audits **30–40 stratified judge outputs** and reports Human–Judge agreement (Cohen's $\kappa$ / Pearson $r$).

---

## 5. Models, Compute Budget & 14-Day Execution Calendar (Dec 22 – Jan 4)

- **Models**: Exp 1 across 6–8 models (open-weight scaling ladder + 3 frontier APIs); Exp 2 & Exp 3 across 3 diverse core models (1 mid open-weight, 1 strong open-weight, 1 frontier API) on all 164 cases (validated first on a **15-case smoke test**), plus 2-variant prompt sensitivity on the 47 strict blind cases.
- **Total Call Budget**: ~**14,000–18,000 calls** total (incl. `Checklist-SEC` + 2-variant sensitivity) — runnable in 2–3 days with async concurrency / vLLM.

| Days | Dates | Concrete Deliverables & Hard Gates |
| :--- | :--- | :--- |
| **Day 1 (DONE)** | Dec 22 | **Data Hygiene Gate PASSED** (`0` front-matter, `0` SEC bleed, `0` rev-tags, `0` dup prefixes) + **API-Ready Codebase Built** (`projects/sec_unravel/eval/`). |
| **Day 2** | Dec 23 | **Exp 1 Full Run + 15-Case Exp 2/3 Smoke Test**: Run Exp 1 across 6–8 models (`164 × 2`); validate 3-family Judge Ensemble + Pos/Neg controls; run 15-case Exp 2+3 smoke test to verify DCF/BL/KL & refusal mechanics. |
| **Day 3–5** | Dec 24–26 | **Exp 2 Full Run**: Run `Sell-Side`, `Short-Seller`, `Free-Form SEC`, `Checklist-SEC`, and `Oracle-SEC` (Probe-Only + Full) on `D_0` & cleaned `D_full` (`164 × 3 core models`, plus 58 real Round-1 evasion replays & 2-variant prompt check on `reid47`). |
| **Day 6–8** | Dec 27–29 | **Exp 3 & Ablations**: Run `UnravelControl` (Full, `w/o Slot Gating`, `w/o Evasion Ledger`, `CoT-Only`) on `164 × 3 models` (`D_0` & `D_full` + 58 real evasion replays). |
| **Day 9–10** | Dec 30–31 | **Analysis & Validation**: `reid_pass` (`47 vs 117`), `Observable-Trigger (59) vs Latent (105)`, `Pure (128) vs Error/ICFR (36)`, Cash-Flow vs. Discount-Rate channel decomposition, `num_rounds` censored correlation, 2-hour 35-sample Human–Judge $\kappa$, citation verification, publication plots. |
| **Day 11–13** | Jan 1–3 | **Full 8-Page ACL Main Writing**: Intro, Related Work, `SEC-Unravel` Dataset, Quantitative Engine & Exp 1–3, Analysis & Case Anatomy (`ZYXI`/`UUUU`/`MHK`), Limitations/Ethics, Appendix. |
| **Day 14** | Jan 4 | **Polish, Anonymization Check & ARR Submission** (before 23:59 AoE). |

---

## 6. Target 8-Page ACL 2027 Main Layout

1. **§1 Introduction (1.0p)** — Real half-truth hook (`ZYXI`/`UUUU`), G–M vs. Dye disclosure theory + quantitative pricing lens, unified 3-stage topology overview (Fig 1), 3 contributions.
2. **§2 Related Work (0.6p)** — Disclosure economics & asset pricing (G–M, Dye, Campbell–Shiller, Black–Litterman, LLV, Hollander, Jin–Luca–Martin, Michaely–Womack, Ljungqvist–Qian), pragmatics/paltering, FinNLP & MAS scrutiny.
3. **§3 The `SEC-Unravel` Natural-Experiment Corpus (1.1p)** — Zero-rewrite EDGAR funnel (`588 → 164`), Day-1 hygiene & anti-lookahead masking/scaling audit, triple stratification (`reid47`, `128 vs 36`, `59 G–M vs 105 Dye`).
4. **§4 Exp 1: Silence Blindness Under Deterministic Financial Pricing (1.1p)** — Campbell–Shiller DCF + Black–Litterman + Log-Odds/KL engine; $D_0$ vs. $D_{\text{full}}$ across 6–8 models (Fig 2), G–M vs. Dye heterogeneity & `reid47` contamination check.
5. **§5 Exp 2: Market & Regulatory Institutions Under Multi-Round Q&A (1.3p)** — `Sell-Side` vs. `Short-Seller` vs. `Free-Form SEC` vs. `Oracle-SEC` (`Regulatory Attention` vs. `Hard-Fact`), Skepticism–Specificity Pareto plot, Issuer Refusal Rate & Refusal Discounting.
6. **§6 Exp 3: Breaking the Trade-Off with `UnravelControl` (1.4p)** — Theory-grounded Slot Gating + Stateful Evasion Ledger & Explicit Silence Routing; 4-rung ablation (`Free-Form SEC → Checklist-SEC → Ablations → UnravelControl`), Cash-Flow vs. Discount-Rate decomposition, 58-case Real Evasion Replay.
7. **§7 Analysis & Qualitative Case Anatomy (0.8p)** — Right-censored `num_rounds` difficulty alignment, Human–Judge $\kappa$ + Pos/Neg controls, logprobs cross-check, turn-by-turn anatomy (`ZYXI`/`MHK`).
8. **§8 Conclusion + Limitations / Ethics (0.7p)** — Detection selection scope (ATT), masking boundaries, no-investment-advice notice.
9. **Appendix** — `masim` controller mapping, exact DCF/BL/KL equations & Tool 1 ratios, 7-slot statutory checklist schema, verbatim prompts (incl. 2-variant sensitivity prompts), full per-`omission_type` table.

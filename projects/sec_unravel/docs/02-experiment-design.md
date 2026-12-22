# Experiment Design: SEC-Unravel Three-Stage Plan

> Idea: [01-research-idea.md](01-research-idea.md) | Data: 164 clean SEC pairs | Code: `projects/sec_unravel/eval/`

## 1. Dataset and Slices

All 164 periodic 10-K and 10-Q cases keep original SEC text with no rewriting. Unlike FilingLoop, which evaluates IPO compliance drafting, we measure investor valuation distortion from periodic filing silence. Company names, tickers, counsel signatures, and geographic cues are masked, dollar numbers are scaled by a constant factor, and cover pages, FOIA Rule 83 banners, letter wrappers, and revision tags are removed. We do not use random text deletion or paid human labels. Every main table reports five slices:

| Slice | Split | Goal |
| :--- | :--- | :--- |
| **Source** | 100 `corresp_verbatim_proposed` vs. 64 `10K_10Q_amendment` | Separate footnote omissions from formal amendments |
| **Blind Test** | 47 `reid_pass == true` vs. 117 `reid_pass == false` | Check for pretraining memory and company guessing |
| **Purity** | 128 pure omissions vs. 36 restatement and ICFR | Separate half-truths from accounting errors |
| **Theory** | 59 G-M clear triggers vs. 105 Dye hidden items | Compare visible missing items in $D_0$ against hidden errors |
| **Evasion** | 58 `has_evasion == True` cases | Replay real evasive company replies from SEC letters |

## 2. Fixed Finance and Belief Engine

To avoid subjective scores, the Investor outputs structured estimates across five CFA areas, and `eval/fin_engine.py` turns them into exact finance metrics:

| Module | LLM Inputs | Exact Outputs |
| :--- | :--- | :--- |
| **Tool 1, Ratio Calc** | Numbers from the filing | Exact `nongaap_gap`, `margin_rate`, `yoy_change`, `headroom_pct`, `wacc_shock`, `cash_runway`, and `restat_delta` |
| **Method 1, Gordon Growth DCF** | `cf_haircut_pct`, `info_risk_spread_bps`, `nav_haircut_pct`, `credit_spread_bps` | $\text{ValHaircut} = 1 - \max\left(0.05, \frac{(1-h_{\text{CF}})(r_0-g_0)}{r_0+\Delta r-g_0}-h_{\text{NAV}}\right)$, split into Cash-Flow and Discount-Rate parts |
| **Method 2, Black-Litterman** | Excess return view $Q$ over risk-free rate and uncertainty $\sigma_Q$ | Uses prior $\Pi=4\%, \tau=0.05$ plus opacity risk to compute posterior $\mu_{\text{BL}}$, weight $w_{\text{BL}}^* = \mathrm{clip}\left(\frac{\mu_{\text{BL}}}{\gamma\sigma_{\text{post}}^2}, 0, 1\right)$, and `ic_action` where neutral $+4\%$ maps to approve |
| **Method 3, Belief Shift** | Downside chance `p_downside_12m` and 5-level `return_dist_5` | Log-Odds shift $\Delta\text{LO}$, KL divergence $D_{\text{KL}}$ in bits, entropy shift $\Delta H$, and Decision Flip Rate |

## 3. Three-Stage Experiments

| Stage | Models and Budget | Setup and Controls |
| :--- | :--- | :--- |
| **Exp 1, Direct** | 5 live OpenRouter models: DeepSeek-V4.1-Flash-1214, GLM-5.3-Flash, and Google Gemma across 4-26B-A4B, 3-12B, and 3-4B sizes, 1 turn | Read $D_0$ and clean $D_{\text{full}}$ separately on all 164 cases to measure valuation gap, weight drop, Decision Flip Rate, KL shift, and overconfidence |
| **Exp 2, Market Roles** | 3 core models: DeepSeek-V4.1-Flash-1214, GLM-5.3-Flash, and Gemma-4 26B-A4B, $K=3$ rounds | Compare `sell_side`, `short_seller`, `free_sec`, `checklist_sec`, static `debate_only` matching RADAR without company Q&A, `cot_only`, `oracle_probe`, and `oracle_full` on $D_0$, clean $D_{\text{full}}$, and real evasion replays |
| **Exp 3, `UnravelControl`** | Same 3 core models, same $K=3$ | Step-by-step ablation from `free_sec` to prompt-only `checklist_sec`, full-7-slot `unravel_nogate`, slot-persistent `unravel_noledger`, and full `unravel_full` on $D_0$, $D_{\text{full}}$, and real evasion replays |

- **Neutral Company, Blind Investor, and Streaming CoT Guard**: Exp 2 and Exp 3 share the exact same Issuer with no made-up numbers. Broad questions get $D_0$ answers, first specific questions allow evasion, and persistent specific follow-ups targeting a concrete omitted figure or term force exact $D_{\text{full}}$ text without any rule-name trigger. All multi-round transcripts reach the Investor under neutral context labels hiding the condition name. Every agent streams its reasoning or `cot_trace` through a real-time CoT look-ahead guard linked to `private_mapping.csv`; any stream that guesses a real company name, ticker, scaling factor, or unmasked calendar year is aborted mid-flight and regenerated with blind-evaluation steering and temperature jitter.
- **How `UnravelControl` Works**: Mechanism 1 checks 7 SEC rules and needs at least 12 characters of exact numeric evidence before marking a rule done, stopping early on complete filings with an empty ledger. Mechanism 2 tracks each rule as `UNASKED`, `EVADED`, or `RESOLVED` across rounds, keeps follow-ups locked on evaded rules, and sends unresolved gaps to the Investor.

## 4. Metrics and Quality Checks

- **Gap Closure and False Alarms**: Primary recovery uses ratio of means $\frac{\overline{Y^M(D_0)-Y(D_0)}}{\overline{Y(D_{\text{full}})-Y(D_0)}}$ plus unnormalized signed shifts and per-case recovery clipped to $[-1, 1]$, preventing tiny-denominator blow-up. We report Overshoot, Decision Flip Rate, signed `FP-Shift`, and `KL-Disturbance` on clean $D_{\text{full}}$ across all strata.
- **Refusal, Evasion, and Significance**: Following EvasionBench, we track company refusal rate, Investor Discount-Rate shift when probes stay evaded, `replay_applied` coverage, exact rule-name match against real `sec_probe`, firm CIK-clustered bootstrap 95 percent CIs with paired permutation p-values, and capped Spearman correlation with real SEC `num_rounds`.
- **Judge Checks**: A 3-family LLM judge scores hidden-fact recall `HFRR` with Krippendorff's $\alpha$, automatic positive and negative controls, and a 2-hour author blind check on 30 to 40 samples for Cohen's $\kappa$.

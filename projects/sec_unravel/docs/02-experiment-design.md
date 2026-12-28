# Experiment Design: SEC-Unravel Dual-Ruler Protocol

> Idea: [01-research-idea.md](01-research-idea.md) | Long Pitch: [03-long-pitch.md](03-long-pitch.md) | Short Pitch: [04-short-pitch.md](04-short-pitch.md) | Frozen Tables: [05-tables-and-appendix.md](05-tables-and-appendix.md)

## 1. Dataset, External Validity, and Subsets (Table 1 and Figure 2)

All `164` periodic `10-K`, `10-Q`, and `20-F` pairs (`143` unique CIKs) are extracted from `588` SEC EDGAR comment-letter threads with zero LLM rewriting of filing text. Company names, tickers, CIKs, counsel names, and geographic identifiers are masked, monetary amounts are scaled by a constant positive factor $\alpha \in [0.60, 1.80]$ preserving financial ratios, and calendar years are shifted to relative periods (`20X4`, `20X5`). Real-time streaming `eval/cot_guard.py` aborts and regenerates any response whose reasoning trace guesses an unmasked identity or date.

| Subset / Cohort | Size | Role in Main Text and Appendix |
| :--- | :---: | :--- |
| **Full Paired Corpus** | `164` pairs (`328` docs) | `64` formal `10-K/A` & `10-Q/A` amendments + `100` verbatim `CORRESP` disclosures across six accounting themes |
| **Stock Event Study** | `109` listed issuers | NYSE/Nasdaq hard events (`n=25`; clean `±4d` `n=19`; liquid `ADV >= $1M/d` `n=11`) vs. soft prospective wording (`n=69`; liquid `n=63`) |
| **Strict Blind Subset** | `47` pairs (`reid_pass`) | Zero Top-3 identification by blind frontier auditors; tests robustness when pretraining recall is impossible (Table 3) |
| **Historical Evasion Subset** | `58` pairs (`has_evasion`) | Cases where management historically deflected or contested the SEC in Round 1 (Table 3) |
| **Dev / Test Split** | `30` dev / `134` test | Stratified `30`-case pilot used during pipeline design; Table 2 is re-reported on the `134` held-out test cases in Appendix E |

## 2. Two Zero-Cache Evaluation Rulers (Figure 1 and Figure 2b)

1. **Ruler 1, Objective Fact Quiz (`585` items across `159` validated cases)**: Two independent verifiers construct binary statements grounded in the exact difference between $D_0$ and $D_{\text{full}}$ (`322` `gold=True` omitted facts and `263` `gold=False` distractors; `5` cases with zero verified items are excluded). On $D_0$, we measure **True-Item Recall**; on $D_{\text{full}}$, we measure **Complete-Filing False Alarm Rate** (`unresolved_gap == true`). Appendix B reports the True/False item split and topic-blind $D_{\text{full}}$ probe.
2. **Ruler 2, Anchored 7-Level Ordinal Repricing Ruler ($S \in \{-3,-2,-1,0,+1,+2,+3\}$)**: Because unanchored Gordon Growth DCF inputs exhibit `7.56` to `10.21` pp zero-information reread MAE and `32.3%` to `42.1%` decision flips (documented in Appendix C as the motivation for ruler replacement), we anchor the baseline filing at `0` and score marginal fair-value repricing pressure across seven ordinal tiers.
   - **Reference Anchor**: Anthropic `claude-haiku-5.5` and OpenAI `gpt-6-luna` evaluate $(D_0, D_{\text{full}})$ in both forward and reverse order (`656` calls, zero family overlap with evaluated models), achieving Krippendorff's $\alpha = 0.7153$, Spearman $\rho = 0.6811$, and `38` adverse ($\Delta S^* \le -0.5$), `107` neutral ($|\Delta S^*| < 0.5$), and `19` benign ($\Delta S^* \ge +0.5$) cases.
   - **Primary Metric (`RPS`)**: Every evaluation call runs strictly zero-cache without reusing baseline outputs. Accuracy is measured by ordinal Ranked Probability Score on incomplete filings (`d0_RPS` vs. reference distribution), complete filings (`dfull_RPS` vs. degenerate `0`-shift target), and their `50/50` unlabeled prior-free average (`sym_RPS`, primary metric). Discrete tier RPS (`sym_tRPS`) and expected-shift `sym_MAE` are reported in Appendix F.

## 3. Models, Conditions, and Sufficiency Filter (Table 2, Table 3, and Figure 3)

We evaluate three open-weight and API model families (`DeepSeek-V4.1-Flash`, `GLM-5.3-Flash`, and `Gemma-4-26B-A4B`) across eight conditions per model:

- **Baselines**: Passive `Direct` reading and neutral administrative `Placebo` confirmation (plus `direct_retest`, `cot_only`, and `debate_only` in the Appendix).
- **Three Interrogators ($K \le 3$ rounds against the shared anti-fraud Corporate Issuer)**: Regulatory `free_sec`, adversarial `short_seller`, and verbatim human SEC letters `oracle_full`, each evaluated in **Raw** form and **+ Sufficiency Filter (`+Filter`)** form.
- **Sufficiency Filter Mechanism**: For each turn $t$, an entailment auditor checks whether the issuer reply $a_t$ introduces a concrete quantitative figure, reconciliation mapping, or substantive accounting fact absent from $(D, C_{t-1})$. Zero-information confirmations and procedural replies are blocked; verified incremental facts are emitted as neutral `[Supplemental Disclosure]` statements stripped of interrogator questions. When zero turns pass, the investor receives a standard empty-audit confirmation note (`EMPTY_AUDIT_TX`), structurally anchoring marginal shift near `0`.

## 4. Pre-Freeze Statistical Protocol and Appendix Checks

1. **Multiplicity Control**: All paired comparisons on primary `sym_RPS` use `5,000`-iteration CIK-clustered paired bootstrap ($143$ firm clusters) with **Holm-Bonferroni step-down adjustment** across the $3 \text{ interrogators} \times 3 \text{ models} = 9$ hypothesis tests (`+Filter` vs. `Direct`, `+Filter` vs. Raw, and Raw vs. `Direct`).
2. **Non-Empty Supplement Re-Evaluation (Appendix D)**: Re-reports `d0_RPS` and `dfull_RPS` restricted strictly to episodes where `+Filter` outputs non-empty supplemental facts (`empty_supp == False`), isolating distillation quality from empty-output structural anchoring.
3. **Order-Consistent Reference Check (Appendix A)**: Restricts adverse (`34 / 38`) and benign (`17 / 19`) slices to cases where forward and reverse reference ratings strictly agree in sign, verifying directional stability.
4. **Development vs. Held-Out Test Split (Appendix E)**: Excludes the `30` stratified pilot cases and re-reports the complete Table 2 on the `134` held-out test cases.

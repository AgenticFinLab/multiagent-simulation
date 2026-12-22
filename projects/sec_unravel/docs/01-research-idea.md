# Research Idea v2.1: Silence Blindness and Multi-Agent Unraveling in Real SEC Disclosures

> **Working Title**: Is No News Perceived as Bad News? Silence Blindness and Regulation-Grounded Multi-Agent Unraveling in Real SEC Disclosures
> **Target Venue**: ACL 2027 Main Track, 8-page long paper, ARR Jan 4, 2027 deadline
> **Verified Corpus**: `SEC-Unravel` at `clean_zero_rewrite/clean/issues.jsonl` with 164 zero-rewrite, `t_0`-pure real SEC Comment Letter pairs. Day-1 hygiene is verified clean with zero front-matter leaks, zero SEC comment bleeds, zero residual revision tags, and zero duplicate prefixes. The corpus includes 47 strict blind `reid_pass` cases, 66 multi-round reviews, and 58 documented Round-1 evasion cases. See `clean_zero_rewrite/clean/cleaning_audit_report.md`.
> **Codebase**: `multiagent-simulation/projects/sec_unravel/` on branch `unravel-silence`
> **Companion Doc**: [02-experiment-design.md](02-experiment-design.md)

## 1. Core Story

In strategic verifiable financial disclosure, information economics predicts that rational investors price silence on value-relevant dimensions as bad news. Using a zero-rewrite natural experiment of 164 real SEC comment-letter pairs comparing original incomplete filings $D_0$ against regulator-forced complete disclosures $D_{\text{full}}$, we evaluate LLM investors through deterministic financial pricing and Bayesian belief updating: Campbell-Shiller dual-channel DCF, Black-Litterman portfolio optimization, and Log-Odds plus KL divergence. We show that standalone LLM investors fail to price silence, that representative market institutions hit a sharp skepticism-specificity trade-off and break under multi-round evasion, and that a regulation-grounded slot-gating and evasion-tracking architecture called `UnravelControl` breaks this trade-off without penalizing complete disclosures.

## 2. Motivation and Theoretical Spine

### 2.1 Fact-Checking and Statement Ratios Cannot Read Silence

Most financial NLP research targets hallucination and factual error, checking whether written claims are true. Classical financial statement models such as Altman Z-Score and Beneish M-Score rely solely on aggregate GAAP totals and miss omitted footnote qualifiers, recurring Non-GAAP exclusions, and MD&A trend drivers. In 100 of our 164 `CORRESP` cases, aggregate GAAP totals never changed at all. Real corporate misdirection typically states verifiable truths while omitting material adverse qualifiers:

- **Zynex `ZYXI`, 2025**: One calm sentence mentioned a temporary TriCare payment suspension while omitting billing-fraud allegations, 20 to 25 percent revenue clawback exposure of `\$87.6M`, an extended suspension, zero loss accrual, and 15 percent layoffs.
- **Energy Fuels `UUUU`, 2025**: Reported 92 percent of Q1 revenue of `\$15.54M` from a depleted mine while denying known trends, then later admitted zero gross profit and a 98 percent revenue drop to `\$0`.
- **Mohawk Industries `MHK`, Jan 2026**: Carried `\$1.11B` in goodwill with no interim impairment test after a 25 percent market-cap drop below book equity, admitting only in `CORRESP` that 66.5 percent of goodwill sat on 10.9 percent headroom.

Even with zero hallucination, financial AI remains vulnerable if it cannot reason over what was left unsaid.

### 2.2 Disclosure Economics: Grossman-Milgrom vs. Dye and Cost-of-Capital Pricing

A common non-economist objection is that an LLM naturally reacts differently when adverse facts are hidden in $D_0$. That intuition applies to non-strategic QA, but reverses in strategic verifiable financial disclosure along a clean theoretical boundary:

1. **Observable Mandatory Triggers, Grossman 1981 and Milgrom 1981**: When $D_0$ itself reveals that a firm holds a value-relevant item, such as reporting Non-GAAP Adjusted EBITDA without reconciling recurring cash costs or reporting a revenue drop under Reg S-K Item 303 without volume and price drivers, information endowment is common knowledge. Rational unraveling requires treating silence as bad news, so $Y_{\text{risk}}(D_0) \gtrsim Y_{\text{risk}}(D_{\text{full}})$.
2. **Latent Endowment and Hidden Errors, Dye 1985**: When investors cannot tell from $D_0$ alone whether an undisclosed accounting error or material weakness exists, rational Bayesian pooling yields partial discounting. Here, insufficient skepticism per Jin, Luca, and Martin 2021 is established jointly by near-zero spontaneous omission recall, high confidence on $D_0$, and a large belief shock in $D_{\text{KL}}$ and $\Delta\text{LO}$ once $D_{\text{full}}$ is revealed.
3. **Explicit Refusal vs. Passive Silence, Hollander, Pronk, and Roelofsen 2010**: Interactive Q&A drives unraveling because pointed probing turns passive silence into explicit managerial refusal, which carries a harsher negative signal than unprobed silence whenever investors attend to it under limited attention per Hirshleifer and Teoh 2003.
4. **Quantitative Pricing Channels, Campbell-Shiller 1988 and Lambert, Leuz, and Verrecchia 2007**: Incremental disclosure and opacity act through two canonical asset-pricing channels rather than subjective Likert scores. Cash-Flow News $N_{\text{CF}}$ revises normalized earnings when hard facts emerge. Discount-Rate News $N_{\text{DR}}$ raises required WACC spread $\Delta r$ and estimation variance $\sigma_{\text{info}}^2$ when disclosures are opaque or management evades, lowering DCF fair value and Black-Litterman portfolio weights.

Because SEC comment letters do not prove subjective intent in every case, we refer to real corpus cases as regulator-identified material omissions under Reg S-K Item 303 and Macquarie Infrastructure v. Moab Partners 2024. We reserve strategic withholding and evasion for our controlled multi-round Issuer simulation and SEC-documented Round-1 evasion.

## 3. Unified Information Topology Chain

The study expands one market topology across three stages while holding the quantitative Investor engine constant, and holding both the $K=3$ round budget and Issuer contract identical between Stage 2 and Stage 3:

```text
Stage 1, Direct 1-Hop:       Company D_0 vs. D_full ──────────────────────► Investor [DCF + BL + KL]
                             Tests silence blindness across G-M observable vs. Dye latent splits

Stage 2, Real Institutions:  Company ◄══ K=3 rounds Q&A ══► Institution ──► Investor [DCF + BL + KL]
                             Sell-Side Analyst: low FP on D_full, misses omissions on D_0
                             Activist Short-Seller: higher recall on D_0, false alarms on D_full
                             Free-Form SEC Reviewer: misses statutory slots and drifts on evasion
                             Real SEC Probe Oracle: splits Regulatory Attention vs. Hard Facts

Stage 3, Our Architecture:   Company ◄══ K=3 rounds Q&A ══► UnravelControl ► Investor [DCF + BL + KL]
                             Mechanism 1: Regulation-Grounded Slot Gating suppresses D_full FP
                             Mechanism 2: Stateful Evasion Ledger routes explicit silence to Investor
```

Stage 1 diagnoses standalone LLM silence blindness. Stage 2 tests whether inserting representative market and regulatory intermediaries solves the problem, exposing two structural bottlenecks: constructive reviewers miss omissions while short-sellers cry wolf on complete filings $D_{\text{full}}$, and free-form reviewers lose track under polite Round-1 evasion documented in 58 of 164 real cases while leaving implicit refusals buried in transcripts. Stage 3 keeps the exact same $K=3$ budget and Issuer contract and resolves both bottlenecks directly.

## 4. Literature Positioning

1. **Disclosure Economics and Asset Pricing**: Grossman 1981, Milgrom 1981, Verrecchia 1983, Dye 1985, Campbell and Shiller 1988, Black and Litterman 1992, Michaely and Womack 1999, Bloomfield 2002, Hirshleifer and Teoh 2003, Easley and O'Hara 2004, Lambert, Leuz, and Verrecchia 2007, Li 2008, Hollander et al. 2010, Dechow et al. 2016, Ljungqvist and Qian 2016, Johnston and Petacchi 2017, Jin, Luca, and Martin 2021, and Macquarie v. Moab 2024.
2. **Pragmatics, Abstention, and Non-Lying Misdirection**: Unanswerable QA, clarifying-question generation, Machine Bullshit 2025 on paltering, and Verbalized Bayesian Persuasion.
3. **Financial Disclosure NLP and Multi-Agent Scrutiny**: Prior work focuses on static evasion classification, static half-truth detection, unintentional summary distortion, or document-grounded valuation. Our work provides the first zero-rewrite, regulator-verified natural experiment pairing $D_0$ and $D_{\text{full}}$ across multi-round SEC reviews to test Grossman-Milgrom pricing, diagnose real-world intermediaries under fixed budgets, and solve both omission blindness and false-positive skepticism through regulation-grounded slot gating and explicit silence routing. Every 2025 and 2026 citation will be verified against primary PDFs before submission.

## 5. Research Questions and Contributions

- **RQ1**: Do standalone LLM investors price regulator-identified silence in $D_0$ through DCF valuation, Black-Litterman allocation, and Bayesian belief distributions, especially on observable mandatory triggers, or do they exhibit systematic optimistic mispricing relative to $D_{\text{full}}$?
- **RQ2**: Under a shared $K=3$ round budget, how much of the Stage-1 gap do representative intermediaries recover, what false-positive disturbance do they cause on complete filings $D_{\text{full}}$, how strongly do investors discount Issuer refusals, and how does this compare to the Real SEC Probe Oracle?
- **RQ3**: Holding the $K=3$ budget, Issuer contract, and 7-rule regulatory knowledge constant via a prompt-only `Checklist-SEC` control, does `UnravelControl` dominate the Pareto frontier of hidden-fact and valuation recovery on $D_0$ versus near-zero false-positive disturbance on $D_{\text{full}}$?

### Main Contributions

1. **`SEC-Unravel` Corpus**: 164 zero-rewrite, `t_0`-pure, hygiene-verified, dollar-scaled, and entity-masked real SEC comment-letter pairs with verbatim `sec_probe`, atomic `f_hidden`, multi-round evasion tags, and a 47-case strict blind Re-ID subset.
2. **Quantitative Financial and Institutional Diagnosis**: Systematic evaluation of LLM silence blindness using Campbell-Shiller DCF, Black-Litterman, and Log-Odds plus KL metrics, alongside multi-round institutional benchmarking revealing the skepticism-specificity trade-off, Issuer refusal discounting, and regulatory-attention versus hard-fact decomposition.
3. **`UnravelControl` Architecture**: Theory-grounded slot gating and cross-round evasion tracking with explicit silence routing, outperforming prompt-only `Checklist-SEC` and market baselines across single-round and real-evasion cases.

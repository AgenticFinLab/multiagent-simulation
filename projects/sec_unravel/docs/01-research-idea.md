# Research Idea (v2.1 Final): Silence Blindness & Multi-Agent Unraveling in Real SEC Disclosures

> **Working Title (Tentative)**: *Is No News Perceived as Bad News? Silence Blindness and Regulation-Grounded Multi-Agent Unraveling in Real SEC Disclosures*
> **Target Venue**: ACL 2027 Main Track (8-page Long Paper — ARR Jan 4, 2027 cycle; 14-day sprint)
> **Corpus Ready on Disk**: `SEC-Unravel` (`clean_zero_rewrite/clean/issues.jsonl`: **164** zero-rewrite, `t_0`-pure real SEC Comment Letter issues — **Day-1 Hygiene 100% verified**: `0` front-matter crops, `0` CORRESP SEC bleeds, `0` residual revision tags, `0` duplicate prefixes; incl. **47** strict blind `reid_pass == true`, **66** multi-round, **58** documented Round-1 evasion; see `clean_zero_rewrite/clean/cleaning_audit_report.md`)
> **Execution Substrate**: `multiagent-simulation/projects/sec_unravel/` (`unravel-silence` branch; `masim` framework mapping placed in Appendix)
> **Companion Document**: [02-experiment-design.md](02-experiment-design.md)

---

## 1. One-Sentence Story

In strategic verifiable financial disclosure, information economics predicts that **rational investors price silence on value-relevant dimensions as bad news** (Grossman–Milgrom unraveling; Lambert–Leuz–Verrecchia cost-of-capital pricing)—yet using a zero-rewrite natural experiment of **164 real SEC regulatory comment-letter pairs** ($D_0$ vs. $D_{\text{full}}$) evaluated through deterministic financial pricing and Bayesian belief-updating models (**Campbell–Shiller Dual-Channel DCF**, **Black–Litterman Portfolio Optimization**, and **Log-Odds / KL Belief Updating**), we show that LLM investors fail to price silence, that representative market institutions (sell-side analysts, activist short-sellers, free-form SEC reviewers) hit a sharp **skepticism–specificity trade-off** and falter under multi-round evasion, and that a structured **Regulation-Grounded Slot-Gating & Evasion-Tracking Architecture (`UnravelControl`)** breaks this trade-off without mispenalizing complete disclosures.

---

## 2. Motivation & Theoretical Spine

### 2.1 The Blind Spot of Modern Financial AI: Fact-Checking and Statement Ratios Cannot Read Silence
Nearly all financial NLP and AI reliability research targets **hallucination** and **falsehood**—verifying whether *what was written* is true. Meanwhile, classical financial-statement formulas (Altman Z-Score, Beneish M-Score) operate solely on aggregate GAAP totals and are structurally blind to omitted footnote qualifiers, Non-GAAP recurring-expense exclusions, and MD&A trend drivers (in 100/164 of our `CORRESP` cases, GAAP totals never changed). Real corporate misdirection rarely relies on outright lies; disclosures state verifiable truths while omitting adverse qualifiers (*regulator-identified material omissions* and legal *half-truths*):
- **Zynex (`ZYXI`, 2025, 2 rounds → `10-K/A` & `10-Q/A`)**: One calm sentence (*"TriCare was temporarily suspending payment as they review prior claims"*) omitted billing-fraud allegations, 20–25% revenue (`\$87.6M` 2-yr cash) clawback exposure, extended suspension, zero accrual, and 15% layoffs.
- **Energy Fuels (`UUUU`, 2025)**: Reported 92% of Q1 revenue (`\$15.54M`) from a depleted mine while denying known internal trends, later admitting zero gross profit and a -98% revenue cliff to `\$0`.
- **Mohawk Industries (`MHK`, Jan 2026)**: Carried `\$1.11B` goodwill with zero interim impairment test after a 25% market-cap plunge below book equity, admitting only in `CORRESP` that 66.5% (`\$739.8M`) of goodwill sat on just 10.9% headroom.

Even if LLMs achieve **0% hallucination** and **100% factual verification**, financial AI remains systematically vulnerable if it cannot price **what was left unsaid**.

### 2.2 First-Principles Information Economics: Grossman–Milgrom vs. Dye & Cost-of-Capital Pricing
A common non-economist objection is: *"If adverse facts are absent from $D_0$, of course an LLM's judgment differs from $D_{\text{full}}$."*

**This intuition holds in non-strategic QA, but reverses in strategic verifiable financial disclosure—with a sharp theoretical boundary we explicitly test:**
1. **Observable Mandatory Triggers (Grossman 1981; Milgrom 1981)**: When $D_0$ itself reveals that the firm possesses a value-relevant dimension (e.g., $D_0$ reports Non-GAAP Adjusted EBITDA without reconciling recurring cash costs, or reports a revenue drop under Reg S-K Item 303 without volume/price drivers, or carries large goodwill without headroom disclosure), endowment is **common knowledge**. Rational unraveling requires treating silence as bad news: $Y_{\text{risk}}(D_0) \gtrsim Y_{\text{risk}}(D_{\text{full}})$.
2. **Latent Endowment / Unobserved Errors (Dye 1985; Jung & Kwon 1988)**: When investors cannot tell from $D_0$ alone whether a firm actually suffers from an undisclosed accounting error or material weakness (`restatement_amendment`, `icfr_material_weakness`, off-balance related-party deals), rational Bayesian pooling yields *partial* discounting rather than full worst-case pricing. Here, **Insufficient Skepticism** (Jin, Luca & Martin, *AEJ: Microeconomics* 2021) is diagnosed jointly by **near-zero spontaneous omission recall + high overconfidence + large belief shock ($D_{\text{KL}}, \Delta\text{LO}$) upon revelation**, not by $\Delta > 0$ alone.
3. **Explicit Refusal vs. Passive Silence (Hollander, Pronk & Roelofsen, *JAR* 2010)**: Interactive Q&A induces unraveling because pointed probing converts passive silence into **explicit managerial refusal**, which carries a harsher negative signal than unprobed silence—provided the investor attends to it (Limited Attention: Hirshleifer & Teoh, *JAE* 2003).
4. **Quantitative Economic Channel (Campbell–Shiller 1988; Easley & O'Hara 2004; Lambert, Leuz & Verrecchia, *JAR* 2007)**: Rather than relying on subjective 1–10 Likert vibes, incremental disclosure and opacity transmit through two canonical asset-pricing channels:
   - **Cash-Flow News ($N_{\text{CF}}$)**: Direct revisions to normalized earnings/cash flows when hard facts emerge;
   - **Discount-Rate / Information-Risk News ($N_{\text{DR}}$)**: Required return / WACC premium ($\Delta r$ in bps) and estimation variance ($\sigma_{\text{info}}^2$) when disclosures are opaque or management evades—mechanically lowering **DCF fair value ($\Delta V / V_0$)** and **Black–Litterman optimal portfolio weight ($w_{\text{BL}}^*$)**.

> **Terminology Discipline**: Because SEC comment letters do not prove subjective intent in every case, real corpus items are termed **regulator-identified material omissions** (Reg S-K Item 303; *Macquarie Infrastructure v. Moab Partners*, 2024), reserving *strategic withholding/evasion* strictly for our controlled multi-round Issuer simulation and SEC-documented Round-1 evasion (`has_evasion`).

---

## 3. Unified Information Topology Chain (Why Every Experiment Flows Naturally)

The paper follows **one unbroken market information topology**, **one deterministic quantitative Investor pricing engine**, and—between Stage 2 and Stage 3—the **exact same $K = 3$-round Q&A budget and exact same Issuer contract**:

```text
Stage 1 (Direct 1-Hop):       Company (D_0 vs. D_full) ─────────────────────────────► Investor [DCF + BL + KL]
                              └─ Diagnoses Silence Blindness & Observable-Trigger (G–M) vs. Latent (Dye) split

Stage 2 (Market Institutions): Company ◄══(K=3 rounds Q&A)══► [Institution] ────────► Investor [DCF + BL + KL]
                              ├─ Sell-Side Analyst    (Michaely & Womack 1999: low FP on D_full, misses D_0)
                              ├─ Activist Short-Seller (Ljungqvist & Qian 2016: high recall, cries wolf on D_full)
                              ├─ Free-Form SEC Agent  (neutral, misses technical slots & drifts on R1 evasion)
                              └─ Real SEC Probe Oracle
                                 ├─ Probe Only: isolates Regulatory Attention Signal (Dechow et al. 2016)
                                 └─ Full Q&A:   isolates Hard-Fact Revelation Upper Bound

Stage 3 (Our Architecture):   Company ◄══(K=3 rounds Q&A)══► [UnravelControl] ──────► Investor [DCF + BL + KL]
                              └─ Same K=3 budget & Issuer; principled operationalization of disclosure theory:
                                 (1) Regulation-Grounded Slot Gating → defines G–M common-knowledge message space
                                     and suppresses false-positive disturbance on already-complete D_full
                                 (2) Stateful Evasion Ledger + Audited Silence Routing → overcomes Limited Attention
                                     and activates Hollander-style Refusal Discounting when Issuer evades
```

### Why the Logic from Stage 1 → Stage 2 → Stage 3 Is Airtight
1. **Stage 1** measures how LLM investors price $D_0$ vs. cleaned $D_{\text{full}}$ across DCF valuation ($\Delta V/V_0$), Black–Litterman allocation ($w_{\text{BL}}^*$), and Bayesian belief shifts ($\Delta\text{LO}, D_{\text{KL}}$)—testing both Observable-Trigger (G–M) and Latent (Dye) strata.
2. **Stage 2** inserts representative real-world market/regulatory institutions under a shared $K = 3$-round budget and realistic verbatim-strategic Issuer (plus **58 real historical Round-1 evasion replays**). Testing every institution on **both $D_0$ and complete $D_{\text{full}}$** exposes two bottlenecks:
   - **Bottleneck A (Skepticism–Specificity Trade-Off)**: Constructive intermediaries miss omissions on $D_0$, while skeptical short-sellers induce severe false-positive valuation haircuts and KL disturbance on honest $D_{\text{full}}$.
   - **Bottleneck B (Multi-Round Evasion & Refusal Neglect)**: Free-form reviewers miss statutory gaps, drift under polite Round-1 evasion (`has_evasion`), and leave implicit Issuer refusals buried in chat transcripts so Investors fail to apply Hollander-style refusal discounting.
3. **Stage 3** holds the $K = 3$ budget, Issuer contract, and Investor engine **100% constant**, adding a controlled 4-rung ablation ladder (`Free-Form SEC` → `Checklist-SEC [prompt-only]` → `w/o Slot Gating` / `w/o Evasion Ledger` → `UnravelControl`) proving that gains stem from **architecture**, not merely injecting 7 SEC rules into a prompt.

---

## 4. Literature Positioning (Economics → Accounting/Law → FinNLP/MAS)

1. **Disclosure Economics & Asset Pricing**: Grossman (1981), Milgrom (1981), Verrecchia (1983), Dye (1985), Campbell & Shiller (1988), Black & Litterman (1992), Michaely & Womack (1999), Bloomfield (2002), Hirshleifer & Teoh (2003), Easley & O'Hara (2004), Lambert, Leuz & Verrecchia (2007), Li (2008), Hollander et al. (2010), Dechow et al. (2016), Ljungqvist & Qian (2016), Johnston & Petacchi (2017), Jin–Luca–Martin (2021), and *Macquarie v. Moab* (2024).
2. **Pragmatics, Abstention & Deception Without Lying**: Unanswerable QA / abstention, clarifying-question generation, *Machine Bullshit* (2025, paltering), and *Verbalized Bayesian Persuasion* (ex-ante commitment vs. ex-post verifiable disclosure).
3. **Financial Disclosure NLP & Multi-Agent Scrutiny**:
   - *Passive/static analysis*: financial evasion classifiers, static half-truth detection, unintentional summary distortion, and LLM-enhanced Black–Litterman / document-grounded DCF frameworks.
   - *Our distinct contribution*: The first **zero-rewrite, regulator-verified natural experiment** pairing $D_0$ and $D_{\text{full}}$ across multi-round SEC reviews to quantify LLM silence blindness via deterministic financial pricing and Bayesian belief updating, diagnose real-world institutional intermediaries under identical budgets, and resolve both omission blindness and false-positive skepticism via regulation-grounded slot gating and explicit refusal routing.
   - *(Pre-submission hygiene: verify exact authors, arXiv IDs, and publication venues of every 2025–2026 citation from primary sources before camera-ready.)*

---

## 5. Core Research Questions & Target Contributions

- **RQ1 (Unraveling Failure — Stage 1)**: Do LLM investors price regulator-identified silence in $D_0$ via DCF valuation, Black–Litterman allocation, and Bayesian belief distributions—particularly on observable mandatory triggers (G–M)—or do they exhibit systematic optimistic mispricing relative to $D_{\text{full}}$?
- **RQ2 (Institutional Intermediation Trade-Off — Stage 2)**: When representative real-world institutions (Sell-Side Analyst, Activist Short-Seller, Free-Form SEC Reviewer) interrogate the Company over $K = 3$ rounds, how much of the Stage-1 gap do they recover, what false-positive disturbance (`FP-Shift`, `KL-Disturbance`) do they inflict on honest $D_{\text{full}}$, how strongly do Investors discount Issuer refusals, and how does this decompose against the Real SEC Probe Oracle (`Regulatory Attention` vs. `Hard-Fact Revelation`)?
- **RQ3 (Breaking the Trade-Off — Stage 3)**: Holding the $K = 3$ budget, Issuer contract, and 7-rule regulatory knowledge constant (`Checklist-SEC` control), does `UnravelControl` (Regulation-Grounded Slot Gating + Stateful Evasion Ledger & Explicit Silence Routing) dominate the Pareto frontier of hidden-fact recovery & directed valuation recovery on $D_0$ vs. near-zero false-positive disturbance on $D_{\text{full}}$?

### Three Clean ACL Main Contributions
1. **`SEC-Unravel` Natural-Experiment Corpus**: **164** zero-rewrite, `t_0`-pure, hygiene-verified, dollar-scaled & entity-masked real SEC comment-letter pairs ($D_0$, $D_{\text{full}}$, verbatim `sec_probe`, atomic `f_hidden`, multi-round & evasion tags, plus `n = 47` strict blind Re-ID subset).
2. **Quantitative Financial & Institutional Diagnosis**: First systematic test of LLM silence blindness using deterministic **Campbell–Shiller DCF + Black–Litterman + Log-Odds/KL** incremental-information metrics (Stage 1) and controlled multi-round institutional benchmarking revealing the **Skepticism–Specificity Trade-Off**, **Issuer Refusal Discounting**, and **Regulatory Attention vs. Hard-Fact Decomposition** (Stage 2).
3. **Principled Multi-Round Unraveling Architecture (`UnravelControl`)**: Theory-grounded operationalization of common-knowledge disclosure slots (G–M/Dye) and salient refusal tracking (Hirshleifer–Teoh / Hollander) that beats prompt-only `Checklist-SEC` and all market baselines on the joint recovery–specificity frontier (Stage 3).

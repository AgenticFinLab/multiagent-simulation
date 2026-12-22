# Research Idea: Silence Blindness and Multi-Agent Unraveling in SEC Disclosures

> **Venue**: ACL 2027 Main, Jan 4, 2027 ARR | **Corpus**: 164 zero-rewrite real SEC comment-letter pairs | **Design**: [02-experiment-design.md](02-experiment-design.md)

## Problem

Financial NLP focuses on checking whether written claims are true, while statement-ratio models only read aggregate GAAP totals. Neither catches regulator-identified material omissions where every written sentence is true yet adverse qualifiers are left out. In 100 of our 164 real SEC cases, GAAP totals never changed at all.

## Theoretical Anchor

- **Observable Triggers, Grossman 1981 and Milgrom 1981**: When an original filing $D_0$ already exposes a mandatory disclosure trigger such as Non-GAAP metrics or Item 303 revenue swings, silence is common knowledge and rational investors should price it as bad news.
- **Latent Errors, Dye 1985 and Jin, Luca, and Martin 2021**: When hidden errors are unobservable from $D_0$ alone, insufficient skepticism is proven jointly by near-zero spontaneous gap recall, high confidence on $D_0$, and a sharp belief shock once $D_{\text{full}}$ appears.
- **Refusal Salience and Pricing, Hollander et al. 2010 and Lambert, Leuz, and Verrecchia 2007**: Interactive Q&A turns passive silence into explicit refusal. Hard facts transmit through Cash-Flow News, while opacity and refusal raise Discount-Rate spread, lowering DCF fair value and Black-Litterman allocation.

## Three-Stage Market Topology

| Stage | Topology | Core Question and Expected Bottleneck |
| :--- | :--- | :--- |
| **Stage 1** | Company $D_0$ vs. $D_{\text{full}}$ -> Investor | Do standalone LLM investors price silence across DCF, Black-Litterman, and KL metrics? |
| **Stage 2** | Company <-> Real Institution, 3 rounds -> Investor | Sell-Side misses omissions, Short-Seller triggers false alarms on $D_{\text{full}}$, Free-Form SEC drifts under Round-1 evasion. |
| **Stage 3** | Company <-> `UnravelControl`, 3 rounds -> Investor | Regulation-grounded slot gating plus a stateful evasion ledger breaks the skepticism-specificity trade-off under the same budget. |

## Core Contributions

1. **`SEC-Unravel` Benchmark**: 164 hygiene-verified, `t_0`-pure, dollar-scaled, and entity-masked real SEC pairs with verbatim probes, atomic hidden facts, 58 real evasion cases, and a 47-case strict blind Re-ID subset.
2. **Quantitative Economic Diagnosis**: Evaluates silence blindness, institutional false-positive trade-offs, Issuer refusal discounting, and Regulatory Attention vs. Hard-Fact effects through deterministic DCF, Black-Litterman, and Log-Odds plus KL metrics.
3. **`UnravelControl` Architecture**: Operationalizes common-knowledge statutory slots and salient refusal routing, beating prompt-only `Checklist-SEC` and market baselines on $D_0$ recovery without disturbing honest $D_{\text{full}}$ valuations.

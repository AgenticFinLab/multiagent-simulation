# Research Idea: Strategic Silence, Silence Blindness, and Multi-Agent Unraveling in Financial Disclosures

> Target Venue: ACL 2027 Main, Jan 4, 2027 ARR | Experiment Design: [02-experiment-design.md](02-experiment-design.md)

## 1. Motivation

In capital markets, corporate issuers have strong incentives to shape optimistic investor expectations while facing severe legal liability for false statements. Management therefore frequently relies on verifiable yet incomplete disclosures that omit adverse qualifiers, and responds to follow-up scrutiny with vague or evasive defenses.

This asymmetry becomes far more consequential as LLMs enter institutional investment research. Modern LLMs do well in verifying factual consistency within written text and flagging explicit rule violations, yet they struggle to recognize material omissions inside filings where every written sentence is true and formally compliant. Real markets rely on persistent analyst questioning, activist short-selling, and regulatory review to extract withheld facts. As investment workflows shift toward agent-to-agent pipelines, understanding whether silence blindness intensifies and which multi-agent structures can force truthful unraveling becomes urgent.

## 2. Status Quo

- **Disclosure Economics and Accounting**: Grossman 1981 and Milgrom 1981 show that when lying is prohibited, rational investors treat silence as the worst possible state, compelling full disclosure. Dye 1985 characterizes partial discounting when private endowment is unobservable. Hollander et al. 2010 demonstrate that interactive questioning turns passive silence into explicit refusal signals, while Jin, Luca, and Martin 2021 document systematic insufficient skepticism among human receivers.
- **NLP and FinNLP**: Prior work focuses on fake news, hallucination mitigation, and static fact-checking. Recent 2026 studies address related subproblems: RADAR at EMNLP 2026 uses static multi-agent debate to uncover half-truths without querying the source, EvasionBench scores management evasion in earnings calls, and FilingLoop models interactive IPO registration review between SEC staff and issuer counsel for compliance drafting. Our work fills a distinct gap: we study strategic silence in periodic 10-K and 10-Q filings, quantify downstream investor valuation and portfolio distortion, and test how market intermediary topologies and refusal discounting restore unraveling.

## 3. Research Questions

- **RQ1, Silence Blindness**: Faced with regulator-identified incomplete periodic filings $D_0$ versus complete disclosures $D_{\text{full}}$, do standalone LLM investors discount silence as disclosure theory predicts, or do they exhibit systematic optimistic bias in valuation, portfolio allocation, decision flips, and probabilistic beliefs?
- **RQ2, Institutional Intermediation**: When representative intermediaries such as sell-side analysts, activist short-sellers, free-form SEC reviewers, and static bull-versus-bear debate agents evaluate the filing, how much of the silence gap do they close, what false-positive cost do they impose on complete filings, and how do they fail under managerial evasion?
- **RQ3, Structured Multi-Agent Unraveling**: Under the exact same interaction budget and neutral issuer contract, can regulation-grounded slot gating combined with a stateful cross-round evasion ledger extract hidden facts or activate explicit refusal discounting while avoiding false alarms on complete filings?

## 4. Framework and Core Upgrades

To avoid noisy synthetic text deletion, we construct a natural experiment of 164 zero-rewrite real SEC Comment Letter pairs linking periodic $D_0$ to $D_{\text{full}}$, including 58 documented evasion cases and a 47-case strict blind Re-ID subset. Rather than relying on subjective Likert ratings, every investor decision runs through a deterministic financial engine computing Gordon Growth dual-channel DCF valuation haircuts, Black-Litterman portfolio weights, decision flip rates, and Log-Odds plus KL belief shifts.

| Stage | Research Question and Topology | Core Objective |
| :--- | :--- | :--- |
| **Exp 1** | RQ1: Company $D_0$ vs. $D_{\text{full}}$ -> Investor | Quantify standalone silence blindness across observable G-M triggers and latent Dye omissions |
| **Exp 2** | RQ2: Company <-> Institution, 3 rounds, plus static `debate_only` -> Investor | Mirror real market information chains, benchmark against static debate and real SEC probes, and measure refusal discounting |
| **Exp 3** | RQ3: Company <-> `UnravelControl`, 3 rounds -> Investor | Validate slot gating and cross-round evasion tracking against prompt-only `Checklist-SEC` and fair architectural ablations |

## 5. Broader Significance

1. **Pragmatic Inference Beyond Surface Text**: Advances LLM evaluation from verifying closed explicit claims to inferring the economic meaning of unsaid information.
2. **Systemic Risk in Agent-to-Agent Markets**: Warns that automated research pipelines lacking human skepticism toward silence could drive systematic overvaluation and market bubbles.
3. **Alignment Blind Spot Beyond Hallucination**: Highlights that current safety guardrails focus almost exclusively on fabrication and lies, leaving truthful yet selectively incomplete deception largely unguarded.

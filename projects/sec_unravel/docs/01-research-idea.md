# Research Idea: Strategic Silence, the Interrogation Paradox, and Bayesian-Sufficient Active Unraveling in Financial Disclosures

> Target Venue: ACL 2027 Main, Jan 4, 2027 ARR | Experiment Design: [02-experiment-design.md](02-experiment-design.md)

## 1. Motivation

In capital markets, corporate issuers face strict anti-fraud liability for explicit falsehoods yet retain wide discretion over what they leave unsaid. In periodic SEC filings, real disclosure omissions are fundamentally bilateral rather than purely optimistic. Management frequently withholds adverse operating, segment, or control facts to sustain higher valuations, yet filings also omit benign accounting-policy boundaries or one-time item breakdowns whose absence triggers excessive precautionary discounting. Across both regimes, incomplete filings severely distort institutional valuation and capital allocation.

As financial analysis moves toward multi-agent LLM workflows, a deeper failure mode emerges that we term the Interrogation Paradox. Standalone LLMs struggle to infer what is missing when every written sentence is formally true. Market and regulatory intermediaries can query the issuer to surface withheld facts, yet naive multi-round questioning generates prolonged adversarial accusations and zero-information boundary replies stating that sub-items are not tracked. Feeding unfiltered transcripts to downstream LLM investors induces severe attention pollution, inflicting heavy false-alarm penalties on already complete filings and often worsening overall valuation error relative to reading the incomplete filing passively.

## 2. Status Quo

- **Disclosure Economics and Statistical Sufficiency**: Grossman 1981 and Milgrom 1981 show that under anti-fraud constraints, rational receivers discount silence to force unraveling, while Dye 1985 models partial discounting when private information endowment is uncertain. Hollander et al. 2010 show that active questioning converts passive silence into observable refusal signals, and Jin, Luca, and Martin 2021 document bounded skepticism in human receivers. Meanwhile, Blackwell 1953 statistical sufficiency implies that zero-information confirmation turns carry zero fundamental signal and should not alter rational posterior beliefs, a property violated by attention-sensitive LLM investors.
- **NLP and FinNLP**: Prior work centers on hallucination detection and explicit claim verification. Recent 2026 benchmarks target adjacent tasks: RADAR at EMNLP 2026 applies static multi-agent debate without source interaction, EvasionBench scores earnings-call evasion, and FilingLoop simulates IPO registration drafting for regulatory compliance. None of these studies quantify bilateral valuation distortion in periodic 10-K and 10-Q filings, diagnose why active multi-agent interrogation degrades valuation accuracy, or enforce Bayesian sufficiency gating across incomplete and complete disclosures.

## 3. Research Questions

- **RQ1, Bilateral Silence Distortion**: Comparing regulator-identified incomplete periodic filings $D_0$ against complete disclosures $D_{\text{full}}$ across five model scales, how severely do real omissions distort DCF valuation, portfolio weights, and investment committee decisions across concealed bad-news and missing benign-clarification regimes?
- **RQ2, The Interrogation Paradox in Institutional Intermediation**: When market and regulatory intermediaries such as sell-side analysts, activist short-sellers, free-form SEC reviewers, and static debate agents evaluate a filing, why does higher raw hidden-fact recall fail to lower overall valuation error, and how severely do they penalize complete filings and evasive issuers?
- **RQ3, Statutory Ledgers versus Bayesian-Sufficient Active Unraveling**: Why do rigid statutory slot checklists paired with text-injected evasion ledgers backfire in bilateral disclosure environments, and can decoupling atomic multi-round pivot exploration from relative-to-filing semantic entailment gating achieve Pareto-optimal hidden-fact recovery, complete-filing zero false alarms, and evasion resilience?

## 4. Framework, Empirical Laws, and Pareto Frontier

We build a natural experiment of 164 zero-rewrite SEC Comment Letter pairs linking periodic $D_0$ to $D_{\text{full}}$, including 58 historical first-round evasion cases and a 47-case strict blind Re-ID slice. Every investor output passes through a deterministic financial engine computing Gordon Growth dual-channel DCF haircuts, Black-Litterman weights, decision flip rates, and probabilistic belief shifts, complemented by a cross-provider Judge Ensemble scoring Hidden Fact Recovery Rate `HFRR` with Krippendorff's $\alpha = 0.827$.

| Stage | Research Question and Topology | Core Objective and Empirical Finding |
| :--- | :--- | :--- |
| **Exp 1** | RQ1: Company $D_0$ vs. $D_{\text{full}}$ -> Investor across 5 models, 1,640 runs | Reveals symmetric bilateral distortion, ~35% to 46% bad-news gaps and ~33% to 37% benign clarifications, flipping ~46% to 50% of IC decisions |
| **Exp 2** | RQ2: Company <-> Institution, 3 rounds, plus `cot_only` and `debate_only`, 7,758 runs | Exposes the Interrogation Paradox: interactive roles recover 35% to 46% `HFRR` yet worsen `d0` MAE and inflict 9.3 to 19.6 pp disturbance on `dfull` |
| **Exp 3A** | RQ3 Diagnostic Baseline: 7-Slot `UnravelControl` + Binary Evasion Ledger, 3,474 runs | Demonstrates as an informative negative baseline that rigid rule slots and text evasion warnings boost bad-news recall to 60% to 77% but severely damage benign clarifications and complete filings |
| **Exp 3B** | RQ3 Proposed Method: `BSAU` and 4-step ablations around frozen agents, 3,474 runs | Wraps the exact frozen `free_sec` proposer and frozen Investor with atomic pivot exploration and Bayesian sufficiency entailment gating |

Three empirical regularities anchor our contributions:

1. **Precision-Recall Pareto Dominance**: Comparing `bsau_nofilter` to `bsau_full`, Bayesian sufficiency gating sacrifices only ~3 percentage points of `HFRR`, retaining ~89% to 92% of discovered hidden facts on capable models, while slashing complete-filing disturbance by 95% and locking 96.1% of all 492 complete filings at exact `0.00 pp` shift. Higher raw `HFRR` in unfiltered baselines comes at catastrophic signal-to-noise cost, placing `BSAU` strictly on the Pareto frontier.
2. **Law 1, Prior-Free Mixed Deployment and Real Evasion Dominance**: In realistic unlabeled deployment where an analyst does not know ex ante whether a filing is incomplete or complete, `BSAU` significantly outperforms every interactive market, regulatory, and 7-slot baseline across all three model families at $p = 0.001$, and ranks first across all three model families on the 58-case real SEC Round-1 evasion replay benchmark.
3. **Law 2, Capability-Conditioned Exploration Scaling**: On pure incomplete filings `d0`, net interactive gain scales with model capability and simulator disclosure propensity. On our strongest model DeepSeek-V4.1-Flash, `bsau_full` reduces `d0` MAE from 13.83 pp to 13.00 pp, significantly beating `free_sec`, `sell_side`, `short_seller`, and `bsau_nofilter` while matching human `oracle_full` at 13.09 pp. On smaller models where the frozen issuer simulator discloses novel facts in only 24.4% of cases, `BSAU` matches passive `d0` accuracy while acting as a safety shield that prevents the 1.7 to 4.1 pp `d0` degradation and 15.6 to 16.4 pp `dfull` collapse suffered by `free_sec` and 7-slot `UnravelControl`.

## 5. Broader Significance

1. **Bilateral Pragmatic Inference**: Moves financial NLP beyond one-directional skepticism by modeling both concealed downside risk and omitted benign accounting context.
2. **Information Hygiene in Multi-Agent Pipelines**: Establishes minimal-sufficient evidence filtering as a core design principle whenever downstream decision agents consume multi-round investigative transcripts.
3. **Alignment Against Selective Omission**: Demonstrates how outer decision-theoretic verification layers can counter truthful yet selectively incomplete disclosures without prompt-engineering the underlying reasoning agents.

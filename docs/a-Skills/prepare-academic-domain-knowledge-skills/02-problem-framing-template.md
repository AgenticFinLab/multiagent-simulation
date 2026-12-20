# Module 02: Problem Framing — Gap, Research Question, Hypothesis, Contribution

## Purpose

Extract how top papers in the domain define their research problems — the linguistic templates for identifying gaps, stating research questions, formulating hypotheses, and claiming contributions. This module directly enables writing the Introduction and framing sections of a paper.

## Extraction Scope

### Which sections of source papers to read:
- Introduction: paragraphs 1–3 (motivation and importance)
- Introduction: "gap" paragraph (what the literature lacks)
- Introduction: "this paper" paragraph (what we do)
- Introduction: "contribution" paragraph or bullet list
- Hypothesis development sections (if present)
- Abstract: the 1–2 sentences that state the research question

### What to look for:
- Sentences that transition from "the literature has X" to "but nobody has Y"
- Formal research-question statements ("We ask whether...", "This paper tests...")
- Hypothesis statements with directional predictions
- Contribution claims with scoping language ("Our paper makes three contributions...")

---

## Type 1: Gap Identification

How papers identify what is MISSING from the literature — the move from "here's what we know" to "here's what we don't know."

**Sentence-level template examples:**
- "Despite [established finding], no study has examined whether [X] extends to [new context/granularity/variable]"
- "The literature has established [A] and [B], but the joint question of [A∩B] remains unaddressed"
- "While [Author1] shows [X] at [coarse granularity], it remains unknown whether [X] survives at [finer granularity]"
- "A growing body of work documents [phenomenon], yet the mechanism through which [it operates] is poorly understood"

**Extraction cues:** Keywords: "however," "yet," "remains," "no study," "unaddressed," "open question," "blind spot," "gap," "limitation"

---

## Type 2: Research Question Formulation

The formal statement of what the paper investigates — typically one precise sentence.

**Sentence-level template examples:**
- "We test whether [signal X] measured at [granularity Y] under [baseline Z] carries incremental information about [outcome W] after controlling for [standard controls]"
- "This paper asks: does [mechanism] explain [observed phenomenon] beyond [known explanations]?"
- "We examine the extent to which [new variable] predicts [outcome] in [specific sample], net of [established predictors]"

**Extraction cues:** Keywords: "We test," "We examine," "We ask," "This paper investigates," "Our research question is"

---

## Type 3: Hypothesis Statement

How papers formulate testable predictions with directional claims and theoretical justification.

**Sentence-level template examples:**
- "If [theoretical mechanism], then we should observe [empirical pattern]. This leads to our first hypothesis:"
- "H1: [Signal X] is positively (negatively) associated with [outcome Y], after controlling for [Z]"
- "We predict that [X] because [theoretical reason derived from the discussion above]"
- "Under the [theory name] framework, we expect [directional prediction] to hold more strongly when [moderating condition]"

**Extraction cues:** "H1:", "We predict," "We hypothesize," "We expect," "If... then..." conditional structures followed by empirical implications

---

## Type 4: Contribution Claim

How papers state what they ADD to the literature — the "so what" and "how we advance knowledge."

**Sentence-level template examples:**
- "Our paper contributes to the literature in three ways. First, ... Second, ... Third, ..."
- "We make the following contributions: (i) we are the first to [X]; (ii) we provide evidence on [Y]; (iii) we develop a methodology for [Z]"
- "Our study advances the [literature strand] by showing that [finding], which extends [Author]'s result to [new domain/context]"
- "To the best of our knowledge, this is the first study to jointly [combine A, B, and C] in [context]"

**Extraction cues:** "contribute," "contribution," "advance," "extend," "first to," "novel," "new evidence," "shed light on"

**Important nuances by field:**
- Finance journals: contributions are typically scoped modestly ("We provide new evidence" rather than "We prove")
- CS venues: stronger claims acceptable ("We propose a novel framework that achieves...")
- Use "first" sparingly and only when verifiable — reviewers check

---

## Anti-patterns

| Bad Practice | Why It Fails | Better Alternative | Field |
|-------------|-------------|-------------------|-------|
| "Nobody has ever studied X" | Almost always false; reviewers will find counterexamples | "No prior study jointly combines [A], [B], and [C] in [context]" — scope precisely | all |
| "We prove that X causes Y" | Claiming causality without experimental design | "We provide evidence consistent with [X] predicting [Y]" or "Our identification strategy exploits [instrument]" | finance |
| Listing contributions that are really methodology steps | Confuses process with output | Contributions should state what KNOWLEDGE is added, not what STEPS were taken | all |
| "Our novel and innovative approach" | Adjective stacking without substance | Let the reader conclude novelty from the gap statement; state what you DO, not that it's "novel" | all |
| Starting the gap statement with "However" after no setup | Disorienting without the "territory" first | Establish what IS known (Move 1) before stating what ISN'T (Move 2) | all |
| "To the best of our knowledge, this is the first..." for non-unique claims | Damages credibility if reviewer finds prior work | Only use when genuinely confident; add hedging: "Among studies using [specific methodology/sample]..." | all |

---

## Output Quality Checks

- [ ] Gap statements capture the specific logical structure (what's known → what's missing → why it matters)
- [ ] Research question templates are parameterized with clear [slots] for signal, granularity, baseline, outcome, controls
- [ ] Hypothesis templates preserve the theory → prediction → empirical implication chain
- [ ] Contribution claims distinguish between empirical contributions (new evidence) and methodological contributions (new approach)
- [ ] All entries from finance sources include appropriate hedging levels

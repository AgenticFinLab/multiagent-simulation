# Module 08: Claims, Conclusions, and Impact Framing

## Purpose

Extract how papers STATE THEIR ACHIEVEMENTS after the work is done — the backward-looking rhetoric of conclusions, the calibration of claim strength, and the professional art of framing impact without over-claiming or under-claiming. This module covers the language of the Conclusion section, the "what we have shown" summary, and the domain conventions for how strongly one may assert findings.

This module is distinct from Module 02 (Problem Framing), which covers FORWARD-LOOKING claims in the Introduction ("we will test..."). This module covers BACKWARD-LOOKING claims in the Conclusion and Discussion ("we have shown...").

## Extraction Scope

### Which sections of source papers to read:
- Conclusion / Concluding Remarks (entire section)
- Discussion: final 2–3 paragraphs (the "big picture" synthesis)
- Abstract: last 1–2 sentences (the compressed conclusion)
- Introduction: final paragraph before the roadmap (the "preview of findings" — written in past tense in some journals)

### What to look for:
- How papers summarize their findings in one sentence
- The verb choices for different claim strengths (demonstrate > show > find > suggest > are consistent with)
- How papers frame IMPLICATIONS (practical and theoretical)
- How papers scope their claims (what they do NOT claim)
- How papers end — the final sentence of the paper (often reveals field norms)
- The balance between confidence and humility

---

## Type 1: Summary-of-Findings Statements

How papers compress their results into 1–3 sentences for the conclusion — the "we have shown" move.

**Sentence-level template examples:**

**(a) Strong form (for well-identified, robust findings):**
- "Our analysis demonstrates that [signal X] at [granularity] carries [incremental/significant] predictive information for [outcome Y], even after [controlling for Z / ruling out alternative W]"
- "We provide direct evidence that [mechanism] operates at [level/context], establishing [finding] as a [robust/new] empirical regularity"

**(b) Moderate form (for correlational or partially-identified findings):**
- "Our results show that [X] is [positively/negatively] associated with [Y] in [sample/context], consistent with [theoretical interpretation]"
- "We find that [signal] predicts [outcome] out-of-sample with [metric], suggesting that [interpretation] beyond what [alternative explanation] alone can account for"

**(c) Cautious form (for suggestive or preliminary evidence):**
- "Our evidence is consistent with [interpretation], although we cannot fully rule out [alternative]. The pattern we document suggests that [tentative conclusion]"
- "While our design does not permit causal identification, the [robustness of the pattern / economic magnitude / out-of-sample stability] makes [alternative explanation] unlikely"

**Extraction cues:** Located in the first paragraph of Conclusion. Keywords: "demonstrates," "shows," "finds," "suggests," "is consistent with," "we provide evidence," "our analysis establishes"

**Calibration note:** The choice between (a), (b), and (c) should match the IDENTIFICATION STRENGTH of the design:
- Experiment / natural experiment / strong IV → form (a) acceptable
- Panel regression with controls but no exogenous variation → form (b)
- Prediction exercise / correlation / small sample → form (c)

---

## Type 2: Implication and Significance Framing

How papers articulate WHY their findings MATTER — the practical and theoretical implications.

**Sentence-level template examples:**

**(a) Theoretical implications:**
- "Our findings have implications for [theory/literature]. Specifically, they suggest that [theoretical refinement needed], contrary to the prevailing view that [current assumption]"
- "These results inform the debate on [contested question] by providing [first/new/contradictory] evidence that [finding], consistent with [theory A] rather than [theory B]"

**(b) Practical implications:**
- "From a practical standpoint, our results suggest that [practitioners/regulators/investors] can [actionable insight] by [specific mechanism]"
- "Our findings are relevant to [stakeholder group] because [practical consequence of the finding]"

**(c) Methodological implications:**
- "Methodologically, our paper demonstrates that [approach/technique] can be [successfully/productively] applied to [new domain/problem], opening avenues for [future applications]"
- "Our pipeline establishes a [replicable/scalable] template for [type of analysis] that future work can adapt to [adjacent contexts]"

**Extraction cues:** Keywords: "implications for," "our findings suggest that practitioners," "from a [theoretical/practical/policy] standpoint," "relevant to," "opens avenues for"

---

## Type 3: Claim Scoping — What We Do NOT Claim

How papers explicitly LIMIT their claims — the professional restraint that builds credibility.

**Sentence-level template examples:**
- "We do not claim that [X] causes [Y]; our design identifies [predictive association / correlation / incremental information content], not a causal mechanism"
- "Our results are silent on [related but distinct question]. Whether [extension] holds remains an open question for future research"
- "We emphasize that our findings apply to [specific sample/context/time period]. Generalization to [broader context] requires [additional evidence/different design]"
- "Nothing in our analysis speaks to [explicitly out-of-scope claim]. [That question] involves [different considerations] that our framework does not address"
- "While our [signal/model] predicts [outcome] out-of-sample, we make no claim about [tradability / real-time implementability / economic exploitability] — that question requires [additional work on costs/execution/liquidity]"

**Extraction cues:** "we do not claim," "silent on," "does not speak to," "we emphasize that," "generalization requires," "remains an open question," "out of scope"

---

## Type 4: The Concluding Paragraph — Final Impression

How papers END — the very last paragraph that leaves the reader with a specific impression. This is arguably the most field-specific part of a conclusion.

**Paragraph-level template examples:**

**(a) The "wider significance" close (common in top finance journals):**
```
More broadly, our findings suggest that [wider point about markets/information/behavior]. As [relevant context — e.g., firms/regulators/investors] increasingly [trend], the [signal/mechanism] we document is likely to [grow in importance / require attention]. Understanding [this phenomenon] at [the level of detail we provide] is a prerequisite for [practical goal].
```

**(b) The "future agenda" close (common in CS/interdisciplinary):**
```
Our work opens several directions for future research. The most immediate is [next natural step]. More ambitiously, [farther-reaching extension] would test whether [bigger question]. We leave these questions for future work and hope that the [methodology/evidence/framework] developed here provides a useful foundation.
```

**(c) The "restrained summary" close (common in econometrics/methodology papers):**
```
In summary, [one-sentence restatement of main finding]. The [design feature] we introduce addresses [specific limitation of prior work]. Whether [finding] extends to [other contexts] is an empirical question that we leave open.
```

**(d) The "call to action" close (less common but impactful):**
```
Our results carry a clear implication for [audience]: [specific actionable message]. The evidence we present suggests that [ignoring/adopting X] [consequence]. As the field moves toward [trend], the [framework/discipline] we develop here offers a path forward.
```

**Extraction cues:** The literal last paragraph of the paper. Pay attention to: does it end on a FINDING, on a QUESTION, on an IMPLICATION, or on a CALL? Field norms vary.

---

## Type 5: Verb Calibration for Claim Strength

A domain-specific LEXICON of verbs ordered by assertiveness, for use throughout the paper's concluding sections.

**Graduated verb scale (strongest → weakest):**

| Strength | Verbs | When Appropriate |
|----------|-------|-----------------|
| Very strong | prove, demonstrate, establish | Only with formal proof or very strong identification (rare in empirical work) |
| Strong | show, provide evidence, document | Well-identified empirical finding with robustness |
| Moderate | find, indicate, reveal | Standard empirical finding |
| Moderate-weak | suggest, are consistent with, point to | Correlational or partially-identified finding |
| Weak | raise the possibility, may indicate, appear to | Preliminary or exploratory evidence |
| Descriptive (neutral) | report, present, describe, characterize | Pure description without causal/predictive claim |

**Field-specific notes:**
- Finance journals: "demonstrate" is reserved for very strong results; default is "show" or "find"
- CS/ML: "demonstrate" used more freely (for system performance); "achieve" common for metrics
- The verb "prove" is almost NEVER appropriate in empirical social science

---

## Anti-patterns

| Bad Practice | Why It Fails | Better Alternative | Field |
|-------------|-------------|-------------------|-------|
| "We have proven that X causes Y" | Empirical work doesn't "prove"; causality requires identification | "We provide evidence consistent with X predicting Y" (or specify the identification: "Using [instrument], we show...") | finance |
| Conclusion merely repeats the Abstract | Adds no value; reader already read the Abstract | Conclusion should ADD interpretation, implication, and scope that weren't in the Abstract | all |
| "Our revolutionary/groundbreaking/paradigm-shifting approach" | Self-aggrandizing; reviewer backlash guaranteed | Let the findings speak; use measured language: "Our approach enables [specific capability]" | all |
| Ending with a long wish-list of future work | Signals the paper is incomplete; reviewer asks "why didn't you do those?" | Keep future work to 2–3 items maximum; frame as EXTENSIONS, not things that should have been in this paper | all |
| Claiming implications for practitioners without specifics | Generic platitudes ("has implications for regulators") add nothing | Be specific: "Regulators monitoring [X] could use [our signal/method] to [specific action]" | all |
| Over-hedging the conclusion ("might possibly maybe...") | Sounds like the authors don't believe their own results | Pick your main specification, state the finding clearly ONCE, then qualify afterward | all |
| Under-scoping: claiming the result generalizes beyond the sample without evidence | Reviewer immediately asks "would this hold in [other context]?" | Explicitly state the boundary: "Our findings apply to [sample scope]; generalization to [broader context] awaits future work" | all |

---

## Output Quality Checks

- [ ] Summary-of-findings entries are calibrated to identification strength (strong/moderate/cautious)
- [ ] Implication entries distinguish theoretical, practical, and methodological implications
- [ ] Claim-scoping entries explicitly name what is NOT claimed (not just vague hedging)
- [ ] Concluding paragraph examples represent multiple closing strategies (significance / agenda / summary / call)
- [ ] Verb calibration table reflects FIELD-SPECIFIC norms (not just generic English)
- [ ] Anti-patterns address the specific failure modes of the user's target venue

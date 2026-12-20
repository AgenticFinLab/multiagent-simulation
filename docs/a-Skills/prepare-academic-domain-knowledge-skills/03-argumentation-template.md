# Module 03: Argumentation, Reasoning, and Domain Epistemology

## Purpose

Extract how papers in the domain BUILD ARGUMENTS — the logical chains from premise to conclusion, the evidence-marshaling patterns, the hedging conventions, and most critically, the domain's standards for what counts as valid evidence and sound reasoning.

## Extraction Scope

### Which sections of source papers to read:
- Introduction: reasoning paragraphs that connect literature to hypotheses
- Hypothesis development / Theoretical framework sections
- Discussion / Interpretation sections (where results are explained)
- "Identification" or "Empirical Strategy" sections (reasoning about causality)
- Robustness discussion (reasoning about alternative explanations)
- Footnotes (often contain important qualifications)

### What to look for:
- Logical connectives and reasoning markers ("therefore," "this implies," "consistent with")
- Conditional reasoning ("if X is true, then we should observe Y")
- Elimination arguments ("ruling out alternative explanation Z")
- Evidence-strength calibration ("strong evidence" vs "suggestive evidence" vs "consistent with")
- Hedging and precision language

---

## Type 1: Logical Chains (Premise → Inference → Conclusion)

How papers structure multi-step reasoning from established facts to new claims.

**Paragraph-level template examples:**
- "[Established fact from literature]. This implies that [logical consequence]. If [consequence] holds, then [observable prediction]. We test this by..."
- "The key economic intuition is as follows. [Mechanism description in plain language]. This generates a testable prediction: [specific empirical implication]."
- "[Result A] together with [Result B] rules out [Alternative explanation C], leaving [Preferred explanation D] as the most parsimonious account."

**Extraction cues:** "implies," "therefore," "it follows that," "taken together," "ruling out," "this reasoning suggests," "the logic is"

---

## Type 2: Evidence Marshaling

How papers introduce, present, and interpret evidence — the craft of connecting data to claims.

**Sentence-level template examples:**
- "Consistent with [hypothesis/prediction], we find that [result with coefficient and significance]"
- "Table [N] provides [strong/suggestive/no] evidence for [claim]: the coefficient on [X] is [positive/negative] and [statistically significant at the Y% level / insignificant]"
- "The economic magnitude is [substantial/modest]: a one-standard-deviation increase in [X] is associated with a [N]-basis-point [increase/decrease] in [Y], representing [Z]% of the unconditional mean"
- "These findings complement [Author]'s result by showing that [extension/confirmation], albeit in a [different sample/context/granularity]"

**Extraction cues:** "consistent with," "we find that," "the evidence suggests," "the magnitude implies," "complementing," "corroborating"

---

## Type 3: Counter-argument and Qualification

How papers acknowledge limitations, address alternative explanations, and maintain credibility through intellectual honesty.

**Sentence-level template examples:**
- "One concern is that [alternative explanation]. We address this in two ways: first, [test/control]; second, [robustness check]"
- "We acknowledge that our design cannot fully rule out [issue]. However, [mitigation] makes [alternative] unlikely because [reasoning]"
- "This result should be interpreted with caution because [reason]. Nevertheless, [qualification that preserves the main point]"
- "An alternative interpretation of [finding] is [alternative]. We consider this unlikely for [N] reasons: (1)...; (2)...; (3)..."

**Extraction cues:** "one concern," "alternative explanation," "caveat," "limitation," "we cannot rule out," "with caution," "nevertheless"

---

## Type 4: Hedging and Precision Language

The calibration of claim strength — how to be neither too bold nor too weak.

**Phrase-level examples (graduated from strong to weak):**
- Strong: "demonstrates," "establishes," "provides direct evidence"
- Moderate: "suggests," "is consistent with," "provides evidence for"
- Weak: "is suggestive of," "may indicate," "raises the possibility"
- Neutral: "documents," "reports," "shows" (descriptive, no causal implication)

**Hedging constructions:**
- "To the extent that [assumption holds], our results indicate..."
- "Under the maintained assumption of [X], [finding] implies [conclusion]"
- "While our evidence is correlational rather than causal, the [features of our design] mitigate common endogeneity concerns"

**Extraction cues:** Modal verbs (may, might, could, would), conditional clauses, assumption-explicit framing

---

## Type 5: Domain Epistemology — What Counts as Evidence

The field's implicit standards for valid reasoning. This is the META-LEVEL — not individual arguments but the RULES OF ARGUMENTATION the field accepts.

**Questions this type answers:**
- What constitutes "identification" in this field? (IV? DiD? RDD? Matching? Or is prediction-without-causality acceptable?)
- What counts as "economically meaningful" vs. merely "statistically significant"?
- What is the field's attitude toward out-of-sample testing vs. in-sample?
- What counts as a "clean comparison"?
- What level of generalization is acceptable from the sample to the population?
- When can you say "causal" vs. when must you say "predictive"?

**Extraction cues:** Look for meta-statements about evidence quality: "clean identification," "well-identified," "credible," "compelling evidence," "merely predictive," "economically trivial." Also look at what reviewers/discussants criticize (often visible in revised paper footnotes).

**Example domain standards (to be filled from source papers):**
- "In empirical finance, a result is considered economically meaningful when the effect magnitude exceeds transaction costs / is comparable to known risk premia"
- "In this literature, prediction suffices — causal identification is desirable but not required for [type of contribution]"
- "The standard for robustness in [sub-field] requires at minimum: alternative specifications, alternative samples, alternative measurement"

---

## Anti-patterns

| Bad Practice | Why It Fails | Better Alternative | Field |
|-------------|-------------|-------------------|-------|
| "This proves that X causes Y" (without experimental design) | Overclaiming; violates epistemological norms | "Our evidence is consistent with X predicting Y; the [design feature] mitigates but cannot fully eliminate reverse causality" | finance |
| "Obviously, X implies Y" | Dismissive of reader; often the implication is NOT obvious | "If [stated assumption], then X implies Y" — make the logical step explicit | all |
| Hedging so much that no claim remains | Reviewer reads it as "the authors don't believe their own results" | Pick your strongest specification, state the result cleanly, THEN hedge in the robustness discussion | all |
| Using "significant" alone (without "statistically" or "economically") | Ambiguous in fields where both matter | Always qualify: "statistically significant (t = 2.58)" or "economically significant (4.2% of mean)" | finance |
| Claiming novelty for the statistical method rather than the economic insight | Reviewers at finance journals care about economic contribution, not technical novelty | Frame the contribution as economic/scientific insight enabled by the method, not the method itself | finance |

---

## Output Quality Checks

- [ ] Logical chains are complete (no implicit steps left unstated)
- [ ] Evidence-marshaling entries include both the PATTERN and a calibration of claim strength
- [ ] Counter-argument entries show both the concern AND how top papers address it
- [ ] Hedging language is graduated (reader can choose appropriate strength for their claim)
- [ ] Domain epistemology section captures field-specific standards, not generic "science" norms
- [ ] Anti-patterns are sourced from actual reviewer/community expectations in the field

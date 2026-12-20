# Module 06: Results Reporting, Discussion, and Limitations

## Purpose

Extract how papers REPORT, INTERPRET, and QUALIFY their empirical findings — the formulaic language for presenting coefficients, discussing economic magnitude, describing tables/figures, handling robustness, and acknowledging limitations. This module enables writing Results and Discussion sections that meet field-standard conventions.

## Extraction Scope

### Which sections of source papers to read:
- Results / Empirical Results sections (primary)
- Discussion / Interpretation sections
- Robustness / Sensitivity Analysis sections
- Limitations / Caveats sections (or paragraphs)
- Conclusion sections (final-paragraph qualifications)
- Table and Figure notes

### What to look for:
- How coefficients are introduced and interpreted
- How economic magnitude is conveyed (beyond statistical significance)
- How tables are described in text (Panel A/B, Column numbering)
- How robustness checks are framed
- How null/negative results are handled
- How limitations are acknowledged without undermining the paper

---

## Type 1: Statistical Reporting Conventions

How papers present regression coefficients, test statistics, significance levels, and model fit.

**Sentence-level template examples:**
- "The coefficient on [X] is [value] (t = [value]), statistically significant at the [1/5/10]% level"
- "Column ([N]) of Table [N] reports the result: [variable] enters [positively/negatively] and [significantly/insignificantly], with a coefficient of [value] (standard error [value])"
- "The R² [increases from X to Y / is Z], indicating that [variable] explains an additional [N]% of the variation in [dependent variable] beyond [controls]"
- "The F-statistic for [joint test / instrument relevance] is [value], well above the [Stock-Yogo / conventional] critical value of [threshold]"
- "The difference between [group A] and [group B] is [value] (t = [value]; p = [value]), [confirming/failing to confirm] [hypothesis]"

**Extraction cues:** "coefficient," "t-statistic," "significant at," "p-value," "R²," "F-statistic," "standard error"

---

## Type 2: Economic Magnitude Interpretation

How papers translate statistical significance into economic MEANINGFULNESS — the "so what" of the numbers.

**Sentence-level template examples:**
- "A one-standard-deviation increase in [X] is associated with a [N]-basis-point [increase/decrease] in [Y], representing [Z]% of the sample mean (unconditional standard deviation)"
- "To put this in perspective, the magnitude of [effect] is [comparable to / X times larger than / roughly half of] the effect of [known benchmark variable]"
- "The economic significance is [substantial/modest/trivial]: moving from the 25th to the 75th percentile of [X] implies a [N] [unit] change in [Y], equivalent to [interpretation]"
- "At the median firm, this translates to approximately $[N] million in [market value / earnings / revenue], or [N]% of [appropriate denominator]"

**Extraction cues:** "one-standard-deviation," "economic magnitude," "to put this in perspective," "translates to," "equivalent to," "basis points"

---

## Type 3: Robustness and Sensitivity

How papers present sensitivity analyses and alternative specifications without undermining main results.

**Sentence-level template examples:**
- "Our main results are robust to [list of alternative specifications]. Table [N] presents [alternative approach]; the coefficient on [X] remains [positive/negative] and [significant/similar in magnitude]"
- "We verify that our findings are not driven by [concern]: (i) [test addressing concern]; (ii) [alternative test]. Results are qualitatively unchanged"
- "As a placebo test, we [describe procedure]. If our main result reflects [true mechanism] rather than [spurious pattern], we expect [prediction for placebo]. Table [N] confirms: [placebo result]"
- "We re-estimate our baseline using [alternative method / alternative sample / alternative variable definition]. Point estimates are [similar / somewhat larger / somewhat smaller] (Column [N] of Table [N])"

**Extraction cues:** "robust to," "robustness," "sensitivity," "placebo test," "alternative specification," "qualitatively unchanged," "subsample"

---

## Type 4: Table and Figure Description Conventions

The formulaic language for describing tables and figures IN the text body — highly field-specific conventions.

**Sentence-level template examples:**
- "Table [N] reports [the baseline regression / summary statistics / correlation matrix]. Panel A presents [content]; Panel B presents [content]"
- "Column (1) includes [minimal controls]. Column (2) adds [additional controls]. Column (3) further includes [fixed effects]. The coefficient on [X] remains stable across specifications"
- "Figure [N] plots [Y-axis variable] against [X-axis variable] for [subgroups]. The [pattern/trend] is consistent with [interpretation]"
- "[Dependent variable] is regressed on [independent variable(s)] with [controls/FE]. Standard errors (in parentheses) are clustered at the [level]. ***, **, and * denote significance at 1%, 5%, and 10% levels"
- "The online appendix (Table [A.N]) presents [additional results that corroborate the main finding]"

**Extraction cues:** "Table [N] reports," "Column ([N])," "Panel A/B," "Figure [N] plots," "standard errors in parentheses," "denote significance"

---

## Type 5: Null and Negative Result Handling

How papers report results that do NOT support hypotheses — the art of being honest without being defeatist.

**Sentence-level template examples:**
- "We find no statistically significant association between [X] and [Y] (Table [N], Column [N]). This null result is informative in that it rules out [mechanism/explanation]"
- "Contrary to [our prediction / prior findings], [variable] does not significantly predict [outcome] in our sample. One interpretation is [explanation]; an alternative is [explanation]"
- "The coefficient on [X] is [positive/negative] but statistically insignificant (t = [value]), suggesting that [interpretation within the power of our test]"
- "While [main hypothesis] is supported, we note that [subsidiary prediction] receives only weak support. This may reflect [limitation of our design] rather than absence of the effect"
- "The lack of significance on [variable] is consistent with [theoretical mechanism that predicts no effect], rather than indicating a Type II error, given our sample size provides power to detect effects of [minimum magnitude]"

**Extraction cues:** "no significant," "contrary to," "insignificant," "null result," "informative null," "lack of significance," "fails to reject"

---

## Type 6: Limitations and Future Work

How papers acknowledge weaknesses gracefully — maintaining credibility without undermining the contribution.

**Sentence-level template examples:**
- "Our study is subject to [N] limitations. First, [limitation]. While [mitigation], future research with [better data/design] could provide [stronger evidence]. Second, ..."
- "We acknowledge that our [sample/design/method] precludes [specific claim]. Our results should therefore be interpreted as [appropriate scope of inference]"
- "An important boundary condition is [context in which our findings may not generalize]. Extending our analysis to [broader context] is a natural avenue for future research"
- "Several avenues for future research emerge from our findings. First, [natural extension]. Second, [deeper mechanism question]. Third, [applied implication worth testing]"

**Extraction cues:** "limitation," "caveat," "boundary condition," "future research," "acknowledge," "precludes," "we cannot rule out"

---

## Anti-patterns

| Bad Practice | Why It Fails | Better Alternative | Field |
|-------------|-------------|-------------------|-------|
| Reporting only p-values without coefficients | Not informative about effect direction or magnitude | Always report coefficient + SE (or t-stat) + significance level together | all |
| "The results are highly significant" without economic interpretation | Statistical significance ≠ importance | Follow with economic magnitude: "A 1-SD increase implies..." | finance |
| Listing 20 robustness tests without structure | Reads as defensive; reviewer wonders what's being hidden | Group by the CONCERN being addressed: "To rule out [X], we..." | all |
| "These results definitively prove..." | Overclaiming; results don't "prove" in empirical work | "These results provide [strong] evidence consistent with [hypothesis]" | all |
| Burying null results or not reporting them | Selective reporting; may be caught in replication | Report clearly; explain why the null is informative or acknowledge power limitations | all |
| Apologizing excessively for limitations | Makes reader doubt the paper has value | State the limitation factually, note mitigation, then move forward: "Despite this, our findings contribute..." | all |

---

## Output Quality Checks

- [ ] Statistical reporting entries include the full format (coefficient + test stat + significance level + interpretation)
- [ ] Economic magnitude entries include at least one concrete "dollar" or "percentage of mean" benchmark
- [ ] Robustness entries are structured by CONCERN (what alternative explanation is being addressed), not by test number
- [ ] Table/figure description entries cover Panel/Column/Figure conventions for the target field
- [ ] Null result entries distinguish between "informative null" and "power limitation"
- [ ] Limitation entries are paired with mitigations or scope-clarifications

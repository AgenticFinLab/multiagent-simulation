# Module 05: Methodology and Experimental Design Description

## Purpose

Extract how papers in the domain DESCRIBE their empirical approach — the linguistic conventions for presenting data, defining variables, specifying models, and justifying design choices. This module enables writing Data/Methodology/Empirical Strategy sections that match field conventions.

## Extraction Scope

### Which sections of source papers to read:
- Data / Sample Construction sections
- Variable Definition / Measurement sections
- Empirical Strategy / Identification / Model Specification sections
- Research Design / Experimental Setup sections
- Table notes (often contain crucial methodology details)
- Appendices with robustness methodology

### What to look for:
- Sample-construction narratives ("We start with... We exclude... Our final sample contains...")
- Variable operationalization ("We measure X as..." "Following [Author], we define...")
- Model specification in prose ("We estimate the following specification...")
- Design-rationale statements ("We choose this approach because...")
- Temporal structure descriptions ("Our sample covers... We use [year] as the training cutoff...")

---

## Type 1: Sample and Data Description

How papers describe their data sources, sample construction, and filtering criteria.

**Sentence-level template examples:**
- "Our sample begins with [all firms/observations] in [database] between [start year] and [end year]. We impose the following filters: (i) [filter 1]; (ii) [filter 2]; (iii) [filter 3]. The resulting sample contains [N] [observation unit]-[time unit] observations"
- "We obtain [data type] from [source], [data type] from [source], and merge using [identifier]. We require non-missing values for [key variables], yielding [N] observations"
- "Table [N] reports summary statistics. The mean (median) [variable] is [X] ([Y]), with a standard deviation of [Z]. The distribution is [right-skewed / approximately normal / heavy-tailed]"
- "Panel A of Table [N] presents the sample composition by [dimension]. [Description of patterns in the distribution]"

**Extraction cues:** "our sample," "we obtain," "we require," "resulting in," "summary statistics," "Table 1 reports"

---

## Type 2: Variable Operationalization

How papers connect abstract constructs to concrete measurements — the "we measure X as..." sentence.

**Sentence-level template examples:**
- "We measure [construct] as [formula/procedure], following [Author (Year)]"
- "Our dependent variable is [name], defined as [precise formula]. This captures [what the variable represents economically]"
- "[Variable name] is constructed as [procedure]. Positive values indicate [interpretation]; negative values indicate [interpretation]"
- "We winsorize [variables] at the [1st and 99th / 5th and 95th] percentiles to mitigate the influence of outliers"
- "We standardize [variable] to have zero mean and unit variance within each [cross-section unit] to facilitate [comparison/interpretation]"

**Extraction cues:** "defined as," "measured as," "constructed as," "captured by," "proxied by," "following [Author]'s definition"

---

## Type 3: Model Specification in Prose

How papers verbally describe their regression/model specifications — the bridge between the equation and the reader's understanding.

**Sentence-level template examples:**
- "We estimate the following panel regression: [equation reference]. The dependent variable is [Y], the key independent variable is [X], and we include [controls] as control variables"
- "Our baseline specification takes the form: Y_{i,t} = α + β X_{i,t} + γ' Z_{i,t} + δ_i + θ_t + ε_{i,t}, where δ_i and θ_t denote firm and time fixed effects, respectively"
- "We cluster standard errors at the [firm/industry/date] level to account for [within-cluster correlation / serial dependence]"
- "The coefficient of interest is β, which captures the [incremental / marginal] association between [X] and [Y], holding [controls] constant"
- "We augment the baseline specification with [additional term], which allows us to test [hypothesis about interaction/moderation]"

**Extraction cues:** "we estimate," "baseline specification," "the coefficient of interest," "we include," "fixed effects," "clustered at"

---

## Type 4: Design Rationale

How papers JUSTIFY their methodological choices — the "why we do it this way" argument.

**Sentence-level template examples:**
- "We adopt [approach] rather than [alternative] because [reason]. The advantage of our approach is [specific benefit]; the cost is [acknowledged limitation]"
- "This design choice addresses [specific concern about endogeneity / selection / measurement error] by [mechanism through which it helps]"
- "The [temporal/cross-sectional] variation in [variable] provides a natural setting to test [hypothesis] because [reason]"
- "We use [method] for identification. The key assumption is [identification assumption]. This assumption is plausible because [evidence/reasoning]"
- "Our pre-registered design specifies [procedure] before any data observation, eliminating [specific concern about researcher degrees of freedom]"

**Extraction cues:** "we adopt," "this addresses," "the advantage is," "the key assumption," "identification relies on," "pre-registered"

---

## Type 5: Temporal and Pipeline Structure

How papers describe the chronological or sequential structure of their empirical design — training/validation/test splits, look-ahead bias prevention, pipeline stages.

**Sentence-level template examples:**
- "We split the sample chronologically: [years A–B] serve as the training set, [years C–D] as validation, and [years E–F] as the held-out test set. No information from [later period] enters [earlier stage]"
- "To prevent look-ahead bias, we ensure that [specific procedure]. Specifically, [model/variable] at time t uses only information available as of [t-k]"
- "Our pipeline proceeds in [N] stages: Stage 1 [description]; Stage 2 [description]; Stage 3 [description]. Stages are executed sequentially with no information leakage across the temporal boundary"
- "We re-estimate the model annually using an expanding (rolling) window of [N] years, producing [N] out-of-sample predictions per stock per period"

**Extraction cues:** "split chronologically," "training / validation / test," "look-ahead bias," "pipeline," "expanding window," "rolling"

---

## Anti-patterns

| Bad Practice | Why It Fails | Better Alternative | Field |
|-------------|-------------|-------------------|-------|
| Describing the model without stating what each variable captures economically | Reader sees math but not meaning | After the equation, explain: "β captures [economic meaning]" | all |
| "We use standard controls" without listing them | Not reproducible; reviewer doesn't know what you controlled for | List controls explicitly or cite a specific paper whose control set you follow | all |
| Claiming "no look-ahead bias" without explaining the mechanism | Assertion without evidence | Describe the specific temporal discipline: what information is available at each decision point | finance / ML |
| Describing every robustness test in the methodology section | Methodology should describe the MAIN design; robustness comes in Results | Keep methodology focused on the primary specification; preview robustness briefly, detail in Results | finance |
| Mixing software implementation details with methodological description | Conflates the WHAT with the HOW | Methodology describes the statistical/analytical approach; implementation details go in appendix or footnotes | finance |

---

## Output Quality Checks

- [ ] Sample description entries include: source database, time period, observation unit, sample size, key filters
- [ ] Variable entries include: name, formula/procedure, interpretation, source of the definition (original or following X)
- [ ] Model specification entries include: dependent variable, key independent variable, controls, fixed effects, SE clustering
- [ ] Design rationale entries state both the ADVANTAGE of the chosen approach and the ALTERNATIVE it dominates
- [ ] Temporal structure entries make the information-set at each decision point explicit

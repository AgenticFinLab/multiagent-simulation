# Module 01: Terminology and Concept Definitions

## Purpose

Extract the precise vocabulary of the domain — the nouns, compound terms, abbreviations, and notational conventions that insiders use and outsiders get wrong. This module produces a domain glossary that enables the user to write with terminological precision.

## Extraction Scope

### Which sections of source papers to read:
- Abstract (condensed terminology)
- Introduction §1–2 (key terms introduced in context)
- Variable definition / "Key Variables" subsections
- Footnotes that clarify terminology
- Tables: column headers and row labels (often contain the canonical term)

### What to look for:
- Formal definitions ("We define X as...")
- Implicit definitions (term used with enough context to infer precise meaning)
- Abbreviations and their expansions
- Synonyms / alternative names for the same concept
- Mathematical notation tied to verbal terms
- Units of measurement and their conventions

---

## Type 1: Technical / Methodological Terms

Terms for statistical methods, econometric techniques, ML architectures, evaluation metrics, and computational procedures.

**Examples of what belongs here:**
- "double-selection LASSO" (a specific two-stage variable-selection procedure)
- "Diebold–Mariano test" (pairwise forecast-comparison statistic)
- "knowledge distillation" (teacher-student model compression)
- "cluster-robust standard errors" (SE clustered at firm level)

**Extraction cues:** Look for terms that describe HOW something is measured/tested, not WHAT is measured.

---

## Type 2: Domain-Construct Terms

Research-domain-specific concepts — the theoretical constructs, phenomena, and mechanisms that the field studies.

**Examples of what belongs here:**
- "standardized unexpected earnings (SUE)" (the outcome variable construct)
- "earnings management" (a phenomenon in accounting)
- "fusion-regime confound" (a specific failure mode in multimodal models)
- "within-speaker baseline" (a control design concept)

**Extraction cues:** Look for terms that describe WHAT is being studied or theorized about. These often appear in hypothesis statements and conceptual frameworks.

---

## Type 3: Outcome / Variable Terms

The specific names for dependent variables, independent variables, control variables, and instrumental variables as used in the field.

**Examples of what belongs here:**
- "filing-window abnormal return CAR[0,+3]" (a specific DV)
- "post-knowledge-cutoff sample" (a temporal restriction on the sample)
- "book-to-market ratio" (a standard control)
- "EDGAR machine-download count" (an instrumental variable)

**Extraction cues:** Found in methodology/data sections, table headers, and regression specifications. These are the OPERATIONALIZED versions of Type 2 constructs.

---

## Type 4: Data Source and Measurement Tool Terms

Names of datasets, databases, software tools, benchmarks, and data providers that are standard references in the field.

**Examples of what belongs here:**
- "Compustat" (financial statement database)
- "CRSP" (stock price database)
- "Praat v5.3.41" (acoustic analysis software)
- "MT-Bench" (LLM evaluation benchmark)
- "I/B/E/S" (analyst forecast database)

**Extraction cues:** Proper nouns or branded names used without explanation (insider assumes reader knows them). Often in Data sections.

---

## Type 5: Notation and Typographic Conventions

Mathematical symbols, subscript/superscript conventions, and formatting norms for variables in equations and prose.

**Examples of what belongs here:**
- "r_{i,t+1}" (firm i's return at month t+1)
- "SUE_{t+1}" (next-period standardized unexpected earnings)
- "CAR[0,+3]" (cumulative abnormal return, event window notation)
- "Δtone" (change in tone, delta notation)
- "R²_OOS" (out-of-sample R-squared, subscript convention)
- "t = 3.42" (t-statistic inline format)
- "p < 0.01" (significance level format)

**Extraction cues:** Found in equations, table notes, and inline result reporting. Pay attention to whether the field uses subscripts, superscripts, brackets, or parentheses for specific meanings.

---

## Anti-patterns

| Bad Practice | Why It Fails | Better Alternative | Field |
|-------------|-------------|-------------------|-------|
| Using "earnings surprise" without specifying standardization | Ambiguous — could mean raw or standardized | "standardized unexpected earnings (SUE)" with explicit formula reference | finance |
| Writing "the ML model" in a finance paper | Too vague; finance readers expect specific architecture names | "the gradient-boosted regression tree (GBRT)" or specific model name | finance |
| Using "significant" without "statistically" or "economically" | Ambiguous in empirical finance where both types matter | "statistically significant at the 5% level" or "economically significant (1-SD increase → 3.2 bp)" | finance |
| Inventing abbreviations not established in the field | Confuses readers, looks like outsider work | Use the field's established abbreviation or spell out fully | all |
| Mixing notation systems (e.g., CAR(0,3) vs CAR[0,+3]) | Inconsistency suggests unfamiliarity with the standard | Pick the dominant convention in your target venue and use it consistently | all |

---

## Output Quality Checks

- [ ] Every term has a source attribution
- [ ] Variants and synonyms are cross-referenced (e.g., SUE → "earnings surprise" → "forecast error")
- [ ] Mathematical notation includes both the symbol AND its verbal equivalent
- [ ] Data source terms include the provider/host (e.g., "Compustat via Wharton Research Data Services")
- [ ] No term is defined only by circular reference to another undefined term

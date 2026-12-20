---
name: prepare-academic-domain-knowledge
description: Extract domain-specific academic writing resources (terminology, problem framing, argumentation, positioning, methodology description, results reporting, narrative synthesis, claims and conclusions) from a user-provided Related-Work document and original paper sources. Use when the user needs to prepare professional-grade domain knowledge for academic paper writing.
version: 1.0.0
---

# Prepare Academic Domain Knowledge

## Purpose

Transform a corpus of reviewed academic papers — navigated via a Related-Work document — into a structured, reusable knowledge base of domain-specific writing resources. The output enables the user to write at field-expert level by providing:

- Precise terminology with definitions and variants
- Problem-framing templates calibrated to the domain
- Argumentation patterns and domain epistemology
- Positioning and literature-integration language
- Methodology description conventions
- Results-reporting formulae and table/figure language
- Multi-paper narrative synthesis patterns
- Claims, conclusions, and impact framing rhetoric

All extractions come from **original paper full text** (highest priority), supplemented by reading notes and the Related-Work document for structural navigation.

## Prerequisites

- A completed Related-Work.md (or equivalent structured literature review document)
- Access to original paper full text (arXiv HTML, SSRN, publisher pages) for the majority of reviewed papers
- Optional: per-paper reading notes with verbatim quotes

## Source Priority Chain

```
Priority 1: Original paper full text (published HTML > arXiv/SSRN HTML > PDF via extraction)
Priority 2: Reading notes that themselves contain verbatim quotes copied from the original
Priority 3: Related-Work.md paraphrase (NAVIGATION ONLY — never a primary extraction source)

Rule: If a paper's full text cannot be accessed → mark [skipped: no full-text access]
      → do NOT extract from paraphrased summaries alone
```

### HARD RULE — Original-Text Grounding (NO FABRICATION)

Every extracted entry MUST be grounded in a verbatim string that exists in the original paper text. Reading notes qualify ONLY if they themselves carry a direct quote from the original (i.e., the note's own verbatim block was copied from the paper). Related-Work.md paraphrase is NEVER an acceptable source of a grep anchor.

Concretely:

1. Before extracting from any paper P, the agent MUST first attempt full-text acquisition via WebFetch/WebSearch/local reading notes.
2. If P's full text (or a verbatim quote block within the reading notes) is available → extract with a real grep anchor drawn from that text.
3. If P's full text is NOT available AND the reading notes contain no verbatim quote for the specific target concept → the agent MUST NOT invent an anchor. Two acceptable behaviours:
   - (Preferred) SKIP the entry entirely for that paper.
   - (Fallback) Emit the entry with `[no-original-text]` in the source column and use `(无原文 / no verbatim anchor available)` in the grep-anchor slot. This entry is exempt from grep-verifiability but MUST NOT be counted toward any "verified" statistic in the verification report.
4. If a whole paper falls into the no-original-text bucket, its coverage MUST be reported in the accessibility report AND in the verification report's "Skipped or ungrounded papers" section.
5. Under no circumstance is it acceptable to fabricate a plausible-looking quote, to paraphrase the Related-Work.md summary and label it a grep anchor, or to reuse an anchor from a different paper. Any such practice is a critical failure of this skill.

The verification phase (Phase 5, Step 5.2) MUST batch-check that every grep anchor either (a) exists verbatim in the original paper text, or (b) carries the `[no-original-text]` marker.

## Output Structure

The skill produces 8 module files in `prepared-academic-domain-knowledge/` (created alongside the input Related-Work document):

```
prepared-academic-domain-knowledge/
├── 01-terminology.md
├── 02-problem-framing.md
├── 03-argumentation.md
├── 04-positioning.md
├── 05-methodology.md
├── 06-results-reporting.md
├── 07-narrative-synthesis.md
└── 08-claims-and-conclusions.md
```

Each module follows the internal structure defined in its corresponding template file within this skill directory (`01-terminology-template.md` through `08-claims-and-conclusions-template.md`).

## Reusability Marking System

Every extracted entry receives TWO tags:

### Reusability Level

| Tag | Meaning | Usage Guidance |
|-----|---------|----------------|
| `[field-standard]` | Universal domain convention; no single author "owns" it | Use verbatim. No citation needed. E.g., "after controlling for firm size and book-to-market" |
| `[template]` | Structural pattern used across multiple papers | Adopt the structure; fill with your own specifics. E.g., "We test whether [X] at [granularity] predicts [Y]" |
| `[paraphrase]` | Author-specific eloquent formulation | Learn the logic and force; must rewrite wording substantially. Acknowledge intellectual debt if directly inspired |
| `[cite-if-used]` | Definition/framework strongly bound to its originator | Must cite the paper if using similar construction. E.g., "Fin-Neg tone score" → cite Loughran & McDonald 2011 |

### Frequency Indicator

| Tag | Meaning |
|-----|---------|
| `[convention]` | 5+ papers in corpus use essentially the same construction → field consensus |
| `[recurring]` | 2–4 papers use similar constructions → common pattern |
| `[notable]` | Only 1 paper uses it, but particularly effective → learnable example |

## Entry Quality Gate

An entry is worth extracting only if it satisfies at least ONE of:

- **Prestige**: Comes from a top-tier venue (JF, RFS, ManSci, Econometrica, NeurIPS, ICML, ACL)
- **Elegance**: Expresses a common idea with exceptional clarity or precision
- **Frequency**: Multiple papers use the same or highly similar construction
- **Adaptability**: Easily parameterized into a reusable template (has clear "slots")
- **Domain-specificity**: Not generic academic English but field-specific (would mark outsider if misused)

### HARD RULE — Venue-Tier Verification (ACCEPTED-AT-TOP-VENUE ONLY, with explicit exemptions)

**Absolute rule**: We only extract, view, organise, and cite papers whose acceptance has been verified at a top-tier venue OR that qualify under one of the explicit exemptions in §0b-Exemptions below. All others are excluded.

**Approved top-tier venue lists** (extendable but must be justified in module preamble if extended):

- **Finance / Accounting**: *Journal of Finance* (JF), *Review of Financial Studies* (RFS), *Journal of Financial Economics* (JFE), *Journal of Accounting Research* (JAR), *Journal of Accounting and Economics* (JAE), *The Accounting Review* (TAR), *Journal of Economic Literature* (JEL), *American Economic Review* (AER), *Econometrica*, *Management Science* (ManSci).
- **CS / ML / NLP / AI**: NeurIPS, ICML, ICLR, ACL, EMNLP, NAACL, AAAI, IJCAI, KDD, CVPR, ICCV, ECCV, ICAIF (main track).
- **Interdisciplinary / Information Systems**: MIS Quarterly, Information Systems Research (ISR), Quantitative Finance.
- **Top research labs**: DeepMind, OpenAI, FAIR, Google Research, Microsoft Research, Anthropic, Allen AI (AI2), Stanford HAI, MIT CSAIL, CMU LTI, HKUST(GZ) AgenticFin Lab — with publicly-released, community-cited outputs.

**§0b-Exemptions — the four admissible non-tier-A pathways**:

A paper that has NOT been accepted at one of the venues above is nevertheless admissible IF it clearly satisfies at least one of the following exemptions, and every extracted entry from that paper carries the corresponding per-entry marker. All four exemptions require transparency labelling; no exemption grants silent inclusion.

1. **Recognised-Authorship + Community-Consensus Exemption**: Authors include at least one recognised top researcher (holding a position at a top-tier institution or research lab in the field's inclusion list above) AND the work is publicly cited as consensus reference (>50 Google Scholar citations, or repeatedly cited across ≥3 tier-A follow-up papers). Every entry carries `[working-paper — §0b(1) recognised-authorship exemption; <citation-count or downstream-tier-A citation trail>]`.

2. **Superseded / Withdrawn Version of an Otherwise-Verified Paper**: The current version is a withdrawal or supersession notice attached to a previously public working paper whose method contribution is still load-bearing for our design. The withdrawal note itself is a primary-source event (author self-correction). Every entry carries `[working-paper — §0b(2) withdrawn <version>; pending replication; retained for method-anchor role only]`.

3. **Method-Anchor / Direct-Competitor / Topical-Alignment Exemption** (NEW under research-definition v2.5): The paper plays a load-bearing role in the current study — direct-competitor benchmark whose evaluation set our ladder must outperform, method-anchor whose architecture our experiments extend or ablate, or Sub-Category primary reference in the Related-Work.md whose absence would leave a topical gap. This exemption exists because in fast-moving research areas (multimodal earnings-call analysis; audio-LLM paralinguistic auditing; Q&A-pair evasion detection) many of the load-bearing frontier works are released as arXiv / SSRN preprints or workshop-only outputs and have not yet cleared peer review at the venues in the tier-A list. Excluding them would produce a knowledge library that is topically incomplete relative to what the paper itself must cite. Every entry admitted under this exemption carries `[working-paper — §0b(3) topical-alignment exemption; role: <direct-competitor benchmark | method anchor | Sub-Category primary reference>; venue-status: <arXiv YYYY-MM | SSRN | workshop-only | forthcoming <journal>>]`. Examples in the current corpus: FinCall-Surprise 2025 (direct multimodal-earnings-call benchmark; arXiv Oct 2025); DoAudioLLMs 2025 (paralinguistic-capability audit anchor; arXiv Oct 2025); EvasionBench 2026 (Q&A evasion benchmark; arXiv Jan 2026); Language-of-Evasion 2026 (direct competitor; JBF forthcoming, non-tier-A); Chen-CEO-Voice 2024 (CEO-voice-pitch method anchor; SSRN); Kang 2019 (voice-feature ablation reference); Beyond-Silent-Letters 2024 (description-injection method anchor; arXiv); Lopez-Lira-Tang 2023 (LLM-as-forecaster method anchor; arXiv+SSRN, author is Florida faculty with 200+ citations — meets both §0b(1) and §0b(3)).

4. **Foundational Preprint Anchor (workshop or tech-report of a widely-adopted method)**: The paper is a foundational technical report or workshop paper (NeurIPS/ICML/ICLR workshops, arXiv-only) that introduces a method now adopted across the field (e.g., Hinton-Vinyals-Dean 2015 distillation NeurIPS-DL workshop; DistilBERT NeurIPS EEMLC workshop; Qwen-Audio 2023 Alibaba tech report). Every entry carries `[working-paper — §0b(4) foundational preprint anchor; adopted-in: <list of ≥2 tier-A follow-ups>]`.

**Enforcement gates**:

1. **Extraction eligibility**: Before extracting any entry, verify (via arXiv metadata / Google Scholar / venue proceedings) EITHER that the paper is accepted at a top-tier venue OR that it qualifies under one of §0b(1)–(4) with the required per-entry marker.
2. **Explicit venue annotation on Extraction Scope**: Every module's "Extraction Scope" must list each source paper with its venue tag in the form `PaperKey (Venue Year, tier-N-<field>)` for accepted papers and `PaperKey (Venue-status Year, §0b(N) exemption)` for exempted papers. Example (accepted): `FF93 (JFE 1993, tier-A-finance)`, `BT89 (JAR Supplement 1989, tier-A-accounting)`. Example (exempted): `FinCall25 (arXiv Oct 2025, §0b(3) direct-competitor exemption)`, `KimMuhn24 (arXiv v3 withdrawal notice 2025, §0b(2) + §0b(3))`. `tier-N` follows: tier-A = top-5 in field, tier-B = top-20, tier-C = specialised but respected.
3. **Withdrawn / superseded papers**: If a paper was accepted but the cited version is withdrawn (e.g., replaced by a v-next), mark with `[superseded-by: <new key>]` and re-verify. If the paper never cleared peer review AND has a withdrawal notice, use §0b(2).
4. **Per-entry marker required**: EVERY entry sourced from a non-tier-A paper must carry the applicable `[working-paper — §0b(N) ...]` marker at the point of citation in the Reusability / Frequency / Field columns or as an inline annotation. Silent inclusion of a non-tier-A source is prohibited.
5. **Unverified venue AND no applicable exemption = exclude**: If venue cannot be confirmed from arXiv metadata, DBLP, or the venue's own proceedings page, AND the paper does not qualify under §0b(1)–(4), the paper is excluded and its entries removed. Do NOT rely on secondary summaries for venue verification.
6. **Audit trail**: The verification report (`_verification-report.md`) must include a "Venue-Tier Audit" table listing every source paper with (a) verified venue OR applicable exemption ID, (b) tier or exemption status, (c) verification source URL, (d) status (VERIFIED / EXEMPT-§0b(N) / PENDING / EXCLUDED).

**Rationale**: The user requires that all organised academic knowledge be either already validated by the academic / industrial community OR admitted under an explicit exemption with transparent per-entry labelling. Extracting from unaccepted preprints without any labelling introduces the risk of citing constructions that never survived peer review; but silently excluding frontier arXiv work in a fast-moving field (multimodal earnings-call, audio-LLM, Q&A-pair evasion detection) would produce a topically incomplete knowledge library that cannot support the study's own Related-Work coverage. The four-exemption scheme resolves the tension: strict tier-A default, with explicit labelled exemptions for load-bearing frontier work. This rule remains orthogonal to the Original-Text-Grounding rule: a paper must pass BOTH gates (accepted at top venue OR §0b exemption AND original text accessible / marked `[no-original-text]`) to contribute entries.

## Cross-Field Tagging

When the source corpus spans multiple sub-fields (e.g., finance + CS/ML + interdisciplinary), every entry receives a source-field tag:

- `[field: finance]` — from finance journals (JF, RFS, JFE, JAR, JAE)
- `[field: CS/ML]` — from CS/ML venues (NeurIPS, ICML, ACL, AAAI, arXiv CS.*)
- `[field: interdisciplinary]` — from cross-domain venues (ManSci, ICAIF, ISR)

This allows the user to filter by target venue conventions.

## Source Attribution (Chain-Tracing Design)

Traceability follows a **two-hop chain**:

```
Output entry  →  Related-Work.md (§section · paper name)  →  Original paper full text
```

Because the Related-Work.md already stores full citations, venue info, and access links for every paper, the output files do NOT duplicate that metadata. Each entry carries only what is needed to locate it in the chain:

### Per-Entry Source Format

```
— §[Category/Section in Related-Work] · [PaperKey] | `"grep anchor (5–8 verbatim words from original)"`
```

Example:
```
— §Cat-2 · GKX20 | `"controlling for firm size and book-to-market"`
```

Components:
- `§Cat-2` — section/category heading in the Related-Work.md where this paper is discussed
- `GKX20` — paper short key as used in the Related-Work.md
- grep anchor — a 5–8 word verbatim snippet from the **original paper** that uniquely identifies the source sentence; enables Ctrl+F / grep verification in the full text

### Why This Works

- **No URL rot**: no links that can break over time
- **No redundancy**: full citation already lives in Related-Work.md
- **Machine-verifiable**: Phase 5 can batch-grep all anchors against original paper text to confirm existence
- **Minimal overhead**: adds only ~½ line per entry

### Rules

1. Grep anchor MUST come from the original paper text (Priority 1), never from the Related-Work.md paraphrase
2. If entry is synthesized from multiple papers, list all: `— §Cat-1 · LM11; §Cat-3 · Cao23 | `"anchor from primary"`
3. If full text was inaccessible and entry was sourced from reading notes, mark: `— §Cat-2 · XYZ24 [from-notes] | `"anchor from notes"`
4. Anti-pattern entries: source = the paper(s) exhibiting the bad practice, same format

## Internal Structure of Each Module File

Every module file follows this skeleton:

```markdown
# [Module Title]

## Extraction Scope
- Source papers: [list of papers that contributed to this module]
- Original-text sections read: [which paper sections were scanned]
- Papers skipped: [list with reason]

## Type N: [Sub-type Name]

### Word / Term Level
| Entry | Definition/Gloss | Source (§section · PaperKey \| grep anchor) | Reusability | Frequency | Field |
|-------|-----------------|----------------------------------------------|-------------|-----------|-------|

### Phrase / Collocation Level
| Pattern | Verbatim Example | Source (§section · PaperKey \| grep anchor) | Reusability | Frequency | Field | Usage Context |
|---------|-----------------|----------------------------------------------|-------------|-----------|-------|---------------|

### Sentence / Paragraph Level Templates
| Template (with [slots]) | Verbatim Example | Source (§section · PaperKey \| grep anchor) | Reusability | Frequency | Field | When to Use |
|------------------------|-----------------|----------------------------------------------|-------------|-----------|-------|-------------|

## Anti-patterns
| Bad Practice | Why It Fails | Source (§section · PaperKey) | Better Alternative | Field |
|-------------|-------------|-------------------------------|-------------------|-------|
```

---

## Complete Workflow

### Phase 1: Initialization and Scope Confirmation

**Step 1.1** — User provides the Related-Work.md file (or equivalent).

**Step 1.2** — Agent reads the document and extracts a structured paper inventory:
- Paper key, full title, authors, venue, tier, year
- Available links (arXiv, SSRN, DOI, publisher URL)
- Relevance level (Critical / High / Medium) if annotated

**Step 1.3** — Agent interacts with user to confirm:
- (a) Target writing stage: full paper from scratch / specific sections / revision polish?
- (b) Target venue and its style register: CS workshop (concise, direct) / top finance journal (cautious, elaborate) / management science (hybrid) / other?
- (c) Priority papers: any papers the user considers particularly well-written models?
- (d) Domain terminology ambiguities: any terms with field-specific meanings that need disambiguation?
- (e) Any modules to skip or prioritize? (Default: all 8 modules, all types)

**Step 1.4** — Agent confirms the extraction scope and presents the plan to user.

### Phase 2: Source Acquisition and Accessibility Audit

**Step 2.1** — For each paper in the inventory, attempt full-text access in priority order:
1. Published journal HTML (if open-access or institutionally accessible)
2. arXiv / SSRN HTML full text
3. arXiv / SSRN PDF (use PDF extraction tools)
4. Reading notes with verbatim quotes (fallback)

**Step 2.2** — Generate accessibility report:

```markdown
## Accessibility Report
| Paper Key | Title | Venue | Full-Text Source | Status |
|-----------|-------|-------|-----------------|--------|
| LM11 | When Is a Liability... | JF | Wiley HTML | [accessible] |
| MV12 | ... | TAR | arXiv PDF | [accessible] |
| XYZ24 | ... | — | — | [skipped: no full-text] |
```

**Step 2.3** — Present report to user for confirmation. User may provide alternative access paths for skipped papers.

### Phase 3: Module-by-Module Extraction

Execute one module at a time. For each module, scan ALL accessible papers (not one paper at a time) to enable cross-paper pattern recognition.

**Step 3.1** — Extract Module 01: Terminology
- Read: Abstract + Introduction + Variable-definition sections of all accessible papers
- Apply template from `01-terminology-template.md`
- Output: `01-terminology.md`

**Step 3.2** — Extract Module 02: Problem Framing
- Read: Introduction (gap statements, research questions, contribution paragraphs)
- Apply template from `02-problem-framing-template.md`
- Output: `02-problem-framing.md`

**Step 3.3** — Extract Module 03: Argumentation
- Read: Introduction (reasoning chains), Discussion sections, Hypothesis-development sections
- Apply template from `03-argumentation-template.md`
- Output: `03-argumentation.md`

**Step 3.4** — Extract Module 04: Positioning
- Read: Related Work / Literature Review sections, Introduction "our contribution" paragraphs
- Apply template from `04-positioning-template.md`
- Output: `04-positioning.md`

**Step 3.5** — Extract Module 05: Methodology
- Read: Data, Sample, Methodology, Empirical Strategy, Research Design sections
- Apply template from `05-methodology-template.md`
- Output: `05-methodology.md`

**Step 3.6** — Extract Module 06: Results Reporting
- Read: Results, Empirical Results, Discussion, Robustness, Limitations sections
- Apply template from `06-results-reporting-template.md`
- Output: `06-results-reporting.md`

**Step 3.7** — Extract Module 07: Narrative Synthesis
- Read: Related Work / Literature Review sections (for multi-source weaving), Introduction (for story arcs)
- Apply template from `07-narrative-synthesis-template.md`
- Output: `07-narrative-synthesis.md`

**Step 3.8** — Extract Module 08: Claims and Conclusions
- Read: Conclusion / Concluding Remarks (entire), Discussion final paragraphs, Abstract final sentences
- Apply template from `08-claims-and-conclusions-template.md`
- Output: `08-claims-and-conclusions.md`

### Phase 4: Integration, De-duplication, and Review

**Step 4.1** — Cross-module de-duplication:
- If the same entry appears in multiple modules → keep in the MOST relevant module, add a cross-reference note in the others
- Merge near-duplicate entries (same pattern, slight wording variation) → keep the best exemplar, note variants

**Step 4.2** — Frequency consolidation:
- Review all `[notable]` entries → upgrade to `[recurring]` if similar patterns found across the corpus
- Review all `[recurring]` entries → upgrade to `[convention]` if 5+ instances confirmed

**Step 4.3** — Present output to user for review:
- Summary statistics (entries per module, papers covered, skip rate)
- Highlight highest-value entries (field-standard templates that will be used most)
- Flag any gaps (modules with very few entries due to access limitations)

**Step 4.4** — User feedback loop:
- User may request: deeper extraction from specific papers, additional anti-patterns, merging/splitting of entries
- Agent iterates until user confirms final version

### Phase 5: Final Verification and Quality Assurance

A systematic check of the ENTIRE knowledge base after user confirmation. This phase ensures completeness, correctness, and internal consistency.

**Step 5.1** — Completeness Audit:
- Verify all 8 module files are produced with substantive content (not just headers)
- Count entries per module; flag any module with <10 entries as potentially under-extracted
- Verify every sub-type within each module has at least SOME entries (no empty types)
- Confirm ≥70% of Critical/High-relevance papers contributed entries

**Step 5.2** — Attribution Verification (Chain-Tracing Check):
- Spot-check 10–15 entries across modules: verify the grep anchor exists verbatim in the cited paper's original text
- Confirm every entry's §section · PaperKey matches the correct category/paper in Related-Work.md
- Verify no entry attributes language to a paper it did not come from
- Verify all `[cite-if-used]` entries correctly identify the originating paper
- Check that no entries are sourced solely from Related-Work.md paraphrase (grep anchor must come from original or notes)
- Batch-grep test: for each module, pick 5 grep anchors and verify they are findable in the original paper text

**Step 5.3** — Tagging Consistency Check:
- Verify every entry has all three tags: reusability + frequency + field
- Check for obvious mis-tags: e.g., a phrase used by 6 papers tagged as `[notable]` → should be `[convention]`
- Verify `[field-standard]` entries are genuinely field-universal (not just one author's habit)
- Verify `[cite-if-used]` entries are genuinely author-bound (not just common phrases first used by that author)

**Step 5.4** — Cross-Module Coherence:
- Verify Module 02 (Problem Framing) forward-looking claims and Module 08 (Claims & Conclusions) backward-looking claims use CONSISTENT terminology and framing
- Verify Module 03 (Argumentation) hedging levels align with Module 08 claim-strength calibrations
- Verify Module 04 (Positioning) differentiation language is consistent with Module 08 scoping language
- Check for contradictions: no module should recommend language that another module lists as anti-pattern

**Step 5.5** — Anti-pattern Coverage:
- Verify every module has a populated Anti-patterns section with ≥3 entries
- Verify anti-patterns are field-specific (not just generic "don't overclaim")
- Check that anti-patterns do not contradict the positive examples in the same module

**Step 5.6** — Usability Validation:
- Select 3 representative entries from each module
- For each: mentally simulate using it in a paper sentence → does it produce natural, correct academic prose?
- Flag any templates with unclear [slots] or ambiguous usage context
- Verify that venue-specific calibration notes are present at the top of each module

**Step 5.7** — Final Report:
Generate a summary verification report:

```markdown
## Verification Report

### Coverage
- Papers in corpus: [N]
- Papers with full-text access: [N] ([%])
- Papers that contributed entries: [N] ([%])

### Module Statistics
| Module | Entries | Types Covered | Anti-patterns | Status |
|--------|---------|---------------|---------------|--------|
| 01 Terminology | [N] | [X/5] | [N] | ✓/⚠ |
| 02 Problem Framing | [N] | [X/4] | [N] | ✓/⚠ |
| ... | ... | ... | ... | ... |

### Tagging Distribution
- [field-standard]: [N] entries ([%])
- [template]: [N] entries ([%])
- [paraphrase]: [N] entries ([%])
- [cite-if-used]: [N] entries ([%])

### Issues Found
- [List any issues discovered and how they were resolved]

### Verification Status: [PASS / PASS WITH NOTES / NEEDS REVISION]
```

## Three-Round Extraction Method (within each module)

Each module's Step 3.X internally follows three rounds:

**Round 1 — Raw Extraction**: Scan source sections of each accessible paper. Extract ALL candidate phrases/sentences that match the module's scope. Preserve full verbatim text with chain-tracing source (§section · PaperKey | grep anchor from original).

**Round 2 — Categorization & Generalization**: 
- Sort raw entries into the module's sub-types
- Identify which entries are specific instances vs. generalizable templates
- Abstract specific quotes into parameterized templates (with [slots]) where applicable
- Keep the original verbatim as the "Example" column

**Round 3 — Tagging & Quality Control**:
- Apply reusability tags ([field-standard] / [template] / [paraphrase] / [cite-if-used])
- Apply frequency tags ([convention] / [recurring] / [notable])
- Apply field tags ([field: finance] / [field: CS/ML] / [field: interdisciplinary])
- Discard entries that fail the Quality Gate (none of the 5 criteria met)
- Add usage-context notes

## Venue-Specific Calibration Notes

After extraction, the agent should add a brief calibration note at the top of each module file, adjusting the user to field-appropriate register:

- **Finance journals (JF/RFS/JFE)**: Heavy hedging expected; never claim "causality" without RCT/natural-experiment; "contribution" must be precisely scoped; tables described formulaically
- **CS/ML venues (NeurIPS/ICML/ACL)**: More direct claims acceptable; "we propose" / "we demonstrate" common; ablation language expected; less hedging on methodology innovation
- **Interdisciplinary (ManSci/ICAIF)**: Must bridge both registers; methodology rigor of finance + clarity of CS; explicitly translate jargon across communities

## Pitfalls

- Do NOT extract from the user's own Related-Work.md paraphrase as if it were authoritative domain language — it may contain the user's own non-standard formulations
- Do NOT fabricate "common patterns" from a single occurrence — mark frequency honestly
- Do NOT include generic academic English (e.g., "In this paper, we...") unless it has a domain-specific twist
- Do NOT extract results/numbers — only the LANGUAGE PATTERNS for reporting results
- Do NOT mix up what a paper REPORTS (data) with how it EXPRESSES the report (language)

## Verification

Success criteria for the completed knowledge base (see Phase 5 for detailed verification steps):
- [ ] All 8 module files produced with non-trivial content (≥10 entries each)
- [ ] ≥70% of Critical/High relevance papers in the corpus have full-text access and contributed entries
- [ ] Every entry has complete chain-tracing source (§section · PaperKey | grep anchor)
- [ ] Every entry has reusability + frequency + field tags
- [ ] Anti-patterns section populated in every module (≥3 entries each)
- [ ] No entries sourced solely from Related-Work.md paraphrase (must trace to original)
- [ ] Cross-module de-duplication completed
- [ ] Cross-module coherence verified (no contradictions between modules)
- [ ] Phase 5 Final Report generated with status PASS or PASS WITH NOTES
- [ ] User has reviewed and confirmed final version

# Module 04: Positioning, Differentiation, and Literature Integration

## Purpose

Extract how papers SITUATE THEMSELVES within the existing literature — how they claim novelty, distinguish from predecessors, acknowledge intellectual debts, and weave citations into flowing prose. This module enables writing Introduction and Related Work sections that read as authored by a domain insider.

## Extraction Scope

### Which sections of source papers to read:
- Introduction: "contribution" and "related work" paragraphs
- Dedicated Related Work / Literature Review sections
- Footnotes that compare to adjacent papers
- Discussion sections where results are compared to prior findings
- The first paragraph after a literature review that transitions to "this paper"

### What to look for:
- Explicit comparison statements ("Unlike X, we...", "Extending Y, our paper...")
- Acknowledgment of intellectual debt ("Building on Z's framework...")
- Dismissal or scoping-out of adjacent work ("While related, [Paper] addresses a different question")
- Citation integration styles (how references flow into sentences)
- Transition from literature review to "our approach"

---

## Type 1: Novelty Claims

How papers assert what is NEW about their work relative to the literature.

**Sentence-level template examples:**
- "To the best of our knowledge, no prior study jointly combines [A], [B], and [C] in [context/sample]"
- "We are the first to apply [method/approach] to [domain/problem], yielding [new type of evidence]"
- "Our paper departs from [mainstream approach] by [key difference], which allows us to [new capability]"
- "While [Author1] and [Author2] study [related question], our setting differs in [dimension] — a distinction that matters because [reason]"

**Extraction cues:** "first to," "novel," "new," "departs from," "unlike prior work," "unique to our study"

---

## Type 2: Differentiation from Predecessors

How papers DISTINGUISH themselves from the closest related work — the "we are similar to X but different because Y" move.

**Sentence-level template examples:**
- "Our work is most closely related to [Author (Year)], who [brief description]. We differ in [N] key dimensions: [list]"
- "Relative to [Author], our approach (i) [difference 1], (ii) [difference 2], and (iii) [difference 3] — collectively enabling [what this buys you]"
- "[Author (Year)] study [related phenomenon] using [their method] on [their sample]. Our paper differs in both the [signal/method/outcome] and the [granularity/sample/design]"
- "While [Paper] demonstrates [their finding], their design does not permit [what we do], because [specific reason]"

**Extraction cues:** "relative to," "we differ," "most closely related to," "our paper differs," "in contrast to," "whereas [Author]..."

---

## Type 3: Intellectual Inheritance — What We Build On

How papers acknowledge what they TAKE from prior work — the graceful "we stand on the shoulders of" move.

**Sentence-level template examples:**
- "We build on [Author (Year)]'s [specific contribution — framework/finding/methodology] and extend it to [new context/dimension]"
- "Our identification strategy follows [Author (Year)]'s [approach name], adapted to [our specific setting]"
- "The theoretical framework underlying our predictions draws on [Author1 (Year)]'s model of [mechanism]"
- "Our paper is complementary to [Author (Year)]: they establish [X] at [level A], and we test whether [X] extends to [level B]"
- "We inherit [Author]'s [specific design element] as a methodological anchor but augment it with [our addition]"

**Extraction cues:** "building on," "following," "extending," "complementary to," "drawing on," "inherited from," "adapted from"

---

## Type 4: Literature Integration — Citation in Flowing Prose

How papers weave references into sentences without disrupting readability — the mechanical craft of inline citation.

**Pattern categories:**

**(a) Narrative citation (author as subject):**
- "[Author (Year)] show that [finding], establishing [implication]"
- "[Author1 (Year1)] and [Author2 (Year2)] independently document [same pattern], suggesting [convergent evidence]"

**(b) Parenthetical citation (finding as subject):**
- "The [phenomenon] has been documented in [context] (Author1, Year1; Author2, Year2; Author3, Year3)"
- "Prior work establishes that [finding] (see Author, Year, for a comprehensive survey)"

**(c) Multi-source synthesis (weaving a story):**
- "A growing literature documents [theme]: [Author1 (Year1)] show [X], [Author2 (Year2)] extend this to [Y], and [Author3 (Year3)] establish [Z] — but none of these studies [the gap]"

**(d) Contrastive citation:**
- "In contrast to [Author (Year)], who find [their result] in [their context], we find [our result] in [our context], suggesting [interpretation]"

**(e) Methodological citation:**
- "Following the methodology of [Author (Year)], we [specific procedure]. Our implementation differs from theirs in [specific dimension]"

**Extraction cues:** All inline citations — pay attention to the VERB that follows the citation (shows/finds/documents/argues/demonstrates/suggests/reports) as different verbs carry different evidential weight.

---

## Anti-patterns

| Bad Practice | Why It Fails | Better Alternative | Field |
|-------------|-------------|-------------------|-------|
| "[Author] fails to account for X" | Unnecessarily adversarial toward a colleague | "[Author]'s design does not include [X], which our approach addresses by [Y]" | all |
| Listing papers without connecting them ("A studies X. B studies Y. C studies Z.") | Reads as a phone book, not a literature review | Weave into a narrative: "A establishes [X]; B extends this to [Y]; C shows [Z] — collectively, this literature..." | all |
| "To the best of our knowledge" followed by an easily falsifiable claim | Damages credibility if reviewer finds counterexample | Scope precisely: "Among studies that jointly [specific combination of features], ours is the first to..." | all |
| Citing 15 papers in one parenthetical without signaling what they share | Reader cannot tell why those papers are grouped | Precede with a synthesizing clause: "A consensus has emerged that [finding] (Author1; Author2; ...; AuthorN)" | all |
| Positioning against strawmen (weak papers) rather than strongest competitors | Sophisticated readers notice; weakens perceived contribution | Position against the STRONGEST related work; show differentiation even from the best | all |

---

## Output Quality Checks

- [ ] Novelty claims are precisely scoped (specify WHAT combination is new, not just "our approach is novel")
- [ ] Differentiation entries identify the specific DIMENSIONS of difference (not just "we are different")
- [ ] Inheritance entries name the specific element borrowed (not just "building on prior work")
- [ ] Citation integration patterns cover all major modes (narrative, parenthetical, contrastive, multi-source)
- [ ] Verb choice in citation patterns is annotated for evidential weight (shows > finds > suggests > argues)

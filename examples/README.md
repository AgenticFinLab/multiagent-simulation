# Examples

This branch keeps a small, deliberately diverse example set — one scenario for
each major axis of the framework — plus the shared RAG corpus.

| Scenario | Axis | Mechanisms |
|----------|------|------------|
| `AnchoringEffect` | behavioural finance; canonical reference example | Rule / LLM / RuleLLM / Rag |
| `FlashCrash2010` | market microstructure (`maker_taker_order`) | Rule / LLM / RuleLLM / Rag |
| `RumorSpread` | opinion and information diffusion | Rule / LLM / RuleLLM / Rag |

`AnchoringEffect/archetypes/` holds the concrete canonical archetypes used by
that example.  The other examples keep their self-contained `players.py`.

## Template

The canonical configuration template lives in
[`configs/TEMPLATES/full/`](../configs/TEMPLATES/full/):

- `simulation.yml`
- `players.yml`
- `persona.yml`
- `topology.yml`

## Other directories

- `document-sources/` — shared RAG source documents and vector index used by
  the Rag variants.

Scenario analysis scripts and analysis documents were removed together with
the `evaluation/` library during the repository consolidation.

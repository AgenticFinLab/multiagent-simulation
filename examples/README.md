# Examples

This branch keeps a small, deliberately diverse example set — one scenario for
each major axis of the framework — plus its tests and the shared RAG corpus.

| Scenario | Axis | Mechanisms |
|----------|------|------------|
| `AnchoringEffect` | behavioural finance; canonical reference example | Rule / LLM / RuleLLM / Rag |
| `FlashCrash2010` | market microstructure (`maker_taker_order`) | Rule / LLM / RuleLLM / Rag |
| `RumorSpread` | opinion and information diffusion | Rule / LLM / RuleLLM / Rag |

## Template

The canonical configuration template lives in
[`configs/TEMPLATES/full/`](../configs/TEMPLATES/full/):

- `simulation.yml`
- `players.yml`
- `persona.yml`
- `topology.yml`

Copy it and fill in the scenario-specific values; the three examples show
complete, working instantiations.

## Other directories

- `uTests/` — per-platform-part acceptance tests (Agent, Time, Communication,
  Storage, Execution, Observability, World, Config).
- `document-sources/` — shared RAG source documents and vector index used by
  the Rag variants.

# Multiagent Simulation Framework (MASim)

MASim is a flexible multi-agent simulation framework built on a
`Player → Persona → Proxy` architecture. Players perceive → decide → act,
Personas wrap them as Ray actors, and Proxies provide messaging, storage and
observability infrastructure.

## Current repository scope (`simu-improve`)

This branch has been consolidated to a small, testable core plus a few
representative examples:

- `masim/` — the framework core. Basic modules only: `player`, `persona`,
  `proxy`, `communication`, `simulator`, `agents` (the four canonical
  templates), `format`, `execution`, `world`, `knowledge`, `utils`, and the
  `platform` contract layer.
- `examples/` — three deliberately different example scenarios, the per-part
  acceptance tests (`examples/uTests/`), and the shared RAG source documents
  (`examples/document-sources/`).
- `agent_library/` — only the 11 archetypes used by the three examples
  (9 finance investors + 2 market coordinators) and their profiles.
- `configs/` — the full configuration template (`configs/TEMPLATES/full/`)
  and the configs for the three examples.
- `app/` — the optional Streamlit interface; `evaluation/` — the optional
  analysis/metric library.

The retained examples cover three axes: behavioural finance and all four
mechanisms (`AnchoringEffect`), market microstructure with a maker/taker order
schema (`FlashCrash2010`), and opinion / information diffusion
(`RumorSpread`).

## Running an example

```bash
python examples/AnchoringEffect/Rule/run_anchoringeffect.py \
    -c configs/AnchoringEffect/Rule/simulation.yml
```

## Verification gates

```bash
python -m compileall -q masim examples scripts tests
python scripts/check_module_imports.py
python scripts/check_example_reexports.py
python scripts/check_project_paths.py
PYTHONPATH=. python -m unittest discover -s tests -t tests -p "test_*.py"
PYTHONPATH=. python -m unittest discover -s examples/uTests -t . -p "test_*.py"
python scripts/audit_scenario_contract.py --scope archetypes --no-legacy-info
python scripts/audit_scenario_contract.py --scope scenarios --scenario AnchoringEffect --no-legacy-info
```

Design and architecture: [`docs/design/README.md`](docs/design/README.md),
[`docs/design/architecture.md`](docs/design/architecture.md),
[`docs/structure.md`](docs/structure.md), and
[`docs/framework-contract.md`](docs/framework-contract.md).

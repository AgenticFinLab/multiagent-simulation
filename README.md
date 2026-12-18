# Multiagent Simulation Framework (MASim)

MASim is a flexible multi-agent simulation framework built on a
`Player → Persona → Proxy` architecture. Players perceive → decide → act,
Personas wrap them as Ray actors, and Proxies provide messaging, storage and
observability infrastructure.

## Current repository scope (`simu-improve`)

After the consolidation this branch contains only the framework core, one
configuration template, and three representative examples:

- `masim/` — framework core: `player`, `persona`, `proxy`, `communication`,
  `simulator`, `agents` (four canonical templates), `format`, `execution`,
  `knowledge`, `utils`, and the `platform` contract layer.
- `examples/` — three deliberately different example scenarios and the shared
  RAG source documents (`examples/document-sources/`).  The concrete
  archetypes used by `AnchoringEffect` live next to that example in
  `examples/AnchoringEffect/archetypes/`.
- `configs/` — the full configuration template (`configs/TEMPLATES/full/`)
  and the configuration for the three examples.
- `docs/` — design and reference documentation.

There is no test suite, no analysis library, no Streamlit app and no shared
archetype library in this branch: those were removed in the cleanup.  The
three examples keep their `players.py`, prompts, run scripts and configs.

The retained examples cover three axes: behavioural finance and all four
mechanisms (`AnchoringEffect`), market microstructure with a maker/taker order
schema (`FlashCrash2010`), and opinion / information diffusion
(`RumorSpread`).

## Running an example

```bash
python examples/AnchoringEffect/Rule/run_anchoringeffect.py \
    -c configs/AnchoringEffect/Rule/simulation.yml
```

Use `-r N` to override the number of rounds and `--fresh` / `--resume` to make
the record-path policy explicit.

## Checking the tree

```bash
python -m compileall -q masim examples
PYTHONPATH=. python - <<'PY'
import importlib, pathlib
for path in pathlib.Path("examples").rglob("*.py"):
    if "__pycache__" not in path.parts:
        importlib.import_module(path.with_suffix("").as_posix().replace("/", "."))
import masim
print("imports OK")
PY
```

Design and architecture: [`docs/design/README.md`](docs/design/README.md),
[`docs/design/architecture.md`](docs/design/architecture.md),
[`docs/structure.md`](docs/structure.md), and
[`docs/framework-contract.md`](docs/framework-contract.md).

# Multiagent Simulation Framework (MASim)

MASim is a multi-agent simulation framework built on a compiled `Topology`:
static nodes and ports drive a Ray-backed runtime where `NodeActor` owns a
`Node` and actor-scoped `Proxy` services. A `Node` hosts the decision-core
`Player` and exposes its mailbox/readiness through `NodeState` and
`NodeContext`; `Player` implements the `perceive → decide → act` loop.

## Current repository scope (`simu-improve`)

This branch is stripped down to the **generic framework core** so it can be
upgraded from a clean base. There are no example scenarios, domain-specific
agent templates, or order/trading abstractions left; `configs/_template/` is
the schema-valid generic configuration template.

```
masim/
├── topology/       # compiled Topology, NodeSpec, EdgeSpec, controllers
├── node/           # Node runtime, NodeState, NodeContext
├── node_actor/     # NodeActor (Ray boundary), proxy ownership
├── player/         # BasePlayer / GeneralPlayer, Action, Observation, Info
├── proxy/          # SendReceiveProxy / StorageProxy / MonitoringProxy
├── communication/  # Message, SimPacket, CommunicationChannel
├── simulator/      # SimulationConfig, GeneralSimulator, round loops
└── utils/          # config (!include), legacy graph, history, Ray, store
```

Implementation modules are named by concept, such as `topology/compiler.py`
and `node/node.py`; generic `implementation.py` / `general.py` filenames are
not used.

The former `examples/`, domain-specific `configs/`, `agent_library/`,
`evaluation/`, `tests/`, `app/`, `scripts/`, `third-part/`, `masim/agents/`,
`masim/format/`, `masim/execution/`, `masim/knowledge/` and
`masim/player/portfolio.py` are removed. `docs/structure/` is the current
code-derived structure documentation; `docs/structure/design/` is kept as
historical design reference, and `docs/structure-masbs/` is the archived MASBS
structure discussion and config-template snapshot (not current code).

## Checking the tree

```bash
python -m compileall -q masim
python - <<'PY'
import importlib, pathlib
for path in pathlib.Path("masim").rglob("*.py"):
    if "__pycache__" not in path.parts:
        importlib.import_module(path.with_suffix("").as_posix().replace("/", "."))
print("imports OK")
PY
```

Structure docs start at [`docs/structure/README.md`](docs/structure/README.md).

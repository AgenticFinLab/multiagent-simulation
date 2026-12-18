# Multiagent Simulation Framework (MASim)

MASim is a multi-agent simulation framework built on a
`Player → Persona → Proxy` architecture: Players implement the
`perceive → decide → act` loop, Personas wrap them in Ray actors, and Proxies
provide the messaging, storage and monitoring infrastructure.

## Current repository scope (`simu-improve`)

This branch is stripped down to the **generic framework core** so it can be
upgraded from a clean base.  There are no example scenarios, configs,
domain-specific agent templates, or order/trading abstractions left.

```
masim/
├── player/         # BasePlayer / GeneralPlayer, Action, Observation, Info
├── persona/        # BasePersona / PlayerPersona (Ray actor boundary)
├── proxy/          # SendReceiveProxy / StorageProxy / MonitoringProxy
├── communication/  # Message, SimPacket, CommunicationChannel
├── simulator/      # SimulationConfig, GeneralSimulator, topology rounds
└── utils/          # config (!include), topology graph, history, Ray, store
```

The former `examples/`, `configs/`, `agent_library/`, `evaluation/`,
`tests/`, `app/`, `scripts/`, `third-part/`, `masim/agents/`,
`masim/format/`, `masim/execution/`, `masim/knowledge/` and
`masim/player/portfolio.py` are removed.  `docs/` is kept as design reference
and historical notes; some of it describes the pre-cleanup design.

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

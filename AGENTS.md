# AGENTS.md — working conventions for this repository

Concise, enforceable conventions for anyone (human or agent) changing MASim.
`docs/structure.md` is the architecture overview; `docs/framework-contract.md`
is the authoritative Player lifecycle contract.

## Scope

This branch keeps only the framework core (`masim/`), the configuration
template (`configs/TEMPLATES/full/`), and three examples (`AnchoringEffect`,
`FlashCrash2010`, `RumorSpread`).  The former `agent_library/`, `evaluation/`,
`tests/`, `app/`, `scripts/` and `third-part/` trees are intentionally gone.
Do not reintroduce them as part of an unrelated change.

## Commits

- **Commit every completed change set, without being asked.** When a unit of
  work is finished and verified, create the commit(s) in the same turn.
- Split by concern, not by file count. Typical types used in this repo:
  `fix:` (correctness), `feat:` (capability), `build:` (packaging/CI),
  `docs:` (documentation only), `chore:` (tooling/conventions).
- Subject line: `type: short imperative summary` (no trailing period).
- Never commit generated run output: `EXPERIMENT/` and `__pycache__/` are
  ignored on purpose.

## Verification before commit

There is no test suite or script gate in this branch. At minimum run:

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

For a runtime check, run one Rule example for one round from the repository
root: `python examples/AnchoringEffect/Rule/run_anchoringeffect.py -c configs/AnchoringEffect/Rule/simulation.yml -r 1 --fresh`.

`compileall` alone is **not** sufficient: a runtime annotation such as
`x: Optional[int]` in a module that never imported `Optional` compiles cleanly
and raises `NameError` on first import. That is why the import sweep matters.

## Code conventions

- **Layering:** `masim/` is the platform and must never import `examples/`.
  `examples/` may import `masim`. Concrete archetypes live with the example
  that uses them (e.g. `examples/AnchoringEffect/archetypes/`) — there is no
  shared archetype library in this branch.
- The execution contract (`masim/execution/base.py`) is **definitions only**
  (ABC + dataclass + annotations + docstrings, method bodies `...`).  Behaviour
  goes in `masim/execution/self_fill.py`.
- Financial players derive from `CanonicalRulePlayer` / `CanonicalLLMPlayer` /
  `CanonicalRagPlayer` / `CanonicalMarketCoordinator` and MUST NOT override
  `perceive()` / `decide()` / `act()`. Use `decide_order()`, `on_market_data()`,
  `on_fill()`, `init_market_data`/`advance_market` instead — see
  `docs/framework-contract.md`.
- Randomness goes through `self.rng` (`SeededRngMixin`), never the global
  `random` module, so `setting.seed` reproduces a run.
- Record keys written to `BlockBasedStoreManager` MUST be unique: a repeated
  key is treated as an *update* and silently drops the earlier record. Use the
  `msg_r{round:06d}_{seq:06d}` / `turn_r{round:06d}_{seq:06d}` shape.
- `masim/` core must import without `lmbase` (it is not on PyPI); the block
  store is resolved lazily by `masim/utils/store_backend.py`.
- Cash and position change **only** through
  `masim.player.portfolio.Portfolio.apply_fill()`. Never write
  `custom_state["cash"]` / `["position"]` directly.
- An order becomes a fill **only** through the agent's `FillModel`
  (`masim/execution/base.py`). The default
  `SelfFillModel` reproduces the historical agent-side fill; a scenario swaps
  the policy with `extras.fill_model` ("module:Class" or an instance), or an
  archetype overrides the `FILL_MODEL` class attribute.
- Dispatch batches every message bound for the same recipient into one
  `receive_batch` RPC. Keep `BasePersona.receive_batch` on any new persona; the
  default loops `receive_message`, so per-message handling stays identical.
- Market signals reach agents **per source**: `Info.sender_id` keys
  `custom_state["market_data_by_source"]`, read through
  `self.market_data_for(source_id)`. `custom_state["market_data"]` is kept as a
  last-wins alias for backwards compatibility — never rely on it in a
  multi-market scenario.
- Everything that participates in the simulation is an **agent**, including
  information sources: a news feed is an agent, and a financial entity receives
  it by having a topology edge to it. Do not add a separate "source" concept —
  extend the agent/topology layer instead.
- `monitoring/` and `checkpoints/` are namespaced per player id (like
  `records/`). Sharing one directory across actors silently drops records,
  because BlockBasedStoreManager treats a duplicate key as an update.

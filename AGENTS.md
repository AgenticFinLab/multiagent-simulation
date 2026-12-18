# AGENTS.md — working conventions for this repository

This branch is the **generic MASim framework core only**:
`masim/{player,persona,proxy,communication,simulator,utils}`.
Domain layers (agent templates, order/format/fill logic, RAG knowledge),
examples, configs, tests, scripts and the app were deliberately removed so
the framework can be upgraded from a clean base.  Do not reintroduce them in
an unrelated change.

## Commits

- **Commit every completed change set, without being asked.** When a unit of
  work is finished and verified, create the commit(s) in the same turn.
- Split by concern, not by file count. Typical types used in this repo:
  `fix:` (correctness), `feat:` (capability), `docs:` (documentation only),
  `chore:` (tooling/conventions).
- Subject line: `type: short imperative summary` (no trailing period).
- Never commit generated run output: `EXPERIMENT/` and `__pycache__/` are
  ignored on purpose.

## Verification before commit

There is no test suite or script gate in this branch. At minimum run:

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

`compileall` alone is **not** sufficient: a runtime annotation such as
`x: Optional[int]` in a module that never imported `Optional` compiles cleanly
and raises `NameError` on first import. That is why the import sweep matters.

## Code conventions

- **Layering:** `masim/` is the framework core. It must not import user
  application code.  Keep it domain-agnostic: no order/fill/cash/market
  concepts in the core.
- `masim/simulator/base.py` and `masim/persona/base.py` define abstract
  contracts; behaviour belongs in the `general.py` implementations.
- Randomness: avoid the global `random` module in framework code; use explicit
  seeds/RNGs when a feature needs randomness.
- Record keys written to the block store MUST be unique: a repeated key is an
  *update* and silently drops the earlier record.  Use the
  `msg_r{round:06d}_{seq:06d}` / `turn_r{round:06d}_{seq:06d}` shape.
- `masim/` core must import without `lmbase` (it is not on PyPI); the block
  store is resolved lazily by `masim/utils/store_backend.py`.
- Dispatch batches every message bound for the same recipient into one
  `receive_batch` RPC.  Keep `BasePersona.receive_batch` on a new persona;
  the default loops `receive_message`, so per-message handling stays the same.
- `monitoring/` and `checkpoints/` are namespaced per player id (like
  `records/`).  Sharing one directory across actors silently drops records,
  because BlockBasedStoreManager treats a duplicate key as an update.
- `docs/structure/` is the current structure documentation derived from the
  code. `docs/structure/design/` and older docs describe the pre-cleanup design and should
  be treated as historical.

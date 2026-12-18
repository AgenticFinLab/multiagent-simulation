# Agent Behavioral Specifications (`defines/`)

This directory is the **single source of truth** for the design-time `.md`
profiles of the archetypes shipped in this trimmed repository.  There are
**11** profiles, matching the 11 Python implementations 1:1:

```
defines/
├── finance/          # 9 investor/trader profiles
├── market/           # 2 market coordinator (price-formation) profiles
└── agent_images/     # icons for the 11 retained archetypes
```

## Relationship to Python implementations

Each `.md` profile maps 1:1 to a Python module in the matching domain folder of
`agent_library/` (`finance/`, `market/`):

| Profile | Implementation |
|---------|---------------|
| `defines/finance/anchored-trader.md` | `agent_library/finance/anchored_trader.py` |
| `defines/market/stock-standard-price-impact.md` | `agent_library/market/stock_standard_price_impact.py` |

**Naming rule:** kebab-case in `.md` ↔ snake_case in `.py`.  The class name
carries the domain, e.g. `RuleAnchoredTrader` / `LLMAnchoredTrader` in
`agent_library/finance/anchored_trader.py`.

## Conventions

- Filenames are kebab-case and match the `# H1` heading.
- Adding an archetype requires BOTH a `.md` profile here and its `.py` classes
  in the matching domain folder of `agent_library/`.
- Profiles were originally authored for the scenario pipeline; that workflow
  documentation was removed during the `simu-improve` consolidation.  The
  remaining profiles are retained as the reference contract for the 11
  archetypes used by the three example scenarios.

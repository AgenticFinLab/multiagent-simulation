# Run Simulation — How to Execute the Retained Examples

## 1. Purpose

Run one of the three retained example scenarios from `examples/` end-to-end.
Each scenario supports up to four **variants** that differ in how agents make
decisions.

## 2. Prerequisites

- Python environment with `masim` installed (see project README)
- `.env` file at project root with required API keys (needed for LLM/Rag/RuleLLM variants)
- Working directory: project root (`multiagent-simulation/`)

## 3. The Four Variants

| Variant     | Decision Engine                      | API Keys Required | Description                                                                                                 |
|-------------|--------------------------------------|-------------------|-------------------------------------------------------------------------------------------------------------|
| **Rule**    | Hardcoded rules                      | No                | Agents follow deterministic mathematical rules. Fastest, no external dependencies. Baseline for comparison. |
| **LLM**     | Large Language Model                 | Yes               | Agents use LLM (e.g. DeepSeek, Doubao) to make decisions via structured prompts. Stochastic outputs.        |
| **Rag**     | LLM + Retrieval-Augmented Generation | Yes               | Same as LLM but agents retrieve domain knowledge documents before deciding.                                 |
| **RuleLLM** | Hybrid Rule + LLM                    | Yes               | Some agents use rules, others use LLM. Tests interaction between deterministic and stochastic agents.       |

## 4. Running a Simulation

```bash
python examples/AnchoringEffect/Rule/run_anchoringeffect.py \
    -c configs/AnchoringEffect/Rule/simulation.yml
```

Useful CLI flags (all runner scripts share them):

- `-c/--config` — switch variant/config file
- `-r/--rounds N` — override `setting.total_rounds` for a short smoke run
- `--fresh` — delete the previous run's output directories and start at round 1
- `--resume` — continue from the last completed round (agent state is reset
  from config; mutually exclusive with `--fresh`)

If `setting.record_path` already contains completed rounds and neither `--fresh`
nor `--resume` is given, the run fails loudly instead of mixing datasets.

## 5. What Happens During Execution

1. Config is loaded from `configs/{Scenario}/{Variant}/simulation.yml`
2. Ray cluster initializes and launches player actors
3. Topology connections are established between agents
4. Rounds execute sequentially (level-ordered parallel execution within each round)
5. Records, communication logs, monitoring and metrics are written under `EXPERIMENT/`

## 6. Where Results Are Saved

All outputs go to `EXPERIMENT/{Scenario}/{Variant}/`:

```
EXPERIMENT/{Scenario}/{Variant}/
├── records/          # Per-player raw simulation records (batched JSON)
├── communication/    # Inter-agent message logs
└── monitoring/       # Monitoring data + run_metrics.json
```

See [`save-structure.md`](save-structure.md) for the detailed layout.

## 7. Configuration Reference

| Field                        | Purpose                                       |
|------------------------------|-----------------------------------------------|
| `setting.total_rounds`       | Number of simulation rounds                   |
| `setting.record_path`        | Where raw results are persisted               |
| `players`                    | Agent definitions (includes `players.yml`)    |
| `topology`                   | Communication graph (includes `topology.yml`) |
| `communication.storage_path` | Where message logs are saved                  |
| `ray.object_store_memory`    | Ray memory allocation                         |

The config template is `configs/TEMPLATES/full/`; the three example configs
under `configs/{Scenario}/{Variant}/` are complete instantiations.

## 8. What Was Removed

The scenario `analysis.py` scripts and the shared `evaluation/` library were
removed in the repository consolidation. `start_interface.command` / the
Streamlit app are removed as well. This branch focuses on the simulation core
and three runnable examples.

## 9. Troubleshooting

| Problem                        | Solution                                                     |
|--------------------------------|--------------------------------------------------------------|
| `ModuleNotFoundError: masim`   | Activate the correct Python environment                       |
| LLM variant hangs              | Check `.env` API keys are valid                               |
| Ray out of memory              | Increase `ray.object_store_memory` in config                 |
| Partial run (interrupted)      | Re-run with `--resume` or `--fresh`                           |

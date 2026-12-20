# 11 · Skeleton: four YAML files, one finished run

> Scope: the **smallest complete unit** of this framework. If you understand
> this page, you know where every number in a run comes from and where every
> artifact is written. Other pages zoom into one layer; this page keeps the
> whole chain in view.

---

## 1. The skeleton on disk

```
configs/<DATASET>/<module>/<variant>/
├── main.yml        7 blocks; the only file the CLI is pointed at
├── agents.yml      who thinks: client, model, generation, prompts
├── topology.yml    what happens: nodes, ports, edges, rounds
└── training.yml    required by the schema; inert for `masbs.run`
```

`<module>` is the method dimension (`single`, `debate`, ...). The launcher
takes the config file by path:

```bash
.venv/bin/python masbs.run -c configs/<DATASET>/<module>/<variant>/main.yml
```

`main.yml` is the unit of execution: it inlines the other three with
`!include`, so one path fully describes one run.

---

## 2. One sample, end to end

The pipeline is sample-major: it loads all samples first, then drives each
sample through every round.

| # | Stage | Code | Produces |
|---|---|---|---|
| 1 | dataset lookup | `masbs/pipeline/samples.py` `LmbaseSampleSource.load_samples` → `lmbase.dataset.registry.get` | normalized sample objects |
| 2 | runtime mapping | `LmbaseSampleSource.runtime_sample` | `runtime["sample"]` = question, groundtruth, images |
| 3 | entry node | `masbs/topology/nodes.py` `RuntimeSampleSourceNode` | `Payload(content=question, data_refs=...)` |
| 4 | edge dispatch | `masbs/topology/execution/executors.py` | envelopes delivered per `edges[*]` |
| 5 | input policy | `masbs/topology/port_policies.py` | merged/prepared node input |
| 6 | agent node | `masbs/topology/nodes.py` `MafAgentNode` | `MafMessage` → `ChatClient` → `Payload` |
| 7 | round boundary | `masbs/topology/execution/backend.py` + `RoundBoundary` | `RoundTransition` for the next round |
| 8 | exit node | `PayloadSinkNode` | `TopologyExecutionResult.final_outputs` |
| 9 | scoring | `masbs/evaluation` | `correct` per sample |
| 10 | storage | `masbs/pipeline/runner.py` + `summary.py` | run directory (below) |

Steps 3–8 repeat once per round; `round.num_rounds` in `topology.yml` decides
how many.

---

## 3. Config block → module → object

| YAML block | File | MASBS module → object |
|---|---|---|
| `data` | `main.yml` | `pipeline.samples` → `LmbaseSampleSource` (data itself comes from **lmbase**) |
| `environment` | `main.yml` | `pipeline.run_config` → `RunSettings` (seed, device_map, data_store) |
| `agents` | `agents.yml` | `config._compile_agents` → `MafAgentFactory` → `agent_framework.Agent` |
| `topology` | `topology.yml` | `config.compile_topology_config` → `Topology` → `MafWorkflowBackend` |
| `training` | `training.yml` | schema-only for inference; external trainer |
| `log` | `main.yml` | runner output directory, console, analysis |
| `evaluation` | `main.yml` | `evaluation` judge rules + runner scoring |

Cross-file contracts — names that must match in two places:

```text
agents.yml key            == topology.yml nodes[*].node_config.agent_ref
agents.yml key            == main.yml environment.device_map key (local clients only)
topology node/port id     == edges[*].source_port / target_port   ("<node>.<port>")
topology port id          == round.transition_controller.round_envelope_routes[].from/to
evaluation.answer_type    == the answer format the prompts were written for
log.save_folder           == the directory the launcher's -s prefix is applied to
```

---

## 4. Who writes which artifact

```
<save_folder>/                     written by
├── config.json                    runner, phase 3 (after -s rewrite)
├── environment.json               runner, phase 3 (versions + lmbase commit)
├── invocation.json                launcher (argv, batch id, resume, swanlab id)
├── samples/<sample_id>/           runner, per sample
│   ├── rounds/001/round.json          recorder
│   └── run.json                       summary writer
├── samples_index.jsonl            runner, one line per sample (resume source)
├── summary.json                   runner, phase 5
├── analysis/                      evaluation.run_analysis
├── visualization/                 evaluation.run_analysis
└── swanlab.json                   tracking backend, when tracking is enabled
```

A batch adds one more level, outside the run:

```
<storage-root>/<project>/.masbs/batches/<batch_id>/
├── batch.json        launcher: per-experiment status, accuracy, timing
└── swanlab/<slug>/   tracking backend cache
```

---

## 5. Minimal `main.yml`

```yaml
data:          { data_name: GSM8K, data_path: EXPERIMENT/data/GSM8K, split: test, subset: "" }
environment:   { dotenv_path: .env, seed: 0, raise_on_error: false, device_map: null }
agents:        !include "agents.yml"
topology:      !include "topology.yml"
training:      !include "training.yml"
log:           { existing_run: archive, save_folder: EXPERIMENT/gsm8k/single/deepseek-chat }
evaluation:    { enabled: true, answer_type: math, eval_step_interval: 1,
                 datasets: [{ name: GSM8K_test, path: EXPERIMENT/data/GSM8K, split: test }],
                 metrics: ["accuracy"] }
```

Seven keys, no more. The annotated version — every field, every consumer,
every cross-file contract — is [`configs/_template/main.yml`](configs/_template/main.yml).

---

## 6. What you change vs. what you leave alone

| You normally change | You normally leave alone |
|---|---|
| `data.data_name` / `data_path` / `split` | `training` block contents (inference ignores them) |
| `agents.yml` client + prompts | seven-block structure |
| `topology.yml` nodes / edges / rounds | `log.checkpoint_step_interval` (must stay 0) |
| `log.save_folder` | `evaluation.metrics` (only `["accuracy"]` is accepted) |
| `environment.device_map` (local clients only) | `evaluation.datasets` shape (one descriptor, must match `data`) |

---

## 7. Where to go next

| Question | Page |
|---|---|
| Why these seven blocks and who owns each field | [1-config.md](1-config.md) |
| What a topology is, and how ports/edges are validated | [2-topology.md](2-topology.md) |
| How rounds and round envelopes work | [3-rounds.md](3-rounds.md) |
| How the runner drives samples and writes storage | [4-runtime.md](4-runtime.md) |
| How results become analysis and HTML | [5-analysis-interface.md](5-analysis-interface.md) |
| Full annotated schema | [`configs/_template/`](configs/_template/) |
| How to run one or many skeletons | [`docs/launcher-guide.md`](../launcher-guide.md) |

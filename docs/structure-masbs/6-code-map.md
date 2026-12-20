# 6 · Code Map

> 本页是**当前实现**的代码映射。单一 `Payload` / `DataRef` / `MafMessage`
> 模型见 [8-data-model-design.md](8-data-model-design.md)。

## Structure Conventions

有公共抽象契约的包提供 `base.py`；`base.py` 只定义契约、不 import 具体实现：

| 包 | contract | concrete implementation |
|---|---|---|
| `masbs/agents` | `base.py` (`AgentFactory`) | `maf_agent.py`、`loader.py` |
| `masbs/observability` | `base.py` (`EntropyRecord` / `EntropySummary`) | `token_entropy.py` |
| `masbs/pipeline` | `base.py` (ABC + path/settings contracts) | `runner.py`、`samples.py`、`rounds.py`、`summary.py`、`run_config.py` |
| `masbs/clients` | `base.py` (`ChatClientFactory` / `ClientModality`) | `factory.py` + concrete ChatClient implementations + `message_adapter.py` + `openai_vision.py` provider adapters |
| `masbs/topology` | `base.py` (Node / Edge / Topology / Envelope / Round contracts) | `nodes.py`、`edges.py`、`port_policies.py`、`controllers.py`、`payloads.py` |
| `masbs/topology/execution` | `base.py` (`ExecutionBackend`) | `backend.py`、`executors.py`、`control_plane.py`、`context.py`、`messages.py`、`recorder.py`、`result.py`、`errors.py` |
| `masbs/visualization` | `base.py` (dataclasses/styles/geometry/contracts) | `graph.py`、`layout.py`、`nodes.py`、`edges.py`、`rendering.py`、`token_entropy.py` |
| `masbs/evaluation/present` | `base.py` (chart styles/helpers) | `charts.py`、`efficiency.py`、`comparison.py`、`cost.py`、`report.py` |

例外：`utils/`、`interface/` 是叶子或纯工具包；`utils/config_access.py` 提供无依赖的 `masbs_config` 访问器，`utils/multimodal_ids.py` 提供多模态 id/placeholder 规则；`visualization/` 现在有
`base.py`（模型/视觉契约）、`graph.py` / `layout.py` / `nodes.py` /
`edges.py` / `rendering.py`（图绘制）和 `token_entropy.py`（熵热图），因为图/熵绘制是独立且完整的职责。
实验分析相关的图表在 `evaluation/present/`，不在 `visualization/`。

## Config / Compile

| 文件 | 作用 |
|---|---|
| [configs/_template/main.yml](configs/_template/main.yml) | 7-block 主模板 |
| [configs/_template/topology.yml](configs/_template/topology.yml) | topology + stop_mode + round 模板 |
| [configs/_template/agents.yml](configs/_template/agents.yml) | agent 模板 |
| [configs/_template/training.yml](configs/_template/training.yml) | training 模板 |
| [configs/GSM8K/single/qwen2.5-7b/main.yml](../../configs/GSM8K/single/qwen2.5-7b/main.yml) | Single 实验配置 |
| [configs/GSM8K/single/qwen2.5-7b/topology.yml](../../configs/GSM8K/single/qwen2.5-7b/topology.yml) | Single topology |
| [masbs/config.py](../../masbs/config.py) | YAML loader + topology/agents 编译器；不读取运行 block |

## Agent Layer

| 文件 | 作用 |
|---|---|
| [masbs/agents/base.py](../../masbs/agents/base.py) | `AgentFactory` 契约：`from_config(config) -> Agent` |
| [masbs/agents/maf_agent.py](../../masbs/agents/maf_agent.py) | `MafAgentFactory`：agent config -> MAF `Agent` |
| [masbs/agents/loader.py](../../masbs/agents/loader.py) | `load_agent_factory`：显式 class path 加载与契约校验 |
| [masbs/clients/base.py](../../masbs/clients/base.py) | `ChatClientFactory` / `ClientModality` 契约 |
| [masbs/clients/factory.py](../../masbs/clients/factory.py) | `client.model_provider` + `client.model_name` -> MAF ChatClient |
| [masbs/topology/nodes.py](../../masbs/topology/nodes.py) | `MafAgentNode`：PayloadBatch -> MafMessage -> Agent.run |

## Topology Contracts

| 文件 | 作用 |
|---|---|
| [masbs/topology/payloads.py](../../masbs/topology/payloads.py) | `Payload` / `PayloadBatch` / `DataRef` / `NodeDataWriter` / loader + `DataStore`：JSON-safe 数据 + client 输出/写盘契约 |
| [masbs/topology/base.py](../../masbs/topology/base.py) | Envelope / Node / Port / Edge / Topology / Round 契约 |
| [masbs/topology/nodes.py](../../masbs/topology/nodes.py) | 具体 node 实现；`MafAgentNode` 负责 PayloadBatch → MafMessage + response → Payload |
| [masbs/topology/port_policies.py](../../masbs/topology/port_policies.py) | input policies（`merge_current_round_envelopes` / `merge_cross_round_envelopes` + generic `CrossRoundPayloadNodePortPolicy` + `prepare_node_input`）和 output policies |
| [masbs/topology/edges.py](../../masbs/topology/edges.py) | envelope transforms |
| [masbs/topology/controllers.py](../../masbs/topology/controllers.py) | topology controllers + round-transition controller |
| [examples/vote.py](../../examples/vote.py) | 共享 terminal majority-vote node（Debate / Dynamic） |
| [examples/single/nodes.py](../../examples/single/nodes.py) | `SingleSolverNode.build_client_messages`：native-MAF 消息适配 + hint 批处理 |
| [examples/single/output_port_policies.py](../../examples/single/output_port_policies.py) | Single output policy：提取 `extracted_answer` metadata |
| [examples/single/round_transition_controllers.py](../../examples/single/round_transition_controllers.py) | Single 专用 answer binding controller |
| [examples/debate/node_port_policies.py](../../examples/debate/node_port_policies.py) | Debate input policy：只合并 question/peer 数据 |
| [examples/debate/nodes.py](../../examples/debate/nodes.py) | `DebateNode`：选择 round prompt，构造 native-MAF 消息 |

## Runtime

| 文件 | 作用 |
|---|---|
| [masbs/run.py](../../masbs/run.py) | 最小 CLI 入口，转交 pipeline runner |
| [masbs/pipeline/__init__.py](../../masbs/pipeline/__init__.py) | 公共导出；具体实现按需 lazy import，避免只导入契约时加载 dataset/model 栈 |
| [masbs/pipeline/runner.py](../../masbs/pipeline/runner.py) | `DefaultPipelineRunner`：组件注入 + sample/round loop + analysis 调用 |
| [masbs/pipeline/base.py](../../masbs/pipeline/base.py) | `PipelinePaths` / `SamplePaths` + 配置/采样/round/汇总/运行器 ABC |
| [masbs/pipeline/run_config.py](../../masbs/pipeline/run_config.py) | `YamlRunConfigParser`：7-block、device、seed、data store |
| [masbs/pipeline/samples.py](../../masbs/pipeline/samples.py) | `LmbaseSampleSource`：dataset、样本值、图片路径、runtime/metadata |
| [masbs/pipeline/rounds.py](../../masbs/pipeline/rounds.py) | `DefaultRoundBoundary`：transition 构造/序列化/校验 |
| [masbs/pipeline/summary.py](../../masbs/pipeline/summary.py) | `JsonSampleSummaryWriter`：sample-level run.json 汇总 |
| [masbs/topology/execution/base.py](../../masbs/topology/execution/base.py) | `ExecutionBackend` 一轮执行契约 |
| [masbs/topology/execution/backend.py](../../masbs/topology/execution/backend.py) | 把 topology 编译为 MAF Workflow 并执行一轮 |
| [masbs/topology/execution/executors.py](../../masbs/topology/execution/executors.py) | MAF Executor 适配、edge transform + delivery |
| [masbs/topology/execution/control_plane.py](../../masbs/topology/execution/control_plane.py) | stop / active edge control |
| [masbs/topology/execution/recorder.py](../../masbs/topology/execution/recorder.py) | round/node/model/timing records |
| [masbs/topology/execution/result.py](../../masbs/topology/execution/result.py) | `TopologyRunMetadata` / `TopologyExecutionResult` |
| [masbs/topology/execution/errors.py](../../masbs/topology/execution/errors.py) | `MafExecutionError` hierarchy |
| [masbs/topology/execution/context.py](../../masbs/topology/execution/context.py) | node runtime context |
| [masbs/observability/base.py](../../masbs/observability/base.py) | `EntropyRecord` / `EntropySummary` / schema 契约 |
| [masbs/observability/token_entropy.py](../../masbs/observability/token_entropy.py) | entropy extraction / validation / aggregation |

## Visualization

| 文件 | 作用 |
|---|---|
| [masbs/visualization/base.py](../../masbs/visualization/base.py) | shared dataclasses + node/edge/port/previous-round input colours & geometry contracts + optional `BOARD_*` card-board standard + errors + `*Base` 类契约 + lazy matplotlib |
| [masbs/visualization/graph.py](../../masbs/visualization/graph.py) | `TopologyGraph` + execution-record loaders |
| [masbs/visualization/layout.py](../../masbs/visualization/layout.py) | `TopologyLayout`：node centers / canvas |
| [masbs/visualization/nodes.py](../../masbs/visualization/nodes.py) | `NodeVisualizer`：node shapes + port squares + round carry labels |
| [masbs/visualization/edges.py](../../masbs/visualization/edges.py) | `TopologyRelationships` + `EdgeVisualizer`：curves / transformer badges |
| [masbs/visualization/rendering.py](../../masbs/visualization/rendering.py) | `TopologyVisualizer`：geometry SVG/PNG + interactive HTML + round index |
| [masbs/visualization/board.py](../../masbs/visualization/board.py) | optional `TopologyBoardLayout` card-board layout |
| [masbs/visualization/board_rendering.py](../../masbs/visualization/board_rendering.py) | optional card-board HTML / SVG / PNG renderers |
| [masbs/visualization/token_entropy.py](../../masbs/visualization/token_entropy.py) | token entropy heatmap + colored-token HTML |

### Topology graph standard

![Centralized topology graph](topology-graph-standard.png)

![Previous-round inputs](topology-graph-round.png)

`TopologyVisualizer` 的 HTML / SVG / PNG 默认使用同一份几何拓扑：

```text
TopologyGraph
  -> TopologyLayout（node centers / canvas）
  -> NodeVisualizer（形状 + port squares）
  -> TopologyRelationships + EdgeVisualizer（曲线 + transformer badges）
  -> 同一 SVG geometry
       -> interactive HTML（hover tooltip + click detail dialog）
       -> static SVG
       -> static PNG
```

节点 short label 优先从 `agent_ref` 派生：`Agent_Worker_1` -> `W1`、
`Agent_Orchestrator` -> `O`；source/sink 等非 agent 节点从 name 派生
（`Q`=Question source、`A`=Answer sink）。full id/name/agent_ref/agent_name
在 hover、node detail 和 inventory 中。
节点/端口/边都是几何图形，不是内容卡片：

```text
input       circle
reasoning   blue rounded box
control     dashed box
output      orange hexagon
ports       small squares on node boundary
edge        quadratic curve; active solid / skipped dashed
transformer small badge on edge
```

标准样式来自 `masbs/visualization/base.py`：

```text
NODE_STYLES        node shape / fill / stroke / text colours
EDGE_STYLES        active / skipped line style
PORT_STYLES        port square colour and direction label
ROUND_INPUT_STYLES  previous-round carry label + leader
NODE_GEOMETRY / PORT_GEOMETRY / EDGE_GEOMETRY / ROUND_INPUT_GEOMETRY
```

信息展示：

```text
hover
    node tooltip       node id / role / class / input/output values
    port tooltip       full port id / direction / purpose / policy / previous-round input
    edge tooltip       edge id / endpoints / transformers / payload
    round label        previous-round source port / envelope

click
    node detail        ports + policies + incoming/outgoing + execution
    port detail        full metadata + node execution
    edge detail        endpoints + transformers + edge execution
    round link detail  source round / source / envelope / target
```

Round 页面：

```text
round tabs           跳转其他 round 页面
previous-round label  目标 node top frame 上方 R{n} · source.port
Previous-round panel  逐行列出 full source → target
static PNG/SVG        同样包含 label + dashed leader
```

可选 card-board：

```text
board.py / board_rendering.py
```

它仍然保留，但**不是**默认拓扑视图；默认视图是上面的几何图。

## Module Header Contract

每个包/示例的 `__init__.py` 文件头都应写清：

```text
Responsibility           该模块负责什么
Package structure        目录内每个文件的职责
Task boundary            哪些事情属于本模块，哪些不属于
Consumers / flow         上游输入、下游消费者或运行顺序
```

新增 example 时，`examples/<method>/__init__.py` 至少写明：

```text
Topology                  graph/round 形态
Files                     每个方法文件负责什么
Boundary                  prompt/node/port/controller 的分工
```

`docs/structure/7-examples.md` 的 7.11 节提供完整的新增 example 检查清单。

## Example Method Code

All examples run through the launcher ``masbs.run`` (``.venv/bin/python masbs.run``).

```text
examples/
    vote.py                           shared terminal vote node (Debate + Dynamic)
examples/<method>/
    __init__.py                       method structure / responsibilities / run docs
    base.py                           optional shared constants/helpers
    nodes.py                          optional Node/business/prompt logic
    node_port_policies.py             optional input payload merge/prepare
    output_port_policies.py           optional output payload transform
    topology_controllers.py           optional intra-round edge/stop policy
    round_transition_controllers.py   optional cross-round policy
```

Prompt/message construction is adapted by `MafAgentNode.build_client_messages`
(native MAF Agent accepts only `MafMessage[]`), not input port policies or edge
transforms. `RoundTransitionController` keeps the current framework contract:
it returns `RoundTransition(envelopes=...)`; the runner/boundary validates and
injects it, and the executor sends. See docs/structure/3-rounds.md §3.6.2.

## Analysis Presentation (`evaluation/present`)

| 文件 | 作用 |
|---|---|
| [masbs/evaluation/present/base.py](../../masbs/evaluation/present/base.py) | chart palette + matplotlib helpers |
| [masbs/evaluation/present/charts.py](../../masbs/evaluation/present/charts.py) | bar/histogram/scatter renderers |
| [masbs/evaluation/present/efficiency.py](../../masbs/evaluation/present/efficiency.py) | token/latency/accuracy charts |
| [masbs/evaluation/present/comparison.py](../../masbs/evaluation/present/comparison.py) | method-comparison charts |
| [masbs/evaluation/present/cost.py](../../masbs/evaluation/present/cost.py) | cost/communication charts |
| [masbs/evaluation/present/report.py](../../masbs/evaluation/present/report.py) | analysis HTML report |

`visualization/base.py` 统一存放共享 dataclass（`PortVisual` / `NodeVisual` / `EdgeVisual` / `EdgeGeometry` / `PortAnchor`）以及 topology/token 的节点角色 -> 形状/颜色、edge active/inactive 线型、token entropy 色阶。`TopologyGraph` / `TopologyLayout` 分别在 `visualization/graph.py` / `layout.py`。`evaluation/present/base.py` 统一规定实验指标图的 chart palette / DPI。

## Analysis / Interface

| 文件 | 作用 |
|---|---|
| [masbs/evaluation/run_analysis.py](../../masbs/evaluation/run_analysis.py) | root/per-sample analysis；渲染委托给 present + visualization |
| [masbs/interface/server.py](../../masbs/interface/server.py) | read-only API + static serving |
| [masbs/interface/static/assets/app.js](../../masbs/interface/static/assets/app.js) | SPA routes/pages |
| [masbs/interface/static/assets/style.css](../../masbs/interface/static/assets/style.css) | interface styles |

## Entry Points

```bash
# run
.venv/bin/python -m masbs.run -c configs/GSM8K/single/qwen2.5-7b/main.yml --limit 1

# analysis only
.venv/bin/python masbs/evaluation/run_analysis.py -c configs/GSM8K/single/qwen2.5-7b/main.yml

# interface
.venv/bin/python -m masbs.interface --root EXPERIMENT --host 127.0.0.1 --port 8765
```

---

## 6.1 模块关系

```mermaid
flowchart TD
    CFG[configs/**/*.yml] --> C[masbs/config.py]
    C --> R[masbs/pipeline/runner.py]
    R --> B[masbs/topology/execution/backend.py]
    B --> EX[masbs/topology/execution/executors.py]
    EX --> N[masbs/topology/nodes.py]
    EX --> DISP[MafEdgeDispatcher in executors.py]
    B --> REC[masbs/topology/execution/recorder.py]
    R --> RC[masbs/topology/controllers.py]
    R --> AN[masbs/evaluation/run_analysis.py]
    AN --> UI[masbs/interface/server.py]
```

职责边界：

```text
config.py       只编译，不执行
pipeline/runner.py     调度 sample/round
backend.py      执行一轮 MAF workflow
executors.py    节点级执行与 round envelope merge
controllers.py  round transition 策略
recorder.py     写 round/node 记录
run_analysis.py 从已有文件生成分析
interface       只读展示
```

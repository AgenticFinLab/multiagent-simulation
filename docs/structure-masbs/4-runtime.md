# 4 · Runtime

> 本节描述**当前实现**。数据模型（`Payload` / `PayloadBatch` /
> `MafMessage` 与完整信息流）见 [8-data-model-design.md](8-data-model-design.md)。

## 4.1 入口

```bash
.venv/bin/python -m masbs.run \
  -c configs/GSM8K/single/qwen2.5-7b/main.yml \
  --limit 1
```

代码：

- [examples/single/__init__.py](../../examples/single/__init__.py)
- [masbs/pipeline/](../../masbs/pipeline/runner.py)

`--limit` 只限制样本数，不改变 round 数。

---

## 4.2 执行顺序

```text
load config
  → YamlRunConfigParser.parse
  → compile_topology_config
  → load samples
  → for each sample:
       DefaultPipelineRunner._execute()
         for round_idx in 1..num_rounds:
           RoundTransitionContext
           transition_controller.initial_round_transition / next_round_transition
           MafWorkflowBackend(round_idx, cross_round_envelopes)
           backend.run
           write round records
           round envelope next round
       write samples_index row
  → write summary.json
  → analyze_run
```

Round boundary ownership:

```text
RoundTransitionController   returns RoundTransition(envelopes=..., stop=...)
                             constructs cross-round payload descriptions
                             never sends directly
DefaultRoundBoundary        validates / serializes / injects
executor / dispatcher       actually delivers Envelopes
```

prompt/message construction is not part of the round boundary; it stays in
`MafAgentNode.build_client_messages` (`MafAgentNode` implementation; see
`docs/structure/3-rounds.md` §3.6.3).

---

## 4.3 配置校验

`YamlRunConfigParser.parse()`：

- 检查 7 个 block；
- 检查 data/environment/log/evaluation 运行字段；
- 只要求 `topology` block 存在；
- 返回 `RunSettings` dataclass。

真正的 topology/round 结构校验在：

- `compile_topology_config()`
- `Topology.__post_init__()`

---

## 4.4 MAF backend

每轮：

```text
MafWorkflowBackend(
  topology,
  stop_mode=topology.stop_mode,
  log_dir=sample_dir,
  round_idx=round_idx,
  cross_round_envelopes=cross_round_envelopes,
)
```

builder：

- [masbs/topology/execution/backend.py](../../masbs/topology/execution/backend.py)

一轮内部：

```text
MafEntryExecutor
  → MafSourceExecutor / MafNodeExecutor
  → policies / transforms / dispatcher
  → recorder
```

---

## 4.5 RoundEnvelope 注入

`cross_round_envelopes` 是：

```python
tuple[RoundEnvelope, ...]
```

每一条 RoundEnvelope：

```text
source  = 上一轮 output port
target  = 下一轮已有 input port
payload = Payload（refs + 内联 content）
```

在 executor 的 `_build_inputs()` 中：

```text
当前 round edge Envelope[]
上一 round RoundEnvelope[]
        │
        ▼
target input port 的 NodeInputPortPolicy:
    no cross-round -> merge_current_round_envelopes(...)
    with cross-round -> merge_cross_round_envelopes(...)
        │
        ▼
PayloadBatch（index-only）
        │
        ▼
port.prepare_node_input(...)
    # 默认遍历 batch.payloads，校验 refs、回填 size/time
    # 不读取 bytes/tensor
        │
        ▼
PayloadBatch（index-only）
        │
        ▼
recorder.record_node_inputs(PayloadBatch)
```

同一 input port 同时收到 edge Envelope 和 RoundEnvelope 是允许的；
由该 port 的 policy 显式合并。普通 policy 如果未实现 round-aware 入口，
收到 RoundEnvelope 会明确报错。

代码：

- [masbs/topology/execution/executors.py](../../masbs/topology/execution/executors.py)
- [masbs/topology/base.py](../../masbs/topology/base.py) `NodeInputPortPolicy.merge_current_round_envelopes` / `merge_cross_round_envelopes`

### 4.5.1 Port 在 MAF 中的位置

MAF 只调度 Node 对应的 Executor，不调度 Port。

```text
MASBS Node  → MAF Executor
MASBS Port  → 不是 MAF 对象
```

port-to-port edge 在执行层被压缩为 Executor-to-Executor edge 内的：

```text
MafWorkflowBatch
  └── deliveries
        ├── target_port = input_1
        └── target_port = input_2
```

因此 input port policy 是在目标 Node Executor 内、Node.run 之前执行的：

```text
Executor
  → 按 target_port 分组 batch deliveries
  → input port policy.merge_current_round_envelopes()
    或 merge_cross_round_envelopes()（存在 RoundEnvelope 时）
  → PayloadBatch
  → prepare_node_input(PayloadBatch)
  → Node.run({port_id: PayloadBatch})
```

这也意味着：DataRef 校验/输入准备属于 input port policy 的运行时行为，
不是新的 MAF 对象或新的执行单元。

当前多模态索引实现：

```text
Payload.data_refs[].uri          数据位置（本地路径/file URI/https/data URI）
Payload.data_refs[].kind         image / audio / latent / ...
Payload.data_refs[].media_type   image/png / ...
Payload.data_refs[].size_bytes   由 prepare 回填
Payload.data_refs[].stored_at    由 prepare/store 回填
Payload.data_refs[].sha256       由 store 写入时计算
```

默认 `LocalDataLoader` 只在消费者明确 load 时读取 bytes；用户可用
自定义 store/loader 返回 PIL / tensor / 对象。
recorder 记录 index-only PayloadBatch / Payload。
`MafAgentNode.build_client_messages` 把 `Mapping[str, PayloadBatch]`
转成 `MafMessage[]`；每条消息把一个 Payload 放进
`additional_properties["masbs_payload"]`，把 data store 放进
`["masbs_data_loader"]`，供 client 按需读取；把 `NodeDataWriter` 放进
`["masbs_data_writer"]`，供 client 写文件/bytes 并自动绑定 node/round。

输出侧：

```text
Node.run → Payload
  ├─ output policy.process_payload (optional)
  └─ Envelope(envelope_id=..., payload=Payload)

Node 生成新数据：
  bytes -> node_context.data_store.write_data(...) -> DataRef
        -> Payload(data_refs=(ref,))
```

`MafWorkflowBackend` 持有 `DataStore`，通过 `node_context.data_store` 暴露；
pipeline 也把同一轮 store 放进 `RoundTransitionContext.data_store`，供 transition
controller 使用。
默认 store 由 MASBS 固定提供：`LocalDataStore` 把 bytes 写到
`<log_dir>/written_data/round_XXX/<node>/...`，并在
`written_data/round_XXX/written_file_index.json` 记录 kind / node / round / size / sha256 /
写入耗时；`data_store: null` 就是这个默认实现，不是关闭存储。
node 记录中的 `data_write_stats` 保存写盘数量/字节数/耗时；timing 中 input 阶段拆成
`input_merge_envelopes_duration_seconds` 与 `input_prepare_node_input_duration_seconds`。

自定义 store 从 `environment.data_store` 配置，并且必须继承 `DataStore`：

```yaml
environment:
  data_store:
    class: "my.module:MyDataStore"
    config: {}
```

构造函数契约：

```python
class MyDataStore(DataStore):
    def __init__(self, root: Path, **config): ...
    # 实现 load_data / stat_data / write_data / summary
    # （written-file index 可选，默认实现返回空）
```

`root` 与默认 store 一样指向 sample log 目录；每轮创建一次，因此每轮的
`data_write_stats` 相互独立。

---

## 4.6 存储

```text
<log.save_folder>/
├── config.json
├── environment.json                       # Python/platform/package metadata
├── samples_index.jsonl
├── summary.json
├── analysis/
├── visualization/
└── samples/<sample_id>/
    ├── topology.json
    ├── run.json
    ├── summary.json
    ├── written_data/round_XXX/
    │   ├── written_file_index.json                    # data 路径/大小/sha256/耗时
    │   └── <node>/                         # 默认 LocalDataStore 写入文件
    ├── visualization/
    │   └── topology/
    │       ├── index.html
    │       └── round_001.html / .png / .svg
    └── rounds/<idx>/
        ├── round.json
        ├── round_transition.json              # 进入本轮的 transition
        ├── round_exit_transition.json         # completed 非最后一轮
        ├── round_envelope_delivery.json        # completed 非最后一轮
        ├── nodes/*.json
        └── visualization/
```

`round_idx`：

```text
1-based
rounds/001
rounds/002
```

`summary.json`（sample 级，`JsonSampleSummaryWriter` 写入）：

```text
sample_id / status / run_root / sample_dir / config_path
topology{id,name,nodes,edges} / data{...} / seed / models
question_type / question
evaluation{enabled,protocol,answer_type,correct,ground_truth,
           predicted_answer,parse_status,severity,error}
raw_answer
timing{started_at,finished_at,duration_seconds,sum_round_duration_seconds}
execution{configured_rounds,rounds,node_executions,model_calls,
          edge_deliveries,skipped_edges}
tokens{input,output,total,missing_usage_calls,by_node,by_model}
entropy{available_calls,missing_calls,token_count,recorded}
rounds[{round_idx,run_id,status,started_at,finished_at,duration_seconds,
        stop_node_id,stop_reason,error,nodes_executed,failed_nodes,
        model_calls,tokens,edge_deliveries,skipped_edges}]
nodes{<node_id>:{executions,duration_seconds,model_calls,tokens}}
paths{run_log,rounds_dir,topology,analysis_dir,visualization_dir}
```

- 只写实测值：未记录的 token usage 计入 `missing_usage_calls`，不被补 0；
  没有 logprob 的调用在 `entropy` 里表现为 `available_calls: 0`。
- `run.json` 保留 recorder 的完整执行文档（`final_outputs`、`entropy`、
  `runtime` 快照）；`summary.json` 是同一份事实的 sample 级索引，两者由
  同一批 `TopologyExecutionResult` 派生。

归档：

- `existing_run: archive` 把旧目录改名为 `<name>.archive-<YYYYMMDDTHHMMSSZ>-<8hex>`。
- 归档时 runner 会把归档内的 `summary.json` / `samples_index.jsonl` 的
  `log_dir` 重写为**归档目录的绝对路径**，使归档自述而不是指向线上目录；
  `config.json` 保留用户配置的 `log.save_folder`，不参与重写。
- Interface 只读，不会替归档修复路径。

`MafRunRecorder`：

- [masbs/topology/execution/recorder.py](../../masbs/topology/execution/recorder.py)

---

## 4.7 状态与失败行为

一轮 backend 的 status：

```text
completed  正常收敛
stopped    TopologyController 请求停止，属于有意的部分执行
failed     执行异常或缺失 final output
```

runner 的 sample status：

```text
completed  所有轮 completed
stopped    至少一轮 stopped，且没有 failed
failed     任一轮 failed
```

`stopped` 是显式停止，不是执行错误；`summary.json` 同时记录
`completed / stopped / failed`。只有 `failed` 会令 run 返回非零退出码。

---

## 4.8 失败行为

- 编译错误：`TopologyConfigError`
- 运行错误：backend 返回 failed result 或 `MafWorkflowExecutionError`
- required input 缺失：`MafMissingInputError`
- declared final output 缺失：`MafMissingFinalOutputError`
- round envelope 缺失：runner/executor 报错

没有隐式默认 port，没有隐式 RoundEnvelope。

### 4.8.1 默认值原则

必需数据缺失 / 类型错误 / JSON 损坏时直接报错，不做静默补空。

```text
MafWorkflowBackend(cross_round_envelopes=...)
  cross_round_envelopes 必须显式传入；没有跨轮消息时显式传 ()
  不提供隐式空默认

Interface standard sample
  run.json / topology.json / round.json / nodes/*.json / round_transition.json
  缺失或字段不完整 → 接口报错，不返回伪造的 0 / {} / []

Model call
  started_at / finished_at / duration_seconds / usage
  usage.input_token_count / output_token_count / total_token_count
  任一缺失 → 接口报错，不把 token 当作 0

Topology JSON
  nodes[].id / input_ports / output_ports
  edges[].id / source / target / transforms
  任一缺失 → 接口报错，不生成空拓扑
```

以下 `None` / 空集合是**显式的语义**，不是错误兜底：

```text
RoundTransition.envelopes = ()
  本轮没有跨轮消息

TopologyRoundConfiguration.round_envelope_routes = ()
  没有静态 RoundEnvelope route 模板

Topology.controller = None
  所有 edge active，不额外 stop
```

展示层的 `—` 只用于可选信息缺失；必需执行数据缺失不会被展示层静默替换。

---

## 4.9 代码链接

- runner：[runner.py](../../masbs/pipeline/runner.py) 的 `DefaultPipelineRunner`
- 组件契约：[base.py](../../masbs/pipeline/base.py) 的 `RunConfigParser` /
  `SampleSource` / `RoundBoundary` / `SampleSummaryWriter` / `PipelineRunner`
- 默认实现：`YamlRunConfigParser` / `LmbaseSampleSource` /
  `DefaultRoundBoundary` / `JsonSampleSummaryWriter`
- 入口：[masbs/run.py](../../masbs/run.py) 的 CLI，或 `python -m masbs.pipeline`

替换任何一个组件只需要构造 `DefaultPipelineRunner`：

```python
from pathlib import Path

from masbs.config import compile_topology_config, load_config
from masbs.evaluation.run_analysis import analyze_run
from masbs.pipeline import DefaultPipelineRunner, YamlRunConfigParser
from masbs.topology import MafWorkflowBackend
from masbs.topology.payloads import build_data_store

# MySampleSource is a user-defined SampleSource implementation.
config_path = Path("configs/GSM8K/single/qwen2.5-7b/main.yml")
raw_config = load_config(config_path)
run = YamlRunConfigParser().parse(raw_config)
runner = DefaultPipelineRunner(
    sample_source=MySampleSource(),
    topology_compiler=compile_topology_config,  # or a compatible callable
    backend_factory=MafWorkflowBackend,          # or a compatible backend factory
    analysis_runner=analyze_run,                # or a no-op/custom analyzer
    data_store_builder=build_data_store,        # or a custom store builder
)
exit_code = await runner.run(
    config_path=config_path,
    raw_config=raw_config,
    run=run,
    limit=None,
)
```
- config compiler：[config.py](../../masbs/config.py)
- backend：[backend.py](../../masbs/topology/execution/backend.py)
- executors：[executors.py](../../masbs/topology/execution/executors.py)
- edge dispatcher（同文件）：[executors.py](../../masbs/topology/execution/executors.py)
- control：[control_plane.py](../../masbs/topology/execution/control_plane.py)
- recorder：[recorder.py](../../masbs/topology/execution/recorder.py)

---

## 4.10 Mermaid 运行序

```mermaid
sequenceDiagram
    participant CLI
    participant Run as pipeline/runner.py
    participant Config as config.py
    participant Backend as MafWorkflowBackend
    participant MAF as MAF workflow
    participant Rec as recorder
    participant Ana as run_analysis.py

    CLI->>Run: -c config.yml
    Run->>Config: load + compile
    Config-->>Run: Topology
    Run->>Run: load samples
    loop sample
      loop round
        Run->>Run: RoundTransition / round envelope inputs
        Run->>Backend: construct(round_idx)
        Backend->>MAF: execute intra-round DAG
        MAF-->>Backend: node outputs
        Backend-->>Run: execution result
        Run->>Rec: rounds/<idx>/
      end
      Run->>Rec: samples_index/summary
    end
    Run->>Ana: analyze_run
    Ana-->>Run: analysis + visualization
```

---

## 4.11 存储写入记录

```text
rounds/001/
├── round.json                    # 本轮 node/edge/token/timing 汇总
├── round_transition.json         # 进入本轮使用的 transition
├── round_exit_transition.json    # completed 非最后一轮
├── round_envelope_delivery.json   # completed 非最后一轮
└── nodes/
    ├── question_node.json
    ├── solver_node.json
    └── answer_node.json
```

`round_transition.json` 包含：

```text
schema_version
round_idx
envelopes[]
  envelope_id
  source
  target
  payload { content, metadata, data_refs }
stop_after_this_round
reason
```

`round_envelope_delivery.json` 记录：

```text
envelope_id
source
target
```

命名原则：round 间对象是 `RoundEnvelope`，不是 chat `message`。因此 JSON
使用 `envelopes` / `envelope_id`；读写端都只使用这一套 canonical schema。

它们用于回答：

```text
这一轮传了什么
为什么传
传到了哪里
下一轮是否继续
```

---

## 4.12 Agent / Node / Client 边界

三个对象的名字很容易混，但职责不同：

| 层 | 对象 | 负责 | 不负责 |
|---|---|---|---|
| Client | MAF `ChatClient` | model API、HF device、logprob、token entropy | prompt、node、topology |
| AgentFactory | `MafAgentFactory` | 把 agent config 变成真实 `agent_framework.Agent` | port、edge、Envelope |
| Agent | `agent_framework.Agent` | client、options、tools、middleware、session、`run` | system prompt 消息构造、topology 路由、Payload |
| Node | `MafAgentNode` | PayloadBatch → `MafMessage`、调用 Agent、写 model-call 记录 | 创建 ChatClient、加载模型 |
| Topology | `Topology` | node/edge/round/Envelope | 模型/client |

### 编译期

```text
agents.yml
  class: "masbs.agents:MafAgentFactory"
      ↓
MafAgentFactory.from_config
      ↓
build_chat_client -> ChatClient
      ↓
Agent
      ↓
compiler 构造 MafAgentNode(agent_ref)
      + 挂载完整 masbs_config
```

### 运行期

```text
PayloadBatch
  → MafAgentNode.build_client_messages
  → MafMessage[]
  → MafAgentNode.invoke_agent
  → Agent.run
  → ChatClient / Client
  → AgentResponse
  → Payload
```

### prompt/message 所有权

```text
prompt 内容                 agents.yml: sys_message / user_message
prompt 解析和消息构造        Node.build_client_messages 契约，
                             MafAgentNode 实现（native-MAF adapter）
MAF Agent                    agent_framework.Agent（原生，不 wrapper）
```

`MafAgentNode` 只是 **native MAF Agent 的适配层**：

```text
MASBS 输入: Mapping[port_id, PayloadBatch]
MAF 输入:   list[MafMessage]
```

MAF 原生 Agent 只接受 `MafMessage[]`，所以 node 必须完成这一层机械转换。
prompt 文本不属于 node；node 只是读取 agent config 并应用它。edge 不参与这一层。

讨论：能否 wrap native MAF Agent？

```text
可以，技术上可以组合一个 MASBS wrapper 或 subclass，
在 agent 内部持有 prompt 和 build_messages。
但那会改变 AgentFactory.from_config -> agent_framework.Agent 的公共契约，
影响 tools/middleware/session 和直接使用 MAF Agent 的调用方。
当前选择：不 wrapper，保持 native Agent；由 MafAgentNode 做消息适配。
```

### 扩展点

```text
system prompt              MafAgentNode 从 agent config 解析 + build_client_messages
user prompt / 消息结构      MafAgentNode.build_client_messages
MAF Agent 原生行为          AgentFactory -> agent_framework.Agent
per-call session/options   MafAgentNode.invoke_agent
tools / middleware         AgentFactory 构造 Agent
Agent.run 内部行为         自定义 Agent 子类 + AgentFactory
模型 API / device          clients/
图结构 / 路由              Node / Controller
```

代码：

- AgentFactory / loader：[masbs/agents/](../../masbs/agents/__init__.py)
- Agent 在节点中的适配：[masbs/topology/nodes.py](../../masbs/topology/nodes.py)
- Client 工厂：[masbs/clients/factory.py](../../masbs/clients/factory.py)
- 配置编译：[masbs/config.py](../../masbs/config.py)

---

## 4.13 Console flow view

运行时的 stdout 是**流程看板**，不是日志堆：

```text
🧪 MASBS single · Single agent baseline
   📚 GSM8K/test · 1 sample · 🔁 3 rounds
   🧠 deepseek/deepseek-chat · 🌱 seed 0 · 💻 default device
   💾 EXPERIMENT/gsm8k/single/deepseek-chat
▶ [1/1] ID1
   ⟳ round 1/3 · 1.90s · 261 tok · 1 call
      Question source ─▶ Solver ─▶ Answer sink
   ✅ ID1 · completed · 18 = 18 · 4.60s · 832 tok · 3 calls
```

渲染器：[masbs/pipeline/console.py](../../masbs/pipeline/console.py)。

规则：

- 一行一个 round：时长、tokens、调用数；下一行是该轮**实际投递**的 node→node 流向。
- 形状自适应：链式合并为 `A ─▶ B ─▶ C`；扇出一行 `Q ─▶ A · B · C`；
  扇入一行 `A · B · C ─▶ Judge`；每行最多 3 个分支（`+N`），最多 8 行。
- 失败轮显示失败节点与阶段：`❌ Solver failed at node_run: ...`。
- 路径在 cwd 下显示为相对路径；终端支持时用 ANSI 颜色，`NO_COLOR` 可关闭。
- `log.log_level: INFO`（默认）只显示看板，第三方 INFO（MAF superstep、httpx、
  HF datasets 进度条/缓存提示）被静音；`DEBUG` 恢复完整库日志。
- 除 CLI 的 `-c` / `--limit` 外没有新增参数（RULES §9）。

## 4.14 Observability

模型调用产生的数据不属于 topology，也不属于 evaluation；它属于独立的 observability 层：

```text
masbs/observability/
└── token_entropy.py
```

职责：

```text
entropy schema version
从 AgentResponse 提取 token_entropies / token_probs
校验并生成 call-level record
mean/min/max/std/entropy_area 聚合
missing-call 统计
```

流向：

```text
Client -> AgentResponse.additional_properties
    -> MafAgentNode
    -> masbs.observability.token_entropy.build_entropy_record
    -> MafRunRecorder
    -> TopologyExecutionResult
    -> evaluation/run_analysis（只读取并展示）
```

依赖方向：

```text
topology/nodes.py      -> observability
topology/recorder.py   -> observability
evaluation/run_analysis -> 读取 recorder 的 entropy 字段
```

所以 observability 在上游，evaluation 在下游；`evaluation` 不反向定义 entropy schema。

代码：

- [masbs/observability/token_entropy.py](../../masbs/observability/token_entropy.py)

# 0 · Overview

本文是 MASBS + MAF 的系统级总览。

它回答四个问题：

1. 配置到哪里结束，运行时从哪里开始？
2. 一个 topology 的 round 到底怎么执行？
3. node 内部的 Payload/Envelope 怎么流动？
4. 每一轮的结果如何变成 `rounds/<idx>/`，再进入 analysis/interface？

---

# 1. 一句话架构

```text
YAML config
  → compile_topology_config()
  → Topology + TopologyRoundConfiguration
  → pipeline/runner.py 的 sample/round 循环
  → MafWorkflowBackend 负责一轮 MAF Workflow
  → TopologyExecutionResult
  → Recorder 写 rounds/<idx>/
  → RoundTransitionController 决定 round envelope/stop
  → 下一轮
  → analysis / interface 读取结果
```

关键结论：

```text
Topology          = 一个 round 内部的静态 DAG
TopologyRoundConfiguration       = 整个 topology 运行多少轮、用哪个 transition controller
MAF Workflow      = 一轮执行器
Runner            = 多轮循环和 round envelope 注入
Recorder          = 每轮记录
analysis/interface = 只读结果层
```

---

# 2. 分层图

```text
┌────────────────────────────────────────────────────────────────────┐
│ 1. CONFIG                                                           │
│                                                                    │
│   main.yml                                                          │
│     ├── data                                                        │
│     ├── environment      process-level only                         │
│     ├── agents.yml       client/prompt                         │
│     ├── topology.yml     graph + stop_mode + round                  │
│     ├── training.yml                                                │
│     ├── log                                                         │
│     └── evaluation                                                  │
└───────────────────────────┬────────────────────────────────────────┘
                            │
                            │ load_config()
                            │   - 读取 YAML
                            │   - 解析 !include
                            ▼
┌────────────────────────────────────────────────────────────────────┐
│ 2. STATIC CONTRACTS                                                 │
│                                                                    │
│   Topology                                                           │
│     ├── nodes / ports / edges / output_ports                        │
│     ├── controller: TopologyController | None      ← round 内动态边 │
│     ├── stop_mode: graceful | immediate                            │
│     └── round: TopologyRoundConfiguration                                          │
│                 ├── num_rounds                                      │
│                 ├── transition_controller: RoundTransitionController     ← round 间策略  │
│                 └── round_envelope_routes: RoundEnvelopeRoute[]               │
└───────────────────────────┬────────────────────────────────────────┘
                            │
                            │ MafWorkflowBackend(...)
                            │ one backend instance per round
                            ▼
┌────────────────────────────────────────────────────────────────────┐
│ 3. MAF RUNTIME (per round)                                          │
│                                                                    │
│   MafEntryExecutor                                                  │
│     → MafSourceExecutor / MafNodeExecutor                           │
│     → ports / policies / transforms / dispatcher                    │
│     → MAF supersteps                                                 │
│     → converged / stopped / failed                                  │
└───────────────────────────┬────────────────────────────────────────┘
                            │
                            │ TopologyExecutionResult
                            ▼
┌────────────────────────────────────────────────────────────────────┐
│ 4. RECORDER                                                         │
│                                                                    │
│   samples/<sample_id>/                                              │
│     ├── topology.json                                               │
│     ├── run.json                                                    │
│     └── rounds/<idx>/                                               │
│           ├── round.json                                            │
│           ├── round_transition.json   # 进入本轮使用的 transition     │
│           ├── round_exit_transition.json  # completed 非最后一轮      │
│           ├── round_envelope_delivery.json  # completed 非最后一轮      │
│           └── nodes/*.json                                          │
└───────────────────────────┬────────────────────────────────────────┘
                            │
                            │ outputs + RoundTransition
                            ▼
┌────────────────────────────────────────────────────────────────────┐
│ 5. ANALYSIS / INTERFACE                                             │
│                                                                    │
│   analysis/ visualizations                                          │
│   interface topology exports / hover / legend                       │
└────────────────────────────────────────────────────────────────────┘
```

---

## 2.1 Node / Port / MAF 的关系

这是理解整个框架最重要的一组关系：

```text
Port 属于 Node
Node 属于 Topology
Topology 编译成 MAF Workflow 时，Node 变成 Executor
Port 不会变成任何 MAF 对象
Port 只作为 Node 接口和 batch 内部的路由信息存在
```

### 逻辑层

```text
Topology
└── Node
      ├── input_ports
      │     ├── NodeInputPort
      │     └── NodeInputPort
      └── output_ports
            ├── NodeOutputPort
            └── NodeOutputPort
```

Port 是 Node 的接口声明：

```text
Port 不能脱离 Node 存在
Port 没有独立生命周期
Port 不会被单独调度
Port 不单独执行
Node.run() 才是执行入口
```

一个 Node 在一次执行中，会一次拿到所有 input port 的 PayloadBatch：

```text
Node.run(
  node_context,
  {
    "input_question_port": PayloadBatch((Payload(...),)),
    "input_context": PayloadBatch((Payload(...),)),
  },
)
```

不是每个 port 执行一次 Node，而是：

```text
一个 Node 一次执行
多个 port 是这个 Node 的多个输入/输出字段
```

### 执行层

```text
MASBS:
  A.output_1 ── e1 ──▶ B.input_1
  A.output_2 ── e2 ──▶ B.input_2

MAF:
  A Executor ── one MAF edge ──▶ B Executor
```

MAF 没有 port executor，也没有 port node。

MAF 只看到：

```text
Executor A → Executor B
```

多个 MASBS port-to-port edge 被封装进一个：

```text
MafWorkflowBatch(
  deliveries=[
    MafWorkflowEnvelope(target_port="input_1", edge_id="e1", ...),
    MafWorkflowEnvelope(target_port="input_2", edge_id="e2", ...),
  ]
)
```

B 的 executor 收到后：

```text
batch
  → 按 target_port 分组
  → 每个 input port 调 policy
  → 得到 Payload
  → 交给 B.run()
```

所以：

```text
MASBS Node        → MAF Executor
MASBS Port        → 不是 MAF 对象
MASBS port edge   → MAF Executor 之间 edge 内的 batch delivery
```

对应表：

| MASBS | MAF |
|---|---|
| Node | Executor |
| Node.run | Executor 内部调用 |
| Port | 不是独立 MAF 对象 |
| Port policy | Node Executor 内部调用 |
| port-to-port Edge | Executor-to-Executor edge + batch delivery |
| 多个 input port | 一个 `Node.run` 的多个输入 key |
| 多个 output port | 一个 `Node.run` 的多个输出 key |

### 对 prepare_node_input 的含义

按这个结构：

```text
Envelope 是传输层
Port 是 Node 的接口
Port policy 是这个接口的运行时行为
Node.run 是业务执行
```

因此，把 ref 校验/输入准备放在 **input port policy** 里是合理的：

```text
prepare_node_input
  属于“这个 port 如何把 merge 后的 Payload
  变成 Node 可用的 Payload”
  默认只检查 DataRef 是否存在并回填 size/time
  不加载 bytes/tensor
它不是 MAF 层逻辑
不是新的 Executor
不是新增执行单元
```

它位于：

```text
Node Executor 内
  → 该 input port 的 policy
  → Node.run 之前
```

---

## 2.2 lmbase → masbs 是直接对接的

lmbase 的 dataset class 已经产出统一 sample；masbs 不再写第二层
dataset adapter。

```text
raw benchmark
  → lmbase.dataset.<benchmark>:<Dataset>
  → unified sample
       main_id / question / groundtruth / sample_info
       question_images = [(token, path)]  (visual datasets)
  → masbs runner
  → source node
  → Payload
  → topology
```

例如 MMMU 实际返回的 sample 字段是：

```text
question
main_id
cot_answer
groundtruth
sample_info
question_images = [["image 1", "EXPERIMENT/data/MMMU/images/....png"]]
```

runner 归一化路径后，source node 只负责把 sample 放进 Payload：

```text
RuntimeSampleSourceNode
  standard lmbase sample
    → Payload(
        content=question,
        data_refs=image_refs when present
      )
```

文本 sample 没有 question_images，data_refs 为空；视觉 sample 有
question_images，就生成 DataRef 列表。两者共用同一个 source node。

`RuntimeSourceNode` 仍保留，用于需要从 runtime 取任意单字段的场景，不是
lmbase 标准 sample 的默认入口。

后续 input port policy 只负责通用解码，不再识别数据集字段。

关键边界：

```text
lmbase adapter（数据接入层）
  = 原始 benchmark → unified sample

masbs source node（拓扑接入层）
  = unified sample → Payload

Payload / port policy（数据形态层）
  = Payload refs → prepare/validate → Node 输入（真实数据按需 load）
```

因此多模态不是一种新的 source node：

```text
source node 只做一次 sample → Payload 封装
有 question_images 就生成 DataRef 索引
没有就是纯文本 Payload
prepare_node_input 只检查 refs 存在并回填 size/time
真正读 bytes/PIL 的是 Node 内或 ChatClient/provider adapter
```

---

# 3. Config 编译流程

```text
main.yml
  │
  │ load_config()
  │   - !include agents.yml
  │   - !include topology.yml
  │   - !include training.yml
  ▼
raw config mapping
  │
  │ YamlRunConfigParser.parse()
  │   - 检查 7 个 top-level block
  │   - environment 不允许 stop_mode / round_idx / num_rounds
  │   - topology block 必须存在；结构交给 compiler
  ▼
compile_topology_config(
  {"topology": raw_config["topology"], "agents": raw_config["agents"]}
)
  │
  ├── _compile_agents()
  │     → Agent objects
  │
  ├── _build_node() × N
  │     → Node objects
  │
  ├── _build_edge() × M
  │     → Edge objects
  │
  ├── _build_round()
  │     ├── num_rounds
  │     ├── controller class  → RoundTransitionController
  │     └── transition_controller.round_envelope_routes → RoundEnvelopeRoute[]
  │
  └── Topology.__post_init__()
        - DAG 校验
        - port 方向校验
        - output_ports 校验
        - round initial source/target 校验
  ▼
Topology + TopologyRoundConfiguration
```

代码：

- [config.py](../../masbs/config.py)
- [base.py](../../masbs/topology/base.py)

---

# 4. Runtime 总流程图

```mermaid
flowchart TD
    A[main.yml] --> B[load_config]
    B --> C[compile_topology_config]
    C --> D[Topology + TopologyRoundConfiguration]
    D --> E[pipeline/runner.py: sample loop]
    E --> F[pipeline/runner.py: round loop]
    F --> G[RoundTransitionContext]
    G --> H{round == 1?}
    H -- yes --> I[transition_controller.initial_round_transition]
    H -- no --> J[previous RoundTransition]
    I --> K[RoundTransition]
    J --> K
    K --> L[round_transition.envelopes]
    L --> M[MafWorkflowBackend]
    M --> N[MAF workflow for this round]
    N --> O[TopologyExecutionResult]
    O --> P[recorder: rounds/idx]
    P --> Q[flatten node outputs]
    Q --> R[_default_round_transition]
    R --> S[transition_controller.next_round_transition]
    S --> T[RoundTransition for next round]
    T --> U{stop?}
    U -- yes --> V[sample finished]
    U -- no --> F
    E --> W[samples_index.jsonl]
    E --> X[summary.json]
    V --> W
    W --> Y[analyze_run]
    Y --> Z[analysis + visualization]
    Z --> AA[interface]
```

---

# 5. Sequence Diagram

```mermaid
sequenceDiagram
    participant User
    participant Run as pipeline/runner.py
    participant Cfg as config.py
    participant Ctl as RoundTransitionController
    participant BE as MafWorkflowBackend
    participant MAF as MAF Workflow
    participant Rec as Recorder
    participant Ana as run_analysis.py
    participant UI as interface

    User->>Run: python ... -c config.yml
    Run->>Cfg: load_config + compile_topology_config
    Cfg-->>Run: Topology + TopologyRoundConfiguration
    Run->>Run: load samples

    loop each sample
        loop round_idx = 1..num_rounds
            Run->>Ctl: initial_round_transition / next_round_transition
            Ctl-->>Run: RoundTransition
            Run->>BE: MafWorkflowBackend(round_idx, cross_round_envelopes)
            BE->>MAF: execute intra-round DAG
            MAF-->>BE: node outputs
            BE-->>Run: TopologyExecutionResult
            Run->>Rec: write rounds/<idx>/
            alt stop
                Run->>Run: break round loop
            end
        end
        Run->>Rec: samples_index / summary
    end

    Run->>Ana: analyze_run
    Ana-->>Run: analysis + visualization
    User->>UI: open browser
    UI->>Rec: read-only API/static
```

---

# 6. Round 循环的精确图

```text
pipeline/runner.py :: DefaultPipelineRunner._execute()
│
├── for index, sample in samples
│
│   ├── sample_log_dir = log_root/samples/<sample_id>   # log_root 已在 run 前归档/拒绝复用，不 rmtree
│   ├── previous_cross_round_envelopes = ()
│   ├── pending_transition = None
│   │
│   └── for round_idx in 1..topology.round.num_rounds
│       │
│       ├── transition_context = RoundTransitionContext(
│       │       topology,
│       │       sample,
│       │       runtime,
│       │       round_idx,
│       │       num_rounds,
│       │       previous_cross_round_envelopes,
│       │   )
│       │
│       ├── if pending_transition is None:
│       │     round_transition = transition_controller.initial_round_transition(transition_context)
│       │   else:
│       │     round_transition = pending_transition
│       │     pending_transition = None
│       │
│       ├── if round_transition.stop_after_this_round: break
│       │
│       ├── cross_round_envelopes = round_transition.envelopes
│       │
│       ├── backend = MafWorkflowBackend(
│       │       topology,
│       │       stop_mode=topology.stop_mode,
│       │       log_dir=sample_log_dir,
│       │       round_idx=round_idx,
│       │       cross_round_envelopes=cross_round_envelopes,
│       │   )
│       │
│       ├── result = await backend.run(runtime=sample_runtime)
│       │
│       ├── write rounds/<idx>/round.json
│       ├── write rounds/<idx>/round_transition.json
│       │
│       ├── if result.status != "completed": break
│       ├── if round_idx == num_rounds: break
│       │
│       ├── outputs = flatten(result.node_outputs)
│       ├── default_transition = _default_round_transition(
│       │       topology, round_idx=round_idx + 1, outputs=outputs,
│       │   )   # topology.round.round_envelope_routes 在函数内读取
│       ├── pending_transition = transition_controller.next_round_transition(
│       │       transition_context, default_transition, outputs,
│       │   )
│       ├── previous_cross_round_envelopes = pending_transition.envelopes
│       └── write rounds/<idx>/round_envelope_delivery.json
│
└── write samples_index.jsonl / summary.json
```

注意：

```text
round_idx 是 1-based
rounds/001
rounds/002
rounds/003
```

变量说明：

```text
pending_transition
  上一轮结束后生成、尚未开始使用的 RoundTransition
  它准备给下一轮

round_transition
  当前这一轮真正使用的 RoundTransition
  cross_round_envelopes 从这里产生
```

轮 1：

```text
pending_transition = None
round_transition = transition_controller.initial_round_transition(ctx1)
```

轮 1 结束：

```text
pending_transition = transition_controller.next_round_transition(...)   # 给 round 2 用
```

轮 2 开始：

```text
round_transition = pending_transition
pending_transition = None
```

---

# 7. 一轮 MAF Workflow 内部

```text
MafWorkflowInput(runtime)
        │
        ▼
MafEntryExecutor
        │ MafStartMessage(runtime)
        ▼
MafSourceExecutor (question)
        │
        ▼
MafWorkflowBatch / Envelope
        │
        ▼
MafNodeExecutor (solver)
        │
        ├── input ports
        │     - edge deliveries
        │     - round envelope inputs
        │
        ├── Node.run()
        │     - actual agent/model call
        │
        ├── output ports
        │     - OutputPortPolicy
        │
        ├── dispatcher
        │     - edge transforms
        │     - active/skip
        │
        ▼
MafNodeExecutor (answer)
        │
        ▼
workflow convergence
        │
        ▼
TopologyExecutionResult
```

MAF 的 superstep 和 MASBS 的 round 不是同一个东西：

```text
MAF superstep = 图调度单位
MASBS round   = runner 的一次完整 workflow 执行
```

一个 round 可以包含多个 MAF superstep。

---

# 8. Payload / PayloadBatch / MafMessage 数据流

> 完整设计见 [8-data-model-design.md](8-data-model-design.md)。

```text
Payload       content + metadata + DataRef 索引；Envelope 携带的数据
PayloadBatch  一个 input port 的 Payload 集合；Node.run 的输入
MafMessage    模型层消息：text-only contents + `additional_properties["masbs_payload"]` 中的 Payload
```

## 8.1 节点之间

```text
Node A.run(node_context, port_payload_batch: Mapping[str, PayloadBatch])
  │
  │ returns Mapping[output_port, Payload]
  ▼
OutputPortPolicy.process_payload (optional)
  │
  ▼
Envelope(
  envelope_id="r1:out:solver_node.output_answer_port",
  payload=Payload(content, metadata, data_refs),
  kind=output_port.envelope_kind,
  source=NodePortAddress(A, port),
  target=None,
  edge_id=None,
)
  │
  ▼
MafWorkflowEnvelope         active=True/False + target_port/edge_index
  │
  ▼
MafWorkflowBatch            MAF executor 之间实际传递的对象
  │
  ▼
target input port
  │
  ▼
NodeInputPortPolicy.merge_current_round_envelopes(...)   Envelope[] -> PayloadBatch
NodeInputPortPolicy.merge_cross_round_envelopes(...)     Envelope[] + RoundEnvelope[]
                                                          -> PayloadBatch
  │
  ▼
NodeInputPortPolicy.prepare_node_input(...)   PayloadBatch -> PayloadBatch
  │                                            默认校验 refs、回填 size/time
  │                                            不加载 bytes/tensor
  ▼
Node B.run(node_context, {input_port: PayloadBatch})
  │
  ▼
output Payload
```

规则：

```text
Node.run 输入 Mapping[port, PayloadBatch]，输出 Mapping[port, Payload]
routing 只处理 Envelope
edge 只做 Envelope transform
input policy 负责 Envelope[] -> PayloadBatch -> prepare -> PayloadBatch
output policy 只做 Payload -> Payload
recorder 记录 PayloadBatch / Payload / Envelope（index-only）
```

Node 生成新数据时：

```text
bytes -> node_context.data_store.write_data(...) -> DataRef
     -> Payload(data_refs=(ref,))
```

`PayloadBatch`：

```python
@dataclass(frozen=True)
class PayloadBatch:
    payloads: tuple[Payload, ...]
```

一个 input port 一个 batch；`MafAgentNode.build_client_messages` 负责把
batch 内的 Payload 转成 `MafMessage[]`。prompt 文本只来自 agent config；
node 是 native MAF Agent 的适配层，edge 不参与 prompt。

## 8.2 多模态引用

```python
@dataclass(frozen=True)
class DataRef:
    id: str
    uri: str
    kind: str
    media_type: str | None = None
    name: str = ""
    size_bytes: int | None = None
    stored_at: str | None = None
    sha256: str | None = None

@dataclass(frozen=True)
class Payload:
    content: Any
    metadata: Mapping[str, Any]
    data_refs: tuple[DataRef, ...] = ()
```

Envelope / RoundEnvelope / JSON 只保存索引，不保存 bytes/base64/tensor：

```json
{
  "content": "请分析这张图",
  "metadata": {},
  "data_refs": [
    {
      "id": "IMAGE-1--1",
      "uri": "/abs/path/chart.png",
      "kind": "image",
      "media_type": "image/png",
      "name": "chart.png",
      "size_bytes": 12345,
      "stored_at": "...",
      "sha256": "..."
    }
  ]
}
```

真实数据读取：

```python
payload = batch.payloads[0]
ref = payload.data_refs[0]
raw = node_context.data_store.load_data(ref)
```

本地 client / 自定义 node 用 loader；remote API 可以把 https/data URI 直接交给
provider。`prepare_node_input` 只检查 ref 存在并回填大小/时间，不读数据。

## 8.3 MafAgentNode / client

```text
Mapping[port_id, PayloadBatch]
  → MafAgentNode.build_client_messages
      system message（从 masbs_config 解析 sys_message）
      多消息模式：每个 Payload 一条 user message
      prompt 模式：每个 port 恰好一个 Payload
      每条消息的 additional_properties["masbs_payload"] = 该 Payload
      additional_properties["masbs_data_loader"] = node data store
      additional_properties["masbs_data_writer"] = node/round NodeDataWriter
  → MafMessage[]
  → agent.run(messages)
  → ChatClient / provider adapter
```

- `MafMessage` 是 MAF 模型层消息，不是传输对象；
- client 只加载自己需要的 DataRef；
- `hf_vlm` 加载本地图片给 processor；
- OpenAI-family adapter 对 https/data URI 直接传，对本地文件按需加载；
- 正常 node 直接输出 Payload；source node 从 sample 生成 DataRef；
- `MafAgentNode` 输出单 port Payload：content 为文本/结构化 JSON/None，
  data_refs 可携带 client 生成的索引；空 text + data_refs 是有效输出；
- client 通过 `response.additional_properties["masbs_output_payload"]` 返回
  显式 `Payload`，或自定义 node 覆盖 `build_output_payload()`；
- client 生成 bytes/tensor 时使用 `message.additional_properties["masbs_data_writer"]`；
  writer 自动绑定 node/round，写入的 DataRef 会自动加入 output Payload；
- entropy 会作为 `kind="entropy"` 的 DataRef 进入输出 Payload.data_refs，
  同时保留在 model_calls；usage / finish_reason / timing 仍主要在记录层，
  需要下游消费时显式放 metadata；
- `Node.build_client_messages()` 是基础 message 契约；`MafAgentNode` 实现
  native-MAF 适配，可被子类覆盖用于 message 分组/文本组织。

## 8.4 client 选择

agent config 不声明 text/VLM/多模态开关；client 由 `client.model_provider` 选择：

```text
ark_vlm               火山方舟 Doubao 视觉模型
openai_vlm            OpenAI Responses VLM
openai_compat_vlm     普通 OpenAI-compatible Chat Completions VLM
hf_vlm                本地 HuggingFace VLM（AutoProcessor + ImageTextToText）
openai/foundry        普通远程 chat client，也可按模型能力接 VLM
hf                    本地 text-only
```

modality 由 client 类型推导：

```text
openai_vlm / openai_compat_vlm / hf_vlm → vision
hf                                       → text
openai / foundry / ...                   → unspecified
```

代码：

- [payloads.py](../../masbs/topology/payloads.py)
- [base.py](../../masbs/topology/base.py)
- [port_policies.py](../../masbs/topology/port_policies.py)
- [nodes.py](../../masbs/topology/nodes.py)
- [executors.py](../../masbs/topology/execution/executors.py)

---

# 9. 类关系图

```mermaid
classDiagram
    class Topology {
      nodes
      edges
      controller
      output_ports
      stop_mode
      round
    }

    class TopologyRoundConfiguration {
      num_rounds
      transition_controller
      round_envelope_routes
    }

    class RoundEnvelopeRoute {
      envelope_id
      source
      targets
    }

    class RoundTransitionController {
      initial_round_transition(transition_context)
      next_round_transition(transition_context, default, outputs)
    }

    class RoundTransitionContext {
      topology
      sample
      runtime
      round_idx
      num_rounds
      previous_cross_round_envelopes
      data_store
      seed
      derive_seed(purpose)
    }

    class RoundTransition {
      round_idx
      envelopes
      stop_after_this_round
      reason
    }

    class RoundEnvelope {
      envelope_id
      source
      target
      payload
    }

    Topology --> TopologyRoundConfiguration
    TopologyRoundConfiguration --> RoundTransitionController
    TopologyRoundConfiguration --> RoundEnvelopeRoute
    RoundTransitionController --> RoundTransition
    RoundTransitionContext --> Topology
    RoundTransition --> RoundEnvelope
    RoundEnvelope --> Payload
```

---

# 10. Round 状态机

```mermaid
stateDiagram-v2
    [*] --> Round1
    Round1 --> DecideNext: result completed
    DecideNext --> RoundN: continue
    DecideNext --> Finished: stop
    RoundN --> DecideNext: result completed
    Round1 --> Failed: failed
    RoundN --> Failed: failed
    Failed --> [*]
    Finished --> [*]
```

更具体：

```text
sample start
  │
  ├── round 1
  │     ├── initial_round_transition
  │     ├── run workflow
  │     ├── write round record
  │     └── if failed → sample failed
  │
  ├── transition
  │     ├── stop   → sample complete
  │     └── round envelope  → round 2
  │
  ├── round 2
  │     └── ...
  │
  └── final round
        └── stop
```

---

# 11. 一个 3-round sample 的时间线

```text
sample ID1
│
├── round 1
│   ├── cross_round_envelopes = ()（initial_round_transition）
│   ├── question → solver → answer
│   ├── outputs: solver_node.output_answer_port
│   ├── round_transition.json
│   └── round_envelope_delivery.json
│
├── round 2
│   ├── cross_round_envelopes = (
│   │       RoundEnvelope(solver_node.output_answer_port → solver_node.input_question_port, 18))
│   ├── question → solver → answer
│   ├── outputs: solver_node.output_answer_port
│   ├── round_transition.json
│   └── round_envelope_delivery.json → round 3
│
└── round 3
    ├── cross_round_envelopes = (
    │       RoundEnvelope(solver_node.output_answer_port → solver_node.input_question_port, 18))
    ├── question → solver → answer
    ├── round_transition.json
    └── stop
```

对应目录：

```text
samples/ID1/rounds/
├── 001/
│   ├── round.json
│   ├── round_transition.json
│   ├── round_envelope_delivery.json
│   ├── nodes/question_node.json
│   ├── nodes/solver_node.json
│   └── nodes/answer_node.json
├── 002/
└── 003/
```

---

# 12. 目录和文件职责

```text
<log.save_folder>/
├── config.json                 # 本次实际配置快照
├── samples_index.jsonl         # 每个 sample 一行
├── summary.json                # 实验级汇总
├── analysis/                   # 分析表格 + HTML
├── visualization/                  # 实验级 PNG/SVG/HTML
└── samples/<sample_id>/
    ├── topology.json           # 静态 topology 快照
    ├── run.json                # sample 级记录（跑完后汇总）
    ├── visualization/
    │   └── topology/
    │       ├── index.html
    │       ├── round_001.html / .png / .svg
    │       └── round_002.html / .png / .svg
    ├── rounds/
    │   ├── 001/
    │   │   ├── round.json
    │   │   ├── round_transition.json
    │   │   ├── round_exit_transition.json   # 仅 completed 非最后一轮
    │   │   ├── round_envelope_delivery.json  # 仅 completed 非最后一轮
    │   │   ├── nodes/*.json
    │   │   └── visualization/
    │   └── 002/
    ├── analysis/
    └── visualization/
```

---

# 13. 失败 / 停止 / round envelope 缺失

```text
compile error
  → config error
  → 不创建 workflow

node/input policy error
  → backend failed
  → partial records
  → sample failed

declared final output missing
  → backend failed

round envelope source missing
  → runner error
  → 不启动下一轮

target node has no trigger edge
  → 不会因为 round envelope 自己执行
  → 这是当前实现的边界
```

`stop_mode`：

```text
graceful   当前 node 执行完后停止
immediate  观测到 stop 立即停止
```

实现：

- [control_plane.py](../../masbs/topology/execution/control_plane.py)

---

# 14. 当前实现与边界

当前实现：

```text
runner-level round loop
每轮一个 MAF Workflow
```

不是：

```text
一个 MAF Workflow 内部直接加 round back-edge
```

为什么：

- `Topology.edges` 继续维持 DAG。
- round 边界、round envelope、stop 更清晰。
- 每轮 recorder 独立，analysis/interface 直接按目录读取。
- 避免 MAF 图内 cycle 与 fan-in/recorder 的 round 语义混在一起。

当前限制：

```text
1. 不是 MAF graph back-edge
2. round envelope target node 必须已有 incoming edge 触发
```

这些边界在 `3-rounds.md` 和 `4-runtime.md` 中有详细说明。

---

# 15. 读代码顺序

```text
1. configs/GSM8K/single/qwen2.5-7b/main.yml
2. configs/GSM8K/single/qwen2.5-7b/topology.yml
3. masbs/config.py
   - load_config
   - compile_topology_config
   - _build_round
4. masbs/topology/base.py
   - Topology
   - TopologyRoundConfiguration
   - RoundEnvelopeRoute
   - RoundEnvelope
   - RoundTransition
   - RoundTransitionContext
   - RoundTransitionController
5. masbs/topology/controllers.py
6. masbs/pipeline/ (runner.py)
   - _run
   - _default_round_transition
   - round_transition.envelopes
7. masbs/topology/execution/backend.py
8. masbs/topology/execution/executors.py
9. masbs/topology/execution/recorder.py
10. masbs/evaluation/run_analysis.py
11. masbs/interface/server.py
```

---

# 16. 快速导航

- 配置：[configs/_template/main.yml](configs/_template/main.yml)
- 拓扑模板：[configs/_template/topology.yml](configs/_template/topology.yml)
- 单实验配置：[configs/GSM8K/single/qwen2.5-7b/main.yml](../../configs/GSM8K/single/qwen2.5-7b/main.yml)
- 单实验拓扑：[configs/GSM8K/single/qwen2.5-7b/topology.yml](../../configs/GSM8K/single/qwen2.5-7b/topology.yml)
- 配置编译：[masbs/config.py](../../masbs/config.py)
- 运行入口：[masbs/pipeline/](../../masbs/pipeline/runner.py)
- round 基础：[masbs/topology/base.py](../../masbs/topology/base.py)
- round 实现：[masbs/topology/controllers.py](../../masbs/topology/controllers.py)
- MAF backend：[masbs/topology/execution/backend.py](../../masbs/topology/execution/backend.py)
- recorder：[masbs/topology/execution/recorder.py](../../masbs/topology/execution/recorder.py)
- analysis：[masbs/evaluation/run_analysis.py](../../masbs/evaluation/run_analysis.py)
- interface：[masbs/interface/server.py](../../masbs/interface/server.py)

# 7 · Examples

这里的例子只说明**行为**，不是额外的配置模板。

> 单 payload 端口使用 `SinglePayloadNodePortPolicy`；`MafAgentNode` 在 node
> 内部把 `PayloadBatch` 转成 `MafMessage[]`。纯文本投票节点从 batch 中取
> `Payload.content`。

配置参考：

```text
GSM8K / API text      configs/GSM8K/<method>/deepseek-chat/main.yml
GSM8K / Qwen text     configs/GSM8K/<method>/qwen2.5-7b/main.yml
MMMU  / Qwen VL       configs/MMMU/<method>/qwen3.5-4b/main.yml
```

- [configs/GSM8K/single/deepseek-chat/main.yml](../../configs/GSM8K/single/deepseek-chat/main.yml)
- [configs/GSM8K/single/qwen2.5-7b/main.yml](../../configs/GSM8K/single/qwen2.5-7b/main.yml)
- [configs/MMMU/single/qwen3.5-4b/main.yml](../../configs/MMMU/single/qwen3.5-4b/main.yml)
- [configs/_template/topology.yml](configs/_template/topology.yml)

---

## 7.1 默认三轮 baseline

配置：

```yaml
topology:
  round:
    num_rounds: 3
    transition_controller:
      class: "masbs.topology.controllers:NoRoundEnvelopeFixedRoundsController"
      round_envelope_routes: []
```

执行：

```text
sample
  ├── round 1: initial_round_transition
  │              question → solver → answer
  ├── round 2: question → solver → answer
  └── round 3: question → solver → answer → stop
```

目录：

```text
samples/ID1/rounds/
├── 001/
├── 002/
└── 003/
```

所有 example 默认 3 轮；Single GSM8K 使用跨轮 hint，见 7.8。

---

## 7.2 固定三轮，不带 round envelope

配置：

```yaml
topology:
  round:
    num_rounds: 3
    transition_controller:
      class: "masbs.topology.controllers:NoRoundEnvelopeFixedRoundsController"
      round_envelope_routes: []
```

执行：

```text
sample
  ├── round 1: question → solver → answer
  ├── round 2: question → solver → answer
  └── round 3: question → solver → answer
```

每轮独立执行同一个 DAG，不自动把上一轮答案传给下一轮。

目录：

```text
samples/ID1/rounds/
├── 001/
├── 002/
└── 003/
```

这种配置可以验证：

```text
round 计数
round 存储
analysis 多轮统计
interface 多轮页面
```

但**不是真正跨轮推理**，因为没有任何 round envelope。

---

## 7.3 跨轮 round envelope 的前提

跨轮 round envelope 必须满足：

```text
source 是 topology.nodes 中已存在的 output port
target 是 topology.nodes 中已存在的 input port
```

如果当前 node 没有目标 input port：

```text
该 route 不合法，编译必须报错
round 不能声明或创建 port
不能使用不存在的 port
```

RoundEnvelope target 永远只能引用 topology.nodes 中已有的 input port。
如果现有 node 没有合适的输入 port，说明 topology 本身没有定义这个接收接口，
不能由 round 层临时新增。

示意图：

```text
round r
  │
  ├── solver_node.output_answer_port
  │       │
  │       │ RoundEnvelopeRoute
  │       ▼
  │   target input port（必须已存在）
  │
  ▼
round r+1
```

如果目标 node 没有任何 incoming edge，当前实现不会仅因 round envelope 自动触发它执行。跨轮 round envelope 进入的是**已经会被触发执行的 node 的 input port**。

---

## 7.4 时间线：三轮

```text
sample ID1
│
├── round 1
│   ├── initial_round_transition
│   ├── workflow
│   ├── write rounds/001
│   └── next_round_transition
│
├── round 2
│   ├── cross_round_envelopes
│   ├── workflow
│   ├── write rounds/002
│   └── next_round_transition
│
└── round 3
    ├── cross_round_envelopes
    ├── workflow
    ├── write rounds/003
    └── stop
```

---

## 7.5 一轮的状态变化

```text
RUNNING
  │
  ├── completed ──► boundary transition ──► next round
  ├── stopped   ──► end sample
  └── failed    ──► end sample, partial records
```

`stop_mode` 只影响停止方式：

```text
graceful   当前 node 完成后停
immediate  观测到停止立即停
```

---

## 7.6 例子与代码

| 想了解 | 看 |
|---|---|
| 配置怎么写 | [1-config.md](1-config.md) |
| topology 怎么定义 | [2-topology.md](2-topology.md) |
| round 类关系 | [3-rounds.md](3-rounds.md) |
| round 如何执行 | [4-runtime.md](4-runtime.md) |
| round 结果怎么读 | [5-analysis-interface.md](5-analysis-interface.md) |

---

# 7.7 两轮完整运行：逐步拆解

> 这里用两轮缩短文件级演示；shipped 配置默认 3 轮。第 3 轮只是重复
> 同一套 boundary/backend 流程，7.7.8 给出完整三轮的文件记录。

这一节用 **num_rounds = 2** 解释当前实现的完整运行逻辑。

---

## 7.7.1 配置

```yaml
topology:
  stop_mode: "graceful"

  round:
    num_rounds: 2

    transition_controller:
      class: "masbs.topology.controllers:NoRoundEnvelopeFixedRoundsController"

      # 当前 Single topology 没有额外的跨轮 input port，
      # 因此这里不写虚构的 from/to。
      round_envelope_routes: []
```

当前 Single 的 graph：

```text
question → solver → answer
```

---

## 7.7.2 编译结果

```text
Topology(
  nodes = [question, solver, answer],
  edges = [edge_question_node_to_solver_node, edge_solver_node_to_answer_node],
  output_ports = [solver_node.output_answer_port],
  stop_mode = graceful,
  round = TopologyRoundConfiguration(
    num_rounds = 2,
    transition_controller = NoRoundEnvelopeFixedRoundsController(),
    round_envelope_routes = (),
  ),
)
```

注意：

```text
num_rounds = 2
不是 node 数量
不是 edge 数量
不是 MAF superstep 数量
```

---

## 7.7.3 两轮总体流程

```text
sample ID1
│
├── round_idx = 1
│   ├── RoundTransitionContext(round_idx=1, previous_cross_round_envelopes=())
│   ├── transition_controller.initial_round_transition(transition_context)
│   ├── RoundTransition(round_idx=1, envelopes=(), stop=False)
│   ├── cross_round_envelopes = {}
│   ├── MafWorkflowBackend(round_idx=1, cross_round_envelopes={})
│   ├── MAF workflow
│   │     question → solver → answer
│   ├── TopologyExecutionResult
│   ├── write rounds/001/round.json
│   ├── write rounds/001/round_transition.json
│   ├── outputs = flatten(node_outputs)
│   ├── _default_round_transition(topology, round_idx=2, outputs=outputs)
│   └── transition_controller.next_round_transition(transition_context, default_transition, outputs)
│         → RoundTransition(round_idx=2, envelopes=(), stop=False)
│
└── round_idx = 2
    ├── RoundTransitionContext(round_idx=2, previous_cross_round_envelopes=())
    ├── round_transition = round 1 boundary 的 pending_transition
    ├── cross_round_envelopes = {}
    ├── MafWorkflowBackend(round_idx=2, cross_round_envelopes={})
    ├── MAF workflow
    │     question → solver → answer
    ├── TopologyExecutionResult
    ├── write rounds/002/round.json
    ├── write rounds/002/round_transition.json
    └── round_idx == num_rounds → stop
```

---

## 7.7.3.1 变量说明

```text
pending_transition
  上一轮边界生成、下一轮才使用的 RoundTransition
  round 2 开始时它就是 round_transition

round_transition
  当前轮真正使用的 RoundTransition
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

## 7.7.4 Mermaid sequence

```mermaid
sequenceDiagram
    participant R as pipeline/runner.py
    participant C as RoundTransitionController
    participant B1 as Backend round 1
    participant M1 as MAF round 1
    participant Rec as Recorder
    participant B2 as Backend round 2
    participant M2 as MAF round 2

    R->>C: initial_round_transition(ctx1)
    C-->>R: RoundTransition(round_idx=1)
    R->>B1: create(round_idx=1, cross_round_envelopes={})
    B1->>M1: execute question→solver→answer
    M1-->>B1: node outputs
    B1-->>R: result round 1
    R->>Rec: rounds/001/*
    R->>C: next_round_transition(ctx1, default, outputs1)
    C-->>R: RoundTransition(round_idx=2)
    R->>B2: create(round_idx=2, cross_round_envelopes={})
    B2->>M2: execute question→solver→answer
    M2-->>B2: node outputs
    B2-->>R: result round 2
    R->>Rec: rounds/002/*
    Note over R: round_idx == num_rounds → stop
```

---

## 7.7.5 Round 1 和 Round 2 的区别

| 项目 | Round 1 | Round 2 |
|---|---|---|
| `round_idx` | 1 | 2 |
| `previous_cross_round_envelopes` | `()` | round 1 的 RoundEnvelope 元组 |
| transition 来源 | `initial_round_transition` | round 1 边界生成的 transition |
| backend `round_idx` | 1 | 2 |
| `cross_round_envelopes` | initial transition 的 envelopes | 上一轮 transition 的 envelopes |
| 是否执行 boundary transition | 是（结束后） | 否（num_rounds 已到） |
| 目录 | `rounds/001/` | `rounds/002/` |

---

## 7.7.6 第一轮结束时到底发生了什么

Round 1 结束：

```text
TopologyExecutionResult
  ├── node_outputs
  ├── final_outputs
  ├── model_calls
  └── status
```

runner 做：

```text
1. 写 rounds/001/round.json
2. 写 rounds/001/round_transition.json
3. outputs = flatten(result.node_outputs)
4. default_transition = _default_round_transition(
       topology, round_idx=round_idx + 1, outputs=outputs,
   )
5. next_transition = transition_controller.next_round_transition(
       ctx1,
       default_transition,
       outputs,
   )
6. previous_cross_round_envelopes = next_transition.envelopes
7. 写 rounds/001/round_exit_transition.json
8. 写 rounds/001/round_envelope_delivery.json
9. 进入 round 2
```

如果 `round_envelope_routes=()` 且 controller 不主动生成 round envelope：

```text
next_transition.envelopes = ()
previous_cross_round_envelopes = ()
round 2 的 cross_round_envelopes = {}
```

这就是：

```text
两轮执行，但没有跨轮信息传递
```

---

## 7.7.7 如果要在两轮之间传信息

前提：

```text
source 必须是已有 output port
target 必须是已有 input port
```

如果在 topology 中没有目标 input port：

```text
该 round route 非法
不能写进 round 配置
不能由 round 临时创建 port
```

示意：

```text
round 1
  solver_node.output_answer_port
        │
        │ round envelope
        ▼
round 2
  target.input_port   ← 必须是已有 port
```

在 round 2 中，round envelope 会以：

```python
cross_round_envelopes: tuple[RoundEnvelope, ...]
```

传给 backend。

executor 合并规则：

```text
target port 没有当前 edge envelope → 仍可进入 round-aware policy
target port 同时有 edge envelope 和 round envelope
    → merge_cross_round_envelopes(current, cross_round)
target port 不存在于该 node
    → 报错
```

重要边界：

```text
round envelope 不是“自动触发节点”
target node 仍然需要被某个 incoming edge 触发
```

---

## 7.7.8 三轮的文件记录

```text
samples/ID1/
├── topology.json
├── run.json
├── rounds/
│   ├── 001/
│   │   ├── round.json
│   │   ├── round_transition.json
│   │   ├── round_exit_transition.json
│   │   ├── round_envelope_delivery.json
│   │   └── nodes/
│   │       ├── question_node.json
│   │       ├── solver_node.json
│   │       └── answer_node.json
│   ├── 002/
│   │   ├── round.json
│   │   ├── round_transition.json
│   │   ├── round_exit_transition.json
│   │   ├── round_envelope_delivery.json
│   │   └── nodes/
│   │       ├── question_node.json
│   │       ├── solver_node.json
│   │       └── answer_node.json
│   └── 003/
│       ├── round.json
│       ├── round_transition.json
│       └── nodes/
│           ├── question_node.json
│           ├── solver_node.json
│           └── answer_node.json
├── analysis/
└── visualization/
```

round 1、2 completed：有 round_exit_transition / round_envelope_delivery；
round 3 是最后一轮：不产生 exit / delivery 文件。

---

## 7.7.9 失败和停止

```text
round 1 failed
  → 不创建 round 2 backend
  → sample failed
  → 保留 round 1 partial records

round 1 completed
  → transition_controller.next_round_transition
  → round 2

round 2 failed
  → sample failed
  → 不开始 round 3（本来也没有）

transition_controller.next_round_transition → stop=true
  → 不进入下一轮
```

`stop_mode` 和 round stop 不是一回事：

```text
topology.stop_mode      当前 round 内如何响应 stop
stop_after_this_round             是否继续 round 循环
```

---

## 7.7.10 总结

```text
num_rounds=2
= 两轮独立 MAF workflow
= round 1 执行 + 决策
= round 2 执行
= 第二轮结束即停止
```

如果 `round_envelope_routes=()` 且 controller 不生成 round envelope：

```text
两轮都执行相同 DAG
轮间没有信息传递
```

如果要跨轮：

```text
target 必须是 topology 中已存在的 input port
通过 transition_controller.round_envelope_routes 或 controller 代码生成 RoundEnvelope
RoundEnvelope 由 executor 交给该 input port 的 policy 合并
```

详细限制见：

- [3-rounds.md](3-rounds.md)
- [4-runtime.md](4-runtime.md)

---

# 7.8 当前 Single：三轮 hint，不新增 port

当前 [configs/GSM8K/single/qwen2.5-7b/topology.yml](../../configs/GSM8K/single/qwen2.5-7b/topology.yml)：

```yaml
round:
  num_rounds: 3

  transition_controller:
    class: "examples.single.round_transition_controllers:SingleAnswerBindingController"

    round_envelope_routes:
      - id: route_previous_answer
        from: solver_node.output_answer_port
        to:
          - solver_node.input_question_port
```

这里采用当前框架的分层：

```text
input port policy     只合并 question + hint 数据
SingleSolverNode      build_client_messages 里拼 hint、生成 prompt/messages
round controller      返回 RoundTransition（含 RoundEnvelope）
runner/executor       校验、注入、发送
```

hint 文案和答案提取类型都是示例代码中的固定常量：hint 在
`examples/single/nodes.py`，提取类型在 controller 的 `ANSWER_TYPE`。
`node_config` 只传 `agent_ref`，controller 没有额外配置。

solver 节点本身改成：

```yaml
- id: solver
  node_class: "examples.single.nodes:SingleSolverNode"
  node_config:
    agent_ref: Agent_Single
```

solver 仍然只有原来的 `input_question_port`，没有新增 port：

```yaml
input_ports:
  - id: input_question_port
    purpose: "question text; also merges previous-round answer hints"
    policy_class: "masbs.topology.port_policies:CrossRoundPayloadNodePortPolicy"
    policy_config: {}
    required: true
```

Round 2 的 `input_question_port` 同时收到：

```text
Envelope(question)                 当前 round edge
RoundEnvelope(previous answer=18)  上一 round port binding
```

框架通用 `CrossRoundPayloadNodePortPolicy` 在 input port 层只把它们变成：

```text
PayloadBatch(
  payloads = (
      Payload(content = question, metadata = {}),
      Payload(content = "18", metadata = {}),
  ),
)
```

然后 `SingleSolverNode.build_client_messages` 追加 hint，再调用继承的
`MafAgentNode` prompt 渲染逻辑：

```text
Question: ...
(hint: 之前计算的结果为 18)

Solve step by step and place the final answer in \boxed{}.
```

实际行为：

```text
Round 1:
  input_question_port: question
  prompt: Question ... (no hint)
  output: full answer
  controller: extract final answer, bind to next input_question_port

Round 2:
  input_question_port: question + (hint: 18)
  prompt: Question ... (hint: 18)
  output: full answer
  controller: extract final answer, bind to next input_question_port

Round 3:
  input_question_port: question + (hint: 18)
  prompt: Question ... (hint: 18)
```

关键点：

```text
没有新增 topology port
hint 数据合并发生在 input policy
prompt/messages 只在 SingleSolverNode.build_client_messages 中构造
round controller 仍按当前框架契约返回 RoundTransition(envelopes=...)
runner/executor 负责校验、注入和发送
```

代码：

- [examples/single/nodes.py](../../examples/single/nodes.py) — fixed hint template + `SingleSolverNode.build_client_messages`
- [masbs/topology/port_policies.py](../../masbs/topology/port_policies.py) — generic cross-round data merge
- [examples/single/round_transition_controllers.py](../../examples/single/round_transition_controllers.py) — round boundary
- [masbs/topology/execution/executors.py](../../masbs/topology/execution/executors.py) — envelope 创建/发送
- [masbs/topology/base.py](../../masbs/topology/base.py) — controller/port contracts


# 7.9 MMMU：图文输入

MMMU 是单选题数据集，`configs/MMMU/single/qwen3.5-4b/` 使用 lmbase 的实现（默认 3 轮）：

```text
lmbase.dataset.mmmu:MMMUDataset
  question
  question_images -> absolute paths
  options
  groundtruth (A/B/C/D...)
```

topology：

```text
RuntimeSampleSourceNode
  → Payload(content=question, data_refs=image refs)
  → SinglePayloadNodePortPolicy
  → prepare_node_input 校验 refs / 回填 size-time（不 load）→ PayloadBatch
  → MafAgentNode 构造 system message + user MafMessage(text Content + `additional_properties["masbs_payload"]` 中的 Payload)
  → VLM
```

`MafAgentNode` 无论走普通路径还是 `user_message` 路径，都只把文本放进
MafMessage.contents；完整 Payload 放进
`additional_properties["masbs_payload"]`，由 client/provider adapter 按需处理
图片/aux/latent。

当前配置使用本地权重：

```yaml
client:
  model_provider: hf_vlm
  model_name: "/media/flyvideo/sda2/VMAS/models/Qwen3.5_4b"
```

`agents.yml` 里保留了火山方舟 `ark_vlm` + Doubao Seed 2.0 Lite Vision 的
注释块；`hf_vlm` 会从 `additional_properties["masbs_payload"]` 中的 Payload 读取图片，内置 OpenAI-family
VLM client 也有 provider adapter，把媒体 materialize 成 API content parts。
其他自定义 API 仍需自己的 adapter。换过去需要 `.env` 中的
`ARK_API_KEY` / `ARK_BASE_URL`。MMMU 图片路径由 runner 归一化为绝对路径。

运行：

```bash
.venv/bin/python -m masbs.run \
  -c configs/MMMU/single/qwen3.5-4b/main.yml \
  --limit 1
```

实验输出目录：

```text
EXPERIMENT/mmmu/single/qwen3.5-4b/
```

另外四套对应 `EXPERIMENT/mmmu/{sequential,centralized,debate,dynamic}/qwen3.5-4b/`。


# 7.10 Sequential：角色流水线

[configs/GSM8K/sequential/qwen2.5-7b/](../../configs/GSM8K/sequential/qwen2.5-7b/) 是纯 YAML，
没有自定义类：

```text
question -> planner -> solver -> critic -> judger -> answer
```

六个节点、八条边，`num_rounds: 3`；每轮重复同一 DAG，不使用 round envelope。
每个下游节点有两个输入 port：原始 question + 上一阶段输出，都用
`SinglePayloadNodePortPolicy`，所以每个 port 恰好一条 Envelope。

`critic` 和 `judger` 之所以还要读原始 question，是为了不脱离题目打分。

运行：

```bash
.venv/bin/python -m masbs.run \
  -c configs/GSM8K/sequential/qwen2.5-7b/main.yml --limit 1
```

[configs/MMMU/sequential/qwen3.5-4b/](../../configs/MMMU/sequential/qwen3.5-4b/) 是同一张图，只换
问题端口的策略：`planner` / `solver` / `critic` / `judger` 的
`input_question_port` 改用 `SinglePayloadNodePortPolicy`，其余文本端口保持
`SinglePayloadNodePortPolicy`。`input_question_port` 必须声明在其它输入端口之前；无论按 agent 模板生成
单条消息，还是按 payload 生成多条消息，问题（含图）都排在最前。


# 7.11 Centralized：并行 worker + 汇总

[configs/GSM8K/centralized/qwen2.5-7b/](../../configs/GSM8K/centralized/qwen2.5-7b/) 同样是纯 YAML：

```text
question -> worker_1 --+
         -> worker_2 --+-> orchestrator -> answer
         -> worker_3 --+
```

三个 worker 各只有一个 `input_question_port`；orchestrator 有两个 port：
`input_question_port`（`SinglePayloadNodePortPolicy`）和 `input_solutions_port`
（`ConcatPayloadsNodePortPolicy`，按边声明顺序用空行拼接）。

三个 worker 共用同一条提示词，靠 `temperature` 区分（0.0 / 0.3 / 0.7）；
全部设为 0.0 就退化成三个相同的贪心答案。

运行：

```bash
.venv/bin/python -m masbs.run \
  -c configs/GSM8K/centralized/qwen2.5-7b/main.yml --limit 1
```

[configs/MMMU/centralized/qwen3.5-4b/](../../configs/MMMU/centralized/qwen3.5-4b/) 只把两个多模态入口
换成 `SinglePayloadNodePortPolicy`：三个 worker 的 `input_question_port` 和
orchestrator 的 `input_question_port`。orchestrator 的 `input_solutions_port` 仍是
`ConcatPayloadsNodePortPolicy`——worker 的回答是纯文本，该策略按边声明顺序
拼接 content 并保留 DataRefs。


# 7.12 Debate：多轮互相看答案

[configs/GSM8K/debate/qwen2.5-7b/](../../configs/GSM8K/debate/qwen2.5-7b/) 用两个自定义类绕开
静态配置的两条限制：

```text
question -> debater_1 --+
         -> debater_2 --+-> vote -> (output_ports)
         -> debater_3 --+
```

第 0 轮各自独立回答；第 1 轮起每个 debater 收到其余 debater 的上一轮答案。

两条限制：

```text
_build_round 要求 targets 在 routes 之间唯一
  -> 无法用静态 round_envelope_routes 表达“多对一”广播
  -> DebatePeerBroadcastController 用代码构造 RoundEnvelope

MafAgentNode 只有一个输出 port，debater 也只保留一个 input port
  -> DebateRoundInputPolicy 只合并 question + peer Payload（不渲染 prompt）
  -> DebateNode.build_client_messages 按“有没有 peer 数据”选择 round prompt
  -> 不新增 peer 输入 port
```

投票用共享的 `VoteNode`，是非 LLM 聚合：`PayloadSinkNode` 没有输出 port，
而 `topology.output_ports` 只能指向节点真正 emit 的 port，所以需要一个带输出
port 的终止节点。

运行（`num_rounds: 3`，即 3 轮 × 3 个 debater = 9 次调用）：

```bash
.venv/bin/python -m masbs.run \
  -c configs/GSM8K/debate/qwen2.5-7b/main.yml --limit 1
```

[configs/MMMU/debate/qwen3.5-4b/](../../configs/MMMU/debate/qwen3.5-4b/) 复用同一个
`DebateRoundInputPolicy`，只通过 `node_config` 换掉两个提示词引用：

```yaml
node_config:
  agent_ref: Agent_Debater_1
  init_prompt_ref: "masbs.prompts.mmmu:MMMU_DEBATE_INIT_USER"
  round_prompt_ref: "masbs.prompts.mmmu:MMMU_DEBATE_ROUND_USER"
```

`DebateRoundInputPolicy` 只把 question 和 peer 文本合入 Payload/metadata；
`DebateNode.build_client_messages` 渲染 round prompt。question Payload 的
`data_refs` 原样保留，所以第 1 轮起仍是“同一批图片索引 + peer-aware 文本”。
`vote_node.input_question_port` 用 `SinglePayloadNodePortPolicy`：投票节点只读题面和
`sample_info`，不读取 DataRefs，因此图片不会被加载，也不会影响投票。
不传 `policy_config` 时默认指向 GSM8K 的两个变量。


# 7.13 Dynamic：按样本改活跃边

[configs/GSM8K/dynamic/qwen2.5-7b/](../../configs/GSM8K/dynamic/qwen2.5-7b/) 是唯一设置
`topology.topology_controller` 的例子：

```text
question -> worker_1 --+
         -> worker_2 --+-> vote -> (output_ports)
         -> worker_3 --+
```

图不变，变的是每个样本的活跃边集合。`AdaptiveWorkerSelectionController`
在**每个节点执行后**被问一次，只门控 `worker_* -> vote` 这三条边：

```text
题目词数 -> budget(1..3)，rank 超出的 worker 不参与投票
答案是否可抽取由 VoteNode 在聚合时处理；controller 不读取/解析模型输出
```

关键边界：controller 只能控制**投递**，不能控制节点调度。

```text
被跳过的边仍然满足 target 的 fan-in barrier
源节点这时已经执行过了
所以“动态”的含义是“哪些算完的答案进入投票”，不是“哪些 worker 不运行”
```

被跳过的投递记在该 node 记录的 `outgoing_edges[].active=false`（以及 round/run 的 skipped 计数）里，所以每个样本的实际拓扑可逐项核对：

```text
worker_1 -> [('edge_worker_1_node_to_vote_node', True)]
worker_2 -> [('edge_worker_2_node_to_vote_node', True)]
worker_3 -> [('edge_worker_3_node_to_vote_node', False)]
```

`input_candidates_port` 刻意设成 `required: false`：controller 允许把所有候选都丢掉，
`VoteNode` 会输出空 payload（算错），而不是让整次运行失败。

运行：

```bash
.venv/bin/python -m masbs.run \
  -c configs/GSM8K/dynamic/qwen2.5-7b/main.yml --limit 1
```

[configs/MMMU/dynamic/qwen3.5-4b/](../../configs/MMMU/dynamic/qwen3.5-4b/) 把三个 worker 的
`input_question_port` 换成 `SinglePayloadNodePortPolicy`；`vote` 的
`input_candidates_port` 仍是 `ListPayloadsNodePortPolicy`（候选是纯文本），
`vote_node.input_question_port` 则用 `SinglePayloadNodePortPolicy`：投票只读题面与
`sample_info`，图片 DataRef 不会被 load。
MMMU 的预算参数有两处与 GSM8K 不同，因为题面长度在这里不是可靠的难度代理：
难度在图像和学科知识，不在措辞。两句合起来读就是规则本身：
`min(3, 2 + ⌊words/60⌋)`，即“至少 2 票，60 词起给 3 票”。

```text
min_workers: 2       单票的 vote 等于直通，看不出分歧，投票机制空转；
                     900 条 validation 全量实测：58% 投 2 票、42% 投 3 票、
                     没有样本落到 1 票
words_per_worker: 60 每 60 词多买一个候选，所以 60 就是 2 票/3 票的分界；
                     选择题中位 54 词、开放题中位 43 词（没有选项块，天然更短）
```

公式是 `min(worker 数, min_workers + ⌊words / words_per_worker⌋)`，
所以配置里的数字直接就是决策里的断点，不需要 “1 + …” 的换算。

五个例子在 GSM8K 上的提示词放在
[masbs/prompts/gsm8k.py](../../masbs/prompts/gsm8k.py)，MMMU 的放在
[masbs/prompts/mmmu.py](../../masbs/prompts/mmmu.py)：它们是 `base.py` 角色模板
的薄封装（`{identifier}` 换成选项字母对应的 `\boxed{}`），放在一起才能一眼
看出改的是哪条。提示词引用和 `policy_class` / `controller_class` 一样走
`importlib`，示例目录名现在都是合法标识符（`examples/debate/` →
`examples.debate`），所以也可以直接指过去。

---

# 7.11 新增 example / 方法时的文件结构

新增一个 example 时，先确定**哪一层**需要自定义，不要把所有逻辑塞进一个 CLI 包装文件。

```text
examples/<method>/
├── __init__.py                        method map / topology pattern / run + storage docs
├── base.py                            optional shared constants/helper types
├── nodes.py                           optional Node subclasses (prompt/messages, business logic)
├── node_port_policies.py              optional input port policies (data merge/prepare)
├── output_port_policies.py            optional output port policies (payload transform)
├── topology_controllers.py            optional intra-round active-edge/stop policy
└── round_transition_controllers.py    optional cross-round policy
```

## 7.11.1 每一层负责什么

| 层 | 负责 | 不负责 |
|---|---|---|
| YAML `topology.yml` | graph、ports、edges、round count、routes、policy/controller class paths | Python 算法实现 |
| `Node` / `MafAgentNode` | `Node.run` 业务计算；`Node.build_client_messages` 是基础消息契约；`MafAgentNode` 提供 native-MAF 实现 | Envelope 路由、round 控制 |
| `NodeInputPortPolicy` | Envelope/RoundEnvelope → PayloadBatch；数据合并/prepare | prompt 文案、model 调用、round 控制 |
| `NodeOutputPortPolicy` | Payload → Payload；答案提取、字段规范化 | prompt、round 控制、发送 |
| `TopologyController` | intra-round active edges / stop | 创建 port、发送消息 |
| `RoundTransitionController` | round 边界：stop、RoundTransition.envelopes | 直接发送、调用模型 |
| `masbs.run` | CLI 入口 | 方法算法本体 |

## 7.11.2 Prompt 内容和 message 适配放在哪里

```text
prompt 内容（sys_message / user_message）   agents.yml（agent config）
PayloadBatch -> MafMessage 适配             MafAgentNode.build_client_messages
```

逻辑上 prompt/message 构造属于 agent；但 MASBS 直接使用 native
`agent_framework.Agent`，不 wrapper，而 native Agent 只接受 `MafMessage[]`。
因此由 `MafAgentNode` 承担机械转换。prompt 内容不写在 node 或 edge 的代码里。

```text
❌ 不要放在 NodeInputPortPolicy.merge_*
❌ 不要放在 EdgeEnvelopeTransform
✅ 放在 agent config + MafAgentNode.build_client_messages
```

input policy 看到的是 index-only PayloadBatch；edge 只处理 Envelope 传输。
需要修改 prompt 时，优先修改 agent config；只有需要改变消息分组/批处理时才继承
`MafAgentNode` 并覆盖 `build_client_messages`。

当前例外：Debate 的 round-aware port policy 仍负责轮次 prompt 渲染，这是已有
示例的历史实现，后续可按同样的 `build_client_messages` 模式迁移；新 example 不应
再照搬这个例外。Single 已迁移到 `SingleSolverNode.build_client_messages`。

## 7.11.3 RoundTransitionController 当前契约

当前框架约定：

```text
RoundTransitionController
    initial_round_transition 默认返回空 envelopes
    next_round_transition 构造 RoundTransition(envelopes=..., stop=..., reason=...)
    只共享 masbs_config；round/topology/outputs 都是调用参数
    不直接发送
    不修改 topology
    不创建 port
        │
        ▼
DefaultRoundBoundary
    validate / serialize
        │
        ▼
pipeline.runner
    inject next round
        │
        ▼
executor / dispatcher
    actually send
```

所以 controller 里出现 `RoundEnvelope(...)` 是允许的：它是在描述下一轮跨边界
要传什么，不是在发送。真正发送由 executor/dispatcher 完成。
需要多轮 hint、答案提取、peer broadcast 时，优先在 controller 中集中实现，
不要偷偷把发送塞进 port policy。

如果只是需要“当前 payload + 上一轮 Payload 内容/refs”，直接使用框架通用：

```text
masbs.topology.port_policies:CrossRoundPayloadNodePortPolicy
```

它把内容写入 metadata，不生成 prompt；prompt 仍由 MafAgentNode.build_client_messages 负责。

## 7.11.4 新增方法检查清单

```text
[ ] __init__.py 写清 topology pattern、文件职责、运行方式和结果存储
[ ] topology.yml 显式声明 node/port/edge/round/routes
[ ] prompt/messages 在 MafAgentNode.build_client_messages 或 MafAgentNode 子类
[ ] input policy 只做 payload 合并/prepare
[ ] output policy 只做 payload 转换
[ ] round controller 只返回 RoundTransition，不直接发送
[ ] 方法类有单元测试（至少覆盖 policy/node/controller）
[ ] docs/structure/7-examples.md 增加该 example 的行为说明
```

## 7.11.5 参考实现

- Single：output policy 提取答案到 Payload.metadata，controller 只负责
  `RoundEnvelope`；input policy 只传 hint Payload。
- Debate：input policy 只合并 question/peer 数据；DebateNode 负责 prompt；
  controller 负责 peer broadcast。
- Dynamic：topology controller 只按题面 budget gate active edges；vote node 负责聚合和答案有效性。

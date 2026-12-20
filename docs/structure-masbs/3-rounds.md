# 3 · Rounds

round 是 **runner 层** 的循环，不是 MAF 图内部的 back-edge。

```text
sample
  └── round 1 → MafWorkflowBackend → MAF Workflow
  └── round 2 → MafWorkflowBackend → MAF Workflow
  └── round 3 → MafWorkflowBackend → MAF Workflow
```

每一轮复用同一张静态 `Topology`，但每轮是独立的 MAF Workflow。

---

## 3.1 round 与 MAF 的边界

```text
pipeline/runner.py
  for round_idx in 1..num_rounds:
      transition = controller / pending transition
      backend = MafWorkflowBackend(
          topology,
          round_idx=round_idx,
          cross_round_envelopes=transition.envelopes,
      )
      result = await backend.run(runtime)
      outputs = flatten(result.node_outputs)
      transition_for_next = controller.next_round_transition(transition_context, default, outputs)
```

- `RoundEnvelope` **不进入 MAF edge 图**，不是 topology edge；
- round 之间没有 MAF 内的自动 back-edge；
- 跨轮信息只能通过 `RoundEnvelope` 显式注入下一轮已有 input port；
- 目标 node 仍然需要当前 round 的 incoming edge 才会被 MAF 调度。

---

## 3.2 对象关系

```text
Topology
├── nodes / edges / output_ports
├── controller: TopologyController | None
└── round: TopologyRoundConfiguration
      ├── num_rounds
      ├── transition_controller: RoundTransitionController
      └── round_envelope_routes: RoundEnvelopeRoute[]
```

`RoundEnvelopeRoute`：

```text
envelope_id
source: NodePortAddress       # 某个已有 output port
targets: NodePortAddress[]    # 下一轮已有 input port
```

`RoundEnvelope`：

```text
envelope_id
source: NodePortAddress       # 某个已有 output port
target: NodePortAddress       # 下一轮已有 input port
payload: Payload      # index-only：content + metadata + DataRefs
```

重点：

```text
RoundEnvelope.payload = Payload
```

Payload 只携带索引，不携带真实 bytes/tensor；下一轮 input port 的
`prepare_node_input()` 只校验 refs 并回填 size/time，真实数据仍按需加载。

### 为什么不创建新 port

```text
RoundEnvelopeRoute.targets / RoundEnvelope.target
  必须指向 topology.nodes 中已经存在的 input port
```

round 配置不创建 port，也不允许持有专用的“previous answer port”。
跨轮接收方复用已有 input port，并用 round-aware input policy 合并。

---

## 3.3 两种 Envelope

| 类型 | 范围 | 含义 |
|---|---|---|
| `Envelope` | 当前 round 内 | edge 从 source output port 送到 target input port |
| `RoundEnvelope` | round 之间 | 上一轮 output port → 下一轮已有 input port + `Payload` |

`RoundEnvelope` **不是** topology edge，不进入 MAF edge 图。

---

## 3.4 `RoundTransition`

`RoundTransition` 是 controller 的标准化输出，不是 Node 输入，不是拓扑 Envelope。

```python
RoundTransition(
    round_idx=2,
    envelopes=(
        RoundEnvelope(
            envelope_id="route_previous_answer",
            source=NodePortAddress("solver", "output_answer_port"),
            target=NodePortAddress("solver", "input_question_port"),
            payload=Payload(
                "18",
                metadata={"answer_type": "math"},
            ),
        ),
    ),
    stop_after_this_round=False,
    reason="previous answer hint",
)
```

字段：

```text
round_idx                 目标轮；initial 为 1，boundary 为下一轮
envelopes                 零条或多条 RoundEnvelope
stop_after_this_round     是否停止 round 循环
reason                    结构化原因
```

关系：

```text
RoundTransition
  └── envelopes: RoundEnvelope[]
        └── payload: Payload
```

多个 source/target 是允许的：

```text
一个 source → 多个 target
多个 source → 一个 target
多个 source → 多个 target
```

每一条都是独立的 `RoundEnvelope`；同一个 target port 收到多条时，
由该 port 的 `NodeInputPortPolicy.merge_cross_round_envelopes(...)` 合并。

---

## 3.5 `RoundTransitionContext`

controller 的只读输入：

```text
topology
sample
runtime
round_idx
num_rounds
previous_cross_round_envelopes: tuple[RoundEnvelope, ...]
data_store: DataStore | None
seed: int | None
```

`previous_cross_round_envelopes` 是本轮开始时从上一轮注入本轮的 envelope 列表；
round 1 为 `()`。`data_store` 与 backend 使用同一轮的 store；`derive_seed(purpose)`
从 run seed、round_idx 和 purpose 派生 63-bit 确定性种子。

controller 可以查看上一轮数据，但不能修改 topology 或创建 port。

---

## 3.6 `RoundTransitionController`

```text
initial_round_transition(transition_context) -> RoundTransition
next_round_transition(transition_context, default_transition, outputs) -> RoundTransition
```

职责：

```text
决定本轮开始/结束后生成哪些 RoundEnvelope
决定 stop
给出 reason
```

不负责：

```text
创建 port
修改 node 输入接口
直接把内容塞进 prompt
```

基类默认：

```text
RoundTransitionController.initial_round_transition
  → round 1 注入空 envelopes

RoundTransitionController.final_round_transition
  → 最后一轮 stop，注入空 envelopes
```

默认实现：

```text
NoRoundEnvelopeFixedRoundsController
  → 不生成自己的 RoundEnvelope
  → 固定执行 num_rounds
  → next_round_transition 返回 default_transition
```

成员边界：

```text
masbs_config      compiler 注入的完整配置；唯一共享字段
topology / sample / runtime / round_idx / num_rounds
                  RoundTransitionContext 每次调用传入
default_transition / outputs
                  next_round_transition 参数
方法配置         子类构造参数
```

controller 实例会被跨 sample、跨 round 复用，不应保存每轮/每样本状态。

### 3.6.1 round 1 与 round 边界

- **round 1 之前**调用 `initial_round_transition(transition_context)`；默认返回空 envelopes；
- **round N 完成后**运行 `_default_round_transition(...)`，再交给
  `next_round_transition(transition_context, default, outputs)`；
- `round_envelope_routes` 是 **default transition 的静态模板**：
  按当前 round 的 source output 为每个 target 建立 `RoundEnvelope`；
  它不是“只对 round 1 生效”的注入配置；
- controller 可以修改、替换或丢弃 default transition；
- 返回的 transition 在下一轮开始前被验证、记录并注入。

### 3.6.2 当前设计边界：controller 构造，runner/executor 投递

当前框架是**有意**让 controller 返回完整的 `RoundTransition`：

```text
controller
    构造 RoundTransition.envelopes（可以提取答案、改写 payload、广播）
    决定 stop_after_this_round / reason
        │
        ▼
DefaultRoundBoundary
    校验 target/source/round_idx/重复 pair
    序列化 round_transition.json
        │
        ▼
pipeline.runner
    把 envelopes 注入下一轮
        │
        ▼
executor / dispatcher
    真正发送 envelope
```

因此：

```text
controller      = round policy + cross-round payload 描述
runner/boundary = 校验、记录、注入
executor        = 发送
```

controller **不直接发送**，但当前契约允许它构造 `RoundEnvelope`。
这是当前设计，不是“controller 偷偷发送”。修改这个契约属于框架级
API 变更，需要同步所有 controller、round-boundary 测试和 examples。

### 3.6.3 prompt 内容属于 agent，message 适配在 MafAgentNode

```text
agents.yml              sys_message / user_message
                        prompt 内容的唯一来源

Node.build_client_messages
                        base contract: Node -> MafMessage list
MafAgentNode.build_client_messages
                        native MAF Agent 的消息适配实现

NodeInputPortPolicy     Envelope/RoundEnvelope -> PayloadBatch
                        只做数据合并/转换，不写 prompt 文案

RoundTransitionController
                        只决定 round 边界和 RoundEnvelope
                        不直接拼 prompt
```

逻辑上 prompt 渲染属于 agent；但 MASBS 直接返回 native
`agent_framework.Agent`，不 wrapper 它，而 native Agent 只接受
`MafMessage[]`。因此 `MafAgentNode` 承担 PayloadBatch -> MafMessage 的机械适配，
prompt 内容仍只来自 agent config。edge 不出现 prompt。

方法需要“上一轮答案 hint”时，应：

```text
input policy -> PayloadBatch(current question, *cross-round hints)
MafAgentNode subclass -> build_client_messages 读取 batch[0]/batch[1:] 适配消息
```

而不是在 input policy 或 edge transform 里拼最终 prompt。

---

## 3.7 运行时数据流

```text
Round 1
  initial_round_transition(transition_context)
        │
        ▼
  RoundTransition(round_idx=1, envelopes=...)
        │
        ▼
  MafWorkflowBackend(cross_round_envelopes=rt.envelopes)
        │
        ▼
  result = backend.run(...)
        │
        ▼
  outputs = flatten(result.node_outputs)
        │
        ▼
  _default_round_transition(
      topology.round.round_envelope_routes,
      outputs,
  )
        │
        ▼
  controller.next_round_transition(transition_context, default_transition, outputs)
        │
        ▼
  RoundTransition(final, round_idx=2)
        ├── stop=true  → sample 结束
        └── stop=false → RoundEnvelope[] → Round 2
```

下一轮注入：

```text
MafWorkflowBackend(cross_round_envelopes=RoundEnvelope[])
        │
        ▼
MafNodeExecutor._build_inputs()
        │
        ▼
target input port:
  current-round Envelope[]      来自本轮 edge
  + RoundEnvelope[]             来自上一轮 transition
        │
        ▼
NodeInputPortPolicy:
    no cross-round -> merge_current_round_envelopes(...)
    with cross-round -> merge_cross_round_envelopes(...)
        │
        ▼
PayloadBatch（index-only）
        │
        ├─ recorder.record_node_inputs(PayloadBatch)
        │
        ▼
port.prepare_node_input(...)
  遍历 batch.payloads 校验 DataRefs + 回填 size/time（不读取数据）
        │
        ▼
PayloadBatch
        │
        ▼
Node.run({port: PayloadBatch})
```

### 同一 port 的合并

`NodeInputPortPolicy` 有两个独立入口，由 executor 根据是否存在
`RoundEnvelope` 选择，不存在默认委托：

```text
merge_current_round_envelopes(envelopes)
    只有当前 round Envelope
    -> PayloadBatch

merge_cross_round_envelopes(current_envelopes, cross_round_envelopes)
    当前 round Envelope + 上一轮 RoundEnvelope
    -> PayloadBatch
```

普通 policy 只实现 current-round 入口，且
`accepts_cross_round_envelopes = False`。需要跨轮输入的 input port 必须显式
设置该 flag，并在 `merge_cross_round_envelopes` 中决定如何合并；否则
Topology/backend/transition 校验会报错。

---

## 3.8 存储

```text
rounds/<idx>/
├── round.json
├── round_transition.json          # 进入本轮的 transition
├── round_exit_transition.json     # completed 非最终轮的 exit transition
├── round_envelope_delivery.json    # completed 非最终轮的 RoundEnvelope 列表
└── nodes/*.json
```

`round_transition.json` 结构：

```json
{
  "schema_version": 8,
  "round_idx": 2,
  "stop_after_this_round": false,
  "reason": "...",
  "envelopes": [
    {
      "envelope_id": "route_previous_answer",
      "source": "solver_node.output_answer_port",
      "target": "solver_node.input_question_port",
      "payload": {
        "content": "18",
        "metadata": {},
        "data_refs": []
      }
    }
  ]
}
```

存储键与内存类型一一对应：

```text
JSON                 内存类型
envelopes       ↔    RoundTransition.envelopes
envelope_id     ↔    RoundEnvelope.envelope_id
payload         ↔    Payload
```

为什么不再叫 `messages`：

```text
round 间传递的对象在框架里叫 RoundEnvelope，不是 message。
message 是早期 transport/message 模型的旧名字；
存储名与内存名一致，读代码和读 JSON 时不需要再做一层翻译。
```

没有第二套旧 schema；读取端也只接受 canonical `envelopes`。

---

## 3.9 Single 示例

Single 不新增 port。它使用：

```yaml
solver_node.input_question_port:
  policy_class: "masbs.topology.port_policies:CrossRoundPayloadNodePortPolicy"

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

Round 2 的 `solver_node.input_question_port` 同时收到：

```text
Envelope       question             当前 round edge
RoundEnvelope  previous answer      上一 round 的 Payload
```

通用 `CrossRoundPayloadNodePortPolicy` 返回 PayloadBatch：第一项是当前
Payload，后续项是跨轮 Payload。`SingleSolverNode.build_client_messages`
读取 `batch.payloads[0]` 作为 question、`batch.payloads[1:]` 作为 hints，
渲染成一个 prompt：

```text
Question: ...
(hint: 之前计算的结果为 18)
```

`SingleSolverNode` 继承 `MafAgentNode`，只覆盖 `build_client_messages`；模型调用、
记录、空响应校验仍由基类完成。prompt 不写在 input port policy 里。

---

## 3.10 Debate 示例

Debate 不能用静态 `round_envelope_routes` 表达“每个 debater 收到其余
所有 debater 的答案”，因为静态 routes 的 target port 必须跨 routes 唯一。
所以它用 `DebatePeerBroadcastController`：

```text
round N:
  debater_i.output_answer_port
        │
        ▼
  controller 为每个 debater_j (j != i) 生成
  RoundEnvelope(source=debater_i.output_answer_port,
                target=debater_j.input_question_port,
                payload=debater_i 的 Payload)
        │
        ▼
  round N+1 的 DebateRoundInputPolicy.merge_cross_round_envelopes(...)
  只合并 question + peer Payload；DebateNode 渲染 peer-aware prompt
```

这仍然不创建 port：每个 debater 复用同一组已有 input port。

---

## 3.11 当前边界

```text
1. round 是 runner 层循环，不是 MAF 图内 back-edge。
2. RoundEnvelope 不会自动触发目标 node；目标 node 仍需要 current-round incoming edge。
3. active edge 的切换属于每轮内部的 TopologyController；RoundTransition 不携带
   active-edge set。
4. RoundEnvelope 只能引用已有 node ports，不允许创建 port。
5. 同一个 target port 收到多条 RoundEnvelope 时，必须显式配置 round-aware
   policy；Topology 构造、backend 构造和 pipeline transition 校验都会拒绝
   非 round-aware 的 target policy。
6. RoundEnvelope.payload 是 index-only Payload；跨轮只保存 DataRef 索引，不保存真实数据。
7. transition controller 通过 `RoundTransitionContext.data_store` 读取同一轮的
   store，并可用 `seed` / `derive_seed(purpose)` 做确定性跨轮操作；复杂跨轮
   写盘仍应由节点或 controller 显式完成。
```

---

## 3.12 类图

```mermaid
classDiagram
    class Topology {
      nodes
      edges
      output_ports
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
    class RoundEnvelope {
      envelope_id
      source
      target
      payload
    }
    class Payload
    class RoundTransition {
      round_idx
      envelopes
      stop_after_this_round
      reason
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
    class RoundTransitionController {
      initial_round_transition(transition_context)
      next_round_transition(transition_context, default, outputs)
    }

    Topology --> TopologyRoundConfiguration
    TopologyRoundConfiguration --> RoundTransitionController
    TopologyRoundConfiguration --> RoundEnvelopeRoute
    RoundTransitionController --> RoundTransition
    RoundTransition --> RoundEnvelope
    RoundEnvelope --> Payload
    RoundTransitionContext --> Topology
```

# 2 · Topology

`Topology` 是**一个 round 内部的静态执行图**。

代码：

- 类型：[masbs/topology/base.py](../../masbs/topology/base.py)
- 编译：[masbs/config.py](../../masbs/config.py)
- 执行：[masbs/topology/execution/backend.py](../../masbs/topology/execution/backend.py)

---

## 2.1 组成

```text
Topology
├── id
├── name
├── nodes
├── edges
├── controller: TopologyController | None
├── output_ports
├── stop_mode: "graceful" | "immediate"
└── round: TopologyRoundConfiguration
```

`TopologyController` 和 `RoundTransitionController` 是两层：

```text
TopologyController
  负责 round 内动态边 active/skip + 当前 round 提前 stop

RoundTransitionController
  负责 round 间 round envelope / 下一轮 stop
```

不要混用。

---

## 2.2 Node 和 Port

每个 node 必须显式声明：

```yaml
input_ports:
  - id: input_question_port
    purpose: ...
    policy_class: ...
    policy_config: {}
    required: true
output_ports:
  - id: output_answer_port
    purpose: ...
    envelope_kind: assistant
    policy_class: ...
    policy_config: {}
```

port id 是 node-local：

```text
input_question_port 在 solver 下
input_answer_port 在 answer 下
```

引用必须写：

```text
solver_node.input_question_port
answer_node.input_answer_port
```

不能写裸 `input_question_port`。

`NodePortAddress`：

- [masbs/topology/base.py](../../masbs/topology/base.py)

### 2.2.1 Node / Port / MAF 映射

```text
Port 属于 Node
Node 属于 Topology
Topology 编译成 MAF Workflow 时，Node 变成 Executor
Port 不会变成任何 MAF 对象
Port 只作为 Node 接口和 batch 内部的路由信息存在
```

逻辑层：

```text
Node
  ├── input_ports
  └── output_ports
```

执行层：

```text
MASBS Node  → MAF Executor
MASBS Port  → 不是 MAF 对象
MASBS Edge  → MAF Executor 之间 edge + batch delivery
```

例如：

```text
A.output_1 ── e1 ──▶ B.input_1
A.output_2 ── e2 ──▶ B.input_2
```

在 MAF 中只对应：

```text
A Executor ── one MAF edge ──▶ B Executor
```

port 的差异由 batch 携带：

```text
MafWorkflowBatch(
  deliveries=[
    MafWorkflowEnvelope(target_port="input_1", edge_id="e1", ...),
    MafWorkflowEnvelope(target_port="input_2", edge_id="e2", ...),
  ]
)
```

B 的 executor 按 `target_port` 分组，再调用对应 input port policy，最后只执行一次 `B.run()`。

因此：

```text
一个 Node 一次执行
多个 port 是这个 Node 的多个输入/输出字段
Port 不是独立执行单元
```

### 2.2.2 Payload

Envelope 携带一个 **Payload**：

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

示例：

```text
Payload(
  content="请分析这张图",
  metadata={},
  data_refs=(
    DataRef(
      id="IMAGE-1--1",
      uri="/abs/path/chart.png",
      kind="image",
      media_type="image/png",
      name="chart.png",
      size_bytes=12345,
    ),
    DataRef(
      id="IMAGE-1--zv",
      uri="/abs/path/zv.pt",
      kind="latent",
    ),
  ),
)
```

- `content`：内联主数据（文本/结构化，可空）；
- `data_refs`：外部数据索引；`kind` 区分 image/audio/latent/...；
- `uri` 统一表示数据位置；`size_bytes` / `stored_at` / `sha256` 是统计字段；
- DataRef 只带索引；真实数据由 consumer 按需加载；
- Payload 内 DataRef id 必须唯一。

---

### 2.2.3 PayloadBatch

同一个 input port 的多个 Payload 在输入侧组成一个 batch：

```python
@dataclass(frozen=True)
class PayloadBatch:
    payloads: tuple[Payload, ...]
```

```text
merge_current_round_envelopes()    Envelope[] -> PayloadBatch
merge_cross_round_envelopes()      Envelope[] + RoundEnvelope[] -> PayloadBatch
prepare_node_input                 PayloadBatch -> PayloadBatch
Node.run() 输入                    Mapping[port_id, PayloadBatch]
Node.run() 输出                    Mapping[port_id, Payload]
```

每个 input port 对应一个 `PayloadBatch`；一个 batch 内可以有一个或多个
Payload。`Node.run` 和 `MafAgentNode.build_client_messages` 自己决定如何使用 batch。

---

### 2.2.4 Envelope 字段

```python
@dataclass(frozen=True)
class Envelope:
    envelope_id: str
    payload: Payload
    kind: str
    source: NodePortAddress | None
    target: NodePortAddress | None
    edge_id: str | None
    metadata: Mapping[str, Any]
```

- `envelope_id`：一次具体投递的唯一 id；
  executor 生成，格式为 `r<round>:out:<node>.<port>`（输出端口基准 id）
  或 `r<round>:e<edge_index>:<source>-><target>`（edge 投递 id）；
- `source/target/edge_id`：来源、目标、edge；
- `kind`：输出端口的 `envelope_kind`；
- `payload`：该次投递携带的 Payload。

### 2.2.5 prepare_node_input 的位置

```text
Envelope                 传输层
Port                     Node 的接口
Input port policy        merge_current_round_envelopes /
                         merge_cross_round_envelopes + prepare_node_input
Node.run                 业务执行
```

`prepare_node_input` 属于 input port policy：

```text
这个 port 如何把 merge 后的 PayloadBatch
校验成 Node 可消费的 PayloadBatch
```

默认实现只做：

```text
遍历 batch.payloads
检查每个 DataRef 是否存在
回填 size_bytes / stored_at
不加载 bytes/tensor
```

它发生在 executor 内、`Node.run` 之前。Node 不需要知道：

```text
消息从哪条 edge 来
传输格式是什么
```

真正的数据读取发生在 Node/Client 消费点：

```python
payload = batch.payloads[0]
ref = payload.data_refs[0]
data = node_context.data_store.load_data(ref)
```

输出侧：

```text
Node.run -> Payload
  -> output policy.process_payload (optional)
  -> Envelope(envelope_id=..., payload=Payload)

Node 生成新数据：
  bytes -> node_context.data_store.write_data(...)
        -> DataRef
        -> Payload(data_refs=(ref,))
```

source node 输出已经存在的 refs，不做任何写盘。

---

### 2.2.6 envelope_kind

`output_ports[].envelope_kind` 是必填字符串，声明**这个端口产出的内容是
哪一类**。端口发出 Envelope 时，这个值被写入 `Envelope.kind`：

```yaml
output_ports:
  - id: output_answer_port
    purpose: "solver answer"
    envelope_kind: assistant
```

它在数据流中的位置：

```text
Node.run          Mapping[port, PayloadBatch] -> Mapping[port, Payload]
output policy     Payload -> Payload   可选后处理
output port wrap  Payload + envelope_kind -> Envelope(envelope_id, payload, kind, source=this port)
```

当前取值：

```text
所有输出端口统一写 assistant
它只是一个字符串标签，不区分节点类型（节点类型看 node_class）
```

它**不是枚举**。`config.py` 只校验非空字符串，写 `data`、`user`、`tool`
同样能通过编译；项目当前所有输出端口统一写 `assistant`。

记录位置：

```text
topology.json               nodes[].output_ports[].envelope_kind   端口契约
rounds/<idx>/nodes/*.json   outputs.<port_id>.kind                 每条 Envelope
```

它不做什么：

```text
不是聊天消息的 role
  下游 agent 由 MafAgentNode.build_client_messages 构造 system + user MafMessage，与本字段无关
不改变 payload
  只做标签，内容原样传递
不参与行为分支
  没有任何代码读取它来决定执行路径，只用于来源记录和事后阅读
```

为什么要显式声明而不是自动推导：

```text
项目规则禁止隐式默认（不猜端口、不猜 agent、不猜 model）
每个输出端口自己声明，编译期就能发现漏写或写错的端口
```

对应实现：

- 端口字段：[masbs/topology/base.py](../../masbs/topology/base.py) `NodeOutputPort.envelope_kind`
- 编译校验：[masbs/config.py](../../masbs/config.py) `_build_output_port`
- 打包点：[masbs/topology/execution/executors.py](../../masbs/topology/execution/executors.py)
- 落盘：[masbs/topology/execution/recorder.py](../../masbs/topology/execution/recorder.py)

---

## 2.3 Edge

edge 只属于 round 内：

```yaml
edges:
  - source_port: question_node.output_question_port
    target_port: solver_node.input_question_port
    edge_id: edge_question_node_to_solver_node
    envelope_transforms: []
```

`Topology.edges` 必须是 DAG。

round feedback 不放进 `Topology.edges`。当前实现由 runner 在 round 层做循环，而不是把 `round_boundary -> round_start` 塞进 DAG。

### 2.3.1 EdgeEnvelopeTransform 的职责

edge 只负责**一条当前轮 Envelope 的逐边变换**，不负责路由、停止、合流或
fan-out 决策。

执行位置：

```text
source node.run
  → output port policy
  → wrap Envelope（source=source output port, target=None, edge_id=None）
  → EdgeEnvelopeTransform #1
  → EdgeEnvelopeTransform #2
  → MafEdgeDispatcher 写入 delivered envelope_id / source / target / edge_id
  → target input port policy merge
```

变换规则：

```text
输入 / 输出：单条 Envelope -> 单条 Envelope
执行范围：active edge only
执行顺序：按 envelope_transforms 声明顺序
执行次数：每条 edge 独立执行；同一 source 的 fan-out 各走各的 edge
可修改：payload、kind、metadata
不可修改：delivered envelope_id、source、target、edge_id（dispatcher 最后覆盖）
不可做：合并多条 Envelope、拆成多条、跳过 edge、改变 target、改变 active 状态
异常：transform 抛错 → 当前 node dispatch 失败并记录 failure stage="dispatch"
实例生命周期：compile 时创建一次，随 topology 复用；应保持无状态/可重入，
不要把 per-run/per-sample 状态放在 transform 实例上
```

内置实现：

| 类 | 作用 |
|---|---|
| `PassEdgeEnvelopeTransform` | 原样返回 Envelope |
| `CallableEdgeEnvelopeTransform` | 包装用户 `(Envelope) -> Envelope` 函数；sync/async 均可 |

edge **不承载 prompt、模板或角色指令**。

prompt/message 构造的唯一入口是：

```text
agents.yml: sys_message / user_message
  -> Node.build_client_messages      (base contract)
  -> MafAgentNode.build_client_messages (native-MAF implementation)
  -> MafMessage[]
```

`MafAgentNode` 是 native MAF Agent 的适配层：MAF 原生 Agent 只接受
`MafMessage[]`，而 MASBS 输入是 `PayloadBatch`，所以由这个 node 完成机械转换。
prompt 内容属于 agent config；edge 只负责 Envelope 传输。

如果一条 edge transform 需要读取 `template_ref` 或修改 prompt 文本，那它已经
越界，应该移到 agent prompt 配置。

---

## 2.4 stop_mode

```yaml
topology:
  stop_mode: "graceful"
```

只允许：

```text
graceful   当前 node 执行完后停止
immediate  收到 stop 立即停止
```

它属于 topology，不属于 environment。

`MafControlPlane` 读取：

- [masbs/topology/execution/control_plane.py](../../masbs/topology/execution/control_plane.py)

---

## 2.5 编译校验

`compile_topology_config()` 和 `Topology.__post_init__()` 校验：

```text
node id 唯一
edge id 唯一
edge source 是 output port
edge target 是 input port
output_ports 是已有 output port
Topology.edges 是 DAG
round.transition_controller.round_envelope_routes 的 from 是已有 output
round.transition_controller.round_envelope_routes 的 to 是已有 input
round_envelope_routes 的 envelope id 唯一
round_envelope_routes 的 target ports 唯一
stop_mode 合法
round.transition_controller 是 RoundTransitionController
```

失败：

```text
TopologyConfigError
```

不会自动补 port，也不会 fallback。

---

## 2.6 图示

```text
Topology
├── question  --edge_question_node_to_solver_node-->  solver
│                                      │
│                                      └──edge_solver_node_to_answer_node--> answer
│
├── output_ports: [solver_node.output_answer_port]
├── stop_mode: graceful
└── round:
      num_rounds: N
      transition_controller: ...
```

round 层在 topology 外部循环：

```text
round 1: question → solver → answer
round 2: question → solver → answer
...
```

而不是在 DAG 内部加环。

---

## 2.7 代码链接

- `Topology` / `NodePortAddress` / `TopologyRoundConfiguration`：[base.py](../../masbs/topology/base.py)
- 编译：[config.py](../../masbs/config.py)
- MAF 构建：[backend.py](../../masbs/topology/execution/backend.py)
- 节点执行：[executors.py](../../masbs/topology/execution/executors.py)
- 边分发：[executors.py](../../masbs/topology/execution/executors.py)
- 动态控制：[control_plane.py](../../masbs/topology/execution/control_plane.py)
- 节点实现：[nodes.py](../../masbs/topology/nodes.py)

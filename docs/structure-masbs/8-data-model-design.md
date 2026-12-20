# 8 · 数据模型与传输层

> **状态：当前实现。**
>
> 本页描述 MASBS 的单一 `Payload` / `DataRef` / `MafMessage` 模型以及完整
> 数据流。代码位于 `masbs/topology/payloads.py`、`masbs/topology/base.py`、
> `masbs/topology/execution/executors.py`、`masbs/topology/nodes.py`、
> `masbs/topology/port_policies.py` 和 `masbs/clients/`。

---

## 8.0 “data” 在不同层不是同一件事

| 名称 | 指什么 | 归属 |
|---|---|---|
| dataset `data` block | `data_name` / `data_path` / split | pipeline，不属于 topology |
| `Payload` | node 之间流动的唯一数据对象 | topology 端口契约 |
| `DataRef` | `Payload` 里的数据索引（id/uri/kind/stats） | topology / DataStore |
| 真实 bytes / PIL / tensor | 索引 `uri` 指向的内容 | 存储层，按需加载 |

topology 拥有的是**端口上的数据契约**，不是数据集本身：

- dataset 由 `pipeline/samples.py` 加载，通过 `runtime={"sample": ...}` 交给 source node；
- `Payload` 默认只携带 content/metadata + DataRef 索引；
- 真实数据只在 consumer（node / HF client / API adapter）需要时加载。

---

## 8.1 Payload / PayloadBatch 模型

Envelope 携带单个 Payload：

```text
Payload
  content     内联文本 / 结构化 JSON 值，或 None（没有内联内容）
  metadata    内联辅助元数据
  data_refs   DataRef 索引 tuple（图片 / latent / 文件等）
```

```python
@dataclass(frozen=True)
class DataRef:
    id: str                 # 逻辑身份，例如 IMAGE-1--1 / call-0000:entropy
    uri: str                # 数据位置：file:///... / https://... / data:...
    kind: str               # image / audio / latent / entropy / json ...
    media_type: str | None  # image/png / application/json ...
    name: str = ""
    size_bytes: int | None = None
    stored_at: str | None = None
    sha256: str | None = None
    producer_node_id: str | None = None
    producer_round_idx: int | None = None
    qualified_id: str | None = None
```

约束：

- `id` 是逻辑身份，用于 placeholder / lookup；
- `uri` 是位置，统一字段名；
- `size_bytes` / `stored_at` / `sha256` 是数据统计，直接挂在 DataRef 上；
- `Payload` 本身没有 id/name；Envelope 用 `envelope_id` 标识一次投递，
  并带 source/target/edge_id；
- `Payload` 不保存 loaded bytes/tensor；
- `Payload.content` 只允许文本 / 结构化 JSON（含 `None`）；bytes、PIL、
  tensor 等必须写入 `DataStore`，通过 `DataRef` 进入 `data_refs`。

### 8.1.1 `metadata` 与 `data_refs` 的分工

```text
content     inline 主数据：文本 / 结构化 JSON / None
metadata    inline 小注释：业务语义、来源信息、control、ref_roles
data_refs   外部数据索引：每个 DataRef 指向真实 bytes/tensor/file
```

规则：

- `metadata` 必须是 JSON-safe 的小对象，不保存 bytes/tensor；
- `metadata` 不重复保存 DataRef 的 `uri/kind/media_type/size/sha256`；
- `metadata` 可保存 `ref_roles`，用逻辑角色指向 ref：
  ```json
  {"ref_roles": {"entropy": ["call-0000:entropy"], "image": ["IMAGE-1--1"]}}
  ```
- 具体的数据描述属于 DataRef 自身；
- `data_refs` 是外部数据的唯一载体，`metadata` 只做“注释/角色映射”，不承载真实数据。

### 8.1.2 `data_refs` 为什么是 tuple，不是 dict

`Payload.data_refs` 的 canonical 形式是：

```python
data_refs: tuple[DataRef, ...]
```

原因：

```text
1. 顺序有意义
   image/latent/audio 的顺序、placeholder 顺序、entropy 的 call 顺序都需要保留；
2. 不可变
   Payload 是跨 edge / round 传输的不可变值；
3. DataRef.id 已在校验中要求唯一
   不需要靠 dict key 去重；
4. 序列化稳定
   JSON 里是 list[object]，记录/interface 读取顺序一致；
5. dict 会丢失“顺序契约”
   而且同 ID 的冲突应该报错，不应该悄悄覆盖。
```

下游如果更喜欢 map 视图，使用 Payload API，而不是改变存储形式：

```python
payload.refs_by_id        # id -> DataRef
payload.refs_by_kind      # kind -> tuple[DataRef, ...]
payload.refs_of_kind("entropy")
payload.ref("call-0000:entropy")
payload.refs_for_role("entropy")  # 读取 metadata["ref_roles"]
```

`DataRef` 保持 typed dataclass：

```text
id / uri / kind / media_type / name
size_bytes / stored_at / sha256
producer_node_id / producer_round_idx / qualified_id
```

下游按 `kind` / `name` / `id` 选择，不需要猜 `data_refs[0]` 的含义。

`PayloadBatch` 是一个 input port 在输入侧的全部 Payload：

```python
@dataclass(frozen=True)
class PayloadBatch:
    payloads: tuple[Payload, ...]
```

- 一个 input port 对应一个 batch；
- merge 返回 batch；
- prepare 校验 batch；
- Node.run 输入 batch；
- Node.run 输出一个 Payload；
- Envelope 携带 Payload。

当前 batch 只保存 `payloads`。Envelope 的 `envelope_id` / source / edge_id
仍在 merge 前的 Envelope 上；如果 `build_client_messages` 需要按这些字段
组织消息，应由自定义 policy/batch 结构保留它们。

没有 `PayloadStats` / `DataRefStats`：统计字段就在 DataRef 上，Payload 的
总大小通过 `Payload.total_size_bytes` 属性计算。

---

## 8.2 分层图

```text
┌─────────────────────────────────────────────────────────────┐
│ 拓扑层（node 之间）                                          │
│                                                             │
│  Envelope(envelope_id, payload, kind, source, target, ...)   │
│    └─ Payload                                                │
│         ├─ content                                           │
│         ├─ metadata                                          │
│         └─ data_refs: DataRef[]                              │
│               ├─ id / uri / kind / media_type                │
│               └─ size_bytes / stored_at / sha256             │
└─────────────────────────────────────────────────────────────┘
                              │
                              │ input policy
                              │ merge_current_round_envelopes
                              │ 或 merge_cross_round_envelopes
                              ▼
┌─────────────────────────────────────────────────────────────┐
│ 输入准备层                                                  │
│                                                             │
│  PayloadBatch                                                │
│    └─ prepare_node_input(batch)                              │
│         ├─ 遍历 batch.payloads                               │
│         ├─ 检查每个 DataRef 是否存在                         │
│         ├─ 回填 size_bytes / stored_at                       │
│         └─ 不加载 bytes/tensor                               │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│ 节点执行层（Node.run）                                       │
│                                                             │
│  输入：Mapping[port_id, PayloadBatch]                        │
│  输出：Mapping[port_id, Payload]                             │
│                                                             │
│  需要真实数据时：                                            │
│    batch.payloads[0]                                         │
│    node_context.data_store.load_data(ref)                    │
└─────────────────────────────────────────────────────────────┘
                              │
                              │ MafAgentNode（仅聊天节点）
                              ▼
┌─────────────────────────────────────────────────────────────┐
│ MAF 模型层                                                   │
│                                                             │
│  MafMessage(role, contents, additional_properties)           │
│    ├─ contents: 文本 Content                                  │
│    └─ additional_properties["masbs_payload"]:                 │
│         单条消息对应的 Payload                                 │
│       additional_properties["masbs_data_loader"]: data store  │
│       additional_properties["masbs_data_writer"]: NodeDataWriter │
│                                                             │
│  ChatClient / provider adapter 按需 load DataRef              │
└─────────────────────────────────────────────────────────────┘
```

---

## 8.3 节点之间的对象包装

```text
MafWorkflowBatch
  └─ MafWorkflowEnvelope(active, source_node, target_node, target_port, ...)
       └─ Envelope(envelope_id, payload, kind, source, target, edge_id, metadata)
            └─ Payload(content, metadata, data_refs)
                 └─ DataRef[]
```

- `MafWorkflowBatch` / `MafWorkflowEnvelope` 只存在于 MAF 执行适配层；
- `Envelope` 是 MASBS 拓扑层传输对象；
- `Payload` 是拓扑层数据；
- `DataRef.uri` 指向数据，真实数据不在这些对象里。

节点永远不构造 Envelope；edge transform 永远只处理 Envelope。

---

## 8.4 DataStore：写数据、读数据、stat

`DataStore` 是数据索引的读/写边界：

```python
class DataStore(ABC):
    def load_data(self, ref: DataRef) -> Any: ...
    def stat_data(self, ref: DataRef) -> DataRef: ...
    def write_data(
        self, value: Any, *, id: str, kind: str,
        media_type: str | None = None, name: str = "",
        node_id: str, round_idx: int,
    ) -> DataRef: ...
    def summary(self, node_id: str | None = None) -> Mapping[str, Any]: ...
    def written_file_index(self, round_idx: int | None = None) -> Mapping[str, Any]: ...
```

### 8.4.1 输入侧

`prepare_node_input` 默认调用：

```python
prepare_payload_refs(payload, loader=node_context.data_store)
```

它只做：

```text
local file   -> Path.stat()
data: URI    -> 长度检查
https URL    -> HEAD（失败即报错）
```

不做：

```text
read bytes
load PIL
load tensor
hash 全文件
```

本地文件不存在时抛 `MissingDataError`，在 `Node.run` 之前失败。

### 8.4.2 输出侧

如果 node 生成新数据：

```python
ref = node_context.data_store.write_data(
    png_bytes,
    id="IMAGE-OUT--1",
    kind="image",
    media_type="image/png",
    name="out.png",
    node_id=self.spec.id,
    round_idx=node_context.round_idx,
)
return {"output_image": Payload("image", {}, data_refs=(ref,))}
```

`write_data` 返回的 DataRef 带：

```text
uri / size_bytes / stored_at / sha256
producer_node_id / producer_round_idx / qualified_id
```

本地 store 生成：

```text
qualified_id = r<round>/<node>/<logical-id>/<sequence>
relative_path = written_data/round_XXX/<node>/<sequence>_<kind>_<id><suffix>
```

written-file index 记录同一组身份字段，并额外记录 `sequence`、`relative_path`。

因此后续 `prepare_node_input` 不需要重新 hash 或读盘。

### 8.4.3 真实数据加载

```python
ref = payload.data_refs[0]
raw = node_context.data_store.load_data(ref)       # bytes
```

若子类 store 使用 tensor/PIL 序列化，可自定义 `load_data` / `write_data`；
默认 `LocalDataStore` 只写 bytes。

---

## 8.5 prepare_node_input

`NodeInputPortPolicy.prepare_node_input` 是每个输入 port 的用户扩展点：

```python
def prepare_node_input(
    self,
    batch: PayloadBatch,
    *,
    node_input_port: NodeInputPort,
    node_context: NodeRunContext,
) -> PayloadBatch | Awaitable[PayloadBatch]:
    ...
```

默认实现：

```python
return prepare_payload_batch(
    batch,
    loader=self.loader or node_context.data_store,
)
```

语义：

```text
merge 后 PayloadBatch
    │
    ▼
prepare_node_input
    ├─ 默认：遍历 batch.payloads
    ├─ 检查 refs 存在 + 回填 size/time
    ├─ 不加载数据
    └─ 用户可覆盖：校验/筛选/加载/改写
    │
    ▼
Node.run
```

错误在 `Node.run` 之前抛出，记录为 input policy failure。

---

## 8.6 Node 的信息流

```text
Envelope[] -> merge -> PayloadBatch -> prepare_node_input -> PayloadBatch
    -> Node.run(node_context, {port: PayloadBatch})
    -> Payload output
    -> output policy.process_payload
    -> Envelope
```

Node 只看到：

```python
port_payload_batch: Mapping[str, PayloadBatch]
```

Node 返回：

```python
Mapping[str, Payload]
```

Node 不接触：

```text
Envelope
MafWorkflowBatch
MAF WorkflowContext
edge routing
```

一个带多个 input port 的 node 例子：

```python
port_payload_batch = {
    "input_question_port": PayloadBatch(
        (Payload("2+2?", {}, data_refs=()),)
    ),
    "input_image": PayloadBatch(
        (
            Payload(
                "",
                {},
                data_refs=(
                    DataRef(id="IMAGE-1--1", uri="file:///.../q.png",
                            kind="image", media_type="image/png"),
                ),
            ),
        )
    ),
}
```

---

## 8.7 MafMessage / 模型边界

`MafAgentNode.build_client_messages` 输入：

```python
port_payload_batch: Mapping[str, PayloadBatch]
```

默认规则：

- `user_message` 模式：每个 port 必须恰好一个 Payload，内容渲染进该模板；
- 多消息模式：batch 内每个 Payload 生成一条 user `MafMessage`；
- 系统提示词始终一条 system `MafMessage`；
- 需要特殊 batch 语义时覆盖 `build_client_messages`。

prompt 内容属于 agent config；`Node.build_client_messages` 是基础消息契约，
`MafAgentNode` 是 native MAF Agent 的实现层，只做
`PayloadBatch -> MafMessage[]` 的机械转换。edge 不出现 prompt。

多消息模式示例：

```python
[
    MafMessage(
        role="system",
        contents=[Content.from_text(system_prompt)],
    ),
    MafMessage(
        role="user",
        contents=[Content.from_text("请比较 <IMAGE-1--1> 和 <IMAGE-2--1>")],
        additional_properties={
            "masbs_payload": payload,
            "masbs_data_loader": node_context.data_store,
            "masbs_data_writer": node_context.data_writer,
        },
    ),
]
```

规则：

- `contents` 始终 text-only；
- 媒体/latent 索引在 `masbs_payload`；
- `masbs_data_loader` 让 client 能按需加载本地 ref；
- `masbs_data_writer` 让 client 写文件/bytes，且自动绑定当前 node/round；
- client/provider adapter 决定如何转成 provider 格式；
- `MafMessage` 不进入 Envelope、不进入 topology 存储。

四种 consumer：

```text
hf_vlm
    -> DataRef -> loader.load_data -> PIL -> processor

openai_vlm (Responses)
    -> https/data URI 直接传
    -> 本地 file URI -> load -> Content.from_data -> input_image

ark_vlm / openai_compat_vlm (Chat Completions)
    -> https/data URI 直接传
    -> 本地 file URI -> load -> data URI -> image_url

其他 node / client
    -> 自定义 load / 自定义 adapter
```

---

## 8.7.1 MafAgentNode 的输出契约

`MafAgentNode` 的输入是 `PayloadBatch`，输出仍然只有一个
`Payload`（单 output port）。客户端返回的非文本数据直接复用这个
`Payload` 类型，不再引入第二种同形对象：

```python
from masbs.topology.base import Payload
from masbs.topology.payloads import DataRef

output = Payload(
    content=None,              # 没有文本时为 None，不是 ""
    metadata={"kind": "latent"},
    data_refs=(latent_ref,),   # client 写盘后返回的索引
)
```

字段对应：

```text
content    文本 / 结构化 JSON / None
metadata   下游需要的业务元数据（JSON-safe）
data_refs  client 生成的图片 / latent / 文件索引
```

客户端通过 `response.additional_properties["masbs_output_payload"]` 可以
显式返回一个 Payload：

```python
response.additional_properties["masbs_output_payload"] = output
```

`MafAgentNode` 的默认 `build_output_payload()` 会读取
`response.additional_properties["masbs_output_payload"]`，否则回退到
response text。自定义 node 也可以覆盖这个 hook，把 provider-specific
response 转成 `Payload`。

如果 client 已经通过 `message.additional_properties["masbs_data_writer"]`
写入数据，这些 DataRefs 会**自动加入** output `Payload.data_refs`，不需要
再在 `masbs_output_payload` 里重复一遍：

```text
masbs_data_writer.write_data(..., output=True)  # 默认
  → 自动进入 output Payload.data_refs
```

`masbs_output_payload` 主要用于：

```text
1. 显式 structured content
2. 业务 metadata
3. 不是通过 writer 写出的外部 DataRef
4. 覆盖默认 text-only output
```

用 `output=False` 写入的中间文件不会进入 downstream。

规则：

```text
空 text + 至少一个 data_ref 是有效输出
text 为空 / 缺失时 content = None，而不是空字符串
text-only 输出保持原有行为
content 不允许 bytes / tensor / 任意 Python 对象
```

entropy 是模型调用数据，不是“不可见日志”。当 recorder 和
DataStore 都存在时，`MafAgentNode` 会把每次调用的 entropy record
写成：

```text
kind        = "entropy"
media_type  = "application/json"
name        = "token_entropy.json"
id          = "call-0000:entropy"
```

并把它加入输出：

```python
Payload(
    content="answer",
    metadata={},
    data_refs=(entropy_ref,),
)
```

因此下游可以：

```python
entropy_refs = [ref for ref in payload.data_refs if ref.kind == "entropy"]
data = node_context.data_store.load_data(entropy_refs[0])
```

同时 `model_calls[].entropy` 仍保留完整记录，用于 analysis/interface 与记录核对。

usage / finish_reason / timing 仍主要保存在 model_calls / timing；如果下游
确实需要，可由节点显式放进 `Payload.metadata`，而不是默认复制整条调用记录。

client 写盘时使用 `message.additional_properties["masbs_data_writer"]`：

```python
writer = message.additional_properties["masbs_data_writer"]
ref = writer.write_data(
    tensor_or_bytes,
    id="latent--1",
    kind="latent",
    media_type="application/octet-stream",
)
```

`NodeDataWriter` 在构造时绑定真实 `node_id` / `round_idx`，client 不需要、
也不能自行填写归属：

```text
round_XXX/<node_id>/...
written-file index entry node_id / round_idx
data_write_stats
```

数据平面与记录层的边界：

```text
Payload.content / metadata / data_refs
    → 下游节点消费
    → entropy DataRef 也在 data_refs 中

model_calls / usage / finish_reason / timing
    → node 记录、analysis、interface
```

---

## 8.8 记录什么

`MafRunRecorder` 记录 index 数据，不记录真实 bytes/tensor：

```text
node_inputs     node_id -> input_port -> PayloadBatch
node_outputs    node_id -> output_port -> Envelope
edge_envelopes  delivered Envelope
model_calls     prompt/response/usage/timing/entropy
node_timings    timing breakdown
```

`Payload` 的 JSON 形式：

```json
{
  "content": "...",
  "metadata": {},
  "data_refs": [
    {
      "id": "IMAGE-1--1",
      "uri": "file:///.../q.png",
      "kind": "image",
      "media_type": "image/png",
      "name": "q.png",
      "size_bytes": 12345,
      "stored_at": "...",
      "sha256": "..."
    }
  ]
}
```

recorded `node_inputs` 的一个 port 值：

```json
{
  "payloads": [
    {"content": "...", "metadata": {}, "data_refs": []},
    {"content": "...", "metadata": {}, "data_refs": []}
  ]
}
```

`Envelope` 的 JSON 形式：

```json
{
  "envelope_id": "r1:e0:worker_1_node.output_answer_port->vote.input_candidate",
  "payload": {"content": "...", "metadata": {}, "data_refs": []},
  "kind": "assistant",
  "source": {"node_id": "worker_1_node", "port_id": "output_answer_port"},
  "target": {"node_id": "vote_node", "port_id": "input_candidates_port"},
  "edge_id": "edge_worker_1_node_to_vote_node",
  "metadata": {}
}
```

`DataStore` 的写统计单独进入 `data_write_stats`：

```json
{
  "data_written": 2,
  "bytes_written": 12345,
  "write_seconds": 0.001
}
```

Recorder schema：`masbs/topology/execution/recorder.py` 的
`SCHEMA_VERSION = 8`。

---

## 8.9 多模态 ID 与 placeholder

DataRef id 逻辑上可以是两级：

```text
<group_id>--<item_id>
```

例如：

```text
IMAGE-1--1
IMAGE-2--1
```

工具：

```python
qualify_multimodal_id("IMAGE-1", "1")        # IMAGE-1--1
ensure_multimodal_id("IMAGE-1", "1")         # IMAGE-1--1
ensure_multimodal_id("IMAGE-1", "IMAGE-1--1")# 不重复加前缀
split_multimodal_id("IMAGE-1--1")            # ("IMAGE-1", "1")
media_placeholder("IMAGE-1", "1")            # <IMAGE-1--1>
parse_media_placeholder("<IMAGE-1--1>")      # ("IMAGE-1", "1")
split_text_by_media_placeholders(...)
```

规则：

- `id` 不能包含 `--`；
- `group_id` / `item_id` 不能包含空白、`<`、`>`；
- placeholder 只能是 `<group--item>`；
- 同一 Payload 内 DataRef id 必须唯一；
- 不同 group 可以使用相同 local item id，因为 qualified id 不同。

Source 示例：

```python
DataRef(
    id=ensure_multimodal_id("image", f"image:{index}"),
    uri=str(path),
    kind="image",
    media_type="image/png",
    name=path.name,
)
```

---

## 8.10 如何新增一种数据/媒体

1. 创建一个 `DataRef`，指定唯一 id、uri、kind、media_type。
2. 如果数据由 node 生成，先通过 `node_context.data_store.write_data(...)` 写盘并拿到 ref。
3. 把 ref 放进返回的 `Payload.data_refs`。
4. 如果 client 需要消费它，更新对应 adapter：
   - API 可直接传 https/data URI；
   - 本地 client 用 `loader.load_data(ref)` 加载；
   - placeholder 场景按 id 查找 ref。
5. 如果该数据允许被 placeholder 引用，在 prompt 中写 `<id>` 并确保 DataRef.id 一致。
6. 不要默认把 bytes/tensor 塞回 Payload；保持 index-only。

---

## 8.11 常见问题

### Q: 为什么以前有两个 payload 类型？

旧模型在节点之间传 refs，到节点内部再 eager load 成另一个 runtime 类型。
现在统一为 index-only Payload：减少重复类型，避免无意义读盘，并让
remote URI 可以直接交给 provider。

### Q: Node 里怎么拿真实数据？

```python
ref = payload.data_refs[0]
data = node_context.data_store.load_data(ref)
```

### Q: 没有 data_store 怎么办？

`prepare_node_input` 使用 `LocalDataLoader` 作为默认 loader；
自定义 URI（s3/oss 等）需要自定义 store/loader。

### Q: 为什么没有 PayloadStats / DataRefStats？

统计字段直接挂在 DataRef 上，Payload 聚合用属性计算；不需要额外类。

### Q: Payload 需要 id/name 吗？

不需要。Payload 是值，会被 merge/复制/transform；身份由 Envelope 表达。
DataRef 有 id，name 可选。

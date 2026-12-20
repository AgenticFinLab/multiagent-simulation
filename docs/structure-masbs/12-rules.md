# MASBS 框架规则

本文件描述当前 MAF Workflow-backed topology 框架的硬性约定。

## 1. 单一配置入口

所有拓扑、节点端口、边、agent 和 controller 都从
`masbs/config.py:compile_topology_config` 编译。

- 配置里的未知字段、未知类、未知引用必须报错。
- 不允许在代码里猜测端口、默认 agent、默认 model 或隐式数值。
- 编程式构造 Topology 可以绕过 YAML，但不能绕过契约校验。

## 2. 单一 Payload / Envelope 分离

```text
Payload         = content + metadata + DataRef 索引（JSON-safe）
DataRef         = id/uri/kind/media_type + size/time/sha256 统计
Envelope        = Payload + kind + source/target/edge
RoundEnvelope   = envelope_id + Payload + cross-round source/target
MafMessage      = MAF 模型层消息（只在 MafAgentNode 内部构造）
```

固定方向：

```text
InputPortPolicy.merge_current_round_envelopes  tuple[Envelope] -> PayloadBatch
InputPortPolicy.merge_cross_round_envelopes    tuple[Envelope] + tuple[RoundEnvelope]
                                                               -> PayloadBatch
InputPortPolicy.prepare_node_input             PayloadBatch -> PayloadBatch
                                               （校验 DataRefs + 回填 size/time，
                                                 不加载 bytes/tensor）
Node.run                                       Mapping[port, PayloadBatch]
                                               -> Mapping[port, Payload]
OutputPortPolicy.process_payload               Payload -> Payload
OutputPort wrap                                Payload -> Envelope
EdgeEnvelopeTransform                          Envelope -> Envelope
```

- Node 输入是 PayloadBatch；输出是每个 output port 一个 Payload。
- Node 需要真实数据时显式 `node_context.data_store.load_data(ref)`。
- Node 生成外部数据时先 `data_store.write_data(...)`，返回带 ref 的 Payload。
- Node 不构造 Envelope，不处理 edge。
- Edge 不处理 Payload 业务组合。
- recorder 记录 index-only PayloadBatch / Payload / Envelope。
- node record 额外记录 `data_write_stats` 写盘统计（数量/字节/耗时）。
- 输出端口的 `envelope_kind` 必须显式提供。
- 输入端口必须有显式的 NodeInputPortPolicy；prepare_node_input 是
  per-port 用户扩展点，默认实现失败即报错。
- DataRef 的加载属于 consumer（Node / HF client / provider adapter）；
  写盘属于 `DataStore.write_data`。
- `MafMessage` 只在 `MafAgentNode` 中构造，不能进入 Envelope / Payload。

## 3. 执行必须基于 MAF Workflow

- 生产执行入口是 `masbs.topology.execution.backend.MafWorkflowBackend`。
- 每个 MASBS Node 对应一个 MAF Executor。
- 每个 source/target node pair 对应一条 MAF edge。
- 多前驱节点使用 MAF `add_fan_in_edges`。
- 同一 node pair 的多条 MASBS 边合并为一个 `MafWorkflowBatch`。
- 不允许恢复自研 Executor/调度器。
- Node 的契约上下文只承诺 `runtime` 与 `record_model_call`；实现层的
  `MafNodeRunContext` 可能额外提供只读的 recorder 辅助方法，但 Node 业务代码
  不得依赖它们写记录或绕过 dispatcher。

## 4. 动态控制

Topology 图是静态 DAG；controller 只决定运行时 active edge 集合。

- Controller 在 node 完成后通过 `TopologyControlState` 做决策。
- active edge 正常发送 Envelope。
- inactive edge 必须发送显式 skip delivery，保证 MAF fan-in 不会等待不存在的消息。
- 并发模式：Node 可以并发执行；controller 快照只保证包含决策时已完成的 node。
- 停止语义显式选择 `graceful` 或 `immediate`。

## 5. DAG 与校验

Topology 在构造时拒绝环。

必须显式校验：

- 节点 id 唯一；
- 端口 id 在节点内唯一；
- edge source 是 output port；
- edge target 是 input port；
- edge id 唯一；
- output port 引用存在；
- policy/transform 返回类型正确。

## 6. 记录

- 记录对象通过共享 `MafRunRecorder` 写入，不额外增加记录 Executor。
- Node executor 直接记录 node inputs/outputs/model calls/timings。
- Edge dispatcher 直接记录 active edge envelopes 和 inactive skip edges。
- `MafAgentNode` 把 client 的 `additional_properties["token_entropies"]` /
  `["token_probs"]` 转成带 method 标签的 entropy record；缺失就是缺失，绝不补 0。
- entropy 必须区分 `full_vocab` 与 `top_k_normalized`，两种数值不可无标签混算。
- `TopologyExecutionResult` 暴露 `entropy_records`、`entropy_by_node`、
  `entropy_summary`；entropy 内嵌在 node 的 model_calls 中，不单独写文件。
- `TopologyExecutionResult.final_outputs` 按 `Topology.output_ports` 提取最终结果。
- `metadata.status` 明确区分 `completed` / `stopped` / `failed`。
- 执行错误通过 `MafWorkflowExecutionError.result` 返回已完成的部分记录；禁止丢失部分记录。
- 返回统一的 `TopologyExecutionResult`。

## 7. 命名

- MAF 适配/包装类：`Maf...`。
- 纯领域对象：`Payload`、`PayloadBatch`、`DataRef`、`Envelope`、`Node`、`Edge`、`Topology`。
- 数据加载/存储：`DataLoader`、`DataStore`。
- 不把 MAF 的 `Message` 与 topology `Envelope` / `Payload` 混用。

## 8. Other packages

```text
masbs/evaluation/          post-run extraction / accuracy / cost
masbs/evaluation/present/  analysis charts + HTML report (presentation only)
masbs/visualization/       topology/token drawing (SVG/PNG/HTML, lazy matplotlib)
masbs/interface/           read-only experiment browser
examples/                  executable topologies
```

- Topology execution never imports visualization or interface.
- Evaluation consumes the recorder's run records (``run.json`` /
  ``rounds/*`` / ``nodes/*.json`` / ``summary.json``); legacy ``trace.jsonl``
  inputs remain readable but are not produced by the current pipeline.
- Visualization is optional; API/CLI paths that only compute numbers must not
  require matplotlib.
- Interface is read-only by default and must never silently repair or invent
  missing experiment data. The comparison-export endpoint is the only write
  path and is disabled unless the browser is started with `--enable-write`.

## 9. Execution CLI

运行命令只有一种形式：

```bash
.venv/bin/python <code_path> -c <config_path>
```

- `code_path` 本身就是运行模式，不再有 `--mode`。
- CLI 只接受 `-c/--config` 和可选的 `--limit N`。
- 不存在 `--project` / `--sample-id` / `--question` / `--ground-truth` /
  `--output-root` 等命令行业务参数。
- data / environment / log / evaluation 等块的字段是运行时输入来源；
  question / ground_truth 来自 lmbase 返回的 sample（通过 `runtime` 注入），
  不存在 project/sample_id/output_root 配置键。`--limit` 控制本次运行的
  sample 数。

## 10. No hidden defaults

`masbs` must not invent a "reasonable" fallback for a user-facing decision.

Forbidden:

```text
backend stop_mode default
run() runtime default
run() raise_on_error default
agent user_message implicit behavior
output policy implicit identity
node required-input default
edge transform/id default
topology controller/id/name/output_ports/edges default
config missing name/edge_id/node name/agent name
CLI project/sample/question/ground-truth/output-root flags
interface --root/--host/--port defaults
```

Required all the way down:

```python
MafWorkflowBackend(topology, stop_mode=..., log_dir=..., round_idx=...,
                   cross_round_envelopes=...)
await backend.run(runtime=..., raise_on_error=...)
NodeDefinition(id=..., name=..., input_ports=..., output_ports=..., config=...)
NodeInputPort(..., required=...)
NodeOutputPort(..., envelope_kind=..., policy=...)   # explicit None policy allowed
Edge(..., transforms=..., id=...)     # explicit empty/None allowed
Topology(nodes=..., edges=..., controller=..., id=..., name=...,
         output_ports=..., stop_mode=..., round=...)
Payload(content, metadata=..., data_refs=(...))         # index-only edge/output value
PayloadBatch(payloads=(...))                             # one input port's batch
DataRef(id=..., uri=..., kind=..., media_type=..., ...) # one external data index
Envelope(envelope_id, payload, kind, source=..., target=..., edge_id=..., metadata=...)
TopologyExecutionResult(... all fields ...)
TopologyRunMetadata(... all fields ...)
TopologyControlState(... all fields ...)
```

Explicit `None`, `()`, `{}` are allowed when they are the intended value.
Omitting the field is not.

# 12 · Data Storage and Visualization

本文描述当前通用框架核心**实际会写出什么、写到哪里、格式是什么，以及目前有什么可视化能力**。
旧的 `save-structure.md` 包含的 analysis / `evaluation` / `load_results` 内容已经移除，
不再适用。

## 1. 路径来源

所有产物路径来自两个配置项：

```yaml
setting:
  record_path: "<run_root>/records"     # storage 的根目录
  save_diagram_interval: 50             # 拓扑图限流；0 或缺省关闭
communication:
  storage_path: "<run_root>/communication"
  record_messages: true
  message_block_size: 500
```

`GeneralSimulator` 会用 `derive_node_output_paths(record_root, node_id)` 从
`record_path` 派生：

- storage 的 `record_path`：`<record_root>`；StorageProxy 再拼上 `<node_id>/`；
- monitoring：`<run_root>/monitoring/<node_id>/`；
- checkpoints：`<run_root>/checkpoints/<node_id>/`（当前核心没有 restore 调用）。

`<run_root>` 就是 `record_path` 的父目录。默认情况下 `record_path` 以 `records` 结尾，
因此 `monitoring` / `checkpoints` 是它的兄弟目录。

## 2. 目录布局

```text
<run_root>/
├── records/                                  # setting.record_path
│   ├── run_manifest.json                     # 每次 run 开始前写
│   ├── .masim-progress.json                  # 最近完成轮次（原子写）
│   ├── diagrams/
│   │   └── topology_r000000.png              # 拓扑变化时才写
│   └── <node_id>/
│       ├── turns/turn_block_*.json           # TurnResult 记录
│       └── messages/msg_block_*.json         # 收到的 Message 记录
├── communication/                            # channel 的编码消息
│   └── msg_block_*.json
└── monitoring/
    ├── run_metrics.json                      # driver 级 RunMetrics 汇总
    └── <node_id>/
        ├── metrics/…                         # MonitoringProxy 指标
        └── events/…                          # MonitoringProxy 事件
```

`records/<node_id>/…` 和 `communication/…` 的块存储文件旁还会有
`*-store-information.json` 索引文件；它们是 BlockBasedStoreManager 的内部元数据，
**不要用它们做数据分析**。

`BlockBasedStoreManager`（来自 `lmbase`）的规则：`savename` 的第一个 `_` 之前是
block 家族，块文件叫 `{base}_block_{idx}.json`；记录 key 就是完整 `savename`，
重复 key 是 **update** 而不是新增。

## 3. 文件格式

### 3.1 Turn 记录 — `turns/turn_block_*.json`

`StorageProxy.record_turn_result()` 保存为：

```json
{
  "turn_r000001_000001": {
    "round_num": 1,
    "timestamp": "2026-12-18T21:00:00.123456",
    "turn_result": {
      "step_results": [
        {
          "decision_payload": {"...": "由 Player 决定，领域无关的 dict/bytes 等"},
          "action": {"action_type": "...", "payload": {}, "source_id": "..."},
          "tick_step_count": 1,
          "tick_step_duration_ms": 0.2
        }
      ],
      "final_action": {"...": "..."},
      "tick_turn_count": 1,
      "tick_turn_duration_ms": 0.4,
      "tick_turn_total_duration_ms": 0.4,
      "tick_step_count": 1
    }
  }
}
```

- key 形状：`turn_r{round:06d}_{seq:06d}`；`seq` 按 `(kind, player, round)` 重新开始；
- `turn_result` 就是 `TurnResult.to_dict()`；`decision_payload` 内容由使用者的
  Player 决定，核心不再规定任何字段；
- 目录按 node id 隔离，所以不同 actor 不会碰撞 key。

### 3.2 收到的 Message — `messages/msg_block_*.json`

`StorageProxy.record_message(..., direction=...)` 的每条记录：

```json
{
  "msg_r000001_000001": {
    "round_num": 1,
    "direction": "received",
    "timestamp": "...",
    "message": {
      "message_type": "PEER",
      "sender_id": "...",
      "recipient_id": "...",
      "payload": {"content": {"...": "..."}, "content_type": "...", "extras": {}},
      "timestamp": "...",
      "priority": 1,
      "extras": {"round_num": 1}
    }
  }
}
```

`direction` 当前由 Node 传入：普通消息为 `"received"`，跨轮 envelope 为
`"round_envelope"`。`message` 是 `Message.to_dict()` 的结果：`priority` 用枚举的数字值，`message_type` 用枚举名字。这里的轮次来自
`Message.extras["round_num"]`，不是接收者自己的当前轮次。

### 3.3 线格式消息 — `communication/msg_block_*.json`

`GeneralCommunicationChannel.record_encoded_message()` 写的是 SimPacket 记录：

```json
{
  "msg_r000001_000001": {
    "timestamp": "...",
    "size_bytes": 381,
    "encoded": "{\"message_type\": \"PEER\", \"sender_id\": ...}",
    "round_num": 1
  }
}
```

`encoded` 是 `json.dumps(message.to_dict())` 字符串；`record_messages: false` 时
不写这些记录。key 中的序号按逻辑轮次重置；`round_num` 是 `Message.extras["round_num"]`。

### 3.4 HistoryBuffer 的 batch 记录

`HistoryBuffer` 冷数据用 `batch_{start:08d}_{end:08d}` 作为 savename，写成
`batch_block_*.json`：

```json
{
  "batch_00000000_00000049": [ "...", "...", "..." ]
}
```

数字表示 `HistoryBuffer` 被 append 的顺序，**不是**模拟轮次；具体含义由写入者
（例如 `MonitoringProxy` 的 metrics/events，或使用者的 Player）定义。要用它做
时间分析，在写入时把 round 一起放进 value，或在领域层维护 round→index 的对应。

### 3.5 运行元数据

- `records/run_manifest.json`（`schema_version: 2`）：`simulation_id`、`name`、
  `seed`、`total_rounds`、`started_at`、`git_commit`；`player_templates` 列表含
  模板的 `player_id`/`class`/`role`；`nodes` 列表含每个节点的
  `node_id`/`name`/`player`/`class`/`role`。不记录密钥。
- `records/.masim-progress.json`：`{"completed_round": N}`；由 `write_resume_checkpoint`
  用 `fsync + os.replace` 原子写，只有本轮所有 level 和 dispatch 完成后才写。
- `monitoring/run_metrics.json`：`RunMetrics.summary()` 的 JSON，包含每轮的
  `wall_ms`/`execute_ms`/`collect_ms`/`dispatch_ms`、`operate_calls`、`messages`、
  `deliveries`、`max_fanout`、`agents_active`、`levels`、driver/对象存储内存，以及
  p50/p95/max 汇总（`run_metrics.json` 是纯观测，写入失败不影响仿真）。
- `monitoring/<node_id>/metrics/` 与 `events/`：`MonitoringProxy` 用 HistoryBuffer
  写的结构化列表，每项自带 `entity_id`、`timestamp`；`metrics` 还有 `name`/`value`/
  `tags`。

## 4. 怎么读取

当前核心**没有** `load_results()` / `SimulationResults`（它们随 evaluation 库删除）。
有两条直接读法：

1. 用 JSON 工具读 `*_block_*.json`（顶层就是一个 `{savename: record}` 的 dict）；
2. 用 `masim.utils.store_backend.BlockBasedStoreManager` 以相同的 folder / block_size
   构造 store 后按 savename `load`。

读取时留意：

- 块文件可以被拆成多个（block_size 决定），需要合并同目录下所有 `*_block_*.json`；
- 同目录的 `*-store-information.json` 是索引，不是数据；
- key 中带轮次前缀，可以按 `round_num` 或 key 过滤；
- `HistoryBuffer` 的 `batch_*` 是 append 序号，不是轮次。

## 5. 当前的可视化能力

这一轮收缩后，核心**不再包含 evaluation/analysis 指标库，也不画指标图**。核心
自己会生成的图只有**拓扑图**：

- 实现：`masim/utils/topology_graph.py` — `TopologyGraph.visualize(save_path)` 用
  networkx + matplotlib（Agg 后端）绘制有向图；前向边（执行方向）为蓝色实线，
  反向边为红色虚线；
- 入口：`Topology.save_round_diagram(output_dir, round_num)`（内部 lazily 建一个
  旧版 TopologyGraph 并调用它的 `save_round_diagram`）；只在边集合发生变化时
  重新渲染，文件名 `topology_r{round_num:06d}.png`（也支持 pdf）；
- 调用点：`GeneralSimulator.setup()` 保存 round 0；`run_round()` 按
  `setting.save_diagram_interval` 限流保存后续图；目录是
  `<record_path>/diagrams/`；
- 其他数据（turn、message、metrics）都以 JSON 保存，**如何画图由使用者自行决定**；
  `monitoring/run_metrics.json` 可直接用任意 JSON/绘图工具读取。

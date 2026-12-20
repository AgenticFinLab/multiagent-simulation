# 04 · NodeActor, Node, NodeState and NodeContext

入口：[`masim/node_actor/base.py`](../../masim/node_actor/base.py)、
[`masim/node_actor/node_actor.py`](../../masim/node_actor/node_actor.py)、
[`masim/node/base.py`](../../masim/node/base.py)、
[`masim/node/node.py`](../../masim/node/node.py)。

## 1. NodeActor：Ray 边界

`NodeActor`（原 `PlayerPersona`）是 Simulator 唯一直接调用的远程对象。它负责：

- 接收 `operate(round_num, level, bootstrap, ...)`；
- 接收 `receive_batch(messages)` 并转给 Node；
- 创建、持有并关闭 actor 级 Proxy（Storage / Monitoring / SendReceive）；
- 创建 Node 和一个 `NodeContext`；
- 暴露 `set_topology` / `set_peer_handles` / `set_active_senders` /
  `receive_round_envelopes`；
- 委托状态快照 / save_state / load_state。

NodeActor 本身不做 readiness、输入队列、路由或决策。

### initialize 顺序

```text
读取启动参数 node_actor_config["proxy"]（Simulator 补全后的副本）
→ 把 storage record_path 注入 player_config.extras
→ 创建 StorageProxy / MonitoringProxy / SendReceiveProxy
→ await 每个 Proxy.initialize()
→ 创建 Player 实例
→ 创建 Node(spec, player, context, mailbox=message_proxy)
→ await Node.initialize()                # 内部调用 await Player.initialize()
```

`NodeContext` 的 `node_id` 来自 `NodeSpec.id`；`seed` 来自
`player_config.extras["seed"]`（如果配置了 setting.seed）。

## 2. Node：拓扑节点运行时

`Node` 负责：

- 持有 `NodeSpec`、`Player`、`NodeState`、`NodeContext`；
- `set_topology(local_slice)`：保存本地 targets/senders，并设置
  `NodeState.expected_senders`；
- `receive_message(message)`：记录 message → mailbox → Info；
- `receive_round_envelopes(envelopes)`：把跨轮 `RoundEnvelope` 转成 Info，
  写入 mailbox（`content_type="round_envelope"`，extras 带 `cross_round=True`）；
- `operate(round_num, ...)`：就绪检查 → 从 mailbox 取 Info 交给 Player →
  `await Player.turn(...)` → 收集 Player.pending_info 入 mailbox → 记录 turn/metrics
  → 返回 `(TurnResult, pending_infos)`。

`Node` 不调用其他 Node 或 Simulator；`NodeContext` 不暴露 peer handles 或
mailbox。`NodeState.peer_handles` 保存本地 target handle，但当前 dispatch 仍由
Simulator 负责，Node 不通过它路由。输出仍是 legacy 的 `pending_infos` 列表；按端口
路由/policy 的 `NodeOutput` 为后续阶段。

### 就绪判断

`NodeState.expected_senders` 来自顶层拓扑切片；如果配置了 `TopologyController`，
Simulator 会根据本轮 active/skipped edge 调用 `set_active_senders` 更新它。
`Node._is_ready()` 使用 `NodeState.expected_senders` 与 mailbox 的 sender 集（读取时排除 `cross_round` Info）；
`level == 0 and (bootstrap or round_num == 1)` 时直接 ready。

旧 `Player.is_received_ready()` 仍留在 Player 接口中，但 **Node.operate() 不再调用它**。
自定义 readiness 仍需迁移到 Node/NodeState 或提供后续 port policy。

## 3. NodeState

```text
NodeState
├── node_id
├── mailbox              # SendReceiveProxy 实例
├── topology_targets
├── expected_senders
├── topology_initialized
├── current_round
└── peer_handles
```

mailbox 的实际队列仍由 SendReceiveProxy 提供；`NodeState` 是节点本地拓扑状态
及其队列引用。NodeContext 不负责 mailbox。

## 4. NodeContext

`NodeContext` 是 Node 调用 actor 级基础设施的窄接口：

```text
NodeContext(node_id, storage, monitoring, seed)
  record_message(round_num, message, direction)
  record_turn_result(round_num, turn_result)
  start_timer(name) / stop_timer(name)
  record_metric(name, value, tags)
  log_event(event_type, data, level)
```

它**不包含** topology、peer handles、Simulator 或 mailbox。Player 没有 NodeContext。

## 5. 旧接口迁移

当前兼容字段/行为：

- `Node.set_topology` 会把 `topology_targets` / `expected_senders` 同步到
  `Player` 对应字段；
- Node 通过 `Player.receive_info()` 交付入向 Info，并从 `Player.pending_info`
  收集出向 Info；
- `Player` 的 `receive_info/get_received_infos/pending_info/is_received_ready`
  仍然存在，但它们不再拥有拓扑级 mailbox 语义（后三者主要由 Node 调度）。

后续 port-level API 稳定后再从 Player 中移除这些兼容字段。

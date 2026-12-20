# 05 · Proxy

入口：[`masim/proxy/base.py`](../../masim/proxy/base.py)、
[`masim/proxy/send_receive_proxy.py`](../../masim/proxy/send_receive_proxy.py)、
[`masim/proxy/storage_proxy.py`](../../masim/proxy/storage_proxy.py)、
[`masim/proxy/monitoring_proxy.py`](../../masim/proxy/monitoring_proxy.py)。

Proxy 是 actor 级基础设施适配层：它们不是 Ray actor，与 Node/Player 同处一个
NodeActor 进程。NodeActor 负责创建、持有、shutdown 三个 Proxy；Node 通过
NodeContext 或 NodeState.mailbox 使用；Player 不接触 Proxy。

## 1. 所有权

```text
NodeActor
├── Node
│     ├── NodeState.mailbox ──▶ SendReceiveProxy
│     └── NodeContext ───────▶ StorageProxy / MonitoringProxy
└── 持有 Proxy 实例，负责 initialize / shutdown
```

- `SendReceiveProxy`：NodeState 的 mailbox 字段（收发队列、sender 集合）。
- `StorageProxy`：NodeContext 的记录接口底层：消息、turn 记录。
- `MonitoringProxy`：NodeContext 的 timer / metric / event 底层。
- NodeContext 是窄接口；它不暴露整个 Proxy。Player 不接触 NodeContext。

`BaseProxy.owner_ref` 是 weakref，避免 NodeActor ↔ Proxy 循环引用。

## 2. SendReceiveProxy

用途：Node mailbox（入向 queue、出向 queue 与已收到 sender 集合）。

| 方法 | 行为 |
|------|------|
| `enqueue_info(info)` | 把 Node 收集的 Info 放入发送队列 |
| `dequeue_infos()` | 取出并清空发送队列，供 `Node.operate()` 打包返回 |
| `handle_incoming(message)` | 把 Message 内容信封拆成 Info，并合并 `round_num` |
| `get_received_infos()` | 取走入向 Info 队列 |
| `has_received_infos()` | 是否有待交付 Info |
| `get_received_senders()` | 当前入向队列 sender_id 集合（Node readiness 使用） |

`NodeState.mailbox` 是同一个 `SendReceiveProxy` 实例；NodeActor 仍拥有其生命周期。
`SendReceiveConfig.message_timeout_ms / enable_compression / max_message_size_bytes /
record_path / is_record_messages` 当前仍未在投递路径中生效。

## 3. StorageProxy

- 目录：`<record_path>/<node_id>/messages/` 与 `<node_id>/turns/`；
- 后端：`BlockBasedStoreManager`（lmbase，经 `utils/store_backend.py` 懒加载）；
- 记录键：`msg_r{round:06d}_{seq:06d}`、`turn_r{round:06d}_{seq:06d}`；
  seq 按 `(kind, node, round)` 递增，同轮多条记录不会覆盖；
- 方法：`record_message`, `record_turn_result`；
- `StorageConfig`：`checkpoint_dir`, `record_path`, `record_rounds`, `turn_block_size`。

当前没有 call site 恢复 checkpoint；`StorageProxy` 不再承担旧的 checkpoint/restore
调用协议。

## 4. MonitoringProxy

- `config.record_path` 下的 `metrics/`、`events/` 两个 HistoryBuffer；
- `record_metric` / `log_event`：自动带 owner identity 与时间戳；
- `start_timer` / `stop_timer`：写 `timer_<name>` 指标；
- `get_metrics` / `get_events` 读热区，`get_all_*` 读热+冷；
- `shutdown()` flush 两个 HistoryBuffer。

`MonitoringConfig`：`record_path`、`monitor_hot_limit`。

## 5. 调用顺序（当前代码）

```text
NodeActor.initialize()
  → 创建 StorageProxy / MonitoringProxy / SendReceiveProxy
  → await 每个 Proxy.initialize()
  → 创建 Node(mailbox=message_proxy, context=NodeContext(storage, monitoring))

Node.receive_message()
  → NodeContext.record_message(..., "received")
  → NodeState.mailbox.handle_incoming(message)

Node.operate()
  → NodeContext.start_timer
  → NodeState.mailbox.get_received_senders / get_received_infos
  → Player.turn
  → mailbox.enqueue_info
  → NodeContext.record_turn_result / stop_timer / record_metric
  → mailbox.dequeue_infos

NodeActor.shutdown()
  → Node.shutdown → Player.shutdown
  → MonitoringProxy / StorageProxy / SendReceiveProxy.shutdown
```

Proxy 不访问 CommunicationChannel；Simulator 不访问 Proxy 对象；Channel 只通过
NodeActor.receive_batch 到达 Node。

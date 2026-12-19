# 05 · Proxy

入口：[`masim/proxy/base.py`](../../masim/proxy/base.py)、
[`masim/proxy/general.py`](../../masim/proxy/general.py)。

Proxy 是 Persona 与基础设施之间的薄适配层；它们是普通对象（不是 Ray actor），
和 Player 同在 Persona 的 actor 进程内。

## 1. BaseProxy 的三个约定

- **组合而非继承**：`PlayerPersona` 强引用三个 Proxy，Proxy 只持 `owner` 的
  `weakref.ref`，避免循环引用；
- **生命周期**：`async initialize()` / `async shutdown()`，`is_initialized` 状态；
- **配置**：每个 Proxy 对应一个 `ProxyConfig` 子类 dataclass，字段来自
  `persona.yml` 的 `proxy:` 块。

通用配置（`ProxyConfig`）：`proxy_type`、`backend`（默认 `"ray"`）、
`retry_policy`、`extras`。基类还有 `ProxyResult` 结果包装，但当前核心调用路径
主要按方法返回值直接使用各 Proxy 的接口。

`ProxyType` 目前有 `COMMUNICATION`、`STORAGE`、`RESOURCE`、`OBSERVABILITY`。
其中 `RESOURCE` 只是保留枚举值：`ResourceProxy` 是已移除的死代码，`persona.yml`
里遗留的 `resource:` 块会被忽略。

## 2. SendReceiveProxy

用途：Persona 的收/发队列（队列所有权在 Proxy，决策权在 Player）。

| 方法 | 行为 |
|------|------|
| `enqueue_info(info)` | 把 Player 产生的 Info 放入发送队列 |
| `dequeue_infos()` | 取出并清空全部发送 Info（Persona 调用） |
| `handle_incoming(message)` | 把 Message 里的 content 信封还原成 Info：`payload`、`content_type`、`extras`、`sender_id`、`time_received`；并把 Message.extras 的 `round_num` 合并进 Info.extras |
| `get_received_infos()` | 取出并清空入向 Info（Persona 在 operate 前调用） |
| `has_received_infos()` | 是否有待投递入向 Info |
| `get_received_senders()` | 当前入向队列的 sender_id 集合 |

`SendReceiveConfig` 有 `message_timeout_ms`、`enable_compression`、
`max_message_size_bytes`、`record_path`、`is_record_messages` 等字段；当前核心
只使用与队列直接相关的行为，这些字段（超时/压缩/大小，以及 record_path /
is_record_messages）**尚未在投递路径中生效**（见边界文档）。

## 3. StorageProxy

用途：按 player id 持久化消息与 turn 结果。

- 目录：`<record_path>/<player_id>/messages/` 与 `<record_path>/<player_id>/turns/`；
- 后端：`BlockBasedStoreManager`（来自 `lmbase`，通过 `utils/store_backend.py` 懒加载）；
- 记录键：`msg_r{round:06d}_{seq:06d}`、`turn_r{round:06d}_{seq:06d}`；
  `seq` 按 `(kind, player, round)` 单调递增，同轮多记录不会因秒级时间戳冲突而覆盖；
- `StorageConfig`：`checkpoint_dir`、`record_path`、`record_rounds`（开关）、
  `turn_block_size`（每个块文件条数）；
- 方法：`record_message(player_id, round_num, message, direction)`、
  `record_turn_result(player_id, round_num, turn_result)`。

`StorageProxy.shutdown()` 清空缓存引用；`BlockBasedStoreManager.save()` 是写透式，
无额外 flush。注意：checkpoint 相关的基类说明仍在文档/接口里，但当前核心没有
checkpoint/restore 的调用链（见边界文档）。

## 4. MonitoringProxy

用途：结构化指标与事件，使用 `HistoryBuffer` 的"热内存 + 冷块文件"。

- 构造时用 `config.record_path` 下 `metrics/`、`events/` 两个 HistoryBuffer，
  容量由 `monitor_hot_limit` 控制；
- `record_metric(name, value, tags)`、`log_event(event_type, data, level)`：
  写入时自动带 `entity_id`（owner identity）与时间戳，fire-and-forget；
- `start_timer(name)` / `stop_timer(name)`：毫秒计时，并写 `timer_<name>` 指标；
- `get_metrics()/get_events()` 读热区；`get_all_metrics()/get_all_events()` 读
  热+冷；
- `shutdown()` 会 flush 两个 HistoryBuffer。

`MonitoringConfig`：`record_path`、`monitor_hot_limit`。

## 5. 与 Player/Simulator 的边界

```text
Player         → 只读写自己的 state，不直接 import proxy
Persona        → 创建/持有/关闭 proxy，调用它们的公开方法
Proxy          → 只处理队列、存储、监控；不知道轮次编排
Simulator      → 拥有 CommunicationChannel；不持有 Proxy
```

这样新增基础设施时只需新增一个 Proxy 类型并在 Persona 中组合，不会污染
`BasePlayer` 的行为契约。

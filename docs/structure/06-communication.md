# 06 · Communication

入口：[`masim/communication/base.py`](../../masim/communication/base.py)、
[`masim/communication/json_channel.py`](../../masim/communication/json_channel.py)。

## 1. 三层消息表示

| 层 | 类型 | 职责 | 关键字段 |
|----|------|------|----------|
| Player | `Info` | 业务内容，方向无关 | `payload`、`content_type`、`extras`、`sender_id`、`time_received` |
| 路由 | `Message` | 加路由信封 | `message_type`、`sender_id`、`recipient_id`、`payload`、`timestamp`、`priority`、`extras` |
| 线上 | `SimPacket` | 编码后的线格式 | `encoded`、`sender_id`、`recipient_id`、`timestamp` |

`MessageType`：`OBSERVATION`、`ACTION`、`COORDINATION`、`PEER`、`SYSTEM`、`BROADCAST`；
`MessagePriority`：`LOW`/`NORMAL`/`HIGH`/`CRITICAL`。当前普通消息由
`build_message_from_info()` 构造为 `MessageType.PEER`，priority 默认 `NORMAL`。
priority 会被序列化，但当前投递路径**不按优先级排序或抢占**。

## 2. 统一的构造点：build_message_from_info()

`build_message_from_info(info, sender_id, target_id, round_num=0)` 只为**一个
target** 生成一条 Message：`payload` 是内容信封

```python
{"content": info.payload, "content_type": info.content_type, "extras": info.extras}
```

并把逻辑轮次放到 `Message.extras["round_num"]`。这是 Info → Message 的共用
构造点，当前调用位置有 `GeneralSimulator.phase_dispatch()`（本轮边投递）和
`Node.receive_round_envelopes()`（跨轮 envelope 注入）。

接收侧 `SendReceiveProxy.handle_incoming()` 把信封拆回：
`payload["content"]` → `Info.payload`，并复制 `content_type`/`extras`，写入
`sender_id`/`time_received`；若 content extras 没有 `round_num`，则用
`Message.extras["round_num"]` 补入 `Info.extras`（否则反馈边/同层消息无法知道
它属于哪一轮）。

## 3. Channel 抽象与 GeneralCommunicationChannel

`CommunicationChannel`（ABC）负责 wire 层，只做四件事：
`encode_message(Message) -> SimPacket`、`decode_message(SimPacket) -> Message`、
`encode_and_deliver(messages, handles)`、`shutdown()`。构建 Message 不属于它。

`GeneralCommunicationChannel` 使用 JSON：

```text
Message
  → encode_message(): json.dumps(message.to_dict()) → SimPacket
  → record_encoded_message()（record_messages=True 时，块存储）
  → decode_message(): SimPacket → Message
  → 按 recipient_id 分组（保持首次出现顺序）
  → 对同一 recipient 的 Message 列表调用一次 target.receive_batch.remote(chunk)
```

- 批大小：`_DISPATCH_BATCH_SIZE = 512`；同一收件人一次 dispatch wave 内的消息
  合并成一次（或按块多次）RPC；
- 收件人未知（不在 handles）抛 `KeyError`，recipient 为空抛 `ValueError`，不静默丢弃；
- 调用方（`phase_dispatch`）会 `ray.get()` 所有投递 ref，保证本层投递完成才进入
  下一层；
- `record_messages=False` 时跳过落盘；落盘键为 `msg_r{round:06d}_{seq:06d}`（序号
  按轮独立递增）；
- `shutdown()` 尝试 flush message store。

配置：`GeneralCommunicationChannel(config)` 读取 `storage_path`、`record_messages`；
`_ensure_message_store()` 还读取 `message_block_size`。`CommunicationSchema` 要求
`storage_path`，并把 `record_messages`（默认 True）/ `message_block_size`（默认 500）
声明为可选字段；运行时读取同样的缺省值，因此键可以省略。

## 4. 完整路径（一轮的 dispatch）

```text
Player 的 pending_info（Info）
  → build_message_from_info(info, sender, target)  → Message
  → channel.encode_and_deliver(messages, handles)
       → encode_message → SimPacket → record（可选）
       → decode_message → Message
       → target.receive_batch.remote([Message, ...])
  → NodeActor.receive_batch → receive_message
       → StorageProxy.record_message(direction="received")
       → SendReceiveProxy.handle_incoming(Message) → Info
  → 下一层 operate() → get_received_infos → Player.receive_info()
```

`phase_dispatch` 中一个 Info 会按其 `target_ids` 为每个目标生成一条 Message；
如果配置了 `TopologyController`，Simulator 只用当前 `active_edge_ids` 对应的
target 生成 Message；`skipped` 边不投递，NodeState expected senders 同步只包含
active 边。拓扑决定 targets 的集合，而不是通信层。跨轮 `RoundEnvelope` 在下一轮
开始前由 Simulator 推送给目标 NodeActor；目标 Node 用 `build_message_from_info()`
把 envelope 转成 Message，再经 mailbox 的 `handle_incoming()` 转成 Info
（`content_type="round_envelope"`、extras 带 `cross_round=True`）。

## 5. 设计取舍

- 接收时以 `Info` 内容信封里的 `extras` 为底；只有其中没有 `round_num` 时，才用
  `Message.extras["round_num"]` 补齐；
- 投递顺序就是 dispatch 顺序（同层内按 Simulator 收到的 Info 顺序），批处理
  不改变语义；
- 优先级、超时、压缩、消息大小上限等字段暂时只是配置/序列化字段，未进入
  调度路径。

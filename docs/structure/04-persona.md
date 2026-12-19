# 04 · Persona

入口：[`masim/persona/base.py`](../../masim/persona/base.py)、
[`masim/persona/general.py`](../../masim/persona/general.py)。

## 1. 职责与构造

Persona 是 Simulator 与外界的唯一接口：Simulator 不直接访问内部 `Player`。

`BasePersona.__init__(player_class, player_config, persona_config=None)` 保存：
`player_class`、`player_config`、`identity`、`config`（传入的 persona_config）、
`player`（延迟创建）、`message_proxy` / `storage` / `monitoring`、`peer_handles`、
当前轮次以及**局部**拓扑切片（`_topology_targets` / `_topology_senders`）。完整
`TopologyGraph` 只在 Simulator 中。

`BasePersona` 的抽象方法：`initialize`、`shutdown`、`operate`、
`get_state_snapshot`、`save_state`、`load_state`、`set_topology`、
`set_peer_handles`、`receive_message`、`setup_expected_senders`。
`receive_batch` 有默认实现（逐个调用 `receive_message`），是批量投递的稳定入口。

## 2. initialize()

`PlayerPersona.initialize()`：

1. 把 `persona_config["proxy"]["storage"]["record_path"]` 注入
   `player_config.extras["record_path"]`；
2. 调用 `self.player_class(self.player_config)` 创建 Player；
3. `await player.initialize()`；
4. 用 `proxy` 子配置构造 `StorageProxy`、`MonitoringProxy`、
   `SendReceiveProxy`（都带 `owner=self`）；
5. 标记 `is_initialized=True`。

`proxy` 配置必须含 `storage`、`monitoring`、`communication` 三个子块：Simulator
会把 `setting.record_path` 派生的 storage `record_path` / `checkpoint_dir` 与
monitoring `record_path` 填入对应子块；`communication` 子块按 persona 配置原样
传入（`SendReceiveConfig.record_path` 不是由这里派生的，当前也未被代理读取）。
`resource:` 块已无对应代理，当前被忽略。

## 3. operate() 主流程

`PlayerPersona.operate(round_num, **kwargs)` 的步骤：

1. 从 `message_proxy.get_received_senders()` 取当前入向 sender 集合；
2. 调用 `player.is_received_ready(round_num, received_senders, level=..., bootstrap=...)`；
   为 False 抛出 `RuntimeError`（硬失败）；
3. 通过 `message_proxy.get_received_infos()` 取入向 Info（取后清空），逐个调用
   `player.receive_info(info)`；
4. `await player.turn(round_num, **kwargs)`；
5. 把 `player.pending_info` 清空并 `enqueue_info()` 到发送队列；
6. `storage.record_turn_result(...)` 落盘本 turn；
7. 通过 monitoring 记录 `operate_completed` 指标；
8. 把发送队列中的 Info 收成 `{info, sender_id, target_ids, round_num}` 字典列表，
   与 `TurnResult` 一起作为 `(TurnResult, pending_infos)` 返回给 Simulator。

返回的 `pending_infos` 是 `phase_dispatch()` 的输入，因此 Simulator 不需要再单独
发起一次"收待发信息"的 RPC。

## 4. 接收与拓扑

- `receive_message(message)`：先由 `StorageProxy.record_message(direction="received")`
  记录，再 `message_proxy.handle_incoming(message)` 把 Message 解成 Info 入队。
  记录的轮次优先取 `message.extras["round_num"]`，避免用接收方尚未推进的
  `current_round` 标错。
- `receive_batch(messages)`：默认逐个转给 `receive_message`，语义不变；批量投递时
  channel 直接调用这个方法。
- `set_topology(local_slice)`：只接受 `{targets, senders}` 局部切片，写入本地字段
  并同步 `player.topology_targets`，然后调用 `setup_expected_senders()`。
- `set_peer_handles(handles)`：只保留 `_topology_targets` 内的目标 handles。
- `setup_expected_senders()`：把切片中的 `senders` 写入 `player.expected_senders`。

## 5. 状态与关闭

- `get_state_snapshot()`：返回 `player.state` 的 turn/step 计数、耗时和
  `custom_state`（直接引用，不是深拷贝）；
- `save_state()` / `load_state()`：委托给 Player 的 `save_state/load_state`；
- `shutdown()`：先 `player.shutdown()`（Player 会 flush 自己的 HistoryBuffer），
  再依次 shutdown `monitoring`、`storage`、`message_proxy`。监控代理的 flush 很
  重要：它把 HistoryBuffer 的冷数据落盘。

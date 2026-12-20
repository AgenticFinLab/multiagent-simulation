# 03 · Player

入口：[`masim/player/base.py`](../../masim/player/base.py)、
[`masim/player/general_player.py`](../../masim/player/general_player.py)。

## 1. 数据对象

| 类型 | 作用 | 关键字段 |
|------|------|----------|
| `Action` | 一次行为输出 | `action_type`、`payload`、`source_id`、`timestamp`、`extras`、`status` |
| `LocalObservation` | 本地感知 | `data`、`timestamp`、`extras` |
| `Info` | Player 层内容单元（收发同型） | `payload`、`content_type`、`extras`、`sender_id`、`time_received` |
| `Observation` | 一次 turn 的完整观察 | `local`、`inbounds: List[Info]`、`round` |
| `StepResult` | 一个 step 的结果 | `decision_payload`、`action`、计时字段 |
| `TurnResult` | 一次 turn 的结果 | `step_results`、`final_action`、turn/step 计数与计时 |
| `PlayerConfig` | 构造 Player 的配置 | `name`、`identity`、`role`、`steps_per_turn`、`group_tags`、`extras` |
| `PlayerState` | Player 私有状态 | `custom_state`、turn/step 计数与计时、`last_observation`、`last_action` |

`PlayerConfig.name` / `identity` 在运行时由 topology node 的 name / id 派生，
Player 模板的 `config` 里不再填写这两项。

`PayloadType` 包含 `dict`、`list`、numpy ndarray、`bytes` 与 `None`。
`Action._validate_payload` 与 `LocalObservation.__post_init__` 会在运行时拒绝
其他类型；`Info` 使用同一类型标注，但没有 `__post_init__` 运行时校验。这样为
可序列化边界保留了明确的数据形状。

## 2. BasePlayer 契约

`BasePlayer` 是 ABC，构造参数为 `PlayerConfig`。子类必须实现：

- `perceive(observation, prev_result=None)`：把观察写入内部状态，不做决策；
- `decide() -> PayloadType`：读取内部状态，返回决策 payload；
- `act(decision_payload) -> Action`：把 payload 变成 Action；
- `initialize()` / `shutdown()`：生命周期；
- `step(observation, prev_result=None) -> StepResult`；
- `turn(round_num, **kwargs) -> TurnResult`；
- `receive_info(info)` / `get_received_infos()`：入向 Info 的接收与消费；
- `is_received_ready(round_num, received_senders, **kwargs) -> bool`：就绪判定。
- `save_state()` / `load_state(state)`：可持久化状态。

实例字段：`identity`、`name`、`config`、`state`、`received_infos`、`pending_info`、
`expected_senders`、`topology_targets`、`capabilities`、`is_initialized`、`is_running`。
`topology_targets` / `expected_senders` 由 Node 在 setup 阶段同步到 Player（兼容字段）；
运行时权威的 expected senders 在 NodeState。

## 3. GeneralPlayer 的默认实现

`GeneralPlayer` 是可直接子类化/直接使用的默认实现：

```text
perceive:  custom_state["last_observation"] = observation.data
           prev_result 存在时记录 custom_state["prev_action"]
decide:    返回 custom_state["last_observation"]（默认直接回显观察）
act:       返回 action_type="default" 的 Action
turn:      prepare_observation() → 循环 steps_per_turn 次 step()
           → state.turn_count += 1 → prepare_pending_info()
           → 返回 TurnResult
```

`step()` 的顺序：`step_tick_start()` → `await perceive()` → `await decide()` →
`await act()` → `state.update_step()` → `step_tick_end()` → 返回 `StepResult`。
`turn()` 开始时调用 `state.step_reset()`，并重置本 turn 的 step 计时。

### 出站消息的约定

默认实现不会自动创建出站消息；如果 `decide()` 的返回值是 dict 且包含
`outbound_messages`，`turn()` 末尾的 `prepare_pending_info()` 会：

- 逐个取出并 `pop("outbound_messages")`（该键会从 decision payload 中消失）；
- 元素为 `Info` 时直接使用；为 dict 时按 `Info(**msg)` 构造；
- 放入 `self.pending_info`。

`Node.operate()` 随后把 `pending_info` 交给 NodeState.mailbox（SendReceiveProxy）的
`enqueue_info()`。这是当前代码中的唯一默认出站入口。

## 4. 入向消息与就绪规则

`Node.operate()` 调用 `player.receive_info(info)` 逐个投递；`GeneralPlayer`
把 Info 追加到 `received_infos`。`turn()` 的 `prepare_observation()` 调用
`get_received_infos()` 取得**本次 turn**的 Info 列表（取出后清空）。

**当前就绪判定在 Node，不在 Player**：

1. `NodeState.expected_senders` 由本地拓扑切片 / TopologyController active 边得到；
2. `level == 0` 且（`bootstrap` 为真或 `round_num == 1`）→ ready；
3. 没有 expected senders → ready；
4. 否则 expected_senders ⊆ mailbox.get_received_senders()。

失败时 `Node.operate()` 会抛 `RuntimeError` 并中止本轮，不会等待或忽略。
`Player.is_received_ready()` 仍保存在 Player 接口中作为兼容遗留，但 Node.operate()
不再调用它；自定义 readiness 行为需要迁移到 Node/NodeState 或后续 port policy。

## 5. 状态与持久化

- `custom_state` 是自由字典；`PlayerState` 只记录计数器、计时和最近一次
  Observation/Action，不放业务语义。
- `GeneralPlayer.save_state()` 返回 `{"turn_count", "custom_state"}`；
  `load_state()` 读回二者。当前 `GeneralSimulator` 的 `--resume` **不会调用**
  `load_state()`（见 [09-state-and-observability.md](09-state-and-observability.md)）。
- `custom_state` 中的 `HistoryBuffer` 会在 `GeneralPlayer.shutdown()` 时 `flush()`。

## 6. 扩展建议

- 新 Player 继承 `GeneralPlayer`，只需要覆盖感知/决策/行动中的必要部分；
- Player 不应访问 Message、Proxy 或拓扑；节点的 mailbox/expected senders 在 NodeState；
- 需要完全自定义生命周期时才直接实现 `BasePlayer` 的全部抽象方法；
- 保持 `perceive` 只更新状态、`decide` 只读状态并返回 payload、`act` 只产出
  `Action` 的职责分离；
- 发送消息时返回 `"outbound_messages"`，不要直接操作 `SendReceiveProxy`。

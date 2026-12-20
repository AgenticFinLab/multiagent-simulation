# 10 · Boundaries and Open Questions

## 1. vNext 已落地的结构

- `Topology` 编译产物：`NodeSpec` / `PortSpec` / `EdgeSpec` / `execution_levels` /
  `RoundSpec` / controller specs；
- `TopologyController`：active/skip edge 与 stop；已接入 Simulator 的 dispatch 过滤
  与 NodeState expected senders；
- `RoundTransitionController`：轮尾返回 `RoundTransition` / `RoundEnvelope`；
  下一轮开始前 Simulator 将其推送到目标 NodeActor；
- `NodeActor`（原 PlayerPersona）只做 Ray 边界、生命周期和 Proxy 所有权；Node
  负责 mailbox / readiness / Player 调用；
- `NodeState` / `NodeContext` 已存在；NodeState 持 mailbox，NodeContext 提供
  record / monitor 窄接口；
- 具体实现模块已改为语义化文件名（compiler、node、json_channel、general_player 等）；
- 旧 `general.py` 与 `masim/persona/` 兼容路径已移除；
- `execution_levels` 改为 DAG 最长路径层级；拓扑中存在环会在编译期报
  `TopologyError`。

## 2. 已知边界

| 边界 | 代码事实 | 影响 |
|------|----------|------|
| 端口策略未执行 | `PortSpec` 有 `required/policy_*`；`Node.operate()` 仍使用 node 级单 mailbox，没有按 port 独立缓冲、input merge / prepare 或 edge transform | 复杂 MASBS 风格多端口流暂未实现 |
| Player 旧 mailbox 字段仍在 | `Player.topology_targets/expected_senders/received_infos/pending_info/is_received_ready` 仍保留并部分同步；Node.operate 使用 NodeState，不再调用 `is_received_ready` | 自定义 readiness override 需要迁移；旧字段是兼容遗留 |
| skip 无显式消息 | TopologyController skip 边通过 `set_active_senders` 更新 expected senders，dispatch 直接不投递；没有单独的 skip/settled record 对象 | 目标 Node 通过 expected senders 知道不用等；审计仍可从 decision 统计 |
| controller 结束后的 coverage | TopologyController 的 `stop` 在每层 decide 后生效；initial decision 的 stop 尚未特殊处理 | 第一层前的 stop 语义有限 |
| RoundEnvelope 仍是 Info 级 | RoundEnvelope 转成 Info(Message) 放入目标 mailbox，`extras["cross_round"]=True`；没有独立端口收集；Node readiness 用 `get_received_senders(include_cross_round=False)`，cross-round 不充当本轮 expected sender | 跨轮只保证搬运；port-level merge/排序未实现 |
| round transition 的 outputs | 传给 `RoundTransitionController.next_round_transition` 的是上一轮 `turn_results` (node_id → TurnResult)，不是命名 output ports | controller 可从 TurnResult/final_action 取数据，但端口级 Payload 还需后续设计 |
| 初始 transition / resume | `initial_round_transition()` 只在第 1 轮开始调用；resume 从中途轮开始时只调用 `next_round_transition()`；controller 状态不持久化 | 中断恢复需要重新构造 controller 状态（目前不一致） |
| resume 不恢复状态 | `run(resume=True)` 只跳过已完成轮次；`save_state/load_state` 无调用方 | 中断后 Player 状态从配置重新初始化 |
| `SendReceiveConfig` 若干字段未生效 | `message_timeout_ms`、`enable_compression`、`max_message_size_bytes`、`record_path`、`is_record_messages` 未被投递路径使用 | 配置字段仍存在，但不产生行为 |
| 优先级未生效 | `MessagePriority` 被序列化，`phase_dispatch` 不按优先级排序 | 无优先级队列/抢占 |
| checkpoint 未接线 | `StorageConfig.checkpoint_dir` 存在，但没有 checkpoint/restore 调用链 | 无自动 checkpoint/restore |
| 旧 `TopologyGraph` 仍是 BFS | `utils/topology_graph.py` 的兼容图/可视化类没有改成新层级算法 | 新调度只使用 `Topology.execution_levels`；旧 API 仅用于可视化/兼容 |
| 旧 `update_topology` 可变图不再适用 | `Topology` 无 `.graph`；旧 hook 仍存在但内部动态边应使用 TopologyController；结构变更需新 Topology | 旧子类改图代码会失败，应迁移 |
| `TopologyController` 决策是 level 粒度 | 每层 `phase_collect()` 后调用 `decide()`，不是每个 Node 完成即决策 | 与 MASBS 的逐节点动态语义有粒度差异 |
| Topology 不是深不可变 | `Topology`/`NodeSpec` 是 frozen dataclass，但嵌套的 `nodes`、player / node_actor 配置等仍是可变 dict | 按只读约定使用；不要把这些 dict 当作隔离边界 |
| `round_envelope_routes` 只有静态声明 | `RoundSpec.round_envelope_routes` 被编译并校验，但 Simulator 不使用它自动生成 envelope；只有 controller 返回的 `RoundEnvelope` 会被注入 | 不能把它当作已接通的路由配置 |
| `num_instances` 展开范围有限 | `expand_player_instances()` 只改写 `topology.sources` / `connections`；`nodes` / `output_ports` / `round_envelope_routes` 中的 node id 不展开 | 多实例时为这些可选字段手写展开后的 key |
| `output_ports` / `EdgeSpec.transform` 未消费 | `output_ports` 只做编译期端口校验；`transform` 有字段但 connections 编译器不填写 | 需要后续端口生命周期实现 |
| `environment` 字段未被内核读取 | schema 声明 `dotenv_path` / `workspace`，当前 GeneralSimulator 不读取 | 应用层自行读取或后续接线 |
| `Payload/DataRef/DataStore` 未实现 | 仍用 `Info.payload` 直接传值 | 大数据、多模态、按需加载尚未支持 |
| a-Skills 全量合规未完成 | 仍存在 dataclass/配置默认值和 `.get` 读取；文档仍为中文；两个有意的局部 import（可选 lmbase、避免循环） | 新模块遵循 base.py + 语义化实现文件；旧模块还需继续清理 |

## 3. 值得继续讨论的升级项

1. **port lifecycle**：把 `NodeState` 从单 mailbox 改成 `Mapping[port_id, PortState]`，
   接入 input merge/prepare、output policy、edge transform。
2. **Payload/DataRef/DataStore**：大数据和多模态数据只传索引；决定 Ray 后端。
3. **readiness 接口**：把自定义 readiness 正式迁移到 NodeState / PortPolicy，移除
   Player 的旧 mailbox 字段。
4. **skip 的显式记录**：是否引入 skip/settled 记录对象，保证和 MASBS 一样的
   fan-in 语义与审计。
5. **controller state persistence**：resume 后 controller 状态如何重建；
   `initial_round_transition` 在 resume 时的作用。
6. **RoundTransition payload 的端口语义**：现在只能拿到 TurnResult；需要命名
   NodeOutput/Port payload 才能完整实现跨轮路由。
7. **结构变更机制**：版本化 Topology 与转换流程，替代旧的 `update_topology`。
8. **a-Skills 硬约束**：no-default、top-level import、英文文档等。

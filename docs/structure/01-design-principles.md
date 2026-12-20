# 01 · Design Principles

这些原则从当前 `masim/` 的实现与接口中归纳，并用于决定 vNext 结构。

## P1 · Player 是决策核心

Player 的定义仍是 `perceive → decide → act`，产出 `Action`，内部状态放在
`PlayerState`。Player 不接触 Message、拓扑邻居、Proxy 或 actor 生命周期。
Node 负责把逻辑输入交给它，并收集它产生的输出。

依据：[`player/base.py`](../../masim/player/base.py)、
[`player/general_player.py`](../../masim/player/general_player.py)。

## P2 · Topology 是编译后的结构事实来源

`Topology` 是配置编译后的静态对象：`NodeSpec`、`PortSpec`、`EdgeSpec`、
`execution_levels`、`RoundSpec` 与 controller spec。它在启动 actor 之前完成编译和
校验。运行时不再由 raw dict、`TopologyGraph`、节点切片和
`Player.expected_senders` 各自解释同一张图。

动态控制与静态结构分开：

- `TopologyController`：轮内 active/skip 边与 stop；
- `RoundTransitionController`：跨轮 `RoundEnvelope` 与 stop；
- 结构增删需要编译新的 `Topology`，不能在原对象上修改。

依据：[`topology/base.py`](../../masim/topology/base.py)、
[`topology/compiler.py`](../../masim/topology/compiler.py)。

## P3 · NodeActor → Node → Player 的边界

```text
NodeActor  = Ray 边界 / 生命周期 / Proxy 所有者
Node       = 端口、NodeState、就绪、输入交付、输出收集
Player     = 决策核心与 PlayerState
```

NodeActor 是唯一带 Ray 远程方法的对象。Node 不感知其他节点和 Simulator；Player
不感知 NodeActor 和 Proxy。NodeState 的 mailbox 由 `SendReceiveProxy` 提供。
NodeContext 是 Node 访问 Proxy 的窄接口，不是独立模块。

依据：[`node_actor/base.py`](../../masim/node_actor/base.py)、
[`node/base.py`](../../masim/node/base.py)、
[`node/node.py`](../../masim/node/node.py)。

## P4 · 失败要显式

当前硬失败点包括：

- topology 编译：重复/未知引用、非法端口、环、sources 不匹配 → `TopologyError`；
- `Node.operate()` 的 readiness 不满足 → `RuntimeError`；
- `TopologyController` 的 active/skipped 集合不构成完整互斥划分 → `ValueError`；
- 无效 `RoundEnvelope` 的 source/target port → `ValueError`；
- 空 recipient 或未知 recipient → `ValueError` / `KeyError`；
- `run()` 遇到已有 completed rounds 且未指定 `resume` / `fresh` → `RuntimeError`。

依据：[`topology/compiler.py`](../../masim/topology/compiler.py)、
[`node/node.py`](../../masim/node/node.py)、
[`simulator/general_simulator.py`](../../masim/simulator/general_simulator.py)、
[`communication/json_channel.py`](../../masim/communication/json_channel.py)。

## P5 · 逻辑时间：round → level，层间屏障

一轮按 `Topology.execution_levels` 依次执行；`execution_levels` 用 DAG 的
**最长路径**层级计算（不是 BFS 最短层），这样多路径汇入的节点不会在全部前驱完成前
执行。每层执行 `execute → collect → controller → dispatch`；dispatch 完成后才进入
下一层。

`ExecutionClock` 只记录耗时，不参与调度。
依据：[`simulator/general_simulator.py`](../../masim/simulator/general_simulator.py)、
[`topology/compiler.py`](../../masim/topology/compiler.py)。

## P6 · 拓扑 / 端口有静态契约，运行时有控制策略

- `Topology.edges` 是当前轮 DAG 边；跨轮反馈不是 edge，使用 `RoundEnvelope`。
- 每条边引用已有 output/input port；引用、重复、方向在编译期校验。
- `TopologyController` 的 active/skip 决策不改变静态结构。
- 无 controller 配置时，静态拓扑语义保持原行为（所有边 active）。

依据：[`topology/base.py`](../../masim/topology/base.py)、
[`topology/compiler.py`](../../masim/topology/compiler.py)。

## P7 · 配置边界显式校验

`load_config()` 负责 `!include`、环境变量插值和 `num_instances` 展开；
`validate_simulation_config()` 用 pydantic 校验形状；`compile_topology()` 再对
拓扑结构做领域校验。`run()` 会调用边界校验；`BaseSimulationRunner.from_config()`
目前不会自动调用 schema 校验（见边界文档）。

依据：[`utils/config.py`](../../masim/utils/config.py)、
[`simulator/config_schema.py`](../../masim/simulator/config_schema.py)、
[`topology/compiler.py`](../../masim/topology/compiler.py)。

## P8 · base.py 加语义化实现模块

每个模块的 `base.py` 只放 ABC / dataclass / Protocol / 类型契约；具体实现放在
能说明内容的文件名里，而不是含义空泛的 `implementation.py` / `general.py`：

```text
topology/compiler.py          编译、校验、层级推导
topology/controllers.py       内置 controller 实现
node/node.py                  Node 运行时
node_actor/node_actor.py      NodeActor
player/general_player.py      GeneralPlayer
communication/json_channel.py GeneralCommunicationChannel
proxy/send_receive_proxy.py   SendReceiveProxy
proxy/storage_proxy.py        StorageProxy
proxy/monitoring_proxy.py     MonitoringProxy
simulator/general_simulator.py GeneralSimulator / Runner / CLI
```

旧 `general.py` 与 `masim/persona/` 兼容路径已移除；`docs/a-Skills` 示例使用
`implementation.py`，但本项目优先语义化、可定位的文件名，不再使用
`implementation.py` / `general.py`。

依据：本项目命名约束 + `llm-coding-rules.md` / `phase2-modular-architecture.md` 的
接口/实现分离原则。

## P9 · 规模感知，但观测不改变行为

- setup 只下发局部拓扑切片和 target handles；
- `phase_collect()` 一次 `ray.get()` 收齐本层 `operate()` 结果；
- `CommunicationChannel` 按 recipient 合并消息、每 512 条分批；
- `HistoryBuffer` 热 deque + 冷块存储；
- `RunMetrics` 只记录耗时和计数。`TopologyController` active 过滤后，消息计数会
  按实际 active edge 的投递目标计算。

依据：[`simulator/general_simulator.py`](../../masim/simulator/general_simulator.py)、
[`communication/json_channel.py`](../../masim/communication/json_channel.py)、
[`utils/history.py`](../../masim/utils/history.py)、
[`simulator/metrics.py`](../../masim/simulator/metrics.py)。

## P10 · 状态分层：热状态、记录与续跑边界

- Player 私有决策状态在 `PlayerState`；
- Node 的 mailbox、expected senders 在 `NodeState`；
- NodeActor 的 Proxy 负责持久化与监控；
- `record_path` 派生 storage / monitoring / checkpoint 路径；
- resume 只跳过已完成轮次，**不会恢复 Player `save_state` 的内容**；
- controller 状态也不持久化，resume 后从头初始化。

详细文件结构见 [09-state-and-observability.md](09-state-and-observability.md) 与
[12-data-storage-and-visualization.md](12-data-storage-and-visualization.md)。

## 当前边界

- 端口已进入 Topology 的数据模型，但运行时的 mailbox 仍是 node 级单 mailbox，
  按端口独立缓冲、input policy、transform 尚未接入 Node.operate()。
- `Payload / DataRef / DataStore` 尚未实现。
- `Player.is_received_ready()` 等旧字段仍然存在，但 Node.operate() 使用
  NodeState 判断；自定义 Player 的 readiness override 不再生效。
- `update_topology` 的旧可变图接口已不再可用；动态边使用 TopologyController。
- a-Skills 的部分规则（no-default、顶层 import、英文文档）尚未对旧模块全量清理。

这些是后续升级的明确工作项，见 [10-boundaries-and-open-questions.md](10-boundaries-and-open-questions.md)。

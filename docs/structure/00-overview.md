# 00 · Overview

## 1. 当前仓库范围

`simu-improve` 现在只有通用框架核心，代码都在 `masim/`：

| 模块 | 一句话 |
|------|--------|
| `topology/` | 编译后的静态拓扑：NodeSpec / PortSpec / EdgeSpec / levels / controller specs |
| `node/` | Node 运行时：NodeState、NodeContext、Node |
| `node_actor/` | NodeActor（原 PlayerPersona）：Ray actor 边界、服务与 Proxy 的所有者 |
| `player/` | Player 行为契约：Action、Info、Observation、BasePlayer、GeneralPlayer |
| `proxy/` | actor 级基础设施：消息队列、存储、监控 |
| `communication/` | 消息模型与通道：Message、SimPacket、CommunicationChannel |
| `simulator/` | 配置校验、Topology 编译入口、轮次/level 调度、控制、指标、续跑 |
| `utils/` | 配置加载、HistoryBuffer、Ray 工具、旧版拓扑图/可视化辅助 |

没有 `examples/`、`tests/` 和领域层实现；`configs/_template/` 是当前通用的
schema-valid 配置模板。`docs/structure/design/` 是收缩前的历史设计，
`docs/structure-masbs/` 是 MASBS 阶段结构与配置模板的归档；当前结构以
`docs/structure/` 为准。

## 2. vNext 分层

```text
Config
  │ load + validate
  ▼
Topology（编译后的静态结构）
  ├── NodeSpec / PortSpec / EdgeSpec
  ├── execution_levels
  ├── round: RoundSpec
  └── controller / transition-controller specs
        │ Simulator 读取并实例化 controller
        ▼
Simulator ──RPC──▶ NodeActor
                        ├── Node
                        │     ├── NodeState（mailbox / expected senders）
                        │     ├── NodeContext ──▶ Proxy
                        │     └── Player（PlayerState）
                        └── Proxy（Storage / Monitoring / SendReceive）
```

- **Topology = static truth**：节点、端口、边、层级和轮次契约。运行时不改它。
- **NodeActor = runtime boundary**：唯一 Ray 远程对象；拥有一个 Node 和 actor 级 Proxy。
- **Node = topology-facing runtime**：端口、就绪、mailbox、输入交付、调用 Player。
- **Player = decision core**：`perceive → decide → act`，拥有 `PlayerState`。
- **Proxy = infrastructure**：消息队列、存储、监控；通过 NodeContext 被 Node 使用。
- **NodeContext**：Node 访问 Proxy 的窄接口，不是独立模块。
- **Simulator**：按 Topology levels 驱动 NodeActor，调用 controller，完成 dispatch。
- **CommunicationChannel**：Message 编解码与批量投递；不持有拓扑策略。

## 3. 一轮的数据流

```text
Simulator
  for level in Topology.execution_levels:
      NodeActor.operate(round, level, bootstrap)
         └─ Node.operate → readiness → Player.turn → TurnResult + pending_infos
      collect (one ray.get)
      TopologyController.decide → active/skip edges (+ stop)
      Simulator.phase_dispatch → build Message → CommunicationChannel
          → target NodeActor.receive_batch → NodeState mailbox
  轮尾:
      RoundTransitionController → RoundTransition / RoundEnvelope → 下一轮
```

- 当前轮的消息路径：`Info → Message → SimPacket → NodeActor.receive_batch`。
- `TopologyController` 只在 Simulator 侧运行；它通过 `TopologyDecision` 指定本轮
  active/skipped edges 与可选 stop，不改 `Topology`。
- `RoundTransitionController` 在轮尾生成 `RoundEnvelope`；Simulator 在下一轮开始前
  注入目标 Node。`RoundEnvelope` 不是当前轮 edge。
- 没有 controller 配置时，默认仍走静态拓扑：所有边 active，轮数 =
  `setting.total_rounds`。

## 4. 关键边界

- `Player` 仍是决策核心，不接触 topology / Message / Proxy / peer；Node 负责把 Info
  交给 Player 并收集 `pending_info`。
- `NodeState` 持有 mailbox 与 expected senders；`Player` 上的 `topology_targets` /
  `expected_senders` / `received_infos` / `pending_info` 是兼容字段。
- `NodeContext` 只暴露 storage / monitoring 等窄接口；mailbox 属于 NodeState。
- `Proxy` 仍由 NodeActor 创建、持有并在 shutdown 时 flush；`SendReceiveProxy` 是
  NodeState.mailbox 的实现。
- 当前端口为静态声明；按端口独立缓冲和 policy 执行尚未在 `Node.operate` 中启用（见
  [10-boundaries-and-open-questions.md](10-boundaries-and-open-questions.md)）。

## 5. 文档导航

| 问题 | 去哪里看 |
|------|----------|
| Topology 对象、编译、controller 契约 | [13-topology.md](13-topology.md) |
| 从配置到一轮执行 | [02-runtime-flow.md](02-runtime-flow.md) |
| Player 有哪些字段和钩子 | [03-player.md](03-player.md) |
| NodeActor / Node / NodeState / NodeContext | [04-node-actor.md](04-node-actor.md) |
| 三个 Proxy | [05-proxy.md](05-proxy.md) |
| Info / Message / SimPacket | [06-communication.md](06-communication.md) |
| Simulator 的 setup / 轮次 / 控制器 | [07-simulator.md](07-simulator.md) |
| 配置、HistoryBuffer、Ray 工具 | [08-utils.md](08-utils.md) |
| 记录键、指标文件、续跑边界 | [09-state-and-observability.md](09-state-and-observability.md) |
| 已知边界与未完成项 | [10-boundaries-and-open-questions.md](10-boundaries-and-open-questions.md) |
| 术语 | [11-glossary.md](11-glossary.md) |
| 数据文件格式与可视化 | [12-data-storage-and-visualization.md](12-data-storage-and-visualization.md) |
| 配置文件字段、默认值与校验 | [14-configuration.md](14-configuration.md) |

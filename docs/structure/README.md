# MASim 结构文档

> 本目录描述当前 `simu-improve` 分支的通用框架核心（`masim/`）。
> 内容以仓库中的实际代码为准。`docs/structure/design/` 等旧文档描述的是收缩前的
> MASim（含领域层和已删除模块），只作为历史设计参考；`docs/structure-masbs/`
> 是 MASBS 阶段的结构说明与配置模板快照。当前通用配置模板见
> [`configs/_template/`](../../configs/_template/)。

## 模块

```text
topology/       编译后的静态拓扑：NodeSpec / PortSpec / EdgeSpec / levels
                TopologyController / RoundTransitionController 契约
simulator/      配置加载、Topology 编译入口、轮次与 level 调度、控制器调用、指标、续跑
node_actor/     NodeActor（Ray actor 边界、Node + Proxy 的所有者）
node/           Node 运行时、NodeState、NodeContext
player/         Player 决策契约（perceive → decide → act）与 PlayerState
proxy/          actor 级基础设施：消息队列 / 存储 / 监控
communication/  Info → Message → SimPacket 编解码与通道
utils/          配置加载、HistoryBuffer、Ray 工具、旧版拓扑图/可视化辅助
```

## 阅读顺序

1. [00-overview.md](00-overview.md) — 仓库范围、核心对象与主数据流
2. [01-design-principles.md](01-design-principles.md) — 设计原则与取舍
3. [02-runtime-flow.md](02-runtime-flow.md) — 配置、编译、setup、一轮执行
4. [13-topology.md](13-topology.md) — Topology 静态模型、校验、控制器
5. [03-player.md](03-player.md) — Player 的数据契约与行为模型
6. [04-node-actor.md](04-node-actor.md) — NodeActor / Node / NodeState / NodeContext
7. [05-proxy.md](05-proxy.md) — 消息队列、存储、监控三个 Proxy
8. [06-communication.md](06-communication.md) — Info → Message → SimPacket 与通道
9. [07-simulator.md](07-simulator.md) — Simulator 的 setup、轮次、控制器、runner
10. [08-utils.md](08-utils.md) — 配置加载、HistoryBuffer、Ray 工具、旧版拓扑辅助
11. [09-state-and-observability.md](09-state-and-observability.md) — 状态、记录键、指标与续跑
12. [10-boundaries-and-open-questions.md](10-boundaries-and-open-questions.md) — 已知边界与未完成项
13. [11-glossary.md](11-glossary.md) — 术语表
14. [12-data-storage-and-visualization.md](12-data-storage-and-visualization.md) — 数据保存、文件格式与可视化
15. [14-configuration.md](14-configuration.md) — 配置文件字段、默认值与校验约定
16. [15-masbs-template-migration.md](15-masbs-template-migration.md) — MASBS 模板到 MASim 的字段迁移对照
17. [16-config-field-map.md](16-config-field-map.md) — 配置字段的消费模块与生效状态
18. [17-core-audit.md](17-core-audit.md) — 核心源码审计清单、修复路线图与回归验证集

## 一句话结构

```text
Simulator ──RPC──▶ NodeActor ──▶ Node ──▶ Player
                         ├── NodeState（mailbox / ready）
                         └── NodeContext ──▶ Proxy
Topology（编译后的静态结构）→ Simulator
TopologyController / RoundTransitionController → Simulator
```

实现文件按概念命名（如 `topology/compiler.py`、`node/node.py`）；不再使用
`implementation.py` / `general.py` 这类泛化文件名。

框架是领域无关的：订单、成交、市场、现金/持仓、archetype、RAG 等都不在核心中。

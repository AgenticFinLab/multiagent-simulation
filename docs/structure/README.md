# MASim 结构文档

> 本目录描述 **当前 `simu-improve` 分支的通用框架核心**（`masim/` 的六个模块），
> 内容以仓库中的实际代码为准。`docs/structure/design/` 等旧文档描述的是收缩前的 MASim
> （含领域层和已删除模块），只作为历史设计参考。

## 阅读顺序

1. [00-overview.md](00-overview.md) — 仓库范围、三层抽象、对象关系与主数据流
2. [01-design-principles.md](01-design-principles.md) — 从代码中归纳的设计原则与取舍
3. [02-runtime-flow.md](02-runtime-flow.md) — 从加载配置到一轮执行的生命周期
4. [03-player.md](03-player.md) — Player 的数据契约与行为模型
5. [04-persona.md](04-persona.md) — Persona / Ray actor 的职责与 operate 流程
6. [05-proxy.md](05-proxy.md) — 三个基础设施代理
7. [06-communication.md](06-communication.md) — Info → Message → SimPacket 与通道
8. [07-simulator.md](07-simulator.md) — 配置、setup、轮次、拓扑切片、runner
9. [08-utils.md](08-utils.md) — 配置加载、拓扑图、HistoryBuffer、Ray 工具
10. [09-state-and-observability.md](09-state-and-observability.md) — 状态、记录键、指标与续跑
11. [10-boundaries-and-open-questions.md](10-boundaries-and-open-questions.md) — 已知边界、未完成项与升级建议
12. [11-glossary.md](11-glossary.md) — 术语表
13. [12-data-storage-and-visualization.md](12-data-storage-and-visualization.md) — 数据保存、文件格式与可视化

## 历史设计资料

- [design/README.md](design/README.md) — 收缩前的 MASim 设计原则（含已删除领域层的说明）
- [design/architecture.md](design/architecture.md) — 收缩前的架构与运行时细节 + 图集
- `diagrams/` — 收缩前的 MASim 架构与分布式流水线图片

这些是**历史设计**，不代表当前 6 个基础模块的行为；当前结构与接口以上面的
00–12 篇文档为准。

## 一句话结构

```text
Simulator（轮次 / 拓扑 / Ray driver）
   └── PlayerPersona（Ray actor：Player + 三个 Proxy）
          └── BasePlayer / GeneralPlayer（perceive → decide → act）
```

框架是领域无关的：订单、成交、市场、现金/持仓、archetype、RAG 等都不在核心中。

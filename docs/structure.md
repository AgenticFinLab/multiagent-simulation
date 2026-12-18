# MASim · 框架核心结构

> `simu-improve` 当前分支是**待升级的通用框架骨架**：只保留 `masim/` 的通用
> 运行时模块，已移除所有领域层（agent 模板、订单/成交、RAG 知识库）、`examples/`、
> `configs/`、`tests/`、`app/` 等。`docs/design/`、`docs/hybrid-design/` 等保留下来
> 的设计文档大多描述**收缩前**的 MASim，作为后续升级的参考，不等于当前代码。

---

## 1. 顶层目录

```text
multiagent-simulation/
|-- masim/
|   |-- player/          # BasePlayer / GeneralPlayer、Action、Observation、Info
|   |-- persona/         # BasePersona / PlayerPersona（Ray actor 边界）
|   |-- proxy/           # SendReceive / Storage / Monitoring 代理
|   |-- communication/   # Message / SimPacket / CommunicationChannel
|   |-- simulator/       # SimulationConfig、GeneralSimulator、轮次与拓扑推进
|   `-- utils/           # 配置加载、拓扑、HistoryBuffer、Ray、块存储
|-- docs/                # 设计文档（多为历史设计）
|-- README.md  AGENTS.md  setup.py  requirements.txt  LICENSE  description.txt
`-- .gitignore
```

`EXPERIMENT/` 是运行产物目录（生成物，不入库）。

---

## 2. 模块职责

| 模块 | 职责 | 主要入口 |
|------|------|----------|
| `masim/player` | Agent 三层抽象中的 **What**：感知 → 决策 → 行动 | `BasePlayer` / `GeneralPlayer` |
| `masim/persona` | **When**：把 Player 包在 Ray actor 里，控制就绪与 `operate()` | `PlayerPersona` |
| `masim/proxy` | **How**：消息、存储、监控等基础设施代理 | `SendReceiveProxy` / `StorageProxy` / `MonitoringProxy` |
| `masim/communication` | 消息的三个视图：`Info` → `Message` → `SimPacket` | `GeneralCommunicationChannel` / `build_message_from_info` |
| `masim/simulator` | 加载配置、创建 actor、按拓扑层级推进 `execute → collect → dispatch` | `GeneralSimulator` / `GeneralSimulationRunner` / `run()` |
| `masim/utils` | 配置（`!include`、环境变量）、拓扑 BFS、历史缓冲、Ray、块存储 | `load_config` / `TopologyGraph` / `HistoryBuffer` |

### 一轮执行

```text
GeneralSimulator.run_round(round)
  -> 对拓扑的每个 BFS level:
       execute  : 并发调用该层 PlayerPersona.operate()
       collect  : 汇总 TurnResult 与待发 Info
       dispatch : Info -> Message -> SimPacket -> 目标 Persona 的 receive
  -> 轮末：写进度标记 / 历史
```

时间语义是 `round / level / step`（逻辑时间），不是墙钟。层内并行、层间屏障。
`PlayerPersona.operate()` 先做就绪检查（bootstrap 轮对 level 0 豁免），再把入向
消息交给 Player，最后执行其 `turn()`。

---

## 3. 边界

- `masim/` 是**领域无关**的框架核心：不包含订单、成交、现金/持仓、市场、
  archetype、RAG 等业务概念；这些由后续的使用者层/领域层实现。
- 当前没有 example、config、测试或校验脚本；`examples/` 中的内容已在收缩中删除。
- 设计文档中关于 `format` / `execution` / `knowledge` / `agents` / `world` /
  `platform` 的描述都是历史设计，不是当前代码。

---

## 4. 文档

| 内容 | 位置 |
|------|------|
| 设计原则（历史，说明为什么这样设计） | [`docs/design/README.md`](design/README.md) |
| 运行时细节（历史，含旧模块细节） | [`docs/design/architecture.md`](design/architecture.md) |
| 演进设计（历史蓝图） | [`docs/hybrid-design/README.md`](hybrid-design/README.md) |
| 工作约定 | [`AGENTS.md`](../AGENTS.md) |

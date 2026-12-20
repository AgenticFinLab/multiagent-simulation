# Structure Docs

> **历史归档（MASBS 阶段）**
>
> 本目录保存收缩前 MASBS 的结构说明与配置模板快照，属于我们之前的设计讨论记录，
> 不是当前 MASim 的实现说明。历史文档中提到的 `masbs/...` 代码路径和七块配置格式
> 已不在当前泛化 core；原文中指向这些路径的链接保持历史含义。
>
> - 当前实现文档：[`docs/structure/`](../structure/README.md)
> - 原版 MASBS 配置模板快照：[`docs/structure-masbs/configs/_template/`](configs/_template/)
> - 当前 MASim 配置模板：[`configs/_template/`](../../configs/_template/)


> 这套文档描述 **当前实现**，不是未来设想。
> 所有概念都能在代码或配置中找到对应位置。

---

## 文档地图

| 文档 | 回答的问题 | 主要图 |
|---|---|---|
| [0-overview.md](0-overview.md) | 整个系统怎么串起来？ | 分层图 / 配置编译图 / runtime 流程图 / sequence / round 状态机 / 类图 |
| [1-config.md](1-config.md) | 配置字段放哪里？什么是合法引用？ | 配置结构与字段所有权 |
| [2-topology.md](2-topology.md) | 一个 round 内的 DAG 是什么？ | topology 组成图 / 编译校验图 |
| [3-rounds.md](3-rounds.md) | TopologyRoundConfiguration / RoundEnvelopeRoute / RoundEnvelope / RoundTransition / RoundTransitionController 是什么关系？ | 类包含图 / round 生命周期 / 状态机 |
| [4-runtime.md](4-runtime.md) | pipeline/runner.py 如何跑 sample/round？round envelope 如何进入下一轮？ | runtime sequence / round envelope 图 / 存储图 |
| [5-analysis-interface.md](5-analysis-interface.md) | 结果如何变成 analysis 和 interface？ | 数据流图 / topology 展示链路 / 多轮拓扑 |
| [6-code-map.md](6-code-map.md) | 每个代码文件负责什么？ | 模块索引 / 入口链接 |
| [7-examples.md](7-examples.md) | 单轮 / 三轮 / round envelope 的简单样例 | 时间线 / 目录 / 配置样例 |
| [8-data-model-design.md](8-data-model-design.md) | `Payload` / `PayloadBatch` / `DataRef` / `MafMessage`、DataStore、扩展点 | 分层图 / 类图 / 完整信息流 / 实现记录 |
| [9-naming-conventions.md](9-naming-conventions.md) | 全框架命名契约：数据、round、节点、policy、context、记录 | 命名规则 / 旧名到新名 |
| [10-responsibility-boundaries.md](10-responsibility-boundaries.md) | 每一层的职责、禁止事项、审计发现和遗留迁移 | 职责表 / 审计表 |
| [11-skeleton.md](11-skeleton.md) | 最小可跑单元：四个 YAML 如何变成一次运行？ | 端到端链路 / 配置→模块映射 / 产物来源 |
| [12-rules.md](12-rules.md) | 哪些约定是硬性的、不可协商的？ | 规则清单 |

---

## 一页看全系统

```text
                       ┌──────────────────────┐
                       │ YAML config           │
                       │ data/environment/...  │
                       │ topology.stop_mode    │
                       │ topology.round        │
                       └──────────┬───────────┘
                                  │ load + compile
                                  ▼
                       ┌──────────────────────┐
                       │ Topology + TopologyRoundConfiguration│
                       │ 静态 DAG / 轮数 / ctrl│
                       └──────────┬───────────┘
                                  │
                                  ▼
                       ┌──────────────────────┐
                       │ pipeline/runner.py          │
                       │ sample loop          │
                       │ round loop           │
                       └──────────┬───────────┘
                                  │ 每轮
                                  ▼
                       ┌──────────────────────┐
                       │ MafWorkflowBackend   │
                       │ 一轮 MAF Workflow    │
                       └──────────┬───────────┘
                                  │ node outputs
                                  ▼
                       ┌──────────────────────┐
                       │ RoundTransitionController      │
                       │ envelopes + stop      │
                       └──────────┬───────────┘
                                  │ 下一轮 / 结束
                                  ▼
                       ┌──────────────────────┐
                       │ Recorder             │
                       │ rounds/001,002,...   │
                       └──────────┬───────────┘
                                  │
                                  ▼
                       ┌──────────────────────┐
                       │ analysis / interface │
                       └──────────────────────┘
```

---

## 图目录

### 总体

- 分层架构：[0-overview.md](0-overview.md)
- 配置编译：[0-overview.md](0-overview.md)
- Runtime 总体：[0-overview.md](0-overview.md)
- Sequence：[0-overview.md](0-overview.md)
- 类关系：[0-overview.md](0-overview.md)
- Round 状态机：[0-overview.md](0-overview.md)

### Round

- 类包含关系：[3-rounds.md](3-rounds.md)
- Mermaid 类图：[3-rounds.md](3-rounds.md)
- Round 循环：[3-rounds.md](3-rounds.md)
- 状态机：[3-rounds.md](3-rounds.md)

### Runtime

- 运行 sequence：[4-runtime.md](4-runtime.md)
- round envelope / storage：[4-runtime.md](4-runtime.md)

### Interface

- 数据流：[5-analysis-interface.md](5-analysis-interface.md)
- topology 展示：[5-analysis-interface.md](5-analysis-interface.md)

### 数据模型与传输层

- [8-data-model-design.md](8-data-model-design.md)
- [9-naming-conventions.md](9-naming-conventions.md)

---

## 代码和配置跳转

| 对象 | 链接 |
|---|---|
| 主配置模板 | [configs/_template/main.yml](configs/_template/main.yml) |
| topology 模板 | [configs/_template/topology.yml](configs/_template/topology.yml) |
| Single 配置 | [configs/GSM8K/single/qwen2.5-7b/main.yml](../../configs/GSM8K/single/qwen2.5-7b/main.yml) |
| Single topology | [configs/GSM8K/single/qwen2.5-7b/topology.yml](../../configs/GSM8K/single/qwen2.5-7b/topology.yml) |
| 配置编译 | [masbs/config.py](../../masbs/config.py) |
| 运行入口 | [masbs/pipeline/](../../masbs/pipeline/runner.py) |
| Topology / Round 契约 | [masbs/topology/base.py](../../masbs/topology/base.py) |
| Round transition controller | [masbs/topology/controllers.py](../../masbs/topology/controllers.py) |
| MAF backend | [masbs/topology/execution/backend.py](../../masbs/topology/execution/backend.py) |
| Executors | [masbs/topology/execution/executors.py](../../masbs/topology/execution/executors.py) |
| Recorder | [masbs/topology/execution/recorder.py](../../masbs/topology/execution/recorder.py) |
| Analysis | [masbs/evaluation/run_analysis.py](../../masbs/evaluation/run_analysis.py) |
| Interface | [masbs/interface/server.py](../../masbs/interface/server.py) |

---

## 阅读方法

- 先看本页的“一页看全系统”。
- 再看 [0-overview.md](0-overview.md) 的完整流程图。
- 修改配置看 [1-config.md](1-config.md)。
- 修改 graph 看 [2-topology.md](2-topology.md)。
- 修改 round 逻辑看 [3-rounds.md](3-rounds.md)。
- 排查执行问题看 [4-runtime.md](4-runtime.md)。
- 修改展示看 [5-analysis-interface.md](5-analysis-interface.md)。
- 数据模型与传输层看 [8-data-model-design.md](8-data-model-design.md)。
- 命名规则看 [9-naming-conventions.md](9-naming-conventions.md)。

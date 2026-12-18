# MASim · 项目结构与当前设计总览

> 本文是**当前仓库的地图**：目录、模块、保留的样例、配置与验证命令。
> 设计原理见 [`docs/design/README.md`](design/README.md)，运行时细节见
> [`docs/design/architecture.md`](design/architecture.md)，Player 契约见
> [`docs/framework-contract.md`](framework-contract.md)，演进设计见
> [`docs/hybrid-design/`](hybrid-design/README.md)。
>
> **当前分支（`simu-improve`）已做范围收缩**：`examples/` 只保留 **3 个代表性样例**
> （外加按部件划分的验收测试与共享 RAG 语料），`agent_library/` 只保留这些样例
> 用到的 **11 个 archetype**，`configs/` 只保留完整模板与这 3 个样例的配置。
> 历史文档中出现的 45 场景 / 209 archetype / 180 players 等数字是**收缩前基线**，
> 保留用于说明设计背景，不代表当前目录内容。

---

## 1. 当前状态一句话

**MASim 是一个“Player → Persona → Proxy”三层抽象的多智能体模拟框架**：平台只做通用机制
（时间、拓扑、消息、状态、观测、执行接缝），金融/社会等由使用者通过
`examples/` 与 `agent_library/` 实现。

当前仓库保留：

- **框架核心** `masim/`：`player/` `persona/` `proxy/` `communication/`
  `simulator/` `agents/` `format/` `execution/` `world/` `knowledge/`
  `utils/` 与 `platform/` 契约层；
- **3 个样例**：`AnchoringEffect`、`FlashCrash2010`、`RumorSpread`（每个
  Rule / LLM / RuleLLM / Rag 四种机制）；
- **11 个 archetype**：9 个 finance investor + 2 个 market coordinator；
- **模板**：`configs/TEMPLATES/full/`（四份配置骨架）。

---

## 2. 核心执行链

```text
YAML 配置
  -> GeneralSimulator 创建 Ray Actor
  -> PlayerPersona 托管 Player 与基础设施代理
  -> Player 执行 perceive -> decide -> act (-> on_fill)
  -> Communication/Proxy 路由 Agent 消息
  -> Storage 保存逐轮状态和通信记录
  -> analysis.py 计算指标并生成分析产物
```

每轮按拓扑层级执行三阶段：`execute`（同层并行决策）→ `collect`（汇聚结果与待发消息）
→ `dispatch`（按拓扑投递）。屏障在层与层之间；时间语义是 `round / level / step`，
不是墙钟。详见 [`docs/design/architecture.md`](design/architecture.md)。

**Player 生命周期契约**：金融场景 Player 由 canonical 基类派生，只实现
`decide_order()` / `prompt` / `on_fill()` / `on_market_data()` 等扩展点，不 override
`perceive()/decide()/act()`。四条 canonical 基类在 `masim/agents/`：
`CanonicalRulePlayer`、`CanonicalLLMPlayer`、`CanonicalRagPlayer`、
`CanonicalMarketCoordinator`。完整契约见 [`docs/framework-contract.md`](framework-contract.md)。

---

## 3. 顶层目录（当前）

```text
multiagent-simulation/
|-- masim/                    # ★ 平台：运行时 + 契约 + 模板
|   |-- simulator/  player/  persona/  communication/  proxy/
|   |-- world/  execution/  format/  utils/  knowledge/
|   |-- agents/               # 只放四个 canonical 基类 + mixins
|   `-- platform/             # 12 个契约包（只定义，不实现）
|-- agent_library/            # ★ 具体 archetype 库：11 个实现 + defines
|-- examples/                 # ★ 3 个样例 + uTests + document-sources
|-- configs/                  # ★ TEMPLATES/full + 3 个样例配置
|-- app/                      # 可选 Streamlit 界面
|-- evaluation/               # 可选分析库（指标 / 验证 / 可视化）
|-- docs/                     # 设计、架构、契约、场景与实验规范
|-- tests/                    # 框架单元测试（不依赖 Ray）
|-- scripts/                  # 校验 / 审计脚本
|-- deploy/  third-part/      # 部署材料 / 历史参考
`-- setup.py  requirements*.txt
```

`EXPERIMENT/` 是运行产物目录（生成物，不入库）。

---

## 4. 框架模块

| 模块 | 职责 | 主要入口 |
|------|------|----------|
| `masim/simulator` | 加载配置、管理轮次/拓扑/Ray Actor、续跑 | `GeneralSimulator` / `GeneralSimulationRunner` / `run()` |
| `masim/player` | Agent 感知/决策/行动基类、账本 | `GeneralPlayer` / `Portfolio.apply_fill()` |
| `masim/persona` | 将 Player 封装为 Ray Actor | `PlayerPersona` |
| `masim/communication` | 消息编码/解码/传输 | `GeneralCommunicationChannel` / `build_message_from_info` |
| `masim/proxy` | 通信/存储/监控代理 | `SendReceiveProxy` / `StorageProxy` / `MonitoringProxy` |
| `masim/agents` | 四个 canonical 模板 + mixins | `CanonicalRulePlayer` / `CanonicalLLMPlayer` / `CanonicalRagPlayer` / `CanonicalMarketCoordinator` |
| `masim/format` | 订单 schema / 广播 schema / prompt / 最终化 | `order.py` / `broadcast.py` / `finalize.py` |
| `masim/execution` | 执行/结算策略（默认可插拔） | `FillModel` / `SelfFillModel` / `MarketPriceFillModel` |
| `masim/world` | 共享世界状态（版本提交 + 作用域） | `VersionedSharedState` |
| `masim/knowledge` | 文档加载、向量索引、RAG | `KnowledgeManager` |
| `masim/utils` | 配置、拓扑、RNG、Ray、结果读取 | `load_config` / `TopologyGraph` / `load_results` |
| `masim/platform` | 12 个模块的契约层（ABC + dataclass，只定义） | `masim/platform/*/base.py` |
| `agent_library` | 当前样例用到的 11 个具体 archetype | `finance/` `market/` |
| `evaluation` | 指标/验证/可视化的独立分析库 | `evaluation.finance` |

`masim/` 核心不得 import `agent_library/`、`app/` 或 `evaluation/`。
`agent_library/` 只依赖 `masim.agents` 的模板，不依赖 `app/`。新增具体 archetype 时，
同时补 `agent_library/<domain>/<stem>.py` 与 `agent_library/defines/<domain>/<kebab>.md`。

### 消息与状态

三层消息模型：`Info`（Player 业务内容）→ `Message`（加 sender/recipient/时间/优先级）
→ `SimPacket`（可记录可传输的编码包）。所有节点都是 Player；执行先后与通信方向由
`topology.yml` 的显式有向边决定（BFS 分层，层内并行、层间屏障）。

记录键必须是「轮次 + 轮内序号」：`msg_r{round:06d}_{seq:06d}` /
`turn_r{round:06d}_{seq:06d}`；`BlockBasedStoreManager` 的重复 key 是 update 语义。

---

## 5. 保留的 3 个样例

| 样例 | 领域 | 代表差异 | 机制 |
|------|------|----------|------|
| `AnchoringEffect` | 行为金融 | canonical 参考样例；4 种机制均走 canonical 模板；带 `metrics.py` | Rule / LLM / RuleLLM / Rag |
| `FlashCrash2010` | 市场微观结构 | 使用 `maker_taker_order` 决策 schema；HFT 做市/止损级联 | Rule / LLM / RuleLLM / Rag |
| `RumorSpread` | 意见与信息传播 | opinion 域；自定义 `llm_parser.py`；信息扩散与信念更新 | Rule / LLM / RuleLLM / Rag |

每个场景目录：`{domain}-{scenario}.md`、`simulation-bases.md`、`analysis-bases.md`、
`{Mechanism}/`（`players.py`、`analysis.py`、`run_*.py`，LLM 类机制另有 `prompts.py`）。
配置在 `configs/{Scenario}/{Mechanism}/`，由 `simulation.yml` 通过 `!include` 引用
`players.yml` / `persona.yml` / `topology.yml`。

`examples/uTests/<Part>/` 是按平台部件划分的验收测试（Agent/Time/Communication/Storage/
Execution/Observability/World/Config）；`examples/document-sources/` 是 Rag 变体共享的
文档语料与向量索引。

### 模板与运行

- 模板：`configs/TEMPLATES/full/`（`simulation.yml` / `players.yml` / `persona.yml` /
  `topology.yml`），覆盖四种机制的字段规则；
- 运行：`python examples/{Scenario}/{Mech}/run_*.py -c configs/{Scenario}/{Mech}/simulation.yml`
  - `--resume` 从已完成轮次 +1 继续；`--fresh` 清理后重跑；两者互斥；
  - `record_path` 已有数据且未指定二者时 fail-loud 拒绝启动；
  - `auto_checkpoint` 不是续跑状态恢复：`--resume` 的 agent 状态按配置重置；
  - 可选后端：`import masim` 与契约审计**不需要** `lmbase`；只有真正落盘记录时才需要。

---

## 6. 验证

```bash
python -m compileall -q masim examples scripts tests
python scripts/check_module_imports.py
python scripts/check_example_reexports.py
python scripts/check_project_paths.py
PYTHONPATH=. python -m unittest discover -s tests -t tests -p "test_*.py"
PYTHONPATH=. python -m unittest discover -s examples/uTests -t . -p "test_*.py"
python scripts/audit_scenario_contract.py --scope archetypes --no-legacy-info
python scripts/audit_scenario_contract.py --scope scenarios --scenario AnchoringEffect --no-legacy-info
python scripts/check_diagrams.py docs/design/diagrams
```

两套测试各司其职：

- `tests/` —— 框架单元测试（快，不依赖 Ray）；
- `examples/uTests/<Part>/` —— 按平台部件划分的验收测试，每个部件一个模块。

契约审计：`python scripts/audit_scenario_contract.py --scope {all|scenarios|archetypes}`。
CI 对 `AnchoringEffect` 与 archetype 库强制门禁；`docs/design/diagrams` 的 SVG
文字碰撞也由 CI 检查。验收三层：运行成功 → 结构成功 → 场景有效（进程 `SUCCESS`
≠ 场景有效）。

---

## 7. 文档索引

| 内容 | 位置 |
|------|------|
| 设计原理、取舍、能力矩阵（历史基线） | [`docs/design/README.md`](design/README.md) |
| 架构与运行时细节（图文） | [`docs/design/architecture.md`](design/architecture.md) |
| Player 逐条契约 | [`docs/framework-contract.md`](framework-contract.md) |
| 演进设计 D1–D10 | [`docs/hybrid-design/`](hybrid-design/README.md) |
| 平台模块清单 | [`docs/hybrid-design/discussion/07-platform-modules.md`](hybrid-design/discussion/07-platform-modules.md) |
| 落库映射 | [`docs/hybrid-design/discussion/11-module-refactor-mapping.md`](hybrid-design/discussion/11-module-refactor-mapping.md) |
| 工作约定（提交/验收/代码约定） | [`AGENTS.md`](../AGENTS.md) |
| 运行与产物结构 | [`docs/run-simulation.md`](run-simulation.md) / [`docs/save-structure.md`](save-structure.md) |
| 契约代码 | `masim/platform/*/base.py` |

> 推荐顺序：`docs/design/README.md` → `docs/design/architecture.md` → 本文 →
> `docs/framework-contract.md` → `docs/hybrid-design/`。

# MASim · 项目结构与当前设计总览

> 本文是**当前仓库的地图**：目录、模块、保留的样例、配置与运行方式。
> 设计原理见 [`docs/design/README.md`](design/README.md)，运行时细节见
> [`docs/design/architecture.md`](design/architecture.md)，Player 契约见
> [`docs/framework-contract.md`](framework-contract.md)。
>
> **当前分支（`simu-improve`）为收缩后的最小框架**：只保留 `masim/` 基础模块、
> **3 个代表性样例**和一份配置模板。`agent_library/`、`evaluation/`、`tests/`、
> `app/`、`scripts/` 等已整体移除（archetype 已内嵌在 AnchoringEffect 样例中）。
> 历史文档中的 45 场景 / 209 archetype 等数字是**收缩前基线**，仅用于说明设计
> 背景，不代表当前目录内容。

---

## 1. 当前状态

**MASim 是一个 Player → Persona → Proxy 三层抽象的多智能体模拟框架**：平台只做通用
机制（时间、拓扑、消息、状态、观测、执行接缝），金融/社会等由使用者通过
`examples/` 实现。

当前仓库只保留：

- **框架核心** `masim/`：`player/`、`persona/`、`proxy/`、`communication/`、
  `simulator/`、`agents/`、`format/`、`execution/`、`knowledge/`、`utils/`、
  `platform/`（11 个契约包）；
- **3 个样例**：`AnchoringEffect`、`FlashCrash2010`、`RumorSpread`（每个
  Rule / LLM / RuleLLM / Rag 四种机制）；
- **模板**：`configs/TEMPLATES/full/`（四份配置骨架）；
- **RAG 语料**：`examples/document-sources/`。

---

## 2. 核心执行链

```text
YAML 配置
  -> GeneralSimulator 创建 Ray Actor
  -> PlayerPersona 托管 Player 与基础设施代理
  -> Player 执行 perceive -> decide -> act (-> on_fill)
  -> Communication/Proxy 路由 Agent 消息
  -> Storage 保存逐轮状态和通信记录
```

每轮按拓扑层级执行三阶段：`execute`（同层并行决策）→ `collect`（汇聚结果与待发消息）
→ `dispatch`（按拓扑投递）。屏障在层与层之间；时间语义是 `round / level / step`，
不是墙钟。

**Player 生命周期契约**：Player 由 canonical 基类派生，只实现
`decide_order()` / prompt / `on_fill()` / `on_market_data()` 等扩展点，不 override
`perceive()/decide()/act()`。四条 canonical 基类在 `masim/agents/`：
`CanonicalRulePlayer`、`CanonicalLLMPlayer`、`CanonicalRagPlayer`、
`CanonicalMarketCoordinator`。完整契约见 [`docs/framework-contract.md`](framework-contract.md)。

---

## 3. 顶层目录（当前）

```text
multiagent-simulation/
|-- masim/                    # ★ 平台：运行时 + 契约 + 模板
|   |-- simulator/  player/  persona/  communication/  proxy/
|   |-- execution/  format/  utils/  knowledge/
|   |-- agents/               # 四个 canonical 基类 + mixins
|   `-- platform/             # 11 个契约包（只定义，不实现）
|-- examples/                 # ★ 3 个样例 + document-sources
|-- configs/                  # ★ TEMPLATES/full + 3 个样例配置
|-- docs/                     # 设计、架构、契约、运行文档
|-- README.md  AGENTS.md  setup.py  requirements*.txt
`-- LICENSE  description.txt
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
| `masim/agents` | 四个 canonical 模板 + mixins | `CanonicalRulePlayer` 等 |
| `masim/format` | 订单 schema / 广播 schema / prompt / 最终化 | `order.py` / `broadcast.py` / `finalize.py` |
| `masim/execution` | 执行/结算策略（可插拔） | `FillModel` / `SelfFillModel` / `MarketPriceFillModel` |
| `masim/knowledge` | 文档加载、向量索引、RAG | `KnowledgeManager` |
| `masim/utils` | 配置、拓扑、RNG、Ray、LLM 解析 | `load_config` / `TopologyGraph` |
| `masim/platform` | 11 个模块的契约层（ABC + dataclass，只定义） | `masim/platform/*/base.py` |

`masim/` 是平台核心，不得 import `examples/`。样例可以 import `masim`。

新样例的 concrete archetype 直接放在该样例目录下（参见
`examples/AnchoringEffect/archetypes/`）；平台不携带任何具体 archetype。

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
| `AnchoringEffect` | 行为金融 | canonical 参考样例；`archetypes/` 内嵌 10 个具体 archetype | Rule / LLM / RuleLLM / Rag |
| `FlashCrash2010` | 市场微观结构 | `maker_taker_order` 决策 schema；HFT 做市/止损级联 | Rule / LLM / RuleLLM / Rag |
| `RumorSpread` | 意见与信息传播 | opinion 域；自定义 `llm_parser.py`；信念扩散 | Rule / LLM / RuleLLM / Rag |

每个场景目录：`{domain}-{scenario}.md`、`simulation-bases.md`、`{Mechanism}/`
（`players.py`、`run_*.py`，LLM 类机制另有 `prompts.py`）。配置在
`configs/{Scenario}/{Mechanism}/`，由 `simulation.yml` 通过 `!include` 引用
`players.yml` / `persona.yml` / `topology.yml`。

样例的分析脚本（`analysis.py`）与共享 `evaluation/` 库已在本轮清理中移除；当前样例
只负责模拟运行与结果落盘。

### 模板与运行

- 模板：`configs/TEMPLATES/full/`（`simulation.yml` / `players.yml` / `persona.yml` /
  `topology.yml`），覆盖四种机制的字段规则；
- 运行：`python examples/{Scenario}/{Mech}/run_*.py -c configs/{Scenario}/{Mech}/simulation.yml`
  - `--resume` 从已完成轮次 +1 继续；`--fresh` 清理后重跑；两者互斥；
  - `record_path` 已有数据且未指定二者时 fail-loud 拒绝启动；
  - `auto_checkpoint` 不是续跑状态恢复：`--resume` 的 agent 状态按配置重置；
  - 可选后端：`import masim` 不需要 `lmbase`；只有真正落盘记录时才需要。

---

## 6. 验证

仓库不再携带测试套件与校验脚本。最小 smoke check：

```bash
python -m compileall -q masim examples
PYTHONPATH=. python - <<'PY'
import importlib, pathlib
for path in pathlib.Path("examples").rglob("*.py"):
    if "__pycache__" not in path.parts:
        importlib.import_module(path.with_suffix("").as_posix().replace("/", "."))
import masim
print("imports OK")
PY
```

真实运行用 `-r 1 --fresh` 跑一个 Rule 等价的短冒烟即可。

---

## 7. 文档索引

| 内容 | 位置 |
|------|------|
| 设计原理、取舍、能力矩阵（历史基线） | [`docs/design/README.md`](design/README.md) |
| 架构与运行时细节（图文） | [`docs/design/architecture.md`](design/architecture.md) |
| Player 逐条契约 | [`docs/framework-contract.md`](framework-contract.md) |
| 演进设计 D1–D10 | [`docs/hybrid-design/`](hybrid-design/README.md) |
| 工作约定 | [`AGENTS.md`](../AGENTS.md) |
| 运行与产物结构 | [`docs/run-simulation.md`](run-simulation.md) / [`docs/save-structure.md`](save-structure.md) |
| 契约代码 | `masim/platform/*/base.py` |

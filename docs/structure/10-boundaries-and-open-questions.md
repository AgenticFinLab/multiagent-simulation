# 10 · Boundaries and Open Questions

## 1. 当前边界（有意不做的）

`simu-improve` 的这轮收缩把 MASim 缩减为领域无关基础框架：

- 已删除：`examples/`、`configs/`、`agent_library/`、`evaluation/`、`tests/`、
  `app/`、`scripts/`、`masim/agents/`、`masim/format/`、`masim/execution/`、
  `masim/knowledge/`、`masim/player/portfolio.py` 等；
- 不在核心中的概念：订单/成交、现金与持仓、市场、archetype、提示词、RAG、
  Agent 模板、analysis/evaluation；
- 核心只提供：Player 行为契约、Persona actor 外壳、三个 Proxy、通信层、
  轮次/拓扑/配置调度、通用工具。

这些删除是当前分支的选择，不代表这些能力永远不需要；它们应当在后续升级时
经过设计再决定放在哪一层。

## 2. 代码中已经明确的限制

| 限制 | 代码事实 | 影响 |
|------|----------|------|
| resume 不恢复状态 | `run(resume=True)` 只跳过已完成轮次；`save_state/load_state` 无调用方 | 中断后 actor 从配置重新初始化，连续状态不保留 |
| 同层/反馈边就绪 | `GeneralPlayer.is_received_ready` 默认要求全部 `expected_senders` 已到齐 | 同层边或回边需要 override；否则会 `RuntimeError` |
| 消息优先级未生效 | `MessagePriority` 被定义、序列化；投递按 `by_recipient` 顺序批处理 | 没有优先级队列/抢占 |
| 超时/压缩/大小上限未生效 | `SendReceiveConfig` 有 `message_timeout_ms`、`enable_compression`、`max_message_size_bytes`（以及 `record_path` / `is_record_messages`）字段 | 当前代理不读取它们，不会按它们限流、压缩或记录 |
| schema 默认值不回写 | `validate_simulation_config()` 只 `model_validate` 后返回原 dict；`communication.record_messages` / `message_block_size` 的默认值不会出现在 raw dict 中 | 省略这两个键时 `GeneralCommunicationChannel` 会 `KeyError`，需要显式写全 |
| diagram interval 键必须存在 | `save_diagram_interval` 在 schema 中可选（默认 `None`），但 `run_round()` 直接读取 `config.setting["save_diagram_interval"]` 并与 `0` 比较 | 省略或为 `None` 会在轮尾出错；应显式设为非负整数（`0` 关闭） |
| `from_config()` 不校验 | `BaseSimulationRunner.from_config()` 只 `load_config` 后直接构造 `SimulationConfig`，不调用 schema 校验 | 程序化入口需要自己调用 `validate_simulation_config()` |
| checkpoint 未接线 | `StorageConfig` 有 `checkpoint_dir`，`BaseProxy` 文档提到 checkpoint | 当前没有自动 checkpoint/restore |
| `ProxyResult` 未统一使用 | `ProxyResult` 在基类定义并导出，但具体 Proxy 的常用方法直接返回值/副作用 | 结果包装还不是统一约定 |
| `RESOURCE` 枚举保留 | `ProxyType.RESOURCE` 还在，`ResourceProxy` 已删 | 只是预留槽位 |
| 动态拓扑需手工通知 | 改 `topology.graph` 后要 `invalidate_levels_cache()` + `_update_actor_topology_slices()` | 漏掉会让调度使用旧层级/旧 handles |
| `run()`/`run_round()` 状态耦合 | 直接调用 `run_round()` 的嵌入方要自己处理 bootstrap、history、metrics 初始化 | 嵌入路径比 `run()` 更易遗漏 |

## 3. 值得在升级时重新讨论的设计点

1. **生命周期与状态恢复**：`save_state/load_state` 存在但未接入 resume；是否在
   actor 侧持久化 Player 状态，是一个跨 Persona/Proxy/Simulator 的决定。
2. **就绪语义**：当前就绪是"全部 expected_senders 到齐"的硬门槛；同层通信、
   可选依赖、输入滞后如何处理，需要统一的策略接口。
3. **消息语义**：priority/timeout/compression/max size 现在只是字段；是否引入
   调度语义，以及它们是框架机制还是领域策略。
4. **通用性 vs 可用性**：核心没有默认的 Player / domain 示例（已删除），
   下游需要自己提供 Player 类和配置。
5. **观测的边界**：`RunMetrics` 观察 driver 侧；actor 侧是 `MonitoringProxy`；
   两者是否需要统一的 trace/关联 ID。
6. **检查点与 block store**：`lmbase` 是外部依赖，当前只通过
   `utils/store_backend.py` 懒加载；记录键冲突问题已有约束，但还没有全局的
   写入冲突检测。

## 4. 文档维护约定

- 新增/修改模块时，本文档目录里相应文件的**路径、入口符号**要同步；
- “当前代码”与“历史设计”必须区分：`docs/structure/design/` 是收缩前的历史文档，
  不能当作当前行为依据；
- 仅把已经存在的行为写进“已实现”。未完成的能力只能写进本文件的边界/开放问题。

# 01 · Design Principles

这里的原则不是另起一套规范，而是从当前 `masim/` 的实现和接口中归纳出来的。
每条都给出代码依据；如果以后升级框架，先判断要保留还是替换哪一条。

## P1 · 行为契约：Player 由输出定义

Player 的本质是"能按 `perceive → decide → act` 产出 `Action`"，不按领域角色
（traders / market / observer）分类。`BasePlayer` 把这条链路定义成抽象方法，
`GeneralPlayer` 给出最小可用的默认实现。
依据：[`player/base.py`](../../masim/player/base.py)、[`player/general.py`](../../masim/player/general.py)。

**推论**：`PayloadType` 声明为 dict / ndarray / bytes（`Action`/`LocalObservation`
的运行时校验额外接受 list；`Info` 不做运行时校验）。Action 描述"做什么"，
不依赖具体领域语义。

## P2 · 三层抽象：What / When / How

- Player（What）：行为与私有状态。
- Persona（When）：Simulator 唯一直接调用的对象，负责一次 `operate()` 的时机、
  就绪和聚合返回；内部的 Player 不暴露给 Simulator。
- Proxy（How）：消息队列、存储、监控等基础设施；由 Persona 组合，不靠继承。
- Simulator：只做编排（轮次、拓扑、actor 生命周期），不直接访问 Player。

依据：[`persona/base.py`](../../masim/persona/base.py)、[`persona/general.py`](../../masim/persona/general.py)、
[`proxy/base.py`](../../masim/proxy/base.py)、[`simulator/general.py`](../../masim/simulator/general.py)。

## P3 · 所有权边界要清晰

| 东西 | 唯一 owner | 说明 |
|------|------------|------|
| Player 内部状态 | Player | `self.state.custom_state` 由 Player 自己读写 |
| 消息收发队列 | `SendReceiveProxy` | Player 只能通过 Persona 的投递拿 Info |
| 消息/轮次记录 | `StorageProxy` | 按 player id 分目录，经 Persona 写入 |
| 监控事件/指标 | `MonitoringProxy` | HistoryBuffer 热+冷，Persona shutdown 时 flush |
| 线的编码与投递 | `CommunicationChannel` | Simulator 持有；不碰 Player 的业务状态 |
| 拓扑、轮次、actor handles | `GeneralSimulator` | actor 只拿自己的局部切片 |

代理对 owner 使用弱引用（`BaseProxy.owner_ref`），避免 owner ↔ proxy 的循环引用。
依据：[`proxy/base.py`](../../masim/proxy/base.py) 的 `BaseProxy`。

## P4 · 拓扑即顺序与权限

`topology.yml` 的显式有向边同时表达两件事：谁可以给谁发消息，以及谁先执行。
`TopologyGraph.get_execution_levels()` 从 `sources` 做 BFS 分层；同层并行，层间
屏障；没有显式 `sources` 时所有 player 放在同一层。不提供隐式广播或隐式邻居。

Simulator 只把 **局部切片**（`targets` / `senders`）和该 actor 的目标 handles
下发给每个 Persona，避免每个 actor 拷贝整张图。拓扑可变，但改图后必须
`invalidate_levels_cache()` 并通过 `_update_actor_topology_slices()` 推送新切片。
依据：[`utils/topology.py`](../../masim/utils/topology.py)、[`simulator/general.py`](../../masim/simulator/general.py)。

## P5 · 逻辑时间与层级屏障

时间语义是 `round → level → step`，不是墙钟。一轮对每个 level 依次执行
`execute → collect → dispatch`；`dispatch` 的 Ray 投递全部完成才进入下一层。
因此同轮内"先低层、后高层"，下一轮又是同一套确定顺序。
`ExecutionClock` 只用于观测耗时，不参与调度。

依据：[`simulator/base.py`](../../masim/simulator/base.py) 的 `ExecutionClock`、
[`simulator/general.py`](../../masim/simulator/general.py) 的 `run_round()`。

## P6 · Fail loud，不做静默降级

代码里的硬失败点包括：

- `PlayerPersona.operate()` 就绪检查失败 → `RuntimeError`（不是等待或继续）；
- `GeneralCommunicationChannel.encode_and_deliver()` 收件人缺失 → `KeyError`，
  空 recipient → `ValueError`（不静默丢消息）；
- `run()` 发现 `record_path` 已有已完成轮次但既不 `resume` 也不 `fresh` → 拒绝运行；
- 配置形状错误由 `validate_simulation_config()` 在启动 Ray actor 之前报告；
- 每个 `player` 配置必须提供 `num_instances`，否则 `expand_player_instances()` 直接报错。

依据：[`persona/general.py`](../../masim/persona/general.py)、
[`communication/general.py`](../../masim/communication/general.py)、
[`simulator/general.py`](../../masim/simulator/general.py)、
[`simulator/config_schema.py`](../../masim/simulator/config_schema.py)、
[`utils/config.py`](../../masim/utils/config.py)。

## P7 · 配置在边界处显式校验

运行时 `SimulationConfig` 是宽松的 dataclass；入口额外用 pydantic 的
`SimulationConfigSchema` 校验：`setting`（`name`、`record_path`、
`round_history_limit`、`total_rounds`）、`topology`（`type`、`sources`、
`connections`）、`communication.storage_path`、非空 `players` 等。schema 允许未知
字段，方便使用者携带扩展配置；根级未知字段会被拒绝。

`load_config()` 负责 `!include`（相对 include 文件所在目录解析）、`${VAR}` /
`${VAR:-default}` 环境变量插值和 `num_instances` 展开；展开会同步改写 topology
里的 `sources` / `connections`。`load_class()` 支持 `module:Class` 与
`module.Class` 两种写法。
依据：[`simulator/config_schema.py`](../../masim/simulator/config_schema.py)、
[`utils/config.py`](../../masim/utils/config.py)。

## P8 · 接口与实现分离

各模块的 `base.py` 保持抽象定义（ABC、dataclass、文档、方法体 `...`）；`general.py`
放可运行的默认实现。Player、Persona、Proxy、CommunicationChannel、Simulator
各自都有一条 `base.py → general.py` 的层次。新增行为优先扩展子类或组合，而不是
把领域逻辑写进基类。

依据：[`player/base.py`](../../masim/player/base.py)、
[`persona/base.py`](../../masim/persona/base.py)、
[`simulator/base.py`](../../masim/simulator/base.py)、
[`communication/base.py`](../../masim/communication/base.py)。

## P9 · 规模感知，但观测不改变行为

- setup 时只分发局部拓扑切片和按目标过滤后的 handles；
- `phase_collect()` 用一次 `ray.get()` 收齐本层所有 `operate()` 的
  `(TurnResult, pending_infos)`；
- `GeneralCommunicationChannel` 把收件人相同的消息合并成一次 `receive_batch`
  （按 512 条分块），减少 Ray RPC 数并固定批内顺序；
- `HistoryBuffer` 用热 deque + 冷块存储限制内存；
- `RunMetrics` 只记录计时和计数，不参与业务状态。

依据：[`simulator/general.py`](../../masim/simulator/general.py)、
[`communication/general.py`](../../masim/communication/general.py)、
[`utils/history.py`](../../masim/utils/history.py)、[`simulator/metrics.py`](../../masim/simulator/metrics.py)。

## P10 · 状态演进：读取热数据、持久化冷数据

`HistoryBuffer` 把最近若干条放在内存 deque，溢出条目写入
`BlockBasedStoreManager`；`Player.shutdown()` 会把 `custom_state` 里的
HistoryBuffer flush 一次。`StorageProxy` 的轮次/消息记录按 player id 隔离目录，
`setting.record_path` 是 Persona 侧 storage/checkpoint/monitoring 路径的唯一来源
（由 Simulator 派生）；channel 的 `communication.storage_path` 是另一个独立配置项。

依据：[`utils/history.py`](../../masim/utils/history.py)、
[`proxy/general.py`](../../masim/proxy/general.py)、[`simulator/general.py`](../../masim/simulator/general.py)。

---

## 这些原则目前的取舍

- **跨层不透明**：Simulator 不调用 Player 的方法，只调用 Persona；调试时要在
  actor 内看 Player 状态。
- **显式拓扑**：新增交互必须改 `topology.yml`，不会自动发现邻居。
- **逻辑时间**：一轮被最慢的 actor 拖住；核心不实现超时/降级。
- **fail-loud**：错误直接抛，配置或拓扑问题会中断整次 run。
- **领域无关**：核心不提供订单、成交、市场、现金等概念；这些需要在下游层实现。

这些正是后续升级时要讨论的边界，见
[10-boundaries-and-open-questions.md](10-boundaries-and-open-questions.md)。

# 16 · Config Field Consumption Map

以当前代码的实际读取点为准。状态说明：

- **runtime**：改变运行时行为；
- **compile**：进入 `Topology` 编译/校验结果，但当前运行时不会按它执行；
- **metadata**：只记录或展示，不影响调度；
- **schema-only**：schema 接受，当前 core 没有读取点。

## 顶层块

| 字段 | 读取方 | 状态 |
|---|---|---|
| `setting.name` | actor 命名 / run manifest / topology 默认 id | runtime |
| `setting.record_path` | `HistoryBuffer`、storage/monitoring/checkpoint 派生路径、manifest、progress | runtime |
| `setting.round_history_limit` | `HistoryBuffer(entry_limit=...)` | runtime |
| `setting.total_rounds` | 轮次循环、`compile_topology(..., total_rounds)` | runtime |
| `setting.seed` | 注入 `PlayerConfig.extras["seed"]`，写入 metrics | runtime |
| `setting.description` | 无 core 读取点 | metadata |
| `setting.save_diagram_interval` | 轮尾拓扑图限流 | runtime |
| `communication.storage_path` | `CommunicationChannel` 消息落盘 | runtime |
| `communication.record_messages` | 是否记录编码消息 | runtime |
| `communication.message_block_size` | message `BlockBasedStoreManager` | runtime |
| `ray.namespace` | `ensure_ray` | runtime（必填） |
| `ray.num_cpus` / `num_gpus` / `object_store_memory` / `address` / `logging_level` / `runtime_env` | `ensure_ray` 传给 `ray.init` | runtime（可选） |
| `ray.actor_options` | `GeneralSimulator._launch_node_actors` 只接受 `max_restarts` / `max_task_retries` / `max_concurrency` | runtime（白名单） |
| `environment.dotenv_path` / `workspace` | 当前 `GeneralSimulator` 不读取 | schema-only |
| `simulation_id` | `SimulationConfig`；未给则生成 | runtime（可选） |

## players

| 字段 | 读取方 | 状态 |
|---|---|---|
| `name` | `NodeSpec.name`、`PlayerConfig.name` | runtime |
| `num_instances` | `load_config()` 实例展开 | runtime |
| `class` | `load_class()` → Player 类 | runtime |
| `config.identity` | `PlayerConfig.identity`、Node id 校验、storage/actor 身份 | runtime（必填且等于最终 key） |
| `config.role` | 仅写入 run manifest；当前 core 无调度分支 | metadata |
| `config.steps_per_turn` | `GeneralPlayer.turn` 循环次数 | runtime |
| `config.group_tags` | `PlayerConfig.group_tags` / `in_group()` | runtime（Player API） |
| `config.extras` | Player 自由配置；`seed` 和 `capabilities` 有内置读取 | runtime（应用契约） |
| `config` 其他键 | 传给 `PlayerConfig(**...)`，未知键会 `TypeError` | 不支持；应用专用字段放 `extras` |
| `node_actor.proxy.storage.record_rounds` / `turn_block_size` | `StorageProxy` | runtime |
| `node_actor.proxy.storage.record_path` | Simulator 按 `setting.record_path` 覆盖派生；`StorageProxy` 再拼 `<player_id>/` | runtime（不要手写） |
| `node_actor.proxy.storage.checkpoint_dir` | Simulator 派生该值，但当前没有 checkpoint/restore 调用链 | compile / 未消费 |
| `node_actor.proxy.monitoring.monitor_hot_limit` | `MonitoringProxy` 的 HistoryBuffer | runtime |
| `node_actor.proxy.monitoring.record_path` | 由 setting 派生覆盖，`MonitoringProxy` 写入 | runtime（不要手写） |
| `node_actor.proxy.communication` | `SendReceiveConfig` 被接受，但投递路径当前不读取其时序/压缩等字段 | schema-only |
| Proxy 基类 `backend` / `retry_policy` / `extras` | 数据类接受，当前 proxy 代码不读取 | schema-only |
| `node_actor` 缺省 | Simulator 补齐 storage/monitoring 路径与空 communication block | runtime |

## topology

| 字段 | 读取方 | 状态 |
|---|---|---|
| `type` | `compile_topology` 只检查非空字符串；当前没有按类型分支 | metadata |
| `sources` | `compile_topology` 建立零入度入口并校验精确匹配 | compile |
| `connections` | 编译成 `EdgeSpec(source_port → target_port)` | compile |
| `nodes.<id>.input_ports` / `output_ports` | `_parse_ports` → `NodeSpec`/`PortSpec` 与端口引用校验 | compile（当前 Node 仍是单 mailbox，不按端口收发） |
| `nodes.<id>.input_ports[].required` / `policy_class` / `policy_config` | 编入 `PortSpec`；`policy_class` 当前不加载、不执行 | compile（policy 未执行） |
| `controller` | 由 Simulator `load_class` 实例化；`initial_decision` / `decide` 参与 dispatch 过滤与 expected senders | runtime |
| `round.num_rounds` | 与 `setting.total_rounds` 必须相等；传给 controller | compile / runtime |
| `round.transition_controller` | 由 Simulator 实例化并调用 | runtime |
| `round.round_envelope_routes` | 编译并校验为 `RoundEnvelopeRoute`；Simulator 当前不按它自动生成 envelope | compile |
| `id` / `name` | 写入 `Topology.id` / `.name`；当前无运行时分支 | metadata |
| `output_ports` | 编译并校验为 `NodePortRef`；当前 Simulator 尚未消费 | compile |
| `EdgeSpec.transform` | 数据类有字段，但 `connections` 编译器没有赋值入口 | 未实现 |

## 模块间关联约束（校验层）

- `topology.sources` / `connections` / `topology.nodes` 的 node id 必须存在于 `players`；
- `players[*].config.identity` 必须等于展开后的 player key；
- `topology.round.num_rounds` 若提供，必须等于 `setting.total_rounds`；
- `compile_topology()` 继续校验端口引用、重复边、环路、可达性和 `output_ports` /
  route 的实际 port 存在性；
- controller `class` 由 `load_class()` 解析，`controller_config` 作为构造函数 kwargs；
- `round.transition_controller` 与 `controller` 都在 `GeneralSimulator.setup()` 中创建。

模板当前只使用有效且路径闭合的字段；对 `compile` 或未实现的字段在
[`configs/_template/topology.yml`](../../configs/_template/topology.yml) 中明确注释。

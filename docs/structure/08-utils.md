# 08 · Utils

入口：[`masim/utils/config.py`](../../masim/utils/config.py)、
[`masim/utils/topology_graph.py`](../../masim/utils/topology_graph.py)、
[`masim/utils/history.py`](../../masim/utils/history.py)、
[`masim/utils/ray_utils.py`](../../masim/utils/ray_utils.py)、
[`masim/utils/store_backend.py`](../../masim/utils/store_backend.py)。

## 1. 配置加载：config.py

- `!include`：`IncludeLoader` 继承 `yaml.SafeLoader`；include 路径相对于**当前
  被加载文件**所在目录解析，缺少文件抛 `FileNotFoundError`；
- 环境变量：`${VAR}` 要求存在；`${VAR:-default}` 提供默认值；递归处理 dict/list/str；
- `expand_player_instances(config)`：每个 player 必须写 `num_instances`；
  - `n == 1` 保留原 key；
  - `n > 1` 生成 `<key>_1..<key>_n`，`name` 变成 `<name> 1..n`；
  - 同时改写 `topology.sources` 与 `topology.connections` 两组 key；
  - `topology.nodes`、`topology.output_ports`、`topology.round.round_envelope_routes`
    不会自动展开：涉及多实例时需使用展开后的 `<key>_N`；
  - 在 `load_config()` 末尾自动调用；`validate_config()` 是 legacy pre-check
    （不被 GeneralSimulator 调用，当前入口用 `validate_simulation_config()`）；
- `load_class(path)`：支持 `module:Class` 和 `module.Class`，直接
  `importlib.import_module` 后取属性；模块不存在时让 `ImportError` 冒泡；
- `build_connection_matrix(config)`：根据 topology 返回邻接集合，供工具/展示使用；
- `setup_logging()`：统一 logging 配置。

`load_config(path, env_interpolate=True)` 返回普通 dict。

## 2. 旧版拓扑辅助：TopologyGraph

当前编译后的拓扑是 `masim/topology` 的 `Topology`（见 [13-topology.md](13-topology.md)）。
`utils/topology_graph.py` 的 `TopologyGraph` 仅供旧 API/可视化使用：

- 输入 `topology_config`：`{connections: {sender: [targets]}, sources: [...]}`；
- `get_targets(id)` / `get_senders(id)` / `can_send(a,b)` / `get_all_players()`；
- `get_execution_levels()` 仍是旧的 BFS 实现，不应作为新调度语义；
- `save_round_diagram(dir, round_num)`：用 networkx/matplotlib 画执行图，
  与上次边集合 hash 相同时跳过重复渲染。`Topology.save_round_diagram()` 内部
  使用这个入口。

## 3. HistoryBuffer

`HistoryBuffer(folder, entry_limit, block_size=...)` 是"热 deque + 冷块存储"：

- 最近 `entry_limit` 条留在内存 deque（`buffer.hot`）；新 append 溢出时把旧条目
  写到 `BlockBasedStoreManager` 的冷文件；
- `append(item)`、`flush()`、`get_all()`、索引/切片访问、`len()`；
- `create_history_buffer(...)` 是便捷工厂；
- 用于 MonitoringProxy 的 metrics/events 和 Player 自定义的时间序列。

`store_backend.py` 提供 `BlockBasedStoreManager` 的懒加载代理：模块 import 时
不要求 `lmbase` 已安装；第一次真正构造 store 时才导入并给出安装提示。

## 4. Ray 工具：ray_utils.py

- `ensure_ray(config)`：未初始化时 `ray.init(...)`；已初始化但 namespace 不同的
  情况会按配置处理；
- `get_actor_name(simulation_name, player_id)`：生成确定的 actor 名；
- `_resolve_num_cpus` / `_resolve_object_store_memory`：按配置/null 自动推导，
  支持 `MASIM_RAY_NUM_CPUS` 等环境变量。

这些工具只负责资源与命名，不持有仿真状态。

## 5. 目录关系和依赖

主要内部依赖方向：

```text
simulator/general_simulator.py → simulator.base / metrics / resume_scanner /
                                config_schema / topology / node_actor /
                                communication / player.base / utils
simulator/base.py              → utils.history
topology/base.py               → utils.topology_graph (legacy visualization)
node/node.py                   → communication.json_channel / node.base /
                                player.base / topology.base
node_actor/node_actor.py       → node / node_actor.base / player.base /
                                proxy / topology.base
player/general_player.py       → player.base / utils.history
proxy/send_receive_proxy.py    → communication.base / player.base / proxy.base
proxy/storage_proxy.py         → proxy.base / utils.store_backend
proxy/monitoring_proxy.py      → proxy.base / utils.history
communication/base.py          → utils.store_backend
communication/json_channel.py  → communication.base
```

`utils` 不 import 任何上层模块（player/node_actor/simulator），这是避免循环依赖的
基本纪律。`topology/compiler.py` 只依赖 `topology.base`；controller 类的加载由
Simulator 调用 `load_class()` 完成。

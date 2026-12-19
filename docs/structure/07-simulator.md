# 07 · Simulator

入口：[`masim/simulator/base.py`](../../masim/simulator/base.py)、
[`masim/simulator/general.py`](../../masim/simulator/general.py)、
[`masim/simulator/config_schema.py`](../../masim/simulator/config_schema.py)、
[`masim/simulator/metrics.py`](../../masim/simulator/metrics.py)、
[`masim/simulator/resume_scanner.py`](../../masim/simulator/resume_scanner.py)。

## 1. 配置对象与校验

`SimulationConfig`（`simulator/base.py`）是运行时 dataclass：
`setting`、`ray`、`players`、`topology`、`environment`、`communication`，以及
运行时生成的 `simulation_id`（`sim_<timestamp>_<8位uuid>`）。

入口处的 schema 校验（`config_schema.py`）：

| block | 必填/要点 |
|-------|-----------|
| `setting` | `name`、`record_path`、`round_history_limit`、`total_rounds`；`seed` 可选；`save_diagram_interval` 在 schema 里可选，但 `run_round()` 直接读取该键并按整数比较（见边界文档） |
| `topology` | `type`、非空 `sources`、`connections`（sender → targets） |
| `communication` | `storage_path`；`record_messages`、`message_block_size` 有默认 |
| `players` | 非空；每项需 `name`、`num_instances`、`class`（别名 `class:`），可带 `config`、`persona` |
| `ray` / `environment` | 透传配置 |

`SimulationConfigSchema` 的根级 `extra="forbid"`；子 block 允许扩展字段。
`validate_simulation_config(raw)` 只校验不修改；`load_and_validate_config(path)`
是 load + validate + 构造 dataclass 的便捷函数。

`load_config()` 在 validation 之前已经完成：`!include`、环境变量插值、
`num_instances` 展开（包括 topology 引用同步展开）。

注意：pydantic 只校验、不把 schema 默认值写回原始 dict；`run()` 会调用
`validate_simulation_config()`，但 `BaseSimulationRunner.from_config()` 不会自动
校验。程序化入口应显式调用校验，并确保 `setting`/`communication` 的可选键确实存在。

## 2. GeneralSimulator 的 setup

- `ensure_ray(config.ray)` 初始化/连接 Ray；
- `TopologyGraph(config.topology)`；
- `_launch_player_personas()`：逐 player 构造 `PlayerConfig`（`setting.seed` 注入
  `extras["seed"]`），从 `setting.record_path` 派生每个 player 的
  storage/checkpoint/monitoring 路径，然后创建 `ray.remote(PlayerPersona)` actor；
- 并发 `initialize()` 所有 Persona；
- `_setup_topology()`：先发局部 `{targets, senders}` 切片，再发已过滤的 peer
  handles，最后画 round 0 拓扑图；
- 创建 `RunMetrics`，记录拓扑形状并启动计时。

`derive_persona_output_paths(record_root, player_id)` 的约定：`record_path` 是
storage 的记录根目录，`checkpoints/` 和 `monitoring/` 是同级的兄弟目录；
有 `player_id` 时再按 player 命名空间分目录，避免块存储 key 冲突。

## 3. 轮次执行接口

- `phase_execute(round_num, level_handles, **kwargs)`：对该层 actor 逐个发起
  `handle.operate.remote(round_num, level=..., bootstrap=...)`，返回 futures；
- `phase_collect(execute_result)`：一次 `ray.get()` 收集 `(TurnResult, infos)`，
  返回 `turn_results`、`all_info_lists` 和 `collect_ms`；
- `phase_dispatch(all_info_lists)`：把每组 `{info, sender_id, target_ids, round_num}`
  构建为 Message，交给 `GeneralCommunicationChannel.encode_and_deliver()`，并
  `ray.get()` 等全部投递完成；
- `run_round(round_num)`：对每个 BFS level 顺序跑上述三阶段，轮尾记录 metrics、
  限流画拓扑图、追加 history、写 `.masim-progress.json`；
- `run(resume=False, fresh=False)`：处理续跑/清理、写 manifest、循环 run_round、
  flush 历史与 metrics；
- `shutdown()`：优雅关闭 actor 与 Ray。

### 动态拓扑

`BaseSimulator.update_topology(round_num)` 是每轮开始前的扩展钩子（默认 no-op）。
子类要改图时：

1. 修改 `self.topology.graph`（或重新赋值 topology）；
2. `self.topology.invalidate_levels_cache()`；
3. 调用 `self._update_actor_topology_slices(affected_ids)` 把新切片与 handles
   下发到 actor。

## 4. Runner / CLI

`BaseSimulationRunner` 负责 `from_config(path)` → `execute(resume, fresh)`：
`setup()` → `run()` → `shutdown()`（`finally` 保证异常时也 shutdown）。
`GeneralSimulationRunner` 绑定 `GeneralSimulator`。

`masim.simulator.general.run(scenario=..., default_config=..., variant=None,
phenomenon=None, load_env=True)` 是 CLI 入口：解析 `-c/--config`、`-r/--rounds`、
`--resume`、`--fresh`，加载、校验并构造 `SimulationConfig` 后执行 runner。
`run()` 打印 banner，失败时打印 traceback 并重新抛出。

`GeneralSimulator` 的状态：`SimulatorStatus` 有 `INITIALIZING`/`READY`/`RUNNING`/
`PAUSED`/`TERMINATED`/`ERROR`，`RoundPhase` 有 `PENDING`/`EXECUTING`/`COMPLETE`。
`ExecutionClock` 只记录墙钟耗时用于观测，不参与调度。

## 5. 可扩展点

- 继承 `GeneralSimulator`，重写 `update_topology` 实现动态拓扑；
- 实现 `BaseSimulator` / `BaseSimulationRunner` 的另一套编排器；
- 通过 `BaseSimulationRunner.from_config` 接自己的启动入口；
- 替换 `CommunicationChannel`（Simulator 持有），不需要改 Player。

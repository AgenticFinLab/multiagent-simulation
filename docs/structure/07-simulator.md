# 07 · Simulator

入口：[`masim/simulator/base.py`](../../masim/simulator/base.py)、
[`masim/simulator/general_simulator.py`](../../masim/simulator/general_simulator.py)、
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
| `setting` | `name`、`record_path`、`round_history_limit`、`total_rounds`；`seed` 可选；`save_diagram_interval` 可选（缺省或 0 关闭） |
| `topology` | `type`、非空 `sources`、`connections`（node id → targets）和必填 `nodes`；每个 node 需 `player` 模板引用；可选 `controller`、`round`、`output_ports` |
| `communication` | `storage_path`；`record_messages`、`message_block_size` 可选，默认 True / 500 |
| `players` | 非空；每个可复用 Player 模板需 `class`，可选 `config`（role/steps_per_turn/group_tags/extras）；不含 node 名称、identity 或 `num_instances` |
| `ray` | `namespace` 必填；其它字段（`num_cpus`、`object_store_memory`、`actor_options` 等）透传 |
| `environment` | 透传配置（`dotenv_path`、`workspace` 可选） |

`SimulationConfigSchema` 的根级 `extra="forbid"`；部分子块也禁止未知字段。
`validate_simulation_config(raw)` 只校验不修改；`load_and_validate_config(path)`
是 load + validate + 构造 dataclass 的便捷函数。

`run()` 与 `BaseSimulationRunner.from_config()` 都会调用 schema 校验。pydantic 不
回写默认值，但运行时对 `communication.record_messages` / `message_block_size` 及
`setting.save_diagram_interval` 使用同样的可选缺省语义。完整字段见
[14-configuration.md](14-configuration.md)。

## 2. setup：编译 Topology 并创建 NodeActor

```text
ensure_ray(config.ray)
Topology = compile_topology(
    config.topology, config.players, config.setting["total_rounds"]
)
实例化 topology.controller 与 topology.round.transition_controller（如果配置）
_launch_node_actors():
    每个 node_spec（按 node id）→ 读取 node_spec.player_ref 的 Player 模板
    → PlayerConfig(name=node_spec.name, identity=node id, ...)
    → 派生 NodeActor 路径 → ray.remote(NodeActor)
并发 initialize() 所有 NodeActor
_setup_topology():
    下发局部 {targets, senders} 切片与 target handles，保存 round 0 拓扑图
创建 RunMetrics
```

`Topology` 编译发生在任何 actor 启动之前，见
[13-topology.md](13-topology.md)。`_launch_node_actors` 创建的远程类是 `NodeActor`。

`derive_node_output_paths(record_root, node_id)` 的约定仍是：storage 的
`record_path` 是 `setting.record_path`，StorageProxy 在其下按 node id 写
messages/turns；`checkpoints/`、`monitoring/` 是同级目录并按 node id 分目录。

## 3. 轮次执行接口

- `phase_execute(round_num, level_handles, **kwargs)`：对该层 NodeActor 发起
  `operate.remote(round_num, level=..., bootstrap=...)`；
- `phase_collect(execute_result)`：一次 `ray.get()` 收集
  `(TurnResult, pending_infos)`，返回 `turn_results`、`all_info_lists`、`collect_ms`；
- `phase_dispatch(all_info_lists, active_edge_ids=None)`：按节点与边构建 Message；
  有 `active_edge_ids` 时只投递 active 边（skipped 边不进入 channel）；
- `run_round(round_num)`：每层执行 `execute → collect → controller → dispatch`；
  轮尾计算 RoundTransition、记录 metrics、写 history 和 `.masim-progress.json`；
- `run(resume=False, fresh=False)`：处理续跑/清理、写 manifest、循环 `run_round`；
- `shutdown()`：关闭 actor 与 Ray。

## 4. 动态控制

### TopologyController

`Topology.controller` spec 在 setup 中实例化。Simulator 每轮开始调用
`initial_decision()`；每层 `phase_collect` 后调用 `decide()`。`TopologyDecision`
必须对全部 edge id 给出互斥的 active/skipped 划分。Simulator 会：

1. 用 active edges 过滤本轮 dispatch；
2. 通过 `set_active_senders` 更新目标 NodeState 的 expected senders；
3. 如果 `decision.stop` 为真，结束本轮后续 level。

没有配置 controller 时，不启用过滤，行为与静态拓扑相同。

### RoundTransitionController

轮尾调用 `next_round_transition(...)`，返回 `RoundTransition`；其
`RoundEnvelope` 在下一轮开始前由 Simulator 推送给目标 NodeActor。
`stop_after_this_round=True` 使 `run()` 在下一轮前停止。`RoundEnvelope` 不能指向
不存在的 port，也不参与当前轮 level。详见 [13-topology.md](13-topology.md)。

### update_topology 旧钩子

`BaseSimulator.update_topology(round_num)` 与 `_update_actor_topology_slices`
仍存在，但 `Topology` 不再提供可变 `.graph`，也不再支持原地加边。动态边应使用
`TopologyController`；真正的结构变化应编译新的 `Topology` 并替换 Simulator 的
topology。旧 hook 仅保留为兼容 seam，不再推荐。

## 5. Runner / CLI

`BaseSimulationRunner` 负责 `from_config(path)` → `execute(resume, fresh)`：
`setup()` → `run()` → `shutdown()`（`finally` 保证异常时也 shutdown）。
`GeneralSimulationRunner` 绑定 `GeneralSimulator`。

`masim.simulator.general_simulator.run(scenario=..., default_config=..., variant=None,
phenomenon=None, load_env=True)` 是 CLI 入口：解析 `-c/--config`、`-r/--rounds`、
`--resume`、`--fresh`，加载、校验并构造 `SimulationConfig` 后执行 runner。

`GeneralSimulator` 的状态：`SimulatorStatus`（INITIALIZING/READY/RUNNING/PAUSED/
TERMINATED/ERROR），`RoundPhase`（PENDING/EXECUTING/COMPLETE）。`ExecutionClock`
只记录墙钟耗时用于观测，不参与调度。

## 6. 可扩展点

- 配置 `topology.controller` 扩展轮内 active/skip 边策略；
- 配置 `topology.round.transition_controller` 扩展跨轮路径；
- 实现 `BaseSimulator` / `BaseSimulationRunner` 的另一套编排器；
- 通过 `BaseSimulationRunner.from_config` 接自己的入口；
- 替换 `CommunicationChannel`（Simulator 持有）；不影响 Player。

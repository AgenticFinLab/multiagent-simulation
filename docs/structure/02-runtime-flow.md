# 02 · Runtime Flow

以下流程对应当前代码：`masim/simulator/general_simulator.py` 的
`GeneralSimulator.setup() / run() / run_round()`，以及
`masim/node_actor/node_actor.py` 的 `NodeActor.operate()` 和
`masim/node/node.py` 的 `Node.operate()`。

## 1. 配置到 Simulator

```text
simulation.yml
  → load_config(path)                # !include、环境变量插值
  → validate_simulation_config()     # run() 与 from_config() 都会调用
  → SimulationConfig(**cfg)
  → GeneralSimulator(config) / GeneralSimulationRunner(config)
```

`SimulationConfig` 字段：`setting`、`ray`、`players`、`topology`、`environment`、
`communication`、`simulation_id`。

## 2. setup()

```text
ensure_ray(config.ray)
compile_topology(topology_config, players, total_rounds)
  → Topology（node id + player 引用 → NodeSpec、端口、边、levels、round、controller specs）
  → 如果配置了 controller：实例化 TopologyController / RoundTransitionController
_launch_node_actors()
  → 每个 topology.nodes[<node_id>]：读取 node_spec.player_ref 的 Player 模板
  → 构建 PlayerConfig(name=node_spec.name, identity=node_id, ...)
  → 从 node_spec.node_actor_config 派生 storage/monitoring 路径
  → ray.remote(NodeActor).remote(player_class, player_config,
                               node_actor_config, node_spec=node_spec)
并发 initialize() 所有 NodeActor
_setup_topology()
  → 下发局部 topology 切片 {targets, senders}
  → 下发局部 target handles
  → 保存 round 0 拓扑图
status = READY；启动 RunMetrics
```

`setup()` 中拓扑编译发生在任何 NodeActor 被创建之前。controller 的配置写在
`topology.controller` 和 `topology.round.transition_controller`，见
[13-topology.md](13-topology.md)。

## 3. 一轮：run_round(round_num)

```text
bootstrap = not self._executed_any_round        # 本进程执行的第一轮
self._executed_any_round = True

update_topology(round_num)                      # 旧扩展钩子；默认 no-op
levels = self.topology.get_execution_levels()

# 跨轮输入与 controller
if 第 1 轮且配置了 RoundTransitionController:
    initial_round_transition(...)
inject pending RoundEnvelope → target NodeActor.receive_round_envelopes()
if 配置了 TopologyController:
    TopologyController.initial_decision(...) → active/skipped edges

for level, level_players in enumerate(levels):
    phase_execute(round_num, level_handles, level=level, bootstrap=bootstrap)
    phase_collect(...)                          # 一次 ray.get() 收集 (TurnResult, infos)
    if TopologyController:
        decide(...) → active/skipped/stop
        validate decision → set_active_senders(...) on actors
    phase_dispatch(all_info_lists, active_edge_ids=...)
    if TopologyController.stop: break

# 轮尾
RoundTransitionController.next_round_transition(...) → store pending envelopes
save_round_diagram(...)
round_clock.tick_end()
history.append(round_results)
write_resume_checkpoint(record_path, round_num)   # 原子写 .masim-progress.json
```

`round_transition_controller.next_round_transition()` 返回的 `RoundEnvelope` 在下一轮
开始时注入目标 Node；`stop_after_this_round=True` 会让 `run()` 在下一轮前停止。
`TopologyController` 的 active/skip 决策只影响本轮 dispatch 与 expected senders，
不修改 `Topology`。

## 4. NodeActor.operate()

```text
NodeActor.operate(round_num, **kwargs)
  → Node.operate(round_num, **kwargs):
        NodeState.expected_senders / mailbox.get_received_senders(include_cross_round=False)
        → ready 检查（bootstrap 或全部 required senders）
        → mailbox.get_received_infos()
        → Player.receive_info(info) 逐个交付
        → await Player.turn(round_num, **kwargs)
        → 收集 Player.pending_info 入 mailbox
        → NodeContext.record_turn_result(...)
        → NodeContext.stop_timer + record_metric
        → mailbox.dequeue_infos → 返回 (TurnResult, pending_infos)
```

`pending_infos` 中每条仍是
`{info, sender_id, target_ids, round_num}`；`target_ids` 来自 Node 的本地
`topology_targets`。Simulator 根据 `Topology` 和 active edge set 再构建 Message。

## 5. 跨轮 `RoundEnvelope` 注入

```text
第 N 轮结束：
  RoundTransitionController.next_round_transition(...)
      → RoundTransition(envelopes=(RoundEnvelope(...),), stop_after_this_round=...)
  Simulator 保存 pending envelopes

第 N+1 轮开始：
  GeneralSimulator._inject_pending_round_envelopes(round_num)
      → 按 target.node_id 分组
      → target NodeActor.receive_round_envelopes.remote(list)
      → Node.receive_round_envelopes:
            RoundEnvelope → Info(content_type="round_envelope",
                                 extras={..., "cross_round": True})
                         → Message → mailbox
```

`RoundEnvelope` 的 source/target 必须是已有的 port；不能创建新 port。它不在
`Topology.edges` 中，也不参与 level 计算。

## 6. 续跑

`GeneralSimulator.run(resume=False, fresh=False)` 与之前一致：

| 情况 | 行为 |
|------|------|
| 没有已完成轮次 | 从第 1 轮开始 |
| 有已完成轮次且未指定 | 抛 `RuntimeError` |
| `fresh=True` | 清理 run root 下的 records/communication/monitoring/checkpoints 同级目录，重新开始；自定义到其他目录的 `communication.storage_path` 不会被删除 |
| `resume=True` | 从检测到的 completed +1 开始；**Player 状态重新初始化，不恢复** |

`detect_resume_round()` 的优先顺序：`.masim-progress.json` → `environment/messages` →
`market/turns` → `market/<store>/batch_block_*`。controller 的运行时状态不持久化，
resume 后从当前轮重新初始化（这与 Player 状态不恢复的边界一致）。

## 7. shutdown()

`GeneralSimulator.shutdown()` 对所有 NodeActor 调用 `shutdown()`；每个
`NodeActor.shutdown()` 先关闭 Node/Player，再 flush Monitoring，释放 Storage 的
store 引用并关闭 SendReceive，最后 Simulator 释放 Ray actor 与资源。Storage 的
块存储是 write-through，没有额外 flush。`BaseSimulationRunner.execute()`
用 `try/finally` 保证异常时也执行 shutdown。

## 8. 最小 CLI 入口

```python
from masim.simulator.base import SimulationConfig
from masim.simulator.general_simulator import GeneralSimulationRunner

# config 经 load_config / validate_simulation_config 得到
runner = GeneralSimulationRunner(config)
await runner.execute(resume=False, fresh=True)
```

模块级 CLI 位于 `masim.simulator.general_simulator.run`。
核心不自带 example / config。

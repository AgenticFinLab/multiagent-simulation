# 02 · Runtime Flow

以下流程对应当前代码：`masim/simulator/general.py` 的
`GeneralSimulator.setup() / run() / run_round()` 与 `masim/persona/general.py`
的 `PlayerPersona.operate()`。

## 1. 配置到 Simulator

```text
simulation.yml
  → load_config(path)          # !include、环境变量、num_instances 展开
  → validate_simulation_config()   # 推荐的入口校验；run() 会调用，from_config() 不会
  → SimulationConfig(**cfg)    # setting / ray / players / topology / ...
  → GeneralSimulator(config) / GeneralSimulationRunner(config)
```

`SimulationConfig` 的字段与 YAML 顶层 block 对齐：`setting`、`ray`、`players`、
`topology`、`environment`、`communication`，以及运行时生成的 `simulation_id`。
详细 schema 见 [07-simulator.md](07-simulator.md)。

## 2. setup()

```text
ensure_ray(config.ray)
TopologyGraph(config.topology)
_launch_player_personas()
   ├─ 为每个 player dict 构造 PlayerConfig（setting.seed 注入 extras["seed"]）
   ├─ 从 setting.record_path 派生 persona 的 storage / monitoring 路径
   └─ ray.remote(PlayerPersona).options(...).remote(...)
并发 initialize() 所有 Persona
_setup_topology()
   ├─ 向每个 Persona 发送局部 topology 切片 {targets, senders}
   ├─ 向每个 Persona 发送其 targets 的 peer handles
   └─ 画 round 0 的拓扑图
status = READY；启动 RunMetrics
```

`actor_options` 只接受 `max_restarts`、`max_task_retries`、`max_concurrency`；
`num_cpus=0`（actor 是 I/O-bound）、`lifetime="detached"`、使用配置的 namespace。

## 3. 一轮：run_round(round_num)

```text
bootstrap = not self._executed_any_round        # 本进程执行的第一轮
self._executed_any_round = True

update_topology(round_num)                      # 子类可重写；默认 no-op
levels = topology.get_execution_levels()        # BFS，缓存直到 invalidate

for level, level_players in enumerate(levels):
    phase_execute(...)   # 对该层所有 actor 并发 submit operate(round, level, bootstrap)
    phase_collect(...)   # 一次 ray.get() 收齐 (TurnResult, pending_infos)
    phase_dispatch(...)  # Info → Message → SimPacket → 按收件人批量投递
    # 上一步的全部投递完成后，才进入下一层的 phase_execute
    # 本步还累计 RunMetrics 的耗时与消息/RPC 计数

# 轮尾
save_round_diagram(...)        # 按 setting.save_diagram_interval 限流
round_clock.tick_end()
history.append(round_results)
write_resume_checkpoint(record_path, round_num)   # 原子写 .masim-progress.json
```

`bootstrap=True` 是本次进程的第一轮，用于让 level-0 发起者在没有入向消息时也能
启动（特别是 `--resume` 从中间轮开始时）。Simulator 显式传递该标记；
`GeneralPlayer.is_received_ready` 仅在未传 bootstrap 时保留 `round_num == 1` 的兼容判断。

## 4. Persona.operate()

```text
检查 is_received_ready()（使用 proxy.get_received_senders()）
   └─ 失败 → RuntimeError，中止本轮（硬门槛）
get_received_infos() → player.receive_info(info)     # 单点入向投递
await player.turn(round_num, ...)
pending_info → message_proxy.enqueue_info(...)
storage.record_turn_result(...)
monitoring 记录耗时/指标
收集待发 info（含 sender_id/target_ids/round_num）返回给 Simulator
```

`operate()` 的返回值固定是 `(TurnResult, List[Dict])`，因此 Simulator 的
`phase_collect()` 只需一次 `ray.get()`；`pending_infos` 中的 dict 在
`phase_dispatch()` 直接变成 Message。

## 5. run() 的续跑语义

`GeneralSimulator.run(resume=False, fresh=False)`：

| 情况 | 行为 |
|------|------|
| `record_path` 没有已完成轮次 | 从第 1 轮开始 |
| 有已完成轮次，既未 `resume` 也未 `fresh` | 抛 `RuntimeError`，拒绝把两次 run 混在一起 |
| `fresh=True` | 清理 `records/ communication/ monitoring/ checkpoints/`，从第 1 轮开始 |
| `resume=True` | 从检测到的已完成轮次 +1 继续；**Player 状态按配置重新初始化，不从磁盘恢复** |

`detect_resume_round()` 的优先顺序：`.masim-progress.json` → 旧式
`environment/messages` → `market/turns` → `market/<store>/batch_block_*`。
进度标记由 `write_resume_checkpoint()` 原子写入。

`run()` 启动前会写 `run_manifest.json`；结束时 flush history 与 RunMetrics，
状态置为 `TERMINATED`。

## 6. shutdown()

`GeneralSimulator.shutdown()` 依次调用所有 Persona 的 `shutdown()`（其中会先
shutdown Player，再 flush monitoring/storage/message 三个 proxy），然后释放 Ray
actor 与 Ray 资源。`BaseSimulationRunner.execute()` 用 `try/finally` 保证即使
run 失败也会 shutdown。

## 7. 最小使用示例（仅示意）

```python
from masim.simulator.base import SimulationConfig
from masim.simulator.general import GeneralSimulationRunner

config = SimulationConfig(**yaml_config)   # yaml_config 经 load_config 得到
runner = GeneralSimulationRunner(config)
await runner.execute(resume=False, fresh=True)

# 或使用模块级 CLI 入口：
# from masim.simulator.general import run
# run(scenario="demo", default_config="path/to/simulation.yml")
```

核心不再自带 example / config；启动前需要使用者自己提供符合 schema 的 YAML 和
`class: "module:PlayerClass"` 形式的 Player 实现。

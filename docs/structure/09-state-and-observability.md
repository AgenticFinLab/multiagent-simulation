# 09 · State, Records and Observability

## 1. 状态分层

| 层 | 内容 | 载体 | 生命周期 |
|----|------|------|----------|
| 热 | `player.state.custom_state`、turn/step 计数与计时 | Player 实例（NodeActor 内存） | `initialize()` 到 `shutdown()` |
| 热 | NodeState：mailbox 引用、expected_senders、topology_targets、current_round | Node 实例（NodeActor 内存） | NodeActor 生命周期 |
| 热/温 | 收发队列、HistoryBuffer 热 deque | `SendReceiveProxy`（NodeState.mailbox）/ `MonitoringProxy` | NodeActor 生命周期 |
| 热 | TopologyController 的 active/skipped 状态、pending RoundEnvelope、last transition | Simulator（driver） | 本次 run；不持久化 |
| 温 | 每个 player 的 messages/turns 块文件 | `StorageProxy` + `BlockBasedStoreManager` | 运行期间持续写入 |
| 温 | `communication/` 编码消息 | `GeneralCommunicationChannel` 的 message store | 运行期间持续写入 |
| 运行元数据 | `.masim-progress.json`、`run_manifest.json`、`run_metrics.json` | Simulator / runner | 每轮或结束时写入 |
| 冷 | HistoryBuffer 溢出块、（未来的 checkpoint） | `lmbase` BlockBasedStoreManager | 磁盘持久化 |

核心不定义“领域状态”：字段语义全部由使用者在 `custom_state` 中自行约定。

## 2. 记录键

`BlockBasedStoreManager` 用 `savename` 当 key，重复 key 是 **update** 而不是 append。
所以记录键必须是唯一的：

- `StorageProxy`: `msg_r{round:06d}_{seq:06d}` / `turn_r{round:06d}_{seq:06d}`，
  `seq` 按 `(kind, player, round)` 递增；
- `GeneralCommunicationChannel`: `msg_r{round:06d}_{seq:06d}`，按轮递增；
- 时间戳保存在记录体内，不放在 key 里；同轮多条消息不会因为秒级墙钟碰撞而覆盖。

## 3. 目录布局

NodeActor 侧的 storage / monitoring / checkpoint 路径由 `setting.record_path` 派生；
`communication.storage_path` 是另一个独立配置。以 `record_path = <run_root>/records`
为例：

```text
<run_root>/
├── records/
│   ├── run_manifest.json             # 每次 run 开始时写
│   ├── .masim-progress.json          # 最近完成轮次（原子写）
│   └── <player_id>/
│       ├── messages/msg_block_*.json
│       └── turns/turn_block_*.json
├── communication/                    # channel 的消息存储（配置相关）
├── monitoring/
│   ├── run_metrics.json              # driver 级运行指标
│   └── <player_id>/                  # metrics / events 块
└── checkpoints/<player_id>/          # 预留的路径（当前核心未使用 restore）
```

`derive_node_output_paths(record_root, player_id)` 返回 storage / monitoring /
checkpoint 三项配置：`storage.record_path` 是 `<record_root>`，由 StorageProxy
再拼上 `<player_id>/`；`monitoring` 和 `checkpoints` 会按 player id 分子目录，
避免不同 actor 在同一个目录写相同 key。

## 4. RunMetrics

`simulator/metrics.py` 的 `RunMetrics`/`RoundMetrics` 是纯观测数据：

- 每轮：`wall_ms`、`execute_ms`、`collect_ms`、`dispatch_ms`、`levels`、
  `agents_active`、`operate_calls`、`messages`、`deliveries`、`max_fanout`、
  `driver_rss_mb`、`object_store_used_mb`；
- 汇总：按轮的 p50/p95/max、RPC/消息总量、n_actors/n_agent_classes；
- 产出：`monitoring/run_metrics.json`，由 `GeneralSimulator._publish_metrics()` 写；
  写失败只记 warning，不影响仿真；
- setup 会记录一次拓扑形状；`phase_collect`/`phase_dispatch` 更新 ray.get 次数
  和实际投递 RPC 数。

## 5. 续跑扫描（resume_scanner.py）

`detect_resume_round(record_path)` 的检查顺序：

1. `<record_path>/.masim-progress.json`（`completed_round`）；
2. 兼容旧式 `environment/messages/msg_block_*.json`；
3. `market/turns/turn_block_*.json`；
4. `market/<store>/batch_block_*.json`。

`write_resume_checkpoint(record_path, round_num)` 用
`fsync + os.replace` 原子写进度标记；`GeneralSimulator.run_round()` 只在所有
level 和 dispatch 完成之后才写。

**限制**：`--resume` 只从已完成轮次 +1 接着跑；`Player.save_state/load_state`
存在但没有被调用，**actor 状态会从配置重新初始化**；`TopologyController` 和
`RoundTransitionController` 的运行时状态同样不持久化，resume 后重新初始化。
需要状态恢复时应在使用者层实现 checkpoint 接线（见 [10-boundaries-and-open-questions.md](10-boundaries-and-open-questions.md)）。

## 6. 详细文件格式与可视化

文件格式示例、`HistoryBuffer` 的 `batch_*` 键含义、读取方式以及当前唯一的拓扑图
可视化入口，见 [12-data-storage-and-visualization.md](12-data-storage-and-visualization.md)。

## 7. 观测与日志

- `MonitoringProxy`：每个 player 的 `metrics/`、`events/` HistoryBuffer 和计时器；
- `GeneralSimulator`/`NodeActor` 的 Python logger（`masim.*`）记录 setup、轮次、
  shutdown 与 warning；
- `setup_logging()` 提供统一格式：`%(asctime)s [%(levelname)s] %(message)s`。

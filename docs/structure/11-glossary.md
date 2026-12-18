# 11 · Glossary

| 术语 | 含义 |
|------|------|
| Player | 实现 `perceive → decide → act` 的行为单元；状态私有 |
| Persona | Player 的 Ray actor 外壳；Simulator 唯一直接调用的对象 |
| Proxy | Persona 组合的基础设施对象（消息队列/存储/监控） |
| Simulator | 拥有拓扑和轮次循环的 Ray driver |
| `Info` | Player 层的内容单元，收发同型 |
| `Message` | 带 `sender_id`/`recipient_id` 的路由信封 |
| `SimPacket` | Channel 编码后的线格式 |
| `Action` | Player 一次行为输出（`action_type` + payload） |
| `Observation` | 一次 turn 的观察：本地观察 + 入向 `Info` 列表 + 轮次 |
| turn | Player 在一个 round 中执行的一轮，由 `steps_per_turn` 个 step 组成 |
| step | 一次 `perceive → decide → act` |
| round | Simulator 的一次完整遍历，按拓扑 level 依次执行 |
| level | 从 topology `sources` 做 BFS 得到的执行层；层内并行、层间屏障 |
| bootstrap round | 本次进程执行的第一轮；level 0 无需等待入向前驱 |
| topology slice | Simulator 下发给每个 actor 的局部 `{targets, senders}` |
| `record_path` | 运行产物（records）根目录；monitoring/checkpoint 等从它派生 |
| `.masim-progress.json` | 记录已完成轮次的原子进度标记 |
| `RunMetrics` | driver 侧每轮计时与 RPC/消息计数的纯观测 |
| `HistoryBuffer` | 热 deque + 冷块存储的历史缓冲 |
| `BlockBasedStoreManager` | `lmbase` 提供的块存储，按 key 写入（重复 key 是 update） |

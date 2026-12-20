# 11 · Glossary

| 术语 | 含义 |
|------|------|
| **Topology** | 编译后的静态结构：`NodeSpec`、`PortSpec`、`EdgeSpec`、`execution_levels`、`RoundSpec`、controller specs |
| **NodeSpec** | 一个拓扑节点的静态定义；不是运行时 Node |
| **PortSpec** | 节点端口声明（id、required、policy 等） |
| **EdgeSpec** | 当前轮 DAG 的端口级有向边 |
| **TopologyController** | Simulator 持有的轮内 controller：active/skip 边、stop 决策 |
| **RoundTransitionController** | Simulator 持有的轮间 controller：RoundEnvelope / stop |
| **RoundEnvelope** | 跨轮数据信封：source port → target port + payload |
| **Node** | 拓扑节点的运行时：NodeState、NodeContext、Player 调用、readiness |
| **NodeState** | Node 本地状态：mailbox、expected_senders、topology_targets 等 |
| **NodeContext** | Node 调用 Proxy 的窄接口（record/monitor 等）；不是模块 |
| **NodeActor** | 唯一 Ray actor 边界；拥有 Node 和 actor 级 Proxy（原 PlayerPersona） |
| **Player** | Node 内部的决策核心：`perceive → decide → act`，持有 PlayerState |
| **PlayerState** | Player 内部计数、计时、custom_state |
| **Proxy** | actor 级基础设施适配器：SendReceive / Storage / Monitoring |
| **CommunicationChannel** | 消息编解码与批量投递 |
| **Info** | Player 层内容单元，收发同型 |
| **Message** | 带 sender_id / recipient_id 的路由信封 |
| **SimPacket** | Channel 编码后的线格式 |
| **Action** | Player 一次行为输出（`action_type` + payload） |
| **Observation** | 一次 turn 的观察：本地观察 + 入向 Info 列表 + 轮次 |
| **turn** | Player 在一个 round 中执行的一轮，由 `steps_per_turn` 个 step 组成 |
| **step** | 一次 `perceive → decide → act` |
| **round** | Simulator 的一次完整遍历，按拓扑 level 依次执行 |
| **level** | Topology 计算出的执行层（DAG 最长路径）；层内并行、层间屏障 |
| **bootstrap round** | 本次进程执行的第一轮；level 0 无需等待入向前驱 |
| **topology slice** | Simulator 下发给每个节点的局部 `{targets, senders}` |
| **record_path** | 运行产物（records）根目录；monitoring/checkpoint 等从它派生 |
| **.masim-progress.json** | 记录已完成轮次的原子进度标记 |
| **RunMetrics** | driver 侧每轮计时与 RPC/消息计数的纯观测 |
| **HistoryBuffer** | 热 deque + 冷块存储的历史缓冲 |
| **BlockBasedStoreManager** | `lmbase` 提供的块存储，按 key 写入（重复 key 是 update） |

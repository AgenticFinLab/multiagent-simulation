# 17 · MASim 核心审计与问题清单

> **基线版本**：`origin/simu-improve` @ `505faf99`（2026-12-20）  
> **审计范围**：`masim/` 通用框架核心、`configs/_template/` 通用配置模板、`docs/structure/` 现行结构文档（不含历史存档 `docs/structure/design/` 与 `docs/structure-masbs/`）  
> **核验方式**：静态源码逐文件通读 + 临时独立环境端到端试跑与压测（静态分析定位触发链，实测验证核心执行路径）

---

## 阅读导引与总体判断

当前 `simu-improve` 分支已经把原先庞大的旧仓库收缩成非常干净的四层通用架构（`Topology → Simulator → NodeActor → Node → Player`），静态拓扑编译、Player 模板与拓扑节点解耦、轮内/跨轮双控制器骨架都方向清晰，**不需要推倒重来**。

但全量审查后可以看到，目前核心里存在 **41 个具体问题**（其中 **10 个 P0 严重缺陷**、**24 个 P1 重要隐患与性能瓶颈**、**7 个 P2 边界与演进缺口**）。它们共同指向一个核心症结：**动态控制、跨轮状态、数据存储和失败恢复还没有统一到同一套“轮次提交与清理边界”上**。如果不先补齐这些闭环，后续接入真实实验时很容易出现“程序正常退出、没有报错，但实验数据已经静默失真或丢失”的情况。

### 问题总览

| 章节主题 | P0（结果失真 / 丢数 / 误删） | P1（契约漏洞 / 崩溃 / 瓶颈） | P2（边界缺口 / 待演进） | 合计 |
| :--- | :---: | :---: | :---: | :---: |
| 一、动态调度与轮次一致性 | 2 | 3 | 0 | **5** |
| 二、存储、序列化与续跑恢复 | 5 | 4 | 0 | **9** |
| 三、生命周期、资源清理与并发安全 | 2 | 4 | 0 | **6** |
| 四、配置、编译与跨平台边界 | 1 | 8 | 1 | **10** |
| 五、执行语义细节与观测失真 | 0 | 2 | 4 | **6** |
| 六、规模化性能瓶颈与能力缺口 | 0 | 3 | 2 | **5** |
| **总计** | **10** | **24** | **7** | **41** |

> [!IMPORTANT]
> 本文严格区分两类条目：**已确认的实现缺陷**（代码行为违背自身契约或导致静默错误）与**已知的能力缺口**（文档已声明尚未接通、但容易误踩或影响后续演进的设计留白）。后文已逐条标明。

---

## 一、动态调度与轮次一致性

这一类问题直接关系到“每一轮到底哪些节点该跑、收到的消息是不是本轮的、提前停止后有没有脏数据流进下一轮”。

### 1.1 [P0] 轮内动态决策可以追溯修改“已经跑完的边”

- **问题直述**：每跑完一层，框架都会请 `TopologyController.decide()` 重新划分全图所有边的 `active` / `skipped`，但校验逻辑只检查“两边是否互斥且覆盖全图”，**没有禁止控制器去改已经执行完的层级所对应的边**。
- **典型场景**：考虑三节点跨层图 `A → C` 且 `A → B → C`。
  1. 第 0 层执行 `A` 后，控制器把 `A → C` 标为跳过（于是没给 `C` 发消息）；
  2. 第 1 层执行 `B` 后，控制器又把 `A → C` 改回激活；
  3. 调度器把 `C` 的等待名单刷新为 `{A, B}`，但 `A` 早就执行完了不会再发消息，于是 `C` 直接卡死并抛出 `RuntimeError`；反过来，若已投递的边后续被改标为跳过，消息其实已经进了下游邮箱，收件人依然会把它吃掉。
- **源码位置**：`masim/simulator/general_simulator.py:431, 453, 897, 910`、`masim/node/node.py:129`
- **修复建议**：给每条边建立轮内状态机（如 `UNDECIDED → SKIPPED / DISPATCHED`），禁止修改已经提交过的边；下游等待名单只能基于已提交决策和尚未执行的上游推导。

### 1.2 [P0] 轮内 `stop` 之后，未消费的普通消息会污染下一轮邮箱

- **问题直述**：当 `TopologyController` 在某一层返回 `stop=True` 时，调度器仍然会先完成当前层的消息投递再跳出循环，导致下游节点本轮没有执行，但它的邮箱里已经塞进了本轮发来的普通消息。
- **后果**：进入下一轮后，下游节点执行时会把**上一轮残留的普通消息和新一轮的消息混在一起消费**。现有的 `include_cross_round=False` 只过滤带 `cross_round` 标记的跨轮信封，没有校验普通消息是否属于当前轮，甚至可能拿上一轮的旧消息误判成“本轮上游已到齐”。
- **源码位置**：`masim/simulator/general_simulator.py:912-940`、`masim/proxy/send_receive_proxy.py:119, 142`、`masim/node/node.py:146`
- **修复建议**：普通邮箱按 `round_num` 严格隔离；就绪检查同时核对发送者和轮次；明确定义 `stop=True` 时当前层待发消息是否允许投递，并在轮尾显式清理或归档未消费消息。

### 1.3 [P1] `initial_decision().stop` 被直接丢弃

- **问题直述**：每轮开始时框架调用 `_initial_topology_decision()`，但没有接收它返回的 `stop` 标志，几行后又把 `stop_after_level` 硬编码初始化为 `False`。
- **后果**：如果自定义控制器在轮初就判断本轮无需执行并返回 `stop=True`，调度器依然会照常跑完第 0 层。
- **源码位置**：`masim/topology/base.py:130, 157`、`masim/simulator/general_simulator.py:470, 846, 859`
- **修复建议**：在进入层级循环前检查初始 `stop`；如果设计上不允许轮初停止，则拆出不含 `stop` 的返回类型或直接报错拒绝。

### 1.4 [P1] 跳过某节点的全部入边，并不会跳过该节点本身的执行

- **问题直述**：目前 `TopologyController` 把指向节点 `B` 的所有入边都标为 `skipped` 后，调度器会把 `B` 的等待名单清空为空集；而 `Node._is_ready()` 遇到空等待名单会直接放行，于是第 1 层照样会调用 `B.operate()`。
- **后果**：在实测官方菱形拓扑时，即便把 `solver_b_node` 的入边和出边全跳过，`solver_b_node` 仍然完整跑了一遍 `turn()`。如果它是一个调用大模型的昂贵节点，不仅白烧一次推理成本，还会改动节点自身内部状态。
- **源码位置**：`masim/simulator/general_simulator.py:456, 862`、`masim/node/node.py:127`
- **修复建议**：区分“边级跳过”和“节点级剪枝”（如在决策中引入显式的 `skipped_node_ids`，或由端口 `required` 语义决定全部必需入边被跳过时免执行节点）。

### 1.5 [P1] `RoundTransition` 目标轮次校验过晚，可能先提交坏进度

- **问题直述**：第 $N$ 轮结束时，`_validate_round_transition()` 只检查跨轮信封的源/目标端口是否存在，**没有校验信封的目标 `round_num` 和信封 ID 唯一性**，直接写入 `.masim-progress.json` 宣布第 $N$ 轮成功。直到第 $N+1$ 轮开头真正注入信封时，才发现目标轮次对不上并抛错。
- **后果**：上一轮已经被标记为“已完成”，但产生的跨轮信封其实是非法的；另外最后一轮是否允许返回后续信封也缺乏明确约束。
- **源码位置**：`masim/simulator/general_simulator.py:482-510, 554, 988`
- **修复建议**：控制器返回后立刻校验预期轮次（`round_num + 1`）、信封 ID 唯一性和端口合法性，校验通过后才允许写入本轮完成标记。

---

## 二、存储、序列化与续跑恢复

这一类问题最隐蔽：程序往往能跑完且退出码为 0，但返回结果、落盘文件或续跑轨迹已经损坏。

### 2.1 [P0] `HistoryBuffer.flush()` 写出非对齐块后，`get_all()` 静默丢掉冷数据

- **问题直述**：`HistoryBuffer` 默认热缓存容量 `entry_limit=100`、磁盘块大小 `block_size=50`。当调用 `flush()` 时，它会把当前所有待写条目加上热区里全部条目一次性打包写成一个文件（例如 80 条全写进 `batch_00000000_00000079`）；如果中途调用过 `flush()`，后续冷块的起始序号也不再是 `block_size` 的整数倍。
- **后果**：读取端的 `_load_from_cold()` 和 `get_all()` 却死板地按 `block_size` 的整数倍去拼文件名（试图读 `batch_00000000_00000049` 和 `batch_00000050_00000079`），磁盘上根本不存在这两个文件。`_load_from_cold()` 会抛 `IndexError`，而 `get_all()` 里的 `except Exception: pass` **直接吞掉异常并返回空列表**，导致历史数据静默丢失。
- **源码位置**：`masim/utils/history.py:155-175, 250-261, 290-299`
- **修复建议**：`flush()` 写盘时按 `block_size` 切片落盘，或者在内存中持久化真实的批次边界索引（`[(start, end, savename), ...]`），不要靠数学整除硬猜文件名，也不要在 `get_all()` 里无声吞掉所有异常。

### 2.2 [P0] 模拟正常结束后，`run()` 永远返回空列表 `[]`

- **问题直述**：`GeneralSimulator.run()` 结尾先调用 `self.history.flush()`，紧接着下一行直接 `return self.history.recent`。
- **后果**：`flush()` 的实现会把 `self.hot` 清空（`self.hot.clear()`），而 `self.history.recent` 恰恰返回 `list(self.hot)`。因此只要模拟正常跑完，`run()` 的返回值必然是 `[]`。
- **源码位置**：`masim/simulator/general_simulator.py:1086, 1093`、`masim/utils/history.py:172-173, 319`
- **修复建议**：在 `flush()` 之前截取要返回的快照，或让 `flush()` 只把未落盘条目同步到磁盘而不清空只读的热区视图。

### 2.3 [P0] 通信通道静默把 `np.ndarray` 和 `bytes` 载荷毁成字符串

- **问题直述**：框架在 `PayloadType` 里明文支持 `np.ndarray` 和 `bytes`，但 `build_message_from_info()` 总是把 `Info.payload` 包在字典 `{"content": info.payload, ...}` 中，导致 `Message.to_dict()` 里对顶层 `isinstance(self.payload, np.ndarray)` 的判断**永远不触发**。
- **后果**：进入 `GeneralCommunicationChannel.encode_message()` 后，`json.dumps(..., default=str)` 会把数组和字节流直接转成不可逆的字符串（如 `"[1. 2.]"`、`"b'\\x00\\x01'"`），接收方解包拿到的变成彻底损坏的 `str`，全程零报错。
- **源码位置**：`masim/communication/base.py:107-108`、`masim/communication/json_channel.py:66-70, 111, 126`
- **修复建议**：要么实现带类型标签的可逆编解码（例如把 `ndarray` 编为 `{__type__, dtype, shape, data}`、`bytes` 编为 base64），要么去掉 `default=str` 并在遇到不支持的 JSON 类型时立刻 fail-loud 报错。

### 2.4 [P0] `--resume` 丢失跨轮信封和控制器状态

- **问题直述**：断点标记 `.masim-progress.json` 只记录了 `completed_round` 一个整数；上一轮末尾 `RoundTransitionController` 生成的待注入 `RoundEnvelope` 和控制器内部状态全都只存在内存里。
- **后果**：假设第 5 轮跑完后给第 6 轮生成了反馈信封，进程此时退出；下次 `--resume` 从第 6 轮启动时，第 5 轮的反馈信封已经彻底丢失，第 1 轮初始化逻辑也不会再触发，带有跨轮反馈环的仿真结果必然偏离连续运行。
- **源码位置**：`masim/simulator/general_simulator.py:275, 526, 555, 988, 1055`、`masim/simulator/resume_scanner.py:171`
- **修复建议**：扩展 checkpoint 结构，至少持久化 `completed_round`、`pending_round_envelopes`、`last_round_transition`、控制器状态、节点/Player 状态、存储游标与配置指纹；在完整恢复未就绪前，对配置了跨轮控制器的任务应拒绝静默无状态续跑。

### 2.5 [P0] `HistoryBuffer` 续跑时会静默覆盖旧的冷存储批次

- **问题直述**：`HistoryBuffer` 启动时 `cold_count` 固定从 `0` 开始计数，用 `batch_{start:08d}_{end:08d}` 作为存储键。
- **后果**：同一目录下续跑时，新进程重新从 `0` 开始生成 `batch_00000000_...`。由于底层 `BlockBasedStoreManager` 对重复 key 的语义是“覆盖更新（update）”，新批次会悄无声息地把上次运行的旧历史冲掉（普通消息和 turn 已通过轮次前缀规避，但 `HistoryBuffer` 漏掉了保护）。
- **源码位置**：`masim/utils/history.py:103, 155-157`、`masim/simulator/base.py:181`、`masim/proxy/monitoring_proxy.py:64`
- **修复建议**：初始化时从磁盘恢复已有游标，或把 `run_segment` / 轮次信息编入批次键，彻底消除跨进程 key 碰撞。

### 2.6 [P1] `HistoryBuffer.get_recent(0)` 返回全部热数据

- **问题直述**：`get_recent(n)` 的写法是 `list(self.hot)[-n:]`。
- **后果**：在 Python 里 `list[-0:]` 等价于 `list[0:]`，调用 `get_recent(0)` 会返回整个热队列而不是空列表；传入负数时还会从队列头部截断。
- **源码位置**：`masim/utils/history.py:275-276`
- **修复建议**：增加 `if n <= 0: return []` 边界判断。

### 2.7 [P1] `get_round_history()` 查不到冷存储记录

- **问题直述**：`GeneralSimulator.get_round_history(round_num)` 通过 `for record in self.history:` 查找指定轮次，但 `HistoryBuffer.__iter__()` 只遍历内存热区 `self.hot`。
- **后果**：只要轮数超过 `round_history_limit`，或者在模拟结束 `flush()` 之后查询历史，都会直接返回 `None`，即便数据完好存在硬盘上。
- **源码位置**：`masim/simulator/general_simulator.py:1201`、`masim/utils/history.py:180, 278`
- **修复建议**：维护 `round_num → 批次定位` 索引支持按需回查冷存储，避免全量扫描。

### 2.8 [P1] 每轮历史保存了同一个可变 `ExecutionClock` 引用

- **问题直述**：`run_round()` 把 `self.round_clock` 对象本身直接塞进了每一轮的 `round_results` 字典。
- **后果**：所有历史轮次指向的都是同一个时钟对象；每跑新的一轮，`tick_start()` / `tick_end()` 会把前面所有轮次记录里看到的 `round_clock` 数值一起改写。
- **源码位置**：`masim/simulator/base.py:175`、`masim/simulator/general_simulator.py:826, 975, 980`
- **修复建议**：落入历史记录时保存不可变快照（如 `self.round_clock.to_dict()`）。

### 2.9 [P1] `resume_scanner.py` 仍残留旧金融领域硬编码

- **问题直述**：当 `.masim-progress.json` 缺失时，`detect_resume_round()` 会去硬扫 `environment/messages` 和 `market/turns`，并且把 block size 写死成 `50`。
- **后果**：当前通用核心已经没有 `environment` 或 `market` 固定节点（官方模板用的是 `question_node`、`reviewer_node`），扫描器在通用场景下会漏判进度返回 `0`；反过来，就算存在名为 `environment` 的节点，它收到消息也不等于整张 DAG 完成了该轮。
- **源码位置**：`masim/simulator/resume_scanner.py:75, 84, 129`
- **修复建议**：通用核心只认框架自己原子写入的完成标记；发现目录里已有旧数据但缺少合法完成标记时，直接报错拒绝自动推断。

---

## 三、生命周期、资源清理与并发安全

这一类问题决定系统在重启、覆盖重跑、中途异常和并发场景下是否安全、干净、不留脏状态。

### 3.1 [P0] `--fresh` 清理发生在 `setup()` 启动 Actor 之后

- **问题直述**：`BaseSimulationRunner.execute()` 的顺序是先跑 `setup()`，再跑 `run(fresh=True)`。因此 `setup()` 会先在旧目录上初始化所有 Actor、代理和第 0 轮拓扑图 `records/diagrams/topology_r000000.png`，紧接着 `run(fresh=True)` 才把整个输出目录删掉。
- **后果**：
  1. 实测证实，`setup()` 刚画好的第 0 轮拓扑图立刻被 `--fresh` 删掉，而图缓存 `_last_saved_edge_hash` 没清，导致静态拓扑整次运行结束后 **`diagrams/` 目录彻底消失**；
  2. 如果自定义 Player 在 `initialize()` 阶段读写了输出目录，会先读到旧实验残留，写下的初始产物也会立刻被清空；
  3. 即便最后因为已有输出且未指定 `--fresh`/`--resume` 拒绝运行，系统也已经白白启动并初始化了一整套 Ray Actor。
- **源码位置**：`masim/simulator/base.py:386-388`、`masim/simulator/general_simulator.py:395, 606, 1033-1053`
- **修复建议**：重构启动时序为：`加载校验配置 → 编译拓扑 → 校验运行模式并执行 --fresh 清理 → 初始化存储与启动 Actor → 绘制第 0 轮图 → 执行轮次`。

### 3.2 [P0] `_clear_run_outputs()` 在单层相对路径或非 `records` 命名下存在误删目录风险

- **问题直述**：`_clear_run_outputs()` 取 `record_path` 的父目录作为 `run_root`，然后无条件删除该父目录下的 `basename(record_path)`、`records`、`communication`、`monitoring`、`checkpoints` 五个目录。
- **后果**：
  - 如果用户把 `setting.record_path` 写成单层相对路径 `"my_records"`，父目录为空会回退为当前工作目录 `.`，`--fresh` 会直接把**当前工作目录**下的 `./records`、`./communication`、`./monitoring`、`./checkpoints` 全部递归删除；
  - 如果写成 `"EXPERIMENT/run_a"`，也会把父目录 `EXPERIMENT/` 下属于其他实验的 `records/`、`monitoring/` 一并删掉。
- **源码位置**：`masim/simulator/general_simulator.py:143-167`
- **修复建议**：只有当 `record_path` 明确位于独立实验子目录内且目录结构匹配预期时才清理派生兄弟目录，或者显式配置独立的 `run_root`（绝不允许回退到 CWD 删除固定目录名），同时只删除当前配置实际指向的目录。

### 3.3 [P1] `setup()` 不在 `Runner` 的 `try/finally` 保护范围内

- **问题直述**：`BaseSimulationRunner.execute()` 的写法是先执行 `await self.simulator.setup()`，然后才进入 `try: run() finally: shutdown()`。
- **后果**：如果启动 50 个 Actor 后第 50 个在 `initialize()` 时抛错，流程根本不会进入 `finally`，前面 49 个 `detached` 生命周期的 Ray Actor 会永久泄漏在集群里，这与文档宣称的“setup/run 异常均保证释放”不符。
- **源码位置**：`masim/simulator/base.py:371, 386-391`、`masim/simulator/general_simulator.py:391-397`、`docs/structure/07-simulator.md:104`
- **修复建议**：把 `setup()` 包进同一个 `try/finally`，且每创建一个 Actor 立即登记进 `self.node_actor_handles`，确保中途失败也能逐一回收。

### 3.4 [P1] `NodeActor` 缺少完整的生命周期状态保护

- **问题直述**：`NodeActor.initialize()` 按顺序创建并初始化三个 Proxy，再创建 `Node` 和 `Player`；但 `shutdown()` 开头写了 `if self.node is None: return`，且内部顺序调用 `node.shutdown()` 后才关 Proxy，没有隔离异常。
- **后果**：
  - 若 Proxy 初始化成功但创建 `Node/Player` 失败，`shutdown()` 会因为 `self.node is None` 直接跳过，已打开的 Proxy 无人关闭；
  - 若 `Player.shutdown()` 抛异常，后面的监控缓冲 `flush()` 全部不会执行；
  - `shutdown()` 没有重置 `is_initialized` 或转入显式 `CLOSED` 状态，后续行为不明确。
- **源码位置**：`masim/node_actor/node_actor.py:65, 83-116`
- **修复建议**：记录已成功初始化的组件列表，关闭时按逆序逐个 `try/except` 清理并汇总异常，明确引入 `INIT / READY / CLOSED` 生命周期状态。

### 3.5 [P1] `GeneralSimulator.shutdown()` 漏掉了 `self.communication.shutdown()`

- **问题直述**：`CommunicationChannel` 基类契约与结构文档都规定由 Simulator 在结束时调用 `channel.shutdown()` 刷盘收尾，但 `GeneralSimulator.shutdown()` 全程没有调用它。
- **后果**：凡是带缓冲或需要关闭连接的自定义 `CommunicationChannel` 实现，在模拟结束时都不会收到关闭信号，尾部记录可能丢失。
- **源码位置**：`masim/simulator/general_simulator.py:1122-1176`、`masim/communication/json_channel.py:240-264`
- **修复建议**：在 `GeneralSimulator.shutdown()` 的清理流程中显式调用 `self.communication.shutdown()`（带异常兜底以免阻断后续 Ray 清理）。

### 3.6 [P1] Detached Actor 用静态 `setting["name"]` 命名，崩溃残留或并发会直接冲突

- **问题直述**：所有 `NodeActor` 都设置了 `lifetime="detached"`，但 `actor_name` 用的是配置文件里的静态 `setting["name"]` + `node_id`，而不是每次运行唯一的 `self.simulation_id`（`ray_utils.py` 文档里自己写的示例正是 `simulation_id`）。
- **后果**：只要上次运行中途崩溃留下 detached Actor，或者同一 Ray 命名空间内同时启动两个同名配置的实验，Ray 会立刻报 `Actor with name ... already exists` 拒绝启动。此外，程序化调用 `run(resume=True, fresh=True)` 也缺少互斥检查（目前互斥只在 CLI argparse 层生效，`general_simulator.py:997, 1033, 1343`）。
- **源码位置**：`masim/simulator/general_simulator.py:342-350, 997-1055`、`masim/utils/ray_utils.py:13`
- **修复建议**：Actor 命名改为绑定 `simulation_id`（或放弃不必要的 `detached` 生命周期，让 Actor 随 Driver 自动回收）；同时在 `run()` 入口用 `RunMode` 枚举或显式检查强制 `resume` 与 `fresh` 互斥。

---

## 四、配置、编译与跨平台边界

这一类问题体现在“配置写对了却跑不起来，或者配置写错了却没在入口拦住”。

### 4.1 [P0] `compile_topology()` 浅拷贝共享模板，多节点共享同一份可变字典/列表

- **问题直述**：`compile_topology()` 展开节点配置时只用 `dict(player_cfg.get("config", {}))` 和 `dict(node_actor_config)` 做了一层浅拷贝。
- **后果**：当多个节点引用同一个 `players.yml` 模板（正是官方模板里 `solver_a_node` 与 `solver_b_node` 的用法）时，它们的 `NodeSpec.player_config["extras"]` 和 `group_tags` 指向同一块内存，且与原始配置字典相互别名。一旦在 Driver 侧或本地单测里修改其中一个节点的嵌套字段，所有兄弟节点会被静默串改。
- **源码位置**：`masim/topology/compiler.py:316, 325`
- **修复建议**：改为 `copy.deepcopy()` 彻底隔离每个 `NodeSpec` 的嵌套配置。

### 4.2 [P1] CLI 参数 `--rounds` 与模板里的 `topology.round.num_rounds` 冲突

- **问题直述**：CLI 入口 `run()` 先校验配置，再执行 `if args.rounds: config.setting["total_rounds"] = args.rounds`，但没有同步更新 `topology.round.num_rounds`。
- **后果**：拿官方模板执行 `--rounds 10` 时，校验通过后进入 `compile_topology()` 直接因 `2 != 10` 报错退出；另外 `if args.rounds:` 会把显式传入的 `--rounds 0` 当成 `False` 悄悄忽略。
- **源码位置**：`masim/simulator/general_simulator.py:1367-1370`、`masim/topology/compiler.py:108`、`configs/_template/topology.yml:124`
- **修复建议**：在校验前应用 CLI 覆盖并统一轮数单一信源；使用 `args.rounds is not None` 并校验正整数。

### 4.3 [P1] Pydantic 校验结果被丢弃，校验与运行时吃的是两份不同数据

- **问题直述**：`validate_simulation_config()` 调用 `SimulationConfigSchema.model_validate(config)` 校验完后，直接丢弃模型对象、把未经规范化的原始 `config` 字典原样返回。
- **后果**：如果 YAML 里写了 `"2"` 或 `required: "false"`，允许类型转换的 schema 会放行，但下游编译器拿到的是原始字符串——`"2"` 在编译器报类型错，而 `bool("false")` 更是会悄悄变成 `True`！同时 schema 里声明的默认值也不会回写到字典里。
- **源码位置**：`masim/simulator/config_schema.py:89, 164, 398-399`、`masim/topology/compiler.py:86, 106`
- **修复建议**：二选一保持一致——要么开启 Pydantic 严格模式禁止隐式转换，要么让运行时消费规范化导出后的模型结果（注意保留 alias 与未声明字段语义）。

### 4.4 [P1] `node_actor.proxy` 嵌套配置缺乏 schema 校验

- **问题直述**：`TopologyNodeSchema` 把 `node_actor` 声明成了无约束的 `Dict[str, Any]`，编译器也只检查它是不是字典。
- **后果**：把 `turn_block_size` 拼错成 `turn_block_szie`，或把 `proxy.storage` 写成错误类型，入口校验全部放行，直到启动远程 Ray Actor 构造 `StorageConfig(**...)` 时才炸出不直观的远程堆栈。
- **源码位置**：`masim/simulator/config_schema.py:124`、`masim/topology/compiler.py:313`、`masim/node_actor/node_actor.py:75-81`
- **修复建议**：补齐 `NodeActorSchema` / `ProxySchema` 及三个代理的配置模型，在启动 Ray 前把拼写和类型错全部拦截。

### 4.5 [P1] `SimulationConfigSchema.ray` 的 `default_factory=RaySchema` 自相矛盾

- **问题直述**：`RaySchema.namespace` 是必填项（`Field(...)`），但根 schema 给 `ray` 字段写了 `default_factory=RaySchema`。
- **后果**：当配置里漏写 `ray:` 块时，Pydantic 会无参调用 `RaySchema()`，抛出晦涩的内部校验错误，而不是干净地报告顶层缺少 `ray` 字段。
- **源码位置**：`masim/simulator/config_schema.py:278-281, 314`
- **修复建议**：把 `ray: RaySchema` 改为显式必填项（去掉无效的 `default_factory`）。

### 4.6 [P1] YAML 写 `null` 会把 `compile_topology()` 炸出 `TypeError`，缺键漏出 `KeyError`

- **问题直述**：`compile_topology()` 多处用 `item.get("policy_config", {})` 后直接 `dict(policy_config)`，但 YAML 里写 `policy_config: null`、`controller_config: null`、`round: null`、`node_actor: null` 或 `players.*.config: null` 时，`.get()` 返回的是 `None` 而非 `{}`。
- **后果**：直接触发未包装的 `TypeError: 'NoneType' object is not iterable`；同样，直接调用 `compile_topology()` 时若缺少 `type` / `sources` / `connections` / `class`，也会抛出原始 `KeyError` 而非文档承诺的 `TopologyError`。
- **源码位置**：`masim/topology/compiler.py:38-41, 75, 88, 102, 119, 139, 257-261, 313, 316, 323`
- **修复建议**：统一规范化 `None` 与类型检查，把所有配置形态错误统一包装为带字段路径的 `TopologyError`。

### 4.7 [P1] Ray 集群模式（`ray.address` 非空）启动必崩，且日志级别大小写敏感

- **问题直述**：官方模板把 `ray.address` 列为支持选项，但 `ensure_ray()` 在传入 `address` 的同时，依然无条件往 `ray.init()` 里塞进 `num_cpus` 和 `object_store_memory`。
- **后果**：连接已有 Ray 集群（例如 `address: "auto"`）时，Ray 明确禁止传入本地节点资源参数，启动直接抛 `ValueError`；此外 `logging_level` 映射表只认小写 `"info"`，写成标准 `"INFO"` 直接 `KeyError`。
- **源码位置**：`masim/utils/ray_utils.py:124-146`、`configs/_template/main.yml:41`
- **修复建议**：当 `address` 指向已有集群时，跳过 `num_cpus`、`num_gpus` 和 `object_store_memory` 参数；`logging_level` 先做 `.lower()` 归一化并对非法值报可读错误。

### 4.8 [P1] Windows 反斜杠路径导致目录错位与变体识别失效

- **问题直述**：`derive_node_output_paths()` 只剥离了正斜杠 `record_root.rstrip("/")`（忘了 `\`），与同文件下方 `_clear_run_outputs()` 的 `rstrip("/\\")` 不一致；`detect_variant()` 也只匹配 `"/{variant}/"`，且仍硬编码着已删除的金融变体名（`Rule/LLM/RuleLLM/Rag`）。
- **后果**：在 Windows 上若 `record_path` 末尾带 `\`，`monitoring/` 和 `checkpoints/` 会被建到 `records/` **里面**而非同级兄弟目录；`detect_variant()` 在 Windows 反斜杠路径下永远退回 `"LLM"`。
- **源码位置**：`masim/simulator/general_simulator.py:112`、`masim/simulator/base.py:304-309`
- **修复建议**：统一改用 `Path` 或 `rstrip("/\\")` 处理跨平台路径；通用核心中移除旧金融变体硬编码。

### 4.9 [P1] `IncludeLoader` 缺少 `!include` 循环引用检测、空 YAML 保护与插值转义

- **问题直述**：`load_config()` 递归加载 `!include` 时没有记录已访问路径集合；空 YAML 会返回 `None`；环境变量插值正则无转义语法。
- **后果**：两个 YAML 互相 `!include` 会直接爆栈 `RecursionError`；纯注释文件会导致下游解包崩溃；如果用户配置里的 prompt 或文本包含字面量 `${var}`（例如代码片段或模板字符串），会因无法转义而直接抛 `ValueError`。
- **源码位置**：`masim/utils/config.py:64-88, 122, 165`
- **修复建议**：用 `visited` 路径栈拦截循环引用并给出清晰报错；空 YAML 规范化为空字典 `{}`；支持 `$$` 转义或允许局部关闭插值。

### 4.10 [P2] `node_id` 合法字符集与 `node.port` 地址语法冲突

- **问题直述**：编译器只要求 `node_id` 是非空字符串，允许节点名里带点号（如 `worker.a`），但端口引用解析器用 `value.split(".", 1)` 拆分 `node.port`。
- **后果**：引用 `worker.a.outbox` 会被错拆成节点 `worker` 和端口 `a.outbox`，导致合法节点名无法被跨轮路由或输出端口正确引用。
- **源码位置**：`masim/topology/compiler.py:44-51, 275`、`masim/topology/base.py:51`
- **修复建议**：禁止 `node_id` 与 `port_id` 包含 `.`（或统一定义标识符白名单正则），确保地址序列化与反序列化严格可逆。

---

## 五、执行语义细节、调试体验与观测失真

这一类问题平时不一定直接崩溃，但会制造极难排查的诡异现象或让性能/实验报表给出错误结论。

### 5.1 [P1] `SendReceiveProxy` 轮次优先级写反，且允许普通消息伪造 `cross_round`

- **问题直述**：文档约定接收侧 `round_num` 以 `Message.extras` 为权威，但 `handle_incoming()` 写了 `extras.setdefault("round_num", message_round)`，反而保留了发送方 `Info.extras` 里可能过时的 `round_num`；同时，如果普通轮内 `Info.extras` 碰巧包含 `"cross_round": True`，`get_received_senders(include_cross_round=False)` 会把它过滤掉。
- **后果**：消息归属轮次可能被用户字段悄悄污染，甚至导致下游节点明明收到了本轮上游消息却报未就绪。
- **源码位置**：`masim/proxy/send_receive_proxy.py:105-108, 155-159`
- **修复建议**：对框架保留元数据键（`round_num`、`cross_round`）强制由框架覆写（或放到独立字段上），不允许普通用户 `Info.extras` 覆盖。

### 5.2 [P1] 多步执行（`steps_per_turn > 1`）重复投喂入向消息，且原地篡改 `Action.payload`

- **问题直述**：官方模板中 `worker_player` 默认就是 `steps_per_turn: 2`。但 `GeneralPlayer._update_observation_for_next_step()` 原样返回 `current_observation`，导致同一轮的 `observation.inbounds` 在第 1 步和第 2 步被重复喂给 `perceive()`；同时 `prepare_pending_info()` 的 `payload.pop("outbound_messages")` 会原地改写与 `Action.payload` 共享引用的字典，遇到非 `Info`/非 `dict` 元素还会静默跳过。
- **后果**：多步 Player 若不小心把每步的输入当新消息累加会算重，且落盘记录里的 `Action.payload` 被悄悄剥离字段；写错出站消息类型也不会 fail-loud。
- **源码位置**：`masim/player/general_player.py:124-134, 190-198, 232-240`、`configs/_template/players.yml:34`
- **修复建议**：明确多步场景下 `inbounds` 是否只在第 1 步可见；出站提取避免原地破坏 `Action.payload`，并对非法消息类型抛 `TypeError`。

### 5.3 [P2] 模板默认 `GeneralPlayer` 无法直接驱动示例菱形 DAG

- **问题直述**：`configs/_template/players.yml` 里全部角色默认指向 `GeneralPlayer`，而 `GeneralPlayer` 默认不会构造 `outbound_messages`；但 `topology.yml` 里配置了三层连接和全边激活控制器，下游节点会强制等待上游来信。
- **后果**：新人直接拿官方模板启动会立刻在 `solver_a_node` 触发就绪失败报错（注：`main.yml` 注释已提示需替换 Player，但仍容易造成初次上手困惑）。
- **源码位置**：`configs/_template/players.yml:22, 31`、`configs/_template/topology.yml:32, 116`、`masim/player/general_player.py:120, 234`
- **修复建议**：保持模板文档清晰说明其为 schema 参考模板，或配套提供一个极简的无领域示例脚本演示如何替换 Player 跑通两轮。

### 5.4 [P2] `Node.operate()` 就绪报错误打印跨轮发件人，且异常路径泄漏计时器

- **问题直述**：`_is_ready()` 检查就绪时排除了跨轮信封（`include_cross_round=False`），但报错时拼日志调用的却是无参 `get_received_senders()`（默认包含跨轮发件人）；此外报错前已经改写了 `self.state.current_round` 并启动了 `operate_duration` 计时器，抛出异常后没有停止。
- **后果**：调试时会看到令人一头雾水的报错信息 `expected=['A'], received=['A']`，且 `MonitoringProxy._timers` 里残留未关闭计时器。
- **源码位置**：`masim/node/node.py:129-144`
- **修复建议**：报错信息同步传 `include_cross_round=False`（或分开打印本轮与跨轮发件人），并用 `try/finally` 确保计时器可靠关闭。

### 5.5 [P2] `RunMetrics` 统计口径多处失真，误导性能归因

- **问题直述**：
  1. `n_agent_classes=len(self.config.players)` 数的是 `players.yml` 模板条数（包含重复 Python 类和未被节点引用的模板），而不是唯一 Player 类数；
  2. `_push_active_senders()` 与 `_inject_pending_round_envelopes()` 里的 `ray.get()` 漏记入 `ray_gets` 计数；
  3. 计时点 `phase_t1` 打在 `TopologyController.decide()` 与全量 `_push_active_senders()` 之前，导致**所有控制器计算和控制 RPC 耗时全被算进了 `dispatch_ms`**；而每轮开头的跨轮注入和 `initial_decision` 甚至被排除在 `wall_ms` 之外。
- **源码位置**：`masim/simulator/general_simulator.py:414, 468, 519, 851, 925`
- **修复建议**：把 `controller_ms`、`envelope_inject_ms` 独立拆分进 `RoundMetrics`，补全 `note_ray_get()` 埋点，`n_agent_classes` 改为统计实际节点引用的唯一类数。

### 5.6 [P2] 拓扑图绘制层级与实际调度不一致 + 若干杂项细节

- **问题直述**：
  - **可视化层级失真**：`Topology.save_round_diagram()` 委托给旧 `TopologyGraph` 按 **BFS 最短层** 标注 `L0/L1`，但新调度器按 **DAG 最长路径** 执行；对 `A → C, A → B → C` 这类跨层图，保存的 PNG 图上会把 `C` 标成 `L1` 而非实际执行的 `L2`（`masim/topology/base.py:309-325`、`masim/utils/topology_graph.py:172, 274`）。
  - **墙钟测耗时**：`MonitoringProxy` 的计时器使用 `time.time()` 而非单调时钟 `time.perf_counter()`，系统校时可能产出负耗时（`masim/proxy/monitoring_proxy.py:98, 105`）。
  - **序号字典缓增与交错归零**：`StorageProxy._record_seq` 按每轮递增键名但永不清理，长跑会缓慢增长内存（`masim/proxy/storage_proxy.py:39, 48-50`）；`CommunicationChannel._next_encoded_message_seq()` 只记一个当前轮次，若波内消息轮次交错会归零覆盖旧 key（`masim/communication/base.py:244-248`）。
  - **缺少控制器基类校验与早停横幅错印**：`_build_controller()` 不检查加载类是否继承自对应的控制器基类，配反两个控制器要到运行期才炸 `AttributeError`（`general_simulator.py:424-429`）；CLI 完成横幅在早停时仍打印配置的 `total_rounds` 而非实际完成轮数（`general_simulator.py:1385`）。

---

## 六、大规模运行的性能瓶颈与架构演进缺口

这一部分结合源码复杂度分析与 61-Actor 实测结果，给出从几十个节点放大到上千/上万节点时最先撞上的墙。

### 6.1 [P1] 轮内控制每层向全图广播 `set_active_senders`，产生 $O(R \cdot L \cdot N)$ 控制 RPC

- **问题直述**：只要配置了 `TopologyController`（**官方模板默认就启用了永远不变的 `AllEdgesActiveController`**），每轮开头以及每跑完一层，`_push_active_senders()` 都会重算全图所有节点的等待名单，向全部 $N$ 个 Actor 逐个发一次 RPC 并全局 `ray.get()`。
- **量化代价**：$N$ 个节点、$L$ 层、$R$ 轮，仅这条控制路径就会产生 $R \times N \times (L + 1)$ 次 Actor RPC。例如 10,000 节点、20 层、100 轮，仅无意义的控制同步就高达 **2,100 万次 RPC**。
- **源码位置**：`masim/simulator/general_simulator.py:456-476, 910`、`configs/_template/topology.yml:116`
- **修复建议**：对静态全激活路径完全跳过动态同步；对动态控制器缓存上一状态，仅增量通知 `expected_senders` 发生变化的下游节点，或直接把本轮等待名单随 `operate()` 参数一并下发。

### 6.2 [P1] 接收端逐条同步写盘，直接抵消了消息批处理的收益

- **问题直述**：传输层已经把发往同一收件人的消息打包成了 `receive_batch`（每批最多 512 条），但 Actor 收到批次后在循环里逐条调 `StorageProxy.record_message()`，而底层 `BlockBasedStoreManager.save()` 每次调用都会同步重写活动 JSON 块和索引文件。
- **实测佐证**：在 61-Actor（1 Hub ↔ 60 Peers、每轮 600 条回传消息）压测中，单轮耗时中位数约 `9.47 s`，其中 `execute_ms` 仅 `20 ms`、`collect_ms` 仅 `58 ms`，而 **`dispatch_ms` 高达 `9.39 s`（占总耗时 99.1%）**，核心瓶颈就卡在逐条写盘上。
- **源码位置**：`masim/node/node.py:86, 116, 157`、`masim/proxy/storage_proxy.py:105, 127, 136`
- **修复建议**：新增真正的 `record_message_batch()` 批量写盘接口，按批或按轮缓冲写入，并在发布轮次完成标记前执行一次持久化刷盘。

### 6.3 [P1] 大扇出消息在 Driver 侧全量物化展开

- **问题直述**：`phase_dispatch()` 会先把本层所有发送者乘以全部目标节点，在 Driver 内存里一次性构造出完整的 `all_messages` 列表，再交给 channel 逐条编码、解码和分桶。
- **后果**：若同层 1,000 个发送者各向 1,000 个目标广播一条消息，Driver 需要先在内存物化 100 万个 `Message` 对象，极易造成内存尖峰与单点 CPU 拥堵。
- **源码位置**：`masim/simulator/general_simulator.py:756-775`、`masim/communication/json_channel.py:194-236`
- **修复建议**：改为按收件人流式分桶，攒满 `_DISPATCH_BATCH_SIZE` 即刻异步投递并限制在途批次数；大载荷改用共享对象引用避免重复复制。

### 6.4 [P2] 全层硬屏障、同步 `ray.get()` 与固定 `num_cpus=0` 的调度限制

- **问题直述**：当前调度按静态层级严格串行推进，即便同层内一个慢节点与旁路无关，其他已就绪分支也必须等整层最慢节点；此外在 `async def` 链路里直接调阻塞式 `ray.get()` 会卡住事件循环，且全体 Actor 写死 `num_cpus=0`（只适配 I/O 密集型，缺少 CPU 密集型资源约束）。
- **源码位置**：`masim/simulator/general_simulator.py:346, 680, 714, 791, 862`
- **修复建议**：保留现有层级同步模式作为确定性基线，同时支持按节点配置 CPU/GPU 资源、在协程链路中使用 `await` 等待 Ray ObjectRef，后续对静态无控制图提供依赖就绪驱动调度。

### 6.5 [P2] 多端口运行时与静态跨轮路由仍为编译期“空壳”（已知能力缺口）

- **问题直述**：配置文件与编译器已经支持声明多个 `input_ports` / `output_ports`、`PortSpec.policy_class`、`EdgeSpec.transform` 以及 `round_envelope_routes`，但运行时 `NodeState` 仍只有单一邮箱，`policy` / `transform` / `Topology.output_ports` 均未消费，`round_envelope_routes` 也不会自动生成跨轮信封（注：`docs/structure/10-boundaries-and-open-questions.md` 与 `16-config-field-map.md` 已坦诚记录了这些边界）。
- **源码位置**：`masim/topology/compiler.py:330`、`masim/node/node.py:87, 105`、`configs/_template/topology.yml:125`
- **修复建议**：统一用 `NodePortRef` 作为运行时寻址单元，把 `NodeState` 升级为按 `(round, port_id)` 隔离的多端口邮箱；在未生效的 policy/route 字段被配置时打出明确 warning，避免用户误以为已经生效。

---

## 七、建议修复路线图

建议按**“先守住结果可信度 → 再补契约和规模瓶颈 → 最后扩展多端口与高级能力”**三步推进：

### 第一阶段（P0）：守住正确性与数据完整性
1. **建立轮内边提交状态与按轮次隔离的邮箱**（解决 1.1、1.2、1.3、5.1）：已投递边不可追溯改写，普通消息严格按轮次校验与消费，清理 `stop` 后的残余邮箱状态。
2. **修复 `HistoryBuffer` 读写、返回与游标**（解决 2.1、2.2、2.5、2.6、2.7、2.8）：保证 `flush()` 不丢冷数据、`run()` 返回有效结果、续跑不覆盖旧批次、时钟保存不可变快照。
3. **修复线上传输序列化与模板深拷贝**（解决 2.3、4.1）：保证 `ndarray`/`bytes` 无损往返，彻底消除共享 Player 模板间的内存串改。
4. **前移 `--fresh` 与运行模式裁决到 `setup()` 之前**（解决 3.1、3.2、3.5、3.6）：安全限定清理范围，不误删父目录/当前目录，回收 `communication.shutdown()`，改用唯一 `simulation_id` 命名 Actor。
5. **补齐跨轮续跑边界保护**（解决 2.4、2.9、1.5）：在完整状态恢复落地前，对带跨轮控制器或缺失完成标记的目录明确拒绝静默续跑，并在提交完成标记前完成跨轮信封全量校验。

### 第二阶段（P1）：统一配置契约、异常清理与核心性能
6. **统一配置模型与跨平台入口**（解决 4.2、4.3、4.4、4.5、4.6、4.7、4.8、4.9）：校验与消费同一份配置、修通 `--rounds` 与 Ray 集群 `address`、补齐 `node_actor.proxy` schema、修复 Windows 反斜杠和 YAML `null` 崩溃。
7. **加固 `setup()` 与 `NodeActor` 异常清理**（解决 3.3、3.4、5.4）：确保任一阶段失败不泄漏 Ray Actor 和代理资源，修正就绪报错日志。
8. **消除两大规模瓶颈**（解决 6.1、6.2、6.3、5.5）：`TopologyController` 改为增量同步（静态跳过）、实现 `record_message_batch()` 批量落盘、补正 `RunMetrics` 耗时归因。
9. **理清节点跳过与多步执行语义**（解决 1.4、5.2、5.3）：显式区分边跳过与节点跳过，修正 `steps_per_turn > 1` 的入向重复投喂和原地篡改。

### 第三阶段（P2）：扩展通用平台表达力
10. 实现真正的多端口运行时（`Mapping[port_id, PortState]`）、端口 policy 与 `EdgeSpec.transform`（6.5）。
11. 将 `round_envelope_routes` 接入可选的自动跨轮路由（6.5）。
12. 规范 `node_id` 标识符、按真实 DAG 最长路径重绘拓扑图、补齐可配置资源与依赖驱动调度（4.10、5.6、6.4）。

---

## 八、最小回归验证清单

后续重构核心时，建议用纯无领域的确定性 `Player` 至少自动化覆盖以下 **12 条核心回归用例**：

| # | 回归场景 | 必须通过的核心断言 |
| :-: | :--- | :--- |
| 1 | 跨层三节点图，Controller 尝试重激活已过层级的边 | 框架直接拒绝非法决策，不进入错误等待 |
| 2 | 第 1 层执行完后 `stop=True`，继续跑第 2 轮 | 第 2 轮绝不消费第 1 轮未处理的普通消息 |
| 3 | `initial_decision()` 返回 `stop=True` | 第 0 层不执行 |
| 4 | 跳过节点全部入边 | 按明确定义跳过该节点或满足既定语义，且不误报就绪失败 |
| 5 | `HistoryBuffer` 写入 80 条（`block_size=50`）后 `flush()` 再查 `get_all()` 和 `run()` 返回值 | `get_all()` 完整返回 80 条，`run()` 返回非空，`get_recent(0) == []` |
| 6 | 发送包含 `np.ndarray` 和 `bytes` 的 `Info` 经 `GeneralCommunicationChannel` 往返 | 接收方拿到的对象类型与数值逐位一致 |
| 7 | 两个节点共享同一 `players.yml` 模板 | 修改一个节点的 `extras`/`group_tags` 不影响另一节点 |
| 8 | 已有输出目录上运行 `--fresh`（静态 + 动态拓扑） | 旧产物清空、不触碰父目录其他实验、`topology_r000000.png` 正常留存 |
| 9 | 已有 5 轮数据 + 跨轮反馈信封中断后 `--resume` | 第 6 轮输入与连续运行一致（或明确拒绝无状态续跑），且冷批次不被覆盖 |
| 10 | 模板配合 `--rounds 10`、YAML `null` 字段、以及 Ray `address="auto"` 配置构造 | 轮数一致无冲突、YAML `null` 不炸 `TypeError`、集群模式不传本地资源键 |
| 11 | Actor / Proxy 初始化中途抛错 | 已启动的其余 Actor、Proxy 和 `communication` 全部被干净回收 |
| 12 | 默认 `AllEdgesActiveController` + 单节点批量接收 1,000 条消息 | 不触发逐层全量控制 RPC，批量落盘无丢条、键唯一、顺序稳定 |

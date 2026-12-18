# 00 · Overview

## 1. 当前仓库范围

`simu-improve` 现在只有通用框架核心，代码都在 `masim/`：

| 模块 | 一句话 |
|------|--------|
| `player/` | Player 行为契约：`Action`、`Info`、`Observation`、`BasePlayer`、`GeneralPlayer` |
| `persona/` | Ray actor 外壳：`BasePersona`、`PlayerPersona` |
| `proxy/` | 基础设施代理：通信队列、存储、监控 |
| `communication/` | 消息模型与通道：`Message`、`SimPacket`、`CommunicationChannel` |
| `simulator/` | 配置校验、拓扑分层调度、轮次生命周期、指标、续跑 |
| `utils/` | 配置加载、拓扑图、HistoryBuffer、Ray 工具、块存储懒加载 |

没有 `examples/`、`configs/`、`tests/` 和领域层实现。`docs/structure/design/` 是收缩前的
历史设计；当前结构以 `docs/structure/` 为准。

## 2. 三层抽象

```text
┌──────────────────────────────────────────────────────────────┐
│ Simulator（Ray driver）                                      │
│   配置 / 拓扑 / 轮次 / execute → collect → dispatch          │
└─────────────────────────┬────────────────────────────────────┘
                          │ operate(), receive_message/batch()
┌─────────────────────────▼────────────────────────────────────┐
│ PlayerPersona（Ray actor）                                   │
│   Player + 三个 Proxy（消息队列 / 存储 / 监控）              │
└──────────────┬─────────────────────────────┬─────────────────┘
               │                             │
      ┌────────▼────────┐           ┌────────▼───────────────┐
      │ BasePlayer      │           │ Proxy                  │
      │ 行为（What）     │           │ 基础设施（How）        │
      └─────────────────┘           └────────────────────────┘
```

- **Player = What**：只关心 `perceive → decide → act`，产出 `Action`；状态在
  `self.state.custom_state`。
- **Persona = When**：Simulator 唯一直接调用的对象；负责就绪检查、入向投递、调用
  `Player.turn()`、记录与返回待发消息。Player 对外部是隐藏的。
- **Proxy = How**：同进程内的基础设施适配层；Persona 组合三个代理，Player 不直接
  接触消息队列、块存储或监控缓冲区。
- **Simulator**：拥有全局拓扑、轮次与 actor 生命周期；不直接访问 Player 内部。

## 3. 对象与核心数据流

```text
Player.decide() 的 payload 里可以带 outbound_messages
  → GeneralPlayer.prepare_pending_info() 生成 Info，放入 pending_info
  → Persona.operate() 把 Info 放进 SendReceiveProxy 的发送队列并返回 Simulator
  → Simulator.phase_dispatch()
      build_message_from_info(Info) → Message
      → GeneralCommunicationChannel.encode_message → SimPacket
      → 按收件人批量 ray.remote(receive_batch)
  → PlayerPersona.receive_batch / receive_message
      StorageProxy 记录 → SendReceiveProxy.handle_incoming(Message) → Info
  → 下一个层级的 Persona.operate()
      is_received_ready() → get_received_infos() → Player.receive_info()
```

三条消息表示的边界：`Info`（业务内容）→ `Message`（路由信封）→ `SimPacket`
（线格式）。详见 [06-communication.md](06-communication.md)。

## 4. 时间、顺序与拓扑

- 时间不是墙钟，而是 `round → level → step` 的层级结构。
- `topology.yml` 提供显式的 `sources` 与 `connections`；每条有向边代表"允许发送"，
  BFS 从 `sources` 求出执行层（level 0、level 1……）。
- 层内可并行；上一层 `dispatch` 全部完成之后才进入下一层 `execute`。
- 没有显式的 `sources` 时，所有节点在同一层执行。
- 消息是否已送达由接收方 Player 的 `is_received_ready()` 判定，Persona 只提供
  已收到的 sender 集合；不满足是硬错误，不做忙等或静默继续。

## 5. 模块文档

| 问题 | 去哪里看 |
|------|----------|
| 怎么从配置跑起来、一轮怎么转 | [02-runtime-flow.md](02-runtime-flow.md) |
| Player 有哪些字段和钩子 | [03-player.md](03-player.md) |
| Persona 的 `operate()` 到底做了什么 | [04-persona.md](04-persona.md) |
| 三个 Proxy 各管什么 | [05-proxy.md](05-proxy.md) |
| `Info/Message/SimPacket` 怎么转换 | [06-communication.md](06-communication.md) |
| Simulator 的 setup、轮次、拓扑切片 | [07-simulator.md](07-simulator.md) |
| 配置、BFS、HistoryBuffer、Ray 工具 | [08-utils.md](08-utils.md) |
| 记录键、指标文件、续跑边界 | [09-state-and-observability.md](09-state-and-observability.md) |
| 哪些还没做、哪些是刻意取舍 | [10-boundaries-and-open-questions.md](10-boundaries-and-open-questions.md) |

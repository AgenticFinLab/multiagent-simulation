# 15 · MASBS Config Template → MASim

原始文档与模板保存在
[`docs/structure-masbs/`](../structure-masbs/README.md)；
本页说明如何把旧 MASBS 七块配置迁移到当前 MASim 配置。
当前可校验模板是 [`configs/_template/main.yml`](../../configs/_template/main.yml)。

## 1. 顶层 block 对比

| MASBS block | 当前 MASim | 处理 |
|---|---|---|
| `data` | 无 | 数据集加载不属当前 core，删除 |
| `environment` | `environment`（仅 `dotenv_path`/`workspace`） | 只有这两个字段；`seed` 移到 `setting.seed`；`raise_on_error`、`data_store`、`device_map` 当前 core 没有对应实现 |
| `agents` | `players` + `topology.nodes` | `players` 是可复用 Player 模板；每个节点在 `topology.nodes` 中用 `player` 引用模板 |
| `topology` | `topology` | 保留为核心配置；节点改为显式定义并引用 `players`，见第 2 节 |
| `training` | 无 | 当前 core 不提供训练/优化器配置 |
| `log` | `setting.record_path` / `communication.storage_path` | 旧 log 字段多数无对应实现；详见第 4 节 |
| `evaluation` | 无 | evaluation 随旧领域层删除 |

当前新增的顶层块：`setting`、`communication`、`ray`，以及可选的
`simulation_id`。`environment` 的两个字段目前 schema 接受但 GeneralSimulator
不读取；不要把业务配置依赖放到这里。

## 2. topology 字段级对比

| MASBS 模板 | 当前 MASim | 说明 |
|---|---|---|
| `id` / `name` | `id` / `name` | 相同含义，均可选 |
| `stop_mode` | 无直接字段 | 由 `TopologyController.decision.stop` 表达；当前没有静态 stop-mode 配置 |
| `nodes: [ {id,node_class,node_config,...} ]` | `topology.nodes.<node_id>: {player, name, ...}` | 节点 key 是 node id；必须写 `player` 引用 `players` 模板；`node_class` → `players.<template>.class`；Player 配置 → `players.<template>.config` |
| 节点 `name` | `topology.nodes.<node_id>.name` | 编译为 `NodeSpec.name`；也作为该节点 `PlayerConfig.name` |
| 节点 `input_ports` / `output_ports` | `topology.nodes.<node_id>.input_ports` / `output_ports` | 不再是“覆盖”，而是节点定义里的端口声明 |
| 节点 `node_config` 里的节点级设置 | `topology.nodes.<node_id>.node_actor` | actor/proxy 配置归节点，而不是 Player 模板 |
| 端口 `purpose` / `envelope_kind` | 无对应字段 | 旧展示/路由元数据，当前 `PortSpec` 无这两个字段 |
| 端口 `id` / `required` / `policy_class` / `policy_config` | 同名 | 结构保留；policy 目前是静态声明，未接入运行时 |
| `edges: [ {source_port,target_port,edge_id,envelope_transforms} ]` | `sources` + `connections` | `sources` 必填且必须精确等于零入度 node id；`connections` 为 `node_id → [node_id,...]` 邻接表；边 id 由端口自动生成；`envelope_transforms` 没有配置入口 |
| `output_ports: [ {node_id,port_id} ]` | `output_ports: ["node.port", ...]` | 地址改成字符串形式，且必须指向已有 output port |
| `round.num_rounds` | `round.num_rounds` | 相同；若写必须等于 `setting.total_rounds` |
| `round.transition_controller` | `round.transition_controller` | spec 形状相同（`class` + `controller_config`）；当前 core 无内置实现，可省略 |
| `round.transition_controller.round_envelope_routes` | `round.round_envelope_routes` | 位置上移到 `round` 下；只编译为静态声明，Simulator 当前不会据此自动生成 envelope |
| `topology_controller` | `controller` | 键名改变；spec 同样是 `class` + `controller_config`，当前有内置 `AllEdgesActiveController` |
| `sources` / `connections` | 当前新增且必填 | MASBS 用 `edges` 列表；MASim 用 `sources` + 邻接表，`sources` 必须精确等于零入度节点 |
| 节点到 Agent 的 `agent_ref` | `topology.nodes.<node_id>.player` | 一个 Player 模板可被多个 node 引用；node id 可与 template key 不同 |

`topology.nodes.<node_id>.player` 的 key 必须存在于 `players`；`sources`、
`connections`、`round_envelope_routes`、`output_ports` 中的节点引用都使用
**node id**，不是 player 模板 key。端口可写字符串或
`{id, required, policy_class, policy_config}` mapping。

## 3. agents → players

旧模板的 Agent 定义拆成两部分：

```yaml
# players.yml：可复用的 Player 模板
default_player:
  class: "my_pkg.players:MyPlayer"    # BasePlayer 子类
  config:
    role: "player"
    steps_per_turn: 1
    extras: {}
```

```yaml
# topology.yml：节点级身份、端口和 actor 配置
nodes:
  solver_node:
    name: "Solver"
    player: default_player
    input_ports: [...]
    output_ports: [...]
  reviewer_node:
    name: "Reviewer"
    player: default_player             # 与 solver_node 共用同一 Player 模板
```

要点：

- 节点 id 是 `topology.nodes` 的 mapping key；节点显示名和 `PlayerConfig.name`
  来自 `topology.nodes.<id>.name`；`PlayerConfig.identity` 由编译器设为 node id。
- 同一个 Player 模板可以由多个 node 引用。无需、也不再支持
  `num_instances`；需要更多节点就在 `topology.nodes` 中声明更多节点。
- `players.<template>.config` 只接受 PlayerConfig 字段：`role`、
  `steps_per_turn`、`group_tags`、`extras`。`name`、`identity` 不能写。
- 旧 agent 的 `client` / 模型 / prompt / prompt 变量等不再由 core 消费。应用
  需要的话放进 `config.extras`，由自己的 Player 子类读取。
- `node_actor` 是节点级可选 actor/proxy 配置，写在
  `topology.nodes.<node_id>.node_actor`；省略时 Simulator 自动派生
  storage/monitoring 路径并补空 communication 块。

## 4. 其他 block

| MASBS 字段 | 当前处理 |
|---|---|
| `environment.seed` | 移到 `setting.seed` |
| `environment.dotenv_path` | 同名保留；当前 core 不读取 |
| `environment.raise_on_error` | 无对应配置：当前 core 的错误直接 raise |
| `environment.data_store` | 无对应：`Payload/DataRef/DataStore` 尚未实现 |
| `environment.device_map` | 无对应：core 没有模型客户端/设备分配 |
| `log.save_folder` | 改由 `setting.record_path`（storage）与 `communication.storage_path`（编码消息）控制；monitoring / checkpoints 从 `record_path` 派生 |
| `log.existing_run` | 由 `run(resume=..., fresh=...)` 显式控制，不是配置字段 |
| `log.log_level` | 不在配置 schema；用 Python `setup_logging()` 控制 |
| `log.checkpoint_step_interval` | 无对应：checkpoint/restore 调用链未接线 |
| `log.log_step_interval` | 无对应 |
| `training.*` | 无对应；当前 core 不训练 |
| `evaluation.*` | 无对应 |

## 5. 迁移时必须检查的硬约束

1. 每个 `topology.nodes.<node_id>` 必须写 `player`，且它必须是 `players` 中存在的模板 key。
2. `topology.sources` 必须精确等于零入度节点集合（node id，不是 player key）。
3. 多端口的节点：必须声明默认名 `inbox` / `outbox`；单端口可自动取唯一的端口。
4. `topology.round.num_rounds` 若填写，必须与 `setting.total_rounds` 一致。
5. controller spec 的 `class` 是 import path，`controller_config` 是构造器 kwargs。
6. `output_ports` 和 `round_envelope_routes` 地址必须是已存在的端口。
7. 不要把 MASBS 的 `node_class`、`node_config`、`edges`、`topology_controller`、
   `stop_mode` 原样照搬；按上面的字段名迁移。
8. 当前 compiler 不接受显式空端口列表（旧模板可写 `input_ports: []` /
   `output_ports: []`）。若节点不需要某方向的端口，省略该字段；编译器会提供
   默认 `inbox` / `outbox`。不要照搬空列表，否则 `_parse_ports()` 会报
   `must not be empty`。
9. 同一个 Player 模板可被多个节点引用；不要在 `players` 模板里写 `name`、
   `identity` 或 `num_instances`。

## 6. 当前模板实际覆盖

`configs/` 目录只有配置文件，只有 `_template/` 下的三份 YAML：

- `main.yml`：根块与 `!include`
- `topology.yml`：显式 nodes、ports、player 引用、controller、round、output_ports
- `players.yml`：可复用 Player 模板与 Player 配置

覆盖内容：

- `setting` / `communication` / `ray` / `players`
- topology 的 `nodes` 显式 ports、`player` 引用、`controller`、`round`、
  `round_envelope_routes`、`output_ports`
- `solver_a_node` 带 `node_actor` 的可选节点级配置示例
- 3 个 Player 模板：`question_player` / `worker_player` / `reviewer_player`
- 4 个节点，其中 `solver_a_node` 和 `solver_b_node` 同时引用
  `worker_player`，另有各自独立的 node id、name、ports

`configs/` 只包含 YAML，不包含 config-local Python 文件；模板中的
`players.worker_player.class` 指向 core 的
`masim.player.general_player:GeneralPlayer`。该默认 Player 不会发出
`outbound_messages`，所以带边的模板是 schema reference，实际运行需换成应用自己的
Player 类。模板已通过 `load_and_validate_config()` 与 `compile_topology()`。
`configs/_template` 不包含 `data`、`agents`、`training`、`log`、`evaluation`
五块，因为它们不在当前 MASim core 的配置模型中。

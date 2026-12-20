# 15 · MASBS Config Template → MASim

原始文档与模板保存在
[`docs/structure-masbs/`](../structure-masbs/README.md)；
本页只说明如何把旧 MASBS 七块配置迁移到当前 `config_schema.py` 的 MASim 配置。
当前可校验模板是 [`configs/_template/main.yml`](../../configs/_template/main.yml)。

## 1. 顶层 block 对比

| MASBS block | 当前 MASim | 处理 |
|---|---|---|
| `data` | 无 | 数据集加载不属当前 core，删除 |
| `environment` | `environment`（仅 `dotenv_path`/`workspace`） | 只有这两个字段；`seed` 移到 `setting.seed`；`raise_on_error`、`data_store`、`device_map` 当前 core 没有对应实现 |
| `agents` | `players` | 节点 id 改为 player key；`class` 现在是 Player 类，不是 AgentFactory |
| `topology` | `topology` | 保留为核心配置，但节点/边/端口形状改变，见第 2 节 |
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
| `nodes: [ {id,node_class,node_config,...} ]` | `players: { <id>: {class, config, ...} }` | 节点 id 是 player key；`node_class` → `players.<id>.class`；`node_config` → `players.<id>.config` / 可选的 `node_actor` |
| 节点 `name` | `players.<id>.name` | 编译为 `NodeSpec.name` |
| 节点 `input_ports` / `output_ports` | `topology.nodes.<id>.input_ports` / `output_ports` | `topology.nodes` 现在是**按 node id 覆盖端口的 mapping**，不是节点类列表 |
| 端口 `purpose` / `envelope_kind` | 无对应字段 | 旧展示/路由元数据，当前 `PortSpec` 无这两个字段 |
| 端口 `id` / `required` / `policy_class` / `policy_config` | 同名 | 结构保留；policy 目前是静态声明，未接入运行时 |
| `edges: [ {source_port,target_port,edge_id,envelope_transforms} ]` | `sources` + `connections` | `sources` 必填且必须精确等于零入度节点；`connections` 为 `sender → [target,...]` 的邻接表；边 id 由端口自动生成，不能自定义；`envelope_transforms` 没有配置入口 |
| `output_ports: [ {node_id,port_id} ]` | `output_ports: ["node.port", ...]` | 地址改成字符串形式，且必须指向已有 output port |
| `round.num_rounds` | `round.num_rounds` | 相同；若写必须等于 `setting.total_rounds` |
| `round.transition_controller` | `round.transition_controller` | spec 形状相同（`class` + `controller_config`）；当前 core 无内置实现，可省略 |
| `round.transition_controller.round_envelope_routes` | `round.round_envelope_routes` | 位置上移到 `round` 下；只编译为静态声明，Simulator 当前不会据此自动生成 envelope |
| `topology_controller` | `controller` | 键名改变；spec 同样是 `class` + `controller_config`，当前有内置 `AllEdgesActiveController` |
| （新增）`type` / `sources` / `connections` | 当前必填 | MASBS 用 `nodes` + `edges`；MASim 改成邻接表描述，`sources` 必须精确等于零入度节点 |

补充：当前额外支持 `topology.id`、`topology.name`；`nodes` 的端口覆盖是
`Dict[node_id, {input_ports, output_ports}]`；端口可以写字符串或
`{id, required, policy_class, policy_config}` mapping。

## 3. agents → players

旧模板：

```yaml
Agent_1:
  name: "Solver"
  class: "masbs.agents:MafAgentFactory"
  config:
    client: {...}
    inference_config: {}
    generation_config: {...}
    sys_message: "..."
    user_message: "..."
```

当前模板：

```yaml
solver:
  name: "Solver"
  num_instances: 1
  class: "my_pkg.players:MyPlayer"   # 现在是 BasePlayer 子类
  config:
    identity: "solver"               # 必须等于展开后的 player key
    role: "player"
    steps_per_turn: 1
```

要点：

- 节点/拓扑引用使用 player key（上例 `solver`），不再有 `node_config.agent_ref`。
- 旧 agent 的 `client` / 模型 / prompt / prompt 变量等不再由 core 消费。应用层
  需要的话放进 `config.extras`，由自己的 Player 子类读取；不要把旧字段直接塞进
  `PlayerConfig` 的顶层，因为 PlayerConfig 只接受
  `identity/role/steps_per_turn/group_tags/extras`（以及 `name` 由 block 提供）。
- `num_instances: 1` 保持 key 不变；大于 1 时才展开为 `<key>_1..N`，并且
  `config.identity` 必须等于最终展开后的 key。
- `node_actor` 是可选的 actor 级 proxy 配置；省略时 Simulator 自动派生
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

1. `players[*].config.identity == player key`（多实例展开后的 key）。
2. `topology.sources` 精确等于零入度节点集合，不能只写“入口节点”。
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

## 6. 当前模板实际覆盖

`configs/` 目录只有配置文件，只有 `_template/` 下的三份 YAML：

- `main.yml`：根块与 `!include`
- `topology.yml`：拓扑核心配置
- `players.yml`：Player 类与配置

覆盖内容：

- `setting` / `communication` / `ray` / `players`
- topology 的 `nodes` 显式 ports、`controller`、`round`、
  `round_envelope_routes`、`output_ports`
- 一个带 `node_actor` 的可选配置示例

`configs/` 只包含 YAML，不包含 config-local Python 文件；模板中的
`players.<id>.class` 指向 core 的 `masim.player.general_player:GeneralPlayer`。
该默认 Player 不会发出 `outbound_messages`，所以带边的模板是 schema reference，
实际运行需换成应用自己的 Player 类。模板已通过 `load_and_validate_config()` 与
`compile_topology()`。`configs/_template` 不包含 `data`、`agents`、`training`、
`log`、`evaluation` 五块，因为它们不在当前 MASim core 的配置模型中。

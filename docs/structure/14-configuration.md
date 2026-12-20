# 14 · Configuration

配置文件只描述输入；所有运行时结构（Topology、Node、NodeActor、controller）由
`SimulationConfig` 与 `compile_topology()` 生成。可直接校验的当前模板见
[`configs/_template/main.yml`](../../configs/_template/main.yml)。实际模板的
`players.yml` 定义了 3 个 Player 模板，`topology.yml` 定义了 4 个节点，其中
`solver_a_node` 和 `solver_b_node` 共用 `worker_player`。MASBS 旧模板的逐字段
迁移对照见 [15-masbs-template-migration.md](15-masbs-template-migration.md)，各字段的
消费模块与生效状态见 [16-config-field-map.md](16-config-field-map.md)。

## 1. 加载顺序

```text
YAML
→ load_config(path)             !include、环境变量插值
→ validate_simulation_config()  pydantic 边界校验
→ SimulationConfig(**config)
→ compile_topology(...)         Topology 编译/结构校验（Simulator.setup）
```

`run()` 和 `BaseSimulationRunner.from_config()` 都执行 schema 校验；`from_config()`
使用 `load_and_validate_config(path)`。`validate_simulation_config(raw)` 返回原始
dict（不应用 schema 默认值）。`load_config()` 不再自动展开 player 实例；节点在
`topology.nodes` 中显式声明。

## 2. 顶层 block

| block | 说明 |
|---|---|
| `setting` | 运行身份和输出根：`name`、`record_path`、`round_history_limit`、`total_rounds` 必填；`seed`、`description`、`save_diagram_interval` 可选 |
| `topology` | `nodes` 节点定义 + `sources` / `connections` + 可选 controller / round / output_ports |
| `players` | 可复用的 Player 模板字典 |
| `communication` | `storage_path` 必填；`record_messages` 默认 True，`message_block_size` 默认 500 |
| `ray` | `namespace` 必填；其他 Ray 参数透传 |
| `environment` | schema 可选；当前内核不读取 |
| `simulation_id` | 可选；缺省时生成 `sim_<timestamp>_<uuid8>` |

根级未知字段会被 pydantic 拒绝。

## 3. players：可复用的 Player 模板

`players` 的 key 是模板名，不是节点 id。多个节点可以引用同一个模板；节点 id、
节点显示名、端口和 node-level actor 配置都放在 `topology.nodes`。

```text
<player_template_key>:
  class: "module:PlayerClass"     # pydantic 字段名 class_，YAML 别名 class
  config:                         # 可选，字段对应 PlayerConfig
    role: "player"
    steps_per_turn: 1
    group_tags: []
    extras: {}
```

- `config` 只接受 `PlayerConfig` 的 Player 级字段：
  `role` / `steps_per_turn` / `group_tags` / `extras`；`name`、`identity` 必须
  由拓扑节点派生，不能在模板里设置。额外场景数据放进 `extras`。
- 节点的 `name` 进入 `NodeSpec.name` 和 `PlayerConfig.name`，节点 id 进入
  `PlayerConfig.identity`。这两个值由 `compile_topology()` 写入 NodeSpec。
- `node_actor`（Storage/Monitoring/SendReceive proxy 配置）属于节点，放在
  `topology.nodes.<node_id>.node_actor`，不再放在 Player 模板里。
- `num_instances` 不再是配置字段。要多个节点复用同一 Player 模板，直接在
  `topology.nodes` 中写多个 node 并引用同一个 `player` key。

## 4. topology：节点定义

顶层 `nodes` 现在是必填的节点定义 mapping；key 是 node id：

```yaml
topology:
  id: template
  name: "Template topology"
  type: directed
  sources: [question_node]
  connections:
    question_node: [solver_node]
    solver_node: [reviewer_node]
    reviewer_node: []
  nodes:
    question_node:
      name: "Question source"     # 可选，缺省为 node id
      player: default_player     # 必填：引用 players 中的模板 key
      input_ports: [...]          # 可选；省略使用默认端口
      output_ports: [...]
      node_actor: {...}           # 可选，node 级 actor/proxy 配置
    solver_node:
      name: Solver
      player: default_player
      input_ports: [...]
      output_ports: [...]
    reviewer_node:
      name: Reviewer
      player: default_player
      input_ports: [...]
      output_ports: [...]
  controller: {class: "module:Class", controller_config: {...}}
  round:
    num_rounds: 2
    transition_controller: {class: "...", controller_config: {...}}
    round_envelope_routes:
      - id: route_id
        from: "node_id.output_port"
        to: ["node_id.input_port"]
  output_ports: ["node_id.output_port"]
```

端口可写字符串或 `{id, required, policy_class, policy_config}`。端口当前是静态
Topology 契约（编译/校验端口引用）；Node 运行时仍是 node 级单 mailbox，policy 尚
未执行。

其他约束：

- `type` 必填且是非空字符串；`sources` 必须非空并精确等于零入度节点；
  `connections` 的 sender / target 和 `sources` 都是 node id（不是 player key）。
- 每个 `nodes.<node_id>.player` 必须存在于 `players`；一个 Player 模板可被
  多个 node 引用。`topology.nodes` 的 node id 必须存在对应 player 引用。
- 节点有多个 input/output port 时必须在 `connections` 匹配默认名
  `inbox` / `outbox` 或声明唯一端口；单端口会自动使用唯一端口。
- `topology.round.num_rounds` 若写必须等于 `setting.total_rounds`。
- controller spec 的 `class` 是 import path；`controller_config` 作为构造器 kwargs。
  兼容别名 `controller_class` / `config` 也被接受；无 controller 时边全 active。
- `output_ports` 和 `round_envelope_routes` 地址必须引用存在的端口。
  `round_envelope_routes` 是编译后的静态声明，Simulator 当前只注入
  `RoundTransitionController` 返回的 envelope，不会按 routes 自动生成 envelope。
- `Topology.edges` 是当前轮 DAG；`EdgeSpec.transform` 目前没有配置输入端。
- 未知字段：根级 `extra="forbid"`；`players.*` 模板、`topology.nodes.*`、
  Player `config` 为 `extra="forbid"`；其余扩展块按 schema 声明接受。

## 5. ray / environment

`ray.namespace` 是 `ensure_ray()` 的必填键；`num_cpus`、`object_store_memory`、
`num_gpus`、`address`、`logging_level`、`runtime_env` 可选透传。`actor_options`
只接受 `max_restarts`、`max_task_retries`、`max_concurrency`。

`environment` 在 schema 中定义 `dotenv_path`、`workspace` 两个可选字段，当前内核
不主动读取这两个值；其他键保留给应用层。

## 6. 可选值与默认行为

- `setting.save_diagram_interval` 缺省/0：不保存后续拓扑图；正数按轮间隔保存。
- `setting.seed` 设置后会注入每个 Player 的 `extras["seed"]`。
- `communication.record_messages`（默认 True）、`message_block_size`（默认 500）
  与运行时读取的默认值一致；pydantic 不会把默认值写回原 dict。
- `setting.round_history_limit` 是 `HistoryBuffer` 的 hot entry limit。

## 7. 最小骨架

```yaml
setting:
  name: demo
  record_path: /tmp/demo/records
  round_history_limit: 20
  total_rounds: 2
communication:
  storage_path: /tmp/demo/communication
ray:
  namespace: demo
topology:
  type: directed
  sources: [a_node]
  connections: {a_node: [b_node], b_node: [c_node], c_node: []}
  nodes:
    a_node: {name: A, player: default_player}
    b_node: {name: B, player: default_player}
    c_node: {name: C, player: default_player}
players:
  default_player:
    class: "my_pkg.players:MyPlayer"
    config: {steps_per_turn: 1}
```

`node_actor` 可省略；Simulator 会补齐 storage / monitoring / communication 的
proxy 配置块和派生路径。

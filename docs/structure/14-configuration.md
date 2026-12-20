# 14 · Configuration

配置文件只描述输入；所有运行时结构（Topology、Node、NodeActor、controller）由
`SimulationConfig` 与 `compile_topology()` 生成。可直接校验的当前模板见
[`configs/_template/main.yml`](../../configs/_template/main.yml)；MASBS 旧模板的
逐字段迁移对照见 [15-masbs-template-migration.md](15-masbs-template-migration.md)，各字段的
消费模块与生效状态见 [16-config-field-map.md](16-config-field-map.md)。

## 1. 加载顺序

```text
YAML
→ load_config(path)             !include、环境变量、num_instances 展开
→ validate_simulation_config()  pydantic 边界校验
→ SimulationConfig(**config)
→ compile_topology(...)         Topology 编译/结构校验（Simulator.setup）
```

`run()` 和 `BaseSimulationRunner.from_config()` 都执行 schema 校验；`from_config()`
使用 `load_and_validate_config(path)`。`validate_simulation_config(raw)` 返回原始
dict（不应用 schema 默认值）。

## 2. 顶层 block

| block | 说明 |
|---|---|
| `setting` | 运行身份和输出根：`name`、`record_path`、`round_history_limit`、`total_rounds` 必填；`seed`、`description`、`save_diagram_interval` 可选 |
| `topology` | 图结构 + 可选 controller / round / port 覆盖 |
| `players` | 非空 player 模板字典 |
| `communication` | `storage_path` 必填；`record_messages` 默认 True，`message_block_size` 默认 500 |
| `ray` | `namespace` 必填；其他 Ray 参数透传 |
| `environment` | schema 可选；当前内核不读取 |
| `simulation_id` | 可选；缺省时生成 `sim_<timestamp>_<uuid8>` |

根级未知字段会被 pydantic 拒绝；子 block 默认允许扩展字段（`extra="allow"`）。

## 3. players

每项必须有：

```text
name: 显示名
num_instances: >= 1
class: "module:PlayerClass"         # pydantic 字段名是 class_，YAML 别名是 class
config: {identity: <node_id>, ...}    # config.identity 必填且必须等于展开后的 key
node_actor: {...}                      # 可选；proxy 子块缺省由 Simulator 补齐
```

`num_instances > 1` 时 `load_config` 生成 `<key>_1..<key>_n`，`name` 加
` 1..n`，并把 `topology.sources` / `connections` 同步改写为实例 key。
`topology.nodes` / `topology.output_ports` / `round.round_envelope_routes` 不参与
自动展开，涉及多实例时需直接写展开后的 `<key>_N`。
`config.identity` 必须与最终的 player key 相同；`Player`、NodeActor、NodeState、
storage 路径、消息 sender 与 topology node 都以它为身份。

`node_actor.proxy` 可含 `storage`、`monitoring`、`communication` 三块；Simulator 从
`setting.record_path` 派生 storage / checkpoint / monitoring 路径并填入对应块。
缺失整个 `node_actor` 时运行时补齐 proxy 块；`storage` / `monitoring` 会收到派生路径，
`communication` 默认为 `{}`（SendReceiveConfig 的字段可取默认）。

## 4. topology

必填的拓扑邻接字段：

```text
type: "directed" 等
sources: [node_id, ...]        # 非空；必须精确等于零入度节点
connections: {source: [target, ...]}
```

可选字段（与 `TopologySchema` 的嵌套 schema 一一对应）：

```text
nodes:
  <node_id>:                   # 只能覆盖已有 player 的端口声明
    input_ports: [inbox | {id, required, policy_class, policy_config}]
    output_ports: [...]
controller: {class: "module:Class", controller_config: {...}}
round:
  num_rounds: <int>            # 省略则使用 setting.total_rounds；若写则必须相等
  transition_controller: {class: ..., controller_config: {...}}
  round_envelope_routes:
    - id: route_id
      from: "node.output_port"
      to: ["node.input_port"]
output_ports: ["node.output_port", ...]
id: ...
name: ...
```

`TopologySchema` 用 `TopologyNodeSchema`、`PortSchema`、`ControllerSpecSchema`、
`TopologyRoundSchema`、`RoundEnvelopeRouteSchema` 校验这些块；`compile_topology()`
再做端口/边引用、重复、环路与可达性校验。

说明：

- `connections` 是当前拓扑的邻接写法；节点只声明一个输出/输入端口时自动映射到它，
  多个端口时必须使用 `outbox` / `inbox` 默认名，否则报歧义错误。
- `sources` 与零入度节点必须完全一致；`connections` 是 sender → targets 邻接表，
  没有出边的 sink 可以不写，也可以写成 `reviewer: []`；重复边、未知边、环、
  不可达节点都会让 `compile_topology()` 抛 `TopologyError`。
- `Topology.edges` 是当前轮 DAG；`round_envelope_routes` 是编译后的静态声明，
  不进入 edge/DAG，模拟器当前也不按它自动生成 envelope——跨轮数据必须由
  `RoundTransitionController` 返回。
- controller spec 的 `class` 由 `load_class()` 加载；`controller_config` 的键会被
  作为 className(**config) 的 kwargs 传入。也可写 `controller_class` / `config`
  兼容键。
- 没有配置 `controller` 时，所有边 active；没有 `transition_controller` 时轮数
  由 `setting.total_rounds` 决定。
- 端口声明、`output_ports` 和 `EdgeSpec.transform` 目前是静态契约；Node 运行时
  仍是 node 级单 mailbox，port policy / transform 尚未执行，`transform` 也没有
  配置输入端（见 [10-boundaries-and-open-questions.md](10-boundaries-and-open-questions.md)）。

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
topology:
  type: directed
  sources: [a]
  connections: {a: [b], b: [c]}
communication:
  storage_path: /tmp/demo/communication
ray:
  namespace: demo
players:
  a:
    name: A
    num_instances: 1
    class: "my_pkg.players:MyPlayer"
    config: {identity: a, steps_per_turn: 1}
  b:
    name: B
    num_instances: 1
    class: "my_pkg.players:MyPlayer"
    config: {identity: b, steps_per_turn: 1}
  c:
    name: C
    num_instances: 1
    class: "my_pkg.players:MyPlayer"
    config: {identity: c, steps_per_turn: 1}
```

`node_actor` 整个可省略；Simulator 会补齐 storage / monitoring / communication 的
proxy 配置块和派生路径。

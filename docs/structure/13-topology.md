# 13 · Topology

`masim/topology/` 把拓扑从配置 dict 提升为一等对象。`Topology` 是编译后的静态
结构；运行时动态由 controller 决定，不改 `Topology` 的节点、端口和边。

## 1. 核心对象

```text
Topology
├── id / name
├── nodes: Mapping[node_id, NodeSpec]
├── edges: tuple[EdgeSpec, ...]
├── sources: tuple[node_id, ...]
├── execution_levels: tuple[tuple[node_id, ...], ...]
├── round: RoundSpec
│     ├── num_rounds
│     ├── transition_controller: ControllerSpec | None
│     └── round_envelope_routes: tuple[RoundEnvelopeRoute, ...]
├── controller: ControllerSpec | None
└── output_ports: tuple[NodePortRef, ...]

NodeSpec: id, name, player_ref, player_class, player_config,
          node_actor_config, input_ports, output_ports
PortSpec: id, required, policy_class, policy_config
EdgeSpec: id, source_node, source_port, target_node, target_port, transform
```

`NodeSpec` / `PortSpec` / `EdgeSpec` 是 frozen dataclass；`Topology` 同样 frozen。
frozen 只约束字段重绑定：`nodes`、`player_config`、`node_actor_config` 等嵌套
映射仍是普通 dict，按只读约定使用。`NodeSpec.node_actor_config` 保存编译时的
原始 block；Simulator 启动 actor 时会 copy 它，补上 `record_path` 派生路径与缺省
`communication` 后再传给 NodeActor，因此 NodeActor 使用的是有效运行时副本。`Topology` 还缓存一个 legacy `TopologyGraph`
仅用于 `save_round_diagram()`。

## 2. 编译入口

```python
from masim.topology import compile_topology

topology = compile_topology(
    topology_config=config.topology,
    player_configs=config.players,
    total_rounds=config.setting["total_rounds"],
)
```

`GeneralSimulator.setup()` 使用同样的入口。编译发生在创建任何 NodeActor 之前。

编译内容：

1. `topology.nodes.<node_id>` → `NodeSpec`；`player` 引用 `players` 模板，`name`
   默认是 node id，未声明端口时生成默认 `inbox` / `outbox`；
2. `topology.connections` 的 `node_id → [targets]` → 端口级 `EdgeSpec`；
3. 校验 sources、连接引用、重复边、节点可达性、DAG 环；
4. 计算 `execution_levels` —— 使用 DAG 最长路径层级，而不是 BFS 最短层；
5. 解析每个 node 的 `input_ports` / `output_ports`（或默认端口）；
6. 解析可选 `topology.controller` 与 `topology.round` controller spec。

`players.<template>` 可以被多个节点引用；编译时每个节点把自己的 node id 注入
`player_config["identity"]`、把 node name 写入 `NodeSpec.name`。端口多于一个且
没有默认名时，`connections` 会报歧义。

## 3. 控制器

`Topology.controller` 配置 `TopologyController`：

```yaml
topology:
  controller:
    class: "my.pkg:MyTopologyController"
    controller_config: {}
```

Simulator 每轮开始时调用 `initial_decision()`；每个 level 完成 `phase_collect()` 后
调用 `decide(...)`。返回值 `TopologyDecision` 必须把全部 edge id 分成
`active_edge_ids` 与 `skipped_edge_ids` 两个互斥集合，可选 `stop`。

没有配置 controller 时，不启用动态边过滤，行为等同于静态拓扑（全部边 active）。

`topology.round.transition_controller` 是跨轮 controller：

```yaml
  round:
    num_rounds: 2
    transition_controller:
      class: "my.pkg:MyRoundTransitionController"
      controller_config: {}
```

它返回 `RoundTransition(round_idx, envelopes, stop_after_this_round, reason)`。每个
`RoundEnvelope` 引用已有的 output port 与 input port。`GeneralSimulator.run_round()`
在轮尾生成，下一轮开始时由 Simulator 注入目标 NodeActor；`run()` 会在
`stop_after_this_round=True` 时停止后续轮次；`initial_round_transition()` 返回的
stop 也同样在第 1 轮结束后生效。

没有配置时仍按 `setting.total_rounds` 顺序执行。`topology.round.num_rounds`
必须等于 `setting.total_rounds`。

## 4. 当前边界

- 本轮 DAG 边不能形成环；跨轮反馈由 `RoundEnvelope` 表达，不进入当前轮
  `Topology.edges`。
- `Topology` 没有 `.graph` 可变句柄；运行中不能原地修改节点/边。结构变化需要编译
  新的 `Topology`，并通过替换 Simulator 的 topology 对象完成。
- 端口目前有静态声明与传播，但运行时 mailboxes 仍是 node 级单 mailbox；按端口
  独立缓冲、input policy 和 transform 的执行尚未接入 `Node.operate()`，
  `EdgeSpec.transform` 也还没有配置输入端。
- `TopologyController` 的 active/skip 已接到 Simulator 的 dispatch 过滤与
  NodeState expected-sender 更新；它不修改 `Topology`。
- `RoundTransitionController` 的 envelope 注入已接入 `Node.receive_round_envelopes()`；
  controller 的 `outputs` 参数是上一轮的 `turn_results` 字典（按 node id）。
- `RoundTransitionController.initial_round_transition()` 只在第 1 轮开始调用；
  resume 从中途轮开始时只调用 `next_round_transition()`。

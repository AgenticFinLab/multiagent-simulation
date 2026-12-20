# 1 · Config

配置有且只有 7 个 top-level block：

```text
data
environment
agents
topology
training
log
evaluation
```

完整模板：

- [configs/_template/main.yml](configs/_template/main.yml)
- [configs/_template/agents.yml](configs/_template/agents.yml)
- [configs/_template/topology.yml](configs/_template/topology.yml)
- [configs/_template/training.yml](configs/_template/training.yml)

配置 loader / compiler：

- [masbs/config.py](../../masbs/config.py)
- `load_config()`：读取 YAML，解析 `!include`
- `compile_topology_config()`：构建 agents、nodes、edges、`Topology`

实验配置按数据集 / 方法 / 模型变体组织：

```text
GSM8K / deepseek-chat   API text
GSM8K / qwen2.5-7b      local Qwen text
MMMU  / qwen3.5-4b      local Qwen VL
```

每个配置文件头部都有 `# Read by:` 注释，写明该文件由哪个模块读取、最终进入
哪个运行时对象。字段级 consumer 注释以模板文件为准：

- [configs/README.md](../../configs/README.md)
- [configs/_template/main.yml](configs/_template/main.yml)

---

## 1.0 两个 config 模块的职责边界

代码里有两个名字相近的模块，但职责不同：

| 模块 | 负责 | 不负责 |
|---|---|---|
| `masbs/config.py` | YAML/env loader；`topology` + `agents` 的 schema、类加载、节点/边编译、Topology 构建 | data/environment/log/evaluation 运行设置；sample loop；模型运行 |
| `masbs/pipeline/run_config.py` | 7-block 顶层校验；data/environment/log/evaluation/training 设置；device map、seed、data store、evaluation protocol | 节点/边类加载；Topology 构建；MAF workflow |

依赖方向：

```text
masbs.pipeline.runner
   ├── pipeline.run_config -> run settings + data_store config
   └── masbs.config        -> compile_topology_config -> Topology
```

`masbs/config.py` 是**静态图编译器**：输入 `{"topology": ..., "agents": ...}`，
输出不可变 `Topology`，不启动 workflow、不读 dataset、不做 I/O。

`pipeline/run_config.py` 是**运行设置解析器**：负责 7 个 block 的运行时字段、
device/seed/data store/evaluation 等，并返回 `base.RunSettings` dataclass
（不返回裸 dict）。

`topology` block 的 stop_mode / round / nodes / edges 结构全部由
`masbs.config.compile_topology_config` 校验；run config 只要求该 block 存在，
不再重复解析拓扑字段。

之所以不合并：topology compiler 不应依赖 dataset、evaluation、log、pipeline；
pipeline 也不应重复实现 node/edge/agent 的类解析。两边共享的只有 YAML
loader 和 `topology`/`agents` 的只读映射。

---

## 1.1 字段所有权

| 字段 | 放在哪里 | 不放在哪里 |
|---|---|---|
| 数据集 | `data` | environment |
| 随机种子 / device / dotenv / data store | `environment` | topology |
| agent client / prompt | `agents` | topology |
| graph / ports / edges | `topology` | agents |
| `stop_mode` | `topology` | environment |
| `round.num_rounds` | `topology` | environment |
| `round.transition_controller` | `topology` | environment |
| 输出路径 / 日志 interval | `log` | topology |
| evaluation | `evaluation` | training |

关键规则：

```text
stop_mode 属于 topology 执行语义
round 属于 topology 执行语义
environment 不再有 stop_mode / round_idx / num_rounds
```

---

## 1.1.1 Node 的完整配置视图

compiler 在构造完每个 Node 后，把所有 block 的归一化配置挂到
`node.masbs_config`：

```text
node.masbs_config["topology"]   topology block（含 agents）
node.masbs_config["agents"]     agent id -> agent 配置
node.masbs_config["data"]       pipeline 传入的完整配置，若有
node.masbs_config["environment"]
...
```

所有 compiler 构造的 topology 类都挂同一个完整视图：Node、input/output
port policy、edge transform、topology controller、round transition
controller、build 出来的 Agent，以及 Agent 持有的 ChatClient。它们通过
`self.masbs_config` 读取自己需要的任意引用，而不是让 compiler 为每个字段注入
专用参数。当前
`MafAgentNode` 用它在 `from_config` 中解析 `sys_message` / `user_message`，
再在 `build_client_messages` 中构造完整 system + user 消息列表。
这是 native MAF Agent 的适配层：prompt 内容属于 agent config，
node 只负责把 `PayloadBatch` 机械转换为 `MafMessage[]`；edge 不承载 prompt。
`compile_topology_config(..., masbs_config=full_raw_config)` 由 pipeline runner
传入完整 7-block 配置。

## 1.2 单实验配置

[configs/GSM8K/single/qwen2.5-7b/main.yml](../../configs/GSM8K/single/qwen2.5-7b/main.yml)：

```yaml
data: ...
environment:
  dotenv_path: ".env"
  seed: 0
  raise_on_error: false
  device_map: ...
  data_store: null
agents: !include "agents.yml"
topology: !include "topology.yml"
training: !include "training.yml"
log:
  save_folder: "EXPERIMENT/gsm8k/single/qwen2.5-7b"
evaluation: ...
```

### 1.2.1 多模态不进入 agent config

多模态不是 agent 配置字段：

```text
Payload.data_refs 非空
  → input port policy.merge_current_round_envelopes /
    merge_cross_round_envelopes 合并 payload/data_refs
  → policy.prepare_node_input 校验 refs、回填 size/time（不读取数据）
  → Node/Client 按需 load DataRef
Payload.data_refs 为空
  → Payload 直接由 content/metadata 构成
```

`agents.yml` 没有 `multimodal` 字段，也不需要 text/VLM 能力开关。
DataRef/kind/media_type 都在 Payload 内部；实际模型是否支持图片由运行时
client 决定。
---

## 1.3 round 配置

```yaml
topology:
  round:
    num_rounds: 3

    transition_controller:
      class: "masbs.topology.controllers:NoRoundEnvelopeFixedRoundsController"

      round_envelope_routes: []
```

字段含义：

| 字段 | 含义 |
|---|---|
| `num_rounds` | 总轮数，runner 自动生成 `round_idx=1..N` |
| `transition_controller.class` | 必须显式给出；没有默认 controller |
| `transition_controller.round_envelope_routes` | 可选的静态 RoundEnvelope 路由模板；只能引用已有 node ports |

### 不允许

```text
environment.round_idx
environment.num_rounds
environment.stop_mode
round.entry_ports
round.ports
round 创建新 port
round 使用不存在的 port
```

---

## 1.4 初始 round envelope 的 from/to

```yaml
transition_controller:
  round_envelope_routes:
    - id: route_previous_answer
      from: solver_node.output_answer_port
      to:
        - solver_node.input_question_port
```

规则：

```text
from 必须是 topology.nodes 中已有 output port
to   必须是 topology.nodes 中已有 input port
方向错误 / 端口不存在 → 编译期报错
envelope id 重复 → 编译期报错
target port 跨 route 重复 → 编译期报错
```

如果 node 还没有目标 input port：

```text
必须先修改 topology.nodes[*].input_ports
不能在 round 中声明
```

---

## 1.5 `!include`

`agents` / `topology` / `training` 通过 `!include` 引入。

loader 在：

- [masbs/config.py](../../masbs/config.py)

include 路径相对当前 YAML 文件解析。

---

## 1.6 编译结果

```text
compile_topology_config()
  → Topology(
      nodes=nodes,
      edges=edges,
      controller=topology_controller,
      id=topology_id,
      name=topology_name,
      output_ports=output_ports,
      stop_mode=stop_mode,
      round=TopologyRoundConfiguration(
        num_rounds=num_rounds,
        transition_controller=controller,
        round_envelope_routes=round_envelope_routes,
      ),
    )
```

详见：

- [2-topology.md](2-topology.md)
- [3-rounds.md](3-rounds.md)

---

## 1.7 配置归属图

```text
main.yml
├── data              dataset only
├── environment       process runtime only
│   ├── dotenv_path
│   ├── seed
│   ├── device_map
│   └── raise_on_error
├── agents           client/prompt
├── topology         graph + execution semantics
│   ├── stop_mode
│   ├── nodes / ports / edges
│   ├── output_ports
│   ├── topology_controller
│   └── round
│       ├── num_rounds
│       └── transition_controller
│           ├── class
│           └── round_envelope_routes
├── training         training only
├── log              output locations
└── evaluation       evaluation only
```

一句话：

```text
environment 回答“这台机器怎么跑”
topology 回答“这个图怎么跑、跑几轮”
```

---

## 1.8 当前 Single 的 round 配置

```yaml
round:
  num_rounds: 3
  transition_controller:
    class: "examples.single.round_transition_controllers:SingleAnswerBindingController"
    round_envelope_routes:
      - id: route_previous_answer
        from: solver_node.output_answer_port
        to:
          - solver_node.input_question_port
```

solver 仍然是 generic MafAgentNode；输入端口使用 examples 的合并 policy：

```text
masbs.topology.port_policies:CrossRoundPayloadNodePortPolicy
```

hint 由 input policy 合并到 `input_question_port` PayloadBatch，不需要新 port：

```text
(hint: 之前计算的结果为 18)
```

Round 1 没有 hint；Round 2/3 有。


---

## round transition controller 配置

```yaml
round:
  transition_controller:
    class: "my.module:MyRoundController"
    controller_config: {}          # 可选，传给 controller 构造函数
    round_envelope_routes: []
```

`controller_config` 是 `RoundTransitionController.__init__` 的 kwargs；
缺省为 `{}`。和 node/policy/transform 一样，配置文件不猜测参数。

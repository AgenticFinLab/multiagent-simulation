# 5 · Analysis & Interface

## 5.1 自动分析

运行入口在 `masbs/pipeline/` 完成后调用：

```python
analyze_run(log_root, config_path, raw_config)
```

代码：

- [masbs/evaluation/run_analysis.py](../../masbs/evaluation/run_analysis.py)

输出：

```text
<log.save_folder>/analysis/
<log.save_folder>/visualization/
<log.save_folder>/samples/<id>/analysis/
<log.save_folder>/samples/<id>/visualization/
```

每个 sample、每个 round 的 topology 导出：

```text
visualization/topology.png
visualization/topology.svg
visualization/topology.html
```

三种格式都使用同一份几何拓扑：相同的节点形状、端口方块、曲线边、
transformer badge 和颜色。节点不打印完整内容；HTML 中 hover 显示 tooltip，
click 打开 node/port/edge/round-link 的完整详情对话框（ports、policies、
transformers、incoming/outgoing、execution、previous-round input data）。HTML 还提供
round tabs、zoom 和 fit-to-view；SVG/PNG 是同一 geometry 的静态导出。

round > 1 时，目标 node 的 top frame 上方出现青色 `R{n-1} · source.port`
label（如 `R1 · Q.o1`）和较长虚线 leader；label 不接触 input port，因此
不会和当前轮 edge/port 文字重叠。页面 “Previous round inputs” panel 逐行
列出 full `source → target`；click label 或 panel 行可查看 envelope id。
该 previous-round input 数据是 RoundEnvelope 跨轮连接，不是当前轮 topology edge。

sample 级 `visualization/topology/index.html` 是 round landing page，包含
round tabs 和每轮 previous-round input 数量；每个 round page 的 tabs 可以
直接跳到其他 round 页面。

round 级：

```text
rounds/<idx>/visualization/topology.{png,svg,html}
```

sample 还有专门的 **多 round topology 文件夹**：

```text
samples/<id>/visualization/topology/
├── index.html
├── round_001.html / .png / .svg
├── round_002.html / .png / .svg
└── ...
```

- 每个 round 独立一张拓扑图。
- 所有 round 使用同一套静态 topology 视觉规则。
- round >= 2 时，目标 node 的 top frame 上方出现青色
  `R<source_round> · <source_node>.<source_port>` label，并用较长虚线
  leader 指向 node top frame；页面顶部的 “Previous round inputs” panel 逐行
  显示 `R<source_round> source → target`，点击 label 或 panel 行可查看 envelope id。
- 没有 previous-round RoundEnvelope 的 round 不显示 label/panel。

---

## 5.2 手动分析

```bash
.venv/bin/python masbs/evaluation/run_analysis.py -c configs/GSM8K/single/qwen2.5-7b/main.yml
```

---

## 5.3 Interface

启动：

```bash
.venv/bin/python -m masbs.interface \
  --root EXPERIMENT \
  --host 127.0.0.1 \
  --port 8765
```

代码：

- [masbs/interface/server.py](../../masbs/interface/server.py)
- [masbs/interface/static/assets/app.js](../../masbs/interface/static/assets/app.js)

页面导航：

```text
#/experiment/<rel>
#/experiment/<rel>/topology
#/experiment/<rel>/sample/<id>
#/experiment/<rel>/sample/<id>/rounds
...
```

左侧只保留实验树；实验/sample 子页面按钮在右侧 overview。

---

### 5.3.1 Execution information organization

sample 的执行信息按 **sample → round → node → model call** 保存：

```text
samples/<id>/run.json
  sample status / started_at / finished_at / duration_seconds

samples/<id>/rounds/<idx>/round.json
  round status / metadata.started_at / metadata.finished_at
  metadata.duration_seconds / node_count / edge_delivery_count

samples/<id>/rounds/<idx>/nodes/<node>.json
  status / inputs / outputs
  timing.started_at / timing.finished_at / timing.duration_seconds
  timing.input_policy_duration_seconds / run_duration_seconds
  timing.output_policy_duration_seconds / edge_delivery_duration_seconds
  model_calls[].usage / model_calls[].started_at / finished_at
  model_calls[].duration_seconds
  outgoing_edges[].envelope.payload

samples/<id>/rounds/<idx>/round_transition.json
  envelopes / stop_after_this_round / reason
```

Interface 的 **Node I/O & Model Calls** 页面不再拆成两个入口，而是：

```text
Sample KPIs
  rounds / node executions / model calls
  input / output / total tokens
  duration

Round N
  status / started_at / finished_at / duration
  input / output / total tokens
  RoundEnvelope table
  Node A
    time accounting
    token accounting
    inputs
    outputs
    model calls
  Edge payloads
```

时间与 token 的对应关系：

```text
sample duration = run.json.duration_seconds
round duration  = round.json.metadata.duration_seconds
node duration   = node.json.timing.duration_seconds
call duration   = model_calls[].duration_seconds
token counts    = model_calls[].usage
```

没有额外的重复汇总文件；Interface 直接读取上述 canonical storage 并做视图聚合。

必需文件 / 必需字段缺失、JSON 损坏、类型错误时，标准 sample 加载直接报错，
不会用 0 / {} / [] 静默补齐。

Sample 页有独立的 **Multimodal data** gallery；sample Overview 主页面只保留
导航和摘要。某些数据集本身没有 CoT（例如 MMMU 的 `explanation` 字段可为空），
Sample 页会明确显示 "No CoT answer provided"，不会伪装成存储/接口错误。

model call 的 `response` 为空时（常见于 `finish_reason=length`，reasoning 用尽
`max_new_tokens`），Model calls 区域会显示空响应原因和增大 token budget 的提示；
execution 层也会对空 response 直接抛出 `MafExecutionError`，不再静默生成空输出。
如果 response 非空但无法提取出答案，sample 同样标记为 `status=failed` 并记录
`error`。`configs/MMMU/single/qwen3.5-4b/main.yml` 使用 `raise_on_error: false`：失败样本会
记录 `status=failed`、`error`，Interface 显示严重 error banner 后继续下一个样本。

Node I/O & Model Calls 页顶部有 **Multimodal inputs** gallery，node 展开后
inputs/outputs、edge payload 也显示缩略图；timing 区域
还会显示 node 的 `data_write_stats` 写盘统计（data_written、bytes_written、耗时）。

多模态字段在 interface 中显示缩略图 + 路径：

```text
node.inputs[*].payloads[*].data_refs[].uri
node.outputs[*].payload.data_refs[].uri
edge payload.data_refs[].uri
round_transition.envelopes[*].payload.data_refs[].uri
```

缩略图通过 `/api/raw` 读取；storage/JSON 仍只保存绝对路径，不展示 base64，
也不把 bytes 写入 JSON。`/api/raw` 只允许读取 interface root 内的文件。

## 5.4 Topology 页面

Topology 页面只展示：

```text
Rounds（按 round 折叠，默认全部收起）
  Round 1  [展开]   ← 即 initial topology
  Round 2  [展开]
  Round 3  [展开]

Topology legend
```

点击某一个 Round 后，展开该 round 的全部内容：

```text
该 round 的交互 HTML iframe
该 round 的 PNG / SVG / HTML 新窗口链接
该 round 的 status / active edges / executed nodes / duration
```

规则：

```text
不单独显示 Initial topology
Round 1 就是 initial topology
每个 round 一个 details 折叠块
默认全部收起，用户点击后加载该 round 的 iframe
不要在顶层同时展开所有 round 的图
```

---

## 5.4.1 Multi-round topology

多轮 topology 不是把 N 张图叠成一张，而是：

```text
每轮一张：samples/<id>/visualization/topology/round_<idx>.html
Round 1 就是 initial topology
```

页面对应：

```text
Rounds
  ├── Round 1 [点击展开]
  │     └── round_001.html / .png / .svg
  ├── Round 2 [点击展开]
  │     └── round_002.html / .png / .svg
  └── Round 3 [点击展开]
        └── round_003.html / .png / .svg
```

允许的输入来源标注：

```text
R2 target node top frame
  └── teal `R1 · Q.o1` label above the node
      dashed vertical leader to node top frame
      Previous-round panel: R1 source_node.source_port → target input port
      hover: full source / envelope id / payload snippet
      click: round link detail
```

不允许：

```text
伪造跨轮 edge
把 round envelope 画成普通 intra-round edge
把未执行的 RoundEnvelope 当成已执行
```

如果 round 没有 previous-round RoundEnvelope：

```text
不画 round label
不显示 Previous round inputs panel
```

---

## 5.5 Topology HTML

生成：

- `topology.html`

包含：

- 标准 SVG
- 自定义 hover tooltip
- 点击打开完整详情对话框（node / port / edge / round-link）
- legend 表

规定：

- 一个自定义浅灰 tooltip
- 不叠加原生 `<title>`
- hover 只显示基本信息和实际内容
- 点击打开完整详情
- sample / round 读取实际 `nodes/*.json`

视觉规范见：

- [docs/a-Skills/topology-present-skill.md](../a-Skills/topology-present-skill.md)
- [docs/a-Skills/interface-skill.md](../a-Skills/interface-skill.md)

### Token entropy 热图

`masbs.visualization.token_entropy` 输出：

```text
visualization/token_entropy.png     # model-call x token-position entropy heatmap
visualization/token_entropy.html    # 每个 token 按 entropy 上色的 HTML chip 视图
```

颜色由 `visualization/base.py` 的 `ENTROPY_COLOR_SCALE` 统一规定：低温/低熵偏蓝，
高温/高熵偏橙红。没有有效 `token_entropies` 的调用不会伪造 0，而是跳过或显示
no-data placeholder。评估/分析层只负责提供 model calls，绘制由 visualization 完成。

---

## 5.6 代码链接

- analysis（only computation）：[run_analysis.py](../../masbs/evaluation/run_analysis.py)
- topology rendering：[visualization/rendering.py](../../masbs/visualization/rendering.py)
- topology/token style contract：[visualization/base.py](../../masbs/visualization/base.py)
- token entropy：[visualization/token_entropy.py](../../masbs/visualization/token_entropy.py)
- analysis charts：[evaluation/present/charts.py](../../masbs/evaluation/present/charts.py)
- report HTML：[evaluation/present/report.py](../../masbs/evaluation/present/report.py)
- interface server：[server.py](../../masbs/interface/server.py)
- interface app：[app.js](../../masbs/interface/static/assets/app.js)
- interface style：[style.css](../../masbs/interface/static/assets/style.css)

---

## 5.7 展示数据流

```mermaid
flowchart LR
    A[samples/ID1/rounds/001/nodes/*.json] --> B[analysis loader]
    B --> C[summary.json / per_sample.csv / per_node.csv]
    B --> D[PNG charts]
    B --> E[topology.html]
    C --> F[interface API]
    D --> F
    E --> F
    F --> G[interface pages]
```

具体：

```text
rounds/<idx>/round.json
rounds/<idx>/nodes/*.json
        │
        ▼
analyze_run
  ├── analysis/
  └── visualization/
        │
        ▼
interface/server.py
  ├── /api/experiment/<rel>          -> run_info / config / results / samples
  ├── /api/sample?experiment=...&sample=...  -> summary / rounds / node records
  └── /api/raw?path=...
        │
        ▼
interface static app
  ├── overview
  ├── topology exports + legend
  ├── rounds
  ├── analysis
  └── files
```

`run_info` 是 interface 对实验运行信息的汇总字段；node 记录中的
`data_write_stats` 是 `DataStore` 写入数量/字节数/耗时统计。

`round_transition.json` / `round_exit_transition.json` /
`round_envelope_delivery.json` 是存储记录，同时会被消费：
run_analysis.py 读取 `round_transition.json` 生成输入来源，
interface 读取三者展示轮次边界与交付信息（缺失时降级展示，不臆造数据）。

多轮时：

```text
sample duration = 各 round workflow duration 之和
elapsed_seconds = 整个 run 的墙钟时间
```

因此 `per_sample.duration_seconds` 不包含 round 间 transition/storage/analysis 开销。

`stopped` 样本如果仍然产生了可解析答案，会进入 `evaluated` / accuracy；
`failed` 样本通常没有可评估答案。`summary.json` 分别记录
`completed / stopped / failed`，三者不混为同一种失败。

---

## 5.8 Interface 展示原则

```text
只读
数据来自磁盘
不跨层混用
缺失明确告警
不补默认值
```

topology 页面：

```text
只显示：Rounds 逐轮折叠 + legend 表
Round 1 即 initial topology
默认全部收起，点击 round 后显示交互 iframe
交互 HTML：hover + click detail modal
```

规范文档：

- [topology-present-skill.md](../a-Skills/topology-present-skill.md)
- [interface-skill.md](../a-Skills/interface-skill.md)

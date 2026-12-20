# Interface Skill — 通用 EXPERIMENT 数据浏览界面规范

> **数据格式说明（current）**：当前 `masbs/topology` 支持显式 round 结构；
> 标准存储以 `rounds/<idx>/round.json`、`round_transition.json`、
> `round_exit_transition.json`、`round_envelope_delivery.json` 和 `nodes/*.json` 为准。
> 当前结构文档见 [docs/structure/README.md](../structure/README.md)。

适用场景：为任意项目的 `EXPERIMENT/` 数据创建只读 Web 界面。

核心目标：

- 数据**只读**，绝不修改、补全、转换或猜测。
- 展示层级与磁盘存储层级一致。
- 缺失数据要明确告警，不能悄悄填默认值。
- 页面按“概览 → 实验 → 样本 → 具体数据”组织。
- 能用图、折叠、来源标注的地方，不要让用户读原始 JSON 堆。

---

## 1. 总原则

### 1.1 只读

Interface 只能：

```text
读取文件
展示文件
提供原始文件查看
```

不能：

```text
写入 EXPERIMENT
修改字段
补默认值
自动迁移
```

### 1.2 数据严格来自文件

每个展示区域都要能追溯到具体文件：

```text
config.json
summary.json
samples_index.jsonl
samples/<id>/topology.json
samples/<id>/run.json
samples/<id>/rounds/<idx>/round.json
samples/<id>/rounds/<idx>/round_transition.json
samples/<id>/rounds/<idx>/round_exit_transition.json
samples/<id>/rounds/<idx>/round_envelope_delivery.json
samples/<id>/rounds/<idx>/nodes/*.json
analysis/
visualization/
```

如果某个字段在文件中不存在，就显示：

```text
⚠️ 缺失
```

而不是显示 `""`、`0`、`unknown` 等默认值。

### 1.3 不跨功能保存/展示

- `round.json` 是单轮执行汇总
- `round_transition.json` 是进入该轮的 transition
- `round_exit_transition.json` 是离开该轮时的 transition（completed 非最终轮）
- `round_envelope_delivery.json` 是下一轮 delivery 证据
- `nodes/*.json` 是 node inputs/outputs/model calls/timing
- `visualization/topology/` 是每轮 topology 导出

展示时不要混淆：

```text
model call 属于 node
round 汇总属于 round.json
跨轮来源属于 round_transition / round_envelope_delivery
topology 图形属于 visualization/topology/
```

---

## 2. 标准数据布局

```text
EXPERIMENT/<project>/<experiment>/
├── config.json
├── summary.json
├── samples_index.jsonl
├── analysis/
├── visualization/
└── samples/
    └── <sample_id>/
        ├── topology.json
        ├── run.json
        ├── rounds/
        │   └── <idx>/
        │       ├── round.json
        │       ├── round_transition.json
        │       ├── round_exit_transition.json
        │       ├── round_envelope_delivery.json
        │       └── nodes/*.json
        ├── visualization/
        │   ├── topology.html / .png / .svg
        │   └── topology/
        │       ├── index.html
        │       └── round_001.html / .png / .svg
        └── analysis/
```

### 发现规则

| 目录特征 | 识别为 |
|---|---|
| `samples_index.jsonl` + `samples/<id>/run.json` + `rounds/` | standard sample run |
| `checks/` + `report.md` | check run |

---

## 3. 后端 API 设计

### 3.1 最小接口集

```text
GET /api/catalog
GET /api/experiment/<rel>
GET /api/sample?experiment=<rel>&sample=<sid>
GET /api/file?path=<rel>
GET /api/raw?path=<rel>
GET /api/search?q=<text>
```

### 3.2 API 返回字段

实验级：

```json
{
  "rel": "tests/chain-pass__deepseek-chat",
  "kind": "sample_run",
  "config": {},
  "results": {},
  "edges": [],
  "report": "",
  "missing": ["report.md"],
  "samples": [],
  "analysis_files": []
}
```

样本级：

```json
{
  "experiment": "tests/chain-pass__deepseek-chat",
  "sample_id": "ID1",
  "missing": [],
  "summary": {},
  "sample": {},
  "rounds": [],
  "round_data": [],
  "visualize": [],
  "topology_rounds": [],
  "analysis": []
}
```

### 3.3 路径安全

所有文件读取必须限制在 root 内：

```python
candidate = (root / rel).resolve()
if root not in candidate.parents:
    return 403
```

禁止直接拼接用户输入路径。

---

## 4. 前端页面组织

### 4.1 多页导航

使用 hash 路由，让浏览器前进/后退可用：

```text
#/                                         首页总览
#/experiment/<rel>                         实验总览
#/experiment/<rel>/samples                 样本列表
#/experiment/<rel>/topology                拓扑可视化
#/experiment/<rel>/execution               round + trace
#/experiment/<rel>/entropy                 response entropy
#/experiment/<rel>/analysis                分析结果
#/experiment/<rel>/files                   文件
```

### 4.2 左侧栏随上下文变化

- 首页：实验树
- 实验页：右侧 overview 提供导航按钮；左侧只保留稳定实验树
- 样本页：右侧 overview 提供导航按钮；左侧只保留稳定实验树

不要把所有子页面入口堆在左侧。当前约定：左侧树只用于切换实验。

### 4.3 Topology 页面

Topology 页面遵守：

```text
#/experiment/<rel>/topology
#/experiment/<rel>/sample/<id>/topology
```

规则：

1. **页面不再显示单独的 Initial topology 卡片**。
2. **Rounds 必须按 round 折叠**：
   - 每个 round 一个 `<details>`
   - 默认全部收起
   - Round 1 就是 initial topology
   - 点击后显示该 round 的交互 iframe、PNG/SVG/HTML 链接和 round 统计
3. Rounds 下方必须有表格说明拓扑每个部分的含义：
   - Node roles：shape / short / node id / name / role / class
   - Ports：short / node / direction / port id / purpose / required / policy
   - Edges：short / edge id / source port / target port / state / transformers
   - Transformers：short / full / shape
4. 表格和图内缩写必须一致。
5. 每个 sample / round 只展示对应导出文件，不混用实验级文件。
6. PNG / SVG / HTML 三种格式必须整套出现，不允许只生成一种。
7. 交互 HTML 的 hover 必须显示具体文本片段；点击 node / port / edge 必须打开完整 execution JSON modal。
8. 完整信息 modal 中必须标明 Interface 位置：
   `Interface → <sample> → Node I/O & Model Calls`。

多 round 数据模型：

```text
Envelope      当前 round 内部 edge
RoundEnvelope 上一 round output port → 下一 round 已有 input port
RoundTransition controller 返回的 RoundEnvelope 集合 + stop/active edges/reason
```

同一个 input port 可以同时收到当前 round Envelope 和上一 round RoundEnvelope；
合并由该 port 的 NodeInputPortPolicy 负责。

```text
不新增 port
不创建 previous-answer port
不把 RoundEnvelope 绕过 input policy
```

多 round topology 规则：

```text
samples/<id>/visualization/topology/index.html
samples/<id>/visualization/topology/round_001.{html,png,svg}
samples/<id>/visualization/topology/round_002.{html,png,svg}
```

1. 每个 round 都有独立 topology 图，不允许只显示第一轮。
2. sample topology 页面必须有：
   - `Rounds` 下的逐轮折叠详情
   - 默认收起每个 round，点击后才显示该 round 全部内容
   - 不单独显示 Initial topology；Round 1 即 initial topology
3. round >= 2 的 input port，如果收到上一轮 round envelope，显示青色 badge：
   `R<source_round>:<source_short>.<port_short>`。
4. badge 放在 input port / edge 下方或侧方空白处，不能覆盖 edge 线、
   edge ID、transformer 或 input port；多个 provenance 向下错开。
5. badge 到 input port 使用青色虚线 + 箭头；箭头指向 input port，
   线长必须足以显示箭头。
6. badge hover 显示完整 source / envelope id / payload 片段。
7. 没有 previous-round RoundEnvelope 时明确显示
   `no previous-round RoundEnvelope`。
8. 不从 transition 证据伪造普通 intra-round edge。

Topology 视觉细则见：

[topology-present-skill.md](topology-present-skill.md)

### 4.4 搜索范围随页面变化

- 首页：搜索实验
- 实验/样本页：搜索样本

---

### 4.4.0 缺失数据必须报错

标准 sample 的必需文件或必需字段缺失时，Interface 必须返回错误：

```text
run.json
topology.json
rounds/<idx>/round.json
rounds/<idx>/nodes/*.json
rounds/<idx>/round_transition.json
rounds/<idx>/nodes/*.json 的 model_calls[].usage
topology.json 的 nodes[].id/input_ports/output_ports
topology.json 的 edges[].id/source/target/transforms
```

不允许用：

```text
duration_seconds = 0
input_tokens = 0
started_at = ""
{}
[]
```

来冒充缺失数据。

model call 必须有：

```text
started_at
finished_at
duration_seconds
usage.input_token_count
usage.output_token_count
usage.total_token_count
```

只有真正的可选语义可以使用空值：

```text
RoundTransition.envelopes = ()
topology_controller = None
```

展示层的 `—` 只表示可选字段缺失，不能覆盖必需执行数据校验。

### 4.4.0.1 多模态引用展示

标准 sample 的多模态信息显示缩略图 + 引用：

```text
thumbnail (through /api/raw)
path
media_type
name
```

来源：

```text
node.inputs / node.outputs 的 multimodal
round_transition.envelopes[].payload_multimodal
```

规则：

```text
不显示 base64
不把 bytes 塞进 HTML/JSON
路径必须是绝对路径
/api/raw 只允许读取 interface root 内的文件
文件缺失由后端 strict loader 报错
```

### 4.4.1 Node I/O 与 Model Calls 合并

sample 子页面不再拆分：

```text
Node I/O
Model Calls
```

而是合并为一个：

```text
Node I/O & Model Calls
```

页面按 round 组织；每个 round 内按 node 组织：

```text
Round N
  ├── node A
  │     ├── inputs
  │     ├── outputs
  │     └── model calls（prompt / response / usage / timing）
  ├── node B
  └── edge payloads
```

规则：

```text
Node 输入输出、edge payload、model call 在同一页
model call 归属于它对应的 round + node
不单独保留 Model Calls 入口
不单独保留 Node I/O 入口
```

必须明确展示：

```text
sample / round / node / model call 的时间
sample / round / node / model call 的 token 消耗
node inputs / outputs
edge payload
round transition envelopes
```

时间字段：

```text
started_at / finished_at / duration_seconds
input_policy_duration_seconds / run_duration_seconds
output_policy_duration_seconds / edge_delivery_duration_seconds
```

token 字段：

```text
input_tokens / output_tokens / total_tokens
model call usage 中的 cache / reasoning 字段
```

### 4.5 Topology 展示与 Hover 完整要求

#### A. 页面结构

Topology 页面：

```text
#/experiment/<rel>/topology
#/experiment/<rel>/sample/<id>/topology
```

页面按以下结构展示：

```text
Rounds
  Round 1 [折叠，点击展开；即 initial topology]
  Round 2 [折叠，点击展开]
  Round 3 [折叠，点击展开]

Topology legend
  Node roles
  Ports
  Edges
  Transformers
```

#### B. 表格说明

Rounds 下方必须有四组表格：

```text
Node roles
  Shape / Short / Node ID / Name / Role / Class

Ports
  Short / Node / Direction / Port ID / Purpose / Required / Policy

Edges
  Short / Edge ID / Source port / Target port / State / Transformers

Transformers
  Short / Full transformer / Shape
```

表格缩写必须和图内、HTML legend 一致。

#### C. 拓扑视觉

```text
输入 node      → 圆形，约 48px
推理 node      → 112×38px 淡蓝色圆角矩形
输出 node      → 橘色正六边形，边长约 30px
控制 node      → 灰色虚线圆角矩形
edge           → 灰色；active 实线、inactive 虚线
port           → 18×14px 灰色正方形，短 ID 写在内部
transformer    → 与 port 同尺寸正方形，背景更深，紧邻 source port
```

规则：

1. 拓扑图不要 title / H1。
2. edge 短 ID 写在线上；transformer 与 edge ID 之间至少 8px 可见线段。
3. 多条同 source/target 边使用不同曲率。
4. 长链蛇形折行；DAG 过宽改纵向；node 不允许被裁切。
5. 图中只显示缩写，完整名称放 legend。

#### D. Hover

只使用一个自定义 tooltip：

```text
浅灰背景 #F8FAFC
最大宽度 460px
最大高度 70vh
一个文本框，不叠加原生 <title>
```

hover 内容只允许：

```text
node
  短 ID / 全名 / id / role / class
  实际 input / output 文本

port
  短 ID / 完整 port id / direction
  实际 value 文本

edge
  短 ID / 完整 edge id
  source port → target port
  实际 payload 文本

transformer
  短 ID / 完整 transform
  所属 edge
```

hover **不显示**：

```text
model
tokens
duration
required / policy
active / transforms
prompt / response 全量
```

实际文本每个字段最多约 420 字符，超出 `…`。

#### E. 点击详情

点击 node / port / edge / transformer 打开完整详情 modal：

```text
标题：node · solver / edge · e1 / port · solver.input_question
位置：Interface → <sample> → Node I/O & Model Calls
正文：完整 execution JSON
```

- sample / round 级必须读取对应 `nodes/*.json`。
- 实验级静态图没有执行数据时，明确显示“该层没有执行数据”。
- modal 可滚动，不撑破页面。

#### F. sample / round

```text
每个 sample：samples/<id>/visualization/topology.{png,svg,html}
每个 round：samples/<id>/rounds/<idx>/visualization/topology.{png,svg,html}
```

每个页面只使用对应层级的导出，不混用实验级文件。

---

## 5. 展示规则

### 5.1 折叠优先

先展示摘要，细节用 `<details>` 折叠。

```text
round → agent → call → response/prompt/usage
```

### 5.2 来源标注

每个数据页顶部显示：

```text
来源: samples/<id>/rounds/<idx>/round.json
```

### 5.3 缺失告警

文件不存在时：

```text
⚠️ 缺失文件或目录：report.md / report.json
```

### 5.4 不修改原始 token

token 展示不得替换 `\n`、`\t` 等字符。若必须转义，只在可见层做，且 title 保留原始内容。

### 5.5 图片/HTML 展示

- PNG/JPG/SVG：页面内预览，点击打开原图
- Topology HTML：在对应 round 的折叠区域内使用 iframe 预览，并提供新窗口打开
- 其他 HTML：新窗口打开

### 5.6 拓扑展示

优先使用已生成的图：

```text
samples/<id>/visualization/topology/round_XXX.html
samples/<id>/visualization/topology/round_XXX.png
samples/<id>/visualization/topology/round_XXX.svg
rounds/<idx>/visualization/topology.{html,png,svg}
```

不要自己画一套 SVG 拓扑覆盖原始可视化；fallback 也必须遵守
[topology-present-skill.md](topology-present-skill.md)。

---

## 6. 命名规则

### 6.1 配置驱动

实验的关键区别必须来自配置文件名：

```text
chain-pass.yml
chain-distill.yml
chain-compress.yml
chain-conclusion.yml
```

结果目录：

```text
chain-pass__deepseek-chat/
chain-distill__deepseek-chat/
```

### 6.2 禁止命令行设置实验配置

命令行只允许：

```text
-c / --config
--limit
```

不允许：

```text
--edge-kind
--multiplicity
```

所有实验参数放进配置文件。

---

## 7. 数据字段职能

| 字段 | 职能 | 不做什么 |
|---|---|---|
| `agent.id` | 唯一识别 | 不承载语义 |
| `agent.name` | 语义名 | 不负责唯一性 |
| `agent.abbrev` | 显示缩写 | 不参与路由 |
| `edge.id` | 唯一边编号 | 不拼接 source/target |
| `edge.source` / `edge.target` | 边两端 | 不混入 id |
| `message.edge_in` | 进入 edge 前的原文 | 不等于 response |
| `message.edge_out` | 经过 edge role 后的内容 | 不等于 entropy 的原始 response |
| `entropy.token_entropies` | response token 熵 | 不表示 prompt 熵 |

---

## 8. 测试检查清单

发布 interface 前至少检查：

```text
- 所有 Python 文件语法正确
- 所有相关单元测试通过
- 全部 hash 路由可渲染
- 缺失文件会显示 ⚠️
- 文件路径不可穿越 root
- 不修改原始 token
- 不显示默认值
- 图片直接展示
- HTML 独立打开
- 拓扑与可视化不重复
- trace/rounds/entropy 分类清楚
- 实验参数全部来自配置
```

---

## 9. 最小实现骨架

### 后端

```python
class Handler(BaseHTTPRequestHandler):
    root = Path("EXPERIMENT")

    def _catalog(self):
        # 自动发现 standard sample run / check run

    def _experiment(self, rel):
        # config / results / edges / report / samples / missing

    def _sample(self, exp_rel, sid):
        # summary / trace / rounds / entropy / missing
```

### 前端

```js
const state = { catalog: null, exp: null, sample: null };

function parseRoute() { ... }
function handleRoute() { ... }
function renderDashboard() { ... }
function renderExperimentPage() { ... }
function renderSamplePage() { ... }
function warningBanner(missing) { ... }
function sourceLine(path) { ... }
```

---

## 10. 记住三句话

```text
数据来自文件，文件缺失就告警。
字段各有职能，不跨功能展示。
配置来自文件，命令行只选择配置文件。
```


---

## 11. 实战经验与易错点（来自真实交互复盘）

### 11.1 拓扑图不要自己重画

优先展示已有的 PNG/HTML：

```text
samples/<id>/visualization/topology/round_XXX.html
samples/<id>/visualization/topology/round_XXX.png
```

不要用前端 SVG 重新画拓扑，否则容易出现：

- 边方向错误
- 图例和真实图不一致
- 与保存的 `edges.jsonl` 不同步

### 11.2 HTML 交互图要独立打开

- Round 折叠区域内允许 iframe 预览
- 同时提供新窗口打开
- 每轮图必须有 round 标识
- 本地 Plotly 资源要提前提供，避免 CDN 加载失败导致 hover 失效

### 11.3 节点标签规则

```text
第一行：abbrev
第二行：agent id（小字）
```

不要只显示全名，也不要把全名和 id 混在一行。

Legend：

```text
SOL: solver
ANA: analyst
```

### 11.4 Q / A 节点 hover

Q 和 A 不要显示泛化说明，应显示真实数据：

```text
Q → question
A → final result
```

### 11.5 Edge hover

Edge hover 要显示完整识别信息：

```text
edge_id
source
target
kind
```

`edge_in / edge_out` 属于 Envelopes，不属于拓扑。

### 11.6 Gantt 不属于 Topology

Gantt 是执行时间线，单独放：

```text
Execution timeline / Gantt
```

不要混入拓扑页面。

### 11.7 页面不要重复

Topology 和 Visualizations 会重复，应合并为：

```text
Topology Visualizations
```

### 11.8 Trace 和 Rounds 的区别

```text
trace   = 每次模型调用
rounds  = 每轮整体快照
```

展示时应合并为：

```text
Execution
```

并按照：

```text
round → active agents/edges/outputs → trace calls → agent → call
```

### 11.9 Envelopes 按 round 组织

```text
Envelopes
└── Round 0
    ├── e0 · input → solver
    └── ...
```

如果 `edge_in == edge_out`，只显示：

```text
out = in
```

### 11.10 Entropy 是 response entropy

必须明确标注，避免误以为是 prompt entropy。

组织：

```text
round → 整体统计 → line chart → heatmap → per-agent token heatmap
```

per-agent 用“token + 背景色”展示熵。

### 11.11 Token 展示

- 不修改原始 token
- 若控制字符会导致布局错乱，只在可见层转义
- `title` 中保留原始 token

### 11.12 Output 标签

不要显示 `Output 1 / Output 2`。

应显示：

```text
solver (a0) output
analyst (a1) output
```

因为 output 可能是 agent 处理后的结果，不一定是原始 response。

### 11.13 命名与配置

- 去掉 `concrete_chain`、`m1` 等冗余
- 实验关键区别由配置文件名体现
- 参数全部进配置文件
- 命令行只允许 `-c/--config` 和 `--limit`
- `num_instances` 属于每个 agent 配置，不是全局参数

### 11.14 文件页要分组说明

不要只列文件名。

按用途分组：

```text
Run definition & config
Results & metrics
Report
Analysis files
```

每个文件给说明、路径、大小、查看按钮。

### 11.15 缺失文件必须告警

```text
⚠️ 缺失文件或目录：report.md
```

### 11.16 避免 `.get(key, default)`

不要用默认值掩盖缺失字段。

### 11.17 本地 Plotly 资源

HTML 若引用 CDN，要替换为本地资源，并移除 CDN 的 SRI 属性。

### 11.18 搜索框随页面切换

- 首页搜实验
- 实验/样本页搜样本

### 11.19 左侧栏随上下文切换

- 首页：实验树
- 实验页：实验导航 + 样本列表
- 样本页：样本导航 + 样本列表

### 11.20 数据字段不能跨职能

```text
response     → trace
output       → round
edge_in/out  → message
entropy      → response token
```

---

## 12. 最终交付前检查

```text
- 所有实验参数来自配置文件
- 配置文件名能看出关键区别
- 没有 concrete/m1 等冗余命名
- 没有全局 multiplicity
- edge kind 在配置中
- topology 使用已有图
- HTML 独立打开
- Q/A/edge hover 信息完整
- Gantt 不在 topology 中
- Execution 按 round 组织
- Envelopes 按 round 组织
- Entropy 标注 response entropy
- output 标注来源 agent
- 缺失文件有 ⚠️
- 文件页有分组说明
- 不修改原始 token
- 不使用 `.get(key, default)`
```

---

## 13. 统一视觉风格规范

### 13.1 颜色变量

建议所有 interface 使用同一套 CSS 变量：

```css
:root {
  --bg: #f5f7fb;
  --panel: #ffffff;
  --panel-2: #f8fafc;
  --line: #e2e8f0;
  --line-strong: #cbd5e1;
  --text: #0f172a;
  --muted: #64748b;
  --muted-2: #94a3b8;
  --accent: #2563eb;
  --accent-soft: #dbeafe;
  --accent-ink: #1d4ed8;
  --ok: #16a34a;
  --ok-soft: #dcfce7;
  --bad: #dc2626;
  --bad-soft: #fee2e2;
  --warn: #d97706;
  --warn-soft: #fef3c7;
  --info: #0891b2;
  --info-soft: #cffafe;
  --shadow: 0 1px 2px rgba(15, 23, 42, 0.06),
            0 1px 3px rgba(15, 23, 42, 0.08);
  --radius: 12px;
  --radius-sm: 8px;
}
```

### 13.2 布局

```css
.app {
  display: grid;
  grid-template-columns: 340px 1fr;
  grid-template-rows: 56px 1fr;
  height: 100vh;
}
```

- 顶部：brand + root path + 刷新
- 左侧：搜索框 + 上下文导航 + 样本列表
- 右侧：页面内容

### 13.3 组件

```text
KPI 卡片
Badge
Card
Details / Summary
Nav Card
Data Table
File Source Label
Warning Banner
Token Chip
Modal
```

### 13.4 字号

```text
页面标题：18px
卡片标题：14px
正文：14px
辅助文本：12px
badge / label：11-12px
```

### 13.5 折叠规则

```text
顶层概览简洁
细节用 <details> 折叠
默认只展开第一层
响应式保持详情可点击
```

### 13.6 文件来源标注

每个数据页必须显示：

```html
<div class="file-src">来源: <span class="mono">samples/ID1/rounds/001/round.json</span></div>
```

### 13.7 缺失警告

```html
<div class="warn-banner">⚠️ 缺失文件或目录：report.md</div>
```

### 13.8 Plotly Hover 统一样式

```python
hoverlabel=dict(
    bgcolor="#f8fafc",
    bordercolor="#cbd5e1",
    font=dict(size=12, color="#0f172a"),
    align="left",
    namelength=-1,
)
```

### 13.9 预览规则

```text
prompt 预览上限：4000
response 预览上限：6000
edge_in / edge_out 预览上限：3000
每行宽度：170 字符
只有真正超出上限时才显示 ...
```

### 13.10 Token 背景色

```text
低熵：蓝色
高熵：红色
悬停显示 token 与 entropy
```

---

## 14. 交付前视觉检查

```text
- 页面主色一致
- 卡片圆角一致
- 阴影一致
- 左侧栏宽度一致
- KPI 卡片数量合理
- 表格表头统一
- 文件路径使用 mono
- 缺失警告使用 warn-banner
- 来源标注使用 file-src
- 折叠使用 details
- 图片卡片统一
- HTML 独立打开
- hover 样式统一
- token chip 高度统一
```


---

## 15. 数据分析可视化规范

> 独立的分析与绘图 skill 已拆分到：`docs/analysis-skill.md`。
> 本文件只保留 interface 展示侧的分类规则；分析、绘图、跨方法对比的完整规范请以 `analysis-skill.md` 为准。

### 15.1 分类组织

分析页必须按指标分类：

```text
Accuracy
Efficiency
Cost
Communication
Summary
Aggregate tables
Other
```

每个类别独立折叠，不把所有图混在一起。

### 15.2 每个指标单独成图

不允许把多个指标画在同一张图里混在一起。

```text
accuracy.png           → 只画准确率
efficiency_tokens.png  → 只画 token 效率
efficiency_latency.png → 只画 latency 效率
cost.png              → 只画成本
communication.png     → 只画通信开销
```

### 15.3 图样式统一

```python
dpi = 140
背景 = 白色
隐藏 top / right spines
y 轴网格线 = #e2e8f0
数值标签 = bar_label
标题 = 清晰说明指标
x 轴标签 = 适当旋转
```

### 15.4 图命名

```text
accuracy.png
efficiency_tokens.png
efficiency_latency.png
cost.png
communication.png
```

### 15.5 文件分类规则

```text
accuracy*   → Accuracy
efficiency* → Efficiency
cost*       → Cost
communication* → Communication
summary.*   → Summary
per_sample.* / per_agent.* → Aggregate tables
```

### 15.6 分析页面结构

```text
Analysis
├── Accuracy
│   └── accuracy.png
├── Efficiency
│   ├── efficiency_tokens.png
│   └── efficiency_latency.png
├── Cost
│   ├── cost.png
│   ├── cost_summary.csv
│   ├── cost_per_agent.csv
│   └── cost_per_round.csv
├── Communication
│   └── communication.png
├── Summary
│   ├── summary.csv
│   └── summary.json
└── Aggregate tables
    ├── per_sample.csv
    └── per_agent.csv
```

---

## 16. 绘图检查清单

```text
- 每个指标单独一张图
- 图标题清楚
- x/y 轴有标签
- 数值有 bar_label
- 网格线浅灰
- top/right spines 隐藏
- dpi >= 140
- 背景白色
- 保存路径在对应 analysis/ 下
- interface 按类别折叠展示
```

---

## 17. 跨方法对比可视化规范

当同一任务有多个方法/实验需要对比时，用 `masbs.evaluation.method_analysis` 生成
单独的 `comparison/` 目录，不要把对比图塞进单个实验的 `analysis/`。

### 17.1 目录与命名

```text
<experiments_parent>/comparison/
├── comparison_summary.csv
├── comparison_per_level.csv
├── accuracy_by_method.png
├── mean_tokens_by_method.png
├── tokens_by_method.png
├── latency_by_method.png
├── cost_by_method.png
├── communication_ratio_by_method.png
├── accuracy_by_level.png
├── pareto_accuracy_tokens.png
├── pareto_accuracy_cost.png
└── pareto_accuracy_latency.png
```

### 17.2 绘图模式选择

| 问题 | 首选图 | 理由 |
|---|---|---|
| 方法间单个指标排序 | horizontal bar | 方法名长，水平条更清楚 |
| 准确率按难度 | grouped bar | 同一 difficulty 下并列比较方法 |
| 质量 vs 成本/延迟/tokens | scatter + Pareto frontier | 直接呈现 trade-off 与非支配解 |
| 单实验 token/latency 分解 | stacked / bar | 看 agent 内部构成 |
| 通信开销 | horizontal sorted bar | 看哪个 agent/round 最重 |

### 17.3 Pareto 图规则

- x 轴为 cost-like 指标（tokens / cost / latency），用 **log scale**。
- y 轴为 quality（accuracy，higher is better）。
- 轴标签明确写 “lower is better / higher is better”。
- 所有点都画出来；非支配点用实心，支配点用 `x` 且淡化，传播 spread 本身是结果。
- 非支配点连线只是 guide，不代表可插值；图标题或注释说明。
- 每个方法使用 shape + hue 双通道编码，保持灰度/色盲可读。

### 17.4 生成命令

自动模式（推荐）：正常对每个实验分别做单实验分析即可，分析完成后会
自动发现同级、已有 `analysis/` 的 sample-run 实验，并更新
`<parent>/comparison/`。

```bash
.venv/bin/python -m masbs.evaluation.method_analysis EXPERIMENT/<project>/<method-a>
.venv/bin/python -m masbs.evaluation.method_analysis EXPERIMENT/<project>/<method-b>
```

手动模式（可选，用于自定义 names/title）：

```bash
.venv/bin/python -m masbs.evaluation.method_analysis compare \
  EXPERIMENT/<project>/<method-a> \
  EXPERIMENT/<project>/<method-b> \
  --out EXPERIMENT/<project>/comparison \
  --names A B \
  --title "method comparison"
```

### 17.5 检查清单补充

```text
- 每个指标单独一张图
- 对比图写入 comparison/，不混入单个实验 analysis/
- cost-like 轴使用 log scale
- 轴标签注明 better 方向
- 非支配/支配点分别编码
- 样本量过小时在标题或注释中说明
```

---

## 18. Cross-comparison 工作台与结果页设计规范

### 18.1 入口位置

- `Cross-comparison` 是一个**独立按钮**，放在左侧栏顶部、搜索框下方。
- 不要放在首页大卡片里，不要混在实验树里。
- 点击后进入独立工作台：

```text
#/comparison
```

### 18.2 工作台布局

```text
左侧栏：
  - 返回全部实验
  - Cross-comparison 标题
  - 搜索实验
  - 按父目录分组的可勾选实验列表

右侧主区域：
  - Candidate / Ready / Selected / Comparison files 统计
  - Selected Overview：当前勾选实验的 accuracy/tokens/latency/cost
  - 右上角动作按钮
```

规则：

- 所有实验放在左侧栏，右侧只放 overview 与统计。
- 勾选变化时右侧 overview **动态更新**。
- 不把实验列表和结果图同时堆在右侧。

### 18.3 动作按钮

只保留右上角按钮，不在页面多处重复。

按钮命名必须区分：

```text
[运行 / 更新对比分析]     → 计算 + 写入 + 跳转
[查看已有对比结果]       → 只读打开结果页
```

运行按钮点击后要有明确状态：

```text
正在汇总所选实验的 analysis / results ...
完成，正在打开结果页...
```

成功后自动跳转：

```text
#/comparison/result/<comparison_dir>
```

### 18.4 结果页层级

结果页不能把所有图堆在一页。

```text
#/comparison/result/<dir>
   → 结果总览
       ├── Summary
       ├── Accuracy
       ├── Efficiency
       ├── Cost
       ├── Communication
       ├── Trade-off
       └── Aggregate tables

#/comparison/result/<dir>/<category>
   → 分类详情页，只展示该分类的图/文件
```

左侧栏只保留：

```text
← Comparison Workspace
Result Overview
```

分类按钮放在右侧主区域，点击进入新页面。

### 18.5 结果目录固定位置

```text
工作台任意实验组合：
  <root>/comparison/

同级自动对比：
  <root>/<parent>/comparison/
```

### 18.6 后端接口

```text
GET  /api/comparison/candidates
GET  /api/comparison/files?dir=<rel>
GET  /api/comparison/dirs
POST /api/comparison/generate   # 仅在 --enable-write 启动时可用
```

只读是默认行为：不传 `--enable-write` 时 POST 返回 `403`。启用后写入仍要求
`Content-Type: application/json` 且拒绝跨站 `Origin`（简单 CSRF 防护）。

`POST` 返回必须包含：

```json
{
  "ok": true,
  "dir": "<relative comparison dir>",
  "files": ["<relative file path>", "..."]
}
```

前端跳转必须携带 `dir`，不能只跳到空结果页。工作台必须明确显示保存位置
`<root>/comparison`；结果页必须明确显示读取位置 `dir`。

---

## 19. 界面文案与本地化

- 用户可见按钮、标题、提示、分类名优先使用中文。
- 技术名词/文件名/路径/API 路由保留英文。
- 常用映射：

```text
Cross-comparison        → 交叉实验对比
Comparison Workspace    → 对比工作台
Comparison Result       → 对比分析结果
Result Overview         → 结果总览
Experiment Tree         → 实验目录
Summary                 → 摘要
Accuracy                → 效果
Efficiency              → 效率
Cost                    → 成本
Communication           → 效率（通信效率并入效率）
Trade-off               → 权衡
By Level                → 按难度
Aggregate tables        → 明细表
Other                   → 其他
```

- 内部逻辑 key / route token / 文件前缀仍使用英文，避免破坏解析。

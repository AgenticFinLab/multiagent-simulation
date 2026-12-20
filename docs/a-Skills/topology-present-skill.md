# Topology Present Skill — 拓扑展示与交互规范

适用场景：任何需要把 `topology.json` / 已编译 topology 渲染成 SVG、PNG 或 HTML 的页面、报告和分析产物。

目标：

- 拓扑图一眼能看懂：输入、推理、输出角色不同。
- node、port、edge、transformer 使用统一视觉语言。
- 长拓扑、分叉、多条平行边不会互相遮挡。
- node / edge / port / transformer 图中只显示缩写，完整名称放在 legend。
- HTML 的 hover 内容简洁、完整、位置稳定，不展示大段原始 JSON。
- SVG / PNG / HTML 三种输出遵循同一套规则，不各自发明风格。

---

## 1. 数据来源

只能从已保存的拓扑结构渲染：

```text
samples/<sample_id>/topology.json
samples/<sample_id>/rounds/<idx>/round.json
samples/<sample_id>/rounds/<idx>/round_transition.json
samples/<sample_id>/rounds/<idx>/nodes/*.json
```

或实验级等价 topology 文档。

多轮图从 `round_transition.json` 读取 previous-round `envelopes`，
只用于画 input provenance badge，不改变静态 topology。

必需字段：

```text
nodes[].id
nodes[].name
nodes[].class
nodes[].input_ports[]
nodes[].output_ports[]
edges[].id
edges[].source.node_id
edges[].source.port_id
edges[].target.node_id
edges[].target.port_id
edges[].transforms[]
```

缺失字段时明确报错，不补默认 node、不猜 edge。

---

## 1.1 Multi-round topology

多轮时，每个 round 都必须有自己的一张 topology 图。不能只画一张图然后口头说明有几轮。

输出目录：

```text
samples/<sample_id>/visualization/topology/
├── index.html
├── round_001.html
├── round_001.png
├── round_001.svg
├── round_002.html
├── round_002.png
├── round_002.svg
└── ...
```

同时保留：

```text
rounds/<idx>/visualization/topology.{html,png,svg}
```

规则：

1. 每个 round 使用同一套静态 topology、同一套 node / port / edge / transformer
   视觉语法。
2. 每张图必须有明确 round 标识：
   ```text
   sample ID1 · round 2
   ```
3. round 1 不显示 previous-round provenance。
4. round >= 2 时，只有真实收到 `round envelope` 的 input port 才显示来源。
5. 来源标注使用青色 badge：
   ```text
   R1:S.o1
   ```
   完整含义：
   ```text
   R1:source_node.source_port
   ```
6. badge 通过短虚线连接到目标 input port；不能伪装成普通 intra-round edge。
7. badge 必须放在 input port / edge 的**下方或侧方空白处**，不能覆盖
   edge 线、edge 短 ID、transformer 或 input port；多个 provenance 时
   向下错开排列。
8. badge 到 input port 的连接线使用青色虚线 + 明确箭头；箭头指向
   input port，连接线必须足够长以看清箭头。
7. badge hover 必须显示：
   ```text
   目标 input
   完整 source
   envelope id
   payload 片段
   ```
8. 没有 previous-round RoundEnvelope 的 round 不画 badge，并明确显示：
   ```text
   no previous-round RoundEnvelope
   ```
9. 不伪造跨轮 edge，不把 planned / inactive RoundEnvelope 画成已执行。
10. 多轮页面先显示 round folder / round 列表，再显示每轮图；不把 N 张图
    默认叠成一张大图。
11. 跨轮数据是 RoundEnvelope；target 是已有 input port，不创建新 port。
12. 同一 input port 的当前 Envelope + RoundEnvelope 由该 port 的 input policy
    合并；图只展示合并后的来源 badge，不展示伪造的跨轮 edge。

---

## 2. Node 视觉语法

必须区分三类 node。

| 角色 | 判定规则 | 形状 | Fill | Stroke | 说明 |
|---|---|---|---|---|---|
| Input / Source | class 含 `Source` / `Input`，或没有 input port 且有 output port | **圆形** | `#ECFDF5` | `#0F766E` | 展示题目、原始数据等 Q |
| Reasoning | 其余中间 node | **圆角矩形** | `#E0F2FE` | `#0284C7` | agent、推理、聚合 |
| Output / Sink | class 含 `Sink` / `Output`，或没有 output port 且有 input port | **正六边形** | `#FFEDD5` | `#EA580C` | 展示最终答案、结果 |
| Control / fallback | class 含 `Controller` / `Router` 等且无法归入上面 | 圆角矩形虚线边 | `#F1F5F9` | `#475569` | 控制节点 |

规则：

1. 形状和颜色同时编码，不能只靠颜色。
2. 一个图中同类 node 使用相同尺寸。
3. 默认尺寸：
   - circle：直径 60px
   - rectangle：132 × 44px
   - hexagon：132 × 44px
4. node 内只显示**短 ID**，不显示长名称、不显示标题。
5. 尺寸必须紧凑，不能过大或变形：
   - 圆形输入 node：直径 **48px**
   - 推理 node：**112 × 38px** 圆角矩形
   - 输出 node：**正六边形**，边长 **30px**，宽约 60px、高约 52px；
     六个顶点等角分布，不允许拉伸成扁六边形
   - 所有 node 的短 ID 字号 **10-11px**
6. 拓扑图本身**不需要 title / H1 标题**。页面、弹窗、iframe 中只展示图、legend 和必要说明。

---

## 3. Port 视觉语法

port 是小正方形，不能画成大圆点。

| 属性 | 值 |
|---|---|
| 尺寸 | 18 × 14px（不能小于 16 × 13） |
| fill | `#E2E8F0` |
| stroke | `#94A3B8` |
| 位置 | input port 在 node 的左边；output port 在 node 的右边 |
| 标签 | `i1`, `i2`, ... / `o1`, `o2`，**写在正方形内部**，字号 7-8px |
| 数量 | 每个 node 展示它实际拥有的全部 port；通常是一个 input + 一个 output，存在几个就画几个，不凭空补 |
| 连线 | edge 必须连到 port 边缘/中心；箭头不能被 port 方块完全遮住 |

图中只显示缩写，legend 中显示：

```text
i1 = solver.input_question
o1 = solver.output_answer
```

---

## 4. Edge 视觉语法

edge 统一使用灰色系：

| 状态 | Stroke | 线型 | 箭头 |
|---|---|---|---|
| active | `#64748B` | solid 2.2px | 实心三角 |
| inactive | `#CBD5E1` | dashed 1.6px | 浅灰三角 |
| hover | `#2563EB` | solid 3px | 蓝色三角 |

规则：

1. 箭头必须完整显示，不能被 label、node 或 port 遮挡；target 端箭头应停在 port 方块外侧。
2. edge 短 ID：`e1`, `e2`, ...，**直接写在 edge 线上**：
   - 白色 / 半透明白底
   - 文字在线的中间，不放到线外
   - 背景不能盖住箭头
   - transformer 和 edge 短 ID 之间保留 **>= 8px 的可见 short line 段**，不能黏连
3. 多条边连接同一对 node 时，必须使用不同曲率：
   - 第 i 条边 offset = `(i - (n-1)/2) * 18`
   - 使用二次贝塞尔曲线，避免重叠
4. 双向边使用相反符号的 offset。
5. edge 不显示完整 ID、完整 payload 或完整 source/target。

---

## 5. Transformer 视觉语法

edge 上的 transformer 使用**和 port 相同尺寸的正方形**，但背景颜色更深，以便区分：

| 属性 | 值 |
|---|---|
| 形状 | 正方形，和 port 相同 |
| 尺寸 | 18 × 14px |
| fill | `#CBD5E1`（比 port 的 `#E2E8F0` 深） |
| stroke | `#94A3B8` |
| 标签 | `T1`, `T2`, ...，字号 7px，写在正方形内部 |
| 位置 | 从 source port 出发，紧邻 source port；先 port 方块，后 transformer 方块 |
| 与 edge ID 间距 | transformer 右边到 edge ID 白底之间至少 **8px** 的可见线段 |
| 多 transformer | 从 source port 开始沿 edge 方向依次排列 |
| direct edge | 没有显式 transforms 时也显示 `T1 = direct`，保证 edge 装饰完整 |
| 遮挡 | 不能遮住箭头；edge 短 ID 继续写在线中间 |

legend 中展示完整名称：

```text
T1 = direct
T2 = payload_transform
```

没有显式 transforms 的 edge 仍显示 `T1 = direct`，保证 edge 装饰完整。

---

## 6. 缩写规则

图中只显示缩写，legend 中提供完整映射。

### Node

```text
question          -> Q
solver            -> S
answer            -> A
agent_1           -> A1
retrieval_agent   -> RA
```

规则：

1. 按 `_`、`-`、`.` 分词，取每段首字母大写。
2. 单词 ID 取首字母。
3. 冲突时追加数字：`Q`, `Q2`, `Q3`。
4. 短 ID 保持稳定：同一 topology、同一顺序生成结果一致。

### Edge

```text
e_question_solver -> e1
e_solver_answer   -> e2
```

按 edge id 字典序稳定编号。

### Port

```text
input_question    -> i1
output_answer     -> o1
```

每个 node 内分别编号。

### Transformer

```text
direct            -> T1
```

按 edge 顺序和 transform 顺序稳定编号。

---

## 7. Legend

图旁边或下方必须有 legend，至少包含：

```text
Node
  Q = question (RuntimeSampleSourceNode, input)
  S = solver (MafAgentNode, reasoning)
  A = answer (PayloadSinkNode, output)

Edge
  e1 = e_question_solver, active
  e2 = e_solver_answer, active

Port
  i1 = solver.input_question
  o1 = solver.output_answer

Transformer
  T1 = direct
```

要求：

1. legend 可折叠，但默认展开。
2. 节点角色（input / reasoning / output）用形状缩略图 + 文字同时说明。
3. 不放完整 payload；payload 在 node / edge 详情或 tooltip 中查看。

---

## 8. 自适应布局

不能永远横向铺一条线。

### 8.1 选择模式

```text
single node                  -> centered single node
short chain (<= 6 nodes)     -> horizontal chain
medium chain (7-12)          -> 2-row snake
long chain (> 12)            -> multi-row snake, rows adapt to aspect ratio
small DAG (layers <= 5)      -> layered left-to-right
wide DAG (layers > 5)        -> layered top-to-bottom
cycle / unresolved           -> grid fallback
```

### 8.2 Chain 蛇形规则

长链：

```text
Q -> S1 -> S2 -> S3
                 |
Q <- S1 <- S2 <- S3   (下一行反向)
```

规则：

1. 每行最多容纳约 `floor(maxWidth / (nodeWidth + gap))` 个 node。
2. 默认目标宽高比 `2.0 - 2.6`，优先横排。
3. 行间连接使用平滑曲线，不能穿过 node。
4. 行内箭头方向随蛇形方向交替。
5. 所有 node 完整落在 viewBox 内，必须保留 36px padding。

### 8.3 DAG 布局

```text
layer = longest-path layer
x = layer * columnWidth
y = 按层内顺序排列
```

如果横向总宽超过 1000px：

1. 优先改垂直布局（layers 从上到下）。
2. 仍然过高时，按行包裹 layer，保持 edge 连接可追踪。
3. 允许边交叉，但必须使用曲线，不能穿过 node。

### 8.4 视口

页面内预览：

```text
最大宽 960px
固定预览画布 320px 高
SVG preserveAspectRatio="xMidYMid meet"
```

完整图通过点击 / 新窗口 / modal 查看。

PNG：

```text
140 dpi
白色背景
至少 1200px 宽（按图规模）
```

HTML：

```text
响应式宽度
最小 720px
最大 1200px
```

---

## 9. HTML Hover 规范

不要直接显示原始 JSON；悬停信息要完整覆盖 node / port / edge 的关键字段。

## 9.0 鼠标悬停目标

- node：短 ID、全名、role、class，以及 input/output 的实际文本
- port：短 ID、完整 port id、direction，以及实际 value 文本
- edge：短 ID、完整 edge id、source port → target port，以及实际 payload 文本
- transformer：短 ID、完整 transform、所属 edge

hover **不展示**：

```text
model 名称
token 数量
duration
required / policy
active / transforms
prompt / response 全量
```

这些信息只在点击后的完整详情 modal 中展示。

### 9.0.1 点击查看完整信息

hover 只展示简洁摘要和实际文本片段。点击 node / port / edge 必须打开详情 modal：

```text
标题：node · solver / edge · e1 / port · solver.input_question
位置：Interface → <sample_id> → Node I/O & Model Calls
正文：该 node / edge / port 的完整 execution JSON
```

要求：

1. 不能只显示 tooltip 后没有下一步。
2. sample / round 级必须有完整 execution JSON；实验级静态图没有执行数据时明确显示“该层没有执行数据”。
3. modal 内容可滚动，不能撑破页面。
4. modal 中明确写出 Interface 位置，便于用户回到对应页面。

### 9.0.2 实际执行文本

sample / round 级 topology.html 必须读取：

```text
samples/<id>/rounds/<idx>/nodes/<node_id>.json
```

从中提取：

```text
node.inputs[*].content / payload.content
node.outputs[*].payload.content
node.outgoing_edges[*].envelope.payload.content
node.model_calls[*].model / usage / duration
```

要求：

1. tooltip 展示实际文本，不只展示类名和字段名。
2. 每个字段最多约 420 字符，超出显示 `…`；不能把整段 prompt 塞进 tooltip。
3. 换行压平为单行，避免 tooltip 高度失控。
4. 实验级静态 topology 没有执行数据时，只展示结构信息。
5. sample 级默认展示该 sample 的 round 0 执行数据；round 级必须展示对应 round 的数据。


### 9.1 Node hover

内容最多约 8 行：

```text
Q · Question source
id: question · role: input · class: RuntimeSampleSourceNode
output output_question:
Janet's ducks lay 16 eggs ...
```

- 第一行：短 ID + 全名
- 第二行：id + role + class
- 之后：input / output 的实际文本
- 不展示 port 清单以外的 model / tokens / duration

### 9.2 Edge hover

```text
e1 · e_question_solver
question.o1 → solver.i1
Janet's ducks lay 16 eggs ...
```

- 第一行：短 ID + 完整 edge id
- 第二行：source port → target port
- 之后：实际 payload 文本
- 不展示 active / transforms

### 9.3 Transformer hover

```text
T1 · direct
edge e1 · question → solver
```

### 9.4 Tooltip box

| 属性 | 值 |
|---|---|
| 最大宽度 | 460px |
| 内容 | 基本信息 + 实际文本；node / port / edge 不展示 model / tokens / required / policy / active / transforms |
| 字号 | 12px；标题 13px 加粗 |
| 行高 | 1.45 |
| 背景 | `#F8FAFC`（浅灰） |
| 边框 | `1px solid #CBD5E1` |
| 圆角 | 8px |
| 阴影 | `0 10px 28px rgba(15,23,42,.16)` |
| 内边距 | 10px 12px |
| z-index | 50 以上 |
| 定位 | 鼠标右下 12px；靠近视口边缘时翻转 |
| 内容 | 结构化文本，不显示完整 payload / 大段 JSON |
| 交互 | hover 显示；mouseleave 立即隐藏；点击打开完整详情 modal |

只使用一个自定义 tooltip；**不要同时保留 SVG 原生 `<title>`**，否则浏览器会再弹一个原生提示框，形成两个框。

---

## 10. 颜色和字体

```text
Background        #FFFFFF
Text primary      #0F172A
Text secondary    #64748B
Grid              not required
Font              -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif
Title             15-17px, 600
Node label        11-12px, 600
Port label        8-9px
Legend            11-12px
```

禁止：

```text
彩虹色随机配色
节点内塞完整 prompt
edge 上塞完整 payload
用红色表示普通 node
```

---

## 11. PNG HTML 同步

同一 topology 必须生成：

```text
topology.png
topology.svg
topology.html
```

三者：

1. node 形状和颜色一致。
2. 缩写和 legend 一致。
3. 边的 active / inactive 状态一致。
4. 不允许 PNG 有图、HTML 没有；也不允许 HTML 有 hover、PNG 缺 legend。

---

## 12. 检查清单

```text
[ ] 拓扑图没有 title / H1
[ ] input node 是直径约 48px 的圆形
[ ] reasoning node 是 112×38px 淡蓝色圆角矩形
[ ] output node 是橘色正六边形（六边等角，不拉伸）
[ ] edge 是灰色，active / inactive 可区分
[ ] 箭头完整可见，不被 label / node / port 遮挡
[ ] edge 短 ID 写在 edge 线上，不在线上方
[ ] transformer 与 edge 短 ID 之间有可见 short line 段，不黏连
[ ] 每个 node 显示实际存在的 input / output port，通常各一个
[ ] port 是 18×14px 小正方形，短 ID 写在里面
[ ] transformer 和 port 形状相同（正方形），但背景更深
[ ] 每个 edge 都显示 transformer；direct edge 显示 T1=direct
[ ] source port 和 transformer 紧邻排列
[ ] hover 只显示基本信息 + 实际 output/value/payload 文本
[ ] hover 不显示 model / tokens / duration / required / policy / active / transforms
[ ] sample / round hover 显示实际 input / output / payload 文本
[ ] tooltip 文本按 420 字符截断，不塞完整 prompt
[ ] 点击 node / port / edge 可打开完整 execution JSON modal
[ ] modal 中写明 Interface 对应位置
[ ] 多条平行边有不同曲率
[ ] 图中 node / edge / port / transformer 使用缩写
[ ] legend 提供完整名称映射
[ ] 长链会蛇形折行，不横向无限延伸
[ ] DAG 过宽时切换方向或包裹
[ ] viewBox 完整包含所有 node，无裁切
[ ] HTML hover 内容不超过 6 行
[ ] tooltip 最大宽度 460px、浅灰背景、不遮挡视口边缘
[ ] 不叠加原生 `<title>` tooltip
[ ] PNG / SVG / HTML 视觉规则一致
[ ] 页面内预览图完整，点击可放大
```


---

## 13. Interface topology 页面规范

Interface 的 topology 页面不单独显示 Initial topology；Round 1 就是 initial topology。

### 13.1 只显示逐轮折叠

页面主体是：

```text
Rounds
  Round 1 [折叠，点击展开]
    └── 交互 iframe + PNG / SVG / HTML 链接
  Round 2 [折叠，点击展开]
  Round 3 [折叠，点击展开]
```

默认全部收起，点击后才加载该 round 的完整内容：

```text
该 round 的 topology HTML iframe
该 round 的 PNG / SVG / HTML 新窗口
该 round 的 status / active edges / executed nodes / duration
```

不再单独显示 Initial topology 卡片。

### 13.2 每个部分必须有表格说明

Rounds 下方必须有 legend / meaning 表格，至少包含四组：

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

要求：

1. 表格中的 short ID 必须和图内缩写一致。
2. Node roles 表用形状 + 颜色说明 input / reasoning / output。
3. Port 表展示 actual input / output ports；不存在的不虚构。
4. Edge 表展示 source port 和 target port 的完整节点名。
5. Transformer 表说明 direct edge 的 `T1 = direct`。

### 13.3 每个 sample / round

每个 sample 的 topology 页面：

```text
Rounds（按 round 折叠，默认收起）
  ├── Round 1 [点击展开；即 initial topology]
  │     └── round_001.html / .png / .svg
  ├── Round 2 [点击展开]
  │     └── round_002.html / .png / .svg
  └── Round 3 [点击展开]
        └── round_003.html / .png / .svg

Topology legend（上述表格）
Round input provenance（有 previous-round RoundEnvelope 时）
```

每个 round 的 topology 导出写到：

```text
samples/<id>/visualization/topology/round_001.html / .png / .svg
samples/<id>/visualization/topology/round_002.html / .png / .svg
...
samples/<id>/rounds/<idx>/visualization/topology.html / .png / .svg
```

多轮规则：

1. 每一个 round 都有独立 topology 图，不能只画 Round 1。
2. Round 2 开始，input port 若收到上一轮 round envelope，必须有 provenance
   badge：`R<source_round>:<source_short>.<port_short>`。
3. provenance badge 用短虚线连接 input port；hover 展示完整 source、
   envelope id、payload 片段。
4. 没有 previous-round RoundEnvelope 的 round，必须明确写
   `no previous-round RoundEnvelope`。
5. 不允许把 RoundEnvelope 画成普通 intra-round edge。
6. 每个 round 图必须有 sample / round 标识，不能独立打开后无法判断轮次。
7. `visualization/topology/index.html` 列出所有 round 的 HTML / PNG / SVG。

### 13.4 不允许

```text
顶部重复一张不可交互的大图
只有图片没有 legend 表
只有 raw JSON 没有 role / shape 说明
用表格展示时丢失 port / transformer 含义
```

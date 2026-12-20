# Analysis Skill — 通用实验数据分析与绘图规范

> **数据格式说明（current）**：当前 `masbs/topology` 支持显式 round 结构；
> 标准存储以 `rounds/<idx>/round.json`、`nodes/*.json` 和
> `visualization/topology/round_XXX.*` 为准。当前结构文档见
> [docs/structure/README.md](../structure/README.md)。

适用场景：对任意 `EXPERIMENT/` 下的实验数据做结果分析、指标汇总、跨方法对比和可视化。

目标：

- 每个指标单独、清楚、可复现地成图。
- 单实验分析与跨实验对比分层，互不污染。
- 绘图选择有依据，不为了好看而画。
- 所有数据严格来自已保存文件，不补默认值、不猜测、不重跑实验。

---

## 1. 核心原则

### 1.1 只读数据

分析代码只能读取：

```text
samples/<sample_id>/topology.json
samples/<sample_id>/run.json
samples/<sample_id>/rounds/<idx>/round.json
samples/<sample_id>/rounds/<idx>/round_transition.json
samples/<sample_id>/rounds/<idx>/round_exit_transition.json
samples/<sample_id>/rounds/<idx>/round_envelope_delivery.json
samples/<sample_id>/rounds/<idx>/nodes/*.json
samples_index.jsonl
summary.json
analysis/summary.json
analysis/*.csv
visualization/
visualization/topology/
```

不能：

- 修改原始 trace / summary / rounds / entropy
- 用默认值补缺失字段
- 自动迁移旧结果
- 重跑模型推理

### 1.2 不 fallback

分析路径中禁止：

```python
record.get(key, default)
getattr(obj, key, default)
```

需要什么字段就明确访问；字段缺失时立即报错，而不是填 `0`、`""`、`unknown`。

### 1.3 每个指标单独成图

一张图只表达一个分析问题：

```text
accuracy.png            只画准确率
efficiency_tokens.png   只画 token 效率
efficiency_latency.png  只画 latency 效率
communication.png       只画通信开销

> 当前 masbs analysis 不计算 cost / price；任何 cost.* 文件名都是旧规范遗留，
> 不应作为当前实现要求。
```

不允许把多个不相关指标塞进同一张图。

### 1.4 分层保存

```text
单实验分析  → <experiment>/analysis/
单样本分析  → <experiment>/samples/<id>/analysis/
跨实验对比  → <experiments_parent>/comparison/
```

不要跨层混放。

---

## 2. 标准输入数据

一个 sample run 的标准目录：

```text
<experiment>/
├── config.json
├── summary.json
├── samples_index.jsonl
├── analysis/
├── visualization/
└── samples/
    └── <sample_id>/
        ├── topology.json
        ├── run.json
        ├── rounds/<idx>/
        │   ├── round.json
        │   ├── round_transition.json
        │   ├── round_exit_transition.json
        │   ├── round_envelope_delivery.json
        │   └── nodes/*.json
        ├── visualization/
        │   ├── topology.html / .png / .svg
        │   └── topology/
        │       ├── index.html
        │       └── round_001.html / .png / .svg
        └── analysis/
```

分析主要读取：

| 文件 | 用途 |
|---|---|
| `samples_index.jsonl` | sample 状态、答案、tokens、rounds、latency |
| `samples/*/run.json` | 单 sample 汇总 |
| `samples/*/rounds/*/round.json` | 单轮执行汇总 |
| `samples/*/rounds/*/nodes/*.json` | model calls、inputs/outputs、timing |
| `summary.json` | 总体 accuracy、tokens、latency、rounds |
| `analysis/*` | 已生成的表格和图表 |
| `visualization/topology/*` | 每轮 topology 导出 |

---

## 3. 单实验分析

### 3.1 输出内容

每个实验分析后生成：

```text
<experiment>/analysis/
├── summary.csv
├── summary.json
├── per_sample.csv
├── per_node.csv
├── per_agent.csv
├── per_model.csv
├── per_round.csv
├── communication.csv
├── model_calls.csv
├── latency_breakdown.csv
├── token_breakdown.csv
├── entropy.csv
├── errors.json
└── report.html
```

### 3.2 指标定义

#### Accuracy

```text
accuracy = num_correct / num_evaluated
```

- `num_correct`：`correct == true` 的样本数
- `num_evaluated`：有明确 correctness 的样本数
- 无 ground truth 的样本不参与 accuracy，记为 `no gt`

#### Efficiency

```text
num_calls
num_agents
input_tokens
output_tokens
total_tokens = input_tokens + output_tokens
duration_seconds
cost_usd
```

> 注意：单实验 `analysis/` 中的 `duration_seconds` 是**各次模型调用耗时之和**；
> 跨方法 `comparison/` 中的 latency 使用 `analysis/summary.json` 的 **end-to-end sample duration**，
> 二者口径不同，不能混用。

per-agent 维度也要输出：

```text
agent_name, model, num_calls, input_tokens, output_tokens,
total_tokens, duration_seconds, cost_usd
```

#### Cost / Communication

```text
communication_tokens：
    某个 agent 的 prompt 中，来自其他 agent 的输入 token 估计

non_communication_tokens：
    system / task 等非通信输入 token

communication_ratio =
    communication_tokens / input_tokens
```

per-agent、per-round 都要输出。

### 3.3 图的选择

| 指标 | 首选图 | 说明 |
|---|---|---|
| accuracy | 单条堆积 bar | correct / incorrect / no gt |
| tokens per agent | stacked bar | input 与 output 分层 |
| latency per agent | bar | 按 agent 排序 |
| agent tokens vs latency | scatter | 看 token 与耗时关系 |
| latency distribution | histogram | 看样本耗时分布 |
| latency per round | bar | 看不同 round 的耗时 |
| cost breakdown | stacked bar | task / communication / overhead |
| communication ratio | horizontal bar | 按 agent、round 分别画 |

---

## 4. 跨实验对比

### 4.1 自动对比

只要对同一个父目录下的多个实验分别运行单实验分析，分析代码应自动：

1. 查找当前实验的同级目录。
2. 过滤掉 `comparison/` 自身。
3. 只保留已经存在 `analysis/summary.json` 的 sample-run 实验。
4. 当可用实验数 `>= 2` 时，自动更新：

```text
<experiments_parent>/comparison/
```

不需要单独跑对比命令。

### 4.2 输出内容

```text
<experiments_parent>/comparison/
├── comparison_summary.csv
├── comparison_per_level.csv
├── comparison_per_agent.csv
├── comparison_per_round.csv
├── accuracy_by_method.png
├── mean_tokens_by_method.png
├── tokens_by_method.png
├── latency_by_method.png
├── cost_by_method.png
├── communication_ratio_by_method.png
├── communication_tokens_vs_latency.png
├── per_agent_communication_tokens_by_method.png
├── per_agent_communication_latency_by_method.png
├── accuracy_by_level.png
├── per_level_tokens_by_method.png
├── per_level_mean_tokens_by_method.png
├── per_level_latency_by_method.png
├── per_level_mean_latency_by_method.png
├── per_level_communication_tokens_by_method.png
├── per_level_communication_messages_by_method.png
├── per_agent_tokens_by_method.png
├── per_agent_latency_by_method.png
├── per_agent_cost_by_method.png
├── per_round_latency_by_method.png
├── per_round_tokens_by_method.png
├── pareto_accuracy_tokens.png
├── pareto_accuracy_cost.png
└── pareto_accuracy_latency.png
```

### 4.3 图的选择

| 分析问题 | 首选图 | 原因 |
|---|---|---|
| 方法间单个指标排序 | horizontal bar | 方法名长，水平条更清楚 |
| 准确率按难度 level | grouped bar | 同一难度下并列比较方法 |
| tokens/latency 按难度 level | grouped bar | 更细粒度难度分层，有 level 才生成 |
| quality vs cost/tokens/latency | scatter + Pareto frontier | 直接呈现 trade-off |
| 单个实验 token/latency 分解 | stacked / bar | 看 agent 内部构成 |
| 通信开销 | horizontal sorted bar | 找最重的 agent/round |
| 通信 tokens vs latency | scatter | 看通信量与时延关系 |
| 逐 agent 通信 tokens | grouped bar | 不同方法下通信负担 |
| 逐 agent 通信视角 latency | grouped bar | 通信相关耗时代理 |

---

## 5. 绘图规范

### 5.1 Matplotlib 基础样式

```python
dpi = 140
fig.patch.set_facecolor("white")
ax.grid(axis="y", color="#e2e8f0", linewidth=0.8)
ax.set_axisbelow(True)
ax.spines[["top", "right"]].set_visible(False)
```

### 5.2 标签与单位

- 标题说明“测量的是什么”，不写结论。
- x/y 轴必须有单位。
- 比较图必须写清 better 方向：

```text
accuracy (higher is better)
total tokens (lower is better)
latency, seconds (lower is better)
cost, USD (lower is better)
```

### 5.3 数值标签

每个 bar 都标数值：

```python
ax.bar_label(bars, labels=..., padding=2, fontsize=7, color="#334155")
```

### 5.4 颜色

使用色盲安全的 Okabe-Ito 分类色板：

```python
METHOD_PALETTE = [
    "#0072B2",
    "#E69F00",
    "#009E73",
    "#D55E00",
    "#CC79A7",
    "#56B4E9",
    "#F0E442",
    "#999999",
]
```

同一指标在不同图里颜色保持一致。

### 5.5 长方法名

方法名较长时使用水平条形图，不要强行旋转竖条。

---

## 6. Pareto / Trade-off 图规则

当 x 是 cost-like，y 是 quality 时：

```text
x = tokens / cost / latency
y = accuracy
```

必须满足：

- x 轴使用 `log scale`。
- 所有点都画出来。
- 非支配点用实心，支配点用 `x` 且淡化。
- 非支配点连线是 guide，不代表可插值。
- 图例或标题说明 sample size / n methods。
- 轴标签写 `lower is better` / `higher is better`。
- 颜色 + marker 双通道编码方法，保证灰度和色盲可读。

---

## 7. 难度 level 图

有 `level` 字段时：

```text
accuracy_by_level.png
```

要求：

- 严格按 level 1–5 分别显示，不要拍脑袋合并成 easy/hard。
- 没有 level 的数据集，该列写 `null`。
- 每个 level 显示 `n`、`n_correct`、`accuracy`。

---

## 8. 命名规范

### 单实验

```text
accuracy.png
efficiency_tokens.png
efficiency_latency.png
cost.png
communication.png
summary.csv
per_sample.csv
per_agent.csv
cost_summary.csv
cost_per_agent.csv
cost_per_round.csv
```

### 跨实验

```text
accuracy_by_method.png
mean_tokens_by_method.png
tokens_by_method.png
latency_by_method.png
cost_by_method.png
communication_ratio_by_method.png
accuracy_by_level.png
pareto_accuracy_tokens.png
pareto_accuracy_cost.png
pareto_accuracy_latency.png
comparison_summary.csv
comparison_per_level.csv
```

---

## 9. 存储层级总结

```text
<project>/
├── <method-a>/
│   ├── analysis/
│   │   ├── accuracy.png
│   │   ├── efficiency_tokens.png
│   │   ├── efficiency_latency.png
│   │   ├── cost.png
│   │   ├── communication.png
│   │   └── *.csv / *.json
│   └── samples/<id>/analysis/
├── <method-b>/
│   └── analysis/
└── comparison/
    ├── accuracy_by_method.png
    ├── pareto_accuracy_tokens.png
    └── *.csv
```

---

## 10. 命令

### 单实验分析

> 当前标准 run（`samples/<id>/run.json` + `rounds/`）请用
> `python masbs/evaluation/run_analysis.py -c <config>` 或
> `python -m masbs.evaluation.run_analysis -c <config>`。
> `method_analysis` 只接受当前 analysis/summary.json 结构。

```bash
.venv/bin/python -m masbs.evaluation.method_analysis \
  EXPERIMENT/<project>/<method-a> \
  --title "<method-a>"
```

跑完后会自动更新同级 `comparison/`。

### 手动对比（可选）

```bash
.venv/bin/python -m masbs.evaluation.method_analysis compare \
  EXPERIMENT/<project>/<method-a> \
  EXPERIMENT/<project>/<method-b> \
  --out EXPERIMENT/<project>/comparison \
  --names A B \
  --title "method comparison"
```

---

## 11. 检查清单

```text
[ ] 每个指标单独一张图
[ ] accuracy 使用汇总条，不逐样本画 500 根细条
[ ] efficiency 拆成 tokens 和 latency 两个图
[ ] 图标题说明测量对象
[ ] x/y 轴有单位和 better 方向
[ ] bar 上有数值标签
[ ] top/right spines 隐藏
[ ] 浅灰网格线
[ ] dpi >= 140
[ ] 背景白色
[ ] cost-like 轴使用 log scale
[ ] Pareto 图中支配点保留并淡化
[ ] 难度 level 1–5 分别显示
[ ] 无 level 时写 null
[ ] 对比图写入 comparison/，不混入单个实验 analysis/
[ ] 不重跑实验，只从已有文件分析
[ ] 缺失字段报错，不使用默认值
[ ] 单实验与跨实验目录分层清楚
[ ] 代码可复现，命令写进文档
```

---

## 12. 通用化说明

迁移到其他项目时，只需要保证：

1. 每个实验目录包含 `samples_index.jsonl`、`summary.json` 和 `samples/<id>/rounds/*/`。
2. 单实验分析读取 `analysis/summary.json`。
3. 同级实验放在同一父目录下。
4. 对比输出统一写到父目录的 `comparison/`。

这样不需要修改分析逻辑，就能在不同数据集、不同模型、不同多智能体方法之间复用。

---

## 13. Interface 展示

### 13.1 入口

`Cross-comparison` 是左侧栏顶部独立按钮，进入专用工作台：

```text
#/comparison
```

### 13.2 工作台

- 左侧栏：搜索实验 + 按父目录分组的勾选列表
- 右侧主区域：候选/已分析/已选/文件数统计 + Selected Overview
- 右上角两个明确按钮：

```text
运行 / 更新对比分析
查看已有对比结果
```

勾选变化时右侧 overview 动态更新；运行成功后自动跳转结果页。

### 13.3 结果页层级

```text
#/comparison/result/<dir>
   → 分类卡片总览

#/comparison/result/<dir>/<category>
   → 分类详情页，只展示当前分类图/文件
```

分类：

```text
Summary
Accuracy
Efficiency
Cost
Communication
Trade-off
Aggregate tables
```

### 13.4 API

```text
GET  /api/comparison/candidates
GET  /api/comparison/files?dir=<rel>
POST /api/comparison/generate
```

`POST` body：

```json
{
  "experiments": [
    "tests/chain-pass__deepseek-chat",
    "tests/chain-distill__deepseek-chat"
  ]
}
```

返回：

```json
{
  "ok": true,
  "dir": "comparison",
  "files": ["comparison/accuracy_by_method.png", "..."]
}
```

只读取已有 `analysis/summary.json`，不重跑模型推理。

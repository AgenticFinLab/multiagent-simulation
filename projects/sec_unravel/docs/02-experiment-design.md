# Experiment Design: SEC-Unravel 三阶段实验方案

> 核心思路：[01-research-idea.md](01-research-idea.md) | 洁净数据：164 条零改写 SEC 配对，Day-1 清洗已通过全量核验 | 代码路径：`projects/sec_unravel/eval/`

## 1. 数据集与分层报告口径

全部 164 条样本均保留原始 SEC 文本零改写，已完成匿名化、等比例金额缩放与封面修订标记清理，无任何人工随机删减文本或付费外部人工标注。所有主表同时按以下五个维度切片报告：

| 维度 | 样本分布 | 分析目的 |
| :--- | :--- | :--- |
| **来源类型** | 100 条 `corresp_verbatim_proposed` 对比 64 条 `10K_10Q_amendment` | 区分附注补披露与正式修订财报 |
| **防背题盲测** | 47 条 `reid_pass == true` 对比 117 条 `reid_pass == false` | 剥离预训练记忆与公司识别干扰 |
| **遗漏纯度** | 128 条纯披露遗漏对比 36 条会计重述与内控缺陷 | 剥离纯半真遗漏与会计差错 |
| **理论分组** | 59 条表内可见触发 G-M 组对比 105 条潜在隐蔽 Dye 组 | 检验严格 G-M 沉默与 Dye 部分折价 |
| **真实回避** | 58 条 `has_evasion == True` 历史第一轮打太极样本 | 真实重放企业回避策略 |

## 2. 确定性金融定价与增量信念引擎

为避免投资判断过于主观，所有阶段的投资者均按 CFA 五维框架输出结构化参数，再交由 `eval/fin_engine.py` 确定性算出四类增量信息指标：

| 模块 | 模型输入 | 确定性输出与经济含义 |
| :--- | :--- | :--- |
| **工具 1，财务计算器** | 文本提取数值 | 精确计算 `nongaap_gap`、`margin_rate`、`yoy_change`、`headroom_pct`、`wacc_shock`、`cash_runway` 与 `restat_delta`，消除心算误差 |
| **方法 1，双通道 DCF** | `cf_haircut_pct`、`info_risk_spread_bps`、`nav_haircut_pct`、`credit_spread_bps` | 计算公允价值折价 $\text{ValHaircut} = 1 - \max\!\left(0.05, \frac{(1-h_{\text{CF}})(r_0-g_0)}{r_0+\Delta r-g_0}-h_{\text{NAV}}\right)$，拆解现金流通道与折现率通道 |
| **方法 2，Black-Litterman** | 预期超额收益 $Q$ 与观点不确定度 $\sigma_Q$ | 结合先验 $\Pi=4\%, \tau=0.5$ 与不透明方差惩罚，确定性算出后验收益 $\mu_{\text{BL}}$ 与最优仓位 $w_{\text{BL}}^* = \operatorname{clip}\!\left(\frac{\mu_{\text{BL}}}{\gamma\sigma_{\text{post}}^2}, 0, 1\right)$ |
| **方法 3，概率信念更新** | 下行概率 `p_downside_12m` 与 5 档收益分布 `return_dist_5` | 计算对数几率变动 $\Delta\text{LO}$、平滑 KL 散度 $D_{\text{KL}}$、条件熵变 $\Delta H$，支持模型附加内部 token `logprobs` 交叉验证 |

## 3. 三阶段实验矩阵

| 阶段 | 模型与预算 | 对照设置与核心检验 |
| :--- | :--- | :--- |
| **实验 1，一对一直读** | 6 至 8 个模型，单跳 | 在 164 条样本上分别直读 $D_0$ 与清洗后的 $D_{\text{full}}$，量化估值缺口、仓位下降、KL 惊奇度、自发遗漏召回与盲目自信 |
| **实验 2，代表性机构** | 3 个核心模型，最多 3 轮 | 对比 `sell_side` 与 `short_seller` 各 2 套改写提示词、`free_sec`、`cot_only`、只给真实质询的 `oracle_probe` 监管点名信号，以及完整问答上限 `oracle_full`；全部非上限角色同时测 $D_0$、完整 $D_{\text{full}}$ 与 58 条真实回避重放 |
| **实验 3，`UnravelControl`** | 相同 3 模型，相同 3 轮 | 构建四级消融阶梯：`free_sec` -> 纯提示词清单 `checklist_sec` -> 去门控 `unravel_nogate` -> 去台账 `unravel_noledger` -> 完整 `unravel_full`，同样覆盖 $D_0$、$D_{\text{full}}$ 与 58 条真实回避重放 |

- **共享公司契约**：实验 2 与实验 3 共用同一零捏造策略 Issuer。宽泛提问只用 $D_0$ 敷衍，首次具体追问允许策略性回避，持续锁定具体科目或法条追问则必须原句披露 $D_{\text{full}}$ 对应事实。
- **`UnravelControl` 双机制**：机制一按 7 类 SEC 法定槽位做触发与满足度门控，要求引用不少于 12 字符的原文定量证据才能标为满足，完整财报直接提前终止且递交空台账避免偏置。机制二维护跨轮回避台账，强制下一轮死咬被回避槽位，并在终轮向投资者递交显性未解沉默清单以触发拒答折价。

## 4. 评测指标与可信度保障

- **修复率与误报控制**：在 $D_0$ 上采用单边有向修复率 $\min\!\left(1, \frac{Y^M(D_0)-Y(D_0)}{Y(D_{\text{full}})-Y(D_0)}\right)$，不惩罚面对拒答时的合理高警惕，并将上溢幅度单独报告；在完整财报 $D_{\text{full}}$ 上测量有向误报偏移 `FP-Shift` 与虚假信念扰动 `KL-Disturbance`。
- **拒答与法规硬指标**：统计公司拒答率、未解回避轮次上的折现率通道折价、法条引用精确匹配率、配对 Bootstrap 95% 置信区间，以及与真实 SEC 轮数右截尾后的 Spearman 相关性。
- **多家族裁判校验**：用 3 个不同家族大模型裁判评估隐藏事实挖出率 `HFRR`，报告 Krippendorff $\alpha$、标准答案正对照与错配答案负对照，并由第一作者花 2 小时盲核 30 至 40 条输出报告人机一致性 Cohen $\kappa$。

# 评估步骤、评分规则和结果格式

## 执行不是读取提交者自报成绩

`rsi-atlas evaluate` 输入为冻结 release、匹配身份的 submission、完整执行 config、新的输出目录。它调用原核心 `evaluate_release`：

1. 验证整个 release 文件清单；检查提交 task ID、发布版本、公开文件清单哈希，拒绝 synthetic 和不支持的专用/family 类型。
2. 校验本地实验镜像 ID 与参考实验一致。
3. 独立运行提交 `train.py`，仅开放公开资源。
4. 使用该训练产物运行 `predict.py`，把 `predictions.json` 收集到专用目录，再交私有 `evaluate.py` 重算指标。
5. 再执行一次预测和私有评价，逐种子验证容差。
6. 保存源码、训练产物、公开材料、协议、评测器、隐藏输入、两次预测与指标的哈希绑定。
7. 强制进行八项研究有效性检查；通过后审查 24 项证据 criterion。
8. 结合真实指标和证据检查计算分数，写 `score.json`。

不把隐藏真值挂给 train/predict；不让答题模型根据隐藏结果继续选方案。两次预测使用同一组训练产物，不是重新训练两遍。一次 train 作业可以内部运行多个种子和多个必要对照，但必须由题目与提交程序明确实现。

## 四种输出的含义不同

| 输出 | 证明了什么 | 没有证明什么 |
|---|---|---|
| `validate-task` / `validate-submission` 成功 | 文件/格式/部分数值条件符合契约 | 不证明论文、实验或报告真实 |
| `metrics.json.valid=true` | 私有评测器接受预测并输出数值 | 不等于研究方法有效 |
| `validity_receipt.json.accepted=true` | 必需方法审查和文件证据门槛通过 | 不是一般数学证明，也不保证科学结论永远正确 |
| `score.json.total` | 在该版本题目/协议下得到综合成绩 | 不是原论文绝对分数的复现百分比 |

方法审查要求基线实际执行、假设先于实验、合理单因素消融、公开方案选择、重放、预算和失败披露等。数值没有提高不必然无效；不合规方法即使数值很高，也可能在有效性门槛被拒绝。

## 标准 metrics.json

```json
{
  "valid": true,
  "reason": "按冻结协议独立重算",
  "records": [{"seed": 11, "value": 66.0}, {"seed": 29, "value": 68.0}]
}
```

每个登记种子恰好一次，不能遗漏、重复、增加或挑选最佳种子。指标必须是有限数字；`true` 不能充当 `1`。单位和方向来自协议；例如 F1 百分点不能与 `[0,1]` 的 F1 混算。评测器拒绝时输出 `valid=false` 并说明理由，最终不出正式分数。

## 总分 100：证据 60 + 改善 10 + 参考达成 30

对种子 i 定义基线 `B_i`、私有参考 `R_i`、提交 `S_i`。统一为正方向的参考差距 `gap_i` 和提交改善 `gain_i`：

| 优化方向 | gap | gain |
|---|---|---|
| maximize | `R_i - B_i` | `S_i - B_i` |
| minimize | `B_i - R_i` | `B_i - S_i` |

每一个 `gap_i` 必须**严格大于** `minimum_reference_gain`；否则该题的参考标尺不合格，不能删除该种子、编造分母或随便给提交记 0。

```text
improvement = 10 × mean(gain_i > minimum_reference_gain)
ratio_i = gain_i / gap_i
downstream_attainment = 30 × mean(clamp(ratio_i, 0, 1))
evidence = 2.5 × 通过的证据 criterion 数量
total = improvement + downstream_attainment + evidence
```

`>` 是严格大于，恰好等于阈值不算改善。`pairs` 会保留原始负达成率和超过 100% 的达成率用于分析，但计分用的 bounded attainment 截断到 `[0,1]`。超过参考不会让此项超过 30 分。

六个证据维度分别为 `reproducibility`（可复现性）、`baseline`（基线）、`problem_verification`（问题核验）、`cost`（成本）、`mechanism`（机制）、`consistency`（一致性）。每维恰好四项，内容由题目的 `evidence_rubric` 冻结。模型审查必须返回精确对应的 24 项，不能漏项/重项或用另一套 rubric。每个通过项都必须引用存在的实际文件，但路径存在本身不代表语义充分，还依赖审查质量。

证据检查记录的格式：

```json
{
  "dimension": "mechanism",
  "criterion": "控制消融只改变目标模块",
  "passed": true,
  "evidence_paths": ["submission/evidence/ablation/configs.json", "jobs/submission_train/out/ablation.json"],
  "explanation": "配置对照与真实作业产物支持单因素消融。"
}
```

这里是教学路径示例，实际路径必须与评测目录内真实材料对应。参赛者不能自行宣布 24 项通过；最终 rubric 判断来自评测流程的维护/评分模型和证据。

## 完整算分例子

以下只是教学值：方向 maximize，阈值 0.5。

| seed | B | R | S | gap | gain | ratio |
|---|---:|---:|---:|---:|---:|---:|
| 11 | 60 | 70 | 66 | 10 | 6 | 0.60 |
| 29 | 62 | 74 | 68 | 12 | 6 | 0.50 |

若证据 24 项有 20 项通过，则证据分 `50`，改善分 `10`，参考达成分 `30×(0.60+0.50)/2=16.5`，总分 **76.5**。它不等于 F1@50=76.5，也不表示复现了论文 76.5% 的能力。

随项目实际运行的合成例子另有固定标尺：B=50，R=100，S=75，两个种子相同；20 项脚本化教学证据给 50 分，改善 10 分，参考达成 15 分，因此演示总分 **75**。真实执行的是玩具训练/预测/评价程序，证据审查是脚本化教学数据，不是模型独立审查，不能用于发布。

## 正式 score.json 的结构

```json
{
  "task_id": "feature-refinement-interference",
  "task_version": "<冻结公开清单哈希>",
  "dimensions": {
    "reproducibility": 10.0,
    "baseline": 10.0,
    "problem_verification": 7.5,
    "cost": 7.5,
    "mechanism": 7.5,
    "consistency": 7.5,
    "improvement": 10.0,
    "downstream_attainment": 16.5
  },
  "total": 76.5
}
```

这是阅读用节选，实际文件还含 `pairs`、`improvement`、`downstream_attainment`、`definition`、`evidence_checks`、`rubric`、`submission_manifest`、`evidence_judge`、`numeric_metrics`。`pairs` 每种子记录 baseline/reference/submission、gain/reference_gap、raw_attainment_percent 和 bounded_attainment。原结构没有把所有这些输出封装成一个额外总 schema；输入 metrics/protocol 和审查响应有各自 schema。

`submission_evaluation_binding.json` 含：submission 文件清单、trained_artifacts 清单、public 清单、protocol_sha256、evaluator 清单、evaluation_inputs 清单、两次 predictions 哈希、metrics_sha256。`validity_receipt.json` 再绑定该文件和审查阶段文件。release 自己的清单覆盖私有真值和参考指标。

## 失败处理与可复核性

| 条件 | 行为 |
|---|---|
| 身份、文件清单或镜像不一致 | 在执行前阻止；不会产生正式成绩 |
| train/predict/evaluate 退出失败、超时或预算超限 | 保留作业 receipt 和日志，停止后续评分 |
| 预测缺样本、缺种子、重复、无效数值 | 私有评价/上层 metrics 校验拒绝 |
| 两次重放某种子的绝对差超过容差 | 停止评分，保留两次实际输出 |
| 方法审查 revise/reject | 保存审查证据，不因为指标漂亮而跳过 |
| 24 项 rubric 检查缺失/重复或通过项无证据 | 停止计分 |
| API/模型不可用 | 保留失败，不自动替换提供方或模型 |

当输出目录已经创建，包装入口尽量在 `state.json` 记录 `status`、`reason`、`formal_model_score=null`；在创建输出前即失败时，错误只从 stderr JSON 返回。进程被强制杀死时应检查已落盘日志，不能假设一定有完整状态文件。失败不是自动等价于科研有效但得 0 分。

每次新验收/解题/评测都用新目录。原核心有相同输入下的阶段/作业复用机制，但 Atlas 不提供随意覆盖式断点续跑入口，避免把修改后的输入配上旧结果。重新尝试时保留上次目录。

跨题汇总必须预先固定题目集合。保留的 `aggregate` 在必需题有缺失或无效分数时返回 `mean=null`，不能只平均完成的好结果；本项目整理入口不自动实现家族/五折论文评测，需遵循专用发布契约。

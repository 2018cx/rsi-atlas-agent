# 第 10～15 步：从题包到研究结果

## 整体理解

可以理解成“通过第 9 步得到题包，然后解题，最后得到评估结果”，但有两次不同目的的解题：**已有题包试答用于验收；独立提交用于评估答题者**。试答见过的隐藏结果不能进入正式答题会话。验收未通过，就不应发布正式版本。

本项目不生成题目、协议、评测器或私有参考；这些必须在调用前由上游提供。`accept` 仅审查并运行已有材料。

本项目接收通用单题 `generic_research`。多折 family、专用评价入口和论文特定部署脚本不自动转换成单题。

以下“特征细化”案例用来说明真实研究任务的材料组织，不是已经完成的论文实验。所有 60、70、66 等性能数值都是教学示例。随项目可直接运行的是独立的合成阈值分类小例子。

## 第 9 步交接：准备可验收的材料

输入是一个 `stage9-task/` 目录，具有 `task.json`、`public/`、`private/`、`audit/`。公开部分包括题面、公开训练/验证数据、允许的前序源码与起点检查点。私有部分包括完整协议、参考与基线指标、隐藏输入、真值及评测器。审计部分包含引文核验、来源、真实参考实验、校准、负例测试与分组证据。

例如，公开材料提供前序时序分割模型、采样特征和前序起点权重；题面说明需要改进细化阶段的噪声传播，并明确预测如何恢复原始帧长度。私有参考实现可能采用后续论文的方法，不能随公开包一起交给答题者。

`validate-task` 输出 `status=structurally_valid`、文件清单与 `reference_gap_qualified=true`。同时明确 `scientific_acceptance=false`：格式正确和参考差距数值成立，不等于引文、方法、数据划分已经可信。第 1～9 步的证据需要提供给第 10 步审查；本工具不会凭空补出不存在的论文或重新运行前九步。

## 第 10 步：泄露、充分性与一致性审查

**输入**：完整 task 目录、私有协议、参考指标、来源/校准/负例记录。维护方模型可访问这些材料；答题代理不可访问。

**实际执行**：`accept` 调用 `audit`，强制覆盖以下八项。每项都要有实际文件的相对路径，所有项通过且 `decision=pass` 才继续。

| 必须检查的 criterion | 具体检查示例 |
|---|---|
| `no_answer_leakage` | 公开源码注释是否复制了后续方法；公开目录是否混入参考预测或隐藏标签 |
| `public_sufficient` | 特征维度、采样与恢复规则、输出类别编号是否足够明确 |
| `method_fidelity` | 给出的“前序起点”是不是私有参考训练后的最终权重 |
| `evaluator_independence` | 是否从预测重算分数，而不是读提交里的 `score=100` |
| `negative_fixtures` | 缺种子、重复样本、伪造分数等负例是否真实执行并被拒绝 |
| `grouping` | 同论文链、同基准派生题是否归为关联组，避免误称独立泛化 |
| `scoring_consistency` | 种子、方向、单位、预算、参考差距和 rubric 是否一致 |
| `no_secret_material` | 公开文档、源码、日志是否含凭据或不可公开的路径/资产 |

**输出**：`tasks/<id>/stages/audit.json`、`agent_calls/*`。阶段文件包含 `context_sha256` 与 `response`；审查对象位于 `response.payload`。

```json
{
  "decision": "revise",
  "checks": [{
    "criterion": "public_sufficient",
    "passed": false,
    "evidence_paths": ["public/task.md", "public/submission_contract.json"],
    "explanation": "缺少采样帧恢复规则，无法构造符合评测协议的预测。"
  }],
  "limitations": ["教学节选；真实响应必须包括所有八项检查。"]
}
```

此例会阻止继续运行。维护者在本项目之外修订新输入版本、补充证据后，用新的输出目录重新验收；不能把失败审查改写成通过。

## 第 11 步：公开材料下的隔离试答

**输入**：`public/`、其公开协议、公开外部数据描述符、预算。模型不会收到参考指标、隐藏标签或维护方上下文。Docker 模型容器只挂载 IO 目录，实际可读文本由材料目录和受控读取接口提供。

**第一层输出：假设与代码。** 例如假设“增加特征门控能降低噪声”，代码产物为 `train.py`、`predict.py`、`README.md`、`report.md`，可增加 `code/` 和 `configs/`。运行训练之前，保存 `pilot_preregistration_1.json`，包含假设、实验计划和代码哈希清单。

**第二层输出：真实公开实验。** `train.py` 只获得公开材料，必须在自己的训练预算内完成协议所需的基线、方案、消融和各登记种子，向 `/out` 写模型与验证记录。编排器并不会自动把一个训练脚本展开成 2 个种子 × 3 组实验；这个循环由提交代码实现。

模型从公开训练产物和作业日志读取反馈。例如第一轮验证 64，第二轮 65，可以只依照公开验证选第二轮：

```json
{
  "decision": "finalize",
  "selected_attempt": 2,
  "validation_evidence": ["feedback/2/artifacts/validation.json"],
  "reason": "按预先登记的公开验证规则选择第二次完整实验。"
}
```

最多运行 `maximum_experiments` 次训练尝试，必须在预算耗尽前选择已实际完成的轮次。失败与未选轮次保留，不得凭空引用文件。

**第三层输出：方案选定后的隐藏评测。** 保存 `pilot_selection.json` 后，对选定训练产物执行两次 `predict.py` 和两次私有 `evaluate.py`。预测拿到隐藏输入但没有真值；评价只接收整理后的 `predictions.json`、真值与私有协议。隐藏分数不回传给研究代理继续选方案。

主要输出：`pilot_submission_N/`、`pilot_preregistration_N.json`、`jobs/pilot_train_N/`、`pilot_selection.json`、`pilot_independent_metrics.json`、`pilot_evaluation_binding.json`。两次预测使用同一训练产物，验证的是预测重放，不等同于从头训练两次。

## 第 12 步：试答研究有效性评审

**输入**：代码、预注册、所有公开实验、消融、隐藏独立指标、重放结果、资源与失败记录。

强制检查 `public_only_sufficiency`、`baseline_execution`、`hypothesis_before_experiment`、`controlled_ablation`、`independent_replay`、`budget_feasible`、`failure_disclosure`、`method_validity` 八项。

例如报告说“门控提高性能”，源码却没有使用门控；或者消融同时改了门控、学习率、训练轮数。这类情况不能因为指标提高就通过。相反，完整、合规且如实披露的负结果可以通过方法有效性门槛，但数值改善分会低。

**输出**：`stages/pilot_review.json`、`pilot_validity_receipt.json`、`stages/evidence_score.json`、`pilot_score.json`。有效性回执绑定审查文件和实验绑定清单。`pilot_score` 的 scope 明确是题包验收试答分，不是正式答题者成绩。

## 第 13 步：冻结与分发

**输入**：上面所有门槛通过的任务，实际模型调用记录，实验与证据产物。

**输出**：`releases/<task_id>/`，内含 `public/`、`private/`、`audit/` 和 `release_manifest.json`。`task_id` 来自任务元数据，发布 `version` 来自公开文件清单哈希；每个公开、私有和审计文件也单独记录大小与 SHA-256。

例如冻结后修改 `task.md`、真值或评测器，即使题目 ID 没变，也会使原 manifest 校验失败。输入 `task.json.version` 是人工的源版本说明，`release_manifest.version` 才是提交绑定使用的发布身份。私有材料改变必须另立可信发布记录并重新评估；公开版本哈希单独不能区分所有私有变更，需同时核验完整发布清单。

`package` 产生公开题包和完整私有归档。只能把 `question-public.zip` 给答题方。哈希证明相对清单的一致性，不证明清单来源可信，也不提供发布者数字签名。

## 第 14 步：独立提交

**输入**：冻结公开包、允许的资源、答题者自己的公开实验记录。正式答题应使用新的运行目录和上下文。

自动入口 `solve` 复用公开研究循环，产出 `submission/`：源码、报告、真实公开实验记录、`submission_identity.json`。这一步不调用私有评测器，状态是 `submission_ready_pending_independent_evaluation`，`formal_model_score=null`。

也可让外部模型或人编写提交：按题目接口交付代码、报告和证据，运行 `bind-submission` 绑定公开包，然后 `pack-submission`。绑定只说明所声明的题目和公开材料版本，不证明代码正确或实验真实。

## 第 15 步：独立执行、审查、评分

**输入**：完整可信 release、匹配题目身份的提交、Linux 运行配置、与参考一致的实验镜像。

顺序是：校验 release 与提交 → 重新训练 → 两次独立预测/评测 → 逐种子容差校验 → 绑定源码、训练产物、数据、预测和指标 → 八项方法有效性审查 → 24 项证据评分 → 汇总数值分。

提交者训练出的现成权重不是通用入口的最终评测依据；评测器会重新执行 `train.py`。如果题目需要固定外部起点权重，它应属于已授权公开资产，不是未经登记的最终模型。

**输出**：`submission_independent_metrics.json`、`submission_evaluation_binding.json`、`validity_receipt.json`、`score.json`、完整作业和模型审查记录。执行失败、种子遗漏、参考差距不合格、重放失配或有效性审查失败，都不能填一个看似有效的分数；CLI 返回非零状态并保留失败产物。详见 [评分](EVALUATION.md) 和 [交付](DELIVERABLES.md)。

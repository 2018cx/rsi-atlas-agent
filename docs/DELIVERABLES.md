# 最终文件、题包、提交包和材料交接

## 项目自身交付了什么

```text
rsi-atlas-agent/
  README.md                      项目说明和命令链
  VALIDATION.md                  此次实际验证范围
  pyproject.toml                 可独立安装的项目
  requirements.lock.txt          此次锁定的运行依赖
  src/rsi_atlas/                 唯一软件包：命令、打包、下游流程与演示
    core/                       裁剪后的第10～15步运行内核
      prompts/                  6份下游提示词
    resources/demo/              自带的小数据、评测器与示范提交
  schemas/                      输入与模型响应 JSON Schema
  containers/                   CPU/GPU 实验镜像、模型镜像
  docs/                         流程、格式、Docker、评分、交付、迁移
  examples/                     完整配置、审计与报告模板、原模板
  scripts/                      测试、来源校验、镜像身份与外部数据登记
  tests/                        下游运行、边界、隔离、格式、评分测试
  provenance/                   来源提交、逐文件哈希、提示词说明
  validation/                   测试日志、doctor 结果和实际合成演示
  dist/                         可安装 wheel 和源码分发包
```

不包含真实论文全集、授权数据集、真实参考权重、API 密钥、Docker 镜像二进制或已经验收的真实题目。这些必须按任务来源准备。演示材料只用于说明格式和运行链路。

## A. 验收与冻结产物

```text
runs/accept-001/
  config.json
  pipeline_version.json
  state.json
  agent_calls/0001_audit/...
  tasks/<task_id>/
    task.json
    public/ private/ audit/        输入快照
    protocol.json
    reference_metrics.json
    experiment_image_identity.json
    stages/audit.json
    stages/pilot_plan_1.json
    stages/pilot_assess_1.json
    stages/pilot_review.json
    stages/evidence_score.json
    pilot_submission_1/...
    pilot_preregistration_1.json
    pilot_selection.json
    jobs/...
    job_inputs/...
    pilot_independent_metrics.json
    pilot_evaluation_binding.json
    pilot_validity_receipt.json
    pilot_score.json
  releases/<task_id>/
    public/...
    private/...
    audit/
      source_provenance/...
      task.json
      protocol.json
      pilot_score.json
      pilot_validity_receipt.json
      pilot_selection.json
      stages/...
      jobs/...
      job_inputs/...
      acceptance/               各轮源码、预注册、隐藏预测、指标与绑定
      agent_calls/...
      agent_calls_binding.json
      pipeline_version.json
    release_manifest.json
```

实际轮次数与文件数随任务变化。`state.status=frozen` 表示这一轮验收通过并冻结；`formal_model_score=null` 表示尚没有独立参赛者成绩。保存整个工作根目录有助于追溯；发布目录保存需要移交给评测/审计方的冻结记录。

## B. 给答题者的公开题包

```bash
rsi-atlas package --release runs/accept-001/releases/task-id --out deliverables/task-id-v1
```

生成：

```text
deliverables/task-id-v1/
  public_bundle/
    public/task.md
    public/protocol.json
    public/submission_contract.json
    public/assets/...
    public_manifest.json
    task_identity.json
  question-public.zip
  evaluation-private.zip
  delivery_manifest.json
```

`question-public.zip` 中没有多余外层目录，解压根就是 `public/`、`public_manifest.json`、`task_identity.json`。这三个构成公开 transport 契约。只把这个 ZIP 和允许单独分发的公开数据/实验镜像说明发给答题方；私有归档不在这个包里。

`evaluation-private.zip` 是完整 frozen release，包括公开、私有、audit、发布清单；给可信评测与审计方。名字中的 private 是使用权限，不表示包里只有 private 目录。它含隐藏真值、参考信息和构造轨迹，不可发送给答题代理。

`delivery_manifest.json` 记录两个压缩包的大小和 SHA-256。生成时路径是当次机器的路径，转交后可按文件名定位，核心身份依据是哈希。包内文件哈希由各自 manifest 验证。哈希校验仍要求从可信渠道获取清单。

接收公开包后的顺序：在新的空目录解压可信 ZIP → `validate-public` → 核对外部数据与运行镜像 → 解题。本项目没有面向任意互联网 ZIP 的自动下载/解压命令；用户负责从可信来源接收并避免路径穿越解压，不能把任意 ZIP 当可信代码直接运行。

## C. 自动解题产物与外部提交

```text
runs/solve-001/
  config.json
  pipeline_version.json
  state.json
  agent_calls/...
  tasks/<task_id>/
    public/...
    pilot_preregistration_N.json
    pilot_selection.json
    pilot_submission_N/...
    jobs/pilot_train_N/...
  submission/
    train.py
    predict.py
    README.md
    report.md
    code/...                       如果方案需要
    configs/...                    如果方案需要
    submission_identity.json
    evidence/
      pilot_preregistration_N.json
      pilot_selection.json
      jobs/...
```

`solve` 把选定代码、各轮预注册、选择结果以及公开作业的文本证据收集进提交。二进制训练产物留在工作根目录的作业输出中，`state.trained_artifacts` 指向它；默认提交包不把它当最终评测权重，因为通用正式评价会重跑训练。如果报告依赖额外二进制证据，应按题目契约明确组织与核验。

程序保留的 JSON/日志只是证据载体，不代表已经做了基线和消融。生成的 `train.py` 必须真正运行题目要求的实验并输出可核验证据；评测时会进行方法审查。

外部模型/人工提交示例：

```bash
rsi-atlas bind-submission --submission work/my-submission --public work/public-task
rsi-atlas validate-submission --path work/my-submission
rsi-atlas pack-submission --submission work/my-submission --out deliverables/my-submission.zip
```

绑定不会覆盖已经存在的身份文件，也不会执行代码。ZIP 根直接包含 train.py 等，不额外包一层 submission 文件夹。

提交前应齐备以下材料：

| 材料 | 要能回答的问题 |
|---|---|
| train.py / predict.py / code / configs | 怎么复跑？是否覆盖所有种子？读写路径是否符合接口？ |
| README.md | 依赖、环境身份、离线资产、训练产物与预测结构是什么？ |
| report.md | 问题、假设、方法、基线、消融、选择规则、负结果和限制是什么？ |
| 预注册与代码清单 | 假设何时形成？对应哪份代码？是否先于实验结果？ |
| 基线/方案/消融证据 | 实际运行了哪些实验？差异是不是单因素？ |
| 公开选择记录 | 选择了哪一轮？依据哪些公开验证产物？ |
| 资源和失败记录 | 成功与失败消耗了多少预算？有没有省略失败种子？ |
| submission_identity.json | 对应哪道题、哪个冻结公开版本？ |

报告框架见 `examples/templates/submission-report.md`。不能只提交一份写着“已成功”的报告、一个最终预测文件或私有测试成绩截图。

## D. 评测与正式结果

```text
runs/eval-001/
  state.json
  config.json                     整理层记录
  pipeline_version.json           整理层记录
  submission/...
  protocol.json
  experiment_image_identity.json
  reference/evaluation_inputs/...
  reference/private/...
  jobs/
    submission_train/{out/,receipt.json,stdout.log,stderr.log,output_manifest.json}
    submission_predict_0/...
    submission_evaluate_0/...
    submission_predict_1/...
    submission_evaluate_1/...
  job_inputs/...
  submission_predictions_0/predictions.json
  submission_predictions_1/predictions.json
  submission_independent_metrics.json
  submission_evaluation_binding.json
  stages/pilot_review.json
  stages/evidence_score.json
  agent_calls/...
  validity_receipt.json
  score.json
```

`score.json` 是最终成绩入口；`submission_independent_metrics.json` 是原始任务指标；`validity_receipt.json` 说明方法门槛；`submission_evaluation_binding.json` 绑定本次代码与产物。它们应一起解读。作业 receipt 记录状态、实际镜像 ID、预算、时间与挂载信息，日志保存执行细节。

完整评测目录含私有真值和审查上下文，应保留在评测方。若需要向参赛者反馈，按发布政策选取成绩摘要；不要将整个目录直接公开。也不要把隐藏评测明细回传给同一答题循环继续调参。

评测成功后的 `state.json` 有 `status=evaluated`、task_id、score。若失败，已有输出目录会尽量保存错误状态和 `formal_model_score=null`；没有有效 `score.json` 就不能声称获得正式分数。

## E. 演示产物

`rsi-atlas demo --out runs/demo-001` 生成：输入 task、公开 public_bundle、示范 submission、evaluation/jobs、两个负例结果、demo_binding、demo_score，以及三个带 `-demo` 后缀的 ZIP。

演示故意没有 `release_manifest.json`、正式有效性回执和正式 `score.json`，避免与验收通过的真实题混淆。`demo_score.json.total=75` 只展示算分方式，`formal_model_score=null`。

`validation/demo/` 是此次实际运行保留的样例；里面的绝对路径和耗时代表验证机器当时的记录，不是其他机器应复制粘贴的配置。重跑命令会在你的指定目录生成自己的记录。

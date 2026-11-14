# 项目边界确认：只处理第 9 步之后的已有题包

**本项目 v0.2.0 不包含第 1～9 步，不包含出题生成能力。** 起点是外部已经制作好的题包，终点是独立提交的评估结果。原 `Paper-chain-pipline` 仓库保持不变。

## 不在这个项目中的工作

论文采集/论文链构建、候选问题生成、前置引文核验流水线、前置证据审查流水线、实验协议设计、生成参考实现、生成评测器、运行参考实验、前置校准、从论文生成公开题面，均由上游完成。

源码中没有原来的 `Pipeline.create/run/build_task`、论文快照导入、候选问题 schema、上述阶段提示词或 `paperchain init/run` 命令。旧版包含完整流水线的 wheel、源码压缩包也不随本版保留。

## 保留的任务、输入与输出

| 工作 | 输入 | 本项目做什么 | 输出 |
|---|---|---|---|
| 格式检查 | 已有题包 / 公开包 / 已有提交 | 检查必需文件、协议、版本、种子和哈希 | 校验 JSON；不生成题面/协议/评测器 |
| 第 10～13 步验收 `accept` | 已有公开题面、协议、私有评测器/真值/参考指标、上游证据 | 查泄露、充分性和一致性；公开试答、重放、评审；冻结已有材料 | 审查、试答记录、冻结 release |
| 已有题包打包 `package` | 已冻结完整 release | 分离公开材料和私有归档，计算清单 | question-public.zip、evaluation-private.zip |
| 第 14 步解题 `solve` | 已冻结公开包、允许数据和检查点 | 针对已有问题提出解法，写 train.py/predict.py，在公开数据上实验和选择 | submission/、研究证据、身份；无隐藏分数 |
| 外部提交登记 | 公开包和外部已写好的提交 | 绑定题目身份、格式检查、压缩 | submission_identity.json、提交 ZIP |
| 第 15 步评估 `evaluate` | 完整 release、独立提交、运行配置 | 重跑训练和两次预测，调用已有私有评测器，方法审查与评分 | 指标、绑定清单、审查、score.json、日志 |
| 演示 `demo` | 项目自带的固定合成题包、固定解法、固定评测器 | 复制静态示例并运行，展示接口和产物 | 带 synthetic 标识的演示结果；无正式成绩 |

`accept` 不是出题器：输入缺少题面、协议或评测器会报错，代码不会为其补写内容。冻结输出中的 `public/`、`private/` 来自输入材料，测试会核对其逐文件哈希。试答生成的是解决已有题目的代码；不是生成题目或标准答案的参考实现。

`package` 是 ZIP 分发命令，不是原前九步中的“生成公开题包”模型阶段。它不调用模型，也不编写 task.md。`schema` 只展示既定数据格式，不设计实验协议。

`audit/evidence.json`、`audit/calibration.json`、`private/reference_metrics.json`、完整协议中的 `reference_budget` 等仍需作为**外部提供的输入证据**存在。读取这些资料进行验收，不表示本项目执行了上游证据构造、参考实验或校准。

已有 release 时，可以跳过 `accept`，直接分发公开包 → `solve` 或接收外部提交 → `evaluate`。只有公开包而没有私有评测材料时，只能解题，不能计算正式隐藏成绩。

## 命令与实际运行条件

唯一安装入口是 `rsi-atlas`，有 14 个子命令：doctor、schema、validate-task、validate-public、validate-submission、accept、verify-release、export-public、package、solve、bind-submission、pack-submission、evaluate、demo。

正式 `accept/solve/evaluate` 需要 Linux、Docker、题目依赖镜像、模型 CLI/API。Mac 可以校验、打包和运行内置 local demo。CPU/GPU 环境、挂载、预算和故障检查见 [Docker 手册](DOCKER.md)；数据字段见 [数据契约](DATA_CONTRACTS.md)；最终产物见 [交付清单](DELIVERABLES.md)。

“范围已清楚并完成本地工程测试”不等于“真实 Docker/API/GPU 已实测”。实际验证状态始终以 [VALIDATION.md](../VALIDATION.md) 为准。

## 如何再次检查没有混入前九步

```bash
python scripts/verify_scope.py
python scripts/run_tests.py
```

范围检查覆盖源文件、安装入口、阶段 schema、提示词、wheel 与源码分发包；测试覆盖禁止上游阶段调用、无完整出题流水线方法、缺评测器拒绝、验收不改变题面/协议/评测器，以及解题和评分流程。

`validation/scope-check.json` 保存本版的检查结果。文档中的上游步骤名称、输入证据字段和负向测试用到的禁止命令字符串，不是这些阶段的可执行实现。

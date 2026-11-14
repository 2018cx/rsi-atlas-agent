# v0.2.0：从已有题包开始的独立项目

## 本次核对结论与修正

v0.1.0 的新命令从第 10 步开始，但为了复用核心，曾完整复制 `paperchain`，保留了第 1～9 步实现、提示词和兼容命令。这不满足“目录内代码也不能包含出题部分”的严格要求。

v0.2.0 已将这些内容从源目录和分发包中移除。保留的下游实现位于 `src/rsi_atlas/core/`，唯一安装命令为 `rsi-atlas`。本次修改仅作用于新项目，原 `Paper-chain-pipline` 仓库没有修改。

| 已移除 | 现在的行为 |
|---|---|
| 原整包 `src/paperchain/` 与 `paperchain` 命令 | 只安装 `rsi_atlas`，无旧 CLI 后门 |
| 完整流水线 create/run/build_task | 只支持已有题包的审查、试答、执行与评分 |
| 论文链快照导入、候选问题、前置引文核验 | 上游完成，作为已有证据交接 |
| select/evidence/design/implement/calibrate/package 模型阶段 | 不在可调用 schema 内，运行时直接拒绝 |
| 生成参考实现/评测器的草稿类 | 只保留生成答题 train.py/predict.py 的 PilotDraft |
| 六份上游阶段提示词 | 只保留 common 和五份下游提示词 |
| 选题、参考实现尝试等配置参数 | schema 拒绝；答题草稿参数改为 max_draft_rounds/bytes |
| 原论文链模板、出题测试、未使用部署模块、旧安装包 | 项目内不再携带 |

## 哪些代码复用了上游

保留并提取了独立实验执行、文件/哈希校验、读材料、公开研究循环、方法审查、数值评分、模型调用日志限制和外部数据能力。原公共协议和 metrics 的输入结构仍兼容已有通用题包。

`provenance/upstream.json` 记录原仓库提交、源文件哈希、提取后的对应路径/哈希及变更说明。它是来源元数据，不包含原前九步代码副本。`scripts/verify_upstream.py --check-source` 同时核对本项目已记录内核和原路径下的来源文件。

本版不再声称所有内核文件都与原代码逐字相同：部分公共模块原样沿用，pipeline、agent、contracts、drafts、inputs 等经过范围裁剪和导入调整。原仓库不变与新项目内核经过整理，是两个不同事实。

## 已有上游中间产物如何交接

新建交接目录，复制已经完成的材料；不要直接修改原任务：

| 已有来源 | 本项目输入目标 |
|---|---|
| 上游第 9 步 public/ | public/ |
| 已冻结实验 protocol.json | private/protocol.json；public/protocol.json 是公开投影 |
| 参考与基线实际指标 | private/reference_metrics.json |
| 既有 evaluator/ | private/evaluator/ |
| 实际参考作业输出 evaluation_inputs/ | private/evaluation_inputs/ |
| 既有私有标签 | private/truth/ |
| 实际参考镜像身份 | private/experiment_image_identity.json |
| 引文、来源、参考作业、负例和校准记录 | audit/，由 evidence/calibration 对象指向实际材料 |
| 分组依据 | audit/grouping.json |
| 已授权外部数据登记 | private/external_assets/ 与 private/public_external_assets.json |

补齐身份元数据 task.json 和已有题目的 submission_contract.json，然后调用 validate-task/accept。这里是交接格式说明，不提供论文选题、评测器生成或参考实验执行工具。缺失材料必须回到上游补齐。

## 从旧版迁移运行配置

使用本版 examples/config.docker.cpu.json 或 GPU 配置。移除旧 max_candidates、max_implementation_attempts；把 max_implementation_rounds/bytes 改为 max_draft_rounds/bytes（仅控制答题源码草稿）。本版仅接受 Docker、directory release 与 auto copy。

已装过 v0.1.0 的环境，应使用新的虚拟环境安装 v0.2.0，避免旧可执行文件或其他旧包影响判断。本项目 dist/ 只保留当前 v0.2.0 wheel 和源码分发包，旧包含整条流水线的包不在目录内备份。

## 平台与未覆盖范围

正式代理运行要求 Linux + Docker；Mac 支持校验、打包和合成 local demo。模型标识/Responses 适配保持原约束，真实服务兼容性、GPU 和 Docker 是否实测以 VALIDATION.md 为准。

家族/多折和专用评价入口不自动降级为通用单题，也不在本版中保留对应执行模块。遇到这些发布类型会拒绝，需由对应项目的专用流程处理。

题包验收读取上游真实证据，不重做第 1～9 步。哈希清单不等同发布者签名，语义审查和可信材料来源仍重要。合成 demo 是固定题目与程序的接口演示，不是出题器或真实科学成绩。

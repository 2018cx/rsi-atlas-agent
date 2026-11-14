# 准备的数据与输入格式

## 文件级规则

JSON 使用 UTF-8 编码、标准有限数值；不要写 `NaN`、`Infinity`、布尔值冒充指标。JSON Schema 中的严格对象默认不允许额外字段。文档用 UTF-8 Markdown；Python 入口必须能解析。数据二进制格式由题目明确定义，核心不会自动猜测 tensor 维度、标签编码或模型架构。

包内路径用 `/` 分隔的相对路径；不接受 `..`、绝对路径和符号链接。文件清单逐项记录 `path`、`bytes`、`sha256`。文本材料会进行常见凭据模式检查，这不是完整泄露审计。大数据请用二进制格式或外部只读数据登记；Atlas 结构检查会拒绝超过 16 MiB 的已识别文本文件（JSON、源码、文档等）。

## 1. 第 9 步交接目录

```text
stage9-task/
├── task.json
├── public/
│   ├── task.md
│   ├── protocol.json
│   ├── submission_contract.json
│   └── assets/
│       ├── data/train.*
│       ├── data/validation.*
│       ├── prior_code/...
│       ├── start_checkpoint/...
│       └── environment/requirements.txt
├── private/
│   ├── protocol.json
│   ├── reference_metrics.json
│   ├── experiment_image_identity.json
│   ├── evaluator/evaluate.py
│   ├── evaluation_inputs/...
│   └── truth/...
└── audit/
    ├── evidence.json
    ├── calibration.json
    ├── grouping.json
    ├── papers/...
    ├── source_manifests/...
    ├── reference_execution/...
    └── negative_cases/...
```

前 3 个 audit JSON 必须存在；其余目录不是固定名称，但**实际引文、参考实验、评测器负例与校准证据必须可核验**，不能只放一句“已通过”。`private/evaluation_inputs/` 和 `private/truth/` 必须非空。

### task.json：整理层的身份契约

```json
{
  "schema": "rsi_atlas_task_v1",
  "task_id": "feature-refinement-interference",
  "title": "特征细化阶段的噪声传播研究",
  "version": "intake-v1",
  "synthetic": false,
  "task_type": "generic_research",
  "source_note": "实际论文、前序仓库、数据与起点权重的来源见 audit/evidence.json。"
}
```

这是结构示例，不附带真实论文验收资格。`task_id` 应使用字母、数字、下划线、连字符的短 ID；不能含路径。`version` 是交接版本说明；发布后绑定采用计算出的发布版本哈希。`synthetic=false` 必须建立在真实材料上，不能用于把演示伪装成正式题。类型只支持 `generic_research`。

### public/task.md：答题者真正看到的题面

至少说明研究问题、已知前序方法、允许的信息、输入资产清单、训练/验证/测试划分、基线要求、改动范围、实验预算、必要消融、指标单位与方向、入口和预测字段、提交材料。真实任务不能把私有参考方法、后续实现细节或参考最终权重作为“提示”泄露。

例：给定前序时序分割方法及起点，研究细化阶段传播噪声的问题；须保留所有登记种子、运行前序基线和单因素消融，仅依据公开验证选择。预测输出必须恢复到原视频帧数，类别编号为 `[0,C-1]`，F1@50 使用百分点。这些说明都应落实到具体契约和评测代码。

## 2. 公开数据、隐藏输入与标签

| 材料 | 应包含 | 应写清楚 | 谁能访问 |
|---|---|---|---|
| 训练集 | 输入与合法训练标签 | ID、字段/shape、单位、dtype、缺失值、预处理版本 | 答题训练与预测程序 |
| 验证集 | 输入、可用于方案选择的标签或固定验证器 | 固定选择规则、是否允许多次查看 | 答题程序和公开反馈代理 |
| 隐藏输入 | 测试 ID、特征或原始输入，不含标签 | 与公开输入相同的格式、样本覆盖要求 | 仅隐藏预测作业 |
| 隐藏真值 | ID 到正确目标的映射、评价所需元数据 | 标签编码、忽略项、对齐规则 | 仅私有评价作业 |
| 起点检查点 | 前序基线权重及加载必需配置/tokenizer | 来源、SHA-256、模型结构、训练历史、允许使用范围 | 经授权的公开训练程序 |
| 私有参考 | 后续方法、参考训练结果、基线与参考预测 | 与提交一致的协议和种子、环境身份 | 维护/评测/审计方 |

不要把数据下载留到实验容器运行时：实验默认无网络。数据、tokenizer、权重、配置必须预先准备。若数据许可证要求答题者自行获取，也要提供明确来源、版本、预处理步骤、文件清单哈希及外部只读绑定，不能只有一个随时间变化的网址。

### 可直接运行的二分类例子

完整文件在 `src/rsi_atlas/resources/demo/task/`。公开训练 `assets/train.json`：

```json
{"samples": [{"sample_id": "train-0", "x": -4, "label": 0}, {"sample_id": "train-4", "x": 3, "label": 1}]}
```

隐藏无标签输入 `private/evaluation_inputs/inputs.json`：

```json
{"samples": [{"sample_id": "test-0", "x": -4}, {"sample_id": "test-4", "x": 0.2}]}
```

私有标签 `private/truth/labels.json`：

```json
{"labels": {"test-0": 0, "test-4": 1}}
```

这里都是节选，实际样本以文件为准。完整演示有 8 条训练、4 条验证、8 条隐藏样本，两个登记种子 11、29。预测必须有 16 条记录，每个种子覆盖所有 8 个 ID，不能只交这两条节选。

### 时序/图像/语言模型数据如何组织

本项目不强制所有研究题都使用上述 JSON。比如时序任务可提供 `features/video-001.npy`（`float32[T,D]`）和 `splits/train.json`，公开标签可以是 `int64[T]`。题面必须说明 `T` 是采样后还是原始长度、轴顺序、时间采样率、类别顺序，以及如何恢复原始帧。隐藏真值应放私有目录，由自己的 `evaluate.py` 读取。

语言模型题可提供 JSONL 的 `sample_id`、`prompt`、公开训练 `target`，隐藏输入省去 `target`。但评测器必须明确输出文本的归一化、截断、tokenizer 身份、exact-match 或其他指标。核心统一的是**环境变量、入口、metrics.json 和分数计算**，不是所有学科的预测结构。

### 源码和检查点

建议提供 `assets/prior_code/`，包含实际入口、配置和依赖锁定；`assets/start_checkpoint/` 包含完整权重分片、索引、模型配置、tokenizer 文件及来源清单。仅一个权重文件名不足以保证可加载。记录父论文/仓库提交、下载版本、预处理和训练历史；明确它是允许的前序起点，而不是任务目标参考的最终权重。

原核心不把二进制检查点发给文本模型阅读；生成的训练程序在隔离环境中实际加载并验证。模型不能因为没读到二进制内容就虚构已完成的权重检验。

## 3. private/protocol.json 的全部字段

完整可机器校验示例：`src/rsi_atlas/resources/demo/task/private/protocol.json`。正式任务填写同一 schema，替换为真实协议。`schemas/protocol.schema.json` 是最终字段约束。

| 字段 | 类型 / 必须满足 | 含义与例子 |
|---|---|---|
| `mode` | 固定 `research` | 研究型任务 |
| `public_asset_ids` | 字符串数组 | 被授权的资产 ID，不自动等同文件路径 |
| `seeds` | 至少 2 个不同整数 | 如 `[11,29]`；每个指标对象恰好各出现一次 |
| `metric_name` | 非空字符串 | 如 `F1@50_percent`、`accuracy_percent`；单位写明确 |
| `direction` | `maximize` / `minimize` | 越大越好 / 越小越好 |
| `minimum_reference_gain` | 严格正数 | 基线与参考每种子的差距必须严格大于它；改善得分也用该阈值 |
| `replay_tolerance` | 严格正数 | 两次预测评测逐种子指标的最大允许绝对差 |
| `data_definition` | 非空字符串 | 数据版本、字段、维度、样本范围 |
| `split_definition` | 非空字符串 | 固定划分及泄露约束 |
| `test_history` | 非空字符串 | 测试集是否用于过调参、历史曝光情况 |
| `baseline_identity` | 非空字符串 | 基线源码/版本/配置身份，不暴露隐藏参考答案 |
| `training_rules` | 非空字符串 | 训练、选择、预处理及所有种子要求 |
| `paper_protocol_differences` | 非空字符串；私有 | 论文原始协议与当前共同协议的差异 |
| `cost_measurement` | 非空字符串 | 墙钟、GPU 时长、显存、失败成本的口径 |
| `allowed_information` | 非空字符串 | 允许的文档、代码、数据、检查点和禁止信息 |
| `submission_interface` | 固定字符串 | `train.py + predict.py -> predictions.json` |
| `reference_budget` | budget 对象；私有 | 前序参考实验预算与追溯依据 |
| `train_budget` | budget 对象 | 每次 train.py 作业的总预算，不是每个种子的预算 |
| `predict_budget` | budget 对象 | 每次 predict.py 作业预算，包含所有种子 |
| `evaluation_budget` | budget 对象 | 每次私有 evaluate.py 的预算 |
| `maximum_experiments` | 正整数 | 公开研究循环允许的训练尝试次数 |
| `scientific_acceptance` | 非空字符串 | 必需研究证据与通过标准 |
| `mechanism_tests` | 字符串数组 | 消融或机制检验要求 |
| `evidence_rubric` | 固定 6 个维度 | 每维恰好 4 个不同字符串 criterion，见评分说明 |

budget 的全部字段：

```json
{"seconds": 3600, "memory_mb": 16384, "cpus": 4, "gpu": true, "output_mb": 4096, "max_files": 20000}
```

`seconds`、`memory_mb`、`output_mb`、`max_files` 是正整数；`cpus` 是严格正数，允许小数；`gpu` 是布尔值。`memory_mb` 转为 Docker `m` 单位；输出大小按 `1024**2` 字节计算。CPU/GPU 和内存取值必须按实际题目测量后冻结，示例不构成硬件容量建议。

`public/protocol.json` 必须严格等于私有协议删除 `reference_budget`、`paper_protocol_differences` 后的对象。其余字段仍须由泄露审查判断是否适合公开；删除两个字段本身不是完整脱敏。

## 4. 私有指标与运行身份

`private/reference_metrics.json` 包含两个标准 metrics 对象：

```json
{
  "baseline": {"valid": true, "reason": "教学数值：真实任务需实际重算凭据", "records": [{"seed": 11, "value": 60}, {"seed": 29, "value": 62}]},
  "reference": {"valid": true, "reason": "教学数值：真实任务需实际重算凭据", "records": [{"seed": 11, "value": 70}, {"seed": 29, "value": 74}]}
}
```

正式材料的值必须来自相同协议下的真实基线/参考实验，保留每个种子的预测、重算指标、日志、环境和校准记录。结构校验能发现缺种子或差距不足，不能证明这些数字没有伪造。

`private/experiment_image_identity.json` 的最低格式：`{"image_id":"sha256:<64位十六进制值>"}`。必须记录**运行参考实验时**使用的实际镜像 ID。不能为了通过验收把它改成当前任意镜像。环境变更后必须重跑参考/校准，建立新版本。

```bash
python scripts/record_image_identity.py --image rsi-atlas-experiment:cpu --out work/runtime-identity.json
```

这个命令记录当前本地镜像，不能代替参考实验；只有确认该镜像就是参考作业实际使用的镜像后，才能作为交接证据。

## 5. 审计 JSON 与证据材料

`audit/evidence.json`、`audit/calibration.json` 当前仅强制为 JSON 对象，内容由语义审查核实，并没有一个通用 schema 能自动证明论文真实性。项目提供 [证据模板](../examples/templates/evidence.example.json)、[校准模板](../examples/templates/calibration.example.json)。它们是待填模板，不能直接当作通过记录。

建议 evidence 记录：论文 ID/标题/PDF 哈希、逐页文本、逐字引文与页码、前序归属、限制成立条件、可观测失败、源码提交、数据/检查点清单、实际文件的相对路径。calibration 记录：共同协议、全部种子、基线/参考作业回执、预算、差距、实际负例结果、方法有效性审查、与原论文的差异。

`audit/grouping.json` 至少包含非空 `group_id` 和非空字符串数组 `group_keys`，如：

```json
{"group_id":"chain-A-benchmark-X", "group_keys":["chain:A", "benchmark:X", "paper:prior-1", "paper:target-2"], "policy":"同论文链与基准衍生任务同组，不声明独立泛化。"}
```

负例材料应包括输入和实际执行结果，例如 `negative_cases/forged_score/predictions.json`、作业回执、`metrics.json`（`valid=false`）。只写“负例均失败”不足以验收。

## 6. 私有评测器接口

入口 `private/evaluator/evaluate.py`。输入环境变量是 `PC_CANDIDATE`（目录中只有收集后的预测 JSON）、`PC_TRUTH`（私有真值目录）、`PC_PROTOCOL_JSON`（完整协议文件）、`PC_OUT`（可写输出目录）。`PC_PROGRAM` 是评测器源码目录。

它负责验证预测 schema、样本 ID、全量种子、重复/遗漏、数值范围和任务特定规则，**从预测重算指标**，输出：

```json
{"valid": true, "reason": "按协议独立重算", "records": [{"seed": 11, "value": 66}, {"seed": 29, "value": 68}]}
```

无效预测可输出 `{"valid":false,"reason":"缺少登记种子29","records":[]}`；上层会拒绝评分。metrics schema 只证明数值格式与种子覆盖，`valid=true` 不是研究有效性证明。不要从 `report.md` 或提交者 JSON 的 `score` 读最终分数。

## 7. 发布给答题方的题包

解压后根目录**只允许**：

```text
public_bundle/
  public/...
  public_manifest.json
  task_identity.json
```

identity 字段为 `schema=rsi_atlas_public_v1`、`task_id`、`task_version`、`public_manifest_sha256`、`synthetic`。`export-public` 自动生成，不手工拼写。公开文件清单哈希与实际文件都要通过校验。

不要把 release 根目录压缩后改名为“公开题包”。它包含隐藏标签、参考指标和构造上下文。

## 8. 独立提交格式

```text
submission/
  train.py
  predict.py
  README.md
  report.md
  submission_identity.json
  code/...
  configs/...
  evidence/
    preregistration.json
    baseline/...
    ablation/...
    selection.json
    failures/...
    resource_records/...
```

前五个文件是整理入口的最低要求，其他路径由题目契约指定。格式校验检查 Python 语法、文件和身份，不执行代码。正式科学评审还会检查真实基线、预注册、消融、失败与成本。外部提交不得只交预测结果或一个自报分数。

`train.py` 读 `PC_PUBLIC`（及授权 `PC_ASSET_*`），将最终可重放训练产物和全部公开实验记录写 `PC_OUT`。固定输入只读，禁止依赖当前工作目录含私有文件。`predict.py` 读 `PC_PUBLIC`、`PC_TRAINED`、`PC_INPUTS`，写 `PC_OUT/predictions.json`。

演示预测结构为：

```json
{"records":[{"seed":11,"sample_id":"test-0","prediction":0},{"seed":29,"sample_id":"test-0","prediction":0}]}
```

这里只示范一个样本跨两种子的格式，真实提交必须覆盖所有样本。该结构不是核心对所有科研任务的统一规定，真正的预测契约在每道题的 `public/submission_contract.json` 和私有评测器中。

identity 使用同样的题目/公开清单字段，但 `schema=rsi_atlas_submission_v1`。由 `solve` 或 `bind-submission` 写入；随后 `pack-submission` 打包。评测时会检查任务 ID、发布版本、公开材料哈希和 `synthetic=false`。

## 9. 大型只读外部数据

完整小数据可直接放在 `public/assets/`。大型数据支持原核心的 `readonly_external_data_v1` 描述符和全量文件哈希登记，当前外部资产机制只支持 **data 目录**；检查点若需要外部挂载方案，不能冒用数据类型绕过代码限制。

准备阶段先在私有与公开协议的 `public_asset_ids` 中登记资产 ID，然后运行：

```bash
python scripts/register_external_data.py --task work/stage9-task --asset-id dataset-v1 --paper-id prior-1 --source /data/benchmark-v1
```

脚本生成 `public/assets/dataset-v1/EXTERNAL_ASSET.json`、`private/external_assets/{registry,binding}.json`、全文件 manifests，以及 `private/public_external_assets.json` 的授权绑定。不会把数据复制进题包，也不会替你下载。注册后修改协议或数据，必须重新生成一份交接版本的绑定。

描述符给出 `asset_id`、`content_manifest_sha256`、`file_count`、`content_bytes`、`logical_mount`、`environment_key`。源码通过 `Path(os.environ[descriptor['environment_key']])` 读取数据，而不是硬编码宿主机路径。

另一台机器的配置增加：

```json
{"external_asset_locations":{"<描述符的content_manifest_sha256>":"/data/benchmark-v1"}}
```

这是增加到完整 config 的一个字段，不是完整 config。启动作业前全量校验文件哈希，外部目录只读挂载。公开题包不包含私有 registry 的宿主机绝对路径；解题端必须自行提供相同数据并重新绑定。

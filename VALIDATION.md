# v0.2.0 范围与实际验证记录

日期：2026-11-14。验证环境：macOS arm64、Python 3.12.13。本版是第 10～15 步专用项目，旧版包含前九步实现的整包和旧安装产物已经移除。

## 已执行的检查

| 检查 | 结果 | 记录 |
|---|---|---|
| 下游测试套件 | 53 项：45 通过、8 项 Linux 日志捕获测试因平台跳过；0 失败 | validation/tests.log |
| 范围核验 | 仅 5 个下游模型阶段、6 份提示词、14 个子命令；无原完整流水线方法或旧 CLI；检查源码、wheel 和源码分发包 | validation/scope-check.json |
| 已有题包不被重新生成 | 验收后 public/private 与输入逐文件相同；缺少评测器直接拒绝；上游阶段请求在创建运行目录前拒绝 | tests/test_scope.py |
| 完整流程模拟编排 | accept → export-public → solve → evaluate → package，隔离输入/身份和失败阻断通过 | tests/test_atlas.py；模型与容器用测试替身 |
| 数值评分 | 76.5 教学例、正负方向、参考阈值、种子、重放所用数值校验、固定任务集合汇总 | tests/test_scoring.py |
| 公开上下文与源码草稿 | 私有历史不流入公开调用、分轮源码与证据保留、越界路径拒绝 | tests/test_context_recovery.py、test_incremental_pilot.py |
| local demo | 固定合成题的真实训练、两次预测、独立评价与两个负例；demo_score=75；formal_model_score=null | validation/demo/ |
| 独立安装 | 安装 v0.2.0 wheel 后在源码目录之外运行 CLI/demo，确认旧 paperchain 包与命令不存在 | validation/wheel-smoke.json |
| 来源核验 | 14 个下游内核文件按提取记录核验；原仓库 54 个来源文件哈希不变 | validation/upstream-check.json |

本版测试数量不再沿用 v0.1.0 的 130 项：包含出题、前置校准、论文链导入与不再提供模块的测试已经移除，保留并补充下游任务所需验证。Linux 日志捕获相关的 8 项在 Linux 会运行，不以模拟预分配替代。

## 仍未进行的实际运行

本机 Docker daemon 未启动，因此未构建/启动真实实验与模型镜像；没有向模型服务发送实际请求，没有 NVIDIA GPU/真实论文训练实测。正式 accept/solve/evaluate 需要在 Linux + Docker + 可用模型服务上，用外部完成的真实题包执行。

边界、接口、代码与本地演示已验证，并不表示任意真实题包已经通过科学验收。新的下游提示词也没有被宣称经过真实科研质量验证。

## 复核命令

```bash
python scripts/verify_scope.py
python scripts/run_tests.py
python scripts/verify_upstream.py --check-source
rsi-atlas doctor --config examples/config.docker.cpu.json
rsi-atlas demo --out runs/new-demo
```

构建使用 requirements-build.lock.txt，运行依赖使用 requirements.lock.txt。源码与分发包只包含本版下游实现；原文件来源记录不等于在新项目保留其完整代码。日志中的临时路径属于验证机器当次环境，不是用户必须使用的路径。

# Docker 环境、安装与运行题包

## 先区分三种进程

| 进程 | 在哪里运行 | 需要什么 | 是否访问网络 |
|---|---|---|---|
| 编排器与维护/评分模型 CLI | Linux 宿主机 | Python≥3.11、本项目、宿主机 Codex CLI、Docker CLI、密钥 | 模型 CLI 需要提供方 API |
| 公开答题模型 CLI | `pilot_codex_image` 容器 | Node + 固定版本 Codex CLI，读取受控文本输入 | 需要 API；当前代码没有网络域名白名单 |
| train / predict / evaluate | `experiment_image` 容器 | `python` 命令、题目依赖、CPU 或 CUDA | **`--network=none`**，运行时不能 pip install、下载模型/数据 |

两个镜像不能互相替代。仅安装本项目的 `jsonschema` 不会安装论文实验依赖；仅能启动 Codex 镜像也不表示能训练模型。维护/评分审查走宿主机 CLI，因此宿主机也必须安装兼容的 Codex，不能只构建模型容器。

## 宿主机和资源准备

正式流程使用 Linux 和支持 `os.posix_fallocate` 的 Python/文件系统。模型日志每次调用会预分配两个流的空间，原核心默认总计预分配约 64 MiB，写入合并上限约 32 MiB；`agent_log_reserve_bytes` 可再保留磁盘余量。不要将日志目录放在不支持该预分配的文件系统上。

本项目没有“一道题统一需要多少 GPU”的固定答案。应根据 `protocol.json` 的每次训练/预测/评价 budget，加上模型容器固定的 4 GiB 内存和 2 CPU、编排器、数据和日志空间安排资源。检查点会产生多个版本/实验副本，提前估算保留所有轮次和重放产物的空间。示例任务 CPU 足够。

macOS 可以运行 local demo、包校验、打包和测试；运行 Docker demo 要先启动 Docker Desktop 或你的 Colima 实例。**即使 Mac 上 Docker 已启动，正式代理流程仍需在 Linux 系统内运行**，因为宿主编排器的日志捕获依赖 Linux。建议将整个项目及运行目录放到 Linux 主机或 Linux VM 内，并在同一系统中安装 Docker；不要把改写日志模块或关闭隔离当作安装步骤。

GPU 环境需 Linux NVIDIA 驱动及 Docker 对 NVIDIA GPU 的支持；容器中的 CUDA 用户态环境与宿主驱动要兼容。驱动、GPU 型号/显存、CUDA/PyTorch 版本和实际测试结果需写入任务环境证据。Mac 的 Apple GPU 不是这里的 CUDA 设备。

## 安装项目与模型 CLI

以下安装在 Linux 项目根目录；Python 解释器实际名称依机器而定，先确认 `python3 --version` ≥3.11。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock.txt
python -m pip install --no-deps .
docker version
docker info
```

宿主机 Node/npm 需要能安装固定的原模板 CLI 版本：

```bash
node --version
npm install -g @openai/codex@0.162.1
codex --version
```

若不能做全局安装，可安装到自有前缀并把实际可执行路径写到完整 config 的 `codex_command`。该字段是 argv 数组，不是 shell 命令字符串，例如 `["/opt/research/bin/codex"]`。仓库保留的是原模板版本 `0.162.1`，此次没有进行提供方联通或 CLI 实参兼容性验证；需要实际环境验证通过后冻结，不能据此假定任何最新版 CLI 都可直接替换。

配置默认读取 `COMMONSTACK_API_KEY` 环境变量；通过你现有的安全环境变量管理方式设置。不要写入题包、源码、config、Dockerfile、报告或镜像层。`doctor` 只返回“是否存在”，不会输出密钥，也不会发起模型请求。

## 构建 CPU 实验镜像与模型镜像

```bash
docker build -f containers/Dockerfile.experiment.cpu -t rsi-atlas-experiment:cpu .
docker build -f containers/Dockerfile.agent --build-arg CODEX_VERSION=0.162.1 -t rsi-atlas-agent:0.162.1 .
docker run --rm --network=none --entrypoint python rsi-atlas-experiment:cpu --version
docker run --rm --entrypoint codex rsi-atlas-agent:0.162.1 --version
rsi-atlas doctor --config examples/config.docker.cpu.json
rsi-atlas demo --runner docker --image rsi-atlas-experiment:cpu --out runs/docker-demo-001
```

CPU 镜像基于 `python:3.11-slim-bookworm`，只带 Python 标准库，足够运行随包小例子。真实论文题需要编辑本项目中的新实验 Dockerfile，在**构建阶段**安装经过验证的依赖，并保证 `--user=65534:65534` 时能读取和加载。编排器和 `jsonschema` 不需要安装在实验镜像中。

Dockerfile 的 base tag 可能随时间变化；构建后实际 `.Id` 才是运行器绑定的本地镜像身份。生产记录还应包含 Dockerfile、完整依赖、base digest、镜像架构。镜像不是本项目题包 ZIP 的一部分，要另行通过可信镜像仓库或 `docker save/load` 分发。

```bash
docker image inspect rsi-atlas-experiment:cpu
python scripts/record_image_identity.py --image rsi-atlas-experiment:cpu --out work/experiment_image_identity.json
docker save -o work/experiment-image.tar rsi-atlas-experiment:cpu
# 另一台相同架构的机器：
docker load -i work/experiment-image.tar
docker image inspect rsi-atlas-experiment:cpu --format '{{.Id}}'
```

入口不会隐式 pull 镜像。验收和正式评测要求实验镜像 ID 与参考实验记录相等；tag 相同、ID 不同仍会拒绝。不同 CPU 架构构建的镜像 ID 通常不同，不能把 Mac arm64 示例构建直接当成 Linux amd64 参考环境。

## GPU 实验镜像模板

`containers/Dockerfile.experiment.gpu` 是可替换起点，默认 base 为原有生态的 `pytorch/pytorch:2.2.0-cuda12.1-cudnn8-runtime`，额外依赖见 `containers/requirements.experiment.gpu.txt`。这是**未在本机验证的版本示例**，不是所有论文或 GPU 都适配的标准环境，也不是对当前驱动兼容矩阵的声明。请根据任务实际代码选择 CUDA/PyTorch/transformers 组合，锁定并实测；不能只换 `gpu=true` 就认为完成了 GPU 部署。

```bash
docker build -f containers/Dockerfile.experiment.gpu -t rsi-atlas-experiment:gpu .
docker run --rm --gpus device=0 --network=none --entrypoint python rsi-atlas-experiment:gpu -c 'import torch; print(torch.__version__, torch.version.cuda); assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0))'
rsi-atlas doctor --config examples/config.docker.gpu.json
```

还要用真实起点检查点和最小数据批次做离线加载/前向/训练烟测，并保存日志与环境记录。上面的命令只检测 CUDA 基本可用，不验证科学代码。

`gpu_device` 是要传给 Docker 的设备选择字符串，例如 `"0"`。是否为某次作业启用 GPU 来自该作业 budget 的 `gpu`，并不由 config 文件名决定；如果协议三类作业都 `gpu=false`，即使用 GPU 配置也不会传 `--gpus`。GPU 显存没有独立的代码配额，独占使用依赖外部调度。普通 `memory_mb` 限制容器系统内存，不等同 GPU 显存。

## 容器里具体能读写哪些路径

所有实验容器有 `/program`（只读源码）、`/out`（可写输出）、`/tmp`（256 MiB tmpfs）。额外输入如下：

| 作业 | 只读挂载 | 对应环境变量 | 要写的产物 |
|---|---|---|---|
| `train.py` | `/public`，可选授权外部数据 | `PC_PROGRAM`、`PC_PUBLIC`、`PC_OUT`、描述符声明的 `PC_ASSET_*` | 模型权重/状态、公开验证、基线/消融、成本与失败记录 |
| `predict.py` | `/public`、`/trained`、`/inputs`，授权外部数据 | 再加 `PC_TRAINED`、`PC_INPUTS` | `/out/predictions.json` |
| `evaluate.py` | `/candidate`、`/truth`、`/protocol.json` | `PC_CANDIDATE`、`PC_TRUTH`、`PC_PROTOCOL_JSON`、`PC_OUT` | `/out/metrics.json` |

注意：通用 train/predict 没有挂载私有 `/protocol.json`，应读取 `Path(PC_PUBLIC)/protocol.json`。评价程序不能访问提交完整目录，只得到经过收集的预测 JSON。源码中不要使用维护者的绝对路径，例如 `/Users/...` 或 `/data/private-labels`。

实验实际启动形态（由程序自动构造，不是让用户逐项手输）：

```text
docker run --rm
  --network=none --read-only --cap-drop=ALL
  --security-opt=no-new-privileges --pids-limit=128
  --memory=<memory_mb>m --memory-swap=<memory_mb>m --cpus=<cpus>
  --user=65534:65534 --tmpfs /tmp:rw,nosuid,size=256m
  --workdir /out --env HOME=/tmp --env PYTHONDONTWRITEBYTECODE=1
  [--gpus device=<gpu_device>]
  --mount type=bind,src=<program>,dst=/program,readonly
  --mount type=bind,src=<inputs>,dst=<logical_path>,readonly
  --mount type=bind,src=<job_out>,dst=/out
  [PC_* environment variables]
  --entrypoint python sha256:<pinned-image-id> /program/<entry.py>
```

代码必须把模型缓存、临时大文件安排在预算内的 `/out`；`HOME=/tmp`、256 MiB `/tmp` 不足以容纳大型模型下载或解压。离线 Hugging Face 资源需要提供完整本地路径；仅设置离线标志不会自动补齐缺失文件。

宿主输入目录应允许 UID/GID 65534 读取/遍历；输出目录由运行器创建并赋予可写权限。Docker Desktop 的共享路径必须覆盖项目、数据和输出。不要挂载 Docker socket 到研究程序；也不需要把整个宿主工作区映射进去。

## 配置文件全部必填字段

完整 CPU/GPU 样例在 `examples/config.docker.*.json`，不是只有镜像字段的小片段。

| 字段 | 作用 |
|---|---|
| `codex_command` | 宿主机维护/评分模型 CLI argv，例如 `["codex"]` |
| `model` | 原 schema 固定为 `openai/gpt-6-astra`，不能任意替换 |
| `base_url` | 原 Responses 提供方地址；示例保留原仓库配置 |
| `api_key_env` | 密钥环境变量名，实际值不在 JSON 中 |
| `agent_timeout_seconds` | 单次模型 CLI 超时时间 |
| `max_agent_calls` | 同一次工作根目录允许的模型调用数量 |
| `max_context_reads` | 每个阶段补读文本轮数 |
| `max_prompt_bytes` / `max_response_bytes` | 明确的上下文/响应字节上限，超限不静默截断 |
| `experiment_image` | 已存在本地的实验镜像；运行时解析实际 ID |
| `pilot_codex_image` | 公开答题模型 CLI 镜像 |
| `gpu_device` | Docker GPU 设备选择字符串 |
| `max_run_seconds` | 原代理阶段预算门槛；不应当作整个操作系统作业的硬总时限 |

整理入口额外约束 `execution_backend=docker`、`release_storage=directory`、`copy_policy=auto`。本版 schema 不接受其他执行后端和上游出题参数。可选 `max_draft_rounds`、`max_draft_bytes` 控制答题源码的分轮输出；`agent_log_reserve_bytes` 控制日志预留；`external_asset_locations` 按数据 manifest 哈希解析宿主路径。

单次公开训练、预测和评价的算力预算由题包协议控制；CLI/网络等待预算由 config 控制，二者不同。墙钟计量包括容器启动到退出，不是纯 GPU kernel 时间。实验输出/文件数和日志预算以约 200ms 轮询检查，可能短暂超限；它不是独占文件系统配额。失败作业的成本与日志也保留。

## 运行前检查和常见故障

`rsi-atlas doctor --config ...` 检查 Python、提示词、Linux 条件、Docker daemon、两个本地镜像、宿主 CLI 和密钥存在性。**它不消费 API 额度，不测模型实际可用性，不测 GPU，不验证论文。** `formal_prerequisites_present=true` 也只是前置条件齐备，不能代替真正的小任务验收。

| 报错/现象 | 检查与处理 |
|---|---|
| Docker socket 不存在 / cannot connect | 启动你已有的 Docker Desktop/Colima，或在 Linux 检查 daemon 服务和当前用户权限 |
| Experiment image unavailable | 显式构建或 load 镜像，确认 config 名称；入口不会自动下载 |
| image differs from reference | 核对参考实验原始镜像，不要改 identity 伪装一致；环境改变则重新参考实验与校准 |
| Linux / posix_fallocate 提示 | 正式入口迁移到 Linux；Mac 上仅运行检查、打包和 demo |
| permission denied /program 或输入 | 确保非 root 用户可读文件且父目录可遍历；检查 Docker 共享路径 |
| ModuleNotFoundError | 在实验 Dockerfile 构建阶段安装依赖，重做环境身份与相关参考实验 |
| 找不到 checkpoint/tokenizer | 把完整允许资源预置到公开资产，代码显式使用本地路径，不能联网补下载 |
| OOM / CUDA OOM | 查看 receipt、stderr；系统内存和显存分别核验，不应无记录地放宽已冻结预算 |
| Output resource budget exhausted | 查看产物大小、文件数、日志；控制 checkpoint 保存策略，保留失败记录 |
| 模型服务拒绝或 CLI 参数不兼容 | 保存原失败，检查账户/服务/CLI 的真实兼容性；不会偷偷换模型继续评分 |
| Missing evidence / needs_revision | 补实际证据或修订题包后新开运行目录，不把伪造 `passed=true` 当解决方法 |

当前交付机器的 Docker daemon 未启动，因此两个 Dockerfile、容器演示、真实 API 和 GPU 路径均未实机验证。已验证的范围详见 `VALIDATION.md`。

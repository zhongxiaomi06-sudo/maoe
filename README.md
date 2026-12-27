# MAOE · 多项目协作与智能编排

在 DeepSeek Harness 原生网页内使用项目登记、研究、协作开发、审查和交付。主窗口看项目与版本，独立副本用于并行验证工具改动。

[安装与并行工作流](docs/parallel.md) · [接入项目](docs/项目接入与隔离.md) · [协作与授权](docs/projects.md) · [模型与语音](docs/speech.md) · [验证范围](specs/018-unified-maoe/validation.md)

> **029 宿主验证与受控恢复** · [工程接手与版本核对](HANDOFF.md) · [原版先验](specs/028-baseline-gate/quickstart.md) · [构建、诊断与重新规划](specs/029-host-recovery/quickstart.md) · [任务与未验项](specs/029-host-recovery/tasks.md)
>
> [多项目升级、路由和安全续作](specs/026-engine-readiness/quickstart.md) · [素材核验记录](specs/027-asset-references/validation.md) · [文档索引](docs/document-index.md) · [登记迁移](docs/registry-migration.md) · [可见性迁移](docs/visibility-migration.md)。安装代码不自动扩大登记或恢复工单。

## 本机启动

完成依赖安装后打开 [启动 MAOE.command](启动%20MAOE.command)，从原生侧栏进入「MAOE · 项目调度」。首次使用需在本机登记项目。仓库不会附带任何业务源、个人登录或历史队列。

已关联的项目可直接双击 [打开项目.command](打开项目.command)，按住 ⌘ 多选。每个窗口独立保存项目记录。参阅[模型关联、撤销和工单](docs/project-models.md)与[本轮验证](specs/020-project-models/validation.md)。

**工程交付**　在项目窗口点「MAOE · 项目调度」→「工程交付」，填写目标和允许处理的文件，核对预览后按单授权。主控强制每个项目关联独立 Git 和 GitHub 远端。缺少远端时创建私有空仓，源码不会自动上传。先核对[局部补丁、工程候选与平台验收](docs/project-acceptance.md)。另见[操作示例、回执与限制](docs/engineering-loop.md)和[工程闭环验证](specs/021-engineering-loop/validation.md)。

## 重新接手这个项目

| 想知道什么 | 直接打开 | 读完能判断什么 |
| --- | --- | --- |
| 最初想做什么 | [早期设计](docs/MAOE-ECC融合开发文档.md) → [0.2 实际保留和重写的部分](docs/architecture.md#从原型保留和重写了什么) | 哪些还停留在设想，哪些已经能运行 |
| AI 做出了什么 | [一份真实交付](docs/evidence/local/run-1595a4ec7e61429c842a7d7ef5bd1416/delivery.md) → [生成过程和用量](docs/validation.md#本地模型实测) | 在这道对账题上，本地模型算出了什么，花了多久 |
| 显示完成就能采用吗 | [90 次模拟任务的结果](docs/validation.md#离线受控矩阵) | 其中 81 次执行完成，72 次答案正确。不能据此评价云端模型 |
| 谁在给模型分工 | [分配规则与限制](docs/architecture.md#模型上下文和预算) | Python 按难度分配。网页 005 根据[同类任务的真实记录](docs/delivery.md#deepseek-harness-负责哪些工作)调整各阶段顺序 |
| 网页怎么演变的 | [002 旧方案](specs/002-personal-workspace/spec.md) → [003 本地工作区](docs/workspace.md) → [004 三方会审](docs/council.md) → [005 自动交付](docs/delivery.md) → [006 官方插件](docs/native.md) | 早期订单工作台已暂停。现在从自己的想法和正文出发 |

**还需要真人判断**　过一周再打开，能否直接找到上次采用的版本，说清当时的取舍，并从第二段继续？自动化测试已检查刷新和恢复。三方已经在两个合成任务上交叉审阅。跨周接手、真实项目效果和价格最优性仍未验证。

## 运行和开发

[架构与历史问题对照](docs/architecture.md) · [实测记录](docs/validation.md) · [研究依据](specs/001-rebuild-orchestration/research.md) · [命令速查](COMMANDS-QUICK-REF.md)

## 一分钟跑通

使用 Python 3.12+、uv 和本地 POSIX 文件系统。在仓库根目录执行以下命令。首次安装依赖需要访问软件包源或已有缓存。

```sh
uv sync --locked --extra dev
uv run maoe run demo
uv run maoe run orders --input examples/orders.json --json
```

样例有 4 笔交易。线上 1,299 分减 299 分，门店 880 分加 120 分，共 2,000 分。校验器检查输入，会计与分析节点分别算总额及分组，复核节点对账并交付 Markdown。打开命令输出中的 `delivery.md` 查看正文。全程无需密钥。

换数据时提供 UTF-8 JSON 数组，每行包含唯一的 `id`、渠道 `channel` 和整数分 `cents`，负数表示退款。文件上限 256 KiB，1 至 1,000 行。节点间数据还受上下文上限约束，较大样本可显式设置 `--context-bytes`。只使用合成或允许保存在本机的非敏感数据。

## 处理开放目标

在可信本机服务上关闭 Ollama 云功能并重启服务，使用已安装的文本模型。参见 [Ollama 本地模式](https://docs.ollama.com/faq)。MAOE 不启动服务、不下载模型、不读取 .env。默认连接 127.0.0.1 的 11434 端口。

```sh
uv run maoe run '为读书会写一份招募公告。分别起草活动安排和报名须知，再汇总为不超过 200 字的中文公告。时间为周六 14 点，地点为校图书馆。' --model qwen2.5:7b --json
```

规划者把目标拆为带角色和依赖的文本任务。执行者接收直接依赖的结果，评审者给出分数与反馈。可用 `--strong-model` 指定中高难度节点的模型，用 `--quality-model` 指定评审模型。只指定一个模型时，各角色共享同一模型。开放任务仍需人工判断事实与质量。Python CLI 未启用执行生成代码、发消息、访问付费模型或修改业务文件的能力。

## 暂停和恢复

以下片段自动读取刚创建的运行 ID，在另一个进程继续并核对产物。

```sh
id=$(uv run maoe run demo --stop-after 2 --json | uv run python -c 'import json, sys; print(json.load(sys.stdin)["task_id"])')
uv run maoe resume "$id"
uv run maoe inspect "$id" --json
```

默认保存在 `.maoe/runs/<运行 ID>/`。检查点含目标、原始输入、节点正文和事件，均为本地明文。也可通过 `--runs-dir` 指向专用目录，恢复和检查时使用同一目录。已结束的运行只读返回。检查点或产物损坏、模型调用未结算等情况会拒绝继续。请保留原目录用于排查。

## 比较策略

```sh
uv run maoe benchmark --profile all --strategy all --repeat 3
uv run pytest -q
```

`benchmark` 在同一引擎上比较三种调度与五档路由配置。替身运行包含正常账本及故障账本，积分与 token 为模拟值。报告记录真实墙时、逐样本答案、失败分支、评审、重试和升级。将命令打印的目录传给 `uv run python tools/verify_benchmark.py` 可独立复核。

已有本地模型时可另运行 `uv run maoe benchmark-local --model qwen2.5:7b`。加上 `--case asymmetric` 可验证两个渠道净额不同的第二道题。该命令实际推理，检查任务图、交付文件与用量，生成 `trial.json`。实测和限制见[运行记录](docs/validation.md)。

## 静态规划

```sh
uv run maoe plan '实现 Python 登录功能并通过测试' --json
```

`plan` 根据技能声明估计三档候选的预算与风险，输出可校验的预测锁。没有合规候选时返回空推荐和非零退出码。声明中的文件、Shell 和测试能力只用于规划，命令不会实际调用这些工具。

## 在 Python 中使用

```python
import asyncio
from pathlib import Path

from maoe.config import RunConfig
from maoe.orchestrator import MAOEEngine

async def main():
    engine = MAOEEngine(RunConfig(strategy="critical"), runs_dir=Path(".maoe/runs"))
    try:
        result = await engine.run("demo")
        if result.status != "completed":
            raise RuntimeError(result.error)
        print(result.output)
    finally:
        await engine.close()

asyncio.run(main())
```

库模式省略 `runs_dir` 时只在内存保留本次结果。测试可注入实现异步 `chat` 和 `close` 的可信客户端，返回逐请求 `LLMResponse`。注入代码与应用同权限。注入模式的未完成运行不能跨进程恢复。

旧版设计、源码讲解和路演材料仍保留作历史参考。0.2 的实际接口与证据以本页和实测记录为准。

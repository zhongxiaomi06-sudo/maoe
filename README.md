# MAOE · 多 Agent 任务编排

**[独立配音](docs/speech.md)**　打开 DeepSeek Harness，在输入框旁点「协作 → 独立配音」。支持 LipVoice 八种模式、个人音色、字符预检、录音恢复和试听。新合成需要有效签名和已确认的字符额度。

本机业务作品、专项测试和私有运行历史保存在各自的项目目录。通用接入见 [项目协作](docs/projects.md) 和 [方舟多模态](docs/ark-media.md)。

**011 一次真实修改**　[打开《最后一只表》离线样例](docs/evidence/writing/最后一只表.html) · [查看三方异议、按需重投、定向返工与真实用量](docs/mixed-trial.md)。保持写作时间不变，只换一个写书的理由。再试着只改变时间，看角色的重点有没有跟着跑偏。

**009 项目协作**　在 [DeepSeek Harness](http://127.0.0.1:4827/) 打开「协作 → 项目协作」，选择 Git 项目或使用「从 Mac 选择项目」。三方自行找源码、检索和复核。只有三方同意且你批准，才写入独立副本。打开已完成记录可向原负责人反馈缺陷。[使用、测试与实测限制](docs/projects.md) · [双击启动](启动%20MAOE.command)

**008 原生协作**　在 [DeepSeek Harness 聊天页](http://127.0.0.1:4827/) 点输入框旁的「协作」，为这条消息选择「创意探索」「原生查证」或「协作创作」。模型回复、依据、工具记录和下载都留在原会话。点「追问此条」可选择「据此协作创作」，把选中的发言交给三家起草、复核与修订。[启动器](启动%20MAOE.command) · [操作、权限和实测](docs/cooperation.md)

**007 研究与讨论**　双击 [启动 MAOE.command](启动%20MAOE.command)，从官方 DeepSeek Harness 侧栏进入「MAOE · 研究与讨论」。[打开上次讨论](http://127.0.0.1:4827/maoe/research.html) · [粘贴新需求](http://127.0.0.1:4827/maoe/research.html#new) · [使用说明、权限和验收](docs/research.md)

把问题和获准的仓库、审查文件路径一起粘贴，每个路径单独一行。点「查找材料」先看原文节选和公开研究，再确认发送。三方独立分析、定向质疑、共同形成一份建议。可以点任意发言追问，也可以选定已采纳的段落转入自动交付。讨论在本机保存，真实模型调用可能收费。

**项目目标**　从一个模糊的想法开始，和 AI 一起把需求聊清楚，做出可以查看的成果，再直接从成果上继续修改。人决定方向和取舍，系统负责分工、传递资料和控制成本。

**006 已运行在官方 DeepSeek Harness Web**　双击 [启动 MAOE.command](启动%20MAOE.command)，在自动打开的浏览器中使用。[打开官方首页](http://127.0.0.1:4827/) · [进入 MAOE](http://127.0.0.1:4827/maoe/#delivery) · [登录、安装与实测](docs/native.md) · [离线读书记录工具](docs/evidence/native/157c0ed4-4997-4a1b-9839-98e4f298a59b.html)

先在官方对话中打磨想法，点击回复旁的「带入 MAOE 自动交付」，再查看分工、材料和调用上限。已有 ChatGPT 登录的 Codex CLI 可以参与会审和交付。首次启动请使用官方打开的链接完成本机授权。原生聊天选用云端模型时可能计费。

**自动交付**　在本机项目里提出目标，点「查看方案」看将发送的内容、模型和调用上限。确认后，DeepSeek Harness 在后台执行。可以带走 Markdown、离线记录小工具或单个 JavaScript 函数和测例。复杂项目可先交付方案。当前不自动改写整个仓库或上线。

这台 Mac 服务停止时，双击 [启动 MAOE.command](启动%20MAOE.command)。新环境先按[安装说明](docs/native.md#安装数据与回退)准备依赖。MAOE 项目内的普通讨论留在本机。自动交付和三方会审按轮确认，可能收费。

**先看三方如何纠错**　Mac 上双击 [启动 MAOE.command](启动%20MAOE.command)。[回看真实调用](http://127.0.0.1:4827/maoe/#sample)不产生新费用。查看第 1、4、5、6 条，核对乙组的 14/20 为什么从 80% 改成 70%。[三方接入、费用与隐私说明](docs/council.md)

**试自己的想法**　[打开三方会审](http://127.0.0.1:4827/maoe/#council) → 新建项目 → 写下一句话 → 选中段落 → 发起会审。检查送审内容后再点「确认发送并开始」。待定稿可对照、修改、采纳或退回。

**三方会审**　004 通过 DeepSeek Harness 插件分别调用 DeepSeek（火山方舟）、Kimi Code 和 Codex。每次确认最多派发 6 次。普通讨论沿用 [003 的本机 Qwen 和规则流程](docs/workspace.md)，负责起草、逐段打磨、交付稿与任务清单。[离线编辑入口](web/index.html)不支持云端会审。Python 0.2 负责任务图和命令行交付，运行记录与网页分开。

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

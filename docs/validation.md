# MAOE 0.2 实测与复现

2026-12-19 · macOS arm64 · Apple M1 · Python 3.12.13 · uv 0.11.16

最值得注意的是 **90 次替身运行中有 81 次执行完成，只有 72 次答案正确**。在另一组实际推理中，一台机器上的同一个本地模型完成了两道中文对账题。两组数据分别存档，不合并计算通过率。

[可直接阅读的订单报告](evidence/orders/run-9c88da153e7b46c3b3081d913831293f/delivery.md) · [本地模型交付](evidence/local/run-1595a4ec7e61429c842a7d7ef5bd1416/delivery.md) · [离线矩阵](evidence/benchmark-20261219T092225Z-6ea8ca75/report.md) · [测试输出](evidence/tests.txt) · [架构和历史修复对照](architecture.md)

## 本地模型实测

使用已安装的 `qwen2.5:7b`，量化 Q4_K_M，Ollama 0.30.7。模型清单摘要为 `845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e`。独立进程仅监听本机 11984 端口，服务日志确认云功能已关闭。推理并行数为 1，上下文窗口 8192。未下载模型，未使用外部工具或生产数据。

每次试验先规划，两个节点各算一个渠道，再由依赖它们的第三个节点合并。每个节点均有难度判断和文本生成。开启复核时再调用同一模型评审各节点。程序重新读取交付文件，按行去除首尾空白后核对精确文本，同时检查图结构、调用数和 token 合计。表内耗时从引擎启动运行到客户端关闭，包含本地落盘。点击样本查看完整记录。

| 任务与调度 | 复核 | 调用 | 实测 token | 墙时（秒） | 交付与程序验收 |
|---|---|---:|---:|---:|---|
| [同额 · 串行](evidence/local/run-8b677e8372154b628c16cf542ee41ccf/trial.json) | 开 | 10 | 2,658 | 235.724 | 1,000 + 1,000 = 2,000，通过 |
| [同额 · 就绪派发](evidence/local/run-326b95d61e9a4a959941eed4e6059203/trial.json) | 关 | 7 | 1,912 | 79.498 | 1,000 + 1,000 = 2,000，通过 |
| [同额 · 就绪派发](evidence/local/run-29236b3481e84ebb89d7f9f8ad86008c/trial.json) | 开 | 10 | 2,658 | 125.501 | 1,000 + 1,000 = 2,000，通过 |
| [不同额 · 就绪派发](evidence/local/run-1595a4ec7e61429c842a7d7ef5bd1416/trial.json) | 开 | 10 | 2,550 | 111.685 | 1,000 + 910 = 1,910，通过 |

同额题无法识别渠道互换。因此增加不同额题，并检查两个根节点的描述与结果数值。可回看[线上计算](evidence/local/run-1595a4ec7e61429c842a7d7ef5bd1416/node-a-ca978112.txt)、[门店计算](evidence/local/run-1595a4ec7e61429c842a7d7ef5bd1416/node-b-3e23e816.txt)与[最终三行](evidence/local/run-1595a4ec7e61429c842a7d7ef5bd1416/delivery.md)。分支数字出现仅是辅助证据，不构成通用的推理正确性证明。

三组同额试验在同一开发快照 `ef7d4b70…` 上顺序执行。后续完善了产物缺失处理、调用客户端生命周期、订单字段检查并增加第二题。不同额试验与下方离线矩阵使用交付代码快照 `6b01d9d0…`。完整源码指纹记录在各报告的 `source_sha256`，由包内 Python 文件路径与内容摘要计算。另有一次开发期连通性试跑，耗时约 138 秒，未并入上表。

**解释限制**　每个真实配置只有一个正式样本，缓存、温度、机器负载和同时运行的测试均可能改变耗时。单服务仅有一个推理槽，不支持据此声称并发更快或关闭评审更好。模型账单为零，仅指没有支付推理服务费，未估算电费和硬件成本。实际多模型组合仅用模拟 HTTP 协议验证，未实测不同模型之间的能力差异。

### 如何复跑

使用已有模型的可信 Ollama 实例。需要复现本次服务配置时可在独立终端启动以下本地服务。其他端口也可通过 `--port` 指定。

```sh
OLLAMA_NO_CLOUD=1 OLLAMA_NOPRUNE=1 OLLAMA_HOST=127.0.0.1:11984 OLLAMA_NUM_PARALLEL=1 OLLAMA_CONTEXT_LENGTH=8192 ollama serve
```

在项目根目录运行四组命令。每轮会创建独立的运行目录。

```sh
uv run maoe benchmark-local --model qwen2.5:7b --port 11984 --strategy serial
uv run maoe benchmark-local --model qwen2.5:7b --port 11984 --no-review
uv run maoe benchmark-local --model qwen2.5:7b --port 11984
uv run maoe benchmark-local --model qwen2.5:7b --port 11984 --case asymmetric
```

归档保留创建时的相对路径。用以下命令读取随仓库交付的副本，无需模型或网络。

```sh
uv run maoe inspect run-1595a4ec7e61429c842a7d7ef5bd1416 --runs-dir docs/evidence/local --json
```

## 离线受控矩阵

[逐次调用与产物](evidence/benchmark-20261219T092225Z-6ea8ca75/runs.jsonl) · [有效配置与标准答案](evidence/benchmark-20261219T092225Z-6ea8ca75/report.json) · [15 组汇总](evidence/benchmark-20261219T092225Z-6ea8ca75/report.md) · [独立核验脚本](../tools/verify_benchmark.py)

```sh
uv run maoe benchmark --profile all --strategy all --repeat 3
python3 -I -S -O tools/verify_benchmark.py docs/evidence/benchmark-20261219T092225Z-6ea8ca75
```

第一条命令创建新目录，不覆盖原报告。第二条复核归档，运行结果为 `Verified 90 trials across 15 configurations (72 accepted)`。把最后一个参数换成新目录即可检查复跑结果。脚本不加载 MAOE，按输入重算净额与差额，核对覆盖、唯一性、调用费率、计量、答案、汇总及摘要。脚本能发现不一致，不能认证数据来源。

五档配置 × 三种调度 × 两道题 × 三次重复。每轮独立构建引擎与替身，偶数轮倒序。两个任务都由回款、销售、退款、净额和差额五个节点组成。后两个节点只读前序实际产出。正常题的差额为 100 分，故障题的差额为 −50 分。故障题前两次销售结果少 1 分，并带有未完成标记。内部评审只看完成标记，独立验收要求整图完成且最终 JSON 的键、整数类型和金额全部符合标准答案。

| 配置 | 全部运行 | 执行完成 | 独立通过 | 故障题现象 |
|---|---:|---:|---:|---|
| default | 18 | 18 | 18 | 两次未通过后升级重试 |
| balanced_only | 18 | 18 | 18 | 同级重试也能得到正确答案 |
| aggressive_escalation | 18 | 18 | 18 | 从低档开始，两次升级 |
| fast_only | 18 | 9 | 9 | 只允许一次尝试，销售失败，净额和差额被阻断 |
| conservative | 18 | 18 | 9 | 无内部复核，错误差额 −51 分流入交付，独立验收拒绝 |

对照默认配置，每种策略各有 6 次运行。串行、就绪派发、最长剩余路径优先的平均墙时分别为 47.756、32.662、28.760 毫秒，三组均使用 25,797 个模拟 token 和 0.034254 模拟积分。串行一个执行槽，另两种各两个。每个执行节点有 4 至 6 毫秒的预设异步等待。该实验反映这个小图和等待模式下的调度差异。故障在第三次自动消失，无法用它证明模型升级有益。计价按消息字节数和模拟档位计算，不对应任何厂商定价。提前失败的运行不能直接按耗时与成功交付比较。

## 回归、恢复和安装

以 `main@73797f961497543ba6ce53fce2b2a78fd79d8e91` 为历史基线。原版 48 项测试通过，注入原有替身仍丢失正文，并将字符串 false 和越界分数判为通过。重构后替身按请求返回计量，保留原 542 token 和 0.015 费用字段的回归断言。旧版五档报告器已移除，九道开放题仅作人工参考。

```sh
uv sync --locked --extra dev
.venv/bin/pytest -q --cov=maoe --cov-report=term --tb=short
.venv/bin/ruff check src tests benchmarks tools/verify_benchmark.py
uv build
```

- 全部 196 项测试通过，行覆盖率 94%。Ruff 检查通过。覆盖预算并发预留、未知用量、过期拒发、取消、上下游阻断、截断、图异常、敏感标记、模拟双模型和独立核验脚本。
- [订单恢复记录](evidence/orders/run-9c88da153e7b46c3b3081d913831293f/checkpoint.json) 显示执行两个节点后暂停，第二进程接续，四个节点各启动一次，最终交付[四笔订单报告](evidence/orders/run-9c88da153e7b46c3b3081d913831293f/delivery.md)。另有独立测试更改原输入、篡改文件、模拟未结算请求和并发锁冲突。
- 源码包构建 wheel，在仓库以外新建 Python 3.12 虚拟环境，以锁定依赖安装，核对从 site-packages 导入。实际跑通暂停、恢复、静态编译和单题评测。包内不包含模型权重、机密文件和用户运行目录。
- 交付范围为本地单用户 CLI。未在 Windows、分布式队列、生产数据、付费服务或真实外部工具上验证。旧版 RunStore 状态不会迁移为新执行记录。若需要回退，可在独立目录检出历史基线，保留新运行目录与原始报告。旧版默认外部端点，回退验证仅使用离线替身。

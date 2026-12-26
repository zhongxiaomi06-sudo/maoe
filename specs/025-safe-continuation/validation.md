# 025 验证记录

2026-12-25，本地开发基线 `9b8c0ed`。所有修改先在独立工具克隆中核验。测试使用临时 HOME、合成资料及临时 Git 仓库。正式登记、云端模型、真实平台和账单不在测试环境内。

## 复现条件

采用本机已安装的 Node 26.15.1、Python 3.12、系统 Python、Playwright、Chrome、Git 和受限 macOS 运行环境。沿用 [024 的本机依赖](../024-isolated-composition/validation.md)。先配置仅用于测试的可执行文件路径 `DSH_LEGACY_BIN`、`PYTHON_BIN`，再切换临时 HOME。以下命令均从独立克隆根目录运行。

```sh
umask 077
export DSH_BIN="$PWD/native/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js"
export PATH="$PWD/native/runtime/node_modules/node-bin-darwin-arm64/bin:$PATH"
export PYTHONPATH="$PWD/src" PYTHONDONTWRITEBYTECODE=1 GIT_ALLOW_PROTOCOL=file
export HOME="$(mktemp -d)"
node --test --test-concurrency=1 web/engineering-ui.test.mjs
node --test --test-concurrency=1 web/engineering-loop.test.mjs
node --test --test-concurrency=2 $(printf '%s\n' web/*.test.mjs | grep -Ev '/engineering-(ui|loop)\.test\.mjs$') adapters/douyin/*.test.mjs
"$PYTHON_BIN" -B -m pytest -q -p no:cacheprovider
/usr/bin/python3 -IB tools/relocate_test.py -v
/usr/bin/python3 -IB tools/registry_migrate_test.py -v
/opt/homebrew/bin/python3 -IB tools/composed_ui_test.py -v
for suite in intake_smoke model_ui_smoke engineer_ui_smoke project_smoke feedback_smoke
do
  /opt/homebrew/bin/python3 -B "tools/$suite.py" || exit 1
done
```

## 实际结果

下表按互不重叠的套件统计。专项复测不累加。测试中的可执行命令均指向隔离环境。

| 检查 | 结果 |
| --- | --- |
| Web 和适配器，排除下两项 | 599 / 599 |
| 网页验收 | 11 / 11 |
| 工程循环 | 61 / 61 |
| Python 主套件 | 233 / 233，另有 10 个子测试 |
| 原有目录迁移 | 17 / 17 |
| 登记迁移 | 19 / 19 |
| 离线合成交互 | 23 / 23 |
| 接入、模型界面、工程界面、项目和反馈 | 5 组全部通过 |

最终分组统计为 Node 671 项，Python 292 项，另有 5 组界面流程。后续只针对安装入口的复测不计入以上数字。构建标识取本轮修改和新增的 web、tools、tests 文件，用相对路径到文件 SHA-256 的映射按键升序生成紧凑 JSON，再按 UTF-8 计算 SHA-256，结果为 `35da3946a6c19a777c18cc98abd52731ece7ca7e962e87553377338dee4d457f`。

- 首次将浏览器验收与其他用例并行跑时，出现 1 项环境失败。按原测试约定将浏览器套件串行执行后全部通过。未放宽验收条件，未证明高负载环境下一定稳定。
- 首次 Python 全量回归有 1 项旧工具副本测试缺少新增模块。补齐合成主控的依赖后复测通过。独立主控旧单命令的新增测试曾将合法的 `DESIGN` 分类一并当作文件名，已改为核对分类数量并禁止原路径、正文和提示词。
- 原生桌面 Codex 测试使用真实客户端和本机脚本化响应，当前用例通过。没有对线上服务做可靠性推断。
- 四个本次涉及的 Python 文件通过 Ruff 检查和格式复核。全库旧文件仍有 22 项 lint 和 15 个文件的格式问题，未通过全库静态检查。

## 复核与返工

1. 续作初测先复现旧版缺少证据和命令。现覆盖原单无索引、历史索引、精确旧文档摘要、超限或链接、规则和代码漂移、远端不一致、预约残留、原调用失联、截断、超时补偿、停止、再次启动、冻结测试和计量篡改。使用人工构造的订阅回执进行真实本机测试、Git 交付和独立验收调用。未进行真实付费恢复。
2. 对中断后的实现和复核重新核对原有步骤、帧、请求和回执。版本关联记录与唯一目标同时校验，缺一即停。原始审批保留，旧审批与当前关联版本的匹配状态分开显示。
3. 主控迁移补齐主仓归属、历史版本范围、登记体积、旧根归属、停用与激活、提交中断恢复、未核计量和旧入口保护。停单或超时本身不能证明没有消费。可见性迁移只验证模拟远端，不能替代真实仓库元数据复核。
4. 合成文档通过显式审批进入只读上下文，包内 Git 的两个版本、补丁、清单和 ZIP 均排除这些文件。额外补证、装配、独立副本和主控入口分别验证。文档在磁盘上存在不代表已经登记，也不表示获得对外发送权限。
5. 真实旧单由原窗口在本机只读核对，结果保留在私有窗口。此文件不存放任何真实项目的审批、路径、账号、来源、计量或工单正文。

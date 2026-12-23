# 023 工程验收复检记录

在 Apple 芯片 Mac 上，以合并前的 `1815edb` 为基线，使用本仓锁定的 Node、TypeScript 5.9.3、已有 Python 虚拟环境和本机 Chrome。以下回归使用临时 HOME、合成仓库与可控的云端替身。真实授权演练与回归套件分开记录。未将业务路径、编号、反馈正文、模型输入、平台回执或图像存入主仓。

## 复现方式

在主仓安装项目原有依赖、准备好两个受支持的 Harness 版本后运行。`DSH_LEGACY_BIN` 必须在切换 HOME 前指向已安装的兼容入口。无对应运行时的主机应单独核对跳过项。

```sh
set -eu
umask 077
export DSH_BIN="$PWD/native/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js"
export PATH="$PWD/native/runtime/node_modules/node-bin-darwin-arm64/bin:$PATH"
export GIT_ALLOW_PROTOCOL=file
export HOME="$(mktemp -d)"
node --test --test-concurrency=1 web/engineering-ui.test.mjs web/engineering-loop.test.mjs
node --test --test-concurrency=2 $(printf '%s\n' web/*.test.mjs | grep -Ev '/engineering-(ui|loop)\.test\.mjs$') adapters/douyin/*.test.mjs
.venv/bin/python -B -m pytest -q
/opt/homebrew/bin/python3 -IB tools/relocate_test.py
for suite in intake_smoke model_ui_smoke engineer_ui_smoke project_smoke feedback_smoke
do
  /opt/homebrew/bin/python3 -B "tools/$suite.py"
done
```

## 已完成的独立检查

- Node 共 66 个测试文件，两批分别为 42/42 和 520/520，合计 562 项，零跳过、零取消。
- Python 回归 231 项及 10 个子测试通过。独立迁移回归 17 项通过。
- 五组浏览器冒烟检查通过，覆盖接入、模型、工程交付、项目调度和反馈处理。使用合成界面数据。
- Ruff 检查与格式检查通过。CLI 同版本解析和版本读取已实测。

## 已复现和修正

| 范围 | 复检依据 |
| --- | --- |
| 索引和隔离 | 交接文档、路由、依赖锁、二进制内容变化使旧授权失效。私有路径、别名、越界、链接和超限不放行。仅在匹配适配器中识别专用展示配置。 |
| 工程执行 | 冻结测试的断言负对照和所有实现模块加载均有检查。覆盖超出原 16 路径和 36 KB 限制的工单、未载入的上下文、错误类型、缺失声明、取消和恢复。 |
| 返工与复检 | 合成反馈单实际触发断言失败、第一次返工、复核否决、第二次返工、验收及回执。另有已经组装的候选替换后被拒绝，恢复正确候选后重新验收。旧单可在不丢失已知消耗的前提下撤回。 |
| 验收可信度 | 仅展示页面、操作前已满足的条件、两个视口不一致或无效点击均不能证明交互。历史平台回执即使手工改成全通过，也不能授予终验资格。 |
| 平台适配 | 校验同版官方 CLI 及依赖，验证绑定、独立会话、校验失败仍保留诊断截图、错误会话与不完整 PNG。候选、官方 CLI 绑定目录、截图相互隔离，缺同版文件证明时拒绝晋级。 |

首次并入主控隔离回归时，模拟安装只复制了网页模块，遗漏新登记的适配器，集成测试失败。已补齐 Python 和 Node 两处临时安装清单，保留原有断言。

并行执行全部 Node 测试时曾出现一次 Chrome 验收依赖不可用。该次明确拒绝放行，但未产出预期的资源拦截证据。原测试单独重跑通过。最终将两组使用真实 Chrome 的测试串行执行，其余测试保留两路并行。未放宽判定条件，不推断并发启动是唯一原因。

## 单项目授权演练

专属窗口通过受信主控提交一项匿名函数契约，使用 Codex 编写冻结测试、Kimi Code 实现、Codex 独立复核。实现通过，未发生付费返工。将同一组冻结测试在本机换入已有模块，3 项通过。只证明这些测试覆盖的行为，未验证全部项目代码。这里的真实运行没有用于证明多模型更优、更便宜或更快。

实际沙箱在部署方式声明检查处失败。已将声明规则加入专用适配器，补充证据复检可在本机复现相同阻断。主控最初缺少 CLI 运行依赖，一次性截图也未返回可用结果。修正为校验过的同版安装和两个隔离浏览器会话后，取得三张独立截图并由专属窗口目检。首次截图落在加载阶段。新增延迟和再次稳定检查，专属窗口在最终复检中确认三张截图均能打开，加载画面已退出，仍有视觉缺陷。真实业务配置没有变动。

**验收结论**　没有候选与平台逐文件同版证明、业务交互和真机结果。平台失败必须保留，不能按整体验收通过、同步项目或发布。依赖增删、素材转存只出具可核准计划。详见[使用与限制](../../docs/project-acceptance.md)和[适配器说明](../../adapters/douyin/acceptance.md)。

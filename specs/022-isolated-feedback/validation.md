# 022 多窗口隔离与反馈复检记录

本次只验证通用引擎和合成输入。没有访问业务工程、改动已安装的项目副本、派发真实模型工单或操作业务平台。远端模型、语音网络与测试项目的 GitHub 响应使用替身。文件锁、临时 Git、Node 断言、进程退出、Chrome 交互、补丁和交付包检查在本机执行。

## 六类反馈的处理

| 反馈 | 已验证的通用行为 | 不能据此推断 |
| --- | --- | --- |
| 多窗口干扰 | 以物理目录身份互斥，保护期间阻止同项目保存、交接、变更绑定、升级和经批准的副本 PR 操作。不同项目能并行。进程退出会释放内核锁。仅索引、分支指针或跟踪引用变化也会使审批失效 | 不会拦截第三方进程或其他电脑。特定项目的内容识别与映射仍归本地组件 |
| 反馈派单 | 从主控编号起草，预览、核准、受限派发、自动测试、定向返工、异模型复核、独立打包、本机复检、状态回传。来源只收简版状态，撤销转交后中止后续模型调用 | 收件不自动授权。纯函数通过不关闭工程单。没有验证云端托管开发或真实模型质量 |
| 样式 | CSS 结构问题阻止后续功能测试，报告位置。覆盖多余和缺失括号、注释、引号、选择器和转义 | 不检查所有浏览器语义和审美，复杂新语法可能需要单独复核 |
| TSX 与长任务 | TSX 用隔离的 TypeScript 5.9.3 解析，文件和解析器均不进测试执行目录。测试验证设计标识与敏感值边界。沿用授权 Kimi 编码 25 分钟及外层 30 秒收尾，普通深度路径 9 分钟，受整单期限约束 | 未做实际长时间付费运行、框架构建或类型检查。没有证据支持升级全部任务的时限 |
| 配音续取 | 已有任务按原编号和风格续取。对支持的两种风格验证 24/48 kHz 单声道 PCM16、字节率、帧对齐、长度、来源和双占位头。保留采样率，损坏时拒绝，无重复下单 | 未核验服务商真实用量、音质或所有语速。无长度头且在整帧边界正常结束的截断不能仅凭格式检出 |
| 仅有工具分类 | 保留为待复现线索。没有受控复现、预期和实际结果时不据此直接派工 | 无法认定故障归属或标记修复 |

## 关键复验

- [跨进程互斥](../../web/project-lock.test.mjs)及 [Python 主控](../../tests/test_labs.py)覆盖旧副本、持锁冲突和强制退出。只读版本比较复查登记且不新建锁。旧程序若直接以目录锁访问已有同名文件仍会报占用。使用[新版主控入口](../../docs/parallel.md#测试期间保护项目)，不要清理锁。主控停机升级前应先完成在途工单，版本变化后旧审批可能需要重新预览。
- [匿名工单回归](../../web/feedback-loop.test.mjs)先让实现违反负数断言，第二版通过后让独立复核拒绝，第三版再验收。共 6 次模拟模型调用、3 轮功能测试、2 次返工、2 次复核。终验另行重跑本地检查，无模型调用。用量不明时保留已观察下界，阻止换预算重发。简版回执和原工单分别移除时仍防重。若整个私有记录目录丢失，无法推断历史用量。
- [浏览器联测](../../tools/feedback_smoke.py)通过临时进程连接真实登记和工程单服务，拦截网页请求代替真实对外连接。检查首屏只预填、错误窗口拒绝、审批后派发、真实断言失败、修正、独立复核与复检回查。浏览器联测与上述双返工用例独立计数。
- 额外合成检查确认登记清单会感知已纳入的样式变化，但通用路由 JSON 和被 Git 忽略的依赖锁可能在 HEAD 和索引不变时变化。本轮未扩大读取范围。需要专门授权并单列版本依据后，才能声称完整覆盖这些文件。

## 环境与复现

在 Apple 芯片 Mac 的可信 MAOE 主仓，使用已安装的锁定 Node、两代 DSH、Python 测试环境、Chrome 和 Playwright。以下命令把测试与用户真实 HOME 分开，保留模拟服务和本地 Git。按顺序运行，避免多个浏览器争用启动资源。

```sh
set -eu
umask 077
export DSH_LEGACY_BIN="$HOME/.local/share/maoe/dsh-0.1.1-rc.2/lib/bin.js"
export DSH_BIN="$PWD/native/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js"
export PATH="$PWD/native/runtime/node_modules/node-bin-darwin-arm64/bin:$PATH"
export GIT_ALLOW_PROTOCOL=file
scratch="$(mktemp -d /private/tmp/maoe-022-XXXXXXXX)"
mkdir "$scratch/node" "$scratch/py" "$scratch/ui"
HOME="$scratch/node" node --test --test-concurrency=1 web/*.test.mjs
HOME="$scratch/py" .venv/bin/python -B -m pytest -q
for suite in intake_smoke model_ui_smoke engineer_ui_smoke project_smoke feedback_smoke
do
  HOME="$scratch/ui" /opt/homebrew/bin/python3 -B "tools/$suite.py"
done
.venv/bin/ruff check tools/lab.py tests/test_labs.py tools/feedback_smoke.py
.venv/bin/ruff format --check tools/lab.py tests/test_labs.py tools/feedback_smoke.py
```

## 运行结果

首次并行 Node 回归 486/488。一个旧副本测试缺少主控锁目录，已补缺目录时拒绝和真实主控目录两组断言。另一个 Chrome 用例报告浏览器环境不可用，单并发全量复跑 488/488，无跳过。此后另补新旧版本只读比较回归。

最终版本在临时 HOME 中串行重跑。Node 489/489，无跳过。Python 231 项及 10 个子测试通过。接入、模型栏、工程单、项目选择和反馈闭环五个浏览器脚本均通过。Ruff 对本轮三个 Python 文件的检查及格式校验通过。并行执行时的浏览器启动失败未在两次串行全量测试中重现，不能据此保证任意机器负载下都能启动。

合成新旧版本交替检查中，空白登记锁位置下旧版、新版、旧版三次读取均成功。模拟已存在的新版写锁文件时，旧版通用检查仍会返回占用，新版检查与独立专属静态入口均成功，原锁文件未被替换。

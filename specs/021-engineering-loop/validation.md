# 021 工程交付与云端 Git 验证

本机验证日期为 2026-12-22。项目使用现有 Apple 芯片 Mac、内置 Node 26.15.1、DSH 0.3.0-rc.4 和 Git。以下均为主控独立复验。实际账号、项目名称和私有仓库地址仅保存在本机用户目录。

## 真实核验与外部写入

| 范围 | 本轮结果 |
| --- | --- |
| GitHub | 16 个有效登记均有独立 Git 和可达的 GitHub 仓库，16 个不同的仓库编号，12 私有，4 公开。主控核对所有者、可写权限、可见性、origin 和远端引用。 |
| 迁移 | 复用原有 5 个远端。为 9 个尚无仓库的登记建立本地 Git，为共 11 个缺少远端的登记建立私有空仓并绑定。新仓首次探测有一次失败，重试复用已核实的仓库编号。 |
| 项目选择器 | 16 个可选窗口，0 异常。没有同时启动 16 个项目。 |
| DSH 主窗口 | 验证匿名访问被拒、所有者会话、工程交付页面和历史接口。主控能识别三家模型配置、媒体和配音配置。没有试发生成请求。 |
| CLI | 主控入口对一个不存在的合成模块执行 preview、history、status。关联正确的远端，无派发。 |
| 业务边界 | 本轮仅建立版本管理元数据。没有在原仓执行开发、测试、暂存、提交或推送。没有打开新的模型账户或发出实际模型请求。没有提交 PR。 |

云端空仓未包含业务源码。检查可访问和权限不等于通过实际推送验证。主控版本尚在本地开发分支。旧版已打开的进程不会热加载修改。

首次汇总核验为 16/16。后续一次只读重查有一个仓库返回 CLOUD_UNAVAILABLE，当次只认可 15/16。补入受限重试后再次实际查询，结果为 16 个有效登记、16 个已验证、16 个唯一仓库、12 个私有、0 个失败。新增合成用例同时验证建仓请求没有自动重发。

## 自动化回归

| 检查 | 结果 |
| --- | --- |
| Node 全量测试，测试文件并发上限 2 | 455 通过，0 失败，0 跳过，88.78 秒 |
| Python 全量测试 | 219 通过，另有 10 个子测试通过，24.92 秒 |
| DSH 空目录自检、关联自检 | 通过 |
| 原生 DSH 项目接入、模型栏、工程交付界面 | 均通过。项目接入使用临时 DSH 和合成登记，模型栏与工程交付界面用受控 API 响应。 |
| Python 变更文件 Ruff 检查和格式 | 7 个文件通过 |
| Git 补丁空白检查 | 通过 |

初次并发检查发现浏览器启动超时会被归为实现缺陷，调整后把浏览器宿主故障单独列为 UI_ENVIRONMENT 并停止返工。扩大 GitHub 检查后，旧媒体 CLI 测试缺少新模块替身，曾有 1 项失败。补上合成门禁及未绑定不得生成的反例后，全量复跑通过。

## 逐阶段证据

- [工程回归](../../web/engineering-loop.test.mjs)使用临时根目录和独立 Git，模拟账号、远端、Kimi Code 与 Codex 的确定性返回。离线 Chrome、受限 Node 测试、Git 版本生成、补丁、ZIP 和终验重跑均实际执行。
- 合成计数页用例经历出题、实现、返工、复核、返工、再复核，共 6 次替身返回。首次页面交互第二步文本错误，修正后复核指出缺少按钮可访问名称。第三版通过。三轮单元检查均通过，说明只有函数结果不足以验收交互。封包后再次核验，保留原仓文件、索引和配置。最后一次全量运行中这条测试用时约 14.63 秒，不能用于估算真实模型速度或费用。
- 修改已有模块时使用工作区内容，冻结只读测试，未发出清单以外的资料或匿名反馈编号。模拟仓库编号变化、源码变化、越权路径、超预算、错误审批和交付 ZIP 篡改都无法进入验收。
- 已落盘模型回执后实际中断子进程，恢复时没有再次出题。打包前模拟远端暂时失联，恢复时新增模型调用为零。中止在途调用或收到零散用量时保留占用，禁止自动重派。
- [GitHub 校验](../../web/cloud-git.test.mjs)和[旧入口校验](../../web/cloud-gate.test.mjs)验证账号变更、仓库替换、重复关联、不可达、危险远端配置和跨项目访问。云端建仓异常分支使用替身。
- [浏览器检查](../../web/engineering-ui.test.mjs)、[服务与 HTTP](../../web/engineering-service.test.mjs)覆盖浏览器资源隔离、可见性与文本、来源限制、授权撤销、工程与会审互斥、停单及关闭。
- [交付包](../../web/engineering-bundle.test.mjs)核对可重复生成、实际应用补丁和 Git 数据异常。测试目录按用例清理，不保留伪装成业务交付的示例包。

## 复现

在主仓根目录执行。以下回归将 HOME 指向临时目录。需预先有主机 Python 的 Playwright、Google Chrome、项目锁定依赖和用于旧宿主兼容测试的旧 DSH 安装。缺少依赖时需检查跳过和失败数。

```sh
(
  umask 077
  export DSH_LEGACY_BIN="$HOME/.local/share/maoe/dsh-0.1.1-rc.2/lib/bin.js"
  export DSH_BIN="$PWD/native/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js"
  export PATH="$PWD/native/runtime/node_modules/node-bin-darwin-arm64/bin:$PATH"
  scratch=$(mktemp -d /private/tmp/maoe-021-XXXXXXXX) || exit 1
  export HOME="$scratch"
  node --test --test-concurrency=2 web/*.test.mjs &&
  .venv/bin/python -B -m pytest -q &&
  /opt/homebrew/bin/python3 -B tools/intake_smoke.py &&
  /opt/homebrew/bin/python3 -B tools/model_ui_smoke.py &&
  /opt/homebrew/bin/python3 -B tools/engineer_ui_smoke.py &&
  "./启动 MAOE.command" --check
)
```

在线检查须回到本人已关联的主控环境。以下两条只检查现有登记和绑定，不派单、不建仓、不推送。

```sh
python3 -IB tools/choose_projects.py --check
node tools/cloud_audit.mjs
```

## 验证范围

本轮没有调真实模型做工程单，没有验证 Codex Cloud 托管开发环境、订阅余量、实际节省比例、30 分钟耐久或 16 项同时开发。当前支持有限文件的独立交付，不能据此确认复杂框架、完整业务工程、外部服务、样式审美、真机或线上发布。只登记的样式检查及语音兼容反馈未触发共享引擎改动。详见[操作与限制](../../docs/engineering-loop.md)。

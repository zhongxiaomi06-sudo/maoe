# 从需求到可验收的工程版本

使用已有的 DeepSeek Harness 插件。打开[项目选择器](../打开项目.command)，选自己的项目，进入「MAOE · 项目调度」→「工程交付」。已经在运行的旧窗口需先停掉该项目的旧进程再重新打开。主窗口的工程单只针对 MAOE，自主切换其他项目请从选择器进入对应窗口。

## 第一单怎么填

适合用没有外部依赖的小型静态页面或 Node 模块开始。下例要求登记范围包含 src，两个新文件及 src/maoe.test.mjs 还不存在。

| 页面字段 | 填写内容 |
| --- | --- |
| 目标 | 导出 increment(n)，对整数加一。页面从 0 开始，每次点击加一按钮，数字同步变化。按钮有可访问名称。 |
| 模型可以看到什么 | 只发任务要求，创建新文件 |
| 新建文件 | src/app.mjs 和 src/index.html，每行一个 |
| 页面验收 | 入口 src/index.html，点击 #inc，检查 #counter 的完整文本为 1，再点击一次并检查为 2 |
| 单次授权 | Kimi Code、Codex 各最多 3 次，最多返工 2 次，整单 30 分钟 |

1. 先点「预览本单」。检查当前项目、GitHub 远端、源码范围、冻结测试、页面步骤、上限和审批摘要。预览会联网核对 GitHub，不向模型派单。
2. 确认后点「授权本单并执行」。网页可看模型选择依据、调用回执、耗时、验证结果和返工原因。停止按钮会阻止后续派发。在途调用仍可能消耗订阅。
3. 看到「待你验收」时，复制交付目录，在 Finder 按 ⇧⌘G 打开。核对独立版本。点「验收此版本」会重跑测试并复核包，保留确认记录。更新原件、提交到原仓或推送需另行授权。

默认模式只接收新路径。目标、交互判据、相对路径、本单生成的文件和受限失败诊断会交给模型。不要把私人信息放进这些字段。需要修改现有文件时显式选择「允许发送所选源码」。已批准的可写和只读文件按工作区实际内容读取，包括未提交的版本。只读测试一旦选定就不可由实现者修改。允许关联匿名反馈 UUID，编号仅随本机记录保留，不读取反馈正文，不自动授权。

## Git 与 GitHub 强制规则

在可信主仓中运行命令。需要系统 Git、已登录本人 GitHub 的 /opt/homebrew/bin/gh、本机 Apple 芯片 Mac 和已安装依赖的 MAOE。启动与登记步骤见[并行工作流](parallel.md)。新建一个项目根目录后可以先预留 src，再由工单生成第一批文件。

```sh
node tools/intake.mjs register demo-a "$HOME/work/demo-a" 项目甲 src
python3 -IB tools/lab.py connect demo-a
python3 -IB tools/lab.py run demo-a
```

- 只有主控可以建仓。登记前请核对项目根目录。没有 Git 时初始化 main，保留当前文件，不借用父仓。完全没有远端时在当前账号创建私有空仓。已有 origin 保持原地址、历史和可见性。遇到其他所有者、非 GitHub、含凭据的地址、额外推送地址、同名冲突或两个项目共用仓库时停止。当前仅支持本人 GitHub 账号下的独立仓库。
- 主控核对项目与 Git 目录身份、账号、GitHub 仓库编号、可见性、可写标志，并经 HTTPS 验证远端可访问。已有 SSH 地址也按对应的同一 GitHub 仓库核对，不测试 SSH 私钥和实际推送。私有映射保存在主控用户目录的 `~/.maoe-independent/git-remotes/`，不写入项目文件。
- 已建仓并关联 origin 仅表示可追溯到云端仓库。云端空仓没有源码备份。独立交付包里只包含本单选定和新生成的文件。保留原工作树、暂存区与远端不变。
- 查看全部绑定可执行 `node tools/cloud_audit.mjs`。加 `--list` 仅在本机显示逐项清单，输出含私有名称。单独检查本地 Git 用 `node tools/intake.mjs git-status demo-a`。获准补建或重新核验用 `node tools/intake.mjs git-init demo-a`，可能创建私有仓库。网络错误后先查原绑定。仓库已创建但尚未核实身份时，不能靠换一个名字反复创建。
- 仓库信息查询、远端引用探测暂时失败时各重试一次。建仓请求绝不自动重发。登录失效、权限变化或仍无法核对远端时停止开工。停单、查看历史不要求再次连接 GitHub。启动时使用 `--offline` 会关闭模型，仍需主控核验 GitHub。旧的选目录入口不授予开发权限。

## 从终端复检

工作目录为 MAOE 主仓。预览示例只在自己的 demo-a 已登记、关联且允许 src 后使用。下单前请先检查路径。

```sh
python3 -IB tools/lab.py engineer demo-a <<'JSON'
{
  "project": "demo-a",
  "goal": "src/app.mjs 导出 increment(n) 对整数加一。页面数字从 0 开始，点击加一按钮同步变化，按钮有可访问名称。",
  "sourceMode": "contract",
  "files": ["src/app.mjs", "src/index.html"],
  "context": [],
  "ui": {
    "entry": "src/index.html",
    "steps": [
      {"action":"click","selector":"#inc"},
      {"action":"text","selector":"#counter","value":"1"},
      {"action":"click","selector":"#inc"},
      {"action":"text","selector":"#counter","value":"2"}
    ]
  },
  "subscriptions": {"kimi":3,"codex":3},
  "maxRepairs": 2,
  "timeoutMs": 1800000
}
JSON
```

只读查询使用 `python3 -IB tools/lab.py engineer demo-a --history`。用返回的 64 位 approval 替换下表里的 SHA。每次只运行所需操作。

| 参数 | 何时使用 |
| --- | --- |
| `--status SHA` | 核对本单状态、回执和交付目录 |
| `--approve SHA` | 明确授权执行预览过的这一单，可能消耗原订阅 |
| `--stop SHA` | 停止后续执行 |
| `--resume SHA` | 仅限 interrupted，复用已核实回执，沿用原截止时间和剩余次数 |
| `--accept SHA` | 只对 needs_review 复跑本机验收并核对文件完整性 |

## 如何判断结果

- 调度只在已登录并获得本单授权的 Codex CLI 和 Kimi Code CLI 之间选择，参考职责、剩余次数、时间和本项目近期成功率与耗时。冷启动倾向 Kimi 实现、Codex 复核。没有现成测试时先由另一家编写测试。实现者不能给自己投通过票。复核者可以兼任出题者。无合格异模型就停止。
- 每家 1 至 6 次，含自动出题时至少共 3 次。最多 3 次返工，整单时限 30 秒至 60 分钟。单次调用还受原适配器时限约束。上述数字是用户授予的上限，不能说明服务商还剩多少额度。没有切换到额外付费 API。
- 引擎把验证失败或复核意见交回实现者。Chrome 启动失败单列为环境问题，修复环境后只继续检查。已派出但没有可信回执的步骤进入 check_usage，保留已观察用量，冻结重发。重复批准同一摘要只返回已有状态。不要靠修改无关字句重复下单。
- 每个窗口的 HOME 下有独立的 `.maoe-independent/engineering/<approval>/`。preview.json 和 state.json 是本机授权与状态记录，另保留步骤回执、候选快照和可用的视口截图。release 目录含 repository 独立 Git 副本、changes.patch、source.zip 和 manifest.json。两次本地提交分别记录本单基线和候选版本，和源仓提交历史分开。包内可能包含获准源码，整目录均应私有保存。
- 当前限制为一单最多 16 个相对文本路径，包含冻结的 .test.mjs。已有文件 JSON 合计最多 31,000 字节，组装后最多 36,000 字节，单个新文件最多 24,000 字节。单页静态 HTML 必须给出 1 至 24 步验收，至少有一条可见性或文本断言。使用系统 Chrome 和主机 Python 的 Playwright，桌面 1200×800、窄屏 390×844，不访问外部资源。静态样式没有单独的完整语法或审美验收。禁止运行项目安装脚本、任意 Shell 或发布。需要复杂构建、真实后端、真机或完整框架集成的项目仍需独立验收。
- GitHub 负责远端版本管理。此入口使用本机官方客户端连接模型并在本机检查，未建立或验证 Codex Cloud 托管开发环境。

详见[本轮回归记录](../specs/021-engineering-loop/validation.md)。

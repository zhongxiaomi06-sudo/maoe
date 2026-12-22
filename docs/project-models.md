# 多项目共用模型

## 在这台 Mac 上打开

双击 [打开项目.command](../打开项目.command)，按住 ⌘ 选择多个项目。每个项目单独启动 DeepSeek Harness。在侧栏打开「MAOE · 项目调度」，顶部显示当前窗口的入口。要查看其他项目，可在选择框中再选 MAOE 主窗口。

- **研究与讨论** 使用已有项目研究入口。三方会审需要三家都就绪。模型栏反映客户端登录或密钥配置，每次真实请求仍要检查授权及额度。
- **[工程交付](engineering-loop.md)** 绑定当前项目和 GitHub 仓库。先预览外发范围，按单核准后由 Kimi Code 与 Codex 分工，在本地副本测试、返工并生成独立版本。
- **配音台** 提供 8 个模式。项目使用主控保管的签名，项目内禁止改写共享签名。试听和生成可能消耗语音服务额度，按单确认。
- **方舟媒体** 提供图像理解、音频理解和向量化的受限接口。图片、声音、视频和物件生成走[本机预检与批准](ark-media.md)。浏览器里没有一键批量生成。高阶绘图没有已验证的抵扣条件，继续关闭。
- **结束窗口** 在该项目的终端按 Control + C。关掉网页标签本身不会停服务。要切换运行方式，先停止原窗口。

## 关联和撤销

在主仓根目录执行。首次只连接想用的登记，全部连接只面向运行命令时有效的本机登记。新增项目或变更绑定后需重新核对。目录移动、登记停用或权限不符时会单独报告。

```sh
python3 -IB tools/lab.py connections
python3 -IB tools/lab.py connect demo-a
python3 -IB tools/lab.py connect-all
python3 -IB tools/lab.py run demo-a
python3 -IB tools/lab.py run demo-a --offline
python3 -IB tools/lab.py disconnect demo-a
```

连接时只在用户私有目录创建关联记录。原有实验分支保持原样。首次连接会为项目建立轻量 Git 副本，保留登记和当前版本的结构索引，不导入历史反馈、正文或依赖目录。外层 `~/.maoe-labs/<id>/启动.command` 调用主控。关联模式使用当前主控代码和依赖，每个项目的 HOME、端口、工作区、结果、反馈及浏览器会话独立。已安装独立依赖的完整副本可通过 `--models` 使用副本自己的配置测试实验分支。轻量副本若要运行实验分支，先独立安装锁定依赖。

撤销不删除项目、会话或原订阅。项目进程约每三秒复核关联，已发出的请求可能继续计费。主控的本机 Codex、Kimi 登录独立存在。撤销某个项目只关闭该项目对共享入口的使用。

## 账号和计费

Codex 用 ChatGPT 登录的官方 CLI，Kimi 使用 Kimi Code OAuth。它们在调用期间使用临时配置，没有新增按量 API。方舟和配音仅解析 MAOE 的独立 DSH 配置及本机已有的 MAOE 旧配置，不读取产品仓的环境文件。没有把密钥、登录链接或消费凭据写入 Git、项目副本配置或提示词。方舟的共享提供方独立于普通 DSH 聊天，只能经过 MAOE 的额度检查调用。

文本模型先看可核实的免费额度，再看账号、计费项、模型、剩余上限与时效均匹配的本地审批凭据。审批时效最多 24 小时，失效或额度不足即停。媒体只用已核实的免费余量。多项目共用账号账本和未结算占用，缓存与产物分项目保存。未确认消耗的请求停止等待对账。旧版仍在工作时，主控可通过私有 accounts 目录中的 .ledger.json 指向原有账本，避免重复预留。迁移前请先核销未结算记录，保留该目录。订阅上限由服务商管理，模型栏不显示剩余可用次数。

同一 macOS 用户的目录与进程隔离适用于可信本地项目。不能用它隔离恶意本机程序。不同同事应各自安装和登录。主控登记会按需补建本地 Git 和 GitHub 远端，不会自动上传文件。

## 匿名代码工单

主控新增的工单入口只接受有明确预期结果的匿名 JavaScript 纯函数。项目反馈仍需先核准，不能将原反馈正文自动送给模型。可以把匿名 UUID 放进可选的 feedbackId 用作本地回执关联。禁止传入客户材料、凭据和业务文件。输入过滤不能代替人工脱敏。

下例保存为私有的 order.json。每个订阅允许 1 至 3 次，未列出的渠道不参与。用例需要 2 至 8 个不同输入。此处的到期时间限制整单，包含执行、返工和复审。

```json
{
  "project": "maoe",
  "synthetic": true,
  "contract": "对输入的整数加一。",
  "cases": [{"input": 2, "expected": 3}, {"input": -2, "expected": -1}],
  "subscriptions": {"kimi": 2, "codex": 1},
  "prefer": "long",
  "timeoutMs": 1800000
}
```

先预览。只有对这一份内容和调用次数获准后，才将预览返回的 approval 填入环境变量 APPROVAL，执行第二行。后两行按需使用。

```sh
python3 -IB tools/lab.py order maoe < order.json
python3 -IB tools/lab.py order maoe --approve "$APPROVAL" < order.json
python3 -IB tools/lab.py order maoe --status "$APPROVAL"
python3 -IB tools/lab.py order maoe --stop "$APPROVAL"
```

实现与独立复核分别考虑授权、登录、能力、剩余次数、时间和本项目近期成功记录。新项目优先由 Kimi 实现、Codex 复核。选择理由会进入结果。受信 Kimi 代码任务内层最多 25 分钟，调度层最多 25 分 30 秒，实际受整单期限约束。普通讨论没有提高配额。QuickJS 只验收冻结用例，失败时在剩余次数内附带证据返工。未获有效回执的失败不会自动换模型重试。

项目 HOME 下的 `.maoe-independent/orders/<approval>/` 保留预览、请求、用量、验证结果和候选文件。needs_review 仍需终审，automaticReview 为 unavailable 时没有独立模型复审。check_usage 要先核查消耗。相同摘要重复执行只查状态。工单不自动写回业务仓，不改变现有三方协议中各阶段的固定职责。

正式项目一律需要独立 Git 和已验证的 GitHub 远端。纯函数验证只产生单元级证据。多文件修改请从[工程交付](engineering-loop.md)进入，使用隔离组装、冻结测试、浏览器实点、异模型复核和有界返工。

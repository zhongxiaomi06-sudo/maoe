# 006 · 在 DeepSeek Harness 中使用 MAOE

[独立配音](speech.md) 可直接从「协作」打开，无需新建项目。原有项目的配音也使用同一份回执和音频缓存。

[双击启动](../启动%20MAOE.command) · [官方 Web](http://127.0.0.1:4857/) · [自动交付](http://127.0.0.1:4857/maoe/#delivery) · [三方会审](http://127.0.0.1:4857/maoe/#council) · [离线读书记录工具](evidence/native/157c0ed4-4997-4a1b-9839-98e4f298a59b.html)

**008 更新**　原生输入栏已增加「协作」按钮和消息内协作记录。新入口和受限工具见[原生协作](cooperation.md)。本页保留原有安装与侧栏操作说明。

## 第一次用

1. 在这台 Mac 上双击仓库根目录的启动文件，保留终端。由官方 Web 自动打开默认浏览器并完成本机授权。首次启动可能显示官方预览说明，确认后可从左侧点「MAOE · 自动交付」。直接打开裸地址如果显示 401，请使用启动器打开过的同一浏览器。不要复制带登录参数的网址给别人。
2. 想先聊想法，留在官方聊天页。启动器核验本机 Ollama 已关闭云功能、有指定的 Qwen 权重时，提供「本机 Qwen 2.5 · 7B」。新对话默认使用 `maoe` 讨论预设，工具允许列表为空，也可在官方界面另选预设和模型。若系统要求选择工作区，先选一个空的练习目录。使用原生开发模式操作真实仓库前，请核对该模式的工具和权限。插件的付费与文件限制只适用于 MAOE 派发。
3. 试着说“我常常忘了上次读到哪里，帮我理一下需要记哪些信息”。对话收敛后，点击目标回复旁的「带入 MAOE 自动交付」。只传这条回复的可见正文。交接草稿只保留在同一标签页，60 秒内一次有效，读取后立即清除。超过 2,400 个 UTF-16 单元先确认截断。看清当前项目和预填内容后再决定是否发送。
4. 想直接拿成果，可点击侧栏入口，写“做一个读书记录工具，记录书名、日期和阅读分钟数”，点「查看方案」。展开选择依据、核对材料和派发上限，点「确认并开始」才交给模型。下载文件后可直接离线使用。重复要求能取回已验收的结果。下载完整回执会包含原文。
5. 想听不同意见，在 MAOE 项目中选一段文字，点「三方会审」。三方先独立回答，两方各自读前三条并提出质疑，执笔方读完五条再改稿。每轮最多派发六次。点击「返回 DeepSeek Harness」继续官方会话。会审与自动交付使用各自的预算，普通官方聊天不会自动触发会审。

## 如何用现有账号

研究面板、当前通道路由、推理档位和新授权范围见 [007 研究与讨论](research.md)。下方验收记录保留 006 当时的环境信息。

- **Codex**。本机 `codex login status` 显示 ChatGPT 登录。MAOE 的 [Codex 适配器](../web/codex.mjs)让官方 CLI 自己鉴权，使用临时工作目录、无历史会话和受限工具。没有要求用户粘贴 API Key，没有读取浏览器 Cookie。若另一台机器只有网页登录，安装官方 CLI 后用 `codex login` 完成浏览器授权。须符合[官方 ChatGPT 计划与登录条件](https://developers.openai.com/codex/auth/)。本版 CLI 桥要求可用的文件式登录，系统钥匙串专用模式未经验证。
- **官方聊天页也想使用 Codex 时**，在原生模型设置里选择 `openai-codex` 的 ChatGPT 登录。这个操作由用户在浏览器里授权。它和 MAOE 已实测的 CLI 通道分别管理。本轮没有代用户重新登录或验证原生 OAuth 授权过程。参考 [DSH 官方多模型适配器](https://github.com/deepseek-ai/deepseek-harness/tree/dsh-v0.3.0-rc.4/packages/llm/llm-pi-ai)。
- **Kimi** 使用本机 Kimi Code 官方 CLI 已有的 OAuth 登录。部分参数可能对同机有权限的进程可见。**DeepSeek** 使用火山方舟的授权，DSH 的 pi-ai 适配器调用模型。新配置优先。启动器允许原 DSH 私有凭据文件中指定的方舟引用只读兜底，调用时经官方解析器解析，禁止从项目环境文件旁路取值。没有迁移整份凭据。渠道缺失时会显示未就绪。网页登录本身不提供通用第三方 API 访问权限。
- 这三个模型均在云端推理。CLI 本地登录会占用对应服务额度，模型输出提供的数字不等于供应商账单。使用普通官方会话时，外发内容和工具由官方会话本身控制。MAOE 新建请求不自动携带官方历史。勿提交敏感或生产资料。

## 官方组件与项目代码

主程序是 [DeepSeek Harness 0.3.0-rc.4](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.3.0-rc.4)。npm latest 与 Git 标签本次核对一致，标签提交为 `22a53e17f6b4c38096bfa655da76c46f2f9887b3`。直接使用官方发行包，通过 `dsh web --patch` 加载 [MAOE 包](../native/package.json) 和 [讨论预设](../native/discussion.json)。用户原有 DSH 进程没有被强制退出。单独执行 `dsh web` 只启动标准官方配置，MAOE 使用仓库启动器。升级后同时保留已锁版本，避免以后全局包升级影响项目。

| 官方功能 | MAOE 的职责 |
| --- | --- |
| 官方 Web、Owner 登录、工作区、会话、模型选择、预设、聊天和工具 | [入口插件](../native/index.mjs)只注册受认证的 `/maoe` 前缀，拒绝非 Owner。由[客户端插件](../native/client.mjs)向侧栏和单条回复添加动作。没有第二个 Web 服务器 |
| 原生 LLM、pi-ai、凭据和流式结果组装 | [调用桥](../web/native-model.mjs)走 `prepareCall`，云端会审每次只传指定文字。CLI 适配器校验本次请求授权。没有使用子会话时，回执中的子会话 ID 留空。官方普通对话继续使用原生 AgentLoop |
| 官方 Jobs、Skills、Storage | [原生服务](../web/native-services.mjs)注册九个带前缀的内部技能，分阶段执行，避免内部指令混入其他会话。服务重启后只从确定的检查点恢复。费用不明时阻断自动重发 |
| 原生开发工具和插件管理 | MAOE 增加跨厂商独立会审、[历史排序](../web/routing.mjs)、一次性确认、失败传播、[隔离验收](../web/engineering.mjs)、离线打包和知识选择。没有自动开放任意用户插件给付费子任务 |

现有[交付类型与限额](delivery.md#可以交付什么)继续适用。Markdown、离线记录工具、单个同步 JS 函数有专用验收。插件没有实现任意仓库无人改写、发布或全天候进程守护。自动交付可关标签页，需保留官方服务，15 分钟时限和 16,000 token 后续派发阈值继续有效。三方会审需保持连接。单次调用可能超过阈值。

## 安装、数据与回退

已在 Apple Silicon Mac 完成安装和回归。官方包要求 Node ^24.22.3 或 >=26.13.1。启动器使用项目专用 Node 26.15.1。系统默认 Node 26.4.0 保持原样，单独运行全局 DSH 时也建议使用下方 PATH。原版 `dsh` 命令升级到 0.3.0-rc.4，原先运行中的 3080 服务可继续使用原进程。官方旧版配置不做原地升级。

```sh
npm ci --prefix native/runtime --ignore-scripts --no-audit --no-fund
npm ci --prefix web --ignore-scripts --no-audit --no-fund
export PATH="$PWD/native/runtime/node_modules/node-bin-darwin-arm64/bin:$PATH"
export DSH_BIN="$PWD/native/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js"
node "$DSH_BIN" --version
"./启动 MAOE.command" --check
"./启动 MAOE.command"
```

- 通过 [启动器](../native/launch.mjs) 单独使用 `~/.maoe-independent/profile`，官方工作区与模型设置存入该目录。未把原 DSH 中所有插件、文件、账户或历史会话搬过来。MAOE 工作区和知识仍在原浏览器同源存储，任务记录沿用 `~/.maoe-independent/records` 的私有目录。数据在本机明文存储。其他同源或同进程插件属于信任边界。仅安装可信插件。
- 旧版宿主只用于回归。旧的全局安装包已备份在 `~/.local/share/maoe/dsh-0.1.1-rc.2`，只含发行包。按 Control + C 关闭当前服务后可从该路径单独运行旧版。不要让两个进程同时写同一交付库。正式插件不导入旧宿主。
- 安装期间，一次临时 npm 操作影响了 `/tmp/node_modules` 的 Puppeteer。已移开误装依赖，按原安装时间与缓存的 Chrome 159.0.8154.59 恢复 Puppeteer 26.1.0 并验证无头启动。没有原始锁文件，不能确认全部传递依赖逐字相同。
- 该流程在本机验证。另一台机器需要安装官方客户端并登录。CLI 登录与原生登录不会相互复制。升级厂商版本后请重测，尤其是授权、模型名称、计量和插件加载。

## 实测与复验

以下结果使用合成输入，不读取实际项目内容。数据量不足以判断多模型更准确或价格最优。

| 路径 | 实际记录 |
| --- | --- |
| [真实三方会审](evidence/native/ad5e91a2-0d79-43df-b301-3fefb55f2c96.json) | 6 次派发，26.013 秒，18,630 个已计量 token。甲 32/40 为 80%，乙 18/20 为 90%。Kimi 质疑测试难度，Codex 质疑条件是否一致。DeepSeek 读取五条意见后要求同条件复测。Codex 两次请求共 16,225 个 token，含客户端开销，不能把输入问题的字数当成总用量 |
| [读书记录工具回执](evidence/native/b8b1c67d-50bb-44e2-bc6c-3e903569fc77.json) | 1 次 DeepSeek 请求，196 输入、61 输出，含本机打包 1.291 秒。官方 Jobs 保存作业编号。下载的[网页](evidence/native/157c0ed4-4997-4a1b-9839-98e4f298a59b.html)已在 [Chrome 断网测试](evidence/native/artifact.txt)通过新增、刷新、完成、再次刷新。网页逻辑由本机模板生成 |
| [本机 Qwen 原生聊天](evidence/native/local.txt) | 同一道算术题，官方标准开发预设的主请求为 13,472 输入 token，[浏览器等待超时](evidence/native/standard-timeout.txt)。改用无工具的 `maoe` 预设后主请求为 144，答对并可转交。另有单独的 161 token 请求。[Ollama 原始计数](evidence/native/ollama.txt)为本机运行观测，硬件负载和缓存不同，不能推断通用提速 |
| [登录及启动](evidence/native/launcher.txt) · [确定性浏览器回归](evidence/native/browser.txt) | 未带授权请求得到 401，非 Owner 被拒。官方侧栏、返回、带入单条回复、清除草稿和防止重复外发通过。首次并行运行出现等待超时，单独复跑通过 |
| [Node](evidence/native/node.txt) · [Python](evidence/native/python.txt) | 117 项和 196 项通过。包括合成旧版记录升级读取、取消、会审依赖、原生后端和生成文件复验。初轮暴露了初始化抢占 QuickJS 时限，以及随机存储编号导致整页比较无效。已将候选函数的计时从编译开始，保留工作线程外层超时。文件复验另核对随机编号、脚本哈希和归档原文 |

两次真实云端任务合计 18,887 个已计量 token，客户端回执不一定带独立响应型号或金额。工具和验证脚本未把浏览器登录链接写入运行记录。执行真实试验需要额外显式参数，见 [试验脚本](../tools/native_trial.py)。下列命令使用测试替身、归档或本机 Qwen。

```sh
export DSH_LEGACY_BIN="$HOME/.local/share/maoe/dsh-0.1.1-rc.2/lib/bin.js"
node --test --test-reporter=spec web/*.test.mjs
.venv/bin/python -m pytest -q
python3 -B tools/native_smoke.py
MAOE_TEST_LOCAL=1 python3 -B tools/native_smoke.py
```

浏览器检查需要 Chrome 和 Python Playwright。最后一条需先启动本机空间并保持隔离 Ollama 在 11985。全新机器若没有旧版包，需另外准备旧发行包并设置 `DSH_LEGACY_BIN` 才能复验旧宿主。原生入口使用 `DSH_BIN`。

## 公开版的个人信息

侧栏使用通用称呼。需要防止模型在回复中提及本机姓名时，可在用户目录下的 `.maoe-independent/private-names.txt` 中每行填写一个要保护的称呼，限制该文件仅本人可读并重启服务。该文件不随 Git 分发。服务端会审会替换输入中未出现的已配置称呼，自动交付遇到这类输出会停止。这个过滤只检查模型返回的文本，提交前仍需核对发送内容。

发布前用暂存文件在独立目录按两个锁文件安装，启动器 `--check` 通过。仅用离线缓存时缺少 QuickJS 包，允许从 npm 补齐后安装成功。本机 196 项 Python 和 118 项 Node 测试通过。首次全新目录运行有交付断言期望 `complete` 却得到 `blocked`，另建目录按相同锁文件安装后 118 项 Node 测试全部通过，首次失败的原因未定位。历史原始模型输出中的 Markdown 换行空格为保留逐字验收记录而未改。

# 024 工程验证记录

本页记录 MAOE 主控的离线回归。基线 `9886349`，使用未发布的工作区变更。测试采用合成数据和临时 HOME，Git 仅允许文件协议。云模型、远端仓库和平台回执使用替身。原生 Git、macOS 沙箱、Node 测试、Chrome 和触摸输入实际执行。真实项目的版本、审批、调用账本及画面留在各自私有窗口。

## 复现

在已安装依赖的 Apple 芯片 Mac，从主控根目录运行。`DSH_BIN`、`DSH_LEGACY_BIN` 指向本机已安装的对应运行时，切换 HOME 前固定路径。不要向测试传入密钥或生产环境配置。

```sh
umask 077
export DSH_BIN="$PWD/native/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js"
export DSH_LEGACY_BIN="$HOME/.local/share/maoe/dsh-0.1.1-rc.2/lib/bin.js"
export PATH="$PWD/native/runtime/node_modules/node-bin-darwin-arm64/bin:$PATH"
export HOME="$(mktemp -d)" GIT_ALLOW_PROTOCOL=file
node --test --test-concurrency=1 web/engineering-ui.test.mjs web/engineering-loop.test.mjs
node --test --test-concurrency=2 $(printf '%s\n' web/*.test.mjs | grep -Ev '/engineering-(ui|loop)\.test\.mjs$') adapters/douyin/*.test.mjs
.venv/bin/python -B -m pytest -q
/opt/homebrew/bin/python3 -IB tools/relocate_test.py
/opt/homebrew/bin/python3 -IB tools/composed_ui_test.py -v
for suite in intake_smoke model_ui_smoke engineer_ui_smoke project_smoke feedback_smoke
do
  /opt/homebrew/bin/python3 -B "tools/$suite.py"
done
```

## 已核实

- 加入补返工、复核否决、沙箱和超时诊断后重新运行 Node 两批共 610 项。工程和交互套件串行 51 项，其余 Web 与适配器套件 559 项，失败与跳过均为 0。专项与全量计数不累加。

- Python 测试 231 项及 10 项子测试通过，迁移回归 17 项通过。五项界面冒烟均通过。修改显示文案后再次验证工程与反馈两个入口。Ruff 检查及格式检查通过。
- 独立移动页面测试 7 项通过。覆盖预览哈希、目录权限、禁止外链、伪造输入、相对资源、同页历史、可信触摸和 WebGL 动画。浏览器不以像素变化代替体验判定。
- 适配器构建、输出封存及准入测试通过。使用合成的编译器入口与实际隔离进程，另在沙箱内以已有 esbuild 验证了 TS 编译。没有用替身推断实装 Taro 项目成功。
- 失败恢复复现先在已保存测试回执后强制结束子进程，再使首次恢复中的云端核验失败。原状态误为 `check_usage`。修复后状态为 `interrupted`，只读取同一份回执。复放、冻结、抢占停止及补时专项 8 项通过，没有重新出题。
- 已有首版的补返工独立测试覆盖首版断言失败、无回执、恢复时诊断不匹配、仍未交付、再次测试失败、通过后单次复核与复检。额外授予的返工最多 15 分钟，不可沿用第一次实现的重试授权。
- 另以合成复核否决验证测试全部通过仍不得打包或重发。拒绝访问候选之外的文件时，隔离内调用 `stat` 及 `lstat` 得到不存在提示，读取仍被系统阻止。超时负例已创建入口并打印成功字样，主控仍返回失败且不暴露产物。相关 13 项沙箱与封存测试通过。
- 短工单与长工单分别验证补时取剩余时长和 15 分钟的较小值。到期前拒绝使用补时入口，到期后拒绝普通重试。只有原订单允许的一次实现可用。未知占用在反馈回执中保持可见，替换订单被拒绝。
- 同一验收单对两个完整原件复放失败，隔离候选两处通过。补证变化、冻结测试被替换、任一候选字节变化、未验收来源、额外字段、重复原区间、缺少依赖和越界路径被拦下。缺部署声明时只有单独离线观察可继续，原声明未改，整单保持阻断。

## 现场反馈后的补充验证

- Kimi CLI 失败只记录受限类别、耗时和是否观察到会话记录。没有收到用量时继续冻结，不能从错误码判断是否扣费。此前只有 `UNAVAILABLE` 的记录无法回溯出具体原因。Kimi 与反馈相关 34 项、重试和恢复相关 7 项复验通过。
- 依赖目录中排除的环境文件名在两次快照中必须一致。用合成外链、目录与不可复制值验证排除效果。仅跳过两项同名相对后端工作区别名，不跟随链接，复查身份和目标文本。变量表单独受限绑定，注释里的版本摘要和示例不能放宽实际语句规则。仅接受无附加参数的四向屏幕安全区函数。适配器、组装、索引和审查相关 78 项通过。另确认首次实现的恢复授权无法用于失败的返工。专项与全量测试有重叠，不能合计。

## 离线 H5 构建回归

本次保留 180 秒编译上限、进程限制、禁网和目录边界。只更新主控工作区的适配器及其测试和文档。输出目录修复版 `adapters/douyin/build.mjs` 的 SHA-256 为 `ea2a3eeba95ba3d2db86690d99e489446ef2832b9d2dfc090b7951cb3cf942aa`。这是文件摘要，未生成新提交。

1. 使用缓存中经过完整性校验的 797 个软件包在临时目录准备合成工程。真实运行 Taro CLI、helper、service 4.2.0，plugin-doctor 0.0.13，Vite 4.5.14，React 18.3.1 和 esbuild 0.21.5。首次诊断把超时缩短至 20 秒，得到 `TIMEOUT / DEADLINE / EMPTY / STARTUP`，无子进程拒绝标记。定位到 Doctor 读取远程配置规则时触发系统配置库异常，校验一直不返回。切到原生校验器内置规则后，真实错误配置返回 `BUILD / CONFIG`，没有产物。
2. 隔离下 esbuild 无法按绝对入口解析已存在的应用配置。将配置原始字节送到原编译器的内存入口后成功。没有改项目文件或包文件。若配置导入相邻 TS 文件，已复现 `MISSING_MODULE`，仍拒绝交付。未解决任意配置依赖图解析。
3. 将合成工程的 `outputRoot` 改成 `dist-h5`，第一轮修复版 `7a5a70939b3307df` 可复现 `BUILD / ACCESS_MKDIR_PROJECT`。Taro 在启动平台编译器前先建立内核输出目录。第二轮同时绑定两处输出到临时 `dist`。直接写入原目录仍被拒绝。相同错误分类也可能来自别的操作，不能由此断定其他项目的实际原因。
4. 通过正式 `buildPreview` 入口，默认目录与修复后的替代目录均完成 3 次候选校验，生成 5 个文件，共 259100 字节。静态清单摘要均为 `55001215422cca01bd0a631b8efe481d72480c750c9af1057ff94cd87643e48c`，各自的候选与证据仍分别绑定。离线 Chrome 触摸合成按钮，观察到 `demo` 变为 `OK`。`accepted` 保持为假。
5. 最终针对适配器、组装、检查、受限执行的 Node 回归 89/89 通过，无跳过。另在本轮验证移动页面测试 7/7 通过。新增集成脚本再次验证输出、触摸与非法配置。前面的 610 项是此前的全量基线，本次没有重跑全部引擎测试。

### 复现本次专项

沿用上面的临时 HOME 与固定 Node 环境。集成脚本要求显式提供临时目录中的隔离夹具，目录为 0700 且只含已准备的 `node_modules`。使用纯第三方的离线副本，禁止指向业务项目。依赖应包含上述工具链、Taro 的 React 和 H5 插件、vite-runner、Babel 装饰器与类属性插件、SWC 及本机原生依赖。普通回归不隐式扫描本机缓存。脚本不安装依赖，自动清理合成候选、输出和截图。

```sh
node --test --test-concurrency=2 adapters/douyin/*.test.mjs web/project-audit.test.mjs web/composition*.test.mjs web/project-local-tests.test.mjs web/project-tests.test.mjs
/opt/homebrew/bin/python3 -IB tools/composed_ui_test.py
node adapters/douyin/fixtures/offline-h5.mjs "${TARO_FIXTURE:?指定独立的临时依赖夹具}"
```

## 非提升依赖回归

模块诊断版摘要前 16 位为 `56f8f1ba76ee03a0`。通过两个合成例验证同一错误码可以对应不同原因。配置脚本从相邻 TS 文件导入标题时，分类为 `ESBUILD / RELATIVE / OTHER / APP_CONFIG`。在 Taro React 的 H5 工程中，Babel 插件只在 pnpm 预设依赖里存在时，分类为 `BABEL / BARE / BABEL_DECORATORS / SOURCE`。这里只处理第二类，前一类保持失败。

在上面的 797 包临时夹具中，保留 `babel-preset-taro` 4.2.0 的依赖链接，不提供工程根目录的两个 Babel 直连。装饰器与类属性插件分别为 7.29.7 和 7.29.17。两次诊断均使用同一配置、同一套文件和相同依赖摘要 `e23c4013749af3e2073c36488a846e00f2976a2b53236f3a19a64bf6184ed117`。

| 合成条件 | 实测结果 |
| --- | --- |
| 修复前 | Vite 转换 18 个模块后 Babel 找不到装饰器插件，无可用产物 |
| 修复后 | 转换 636 个模块，5 个静态文件共 259100 字节，清单摘要与两个插件均可直连时一致 |
| 不带诊断注入的集成脚本 | 页面稳定加载，触摸一次、像素变化，未自动验收。错误配置返回 `CONFIG` |
| 不兼容、已声明未安装、未解析的插件 | 拒绝交付，未产生根链接。普通项目模块仍不能直接导入预设私有依赖 |

插件只使用已封存的本地依赖。实际验证范围为 Taro 4.2.0、预设声明 `^7.24.1`、Vite React 4.7.0 的默认插件对。无任意模块搜索或全局替换。可用上面的独立夹具复现，确保两个插件在预设内可用、项目根目录没有同名直连。代码测试另覆盖直接依赖优先、保留原 Vite 插件与非 H5 配置、不在诊断回执暴露原文。

## 画布与输入回归

本轮构建器 `adapters/douyin/build.mjs` 的 SHA-256 为 `d88c6a368a43099f07e8386b397085f1d658a5ab5ab7bf5befee86965eee4a2a`。观察工具 `tools/composed_ui.py` 的 SHA-256 为 `1edfbb7b4aab92b8cf9b3950a24dc7eee6bd5f393593e23cdf2d987406e35ebc`。两者均为本地文件摘要。

沿用临时 HOME 和上述离线 Taro 4.2.0 环境。运行画布夹具还需要 `@tarojs/components` 及其 `tslib`、H5 运行时的 `style-inject` 等原有依赖。备齐后，合成夹具的依赖快照为 `21190dcfa9fea4df332307adacaa6974dba0f95e353df2b3873d77e393778431`。不读取项目目录，不执行下载。

```sh
node --test --test-concurrency=1 adapters/douyin/*.test.mjs web/project-audit.test.mjs web/composition*.test.mjs web/project-local-tests.test.mjs web/project-tests.test.mjs
node --test --test-concurrency=1 --test-name-pattern='024 compose' web/engineering-loop.test.mjs
/opt/homebrew/bin/python3 -IB tools/composed_ui_test.py -v
node adapters/douyin/fixtures/offline-h5.mjs "$TARO_FIXTURE" --canvas
```

| 同一合成输入的对照 | 观察结果 |
| --- | --- |
| 标准构建 | 页面有可测量画布，未观察到 WebGL 请求。合成页要求同时取得真实节点、宽高、矩形与图形接口 |
| 仅补测量和宿主方法的中间版本 | 诊断会话可进入就绪态，去掉诊断时有首次挂载早于子画布的情况。保留普通模式复测要求 |
| 带首次挂载等待的 `taro-canvas-host-420` | 与标准构建共用依赖、源候选和封印，产物及证据不同。诊断观察到 WebGL 返回有效上下文。禁用诊断后先等待就绪，依次触摸就绪和确认两个目标，画面变化，未自动验收 |
| 破坏配置、框架摘要不符、转换未进入输出或选择未登记模式 | 构建或范围核验拒绝。禁用诊断与禁用兼容模式彼此独立 |

画布夹具在增加手势支持前和最终回归时均输出 5 个文件，兼容输出清单均为 `a43efa0d580110c1664b9d792ead92f0200ec8b0ae5e5480310a450e6a541f0e`。普通浏览器报告 `actions=2`、`loaded=true`、`stable=true`、`changed=true`、`accepted=false`。同轮故意损坏的配置返回 `CONFIG`。该摘要只描述本机合成测试，其他环境重新生成时须重新核验。

浏览器回归曾有一次并发运行返回宽泛的 `BROWSER` 错误，单项串行复测通过。未证明具体成因。现在区分动作、截图、观察和关闭时的超时，已有策略拒绝优先。普通交互仍需在不启用诊断的会话核对，不凭受信输入、像素变化或 `rechecked` 单独认定验收。

最终专项中，适配器与项目检查 95/95 通过，工程单组装隔离 1/1 通过，浏览器测试 15/15 通过。覆盖清单失败时保留兼容标记、未就绪阻止首个及中间动作、真实按住和拖动、指令越界、离线策略与失败时不落盘。Ruff 检查与格式核验、JavaScript 语法检查和 `git diff --check` 均通过。此前的中间版本另跑过 132 项回归，覆盖范围重叠，不合计，也未将其算作最终版全量验证。

## 含框架依赖的语句复放

基于同一引擎工作区，用临时 HOME 和上面的固定 Node 环境运行。工程单、模型与远端 Git 返回均为合成替身，实际执行本地受限 TypeScript 编译、Node 测试、独立 Git 打包及候选复检。

```sh
node --test --test-concurrency=1 web/composition-fragment.test.mjs web/composition-blocks.test.mjs web/composition-replay.test.mjs
node --test --test-concurrency=1 web/project-semantic.test.mjs web/project-tests.test.mjs web/project-tests-static.test.mjs web/project-local-tests.test.mjs web/composition-build.test.mjs
node --test --test-concurrency=1 --test-name-pattern='024 body' web/engineering-loop.test.mjs
node --test --test-concurrency=1 --test-name-pattern='024 mixed' web/engineering-loop.test.mjs
node --test --test-concurrency=1 --test-name-pattern='024 compose|024 body|receipt|review|repair|reserved|withdraw|refusal' web/engineering-loop.test.mjs web/feedback-loop.test.mjs
```

改造前，含外部导入的合成宿主文件无法通过整个模块的类型检查，显式请求片段被拒绝。改造后仍保留整模块失败这个反例。显式片段复放及原有装配测试共 19/19 通过，类型与受限检查相关 35/35 通过。覆盖受测代码未调用、顶层有额外执行语句、只取部分语句、注释或字符串伪装、重复目标、原始字节漂移、源文件与候选的行数及 UTF-8 偏移不同。

合成工单依次收到出题、错误实现、修复实现和独立复核。首版失败后复用原测试。接受交付后，使用两个带外部依赖的宿主文件原位替换。两端原件均有失败断言，两端候选均通过，复检没有增加模拟调用，原件字节未变。片段模式与整模块模式生成不同封印。即使通过，`canAccept`、`build`、`interaction` 均为假。

真实性边界如下。首次执行的是从候选重取的全部语句与冻结的包装声明。另一次只在受限进程的内存中对擦除类型后的包装加入口标记，验证同一组测试确实进入函数体。入口标记只证明观察到执行，不能证明每一行被覆盖、所有分支正确或真实宿主会调用它。交付物没有测试标记。

多单合成场景首次因两端样例都缺少默认入口被结构检查阻断。把合成模块放到两端的默认入口，保留相同的结构校验后通过。原部署候选与新候选封印不同，均持有同一部署决定。新候选包含 5 处变动，2 项整模块和 2 项函数体复放均从原件断言失败到候选通过。组装没有再次请求模拟模型。配套的回执、撤单、复核否决和用量相关回归 15/15 通过，含重复的 2 条组装测试。

## 分步观察回归

后续观察工具 `tools/composed_ui.py` 的 SHA-256 为 `0a89388e124e0a6be4294d218f6e7dd12625e0666bd6fe8f1c906cb6ae7283ad`。以临时 HOME 运行 `/opt/homebrew/bin/python3 -IB tools/composed_ui_test.py -v`，21/21 通过。首轮包含 20 项，构造访问器的统计方法被 Chrome 的副作用保护拒绝，19 项通过。保留副作用拦截，在合成页启动阶段构造访问器，分别验证被动读取、拒绝副作用及不返回未授权字段。

独立边界实验在合成 Chrome 页面输入 8 步，包含按住和拖动各 6000 毫秒以及 6 次触摸。末尾等待 15000 毫秒，两个长动作实测 6013 和 6068 毫秒，全程 38.37 秒，初始、逐步和结束共 10 个读数，未签收。手势时长受页面负载影响，不证明任何具体产品中的位移、内容或性能。兼容输出仍只可本机观察。

## 失败回执与有界重试

用临时 HOME、模拟 CLI 和合成会话执行以下命令。

```sh
node --test --test-concurrency=1 web/kimi-time.test.mjs web/kimi.test.mjs web/kimi-work.test.mjs web/kimi-acp.test.mjs
node --test --test-concurrency=1 --test-name-pattern='024 reserved|024 only an expired|024 every transient|024 separate failed|024 passing frozen|024 extra repair|024 a failed reserved' web/engineering-loop.test.mjs web/feedback-loop.test.mjs
```

旧实现只报告会话存在，新增反例未能获得阶段。修复后两组分别为 30/30、8/8。检查截断、步骤结束、重试标志、未知事件、其他执行者和回合结束但未交付等情况。已失败的请求不得从完成标志推断交付、清除未知用量或再次派发。未导出已有事件原文。历史请求不回溯，新增分类仅对后续新进程有效。

## 拖动时长与真实浏览器对照

工具 `tools/composed_ui.py` 的后续 SHA-256 为 `256d3aafd0dc9c5e16cb71701f10ca11ff51f5cb469f7c1f9af70086aa9ef58d`。用 `/opt/homebrew/bin/python3 -IB tools/composed_ui_test.py -v` 运行。专门的固定时钟回归模拟每条触控指令等待 90 毫秒，比较默认逐点派送与显式按时拖动。验证两者都派送起终点，不传伪造时间戳。

另在独立离线 Chrome 合成页中，让每个受信 `touchmove` 占用主线程 90 毫秒，触摸区域关闭系统滚动。分别在新会话中从 (55,110) 拖至 (315,700)，请求 2900 毫秒。两次均开启局部计数采样。

| 方案 | 宿主实际耗时 | 页面统计的移动次数 | 结果 |
| --- | --- | --- | --- |
| 默认派送 | 6056 毫秒 | 59 | 未签收 |
| `pacedDrag:true` | 3148 毫秒 | 30 | 浏览器触摸持续 3035 毫秒，31 次派送，29 个计划点跳过，30 次受信移动，未签收 |

以上是两次具体运行，不能用于预测其他设备或应用。短于逐点派送的代价是移动点更稀疏。触摸语义依赖每个中间点的应用应保留原模式。首轮 23 项中有一项在关闭浏览器时返回 `BROWSER_CLOSE_TIMEOUT`，没有写出通过回执。单独复测同项通过，未放宽关闭时限，初次超时原因未确认。

第二轮浏览器复跑有 2 项未通过，涉及按时拖动测试与 WebGL 导航超时。期间观察到墙钟异常跳变，未证明二者的因果关系。未放宽任何时限，最后一次串行复跑 23/23 通过，用时 120.529 秒。保留三轮结果，不据此保证浏览器在高负载下始终可用。

## 独立复核否决后的恢复

合成首版通过测试，独立复核否决，返工失联。旧入口无法区分这种工单和测试失败的返工。新增 `--retry-reviewed-repair` 仅限主控，专项 3/3 通过。校验覆盖否决文本或模型被换、剩余额度不足、不同授权相互挪用、网页尝试调用、重试再次失联、再次否决与测试未通过。成功路径只追加与原返工请求逐字一致的一次实现及一次独立复核，旧的未知用量仍存在。

在受限替身调用期间把测试进程中的 `Date.now` 向前移动 90 分钟，原实现没有在模拟请求的 2.2 秒等待内发出取消信号。增加截止轮询后，重跑该项及等待补时两项均通过。未更改系统时间，未访问真实工单。该模拟只证明进程重新得到调度时的行为。

```sh
node --test --test-concurrency=1 --test-name-pattern='024 |owner-only recovery|withdrawn anonymous|anonymous ticket' web/engineering-loop.test.mjs web/feedback-loop.test.mjs web/engineering-service.test.mjs
```

在隔离的临时用户目录串行运行上述筛选，18 项全部通过，耗时 156.415 秒，无跳过或取消。使用本地替身验证状态流转和预算边界，未测试服务商在线率。相关 JavaScript 语法检查、Python Ruff 检查和格式检查、Spec Kit 前置检查及 `git diff --check` 均通过。

使用同样的文件和串行配置，把 `--test-name-pattern` 换成 `--test-skip-pattern` 执行其余用例，40/40 通过，用时 97.354 秒。两份测试记录的用例名称交集为空，这三个文件合计通过 58 项。未把专项复跑的次数计入总数。

## 未收到完整用量回执的调用次数

在临时用户目录里用合成工单复现。首次调用失联并获准恢复后，原窗口没有精确计数，两个页面的文案固定显示一次。现在用步骤编号去重，原占用和正在等待的恢复请求分开处理。原窗口只能收到计数，不能收到模型、步骤名、失败提示或主控审批编号。旧记录没有精确计数时保留文字提示，不重写历史。

隔离回归的第一次反例失败于恢复在途时缺少计数。修复后，第一次准备的测试目录通过软链接引用运行时，7 项检查中有 3 项在执行夹具时失败。替换为内容相同的本地运行时和依赖副本，7 项全部通过，未改变沙箱规则。随后三个文件的串行检查 58/59 通过，遗漏的 `engineer.css` 导致静态文件检查收到 404。补齐原样式后，服务相关 8/8 通过。

用隔离浏览器加载主控和项目接入两个页面，网络请求全部由本机测试夹具拦截，直接调用页面渲染函数。两次待核对、一次待核对、旧回执无计数、正常执行中共 8 项文案检查通过。主控与独立副本的六个修改文件逐字节一致。此处未连接用户的真实会话，也未刷新正在运行的服务。

```sh
node --test --test-concurrency=1 web/engineering-loop.test.mjs web/feedback-loop.test.mjs web/engineering-service.test.mjs
```

主控目录最终串行复跑为 59/59 通过，用时 249.360 秒，无跳过或取消。包含前述 58 项和新增的两次未回执用例。最终工程循环模块 SHA-256 前 16 位为 `986c61bb77a632d4`，此前恢复入口验证使用的 `a100fc72ece057c1` 版本尚未包含计数显示变更。

## Kimi 失败诊断与历史回执核验

查看本机安装的 `@moonshot-ai/kimi-code` 2.8.1 程序中的 `runNativeTurn`、`TurnEnded.serialize`、`toKimiErrorPayload`、`stepFinishReason` 与 `UsageAgentModel`。CLI 在检查终态前就可能输出正文。主控原先遇到非零退出时不会解析这段正文，只保留进程类别和有限会话标志，随后删除临时会话。该路径无法从残留标志还原错误码。没有完整回执时，看到会话或出现部分回答都不能核销用量。

修复前合成反例确认上游超时类别被丢弃，且带截断标志的返回可能被接纳。新版本仅保留受限的失败枚举，检查终态唯一性、模型、截断和正整数计量。工程单的单次文本调用禁用动态文件监听，保持原模型、额度、超时和禁止自动重试的约束。在本机隔离实验中原监听器曾在发出请求前因 `EMFILE` 退出，该观察不构成其他历史失联的原因证明。

### 真实 CLI 与本机服务替身

需要 Apple 芯片 Mac、项目锁定的 Node 和已安装的 Kimi Code 2.8.1。测试用临时目录、虚拟配置和本机 HTTP 服务。沙箱只允许连接指定回环端口，禁止其他网络、用户目录和子进程。未使用订阅或真实供应商。以下命令验证的是主控到本机回执的链路。

```sh
native/runtime/node_modules/node-bin-darwin-arm64/bin/node --test tools/kimi_receipt_smoke.mjs
```

| 合成条件 | 观察到的 CLI 行为 | 主控结果 |
| --- | --- | --- |
| 正常终止 | 退出 0，回合完成 | 正确读取替身指定的输入 7、输出 3 |
| 流中断 | 退出 1，有回答片段，无回合用量 | INCOMPLETE_STREAM |
| 输出被截断 | 退出 0，回合仍为 completed | TRUNCATED |
| HTTP 503 | 退出 1，回合失败 | SERVER_ERROR |
| HTTP 429 | 退出 1，回合失败 | RATE_LIMIT |

五个场景的 CLI 在本机各发送一次。只有首项留下交付正文及完整回执。四个失败节点尝试再次进入均被拒绝。测试不代表线上成功率，无法用合成错误推定历史故障的根因。

### 只读与恢复边界

初次合成核验冒烟测试缺少独立登记的空引用列表，另一个中断夹具错误保留了后续复核意见。两者均按实际时点修正夹具，未放宽绑定。用真实 Python 和 Node 入口验证已关联的独立项目可以只读核对，撤销关联后调用被拒绝。测试还覆盖运行中拒绝、历史多步失败、完整但未消费的终态、错误模型、正文或任务变更、回执冲突、非整数计量和路径异常。状态快照前后不变，无需 Git 初始化、云端核验或模型请求。核验不能重开订单，也不承诺缺失材料可恢复。

```sh
node --test --test-concurrency=1 web/engineering-loop.test.mjs web/feedback-loop.test.mjs web/engineering-service.test.mjs web/kimi-time.test.mjs web/kimi.test.mjs web/kimi-work.test.mjs web/kimi-acp.test.mjs
```

合并回归首次 92/93 通过。失败用例将时间戳的毫秒部分 `.503` 误认为服务端状态码。改为对失败记录的字段集合和枚举逐项断言，保留隐私反例。以下命令复跑 Kimi 测试和真实 CLI 本机集成，33/33 通过。两轮按用例名称去重后，工程、反馈、服务 61 项和 Kimi 相关 33 项均有通过记录。没有将两次执行相加，也没有将五个 HTTP 场景单独计为五项测试。

```sh
native/runtime/node_modules/node-bin-darwin-arm64/bin/node --test --test-concurrency=1 tools/kimi_receipt_smoke.mjs web/kimi-time.test.mjs web/kimi.test.mjs web/kimi-work.test.mjs web/kimi-acp.test.mjs
```

本次本机核验版本以文件 SHA-256 前 16 位识别。工程循环 `86eee1cd9fd02205`，只读回执 `e48ea43bc2db7625`，Kimi 驱动 `5895b99c3940626f`，终态分类 `e5ad7d264484a670`，派发器 `b98d265516a91177`，控制器 `e90dc94ba98eefbc`。未发布、未碰触其他项目源码。不得将本机对照结果表述为线上故障已经消失。

## 首次实现截断后的短实现

原恢复入口拒绝 `LIMIT`。仅在证据足以确认首次实现输出被截断时启用独立入口。新旧入口共用一次性标记和原订单额度。原实现、原测试、失败记录均保留。低推理模式由宿主通过内部参数传递，只作用于这一轮的实现。请求摘要、执行步骤、回执、重放核对均绑定推理档位，正常调用维持原摘要算法。

初次合成反例在恢复入口返回 `CHECK_USAGE`。改造后的两个专项以及网页拒绝测试均通过。覆盖篡改计量、错误阶段、篡改请求、其他服务失败、混用授权、冻结测试、独立复核、过期限制和再次截断停止。

增加一个安装版 CLI 的回环对照，原有五种情形仍验证为 `high`。第六个场景只发送一个 `low` 请求。两组均使用 `k3.1-pro`，本地配置的上下文为 65536，实际 HTTP 请求的 `max_completion_tokens` 均为 16384。低推理交付还验证了 CLI 回合的 `profile.bind`。这证明客户端参数下传和本机回执可以工作，不能证明远端对该档位的处理、实际成本或对任意任务的质量。

```sh
native/runtime/node_modules/node-bin-darwin-arm64/bin/node --test tools/kimi_receipt_smoke.mjs
node --test --test-concurrency=1 --test-name-pattern='024 |owner-only recovery|withdrawn anonymous|anonymous ticket|历史回执|unknown billing|未发请求' web/engineering-loop.test.mjs web/feedback-loop.test.mjs web/engineering-service.test.mjs
node --test --test-concurrency=1 web/kimi*.test.mjs
```

初版短实现恢复专项 3/3 通过，扩展的工程回归 26/26 通过，Kimi 替身测试 32/32 通过。实测覆盖原单已有余量、原测试和首次截断占用。新功能不追改历史归因。

## 显式选择新单实现方式

首次反例返回 `INPUT`，旧合同不支持实现档位。独立引擎副本中增加可选档位，7 项合成测试通过。覆盖默认审批不变、低档审批不同、无效值、复核次数不足、初次实现、定向返工、授权恢复、回执复放以及旧截断单的恢复边界。安装版 CLI 和回环服务的第七个场景验证首次实现请求使用 low，保留同一模型和上限。七次请求均只到达本机服务。

使用隔离 Chromium 和本机接口替身，分别在 375 和 1280 像素宽度选择默认和短实现，点击预览，核验实际请求的字段、预览文字及无水平溢出。共四次预览，未发出执行请求。未连接用户正在运行的网页服务。切换前核对无在途工单，再对八个文件逐字节比较。未修改已登记项目或重启其进程。

主控新版 SHA-256 前 16 位为工程循环 `961f2a24d6d46f99`、合同 `ef758464116572a8`、回执 `00a91f4f96e6f787`、Kimi 驱动 `e5a8af3852a40ead`、派发器 `71daa76cd96aa5c9`、主控 `64979ebfebc8a3c1` 与命令入口 `bb99c8351447054c`。上述不同阶段复测有重叠，不能按次数累加。

主控切换后，工程循环、服务权限与反馈用量定向回归 16/16 通过，Kimi 适配及回环测试 33/33 通过。后者包括一项使用安装版 CLI 的七场景回环测试。补充核验终态解析器 `web/kimi-terminal.mjs` 的 SHA-256 前 16 位为 `e5ad7d264484a670`。以上为定向离线验证，未测全仓，也不能据此推断实际云端交付率、质量或节省的用量。

## US24 和 US25　审批对照及失败复放

旧主控拒绝两种新动作，返回 `INPUT`。混有异常和断言的原始合成用例只得到通用失败提示。原报告器为防止将混合异常误认为纯断言，要求全部计数闭合且异常均为真正的断言失败。现在保留这个门槛，另外收集匿名错误类别，允许在不改变原判的情况下分别看到各项失败。

- 独立引擎副本运行项目锁、受限检查与服务权限测试 25/25 通过。工程恢复、反馈及审计定向测试 18/18 通过。覆盖登记外新增资料、登记内变动、合同目标冲突、不存在的锁、真实占用、释放、停止、旧占用、伪造异常、额外错误输出和测试计数不全。
- 用切换前的主控再生成一张合成旧单。新入口在独立临时目录复放，首轮定位到混合断言和运行异常，第二轮为单独断言。两版的筛选诊断均与旧记录一致。删除合成源目录之后，直接调用引擎复放仍可运行。正式 CLI 要求项目登记及目录身份有效。
- 篡改测试正文、第一版请求、第二版正文、首轮诊断或末版检查点均被拒绝。原始工单文件摘要、修改时间及派发计数保持不变。新旧运行均使用本机假驱动、真实受限测试进程和临时 Git。没有访问实际业务订单。
- 在本机主控再次运行两个 CLI 入口、完整性、隔离、失败分类及网页拒绝测试，5/5 通过。各阶段有重复覆盖，不合计为总用例数。

主控 SHA-256 前 16 位为 `tools/lab.py bba19b508d0bebe0`、`web/engineering-loop.mjs 543547ec0eeaf889`、`web/engineering-contract.mjs 814b1a066dd6bee7`、`web/engineering-failures.mjs 82e03d6df9f2adf5`、`web/project-lock.mjs 7d66360204b4d6ce`、`web/project-tests.mjs 1387a52a822a4980`。前文不同阶段摘要仅表示当次校验。

独立模块与组装复放另测 11/11 通过，覆盖匿名断言、真实加载、双端范围和类型门槛。

## US26　旧审批索引差异分类

新增动作前相同请求返回 `INPUT`。隔离副本的 CLI、基线、漂移和权限定向复测 4/4 通过。项目接入、索引、项目锁和服务权限 40/40 通过。主控切换后，原有回执与短实现恢复、三个只读入口、异常分类和权限定向回归 10/10 通过。

合成样例分别验证完全相同、旧清单可用、缺清单但有正确历史文档摘要、摘要错误、文件数变化、等数量替换、篡改旧快照、两次检查期间持续改写。若两次检查都显示不匹配，但当前绑定继续变化，仍返回 `CHANGED`。工具不输出文件名、实际摘要、项目名、测试正文或新审批。只读差异定位并未实现或授权基线迁移。

最终 SHA-256 前 16 位为 `tools/lab.py 3fb0f9d780e54a73`、`tools/engineer.mjs cbf02967d4b35e48`、`web/engineering-loop.mjs f6c8f9e896c4c75c`、`web/engineering-contract.mjs cf92717fd554109e`、`web/engineering-drift.mjs 694d03023204405c`、`web/project-proof.mjs a2424d4eb36185a0`、`web/intake.mjs 03873f0f5f1e0a0d`。失败复放、锁和受限检查器文件自 US25 后未变。

## 限制

- 受限复放要求可独立运行的单模块和可验证的测试加载证据。当前构建器仅覆盖离线 H5 和已有依赖，不能替代另一平台入口、登录态、设备或特定 SDK。
- 兼容构建只匹配已核对 SHA-256 的 Taro H5 代码。仅为本机独立观察，不能代替标准版冷启动。等待只作用于单个已挂载容器下的真实子画布，不修复缺失容器、零尺寸或任意异步资源。
- 仅在本人逐单同意后使用补时入口。工具可限制次数与时长，不能替人判断授权或查明供应商没有返回的用量。未知用量不能计作零。
- 未执行真实云端模型请求、安装项目依赖、上传、平台提审或发布。上述范围专指引擎合成回归。独立项目的实单由其专属窗口执行，不在本报告中摘录。

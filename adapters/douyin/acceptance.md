# 兴趣卡验收适配器

主控从 `web/adapter-registry.mjs` 选择适配器。验收只使用已登记的目录和文件，业务代码、网页及模型无法传入可执行程序、工作目录、素材上传指令或通过回执。这里的验收命令独立于旧版 Rust 队列，不调用写入、同步或发布接口。

## 怎样读结果

| 结果 | 可证明的范围 |
| --- | --- |
| `structure.ok` | 卡面和落地页有可识别入口，已识别的静态路由、展示配置和本地素材引用在候选清单内。 |
| `native.commandPassed` | 官方 CLI 对绑定的沙箱返回完整校验完成且退出码为零。平台检查的代码仍可能与候选不同。 |
| `native.versionObserved` | 在校验前后的平台状态中观察到同一个可比较的修订标识。仅有这个标识不能证明候选文件一致。 |
| `native.verified` | 全量命令通过、绑定和同步状态一致、全量回执与状态指向同一版，且回执中的文件路径集合及每一项 SHA-256 与宿主候选清单完全一致。 |
| `native.screenshots` | 另外授权预览后，核对本轮三张 PNG 的位置、文件类型、块校验、尺寸和 SHA-256，保留各自摘要。未评价画面质量。 |
| `native.interactive`、`native.device` | 官方命令独立运行时始终返回 false。整项目终验还需由受信设备验收器提供同版证据。 |

结构检查只解析字面配置，不执行项目脚本。支持卡面和落地页各自的 `index` 入口，或 `app.config.ts`、`app.config.js`、`app.json` 声明的 pages 与分包页面。动态路由、缺少静态入口、未登记的页面、不可解析的展示配置会阻断验证。素材检查仅覆盖可识别的字面路径。远端素材不下载，动态拼接和平台来源仍需独立核实。整体验收要求登记 `config/card-routing.json`，其中 `server_deploy_mode` 必须明确为 `none` 或 `vefaas`，且未处于切换中。只检查声明，不推断该用哪个值。旧登记缺失该范围时可按授权单独补证。

## 受信主控的调用顺序

1. 主控持有项目锁，核对登记、Git 和 GitHub 身份，读取本次文件清单并组装一次性候选副本。宿主入口 `node tools/project-audit.mjs <登记标识>` 默认只做候选检查。该入口仍检查 GitHub，完全离线的测试使用下方合成夹具。
2. 只有明确获准调用平台时，才运行 `node tools/project-audit.mjs <登记标识> --platform <上次结果的base>`。要同时取三份预览证据时，把 `--platform` 改为 `--preview`。每次只针对一个指定摘要和项目。摘要变化须重新检查。
3. 宿主从独立配置目录的 `bin/interest-card-cli` 提供程序。如官方包缺少运行依赖，仅可选用固定 Homebrew 位置、包名和版本完全相同且直接依赖完整的官方包。解析器拒绝任意 PATH、工程脚本和版本漂移。程序及真实目标须位于源目录与候选目录外，需可执行且组和其他用户不可写。由官方 CLI 管理登录，适配器不复制或记录凭据。宿主负责确认安装来源。
4. `stage` 只在全新独立的私有目录里创建 `.dycard`，按版本 1 和平台 ext 的约束，从原件重建 projectId、conversationId、platform、remoteRoot、version 五项。拒绝重叠目录、链接、目录替换、已有目标及绑定不符。其他元数据、缓存和账号不复制。CLI 在单独的绑定目录工作，候选文件与同步清单都不放入该目录。临时目录显示干净不能证明本机和云端一致。
5. `verify` 需要同一进程内 15 分钟有效的一次性授权、`authorize: true` 和宿主冻结的 `manifest`。依次调用官方 `upgrade --check`、`status`、`verify --full --timeout 600`、`status`，固定要求 JSON。版本过旧、未登录、未同步、冲突、状态漂移、校验未完成、超时或取消均停止。主控不重试，不升级、拉取、上传工程或发布。官方工具自身可能唤醒服务、安装预览运行时或发送技能同步消息。上述操作均需要独立授权。
6. 严格预览只在同版证据齐全且另获预览授权时执行。使用两个独立的随机会话，分别用 `browser open`、`shot`、`close` 获取整卡、卡面和落地页。落地页先等待 8 秒，再核验 CLI 的稳定性判断。该判断不保证动画、网络和全部内容加载完毕。核对协议、动词、会话、页面、区域及 PNG 数据，随后再检查平台状态。主控清理候选与绑定副本，完整的三张截图保留在返回的 `previewDirectory` 私有临时目录，文件为 `card.png`、`face.png` 和 `landing.png`。仅供所有者目检，不进入仓库。
7. 需要观察现有沙箱时单独使用 `--sandbox-preview`。它不会将任何结果升级为候选验收。已确认同一绑定且明确返回完成状态和非零退出码的校验失败，仍可采集画面并返回 `blocked`。遇到离线、错误绑定、取消、状态漂移或未知失败则停止。即使 `sandbox_checked` 也不能证明本机候选在沙箱运行。

## 缺少逐文件证据时

适配器只接受来自受信 CLI 的全量校验回执。回执的 `data.manifest` 必须是非空数组，每项有精确的相对路径 `path` 和 64 位小写十六进制 SHA-256 值 `hash`。排序不影响结果。额外文件、遗漏文件、重名、大小写或 Unicode 别名、哈希不符都会阻断。回执还需要与前后状态相同的版本字段和值，例如 `remoteRevision`。

这是 MAOE 的验收条件。当前离线资料没有确认官方 CLI 提供该清单和修订号。严格模式下若只拿到命令成功的证据，返回 `commandPassed: true`、`verified: false` 和具体缺口，跳过截图。不能用稳定的远端 HEAD、本地清单或事后拉到的另一份文件补证。合成正例只验证这份证据格式的处理逻辑。

## 026 整项目同版终验

仅在所有者已授权本项目的原生操作后使用。单个工程单执行 `python3 -IB tools/lab.py engineer "$PROJECT" --accept-native "$APPROVAL"`。多个已验收工单组装时，先在 `--compose` 预览、确认并复检同一封印。需要终验时使用 `--compose-native "$APPROVAL"`，标准输入沿用完整组装请求并显式设置 `confirm` 为同一封印、`check` 和 `native` 为 true。禁止同时启用 H5、观察模式或片段复放。普通 `--compose` 不会解释材料中的平台授权。两个终验入口均可能唤醒官方服务，均不上传、发布或自动重试。

1. 所有者须先核实独立验收器的身份，将它的 Ed25519 验签公钥放在所有者主目录的 `.maoe-independent/acceptance/<登记标识>/verifier.json`。内容为 `{"schema":1,"publicKey":"<44 字节 DER SPKI 的标准 Base64>"}`。从 `.maoe-independent` 到项目子目录均只允许本人访问，目录权限 0700，文件权限 0600。私钥只留在独立验收器，不进入 MAOE、本机项目或模型。引擎不会自动创设信任。无配置时在调用官方命令前返回 `VERIFIER_REQUIRED`。
2. 首次终验先重组候选、复跑冻结测试并核对受信版本。官方校验进程、外层回执、完成标记和内部退出码均须通过，必须有校验前后及全量回执一致的修订标识。超时、负退出码、冲突信号、出现且不符的逐文件清单均不允许继续。只有确实缺少 `manifest` 字段时，才可以由另一方同版全量回读补证。
3. 返回 `WITNESS_PENDING` 时，主控在上述私有目录写入 `<scope>.request.json`，包含随机 nonce、验签公钥摘要、候选及版本的联合摘要、必测表面和 45 分钟时限。该文件没有答案、原件、测试正文或凭据。独立验收器依据自己核实的平台身份，读取同一修订的实际全量文件，在同一产物上完成构建、类型检查、真机实测并保留独立原始记录。禁止把本地候选的文件清单当作远端回读。未接入受信设备或缺少权限时保持阻断。
4. 验收器将 `<scope>.proof.json` 写入同一私有目录。文件为 `{"payload":{…},"signature":"…"}`。签名覆盖 UTF-8 编码的 `JSON.stringify(payload)` 原字序，不加换行，采用 Ed25519，结果为 64 字节的标准 Base64。整文件上限 64 KiB。所有摘要用小写十六进制 SHA-256，时间用 Unix 毫秒。以下字段均必填，不接受额外字段。

| payload 字段 | 取值与计算 |
| --- | --- |
| `challenge` | 对解析后按原字段顺序紧凑序列化的请求对象取摘要。 |
| `started`、`finished` | 在本次请求时限内实际发生的起止时间，结束晚于开始。 |
| `readback` | `kind` 为 `remote`。按 UTF-16 码元升序排列远端全部相对路径，每行对象为 `{path,hash}`，hash 来自文件原始字节。对整行数组的 `JSON.stringify` 结果取摘要作为 `manifest`。另写入文件数 `count` 和同版摘要 `revision`。 |
| `readback.revision` | 对 `JSON.stringify([projectId,conversationId,字段名,字段值])` 取摘要。按 remoteRevision、remoteCommitId、remoteHead、remoteVersion、revision、commitId 的顺序选首个有效字段，数值与字符串须保持原类型。 |
| `device` | 只接受 `physical-ios` 或 `physical-android`。 |
| `build` | 实际产物摘要 `artifact`，类型检查 `typeCheck` 为 `passed`，`status` 为 `completed`，`exitCode` 为 0。 |
| `steps` | 2 至 64 条受信动作。每条包含 `surface`（至少覆盖 face 和 landing）、`action`（tap、drag、swipe 或 hold）、不同的 `before` 与 `after` 状态摘要、独立判据摘要 `assertion`、`result` 为 passed、同一个 `artifact` 摘要。不得重复使用同一状态变换。 |

5. 在时限内经授权再次运行同一终验入口。主控重新核验工单、组装、官方回执与版本，验签并比对远端回读，复查原件与候选，再以独占方式登记一次性消费。仅 `accepted` 表示当前登记范围内通过，回执不含发布权限。过期、变更或已消费时停止，保留历史证明与消费记录，须由所有者归档旧请求和证明后另行核准。发生写入中断时也不可删除消费记录再试。

失败时 `next` 区分核对平台、验证设备、核查信任、重新规划和定向修复。只有本单允许写入范围内可定位的展示配置或 CSS 结构缺陷可在原订阅和原返工预算内自动返工。原生检查失败不自动扩大工单、付费或重新调用模型。验签能证明登记验收器对这组记录负责，实际行为的真实性依赖外部验收器自身的采集和密钥保护。仓库不提供真机驱动或代签服务。

`protectedPath` 将平台脚本、敏感文件、工具配置和依赖清单排除在自由写范围之外。最终可读可写权限还必须满足宿主政策。`plan` 只生成待批准的依赖增删和素材转存参数。只允许指定目标、普通包名或固定版本，素材只接受 `.tmp/` 内的白名单媒体路径。没有执行器，执行前需独立核对项目、用途、来源、实际格式、尺寸、大小及授权。

## 合成回归

在主仓根目录使用内置 Node 和临时 HOME。测试启动的可执行文件是合成 CLI，GitHub 远端也是替身。测试不使用真实卡片、平台账号、网络或计费模型。

```sh
scratch="$(mktemp -d /private/tmp/maoe-card-test.XXXXXXXX)"
env -i HOME="$scratch" TMPDIR="$scratch" PATH=/usr/bin:/bin \
  native/runtime/node_modules/node-bin-darwin-arm64/bin/node --test adapters/douyin/*.test.mjs
```

回归范围包括过期摘要、保护路径、冒用绑定、未完成的全校验、待同步状态、校验中变更、伪造或重复截图，以及宿主从登记、组装到清理的过程。实际平台的沙箱与候选同版、交互和真机结果需另行验证。

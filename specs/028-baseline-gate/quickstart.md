# 028 窗口操作

只用受信主控的 `tools/lab.py engineer` 入口。先核对工具树、隔离副本和本项目登记、原件、GitHub 及授权。工作副本已改动、活动冲突或版本不一致就停下。不要切分支覆盖改造。旧单、旧审批和未知占用原样保留。

## 原版先验适用范围

仅适用于可逐字提取、没有宿主依赖的完整 TS 语句块。源文件是已有 .ts、.mts 或 .tsx 宿主中的一个函数体或其中一段完整语句。最多两个已登记宿主，要求同一行号同一内容，各自仅出现一次。片段内不能有 JSX。引擎只执行受限的匿名包装，不能把组件渲染、页面到达或云平台验收计入这一步。

示意合同如下。替换占位符并沿用实际单项授权，勿把占位符原样派发。只允许匿名接口和行为目标，所有本地路径放在 local。模型会收到目标、匿名模块及派生测试名。不要在会外传的目标或文件名中放入原文、真实项目路径或身份。

```json
{
  "project": "<登记键>",
  "goal": "按给定增量更新计数，支持零与负值。函数头必须为 export function update(r:{n:number},x:number):void {",
  "sourceMode": "contract",
  "acceptance": "patch",
  "files": ["src/update.ts"],
  "context": [],
  "local": ["src/scene.tsx"],
  "red": {
    "header": "export function update(r:{n:number},x:number):void {",
    "first": 4,
    "last": 4,
    "beforeHash": "<原片段 SHA-256，64 位小写十六进制>"
  },
  "subscriptions": {"kimi": 2, "codex": 3},
  "maxRepairs": 1,
  "timeoutMs": 1800000
}
```

按 UTF-8 原字节以 LF 分行，从 1 起闭区间取行，保留行间 LF、缩进和 CR，末行不含 LF。header 必须逐字出现在匿名目标中，单行具名 export function 显式 void，或异步宿主的 export async function 显式 Promise<void>。形参只用必要的公开接口。头尾由宿主拼接，旧语句只在本地原样取用。不要改写原函数去迁就测试。若不能无损表示，反馈匿名形态并停在预览前。匿名新模块与其同目录 maoe.test.mjs 必须均不存在。已有范围的真实组件、样式或其他调用点不能当成已修改。

## 预览、试排和复验

1. 用 `python3 -IB tools/lab.py engineer "$ID" < "$CONTRACT"` 新建预览。原预览不含 red，不能补字段沿用原摘要。新单权限必须独立成立。部分检查涉及 GitHub 核验，遇到远端拒绝禁止绕过。
2. 用 `python3 -IB tools/lab.py engineer "$ID" --audit-route "$SHA"`。先看 match、activity、route.available、route.possible 和 route.sequence。只对未启动预览试排。exit 2 表示未确认可用。临时目录与 CLI 登录探针可能启动，工程单、预算、历史不变。该检查不代表远端授权、实时余额、未来资源预留或反馈不重复。
3. 只在当前许可之内，用 `python3 -IB tools/lab.py engineer "$ID" --approve "$SHA"` 一次。引擎再核验版本、原预算及关联反馈。测试由云端独立生成，必须具名并直接从相对文件导入、每例实际调用，再断言可观察结果。预期不能抛错的行为应以断言判定。旧版确实出现可复核的断言失败才交给不同模型实现。同组测试通过后仍需独立复核。计量缺失停在 check_usage，禁止重发。不要把例外审批视为通用许可。
4. 用 `--status "$SHA"` 看状态、baseline、步骤、返工与用量。无真实断言、原版通过、加载或环境失败都不能触发实现。只有实际成品、冻结断言、独立复核和可核用量均成立时才按原流程复检并 `--accept "$SHA"` 局部交付。
5. 用 `--compose "$SHA"` 传入 `{"base":"<binding.version>","blocks":[{"order":"<SHA>","source":"src/update.ts","targets":["src/scene.tsx"],"first":4,"last":4,"beforeHash":"<同上>","pickFirst":2,"pickLast":3,"fragment":"body"}]}`。pickLast 是成品实际函数体的末行号，须包含完整函数体。先预览，核对 seal 后加 confirm 同封印装配，再保留 confirm 加 check 为 true 复验。不能用普通 --replay 映射成其他整文件。
6. 只在隔离候选做同版构建、交互、缺陷对照、适配器和必要平台复检。纯片段或兼容模式成功只能计入局部证据。没有额外授权不得上传、替换原件、发布。

## 订阅及汇总

以经核验的账号关联确定宿主。专用登录只认该宿主私有目录 .maoe-independent/kimi-subscription 下的官方 .kimi-code。仅由本人完成原套餐登录。存在专用目录但配置不安全或不可用时拒绝路由。不会切换 API、读取或打印密钥。探针仅让官方 CLI 在临时断网沙箱读取自身授权与目录，检查唯一受管 OAuth 提供方及明确模型别名，不向 ACP 发 prompt。执行时保持显式指定模型并核对真实返回，默认别名不等于实际模型。目录可见性不能证明套餐剩余量。

主控可用 `python3 -IB tools/fleet_check.py --release "$RELEASE" --since "$EPOCH_MS" "$ID"` 按明确项目列表检查。按预览创建时间筛选，旧冻结另列。只核本机元数据，不能替代各单真实验收。

## 出题与返工

新建且需要生成测试的预览绑定 `utf8-8000-v1`。单字段 JSON 解码后的完整源码目标为 5,000 UTF-8 字节，上限为 8,000 字节。模型可能超限，收到有效用量仍计入原单。超限返回 `TEST_BYTES`，不会裁剪测试、授权第二次出题或转入实现。返工仍用冻结测试，在受支持且有完整分类的失败中，反馈先列出全部失败编号，随后保留有限详情，总长度不超过原有 1,600 字符。旧工单继续使用原协议。

```bash
python3 -IB tools/lab.py engineer "$ID" --audit-test "$SHA"
```

仅核对匿名、无上下文、唯一一次出题即协议失败的终态。请求、原模型、计量和应答摘要必须相符。返回 `readOnly=true`、`authorized=false` 及原因。仅 BYTES 给出实际字节和限制。不输出测试正文，不执行或改写历史。旧协议目录或续作占位不会因协议更新获得新额度。

## 离线装配的显式依赖

仅在原审批允许只读取用相应非敏感本地材料时使用。核对 Git 跟踪、登记根和原件，收集每个被遗漏文件的原始字节 SHA-256。不能将目录、通配符、凭据或不明配置作为输入。向原有 `--compose` 的 JSON 追加如下字段，先列父节点。示意值不能原样执行。

```json
{
  "localImports": [
    {"from":"src/page.ts","path":"src/config/palette/index.ts","sha256":"<入口原始摘要>"},
    {"from":"src/config/palette/index.ts","path":"src/config/palette/blue.json","sha256":"<数据原始摘要>"}
  ]
}
```

- 主控核对已登记根、相对路径、文件身份、逐个摘要和装配前后的静态导入。清单最多 12 项。父节点必须已在原版本证明中，或是清单上先前验证的条目。没有自动补读。导入字符串、注释、计算路径和有歧义的省略扩展名不能证明导入。
- 适配器仅允许指定目录下的静态数据、引用同目录 JSON 的表入口和最多一个受限解码模块。入口引用必须完整。单份 JSON 至多 128 KiB，单份 TS 或 JS 至多 32 KiB。不支持任意厂商代码、外部加载或任意配置文件。
- 保持原工单、base、blocks 和其他构建输入不变。首次预览不带 confirm，核对 `localOnly`、`boundImports`、变动和新 seal。再按本地授权同清单加 confirm 装配，保留 confirm 加 check 复验。如已有构建权限可再加 h5。清单不兼容 native。补充文件不进模型、不改原件和登记，原候选仍保留。主控可能只读查询 GitHub 以核验仓库身份，候选构建与 UI 在隔离环境中进行。
- TS 宿主内特定静态着色器十进制数可在装配语法检查时逐个证明。只有隐私复扫使用临时掩码，解析和实际候选仍用原字节。通用读取和外发过滤不变。结构通过、局部复放或 H5 构建不能代替卡面、实际交互、平台和设备验收。

## 只读表查询与失败定位

静态表入口支持同一端 src 内可擦除的相对类型导入，以及受限常量、具名查询函数、属性读取、可选链、空值合并和有界语法中的 map / find。类型导入只检查拼写和相对范围，不打开目标，不证明类型正确。验收时只做静态分析，应用仍须独立构建和运行。循环语句、任意调用、动态执行、原型和外部宿主能力不在许可范围内。

装配失败可按固定类别区分。LOCAL_IMPORT_SET 表示传递导入清单不符，LOCAL_IMPORT_TABLE_SYNTAX 和 LOCAL_IMPORT_TABLE_POLICY 表示入口语法或允许的结构不符，LOCAL_IMPORT_DATA_POLICY 表示数据未过检查。解码器涉及二进制、Worker 或不受支持的运行方式时停在 LOCAL_IMPORT_BINARY_WORKER 或 LOCAL_IMPORT_DECODER_POLICY。不要删代码、降级安全检查或将被拒材料转为模型上下文。

若离线页面已失败且浏览器关闭异常，保留失败分类，按 UI_ENVIRONMENT 停止自动返工。关闭异常也不能把尚未完成的验收标记为通过。

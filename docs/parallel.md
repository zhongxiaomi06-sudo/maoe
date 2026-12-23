# 一个主仓，多份项目工具

主窗口负责登记、跨项目复盘与公共版本。每个项目保留自己的代码仓库，另有一份可单独改动的 MAOE。一个产品出问题时，先在它自己的工具副本复现。产品修复交回产品仓，通用改进单独交给主仓审查。

已登记在对照目录，但工作区另有正式目录时，先看[保留历史迁移登记](relocation.md)。不要重新注册同一 ID 或直接编辑绑定文件。

## 从 GitHub 安装

当前双击入口在 Apple Silicon Mac 验证。需要 Git、Python 3.12 和 uv、npm、Node 24.22.3 以上的 24.x 或 26.13.1 以上版本。请在已检出的 MAOE 仓库根目录运行。尚未合并的功能需先检出对应 PR 的提交。

```sh
uv sync --extra dev --frozen
npm ci --prefix native/runtime --ignore-scripts --no-audit --no-fund
npm ci --prefix web --ignore-scripts --no-audit --no-fund
npm ci --prefix tools/spatial --ignore-scripts --no-audit --no-fund
export PATH="$PWD/native/runtime/node_modules/node-bin-darwin-arm64/bin:$PATH"
"./启动 MAOE.command" --check
"./启动 MAOE.command"
```

双击 [启动 MAOE.command](../启动%20MAOE.command) 进入 DeepSeek Harness，点「MAOE · 项目调度」。主窗口端口 4857。新安装没有本机账户、业务目录和历史队列。可选本机推理与媒体接口见[启动说明](desktop-startup.md)。发布的 Python 包只含 Python 引擎，完整宿主使用 Git 检出目录。

## 两个项目分别开工

登记前确认 Apple 芯片 Mac 上的 GitHub CLI 已登录，主控使用 /opt/homebrew/bin/gh。每个项目必须独占一个 GitHub 仓库。登记、恢复、创建副本、关联和启动项目时会检查本地 Git 与远端。缺少 Git 就初始化，完全没有远端就为当前账号创建私有空仓。保留原有仓库和可见性，不能覆盖已有地址。命令不会替你推送源码。详见[工程交付与 GitHub 管理](engineering-loop.md)。

在主仓的另一个终端执行。示例假设两个可信的产品目录都有 src 和 README.md，实际请换成各自的目录与索引范围。ID 只使用小写字母开头的英数字、下划线或短横线，至少两个字符。已有登记先用 list 核对，不重复登记。

```sh
node tools/intake.mjs list
node tools/intake.mjs register maoe "$PWD" MAOE README.md src native web tools tests
node tools/intake.mjs register demo-a "$HOME/work/demo-a" 项目甲 src README.md
node tools/intake.mjs register demo-b "$HOME/work/demo-b" 项目乙 src README.md
python3 -B tools/lab.py create demo-a
python3 -B tools/lab.py create demo-b
```

创建时只复制已提交的 MAOE 版本和锁定的 Node 依赖。主仓有未提交代码时，这些代码不会进入副本。主仓登记与当前业务源码摘要不一致时先核对差异。打开每份副本外层的「启动.command」或分别在两个终端运行 `python3 -B tools/lab.py run demo-a` 和 `python3 -B tools/lab.py run demo-b`。每项都可以单独停止。

| 工作位置 | 可以做什么 | 不应带入 |
| --- | --- | --- |
| 主窗口 | 管理登记和版本、看引擎问题分类、审查 PR | 业务改动和待验证工具实验 |
| 各产品仓 | 产品代码、内容、素材、项目专用规则与验收 | MAOE 副本、其他项目或共享账号 |
| `~/.maoe-labs/<id>/tool` | 改 MAOE 并用合成样例测试，Git 分支不含项目名 | 原项目正文、提供商凭据、运行日志或真实客户样例 |
| `~/.maoe-labs/<id>/home` | 专属 DSH 配置、会话、记录、临时文件和反馈 | Git 跟踪或上传 |
| `~/.maoe-independent/intake` | 主登记、版本摘要和本机证据索引 | 产品备份或替代 Git 的版本库 |

主窗口能显示绑定基线、索引差异和启动命令。基线指创建或更新副本时的工具提交。查看未提交改动、实际 HEAD 和分支，运行 `python3 -B tools/lab.py status demo-a`。需要 Python 引擎时在副本 tool 内独立执行 uv sync。副本停止后，在主仓运行 `python3 -B tools/lab.py check demo-a`，确认变更后用 save，交接文件可用 handoff 更新。主登记用 `node tools/intake.mjs check demo-a` 及 save 单独接受版本。两边都只保存结构摘要，源码恢复依赖产品仓本身。

## 测试期间保护项目

主控在派单、执行、复检和更新副本等互斥操作中自动占用对应项目。其他项目可同时运行。同一项目被占用时，冲突操作会返回 `BUSY` 或提示稍后重试。历史、停单和只读查询仍可使用。手动测试或外部检查前，可在主控另开终端执行以下命令，将 demo-a 换成已登记的项目标识。

```sh
python3 -IB tools/lab.py protect demo-a
```

看到已进入保护的提示后开始测试。按回车或关闭该终端即可释放。这个命令只持锁，不执行输入的命令。锁按项目根目录的设备号和文件号区分，由本机内核在进程退出后释放。不要手动删除锁文件。旧版本遗留的同名锁目录会阻止继续操作，须先核实旧进程。更新主控后请在空闲时升级旧副本并重启，旧进程和第三方工具不会自动遵守新锁。

只读比较请从新版主控运行 `node tools/intake.mjs check demo-a`，或对副本使用 `python3 -IB tools/lab.py check demo-a`。前者核对主登记，后者核对副本登记。新版只读比较不创建登记锁，读取前后会复核登记。主控的副本检查、保存和交接统一走主控代码。直接运行旧工具的通用检查仍可能把新版曾用于写操作的零字节锁文件当成占用。请改用上述入口，切勿删锁。

本保护覆盖参与协议的 MAOE 入口，无法阻止外部编辑、独立的 Git 进程或跨电脑操作。索引缓存单独刷新也可能让原审批失效，请重新核对。未纳入登记清单、未选入合同且未反映到 Git 基线的文件变化可能无法发现。测试记录仅在结构、Git 基线和报告同时有效时可用作当前证据。历史记录不会补签。

## 反馈和 PR

1. 项目窗口记录操作、预期、实际差异，选择「提交引擎待复核」。正文只在本项目保存。主窗口选择「MAOE 自身」查看编号、受控类别和时间。索引未对齐时先核对版本。需要主控处理时从原编号[起草工程单并回看复检状态](engineering-loop.md#从反馈进入工程单)。汇总仅在同一台机器上读取，每个转交目录限 4096 项。
2. 在此项目的 tool 目录提交通用修复与最小合成回归用例。使用 GitHub 隐私邮箱。回到主仓运行 `python3 -B tools/lab.py review demo-a`。它逐提交检查范围、私有路径、部分敏感特征、文件类型和邮箱，不联网。人工还要核对完整提交历史、作者名、差异和跨项目回归结果。扫描无法辨认所有业务内容。
3. 已核对可公开的完整 SHA 后，执行 `python3 -B tools/lab.py pr demo-a --approved <完整SHA>`。这一步会联网推送该提交并通过 GitHub CLI 创建草稿 PR。需已登录 gh 且有写权限。远端必须与主仓相同，当前 main 必须等于副本基线。推送后建 PR 若失败，分支可能已经公开。主窗口复核通过后才决定合并。
4. 更新主仓的 main 后，在主仓对空闲副本逐项运行 `python3 -B tools/lab.py refresh demo-a`。只接受干净主线和副本，支持快进或已手工整理在新基线之上的提交。分叉、依赖锁变化或历史被改写会拒绝覆盖，需单独核对。没有自动升级正在做事的窗口。预合并副本应在主线保留基线提交后再发布改进。

## 运行边界

- 未关联副本默认禁用模型。已关联的项目从[可信主控](project-models.md)加载模型、配音和受限媒体工具，保留项目独立 HOME。使用 `--offline` 禁用模型时，主控仍须在启动前联网验证 GitHub。研究材料仅限绑定目录。索引清单控制结构检查。共享平台队列、其他项目选择器和联网检索在副本内受限。
- 只有明确配置了该副本的独立账号并决定使用时，才运行 `python3 -B tools/lab.py run demo-a --models`。真实模型的工具和计费需另核对。主登记停用会阻止重新启动，主控也会定期核对绑定并停止失效副本。已经发出的外部请求不能保证撤回。
- 不同端口、进程、用户数据和 Git 克隆用于隔离可信的本机项目。同一系统账户仍能访问其他目录，副本代码和第三方工具并未降权。外部同事应各自克隆、使用自己的操作系统账户与凭据，靠 PR 协作。不要共享 DSH 登录地址或把本机端口暴露到网络。
- 为防止浏览器复用历史数据，保留每个项目的独立端口与私有目录。删除并重用端口之前需清理该来源的浏览器存储。

[接入、证据与停用](项目接入与隔离.md) · [验证范围](../specs/018-unified-maoe/validation.md)

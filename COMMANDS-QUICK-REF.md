# MAOE 命令速查

[006 官方宿主与登录](docs/native.md) · [自动交付](http://127.0.0.1:4827/maoe/#delivery) · [用自己的想法试一次](docs/delivery.md#第一次使用) · [安装、离线复验与费用](docs/delivery.md)

新环境先安装 `npm ci --prefix native/runtime --ignore-scripts --no-audit --no-fund`，在仓库根目录运行 `npm ci --prefix web --ignore-scripts --no-audit --no-fund` 安装隔离验证依赖。`node --test --test-reporter=spec web/*.test.mjs` 使用替身与归档。`node tools/recheck.mjs 路径/solve.mjs 路径/cases.json` 本机复验下载的函数。

网页从 [启动 MAOE.command](启动%20MAOE.command) 进入。[三方接入、测试与费用边界](docs/council.md) · [回看会审](http://127.0.0.1:4827/maoe/#sample) · [发起会审](http://127.0.0.1:4827/maoe/#council)

Python CLI 安装后直接使用 `maoe`，在源码目录可加 `uv run`。

| 命令 | 用途 |
|---|---|
| `maoe config` | 查看默认配置 |
| `maoe run demo` | 执行内置订单对账 |
| `maoe run orders --input examples/orders.json --json` | 指定本地数据，输出结构化结果 |
| `maoe run "目标" --model qwen2.5:7b -v` | 显式启用本机模型，将事件输出到 stderr |
| `maoe run demo --stop-after 2 --json` | 在两个节点后暂停，取 task_id |
| `maoe resume RUN_ID` | 校验并继续，已结束时只读返回 |
| `maoe inspect RUN_ID --json` | 校验产物，读取事件和结果 |
| `maoe plan "Python 目标" --json` | 静态估算，工具调用为零 |
| `maoe benchmark -p all --strategy all --repeat 3` | 离线运行两题、三策略、五配置 |
| `maoe benchmark-local --model qwen2.5:7b` | 本地真实推理与独立答案核对 |

用 `maoe run --help` 查看预算、上下文与并发选项。运行失败退出 1，参数错误通常退出 2。
暂停退出 0 且 `status=paused`。只有 `completed` 才表示完整交付。离线矩阵中允许保留未通过的样本。

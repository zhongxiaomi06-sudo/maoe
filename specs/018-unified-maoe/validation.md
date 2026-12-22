# 统一版核验记录

2026-12-22，在 Apple Silicon Mac 上验证。此次合并从共同提交 `8734838` 出发。原工作区侧重研究、项目协作、授权维护、语音与多模态。独立工作区侧重登记、证据、批量队列和平台适配。统一工作区保留两侧通用能力，区分普通仓库协作和平台队列的请求。业务目录、成品与私有批次未编入工具。

## 实测范围

| 检查 | 结果和限制 |
| --- | --- |
| Python | 210 项测试和 10 个子用例通过，含本地 Git 范围、错误批准、敏感提交后删除、软链接及分叉拒绝 |
| Node | 干净检出后 374 项通过，包含最后补入的两个副本入口用例，覆盖原生插件、登记、匿名反馈、绑定校验、项目协作、媒体与调度的离线契约 |
| DSH 与 Chrome | 项目接入、仓库协作、研究、独立语音、模式与原生聊天共 6 组通过。使用本机真实网页和合成响应 |
| 两份工具副本 | 从同一已提交版本新建两份独立克隆。真实双击脚本同时拉起 DSH。匿名请求、外来会话、另一项目 ID 和跨端口来源均被拒绝。重启一份不打断另一份，原端口仍可用 |
| 同一浏览器 | 将本轮两个本机会话装入同一个临时 Chrome 上下文，两页分别载入项目目录，刷新后各自只有正确的一条登记 |
| 干净检出 | 从提交重新克隆，按锁文件通过本地缓存离线安装三组 npm 依赖与 Python 开发依赖。DSH 临时登录自检通过，Python sdist 与 wheel 构建成功。安装 npm 时系统 Node 26.4.0 触发引擎版本警告，自检使用锁定的 Node 26.15.1 |
| 平台适配 | Rust 离线锁定构建通过，该目标没有 Rust 测试。未提交到平台，未验证线上同步 |

第一次检查“打开最近讨论”失败。临时样本还存放在旧目录，现已按统一配置写入测试 HOME 的记录目录。保持原断言，复跑通过。目录指纹、独立 HOME 和端口用于可信本机项目，不能防御同一操作系统用户主动读取其他目录。

## 复现

安装和创建两份登记过的空闲副本，见[并行工作流](../../docs/parallel.md)。启动浏览器测试需要系统 Python 可导入 Playwright，并安装 Chrome。运行前保留本机项目已有的证据。示例 ID 仅用于说明。

```sh
export PATH="$PWD/native/runtime/node_modules/node-bin-darwin-arm64/bin:$PATH"
export DSH_BIN="$PWD/native/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js"
node --test --test-concurrency=2 web/*.test.mjs
.venv/bin/python -B -m pytest -q
"./启动 MAOE.command" --check
for name in intake project research speech mode native
do
  python3 -B "tools/${name}_smoke.py" || exit 1
done
python3 -B tools/lab_smoke.py demo-a demo-b
cargo test --offline --locked --manifest-path adapters/douyin/Cargo.toml
uv build --offline
```

## 后续判断

每个项目分开保留产品版本、工具基线和改动提交、验收动作、实际输出、失败证据及未测项。只有同一产品版本的独立证据能支持该产品的验收。归为通用改进前，还要在另一类项目用可公开的最小样例复测。主窗口收到的匿名问题没有业务正文，不能直接据此派发修改。

本轮未执行真实付费推理、账号复用、业务开发、十余项目并发压测或长期无人值守。草稿 PR 命令的拒绝分支和本地 Git 检查经过验证，没有用业务项目试发公开 PR。未证明模型效果、成本收益或产品成熟度。公共分支的清理不改写此前提交历史。

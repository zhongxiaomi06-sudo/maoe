# 026 验证记录

工具工作在独立副本完成。安装前校验主控的 631 个基线文件，使用本地版本引用保留原主控分支和未提交状态。各项目的映射、审批、定制补丁和逐项目报告不放入通用仓库。

## 复现

macOS arm64，沿用 [025 的依赖与临时 HOME 设置](../025-safe-continuation/validation.md)。需要项目的受限 Node、系统 Python、Playwright 和 Chrome。测试运行环境使用临时目录及本地替身。耗时测试分组串行执行。启动浏览器的脚本使用带 Playwright 的 Python。

```sh
umask 077
export DSH_BIN="$PWD/native/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js"
export PATH="$PWD/native/runtime/node_modules/node-bin-darwin-arm64/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
export PYTHONPATH="$PWD/src" PYTHONDONTWRITEBYTECODE=1 GIT_ALLOW_PROTOCOL=file
export HOME="$(mktemp -d)"
node --test --test-concurrency=1 web/engineering-ui.test.mjs web/project-tests-static.test.mjs
node --test --test-concurrency=1 web/engineering-loop.test.mjs web/engineering-routing.test.mjs web/git-continuation.test.mjs web/native-attestation.test.mjs
node --test --test-concurrency=2 $(printf '%s\n' web/*.test.mjs | grep -Ev '/(engineering-(ui|loop|routing)|git-continuation|native-attestation|project-tests-static)\.test\.mjs$') adapters/douyin/*.test.mjs
"$PYTHON_BIN" -B -m pytest -q -p no:cacheprovider
/usr/bin/python3 -IB tools/relocate_test.py -v
/usr/bin/python3 -IB tools/registry_migrate_test.py -v
/opt/homebrew/bin/python3 -IB tools/composed_ui_test.py -v
for suite in intake_smoke model_ui_smoke engineer_ui_smoke project_smoke feedback_smoke
do
  /opt/homebrew/bin/python3 -B "tools/$suite.py"
done
```

## 观察到的问题和复测

实例预检后补充了结构失败分类，分开返回整体 code 和 syntax.code。只读批量语法解析允许在总计 45 秒内每批最多 12 秒，执行器时限不变。重跑适配器与验收 73/73、预检与隔离测试 30/30（两组有重叠）。覆盖同名文件不能替代准确路径、未解析的拼接地址、空素材、地址越界及大脚本之后仍可定位语法错误。未定位的素材需在独立业务窗口核对，不能从字面量推断线上文件一定不存在。

- Node 分三组。常规和适配器 597/597，交互和静态检查 21/21。工程、路由、Git 续作及签名验收初测 82/84。修复原目录离线时同范围失败复放的不必要目录依赖，另一项为高负载下的测试环境中断。两处失败及相关旧回执校验共 4 项复测通过。保留原始失败，未将受阻检查记为交付。
- Python 主套件 237 项通过，含另列的 10 个子测试。迁移和目录定位独立回归 22/22、17/17。预检发现只有私有配置的项目不能自动增加 config，改为复用公开入口检测。新增断言覆盖审批后出现公开配置和原范围保持。
- Kimi CLI 2.11.0 使用回环模拟服务，验证文字、只读快照和受限 MCP。版本 2.8.1 仅模拟协议，2.11.0 的额外图片上传已阻断。30 分钟定制在私有副本验证调度与 CLI 超时参数、停止和普通任务回退，不延长通用限时。合成回执不证明订阅额度、线上可用或真实耐久。
- 五项浏览器冒烟入口在合成数据下通过。项目面板首次等待失败，独立复测通过。离线观察在高负载下多次出现初帧和关闭超时，保留原动作与进程上限，截图与关闭可使用原预算的剩余时间。修正后浏览器观察完整复测 23/23 通过，耗时 215 秒。极端负载下仍会超时并拒绝验收。
- 实例检查仅读取选定登记，核验 GitHub 仓库、主副索引、隔离装配、语法及适配器静态检查。不得仅凭检查通过宣称产品可用。既有工单不能借升级重发，真实平台、真机和付费模型需要独立证据。详见[操作约束](quickstart.md)。

# 027 素材引用复检

## 运行方式

使用 [026 的临时环境和离线替身](../026-engine-readiness/validation.md)。素材规则仅分析已选中文件的内存副本。项目脚本、远端图片和平台接口不参与判定。

```sh
node --test --test-concurrency=1 adapters/douyin/*.test.mjs
/usr/bin/python3 -IB adapters/douyin/imported_images_test.py
/usr/bin/python3 -IB tools/registry_migrate_test.py
/usr/bin/python3 -IB tools/relocate_test.py
```

登记持有人可以在主控核对本项目并预览升级，以下命令不提交变更。

```sh
/usr/bin/python3 -IB tools/lab.py check "$PROJECT"
/usr/bin/python3 -IB tools/registry_migrate.py "$PROJECT" --upgrade-index
node tools/project-audit.mjs "$PROJECT" --preflight "$VERSION"
```

VERSION 取当前登记回执，迁移后重新获取。检查预览中的 importedImages、主控与副本差异和冻结数。确认允许读取的对象、版本和主体后，沿用[登记迁移流程](../../docs/registry-migration.md)批准同一份预览。登记升级不会重签旧单或增加模型权限。

## 结果与边界

- 开发期 Node 分组通过 636 项和 72 项。修正地址后缀、变量遮蔽和候选残留后，重跑适配器、合成装配、静态检查、版本证明和相关回归，140 项通过。各组有重合，不能相加作为独立覆盖数。
- Python 主套件 237 项及 10 个子测试通过。精确图片迁移 1 项、登记迁移 22 项、目录迁移 17 项、离线浏览器 23 项通过，另通过 5 组模拟界面冒烟检查。
- 脚本注释、对象属性名和独立下载输出不作为输入。静态拼接需校验完整地址。存在明确表、同一端的初始化和反向查找调用证据时才记录为运行时映射。映射计入远端总数。未确认远端可用性、运行时数据或绘制结果。
- 只允许适配器从已登记源码的静态相对导入提议直属 PNG、JPEG、WebP 和 GIF。迁移绑定单张文件的内容。相邻文件、子目录、符号链接和嵌套仓库不继承权限。补丁移除最后一个导入时，装配清单同步剔除该精确授权项。替换成新路径须另行核准。历史整目录授权不自动缩减。
- 本机预览可复现旧范围漏项，精确新增单张图片后，原有文件哈希全部保持一致。重名替代、动态地址、敏感参数、无效映射和不存在的本地输入有反例。静态分析不覆盖所有 JavaScript 求值、样式表达式或网络路径。静态通过不能代替构建、交互、平台或真机验收。

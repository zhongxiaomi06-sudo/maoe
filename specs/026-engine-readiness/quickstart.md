# 026 多项目工具升级和接手

所有命令在主控根目录执行。先确认主登记、独立工具、账户关联、忙闲和实际工作树。登记版本、工具版本、业务 Git 版本和工单审批分别核查。已冻结项目保持原状。测试用临时 HOME，实际操作用所有者 HOME。

## 升级

```sh
/usr/bin/python3 -IB tools/registry_migrate.py --help
/usr/bin/python3 -IB tools/lab.py --help
/usr/bin/python3 -IB tools/lab.py check "$PROJECT"
/usr/bin/python3 -IB tools/registry_migrate.py "$PROJECT" --upgrade-index
```

对活动且已有副本者先预览 `--upgrade-index`。核对新增索引、跳过数、旧授权和历史版本。存在目录并不授权读入全目录。对没有公开入口的私有配置目录不自动扩权。只在预览相同、云端仓库身份不变、任务空闲时按 CLI 提示提交本次索引批准。无副本者先单独核准主控索引，再创建独立副本，不隐式关联账号。旧工单保留原作用域，新增索引不能继承旧授权。

默认 `lab.py refresh "$PROJECT"` 仅从已审查的干净主线快进。控制器保留已审查但未提交的工作时，可以在独立克隆生成本地完整提交，先验证主控所有非忽略源码与提交一致，在主控预登记同名的 `refs/maoe/releases/$RELEASE`，再使用 `lab.py refresh "$PROJECT" --release "$RELEASE"`。主控 HEAD 必须是其祖先。独有修改先在私有隔离目录三方比对、补测、保留备份，再受锁切换。升级后重新核对 HEAD、分支、绑定、登记版本、账号和原工单占用。发生中断时先核查迁移日志和绑定，不自动重试。

## 安全续作和只读检查

```sh
/usr/bin/python3 -IB tools/lab.py engineer "$PROJECT" --audit-receipts "$ORDER"
/usr/bin/python3 -IB tools/lab.py engineer "$PROJECT" --audit-baseline "$ORDER"
/usr/bin/python3 -IB tools/lab.py engineer "$PROJECT" --plan-continuation "$ORDER" </dev/null
node tools/project-audit.mjs "$PROJECT" --preflight "$VERSION"
```

预检只读。只有可证明的 Git 元数据变化或合同允许的文档改动、首笔实现失败且测试可核、额度足够、无竞争时，才可能给出 `confirm_required`。旧证明不足、作用域变化、代码漂移或超出返工次数时重新规划。不得改旧工单或释放旧占用。需有用户本次明确许可，在标准输入以 JSON 提交当前预检返回的 `operation`、`confirm`（预检 seal）、原 `previous`（如有）和 `reapproveGit`（如有），再使用 `--continue-once`。没有逐单同意不得派单。

预检只接受空输入或一行已证明的旧摘要。整项目预检的总结果看 `status` 和 `code`。若 `syntax.code` 通过但 `code` 为 `STRUCTURE`，请复核 `structure.code` 和 `structure.report`。解析不了的素材引用仍阻断验收。

## 调度和验收

现有原生订阅为 Codex 与 Kimi Code。规划整段时需给独立复核保留预算，依据技能、健康状态、剩余次数与时限、阶段耗时和实际通过情况排序。测试、实现和复核的独立性优先于单轮分数。指定低推理合同只允许受支持的 Kimi 实现。项目专用的长任务控制仍在相应私有宿主内，公共工程入口不自动继承。

按需由所有者在私有主控目录提供 `routing-policy.json`，仅所有者可读写。默认不启用跨项目经验。示例结构见 [路由回归](../../web/engineering-routing.test.mjs)。`learn` 为逐项目白名单，仅读取模型、任务类别、阶段、结果、耗时分桶与次数。模型状态快照的 `asOf` 和 `expiresAt` 使用毫秒时间，最长 24 小时。用量与工单上限取更紧的值。失联不得清账，不能把本地记录当作服务商实时余额。

按 [整项目验收](../../docs/project-acceptance.md) 区分语法、运行、交互、原生平台和设备。预检只检查已登记文件、装配和支持的脚本及 CSS 结构，永不返回交付通过。外部操作需要独立授权。Kimi CLI 2.11 可走文字和受限工具，不能保证图片在协议内直接传输时以 INLINE_REQUIRED 拒绝，不自动走上传或其他付费接口。

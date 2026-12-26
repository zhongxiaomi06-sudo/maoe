# 025 操作入口

在受信的 MAOE 主控根目录运行。已有副本继续使用各自的私有 HOME。本次安装不迁移任何登记、不启动模型、不重启窗口。以下示例变量由项目所有者在本机提供。不要把真实工单、凭据、路径、文件名或摘要贴到公共仓库。

## 旧单优先做只读核验

先与同项目的其他窗口确认资料整理和写入都已结束。空闲锁仅反映观察时点。旧单未结前不要先迁移登记范围。把项目标识和原审批 64 位摘要分别置于 `PROJECT_ID` 与 `ORDER`，从本机主控运行。

```sh
/usr/bin/python3 -IB tools/lab.py engineer "$PROJECT_ID" --audit-baseline "$ORDER"
/usr/bin/python3 -IB tools/lab.py engineer "$PROJECT_ID" --audit-receipts "$ORDER"
/usr/bin/python3 -IB tools/lab.py engineer "$PROJECT_ID" --plan-continuation "$ORDER" </dev/null
```

首条对照原审批，第二条只核验已有 Kimi 记录，第三条复核是否允许提出一次续作。它们不申请执行位、不写入项目或工单、不连接远端。预检会对照两次本地状态。即使通过，它也无法证明其他窗口已经结束、远端可达、项目已验收或订阅尚有真实余额。

若旧单没有原索引，预检先尝试按原版本号查找历史索引。没有历史索引时，仅允许从标准输入提供一份已验证的旧说明文档的原始字节 SHA-256。主控只在内存中逐项替换摘要，必须精确复现原审批的完整版本。最多尝试 32 份标准文档，不能传路径、正文、新文档摘要或宽松匹配参数。

```sh
printf '%s\n' "$OLD_DOCUMENT_SHA256" | /usr/bin/python3 -IB tools/lab.py engineer "$PROJECT_ID" --plan-continuation "$ORDER"
```

## 怎样判断结果

| 结果 | 后续操作 |
| --- | --- |
| `confirm_required`，退出 0 | 仅可送交本单所有者核准。核对原因、执行方式、补时时长和剩余次数。此时 `authorized=false`。 |
| `busy`，退出 2 | 有活动标记或锁。等待并确认其他任务结束，不删除锁、标记或占用。 |
| `blocked`，退出 2 | 按原因停下。不得绕过原审批、修改登记或重派。 |
| `error`，退出 1 | 参数、证据、身份、冻结测试或状态核验失败。本地检查，不将原日志交给其他项目。 |

- `UNCHANGED` 表示基线与原审批一致，继续使用原有授权流程。它不新增预算。
- `NO_PROOF` 表示缺少精确旧版本，或存在链接或超限文件。需要补证。数量相同不等于内容相同。
- `PERMISSIONS` 涉及规则、角色、工单反馈或适配权限。先复核权限。
- `REBUILD` 涉及依赖、路线配置、样式或素材。重新核准构建和验收范围。
- `REPLAN` 包括 Git 元数据变化、源码、文档增删、规格或参考资料变化、非匿名合同和本机输入。要重新评估合同与测试，不能迁就旧审批。
- `INELIGIBLE`、`STOPPED`、`LINKED_ORDER` 分别指不具备本入口的恢复条件、已要求停止或存在冲突订单。只有符合单模块条件的历史两版失败工单才使用 `--audit-failures` 复放，不能用它续作。

## 单独确认以后才允许执行

仅适用于匿名 `contract` 局部交付，未选正文和本地材料，首轮 Codex 出题已有完整回执，Kimi 首次实现停在 `check_usage`，尚未用过恢复机会。Git、物理根、登记范围、适配器、模型、原测试、用量和合同均须保持一致。只可关联版本证明内既有的、未参与执行的 README、DESIGN、HANDOFF 文档内容变化。即使只有这三类文档，也应先由原窗口确认改动没有改变任务目标。文件摘要不能判定语义。

确认与只读预检严格分开。以下命令会触发真实订阅调用。必须先取得针对该新版本、原工单、返回的 `operation`、补时及次数的明确授权。仅提供当前预检返回的完整 `seal`、`operation`，若预检用了旧摘要还须原样提供 `previous`。不能指定模型、替换测试、增配额度或选择任意新时限。确认数据只走标准输入。

```sh
printf '{"confirm":"%s","operation":"%s"}\n' "$SEAL" "$OPERATION" |
  /usr/bin/python3 -IB tools/lab.py engineer "$PROJECT_ID" --continue-once "$ORDER"
```

使用旧摘要时仅将上方第一行替换为以下内容，两个示例不可依次执行。

```sh
printf '{"confirm":"%s","operation":"%s","previous":"%s"}\n' "$SEAL" "$OPERATION" "$OLD_DOCUMENT_SHA256" |
```

| 预检返回的方式 | 确认范围 |
| --- | --- |
| `retryReserved` | 原时限内的失联恢复，保留未知占用。 |
| `retryTruncated` | 已核实首次截断的低推理短实现，保留已观测的部分计量。 |
| `retryAfterWait`、`retryTruncatedAfterWait` | 原截止已过。只有明确允许补时时才可使用，执行位与项目锁均取得后，最多补冻结时实际剩余时长与 15 分钟中的较小值。 |

每次最多重试一次 Kimi 实现，通过本机检查后最多一次 Codex 独立复核，均从原预算扣除。任何旧未知占用都不释放。主控核对实时 GitHub 身份，重新生成方案并匹配确认摘要。数据又变、停止、预算不够、证据损坏或远端不一致都会阻断。旧审批保持原字节，确认记录保留原状态，后续查询和验收都沿用原工单号。新版本相同合同的另一份预览不能重复启动。中断后保留执行记录，禁止删除凭据再试。同一授权已保留但未提交状态时，仅能使用相同确认复核现有凭据，不会重新起算已授予的补时。

`needs_review` 仅表示候选等待验收。按原流程复测与验收，仍须独立检查适配器和平台。后续 `--audit-baseline` 的 `match` 对照原审批，另列 `continuedMatch` 对照关联版本。两者均为本机判断。

## 登记和版本管理

1. [选择文档范围](../../docs/document-index.md)说明哪些文件可进入索引，怎样与模型上下文和交付目录分离。
2. [登记迁移与恢复](../../docs/registry-migration.md)用于已登记项目的范围更新、停用项目的同源换根和另行激活。执行前先清点未核用量和未结工单。
3. [仓库可见性迁移](../../docs/visibility-migration.md)只核对并更新已由所有者在远端改为私有的仓库绑定。预演会读取 GitHub。此工具不改变远端可见性。
4. [离线验证与限制](validation.md)说明本次实测和未测边界。

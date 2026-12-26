# 迁移已登记项目的范围和目录

从可信 MAOE 主仓执行。运行目录须与本机 maoe 登记及物理身份相符。以下示例都只做本机预检。参数中的项目、根目录和纳入范围须由项目所有者逐一指定。预检不创建文件、读取凭据、联网或调用模型。它核对已有的登记、权限标记、Git 元数据和索引，只输出摘要、数量和状态。

## 更新索引

```sh
/usr/bin/python3 -IB tools/registry_migrate.py demo-a --include src docs specs references --documents --reference references/guide.md
/usr/bin/python3 -IB tools/registry_migrate.py maoe --documents
```

- `--include` 指定**完整的一级入口清单**。省略时保留旧清单。请核对未列出的代码、配置、依赖锁和资产是否确实应当移出索引。不能通过该命令批量变更所有项目。
- `--documents` 显式启用第 1 版文档索引。单独使用时仅变更当前登记范围内的文档策略，不自动增加目录。新增 specs 或 references 需要这个策略。已启用时，省略该参数会沿用既有策略。再次指定时，用所有 `--reference` 参数重新列出允许的参考文档，省略全部参考文件将清空这份名单。外部只读参考目录与这份名单独立。
- 在已选根内，新策略核对标准说明、交接和指定的安全规格文档。参考文件需逐一列出并实际存在。文档默认只在本机索引。另行获准的 scoped 工程合同可以逐项选择允许发送的只读文本，项目适配器可进一步限制。详见[文档范围和权限](document-index.md)。登记不授权外发、改写、组装或发布。
- 支持主登记单独迁移、主登记及同项目独立副本一起迁移。副本可有不同的原版本，但原目录身份、范围和策略必须一致。迁移后两边保存相同的新版本，分别记下各自的旧版本。不会修改副本工具代码、定制交接文件、历史执行记录、测试、费用、反馈或账号关联。

## 迁到另一个已有 Git 的权威根

确认主登记已停用、账号关联已解除、没有在用的窗口和未处理工单，再指定一个本人所有的独立绝对路径。新目录必须已有完整的本地 Git 和与旧登记一致的 GitHub origin。不能只通过项目名、内容一致、目录位置或同名远端证明归属。旧目录仍在时校验原目录和 Git 身份，已消失时须有可核对的旧登记及远端绑定。

```sh
/usr/bin/python3 -IB tools/registry_migrate.py demo-a --root "$HOME/work/demo-a"
```

原本已停用的项目换根后**仍然停用**。主登记与已有副本都会写入 `parked=true` 和 `activationRequired=true`。迁移中临时停用的登记也有这层保护。此时普通 `intake restore` 会被拦截。若操作中断，先按下方步骤恢复事务。确认迁移已完成、重新核对目标范围与当前内容后，如获另行授权，单独预检激活操作。

```sh
/usr/bin/python3 -IB tools/registry_migrate.py demo-a --activate
```

两条命令各用自己的确认摘要。只有 `--activate` 经单独确认并通过核验后，才会移除换根后的 `activationRequired` 标记。激活不会恢复账号关联。若根目录已经有 Git 但没有 origin，或无可信旧绑定，停止并交由项目所有者另行核实。这里不添加远端、复制 Git、移动目录、合并文件或覆盖工作树。对于原有的已关联活动项目向无 Git 目标复制历史的场景，继续按[原项目迁移说明](relocation.md)核对。

## 确认、复核和中断恢复

1. 查看 `operation`、`lab`、`parked`、`version`、`count` 与各份 `diff`。预检的 `changed=false` 表示尚未写入。`parked` 和 `version` 表示拟变更后的状态。预检只比对本地 origin 与原绑定，尚未验证实时账号或写权限。
2. 获得针对本次操作的明确授权后，原样重跑对应命令并追加 `--apply "$approval"`，传入本次返回的完整 64 位摘要。这一步会通过已有 GitHub 登录做只读核验，检查本人账号、仓库 ID、可见性、写入权限及远端可达性。不会改变远端设置、暂存、提交、推送或发起模型请求。
3. 仅 `changed=true` 表示本次迁移成功。登记激活后，可使用 `node tools/intake.mjs check demo-a` 和存在副本时的 `/usr/bin/python3 -IB tools/lab.py check demo-a` 复核。历史工单及旧审批保留，迁移没有重新授予执行权。不能把已完成的本地检查当作业务验收结果。
4. 出现 `RECOVERY_REQUIRED` 时，确认没有外部并发写入后，在原主仓执行 `/usr/bin/python3 -IB tools/registry_migrate.py demo-a --recover "$approval"`，使用中断那次的确认摘要。此操作无需网络。部分安装时回退旧登记并返回 `rolledBack=true`。所有登记已生效、仅缺末尾日志时，只补记完成并返回 `committed=true`。存在第三种登记内容、原活动目录被替换、摘要不符或运行中工单时停止，保留现场。已完成的迁移不能使用这个命令撤销。

私有恢复记录保存在 `~/.maoe-independent/registry-migrations/<id>/`。安装前保留原记录，确认期间暂时停用登记，在写入前和发布前检查同一绑定。普通失败会自动尝试回退。已核验、只增不改的清单及 `versions/<version>.scope.json` 范围记录会保留，包括失败回退时已落盘的索引。当前版本以 `project.json` 为准。

工程单处于运行、待核账、待恢复、待复核或有未确认请求时会阻止迁移。纯函数单即使已超时或停止，也要逐步核对请求、回执与结果中的输入量、输出量和步骤身份。缺失计量、相互冲突或多出未匹配请求时返回 `OPEN_ORDER`。仅预览或实际发出请求前已经停止的纯函数单不占用执行位。迁移不会清除锁、占位、未确认的用量或旧单。

锁只协调使用同一协议的进程，不能阻止其他编辑器、Git 工具或同步程序写入。请在外部整理结束后重新预检。

离线回归入口为 `/usr/bin/python3 -IB tools/registry_migrate_test.py`，使用临时 HOME、临时 Git 仓库和模拟远端。它不证明真实项目已经迁移或真实 GitHub 身份已经通过核验。

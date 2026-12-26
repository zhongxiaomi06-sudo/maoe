# 已绑定仓库从公开转为私有

MAOE 只更新当前所有者的本机绑定记录。GitHub 仓库可见性由所有者另行决定并在外部完成。此命令不创建仓库、不修改远端、不读取业务源码，也不暂存、提交、推送或恢复工单。两个步骤都会联网读取 GitHub 账号、仓库元数据和远端 HEAD，需在已登记的主控目录使用已有账号运行。

## 先核对原仓

```sh
node tools/visibility.mjs "$PROJECT_ID" --preview
```

用实际项目标识替换 `$PROJECT_ID`。预演只读。请在本机核对项目标识、仓库全名、所有者编号和仓库编号，不要把输出贴到公开记录。仅处理已启用、已绑定的单一项目。

- `status=preview` 表示本机绑定仍为公开。`observed=public` 时可以先核对原仓并保留 `approval`。外部已完成变更时可直接预演，预期 `observed=private`。
- `status=already-private` 表示本机与远端均为私有，无需确认。
- `approval` 是本次目标和原始本机状态的摘要。仅改变远端可见性时它保持不变。它不授予账户操作、业务变更或模型调用权限。

## 单独确认本机迁移

仅在已明确授权该项目迁移、所有者已完成远端变更且相关任务已停止后，在同一主控执行。将 `$APPROVAL` 替换为预演给出的完整 64 位摘要。

```sh
node tools/visibility.mjs "$PROJECT_ID" --confirm-private "$APPROVAL"
```

确认时重新核对主控、项目登记、项目与 Git 目录身份、Git 基线、原绑定、origin 和仓库唯一性。使用项目登记锁、已存在的工程执行位、物理项目锁和仓库绑定锁。GitHub 账号、仓库编号、全名、写权限、启用状态和私有可见性须通过核对。远端引用探测前后都要满足这些条件。只有 `status=updated` 表示本次更新完成。此时 `pinned` 描述变更前的绑定，`target` 是已写入的可见性。再次预演应得到 `already-private`。

## 失败和恢复

- 退出码 2 表示阻断。`NOT_PRIVATE` 表示未核实为私有。`BUSY` 表示存在互斥锁或活动标记。等待原操作结束，不删除任何锁和标记。
- `STALE` 或 `CHANGED` 表示原状态已变化。核实变化来源后重新预演。仓库改名、转移账号、更换 origin、身份冲突和私有转公开都超出此入口范围。
- 写入前将原绑定按原字节保存到主控私有目录 `~/.maoe-independent/git-remotes/.visibility-<项目标识>-<摘要>.before`，再以同目录原子替换更新绑定。进程中断后先重新预演。原绑定仍为公开且摘要一致时，重新确认会重新核验远端并复用完全一致的备份。已有备份不一致时停止，保留现场供人工核查。
- 本机互斥锁只协调使用同一协议的进程。外部可能在核验后继续修改仓库，后续开工仍按原有入口实时核验。不要由一次预演推断项目已经通过验收。

## 离线回归

```sh
node --test web/visibility.test.mjs web/cloud-git.test.mjs web/cloud-gate.test.mjs web/git-policy.test.mjs web/project-lock.test.mjs
```

测试使用临时目录、本地 Git 和模拟远端。覆盖变更前后预演、并发确认、错误身份、链接替换、核验中途改变 origin、断网和备份恢复。未执行真实 GitHub 变更。

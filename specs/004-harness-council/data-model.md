# 会审记录

- 浏览器单轮记录有 input、profiles、host、when、complete，项目记录另有 target。input 只含 text 和 request。profiles 是入口的配置快照，ready 表示本机检查结果。一次性票据不进入存档。
- complete.run 唯一标识一次编排。lead 说明执笔人和规则。status 为 complete、incomplete 或 cancelled，elapsed 为毫秒，sent 为派发次数。连接中断时浏览器可能收不到这些字段，只保留已观察的阶段和结果。
- rows 按派发顺序排列。sequence 是本轮编号，reads 指向已有编号。三个 blind 无前置，两条 challenge 各读取前三条，一条 revision 读取前五条。childId 是 DSH 子会话，provider 区分入口，model 是请求值，responseModel 可空。input 和 output 是 token，缺失保留 null，ms 记录墙钟耗时。只保存公开回答或错误类别。
- 会审完成且出现可用改稿才创建 pending。base 锁定原版本，run 对应本轮。采纳后新增版本，拒绝后保留历史。普通版本说明不附原始审阅要求，完整记录单独下载。样例只能回放。

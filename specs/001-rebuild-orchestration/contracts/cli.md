# 命令契约

run 接收目标，默认本地操作，显式选择模型后进行文本任务。--json 返回 task_id、status、subtask_results、total_cost、total_tokens 和产物或错误。失败非零。
resume 以运行 ID 为依据续跑。config 不回显密钥与端点。benchmark 输出每次实验记录和汇总。plan 仅做静态预测。

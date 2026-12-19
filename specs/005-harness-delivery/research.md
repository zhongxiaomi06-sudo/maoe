# 取舍

[DeepSeek Harness 官方仓库](https://github.com/deepseek-ai/deepseek-harness)提供上游入口。本次按本机实际安装的 DSH 0.1.1-rc.2 模块实现，测试校验原生插件的注册、派发、取消与持久化，见 [基础插件](../../web/foundation.mjs) 与 [集成测试](../../web/foundation.test.mjs)。

通过独立会话隔离上下文，由宿主检查停止条件和结果交接。沿用 004 的 DSH 插件，核对已安装的 DSH 发行包服务接口。DSH Jobs Local 只保留进程内任务，配合 Storage JSON 做阶段检查点。DSH Skill 负责按名称解析已登记技能。限制模型只能供给文本或结构化数据，工作流采用预先审查过的步骤。

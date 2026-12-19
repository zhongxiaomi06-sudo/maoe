# 从单模型角色切换到跨服务审阅

[上一轮研究](../002-personal-workspace/research.md)提出避免人工传递资料，先分开判断，再对有争议的结论交叉检查。本轮选同一段文字作共同输入，限定三轮和六次派发。每次返回的依赖、用量、错误均可回查。普通文字修改保留本机路径，避免所有动作都需要六次云端推理。

- 参考 [DeepSeek Harness 插件机制](https://www.deepseek.com/harness/zh/)，并在本机 0.1.1-rc.2 包中核对导出和调用接口。由 DSH 创建子会话及分发模型调用，MAOE 决定依赖、阶段、上下文和采纳边界。独立宿主无需更改原 DSH 发行包。
- [Kimi CLI](https://moonshotai.github.io/kimi-code/en/reference/kimi-command.html) 和 [自定义 Agent](https://moonshotai.github.io/kimi-code/en/customization/agents.html) 提供无交互调用与工具配置入口。按本机 2.8.1 行为使用只读文本任务、空工具列表与独立会话，额外标出进程参数可见的风险。
- [Codex 非交互模式](https://developers.openai.com/codex/noninteractive/) 提供 JSONL 事件。仅凭忽略用户配置的选项不足以隔离本机个人指令，首个成功案例发现称呼被传递，后续改用独立配置目录、工作目录和临时会话。
- [RouteLLM](https://arxiv.org/abs/2406.18665) 讨论质量和成本的权衡。当前三方固定参与，执笔规则可读，但没有足够任务样本训练或验证省钱策略。后续比较需在相同题目、同一判据下记录各模型单独作答、互评及改稿的正确率、用户返工、费用和时延。不能用两次不同输入的结果代替对照。

[工程验证与限制](../../docs/council.md)

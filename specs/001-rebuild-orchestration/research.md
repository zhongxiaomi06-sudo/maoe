# 研究与取舍 · 2026-12-19

| 依据 | 决定及边界 |
|---|---|
| [OpenAI Agents SDK 多智能体模式](https://openai.github.io/openai-agents-python/multi_agent/) · [Anthropic 组合模式](https://www.anthropic.com/engineering/building-effective-agents) | 选中心编排者。规划模型可修改任务分解，依赖与验收由宿主掌控。自由交接难以统一预算。 |
| [LangGraph pending writes](https://docs.langchain.com/oss/python/langgraph/checkpointers) · [持久执行](https://docs.langchain.com/oss/python/langgraph/durable-execution) | 将单节点成果持久化后再放行下游，保留同批次成功结果。进程内快照无法跨进程，外部副作用需另外的幂等协议。 |
| [Airflow 资源池](https://airflow.apache.org/docs/apache-airflow/stable/administration-and-deployment/pools.html) · [LangGraph 执行器](https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/langgraph/pregel/_executor.py) | 任一依赖满足后重新判断就绪条件。用总槽数限制同时工作量，提供串行基线。局部任务用 asyncio，暂不引入集群队列。 |
| [工具权限](https://openai.github.io/openai-agents-python/tools/) · [上下文管理](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents) | 本地计算采用封闭操作集，模型只产出文本和结构化计划。只传直接依赖，明确拒绝过长输入，防止静默截断验收依据。 |
| [模型选择](https://docs.langchain.com/oss/python/langchain/models) · [Ollama 结构化输出](https://docs.ollama.com/capabilities/structured-outputs) · [用量](https://docs.ollama.com/api/chat) · [本地模式](https://docs.ollama.com/faq) | 显式选择本地模型，按任务难度路由，独立配置评审。保留按请求的输入输出计量，缺失时停止。仅限制回环不能阻止服务端云转发。 |
| [长任务 Harness](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents) · [评测方法](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) | 保持独立可复查产物与验收器。分开判断执行成功、业务通过和故障保护，避免让模型自评分代替正确性。 |

原型 73797f9 的 48 项测试均通过，离线替身仍复现正文丢失和字符串 false 被判通过。沿用测试基线、技能元数据与独立静态编译，重做运行状态、模型边界与实验，不自动执行旧技能声明。

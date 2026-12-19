# 任务与验收

## Phase 1 启动
- [X] T001 核对 73797f9、tests 基线和历史文档，记录于 research.md。

## Phase 2 基础
- [X] T002 定义 src/maoe/config 与 models/task.py 契约，覆盖 FR-02、FR-04。

## Phase 3 US1 本地交付
- [X] T003 [P] [US1] 在 src/maoe/llm、parser、quality、evaluator 重建本地模型适配、严格结构校验和测试。FR-01、FR-02
- [X] T004 [P] [US1] 在 src/maoe/orchestrator 和 main.py 实现订单分析、真实文本产物与 CLI 测试。FR-01、FR-08

## Phase 4 US2 可靠运行
- [X] T005 [US2] 在 src/maoe/orchestrator 实现并发调度、路由、阻断、重试与预算，tests 注入故障。FR-02 至 FR-04
- [X] T006 [US2] 在 src/maoe/runtime 实现持久化、校验与恢复，tests 跨进程验证。FR-05

## Phase 5 US3 可信评测
- [X] T007 [P] [US3] 在 src/maoe/compiler 与 experiments 修正静态约束及预测语义，补回归。FR-06
- [X] T008 [P] [US3] 在 src/maoe/benchmarks 集成五档、调度比较、答案判据与测试。FR-07

## Phase 6 收尾
- [X] T009 验证 wheel、CLI、离线矩阵、本地模型与恢复，在 README.md 和 docs 记录方法、结果及边界。FR-08、SC-01 至 SC-03

T002 后可并行 T003、T004、T007、T008。T005、T006 集成后统一验收。独立验收场景见 spec.md。

## 验收索引

- T001 至 T004 对照 [架构](../../docs/architecture.md) 与 [CLI 交付测试](../../tests/test_cli_delivery.py)。
- T005 至 T006 对照 [派发保护](../../tests/test_dispatch_guards.py)、[故障注入](../../tests/test_execution.py) 与 [本地模型协议](../../tests/test_local_llm.py)。
- T007 至 T009 对照 [实验记录、复现与限制](../../docs/validation.md)。真实模型仅覆盖一款本地模型，两种模型的路由通过模拟传输核验。

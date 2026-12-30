# M017 核对任务

- [ ] T01 [AC1] adapters/douyin/src/{main,card,structure,tests}.rs 固定入口、路径、身份和内容限额，验证坏绑定、链接、超限和旧操作隔离。须先获 G4。
- [ ] T02 [AC2] web/story-*.mjs 常量提取、文本和素材对照、风险与合成反例。依赖 T01 数据合同。
- [ ] T03 [AC1,AC3] web/intake.mjs、tools/intake.mjs、web/intake.test.mjs 接入版本、摘要和汇总，验证输入污染、停用、旧版本及错误。依赖 T01、T02。
- [ ] T04 [AC3] web/projects.js、web/projects.css、docs/项目接入与隔离.md 只在本卡显示手动检查与复验建议，处理切换和失败。依赖 T03。
- [ ] T05 [AC4] specs/017-story-audit/ 记录真实输出、Rust 四门及 Web 测试、失败和整改，提交独立复核与主调度判断。依赖前四项，出现范围、隐私或版本错误立即阻断。

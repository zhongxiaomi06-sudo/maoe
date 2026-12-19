# 官方发行包核对

[0.3.0-rc.4](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.3.0-rc.4) 对应提交 22a53e17f6b4c38096bfa655da76c46f2f9887b3。核对 npm latest 和 Git 标签。以同版本的 [CLI](https://github.com/deepseek-ai/deepseek-harness/tree/dsh-v0.3.0-rc.4/apps/cli)、[Web 组合](https://github.com/deepseek-ai/deepseek-harness/tree/dsh-v0.3.0-rc.4/packages/bundle/web-app)、[WebServer](https://github.com/deepseek-ai/deepseek-harness/tree/dsh-v0.3.0-rc.4/packages/host/webserver) 和 [浏览器插件](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.3.0-rc.4/docs/subsystems/client-modules.md) 为准。

兼容要求为 Node ^24.22.3 或 >=26.13.1。本机系统 Node 26.4.0 未满足该要求。使用专用 Node。通过 web --patch 增加原生插件，插件不占用根路径，不改原版源码，便于独立升级。主网页与插件数据共用本机已认证来源。保留本机 4827 端口以沿用浏览器已有项目标识。

[OpenAI 官方登录说明](https://developers.openai.com/codex/auth/)支持 ChatGPT 登录。官方网页的模型设置、Codex CLI 的登录和普通浏览器网站属于不同会话。已登录的 CLI 负责自身鉴权。应用只处理状态、输入与回复。

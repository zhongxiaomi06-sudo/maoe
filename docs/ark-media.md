# 在 MAOE 里调度方舟多模态

2026 年 12 月 22 日，北京时间。启动 [MAOE](../启动%20MAOE.command)，在 DeepSeek Harness 聊天框旁点「协作」。用「创意探索」继续原话，用「独立配音」生成角色台词。已生成的 PCM WAV 下方有「用方舟听审」。点击才把这一条音频发给豆包。按钮旁说明大小限制。原作品没有被替换。

## 这次真实接通了哪些能力

| 用途 | 实际通道 | 验证结果 |
| --- | --- | --- |
| 讨论、质疑 | DeepSeek V4.1 Flash 261214，经 Harness 的方舟适配器 | 换钥后第一条返回指定短句，输入 18、输出 2，另有创意讨论。适配器未另外返回模型版本。 |
| 独立研究和主创 | Kimi Code CLI、Codex 原生通道 | 沿用原有订阅，未在方舟开通 Kimi 或再开另一种 DeepSeek。 |
| 角色配音 | LipVoice 独立接口 | [八种模式实测](speech.md)，同原始音色、同一句话、独立缓存。 |
| 听审 | Seed 2.2 Turbo 261215 | 逐条听审八段 WAV，合计 1,756 Token。复取第 7 条命中缓存，未重复计入。 |
| 图像理解 | Seed 2.1 Pro 260915 | 参考图盲看 1,582 Token，识别为古铜色供盘。需强化油、灯芯及火光等可辨识线索再复核。 |
| 多模态检索 | Embedding Vision 251215 | 同一参考图生成 2,048 维向量，1,333 Token。没有做知识库检索质量评测。 |
| 三维道具 | Seed3D 2.0 260328 | 旧订单明确拒绝，复核空任务和同款余额后，用新凭据开独立订单。生成一次，回执 30,000 Token。 |
| 图片 | Seedream 4.0 20260415 | 开通并预检单张 2K。旧 5.0 未成功开通。5.5 已开通，未查到同款免费包，禁止自动派单。 |
| 声音素材 | SeedAudio 1.5 261128 | 开通并预检文本生成 WAV。未发送真实生成请求，暂不代替角色配音。 |
| 视频 | Seedance 1.0 Pro Fast 251015 | 开通并预检 720p、5 秒。未生成影片。没有购买 Seedance 2 系列专属计划。 |

本次新开通的是 Seed 2.1 Pro、Seed 2.2 Turbo、Embedding Vision、Seedream 4.0、SeedAudio 1.5 和 Seedance 1.0 Pro Fast 六项基础服务。未开缓存、极速推理、附加资源包或新订阅。不同厂商的计量单位分开。不同通道的 Token 数不能直接比较成本。

## 费用和密钥

- 本机方舟 CLI 的默认密钥与 MAOE 的 Harness 凭据相同。登录状态的掩码在切换后与实际默认值不一致。宿主用 CLI 子进程的私有输出计算完整密钥摘要，与实际调用凭据比对。指纹不发送给模型或页面。未上传代码、音频、密钥到仓库。供应商仅接收自身接口需要的认证和任务内容。
- 切换密钥不重置 DeepSeek 限额或到期时间。过期或无法核算时停止新单。费用中心曾显示该款 DeepSeek 的实际抵扣，未据此推定其他计费项也会抵扣。可查[火山费用中心](https://console.volcengine.com/finance/saving-plan)、[活动规则](https://www.volcengine.com/activity/ark)和[视频模型专属规则](https://docs.volcengine.com/docs/ark/seedance-model-activation-usage-and-refund?lang=zh)。
- 看图、听审、向量和 DeepSeek 按回执登记本机用量。三维按订单单独核销。平台余量可能延迟，本机预留也管不到其他客户端。语音供应商的最终扣字量未知。账户核账记录仅存于对应项目的私有目录。

## 调度与恢复边界

经 Harness 所有者认证后，向同源 `/maoe/api/media` 发送 POST，要求 `Content-Type: application/json` 和 `x-maoe-request: media`。请求只允许三个字段。把 `action` 设为 `auto`，`media` 为不超过 2 MiB 的 PNG 或 WAV 原始字节的 Base64 字符串，`confirm` 为 true。按真实格式分派看图或听审。指定 `index` 将 PNG 向量化。宿主拒绝自选域名和模型，不将评论作为指令。按凭据、模型和输入缓存；请求失联时锁住对应路径，须先对账。用带 `x-maoe-request: billing` 的 GET 读取 `/maoe/api/billing` 查看当前免费包。它不能证明未来抵扣。

生成素材由本机监督程序复用官方 `arkcli +gen`。本地输入 JSON，使用 `image`、`sound` 或 `movie`。默认查询余量并以固定占位词执行无生成预检，不把用户提示交给 CLI。以下命令只预检。

```sh
printf '%s\n' '{"action":"image","prompt":"单件道具测试"}' | python3 -IB tools/lab.py media maoe
node tools/verify_ark_model.mjs run-id/object
```

真实派发须另获授权。保持原始输入不变，命令行加 `--approve <预检返回的完整 id>`。JSON 里的 approved 字段会被拒绝。已关联项目还可提交 `object` 任务，media 字段填 PNG 的 Base64，最长 2,800,000 字符。图片、声音和视频提示限短文本，会出现在本机 CLI 参数里，禁止传隐私。按模型保留占用记录，未核销前不重投。预留是本机阈值，平台扣费以实际结算为准。[范围和验证](../specs/020-project-models/validation.md)

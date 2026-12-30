# MAOE 独立配音

使用项目内的「启动 MAOE.command」打开 DeepSeek Harness，点击输入框旁的「协作」再选「独立配音」。也可在已登录的浏览器中打开[配音台](http://127.0.0.1:4827/maoe/speech.html)。只允许该宿主所有者访问，无需预先建立项目。

## 开始使用

1. 点右上角「填写临时签名」。默认只用于下一次音色查询或录音请求，发送后清空。希望后续调度复用时，点「验证并保存到本机」。这一步只查询一个音色来验证授权，成功后写入本机 Harness 凭据文件中的 `LIPVOICE_SIGN`。文件受本机用户权限保护，不能当成加密保险库。已有凭据不覆盖，轮换请用 Harness 的凭据管理。如果签名曾在聊天中明文出现，建议先在供应商处换新。
2. 点「我的音色」选择审核通过的音色，也可填平台预设角色 ID。填台词与需要的模型参数，点「检查用量」。检查不会连接第三方。
3. 有录音可直接取回，有已受理任务只继续查询。新任务按页面显示的 UTF-8 字节数预留**本次**计费单位，另显示台词字数。核对会员余量后再点「确认合成」。默认零。接口未能证明实时剩余字符或每种模式的最高价格，预留数不能当作平台扣费数。没有开通自动加油包。
4. 项目侧只接受已获批版本的台词。独立配音不会替换已签收的游戏录音。项目侧再次选同一音色、模型、台词、语速和参数可命中同一份缓存。模型参数不同会单独预检。

## 单一服务入口

`POST /maoe/api/speech` 使用已登录的 Harness 所有者会话，要求当前本机 Origin、`Content-Type: application/json` 和 `x-maoe-request: speech`。临时签名只能由本机页面通过专用请求头传给宿主，服务端仅向固定 LipVoice API 域名发送认证。禁止把签名放入 JSON、命令、前端存储、项目文件及模型提示。不给模型发起付费请求的通用工具。

| action | 用途 | 结果 |
| --- | --- | --- |
| status | 无参数，无需凭据 | 本机配置标记、可适配模型列表，不代表订阅已开通 |
| speakers | page、pageSize，单页最多 20 | 音色编号、标签、审核状态、总条数 |
| connect | 仅限本人选择 saveLocally 为 true，临时凭据通过验证后才保存 | configured |
| quote | content、audioId、style、speed 及可选 modelParams、genre、ext、emotionPath | id、characters、reserve、style、cached、pending、uncertain |
| render | 完整重复原输入，附 id 与 approvedCharacters | format、Base64 audio、characters、来源 new / resume / cache |

模型枚举见[服务商合成接口](https://s.apifox.cn/62c39b43-99c3-4263-bc57-c7641497ada0/388117077e0)，音色来自[模型列表](https://s.apifox.cn/62c39b43-99c3-4263-bc57-c7641497ada0/388120877e0)。

| style 字符串 | 模型 | 常用参数 |
| --- | --- | --- |
| 1 | IndexTTS 1.5 | 默认语速 1 |
| 2 | IndexTTS 2 | 兼容旧单，可选情绪向量 |
| 3 | OmniVoice 多语种 | 使用目标语言台词 |
| 4 | OmniVoice 方言 | instruct 指定支持的口音 |
| 5 | Qwen3-TTS | instruction 指导演绎，可选音量、音高和采样率 |
| 6 | CosyVoice 3.5 | 支持同类演绎设置 |
| 7 | IndexTTS 2.5 | lang 需为 ZH、EN、JA、AR 或 ES，可选情绪描述 |
| 8 | VoxCPM2 | 可传 cfg_value、prompt_text |

例子可在配音台本机网页控制台中运行。只做预检，示例音色编号不会提交给供应商。

```js
const quote = await fetch('./api/speech', {
  method: 'POST',
  headers: {'Content-Type':'application/json','x-maoe-request':'speech'},
  body: JSON.stringify({action:'quote', audioId:'demo-voice', style:'auto',
    content:'独立试听。', modelParams:{instruction:'轻声，句尾放慢'}})
}).then(r => r.json())
```

`auto` 只根据参数决定可执行路径。方言选 4，指定 lang 选 7，演绎指令或音频控制选 5，参考原文或 cfg_value 选 8，普通台词沿用 2。其他模型可显式指定，不猜测音色兼容性。互斥要求拒绝，不额外购买其他模型重试。确认绑定规范化输入，换一项须重新预检。

## 验证与边界

服务仅接收经过校验的 WAV、MP3。签名不随下载地址转发，下载需要额外认证或跳转会停止。若创建响应丢失，保留不确定标记，不自动清除。此时须先向服务商核单。这里没有开放克隆、视频、外部音色上传或自动充值。

```sh
node --test web/voice.test.mjs web/speech.test.mjs
python3 tools/speech_smoke.py
```

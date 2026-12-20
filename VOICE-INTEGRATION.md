# 语音访谈（女声提问）集成说明

把 Agent 的文字回复变成女声开口向体验者提问、体验者开口回答的闭环。
本目录是按原项目路径镜像的改动文件，拷回 `tools/opc-creator-agent/` 对应位置即可，
不用改动原 `web/app.js`（前端逻辑独立叠加，原聊天/16 工具流程不受影响）。

## 文件清单

| 文件 | 位置 | 改动 |
| --- | --- | --- |
| `opc_agent/voice.py` | 新增 | Edge 女声合成模块：音色白名单、文本清洗、分段、缓存 |
| `opc_agent/webapp.py` | 修改 | 新增 `POST /api/voice/tts`；`/api/config` 增加 `voice` 字段；快捷任务增加“语音访谈体验产品” |
| `web/index.html` | 修改 | 输入区增加语音访谈条（开关/音色选择/状态/停止朗读）和麦克风按钮，加载 voice.css/js |
| `web/voice.js` | 新增 | 自动朗读助手回复、麦克风识别、识别后自动发送、访谈指令前缀、浏览器女声回退 |
| `web/voice.css` | 新增 | 语音控件与录音状态样式 |
| `requirements.txt` | 修改 | 增加 `edge-tts>=7.0,<8` |
| `.env.example` | 修改 | 增加 `VOICE_TTS_*` 配置示例 |
| `tests/test_voice.py` | 新增 | 清洗/分段/参数/缓存/接口契约测试（不联网） |

原 `web/app.js`、`web/styles.css` 无需修改。

## 上线步骤

```powershell
cd tools\opc-creator-agent
pip install -r requirements.txt
Copy-Item .env.example .env   # 已有 .env 时，只需确认包含本文件新增的 VOICE_TTS_* 段
.\start_web.bat
```

打开 http://127.0.0.1:8787/ ，勾选输入框上方的「语音访谈」：

1. 助手回复后自动用女声朗读（默认晓晓 `zh-CN-XiaoxiaoNeural`，温暖自然）；
2. 朗读结束自动开麦克风，体验者直接开口回答即可，识别文字会自动发送；
3. 打字回答随时可用：直接在输入框里写好点发送即可（访谈模式会自动带上追问指令）；开始打字时录音会自动停下、已打的字不会被语音识别覆盖；只想手动语音输入时，点麦克风按钮，转写进输入框后自己点发送；
4. 音色可在访谈条下拉里切换（晓涵情感、晓伊年轻、晓悠活泼等，全为中文女声，
   另有粤语/台湾女声可选）；浏览器会记住选择和开关状态；
5. 随时点「停止朗读」或取消勾选关闭；打字回答始终可用。

访谈开启时，每条手动发送的消息也会在后台自动加一段访谈指令
（一次只问一问、口语化、追问细节），助手会保持访谈员节奏，不需要你手动复述。

## 后端接口

`POST /api/voice/tts`，请求：`{"text": "...", "voice": "xiaoxiao", "rate": "+5%", "pitch": "+0Hz"}`。
成功返回 `{"url": "/media/voice/<hash>.mp3", "cached": bool, "voice_key", "voice_id", "rate", "pitch", "segments", "chars"}`。
音频落在 `runs/media/voice/`，由现有 `/media` 静态挂载提供，相同文本+音色直接命中缓存。
参数不合法返回 400；edge-tts 未安装/禁用/合成服务不可达返回 503，
前端收到 503 会自动回退浏览器自带中文女声朗读，对话不中断。

## 环境变量（见 .env.example）

- `VOICE_TTS_ENABLED=true`：后端合成总开关
- `VOICE_TTS_DEFAULT_VOICE=xiaoxiao`：默认音色
- `VOICE_TTS_RATE=+5%` / `VOICE_TTS_PITCH=+0Hz`：语速与音调

注意：Edge TTS 合成需要联网（调用微软语音服务），免费且无需 API Key；
离线环境会走浏览器回退音色，活人感弱一些。录音识别用浏览器
`SpeechRecognition`（Chrome/Edge），需要麦克风权限，识别服务由浏览器提供。

## 独立测试页（找不到访谈入口时先开这个）

`web/voice-test.html` 是可单独打开的语音访谈测试页（对话框形态，与主网页同款布局，不依赖主网页逻辑）：
点「开始访谈」→ 助手气泡提问、底部字幕条随女声朗读逐字高亮 → 开口回答实时转成字幕气泡或直接打字回答 → 全部问答留在对话流里，并可生成记录（可复制/下载）。
运行方式：完整项目启动后打开 http://127.0.0.1:8787/assets/voice-test.html
（主网页顶部也有醒目的「语音访谈测试」按钮直达本页）；或直接双击该 html 文件，
此时后端女声连不上会自动切浏览器女声，打字/识别流程同样可测。
你们产品接入时复用同一接口与流程：`POST /api/voice/tts` 播报问题，回答以文本回填即可。

## 测试

```powershell
python -m pytest tests/test_voice.py -q
python -m pytest -q   # 全量，确认原有测试不回归
```

## 豆包（火山引擎）女声

豆包音色是火山引擎云端大模型音色，**不能下载成音频文件装到本地**，
必须通过官方语音合成接口调用：登录火山引擎控制台 → 创建「语音合成」应用
（试用版有免费额度）→ 开通所选 voice_type → 把 AppID 与 Access Token
填入 `.env` 的 `VOLC_TTS_APP_ID` / `VOLC_TTS_ACCESS_TOKEN`。
提供方选择由 `VOICE_TTS_PROVIDER` 控制：`auto`（默认，配了凭据用豆包、
没配用 Edge 女声）/ `doubao` / `edge`，前端音色下拉会随当前提供方自动切换。

已内置的豆包女声 voice_type：

| key | voice_type | 说明 |
| --- | --- | --- |
| `vv`（默认） | `zh_female_vv_jupiter_bigtts` | 豆包 ViVi 女声 |
| `wanqudashu` | `zh_female_wanqudashu_moon_bigtts` | 官方算子默认女声 |
| `wenrouxiaoya` | `zh_female_wenrouxiaoya_mars_bigtts` | 温柔小雅 |
| `tianmeixiaoyu` | `zh_female_tianmeixiaoyu_mars_bigtts` | 甜美小玉 |
| `custom` | 环境变量 `VOLC_TTS_SPEAKER` | 任意控制台已开通的 voice_type |

调用方式为官方 HTTP 接口 `POST https://openspeech.bytedance.com/api/v1/tts`，
请求体含 app（appid/token/cluster）、user（uid）、audio（voice_type/mp3/
24000Hz/speed_ratio）、request（reqid/文本/submit），响应 `data` 为 base64 音频，
本模块解码后与分段缓存，落盘 `runs/media/voice/`。凭据只从 `.env` 读取，
不会写进任何返回给前端的响应；凭据错误或音色未开通时接口返回 503，
前端自动回退浏览器女声，对话不中断。

## 没声音 / 发不出去时先查这四件事

1. **要用完整项目目录启动**，不要直接双击打开 `web/index.html` 预览：
   在 `tools/opc-creator-agent/`（或本文件夹的完整副本）里运行 `start_web.bat`，
   浏览器打开 http://127.0.0.1:8787/ 。只打开 html 文件时没有后端，
   就会表现为发不出去、也没声音。
2. **发送需要 API Key**：页面右上角齿轮里填你的 API Key（或在 `.env` 里配好
   `OPENAI_API_KEY` 与 `OPENAI_MODEL` 后重启服务）。没配 Key 时点发送会弹出设置窗，这是程序的正常拦截提示，不是故障。
3. **没声音**：勾选「语音访谈」后看状态行。合成超过 15 秒会自动切到浏览器女声；
   若仍无声，确认电脑没静音、浏览器允许网页发声，并试一次“停止朗读”再等助手下一句；
   打字回答始终可用，不依赖语音。
4. **改完文件要重启服务**：`webapp.py`/`voice.py` 改动后停掉旧进程重新运行 `start_web.bat`；
   只改前端文件时浏览器Ctrl+F5强制刷新即可。

## 已知边界

- 这是「助手出声 + 体验者开口答」的本地访谈闭环，不包含自动外呼电话；
- 朗读只覆盖页面上最后一条助手回复，工具结果不朗读；
- 录音识别依赖浏览器支持，Firefox 不支持时麦克风按钮置灰、打字兜底。

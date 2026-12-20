# First100 Agent

[打开宣传首页](https://yushengw0702-prog.github.io/first100/) · [查看工作台源码](validation/) · [查看 Agent 服务](opc_agent/study.py)

First100 是一个本地运行的产品验证工作台。用户输入产品链接或资料，确认研究计划与画像报告，制作宣传素材，检索并复核候选用户，发起邀请，完成体验访谈，再生成研究报告和产品知识库。

宣传首页可以在 GitHub Pages 公开预览。完整工作台需要 Python 服务、DeepSeek 服务端密钥及本机浏览器连接器。GitHub Pages 只托管静态文件，不能执行招募和访谈服务。公开网页的「加入招募」会打开访问者本机的工作台地址。访问者需要先在自己的电脑启动服务，才能进入完整流程。

## 在本机运行工作台

要求 Python 3.12、Chromium 浏览器，并根据所用功能安装 FFmpeg、Node.js。macOS 可双击 `启动 First100.command`。也可以执行

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
.venv/bin/python -m uvicorn opc_agent.study:app --host 127.0.0.1 --port 8788
```

在 `.env` 中配置自己的 DeepSeek 密钥，打开 http://127.0.0.1:8788/。首次访问默认进入宣传首页。社交平台检索需要浏览器连接器和已登录的平台账号。邀请只有在用户确认「开始建联」后才发送。

## 主要目录

- `validation/` 包含宣传页、工作台、受访者页和报告页
- `opc_agent/` 包含 Agent、浏览器采集、招募、访谈与报告服务
- `browser-connector/` 包含浏览器连接器
- `remotion/` 包含宣传视频模板
- `tests/` 包含测试

密钥、浏览器会话、运行记录和受访者数据不在公开仓库中。部署给多人使用还需要独立后端、账号隔离与授权浏览器连接方案。

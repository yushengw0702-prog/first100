# Agent 持久记忆

这里存放 OPC 助理每次启动都会加载的硬性规则和工作流原文。

- `hard_rules.md`：系统级硬性规则，由 `opc_agent/assistant.py` 的 `_system_prompt()` 在每次请求时注入系统消息；普通对话不能修改。
- `url-to-launch-kit/`：`url-to-launch-kit.zip` 的原始工作流文件（`SKILL.md`、`agents/openai.yaml`、`assets/product-intake.md`）。
- `url-to-launch-kit/SOURCE.md`：来源 zip 的 SHA-256 与导入说明。

修改硬性规则后，请重启网站服务，并运行 `python -m pytest -q` 检查测试。`memory/` 目录不包含任何 API Key 或私人凭据。

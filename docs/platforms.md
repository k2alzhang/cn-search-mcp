# 平台配置矩阵

本仓库在根目录预置了主流 AI 编程客户端的项目级 MCP 配置。服务器本身是纯
Python 标准库实现，**不需要安装任何 MCP 依赖或客户端插件**；客户端自身如果尚未
安装，请按该客户端官方方式安装。

使用原则：

- 项目配置里的 `server.py` 默认从项目根目录解析；如果客户端从其他目录启动，
  把 `args` 改成绝对路径。
- Windows 上如果只有 `python`，把 `python3` 改成 `python`，或写 Python 绝对路径。
- 首次使用通常需要在客户端里信任项目、批准 MCP 服务器或启用项目级 MCP。
- 不需要 API Key，不需要编译；如仓库有 CI，只在 GitHub Actions 里做语法与配置校验。

## 已预置配置

| 平台 | 项目级配置文件 | 说明 |
| --- | --- | --- |
| Claude Code | `.mcp.json` | 根目录自动识别；首次用 `/mcp` 批准 |
| VS Code Copilot | `.mcp.json` | 工作区根配置，需开启实验性工作区 MCP 支持 |
| Cursor | `.cursor/mcp.json` | 支持 `${workspaceFolder}` |
| Windsurf / Devin | `.devin/mcp_config.json` | 新版 Devin Local；Windsurf 旧版见下方全局配置 |
| Cline | 无项目级文件 | 用全局设置或 `cline mcp add` |
| Roo Code | `.roo/mcp.json` | 默认工作目录为工作区根 |
| Kilo Code | `.kilocode/mcp.json` | VS Code 扩展项目级配置 |
| Continue | `.continue/mcpServers/cn-web-search.json` | 支持 Claude 风格 JSON |
| Codex CLI | `.codex/config.toml` | 仅受信任项目读取 |
| Gemini CLI | `.gemini/settings.json` | 仅受信任项目读取 |
| Trae | `.trae/mcp.json` | 需在设置里启用“项目级 MCP” |
| Kiro | `.kiro/settings/mcp.json` | 工作区配置优先于用户配置 |
| Zed | `.zed/settings.json` | 使用 `context_servers`，不是 `mcpServers` |
| OpenCode | `opencode.json.example` | 复制为 `opencode.json` 使用 |
| Claude Desktop | 全局配置 | 见下方路径 |
| GitHub Copilot CLI | `~/.copilot/mcp-config.json` | 与 VS Code Copilot 原生格式一致 |

> VS Code 旧的 `.vscode/mcp.json` 使用已弃用的 `servers` 格式，新版本建议使用
> 工作区根 `.mcp.json` 或 `~/.copilot/mcp-config.json`。

## 通用绝对路径写法

如果某个客户端没有正确解析相对路径，直接把整个服务器命令改成绝对路径：

```json
{
  "mcpServers": {
    "cn-web-search": {
      "command": "python3",
      "args": [
        "/absolute/path/to/cn-search-mcp/server.py"
      ]
    }
  }
}
```

Termux 示例：

```json
{
  "mcpServers": {
    "cn-web-search": {
      "command": "/data/data/com.termux/files/usr/bin/python3",
      "args": [
        "/storage/emulated/0/阅图锁屏/search-mcp/server.py"
      ]
    }
  }
}
```

## Cline

Cline 没有项目级 MCP 文件。用 CLI：

```bash
cline mcp add cn-web-search --yes -- \
  python3 /absolute/path/to/cn-search-mcp/server.py
```

或编辑全局配置：

- CLI：`~/.cline/data/settings/cline_mcp_settings.json`
- VS Code 扩展：Cline 面板 → MCP Servers → Configure → Configure MCP Servers

```json
{
  "mcpServers": {
    "cn-web-search": {
      "command": "python3",
      "args": ["/absolute/path/to/cn-search-mcp/server.py"],
      "disabled": false,
      "autoApprove": []
    }
  }
}
```

## Claude Desktop

配置文件：

- macOS：`~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows：`%APPDATA%\Claude\claude_desktop_config.json`
- Linux：`~/.config/Claude/claude_desktop_config.json`

```json
{
  "mcpServers": {
    "cn-web-search": {
      "command": "python3",
      "args": ["/absolute/path/to/cn-search-mcp/server.py"]
    }
  }
}
```

## GitHub Copilot CLI

配置路径：`~/.copilot/mcp-config.json`（或 `$COPILOT_HOME/mcp-config.json`）。

```json
{
  "mcpServers": {
    "cn-web-search": {
      "type": "stdio",
      "command": "python3",
      "args": ["/absolute/path/to/cn-search-mcp/server.py"]
    }
  }
}
```

## Windsurf 旧版

旧版 Windsurf 读取 `~/.codeium/windsurf/mcp_config.json`：

```json
{
  "mcpServers": {
    "cn-web-search": {
      "command": "python3",
      "args": ["/absolute/path/to/cn-search-mcp/server.py"]
    }
  }
}
```

新版 Devin / Windsurf 使用项目级 `.devin/mcp_config.json` 或用户级
`~/.config/devin/mcp_config.json`。

## Kilo Code CLI

新版 Kilo CLI 使用 `kilo.json` / `.kilo/kilo.json` 的 `mcp` 字段：

```json
{
  "mcp": {
    "cn-web-search": {
      "type": "local",
      "command": ["python3", "server.py"],
      "enabled": true
    }
  }
}
```

VS Code 扩展仍读取 `.kilocode/mcp.json`（仓库已提供）。

## OpenCode

把仓库里的 `opencode.json.example` 复制为项目根目录 `opencode.json`：

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "cn-web-search": {
      "type": "local",
      "command": ["python3", "server.py"],
      "enabled": true
    }
  }
}
```

全局配置可合并到 `~/.config/opencode/opencode.jsonc`；仓库另附
`opencode.json.example`。

## 检查与排错

1. 先确认服务器本身可运行：

   ```bash
   python3 server.py --search "test" --engine bing --count 1
   ```

2. 确认客户端的 MCP 面板/日志里服务器状态为 connected。
3. 工具名通常带平台前缀，例如 Claude Code 里的
   `mcp__cn-web-search__web_search`；其他客户端可能显示为
   `cn-web-search / web_search`。
4. 如果客户端从非项目目录启动，使用绝对路径。
5. 如果某个引擎失败，`engine="all"` 仍会返回其他引擎结果，失败原因在 `errors` 字段。

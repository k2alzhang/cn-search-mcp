# 中国多引擎搜索 MCP 服务器

一个零依赖的 MCP（Model Context Protocol）服务器：一次接入 **Bing 中国、百度、360 搜索、搜狗**，把网页搜索结果以 JSON 列表返回给 AI 客户端。不包含 Google。

仓库里已经预置 Claude Code、Cursor、Windsurf/Devin、Cline、Roo Code、Kilo Code、Continue、Codex、Gemini CLI、Trae、Kiro、Zed、VS Code Copilot、OpenCode、Claude Desktop 等主流 AI 编程客户端的 MCP 配置。

仓库：<https://github.com/k2alzhang/cn-search-mcp>

- 不需要任何 API Key
- 只用 Python 标准库，无需 `pip install`
- 不需要安装或编译任何 MCP 组件；客户端本身需已安装
- 支持单引擎搜索，也支持 `engine="all"` 四引擎并发合并
- 返回标题、链接、摘要、显示域名、发布日期、引擎和排名

## 支持平台

| 平台 | 项目级配置 |
| --- | --- |
| Claude Code / VS Code Copilot | `.mcp.json` |
| Cursor | `.cursor/mcp.json` |
| Windsurf / Devin | `.devin/mcp_config.json` |
| Roo Code | `.roo/mcp.json` |
| Kilo Code | `.kilocode/mcp.json` |
| Continue | `.continue/mcpServers/cn-web-search.json` |
| Codex CLI | `.codex/config.toml` |
| Gemini CLI | `.gemini/settings.json` |
| Trae | `.trae/mcp.json` |
| Kiro | `.kiro/settings/mcp.json` |
| Zed | `.zed/settings.json` |
| OpenCode | `opencode.json.example`（复制为 `opencode.json`） |
| Cline / Claude Desktop / Copilot CLI | 见 [docs/platforms.md](docs/platforms.md) |

克隆仓库并打开项目后，多数客户端会自动读取对应配置；首次使用需要在客户端里
信任项目、批准 MCP 服务器或启用项目级 MCP。完整路径、全局配置和排错说明见
[docs/platforms.md](docs/platforms.md)。

## 支持引擎

| engine | 站点 | 实现方式 |
| --- | --- | --- |
| `bing` | `cn.bing.com` | 解析自然结果 HTML，失败时回退 RSS |
| `baidu` | `www.baidu.com` | 解析 `div.c-container`，从 `mu` 属性取真实 URL |
| `so` | `www.so.com`（360） | 解析 `li.res-list`，从 `data-mdurl` 取真实 URL |
| `sogou` | `m.sogou.com`（移动端） | 移动端结果页，从 `url=` 参数还原真实 URL |
| `all` | 以上四个 | 四引擎并发查询，按排名交错合并并去重 |

> 搜狗桌面版 `www.sogou.com` 很容易跳验证码；服务器使用移动端页面 + 移动 UA，稳定性更好。

## 文件

```
cn-search-mcp/
├── server.py
├── test_server.py
├── .mcp.json                        # Claude Code / VS Code Copilot
├── .cursor/mcp.json                 # Cursor
├── .devin/mcp_config.json           # Windsurf / Devin
├── .roo/mcp.json                    # Roo Code
├── .kilocode/mcp.json               # Kilo Code
├── .continue/mcpServers/            # Continue
├── .codex/config.toml               # Codex CLI
├── .gemini/settings.json            # Gemini CLI
├── .trae/mcp.json                   # Trae
├── .kiro/settings/mcp.json          # Kiro
├── .zed/settings.json               # Zed
├── CLAUDE.md
├── AGENTS.md
├── opencode.json.example
├── docs/platforms.md
├── .github/workflows/ci.yml
├── LICENSE
├── .gitignore
└── README.md
```

## 快速测试

```bash
cd cn-search-mcp

# 单引擎
python server.py --search "python mcp" --engine baidu --count 5
python server.py --search "python mcp" --engine so --count 5
python server.py --search "python mcp" --engine sogou --count 5

# 四引擎并发
python server.py --search "python mcp" --engine all --count 3

# MCP 协议端到端测试
python test_server.py
```

要求 Python 3.9+，Termux、Linux、macOS、Windows 均可。`--engine` 还接受
`360`、`百度`、`搜狗`、`必应`、`全部` 等别名。

## 在 Claude Code 中配置

仓库根目录已经提供 `.mcp.json`，Claude Code 在该项目目录启动时会识别
`cn-web-search`。首次使用需要在 Claude Code 里通过 `/mcp` 或工作区信任对话框
批准项目级 MCP 服务器。

也可以直接用 CLI 注册到用户级（所有项目可用）：

```bash
claude mcp add --scope user cn-web-search -- \
  python3 /absolute/path/to/cn-search-mcp/server.py
```

Termux 下建议使用绝对解释器路径，例如：

```bash
claude mcp add --scope user cn-web-search -- \
  /data/data/com.termux/files/usr/bin/python3 \
  /path/to/cn-search-mcp/server.py
```

检查连接：

```bash
claude mcp list
claude mcp get cn-web-search
```

Windows 上如果命令是 `python` 而不是 `python3`，把 `.mcp.json` 和命令里的
`python3` 改成 `python`，或写 Python 的绝对路径。

在 Claude Code 会话内也可以运行 `/mcp` 查看状态或重新连接。

如果还没有安装 Claude Code：

```bash
npm install -g @anthropic-ai/claude-code
```

> **Termux / Android 注意**：Claude Code 从 2.1.113 起改为原生二进制，
> 官方没有发布 Android 包。Termux 上可以装最后一个纯 JS 版本
> `npm install -g @anthropic-ai/claude-code@2.1.112` 并设置
> `DISABLE_AUTOUPDATER=1`，或者使用 proot/glibc-runner 方案；
> 最稳妥的方式仍然是在 macOS / Linux / Windows 上运行 Claude Code。
> 本项目本身是标准 stdio MCP，不依赖 Claude Code 的安装方式。

### Claude Code 提示词

项目根目录已经包含 `CLAUDE.md`，Claude Code 会自动把它作为项目说明加载。
也可以直接在会话里发送下面的提示词：

```text
需要查询网页资料、最新信息或验证事实时，优先调用 cn-web-search 的
web_search 工具（Claude Code 中通常显示为 mcp__cn-web-search__web_search）。

使用策略：
- 中文综合搜索默认用 engine=bing；
- 需要百度百科、中文社区或国内资料时用 engine=baidu；
- 需要多来源交叉验证时用 engine=all，count=3~5；
- 360 用 engine=so，搜狗用 engine=sogou。

拿到结果后：
1. 优先引用结果里的 title 和 url，不要编造链接；
2. 多来源冲突时说明分歧，不要强行合并；
3. 某个引擎失败时，根据 errors 说明原因并继续使用其他引擎；
4. 搜索结果只是线索，关键结论尽量打开原文确认。
```

## 在 OpenCode 中配置

把 `opencode.json.example` 复制为项目根目录 `opencode.json`，或合并到全局
`~/.config/opencode/opencode.json` / `opencode.jsonc`：

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "cn-web-search": {
      "type": "local",
      "command": [
        "python3",
        "/path/to/cn-search-mcp/server.py"
      ],
      "enabled": true
    }
  }
}
```

重启 OpenCode 后，工具通常显示为：

`cn-web-search_web_search`

Termux 下建议把 `python3` 和脚本路径都写成绝对路径，例如
`/data/data/com.termux/files/usr/bin/python`；把 `/path/to/cn-search-mcp`
替换为实际克隆目录。

## 在 Claude Desktop 中配置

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

配置路径：

- macOS：`~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows：`%APPDATA%\Claude\claude_desktop_config.json`
- Linux：`~/.config/Claude/claude_desktop_config.json`

## 工具参数

工具名：`web_search`

| 参数 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `query` | string | 是 | — | 搜索关键词，原样传给对应引擎 |
| `engine` | string | 否 | `bing` | `bing` / `baidu` / `so` / `sogou` / `all` |
| `count` | integer | 否 | 10 | **每个引擎**返回上限，范围 1–10 |
| `market` | string | 否 | `zh-CN` | Bing 专用；其他引擎忽略 |
| `safe_search` | string | 否 | `moderate` | Bing 专用；`off` / `moderate` / `strict` |

## 返回格式

单引擎：

```json
{
  "query": "python mcp",
  "engine": "baidu",
  "engine_label": "Baidu",
  "count": 2,
  "fetched_at": "2026-12-11T08:35:15Z",
  "results": [
    {
      "title": "解锁新技能:用Python让你的AI Agent快速连接MCP工具",
      "url": "https://cloud.tencent.com/developer/article/2586603",
      "snippet": "mcp的链接需要用到一个api调用的apikey ...",
      "display_url": "cloud.tencent.com",
      "published": "2025年11月12日",
      "engine": "baidu",
      "rank": 1,
      "engines": ["baidu"]
    }
  ]
}
```

四引擎合并：

```json
{
  "query": "python mcp",
  "engine": "all",
  "count": 8,
  "fetched_at": "2026-12-11T08:35:31Z",
  "by_engine": {
    "bing": 2,
    "baidu": 2,
    "so": 2,
    "sogou": 2
  },
  "errors": {},
  "results": [
    {
      "title": "MCP Python SDK - GitHub",
      "url": "https://github.com/modelcontextprotocol/python-sdk",
      "engine": "bing",
      "rank": 1,
      "engines": ["bing"]
    }
  ]
}
```

- `engine="all"` 时按第 1 名、第 2 名……交错排列各引擎结果，避免被单一引擎占满；
  合并后的每条结果带 `global_rank`。
- 不同引擎返回相同 URL 时只保留一条，`engines` 数组会记录所有命中的引擎。
- 某个引擎失败不会影响其他引擎；失败原因放在 `errors` 中。

## 实现说明

### Bing 中国

请求 `https://cn.bing.com/search?q=...`，解析 `<li class="b_algo">`；
如果 HTML 失败或没有解析到结果，回退到 `format=rss`。Bing 的 `/ck/a?...&u=a1...`
跳转链接会做 Base64URL 解码。

### 百度

请求 `https://www.baidu.com/s?wd=...`，按 `<div class="...c-container...">`
切块，标题取 `<h3>`，摘要取 `summary-text`，发布日期取 `prefix-time`。
百度结果标题链接是 `www.baidu.com/link?url=...` 跳转，服务器直接从结果容器的
`mu="https://..."` 属性取真实 URL，避免逐条跟随跳转。

### 360 搜索

请求 `https://www.so.com/s?q=...`，按 `<li class="...res-list...">` 切块，
标题取 `h3.res-title`，摘要取 `res-list-summary`，真实 URL 取链接上的
`data-mdurl` 属性。

### 搜狗

桌面版 `www.sogou.com` 对非浏览器流量经常返回验证码，因此请求移动端
`https://m.sogou.com/web/searchList.jsp?keyword=...` 并发送移动 UA。
从结果卡片标题链接的 `url=` / `pcurl=` 参数中解出真实 URL。
如果仍然遇到验证码，会返回明确的错误，而不是空结果。

## 注意事项

- 四个引擎都是**非官方页面解析**，不是正式搜索 API。页面改版、限流、地区合规
  提示或人机验证都可能导致某个引擎失败；`engine="all"` 会保留其他引擎的结果。
- 每个引擎第一页通常提供 5–10 条自然结果，因此 `count` 上限为 10。
- 百度、360、搜狗会按所在地区和法律要求过滤部分结果，这是搜索引擎自身行为。
- 高频调用可能触发验证码。建议控制频率，或为生产环境接入各厂商的正式 API。
- 服务器只发起 GET 请求，不收集、不持久化查询数据。
- 需要代理时，`urllib` 会读取 `HTTPS_PROXY` / `HTTP_PROXY` 环境变量：

  ```bash
  export HTTPS_PROXY=http://127.0.0.1:7890
  python server.py --search "test" --engine all
  ```

## 协议细节

- 传输：stdio，换行分隔的 JSON-RPC 2.0
- 支持方法：`initialize`、`notifications/initialized`、`ping`、
  `tools/list`、`tools/call`
- 协议版本：`2025-06-18`（兼容 `2025-03-26`、`2024-11-05`）
- 工具错误使用 `isError: true` 返回，不中断 MCP 会话

## License

[MIT](LICENSE) © 2026 k2alzhang

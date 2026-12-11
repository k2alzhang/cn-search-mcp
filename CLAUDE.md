# Claude Code 项目说明

本项目是一个零依赖的中国多引擎搜索 MCP 服务器，工具名为 `web_search`
（Claude Code 中通常显示为 `mcp__cn-web-search__web_search`）。

## 搜索工具使用策略

需要查询网页资料、最新信息或验证事实时，优先调用 `cn-web-search` 的
`web_search` 工具：

- 中文综合搜索默认用 `engine=bing`。
- 需要百度百科、中文社区或国内资料时用 `engine=baidu`。
- 需要多来源交叉验证时用 `engine=all`，`count=3~5`。
- 360 用 `engine=so`，搜狗用 `engine=sogou`。
- 单次请求每个引擎最多返回 10 条结果。

拿到结果后：

1. 优先引用结果里的 `title` 和 `url`，不要编造链接。
2. 多来源冲突时说明分歧，不要强行合并。
3. 某个引擎失败时，根据返回的 `errors` 说明原因，并继续使用其他引擎。
4. 搜索结果只是线索，关键结论尽量打开原文确认。

## 直接运行

```bash
python server.py --search "python mcp" --engine all --count 3
python test_server.py
```

## MCP 配置

项目根目录的 `.mcp.json` 已注册 `cn-web-search`。首次在 Claude Code 中使用时，
通过 `/mcp` 或工作区信任对话框批准该项目级服务器。

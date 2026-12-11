# Agent Instructions

This repository provides the `cn-web-search` MCP server. Its tool is named
`web_search` (some clients expose it as `mcp__cn-web-search__web_search`).

Use it whenever you need current web information, documentation, or fact
checking:

- Default to `engine="bing"` for general Chinese queries.
- Use `engine="baidu"` for Baidu Baike, Chinese communities, and mainland
  sources.
- Use `engine="so"` for 360 Search and `engine="sogou"` for Sogou.
- Use `engine="all"` with `count=3..5` when you need cross-source verification.

After searching:

1. Cite the returned `title` and `url`; never invent links.
2. When sources disagree, state the disagreement instead of merging it away.
3. If an engine fails, read the `errors` field and continue with the others.
4. Treat snippets as leads; open the original page before relying on critical
   details.

The server requires no API key and no extra Python dependencies. Run it
directly with `python3 server.py`; MCP configuration examples are in the
repository root.

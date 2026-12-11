#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP stdio server for Chinese web search engines.

Supported engines:
  * Bing China  (https://cn.bing.com)
  * Baidu       (https://www.baidu.com)
  * 360 Search  (https://www.so.com)
  * Sogou       (https://m.sogou.com, mobile endpoint)

No API key and no third-party dependencies (Python standard library only).

The server implements the MCP stdio transport subset needed for tools:
initialize, notifications/initialized, ping, tools/list, tools/call.

Manual test:
    python server.py --search "python mcp" --engine baidu --count 5
    python server.py --search "python mcp" --engine all --count 3
"""

from __future__ import annotations

import argparse
import base64
import gzip
import html as html_lib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from typing import Any, Dict, List, Optional

SERVER_NAME = "cn-web-search"
SERVER_VERSION = "2.0.0"
LATEST_PROTOCOL = "2025-06-18"
SUPPORTED_PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")

DEFAULT_ENGINE = "bing"
DEFAULT_MARKET = "zh-CN"
MAX_RESULTS = 10
REQUEST_TIMEOUT = 15

BING_BASE = "https://cn.bing.com"
BAIDU_BASE = "https://www.baidu.com"
SO_BASE = "https://www.so.com"
SOGOU_BASE = "https://m.sogou.com"

DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Mobile Safari/537.36"
)

HTML_ACCEPT = (
    "text/html,application/xhtml+xml,application/xml;q=0.9,"
    "image/avif,image/webp,*/*;q=0.8"
)
RSS_ACCEPT = "application/rss+xml,application/xml;q=0.9,*/*;q=0.8"

MARKET_RE = re.compile(r"^[A-Za-z]{2}-[A-Za-z]{2}$")
DATE_PREFIX_RE = re.compile(
    r"^("
    r"\d{4}年\d{1,2}月\d{1,2}日"
    r"|\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}/\d{1,2}/\d{4}"
    r"|[A-Za-z]{3,9}\s+\d{1,2},\s+\d{4}"
    r"|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}"
    r"|\d+\s*(?:秒|分钟|小时|天|周|个月|年)前"
    r"|\d+\s*(?:seconds?|minutes?|hours?|days?|weeks?|months?|years?)\s+ago"
    r"|昨天|前天|今天|yesterday|today"
    r")"
    r"\s*[·\-–—]?\s*",
    re.IGNORECASE,
)

ENGINE_LABELS = {
    "bing": "Bing China",
    "baidu": "Baidu",
    "so": "360 Search",
    "sogou": "Sogou",
}
ENGINE_ALIASES = {
    "bing": "bing",
    "必应": "bing",
    "baidu": "baidu",
    "百度": "baidu",
    "so": "so",
    "360": "so",
    "so.com": "so",
    "360搜索": "so",
    "sogou": "sogou",
    "搜狗": "sogou",
    "all": "all",
    "全部": "all",
}
ALL_ENGINES = ("bing", "baidu", "so", "sogou")


class SearchError(RuntimeError):
    """Raised when an engine cannot be reached or returns no parsable results."""


# ---------------------------------------------------------------------------
# Text / URL helpers
# ---------------------------------------------------------------------------


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def strip_html(value: str) -> str:
    """Remove tags/entities from a small HTML fragment and normalize spaces."""
    if not value:
        return ""
    parser = _TextExtractor()
    try:
        parser.feed(value)
        parser.close()
    except Exception:
        pass
    text = "".join(parser.parts) if parser.parts else re.sub(r"<[^>]+>", " ", value)
    text = html_lib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        r"\b" + re.escape(name) + r"\s*=\s*[\"']([^\"']*)[\"']",
        tag,
        re.IGNORECASE,
    )
    if not match:
        return None
    return html_lib.unescape(match.group(1))


def _hostname(url: str) -> str:
    try:
        host = urllib.parse.urlparse(url).netloc.lower()
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def decode_bing_url(url: str) -> str:
    """Unwrap Bing's /ck/a redirect links into the real destination URL."""
    url = html_lib.unescape(url or "").strip()
    if not url:
        return url
    if url.startswith("//"):
        url = "https:" + url

    parsed = urllib.parse.urlparse(url)
    if parsed.netloc.lower().endswith("bing.com") and parsed.path.startswith("/ck/a"):
        query = urllib.parse.parse_qs(parsed.query)
        raw = (query.get("u") or [""])[0]
        if raw:
            candidates = [raw[2:]] if raw.startswith("a1") else []
            candidates.append(raw)
            for candidate in candidates:
                padded = candidate + "=" * (-len(candidate) % 4)
                try:
                    decoded = base64.urlsafe_b64decode(padded).decode(
                        "utf-8", "replace"
                    )
                except Exception:
                    continue
                if decoded.startswith(("http://", "https://")):
                    return decoded
    return url


def normalise_url(url: str, base: str = BING_BASE) -> str:
    url = html_lib.unescape(url or "").strip()
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        return urllib.parse.urljoin(base + "/", url)
    return url


def _url_key(url: str) -> str:
    """Normalized key used to merge the same result across engines."""
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return url
    path = parsed.path.rstrip("/") or "/"
    return "%s://%s%s?%s" % (
        parsed.scheme.lower(),
        parsed.netloc.lower(),
        path,
        parsed.query,
    )


def _query_param(url: str, names: List[str]) -> Optional[str]:
    query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    for name in names:
        values = query.get(name)
        if values and values[0].startswith(("http://", "https://")):
            return values[0]
    return None


def _date_prefix(text: str) -> Optional[str]:
    match = DATE_PREFIX_RE.match(text or "")
    return match.group(1) if match else None


def _make_result(
    title: str,
    url: str,
    snippet: str = "",
    display_url: str = "",
    published: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    title = strip_html(title)
    url = normalise_url(url)
    if not title or not url.startswith(("http://", "https://")):
        return None
    snippet = strip_html(snippet)
    display_url = strip_html(display_url) or _hostname(url)
    if not published:
        published = _date_prefix(snippet)
    return {
        "title": title,
        "url": url,
        "snippet": snippet,
        "display_url": display_url,
        "published": published,
    }


# ---------------------------------------------------------------------------
# HTTP client
# ---------------------------------------------------------------------------


class HttpClient:
    """Cookie-aware HTTP client with one retry and gzip support."""

    def __init__(
        self,
        timeout: int = REQUEST_TIMEOUT,
        user_agent: str = DESKTOP_UA,
    ) -> None:
        self.timeout = timeout
        self.user_agent = user_agent
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(CookieJar())
        )

    def get(
        self,
        url: str,
        accept: str = HTML_ACCEPT,
        referer: Optional[str] = None,
    ) -> str:
        headers = {
            "User-Agent": self.user_agent,
            "Accept": accept,
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip, deflate",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
            "Upgrade-Insecure-Requests": "1",
        }
        if referer:
            headers["Referer"] = referer

        last_error: Optional[Exception] = None
        for attempt in range(2):
            try:
                request = urllib.request.Request(url, headers=headers)
                with self._opener.open(request, timeout=self.timeout) as response:
                    raw = response.read()
                    encoding = (response.headers.get("Content-Encoding") or "").lower()
                    if "gzip" in encoding:
                        raw = gzip.decompress(raw)
                    elif "deflate" in encoding:
                        try:
                            raw = zlib.decompress(raw)
                        except zlib.error:
                            raw = zlib.decompress(raw, -zlib.MAX_WBITS)
                    charset = response.headers.get_content_charset() or "utf-8"
                    return raw.decode(charset, errors="replace")
            except urllib.error.HTTPError as exc:
                last_error = exc
                if exc.code not in (429, 500, 502, 503, 504):
                    break
            except Exception as exc:  # network, DNS, timeout, decompression
                last_error = exc
            if attempt == 0:
                time.sleep(0.4)
        raise SearchError("请求失败：%s" % (last_error,))


# ---------------------------------------------------------------------------
# Bing China
# ---------------------------------------------------------------------------

_BING_ALGO_RE = re.compile(
    r'<li\b[^>]*class="[^"]*\bb_algo\b[^"]*"[^>]*>', re.IGNORECASE
)
_BING_H2_RE = re.compile(r"<h2\b[^>]*>(.*?)</h2>", re.IGNORECASE | re.DOTALL)
_BING_A_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.IGNORECASE | re.DOTALL)
_BING_HREF_RE = re.compile(r'href\s*=\s*["\']([^"\']+)["\']', re.IGNORECASE)
_BING_CAPTION_RE = re.compile(
    r'<div\b[^>]*class="[^"]*\bb_caption\b[^"]*"[^>]*>(.*?)</div>',
    re.IGNORECASE | re.DOTALL,
)
_BING_P_RE = re.compile(r"<p\b[^>]*>(.*?)</p>", re.IGNORECASE | re.DOTALL)
_BING_CITE_RE = re.compile(r"<cite\b[^>]*>(.*?)</cite>", re.IGNORECASE | re.DOTALL)


def _bing_url(query: str, market: str, safe_search: str, rss: bool = False) -> str:
    lowered = market.lower()
    if lowered == "zh-cn":
        setlang = "zh-Hans"
    elif lowered == "zh-tw":
        setlang = "zh-Hant"
    else:
        setlang = lowered.split("-", 1)[0]
    params = [
        ("q", query),
        ("mkt", market),
        ("setlang", setlang),
    ]
    if safe_search:
        params.append(("adlt", safe_search))
    if rss:
        params.append(("format", "rss"))
    return BING_BASE + "/search?" + urllib.parse.urlencode(params)


def _parse_bing_html(page: str) -> List[Dict[str, Any]]:
    positions = [match.start() for match in _BING_ALGO_RE.finditer(page)]
    results: List[Dict[str, Any]] = []

    for index, start in enumerate(positions):
        end = (
            positions[index + 1]
            if index + 1 < len(positions)
            else min(len(page), start + 25_000)
        )
        chunk = page[start:end]
        opening_tag = chunk[: chunk.find(">") + 1]
        if re.search(r"\bb_ad\b", opening_tag, re.IGNORECASE):
            continue

        heading = _BING_H2_RE.search(chunk)
        if not heading:
            continue
        anchor = _BING_A_RE.search(heading.group(1))
        if not anchor:
            continue
        href = _BING_HREF_RE.search(anchor.group(1))
        if not href:
            continue

        url = normalise_url(decode_bing_url(href.group(1)))
        title = strip_html(anchor.group(2))
        if not url or not title:
            continue

        snippet = ""
        caption = _BING_CAPTION_RE.search(chunk)
        if caption:
            paragraph = _BING_P_RE.search(caption.group(1))
            snippet = strip_html(
                paragraph.group(1) if paragraph else caption.group(1)
            )
        if not snippet:
            paragraph = _BING_P_RE.search(chunk[heading.end() :])
            if paragraph:
                snippet = strip_html(paragraph.group(1))

        cite = _BING_CITE_RE.search(chunk)
        display_url = strip_html(cite.group(1)) if cite else ""

        result = _make_result(title, url, snippet, display_url)
        if result:
            results.append(result)

    return results


def _parse_bing_rss(xml_text: str, limit: int) -> List[Dict[str, Any]]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise SearchError("Bing RSS 返回了无效 XML：%s" % (exc,))

    results: List[Dict[str, Any]] = []
    for item in root.findall("./channel/item"):
        result = _make_result(
            item.findtext("title") or "",
            decode_bing_url(item.findtext("link") or ""),
            item.findtext("description") or "",
            published=(item.findtext("pubDate") or "").strip() or None,
        )
        if result:
            results.append(result)
        if len(results) >= limit:
            break
    return results


def _search_bing(
    http: HttpClient,
    query: str,
    count: int,
    market: str,
    safe_search: str,
) -> List[Dict[str, Any]]:
    html_error: Optional[Exception] = None
    results: List[Dict[str, Any]] = []
    try:
        page = http.get(_bing_url(query, market, safe_search))
        results = _parse_bing_html(page)
    except Exception as exc:
        html_error = exc

    if not results:
        try:
            rss_text = http.get(
                _bing_url(query, market, safe_search, rss=True),
                accept=RSS_ACCEPT,
            )
            results = _parse_bing_rss(rss_text, count)
        except Exception as rss_error:
            detail = rss_error if html_error is None else html_error
            raise SearchError("Bing 未返回可解析结果：%s" % (detail,))

    if not results:
        raise SearchError("Bing 未返回任何结果（可能触发限流）")
    return results[:count]


# ---------------------------------------------------------------------------
# Baidu
# ---------------------------------------------------------------------------

_BAIDU_CONTAINER_RE = re.compile(
    r'<div[^>]*class="[^"]*\bc-container\b[^"]*"[^>]*>', re.IGNORECASE
)
_BAIDU_SUMMARY_RE = re.compile(
    r'class="[^"]*summary-text[^"]*"[^>]*>(.*?)</span>',
    re.IGNORECASE | re.DOTALL,
)
_BAIDU_PREFIX_TIME_RE = re.compile(
    r'class="[^"]*prefix-time[^"]*"[^>]*>(.*?)</span>',
    re.IGNORECASE | re.DOTALL,
)
_BAIDU_ABSTRACT_RE = re.compile(
    r'data-module="abstract"[^>]*>(.*?)</div>\s*</div>',
    re.IGNORECASE | re.DOTALL,
)


def _search_baidu(
    http: HttpClient,
    query: str,
    count: int,
) -> List[Dict[str, Any]]:
    url = BAIDU_BASE + "/s?" + urllib.parse.urlencode(
        {"wd": query, "rn": "10", "ie": "utf-8"}
    )
    page = http.get(url, referer=BAIDU_BASE + "/")
    if "百度安全验证" in page or "wappass.baidu.com" in page:
        raise SearchError("百度触发了安全验证，请稍后重试或更换出口 IP")

    containers = list(_BAIDU_CONTAINER_RE.finditer(page))
    results: List[Dict[str, Any]] = []
    for index, match in enumerate(containers):
        end = (
            containers[index + 1].start()
            if index + 1 < len(containers)
            else min(len(page), match.start() + 20_000)
        )
        chunk = page[match.start() : end]
        opening_tag = match.group(0)

        target = _attr(opening_tag, "mu")
        if not target or not target.startswith(("http://", "https://")):
            data_url = re.search(r'\bdata-url="([^"]+)"', chunk[:3000], re.IGNORECASE)
            target = html_lib.unescape(data_url.group(1)) if data_url else None
        if not target or not target.startswith(("http://", "https://")):
            continue

        heading = re.search(r"<h3\b[^>]*>(.*?)</h3>", chunk, re.DOTALL | re.IGNORECASE)
        if not heading:
            continue
        anchor = re.search(
            r"<a\b[^>]*>(.*?)</a>", heading.group(1), re.DOTALL | re.IGNORECASE
        )
        if not anchor:
            continue
        title = strip_html(anchor.group(1))
        if not title:
            continue

        snippet = ""
        summary = _BAIDU_SUMMARY_RE.search(chunk)
        if summary:
            snippet = strip_html(summary.group(1))
        if not snippet:
            abstract = _BAIDU_ABSTRACT_RE.search(chunk)
            if abstract:
                snippet = strip_html(abstract.group(1))

        published = None
        prefix_time = _BAIDU_PREFIX_TIME_RE.search(chunk)
        if prefix_time:
            published = strip_html(prefix_time.group(1)) or None

        result = _make_result(
            title, normalise_url(target, BAIDU_BASE), snippet, published=published
        )
        if result:
            results.append(result)
        if len(results) >= count:
            break

    if not results:
        raise SearchError("百度未返回可解析结果（可能触发了安全验证或页面改版）")
    return results


# ---------------------------------------------------------------------------
# 360 Search (so.com)
# ---------------------------------------------------------------------------

_SO_ITEM_RE = re.compile(
    r'<li\b[^>]*class="[^"]*\bres-list\b[^"]*"[^>]*>', re.IGNORECASE
)
_SO_TITLE_RE = re.compile(
    r'<h3\b[^>]*class="[^"]*res-title[^"]*"[^>]*>(.*?)</h3>',
    re.IGNORECASE | re.DOTALL,
)
_SO_SUMMARY_RE = re.compile(
    r'class="[^"]*res-list-summary[^"]*"[^>]*>(.*?)</span>',
    re.IGNORECASE | re.DOTALL,
)
_SO_COMM_RE = re.compile(
    r'<div\b[^>]*class="[^"]*res-comm-con[^"]*"[^>]*>(.*?)</div>',
    re.IGNORECASE | re.DOTALL,
)
_SO_CITE_RE = re.compile(
    r'<cite[^>]*>(.*?)</cite>', re.IGNORECASE | re.DOTALL
)


def _search_so(
    http: HttpClient,
    query: str,
    count: int,
) -> List[Dict[str, Any]]:
    url = SO_BASE + "/s?" + urllib.parse.urlencode({"q": query})
    page = http.get(url, referer=SO_BASE + "/")
    if "请输入验证码" in page or "安全验证" in page:
        raise SearchError("360 搜索触发了安全验证，请稍后重试")

    positions = [match.start() for match in _SO_ITEM_RE.finditer(page)]
    results: List[Dict[str, Any]] = []
    for index, start in enumerate(positions):
        end = (
            positions[index + 1]
            if index + 1 < len(positions)
            else min(len(page), start + 20_000)
        )
        chunk = page[start:end]

        heading = _SO_TITLE_RE.search(chunk)
        if not heading:
            continue
        anchor_match = re.search(
            r"<a\b[^>]*>", heading.group(1), re.IGNORECASE
        )
        if not anchor_match:
            continue
        anchor_tag = anchor_match.group(0)
        target = _attr(anchor_tag, "data-mdurl") or _attr(anchor_tag, "href")
        if not target:
            continue
        target = normalise_url(target, SO_BASE)
        if not target.startswith(("http://", "https://")):
            continue

        title_match = re.search(
            r"<a\b[^>]*>(.*?)</a>", heading.group(1), re.DOTALL | re.IGNORECASE
        )
        if not title_match:
            continue
        title = strip_html(title_match.group(1))
        if not title:
            continue

        snippet = ""
        summary = _SO_SUMMARY_RE.search(chunk)
        if summary:
            snippet = strip_html(summary.group(1))
        if not snippet:
            comm = _SO_COMM_RE.search(chunk)
            if comm:
                snippet = strip_html(comm.group(1))

        cite = _SO_CITE_RE.search(chunk)
        display_url = strip_html(cite.group(1)) if cite else ""

        result = _make_result(title, target, snippet, display_url)
        if result:
            results.append(result)
        if len(results) >= count:
            break

    if not results:
        raise SearchError("360 搜索未返回可解析结果（可能页面改版）")
    return results


# ---------------------------------------------------------------------------
# Sogou (mobile endpoint)
# ---------------------------------------------------------------------------

_SOGOU_CARD_RE = re.compile(
    r'<div\b[^>]*class="[^"]*cardFrame[^"]*"[^>]*>', re.IGNORECASE
)
_SOGOU_TITLE_RE = re.compile(
    r"<h3\b[^>]*>(.*?)</h3>", re.IGNORECASE | re.DOTALL
)
_SOGOU_TEXT_RE = re.compile(
    r'<div\b[^>]*class="[^"]*text__saText[^"]*"[^>]*>(.*?)</div>',
    re.IGNORECASE | re.DOTALL,
)
_SOGOU_CONTENT_RE = re.compile(
    r'<div\b[^>]*class="[^"]*card_normal_result__content[^"]*"[^>]*>(.*?)</div>',
    re.IGNORECASE | re.DOTALL,
)


def _search_sogou(
    http: HttpClient,
    query: str,
    count: int,
) -> List[Dict[str, Any]]:
    url = SOGOU_BASE + "/web/searchList.jsp?" + urllib.parse.urlencode(
        {"keyword": query}
    )
    page = http.get(url, referer=SOGOU_BASE + "/")
    positions = [match.start() for match in _SOGOU_CARD_RE.finditer(page)]
    if not positions and ("tcaptcha" in page or "captcha" in page.lower()):
        raise SearchError("搜狗触发了验证码，请稍后重试或更换出口 IP")

    results: List[Dict[str, Any]] = []
    for index, start in enumerate(positions):
        end = (
            positions[index + 1]
            if index + 1 < len(positions)
            else min(len(page), start + 15_000)
        )
        chunk = page[start:end]

        heading = _SOGOU_TITLE_RE.search(chunk)
        if not heading:
            continue

        anchor = re.search(
            r'<a\b[^>]*href="([^"]+)"[^>]*>\s*<h3\b',
            chunk,
            re.IGNORECASE | re.DOTALL,
        )
        if not anchor:
            anchor = re.search(
                r'<a\b[^>]*href="([^"]+)"[^>]*>', chunk, re.IGNORECASE
            )
        if not anchor:
            continue

        href = html_lib.unescape(anchor.group(1))
        target = _query_param(href, ["url", "pcurl"])
        if not target:
            if href.startswith(("http://", "https://")):
                target = href
            else:
                continue

        title = strip_html(heading.group(1))
        if not title:
            continue

        snippet = ""
        text = _SOGOU_TEXT_RE.search(chunk)
        if text:
            snippet = strip_html(text.group(1))
        if not snippet:
            content = _SOGOU_CONTENT_RE.search(chunk)
            if content:
                snippet = strip_html(content.group(1))

        result = _make_result(title, normalise_url(target, SOGOU_BASE), snippet)
        if result:
            results.append(result)
        if len(results) >= count:
            break

    if not results:
        raise SearchError("搜狗未返回可解析结果（可能触发了验证码或页面改版）")
    return results


# ---------------------------------------------------------------------------
# Search orchestration
# ---------------------------------------------------------------------------


def _normalise_engine(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("engine 必须是字符串")
    key = value.strip().lower()
    key = ENGINE_ALIASES.get(key, key)
    if key not in ALL_ENGINES and key != "all":
        raise ValueError(
            "engine 必须是 bing、baidu、so、sogou 或 all"
        )
    return key


def _validate_query(query: Any) -> str:
    if not isinstance(query, str):
        raise ValueError("query 必须是字符串")
    query = query.strip()
    if not query:
        raise ValueError("query 不能为空")
    if len(query) > 500:
        raise ValueError("query 过长（最多 500 个字符）")
    return query


def _validate_count(count: Any) -> int:
    if count is None:
        count = 10
    try:
        count = int(count)
    except (TypeError, ValueError):
        raise ValueError("count 必须是 1-%d 的整数" % MAX_RESULTS)
    if not 1 <= count <= MAX_RESULTS:
        raise ValueError("count 必须在 1-%d 之间" % MAX_RESULTS)
    return count


def _validate_market(market: Any) -> str:
    if not isinstance(market, str) or not MARKET_RE.fullmatch(market):
        raise ValueError("market 格式应为 zh-CN、en-US 之类的地区代码")
    return market.strip()


def _validate_safe_search(safe_search: Any) -> str:
    if safe_search not in ("off", "moderate", "strict"):
        raise ValueError("safe_search 必须是 off、moderate 或 strict")
    return safe_search  # type: ignore[return-value]


def _run_engine(
    engine: str,
    query: str,
    count: int,
    market: str,
    safe_search: str,
) -> List[Dict[str, Any]]:
    if engine == "bing":
        http = HttpClient(user_agent=DESKTOP_UA)
        results = _search_bing(http, query, count, market, safe_search)
    elif engine == "baidu":
        http = HttpClient(user_agent=DESKTOP_UA)
        results = _search_baidu(http, query, count)
    elif engine == "so":
        http = HttpClient(user_agent=DESKTOP_UA)
        results = _search_so(http, query, count)
    elif engine == "sogou":
        http = HttpClient(user_agent=MOBILE_UA)
        results = _search_sogou(http, query, count)
    else:
        raise ValueError("未知引擎：%s" % (engine,))

    tagged: List[Dict[str, Any]] = []
    for rank, result in enumerate(results[:count], start=1):
        item = dict(result)
        item["engine"] = engine
        item["rank"] = rank
        item["engines"] = [engine]
        tagged.append(item)
    return tagged


def _fetched_at() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def search(
    query: str,
    engine: str = DEFAULT_ENGINE,
    count: int = 10,
    market: str = DEFAULT_MARKET,
    safe_search: str = "moderate",
) -> Dict[str, Any]:
    """Search one engine, or all engines when engine == 'all'.

    ``count`` is the maximum number of results *per engine*.
    """
    query = _validate_query(query)
    engine = _normalise_engine(engine)
    count = _validate_count(count)
    market = _validate_market(market)
    safe_search = _validate_safe_search(safe_search)

    if engine != "all":
        results = _run_engine(engine, query, count, market, safe_search)
        return {
            "query": query,
            "engine": engine,
            "engine_label": ENGINE_LABELS[engine],
            "count": len(results),
            "fetched_at": _fetched_at(),
            "results": results,
        }

    results_by_engine: Dict[str, List[Dict[str, Any]]] = {}
    errors: Dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=len(ALL_ENGINES)) as pool:
        futures = {
            pool.submit(_run_engine, name, query, count, market, safe_search): name
            for name in ALL_ENGINES
        }
        for future in as_completed(futures):
            name = futures[future]
            try:
                results_by_engine[name] = future.result()
            except Exception as exc:
                errors[name] = str(exc)

    merged: List[Dict[str, Any]] = []
    by_url: Dict[str, Dict[str, Any]] = {}
    longest = max((len(items) for items in results_by_engine.values()), default=0)
    for rank in range(longest):
        for name in ALL_ENGINES:
            items = results_by_engine.get(name, [])
            if rank >= len(items):
                continue
            item = dict(items[rank])
            key = _url_key(item["url"])
            existing = by_url.get(key)
            if existing is not None:
                if name not in existing["engines"]:
                    existing["engines"].append(name)
                continue
            item["engines"] = [name]
            item["global_rank"] = len(merged) + 1
            by_url[key] = item
            merged.append(item)

    if not merged:
        detail = "; ".join("%s: %s" % (name, errors.get(name, "无结果")) for name in ALL_ENGINES)
        raise SearchError("所有搜索引擎均未返回结果：%s" % detail)

    return {
        "query": query,
        "engine": "all",
        "engine_label": "All engines",
        "count": len(merged),
        "fetched_at": _fetched_at(),
        "by_engine": {
            name: len(results_by_engine.get(name, [])) for name in ALL_ENGINES
        },
        "errors": errors,
        "results": merged,
    }


# ---------------------------------------------------------------------------
# MCP protocol
# ---------------------------------------------------------------------------

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "web_search",
        "title": "Chinese Web Search (Bing / Baidu / 360 / Sogou)",
        "description": (
            "Search Chinese web search engines and return a JSON list of organic "
            "results. Engines: bing (cn.bing.com), baidu, so (360/so.com), sogou. "
            "Use engine='all' to query all four concurrently. No API key is "
            "required. Each engine returns at most 10 results."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": (
                        "Search keywords. Query syntax is passed to the selected "
                        "engine as-is."
                    ),
                    "minLength": 1,
                    "maxLength": 500,
                },
                "engine": {
                    "type": "string",
                    "description": (
                        "Search engine: bing, baidu, so (360), sogou, or all "
                        "(query all four). Defaults to bing."
                    ),
                    "enum": ["bing", "baidu", "so", "sogou", "all"],
                    "default": DEFAULT_ENGINE,
                },
                "count": {
                    "type": "integer",
                    "description": (
                        "Maximum results per engine (1-10, default 10). "
                        "For engine='all', each engine is queried with this limit."
                    ),
                    "minimum": 1,
                    "maximum": MAX_RESULTS,
                    "default": 10,
                },
                "market": {
                    "type": "string",
                    "description": (
                        "Bing market/region, e.g. zh-CN, en-US. Only used by "
                        "Bing; other engines ignore it."
                    ),
                    "default": DEFAULT_MARKET,
                    "pattern": "^[A-Za-z]{2}-[A-Za-z]{2}$",
                },
                "safe_search": {
                    "type": "string",
                    "description": (
                        "Bing SafeSearch level. Only used by Bing; other engines "
                        "ignore it."
                    ),
                    "enum": ["off", "moderate", "strict"],
                    "default": "moderate",
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        },
    }
]


def _json_rpc_result(request_id: Any, result: Any) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _json_rpc_error(
    request_id: Any, code: int, message: str, data: Any = None
) -> Dict[str, Any]:
    error: Dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def _tool_text(text: str, is_error: bool = False) -> Dict[str, Any]:
    return {
        "content": [{"type": "text", "text": text}],
        "isError": is_error,
    }


def _request_params(message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    params = message.get("params")
    if params is None:
        return {}
    if not isinstance(params, dict):
        return None
    return params


def handle_message(message: Any) -> Optional[Dict[str, Any]]:
    """Handle one JSON-RPC message. Returns None for notifications."""
    if not isinstance(message, dict):
        return _json_rpc_error(None, -32600, "Invalid Request")

    method = message.get("method")
    if message.get("jsonrpc") != "2.0" or not isinstance(method, str):
        return _json_rpc_error(message.get("id"), -32600, "Invalid Request")

    is_notification = "id" not in message
    request_id = message.get("id")

    if method == "initialize":
        params = _request_params(message)
        if params is None:
            return (
                None
                if is_notification
                else _json_rpc_error(request_id, -32602, "Invalid params")
            )
        requested = params.get("protocolVersion") or LATEST_PROTOCOL
        protocol = (
            requested if requested in SUPPORTED_PROTOCOLS else LATEST_PROTOCOL
        )
        result = {
            "protocolVersion": protocol,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            "instructions": (
                "Use web_search to search Bing China, Baidu, 360 (so.com), "
                "and Sogou. Set engine='all' to query every engine at once. "
                "Results are returned as JSON text."
            ),
        }
        return None if is_notification else _json_rpc_result(request_id, result)

    if method in ("notifications/initialized", "notifications/cancelled"):
        return None

    if method == "ping":
        return None if is_notification else _json_rpc_result(request_id, {})

    if method == "tools/list":
        return (
            None
            if is_notification
            else _json_rpc_result(request_id, {"tools": TOOLS})
        )

    if method == "tools/call":
        if is_notification:
            return None
        params = _request_params(message)
        if params is None:
            return _json_rpc_error(request_id, -32602, "Invalid params")
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return _json_rpc_result(
                request_id, _tool_text("arguments 必须是对象", is_error=True)
            )
        if name != "web_search":
            return _json_rpc_result(
                request_id, _tool_text("未知工具：%s" % (name,), is_error=True)
            )

        try:
            payload = search(
                query=arguments.get("query", ""),
                engine=arguments.get("engine", DEFAULT_ENGINE),
                count=arguments.get("count", 10),
                market=arguments.get("market", DEFAULT_MARKET),
                safe_search=arguments.get("safe_search", "moderate"),
            )
            return _json_rpc_result(
                request_id,
                _tool_text(json.dumps(payload, ensure_ascii=False, indent=2)),
            )
        except Exception as exc:
            return _json_rpc_result(
                request_id,
                _tool_text(
                    json.dumps(
                        {"error": str(exc), "query": arguments.get("query")},
                        ensure_ascii=False,
                    ),
                    is_error=True,
                ),
            )

    return (
        None
        if is_notification
        else _json_rpc_error(request_id, -32601, "Method not found: %s" % method)
    )


def _send(payload: Any) -> None:
    sys.stdout.write(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    )
    sys.stdout.flush()


def _safe_handle(message: Any) -> Optional[Dict[str, Any]]:
    """Never let a malformed request take down the stdio loop."""
    try:
        return handle_message(message)
    except Exception as exc:
        if isinstance(message, dict) and "id" not in message:
            return None
        request_id = message.get("id") if isinstance(message, dict) else None
        return _json_rpc_error(request_id, -32603, "Internal error", str(exc))


def run_stdio() -> int:
    """Run the MCP server over stdin/stdout until EOF."""
    try:
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:  # pragma: no cover - Python < 3.7
        pass

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            _send(_json_rpc_error(None, -32700, "Parse error"))
            continue

        if isinstance(message, list):
            if not message:
                _send(_json_rpc_error(None, -32600, "Invalid Request"))
                continue
            responses = [
                response
                for response in (_safe_handle(item) for item in message)
                if response is not None
            ]
            if responses:
                _send(responses)
        else:
            response = _safe_handle(message)
            if response is not None:
                _send(response)
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

USAGE = """\
MCP server for Chinese web search engines.

MCP stdio mode (default):
    python server.py

Manual search:
    python server.py --search "python mcp" [--engine bing|baidu|so|sogou|all]
                     [--count 5] [--market zh-CN] [--safe-search moderate]

Engines:
    bing   - cn.bing.com
    baidu  - www.baidu.com
    so     - www.so.com (360 Search)
    sogou  - m.sogou.com
    all    - query all four concurrently
"""


def _run_cli(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="server.py",
        description="Search Chinese web engines and print JSON results.",
    )
    parser.add_argument("--search", "-s", metavar="QUERY", required=True)
    parser.add_argument("--engine", "-e", default=DEFAULT_ENGINE)
    parser.add_argument("--count", "-n", type=int, default=10)
    parser.add_argument("--market", default=DEFAULT_MARKET)
    parser.add_argument(
        "--safe-search",
        dest="safe_search",
        default="moderate",
        choices=["off", "moderate", "strict"],
    )
    args = parser.parse_args(argv)

    try:
        payload = search(
            query=args.search,
            engine=args.engine,
            count=args.count,
            market=args.market,
            safe_search=args.safe_search,
        )
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        return 1

    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("-h", "--help"):
        print(USAGE)
        return 0
    if argv and argv[0] == "--version":
        print("%s %s" % (SERVER_NAME, SERVER_VERSION))
        return 0
    if "-s" in argv or "--search" in argv:
        return _run_cli(argv)
    return run_stdio()


if __name__ == "__main__":
    sys.exit(main())

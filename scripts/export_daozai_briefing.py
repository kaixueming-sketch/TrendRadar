#!/usr/bin/env python3
"""Export TrendRadar's AI briefing into:
1. briefing.json (for 岛仔 Daozai plugin)
2. A clean, scannable dual-pane HTML page:
   - Left: vertical bullet list with short titles
   - Right: structured Fact/Original + Plain-Language Interpretation + Related Original Source Links
"""

from __future__ import annotations

import html
import json
import re
import sqlite3
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path


BLOCK_RE = re.compile(
    r'<div\s+class="ai-block"\s+data-ai-accent="([^"]+)"[^>]*>(.*?)<div\s+class="ai-block-content"[^>]*>(.*?)</div>\s*</div>',
    re.S,
)
TITLE_SPAN_RE = re.compile(r'<span>([^<]+)</span>', re.S)


def clean_html_text(fragment: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", fragment, flags=re.I)
    text = re.sub(r"</p\s*>", "\n", text, flags=re.I)
    text = re.sub(r"</div\s*>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    return "\n".join(lines)


def split_fact_and_analysis(detail: str) -> tuple[str, str]:
    """Extract (fact, analysis) from multi-line or single-line '【事实】...【解读】...' text."""
    text = detail.strip()
    m = re.search(
        r"【事实[^】]*】\s*[:：]?\s*(.+?)\s*[｜|]?\s*【解读[^】]*】\s*[:：]?\s*(.+)$",
        text,
        re.S,
    )
    if m:
        fact = re.sub(r"\s*[｜|]\s*$", "", m.group(1)).strip()
        analysis = m.group(2).strip()
        return fact, analysis

    parts = re.split(r"(?<=[。！？；;])\s*", text, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        return parts[0].strip(), parts[1].strip()
    return text, ""


def split_into_items(content: str, fallback_title: str) -> list[dict]:
    """Split a section's text into structured {title, fact, analysis, detail, sources} bullet items."""
    raw = content.strip()
    if not raw or raw in {"暂无RSS数据", "暂无数据"}:
        return []

    # Group lines into logical items: start a new item on numbered lines ("1. ") or "[Source]:" lines
    chunks: list[str] = []
    for line in raw.splitlines():
        s = line.strip()
        if not s:
            continue
        if re.match(r"^(?:\d+\.\s+|\[[^\]]{1,24}\][:：])", s):
            chunks.append(s)
        elif chunks:
            chunks[-1] = chunks[-1] + "\n" + s
        else:
            chunks.append(s)

    items: list[dict] = []
    for ch in chunks:
        cleaned = re.sub(r"^\d+\.\s*", "", ch).strip()
        if not cleaned:
            continue

        title = ""
        detail = cleaned

        m = re.match(r"^[「\[【]([^」\]】]{2,40})[」\]】]\s*[:：]?\s*\n?(.+)$", cleaned, re.S)
        if m:
            title = m.group(1).strip()
            detail = m.group(2).strip()
        else:
            m2 = re.match(r"^([^：:，。；\n]{2,24})\s*[:：]\s*\n?(.+)$", cleaned, re.S)
            if m2:
                title = m2.group(1).strip()
                detail = m2.group(2).strip()
            else:
                first_line = cleaned.splitlines()[0].strip()
                parts = re.split(r"[。；;]", first_line, maxsplit=1)
                first = parts[0].strip()
                title = first if len(first) <= 34 else first[:30] + "…"
                detail = cleaned

        fact, analysis = split_fact_and_analysis(detail)
        items.append(
            {
                "title": title or fallback_title,
                "fact": fact,
                "analysis": analysis,
                "detail": detail,
                "sources": [],
            }
        )

    return items


def load_source_articles(output_dir: Path) -> list[dict[str, str]]:
    """Load latest original headlines + URLs from output/{news,rss,search}/*.db if present."""
    articles: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    def latest_db(subdir: str) -> Path | None:
        d = output_dir / subdir
        if not d.is_dir():
            return None
        dbs = sorted(d.glob("*.db"))
        return dbs[-1] if dbs else None

    queries = [
        (
            "news",
            "SELECT n.title, COALESCE(NULLIF(n.url, ''), n.mobile_url), COALESCE(p.name, n.platform_id) "
            "FROM news_items n LEFT JOIN platforms p ON n.platform_id = p.id ORDER BY n.rank ASC LIMIT 300",
        ),
        (
            "rss",
            "SELECT r.title, r.url, COALESCE(f.name, r.feed_id) "
            "FROM rss_items r LEFT JOIN rss_feeds f ON r.feed_id = f.id ORDER BY r.id DESC LIMIT 200",
        ),
        (
            "search",
            "SELECT s.title, s.url, COALESCE(t.name, s.topic_id) "
            "FROM search_items s LEFT JOIN search_topics t ON s.topic_id = t.id ORDER BY s.id DESC LIMIT 200",
        ),
    ]

    for subdir, sql in queries:
        db_path = latest_db(subdir)
        if not db_path:
            continue
        try:
            conn = sqlite3.connect(str(db_path))
            for title, url, src in conn.execute(sql):
                t = (title or "").strip()
                u = (url or "").strip()
                s = (src or subdir).strip()
                if not t or not u or not u.startswith(("http://", "https://")) or u in seen_urls:
                    continue
                seen_urls.add(u)
                articles.append({"title": t, "url": u, "source": s})
            conn.close()
        except Exception:
            continue

    return articles


def tokenize(text: str) -> set[str]:
    """Extract informative Chinese bigrams and English/number tokens for lightweight matching."""
    tokens: set[str] = set()
    for word in re.findall(r"[A-Za-z0-9]{2,}", text.lower()):
        tokens.add(word)
    for zh_run in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        for i in range(len(zh_run) - 1):
            tokens.add(zh_run[i : i + 2])
    return tokens


def attach_related_sources(sections: list[dict], articles: list[dict[str, str]]) -> None:
    if not articles:
        return
    indexed = [(art, tokenize(art["title"])) for art in articles]
    for sec in sections:
        for item in sec.get("items", []):
            q_tokens = tokenize(item["title"] + " " + item["fact"])
            if not q_tokens:
                continue
            scored = []
            for art, a_tokens in indexed:
                overlap = len(q_tokens & a_tokens)
                if overlap >= 2:
                    scored.append((overlap, art))
            scored.sort(key=lambda x: x[0], reverse=True)
            item["sources"] = [art for _, art in scored[:3]]


def deduplicate_sections(sections: list[dict]) -> list[dict]:
    """Filter out redundant standalone summaries and cross-section duplicate items."""
    kept_token_sets: list[set[str]] = []
    cleaned_sections: list[dict] = []

    for sec in sections:
        # 独立源点速览通常复述热榜/RSS 且无独立解读，跳过以保持左侧清爽无重复
        if sec.get("key") == "standalone":
            continue

        unique_items: list[dict] = []
        for item in sec.get("items", []):
            sig_tokens = tokenize(item.get("title", "") + " " + item.get("fact", "")[:60])
            is_dup = False
            if sig_tokens:
                for prev in kept_token_sets:
                    inter = len(sig_tokens & prev)
                    min_len = min(len(sig_tokens), len(prev))
                    if min_len > 0 and (inter / min_len) >= 0.42:
                        is_dup = True
                        break
            if is_dup:
                continue
            if sig_tokens:
                kept_token_sets.append(sig_tokens)
            unique_items.append(item)

        if unique_items:
            sec = dict(sec)
            sec["items"] = unique_items
            cleaned_sections.append(sec)

    return cleaned_sections


def extract_briefing(html_text: str, page_url: str, output_dir: Path | None = None) -> dict:
    sections = []
    for match in BLOCK_RE.finditer(html_text):
        key = match.group(1).strip()
        head_html = match.group(2)
        content_html = match.group(3)

        title_matches = TITLE_SPAN_RE.findall(head_html)
        title = html.unescape(title_matches[-1]).strip() if title_matches else key
        content = clean_html_text(content_html)
        if not content:
            continue
        items = split_into_items(content, title)
        sections.append(
            {
                "key": key,
                "title": title,
                "content": content[:1200],
                "items": items,
            }
        )

    sections = deduplicate_sections(sections)

    if output_dir is not None:
        articles = load_source_articles(output_dir)
        attach_related_sources(sections, articles)

    tz_bj = timezone(timedelta(hours=8))
    updated_at = datetime.now(tz_bj).strftime("%Y-%m-%d %H:%M")

    headline = "AI & 财经简报已更新"
    if sections and sections[0]["items"]:
        headline = sections[0]["items"][0]["title"][:60]
    elif sections:
        headline = sections[0]["content"].splitlines()[0][:60]

    return {
        "version": 1,
        "updated_at": updated_at,
        "url": page_url,
        "headline": headline,
        "sections": sections,
    }


HTML_TEMPLATE = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>AI & 财经每日简报 · TrendRadar</title>
  <style>
    :root {
      --bg: #0b0f17;
      --surface: #121826;
      --surface-hover: #182134;
      --surface-active: #1b2842;
      --card-inner: rgba(255, 255, 255, 0.03);
      --border: rgba(255, 255, 255, 0.08);
      --border-active: rgba(96, 165, 250, 0.55);
      --text: #eef2ff;
      --muted: #94a3b8;
      --accent: #60a5fa;
      --accent-soft: rgba(96, 165, 250, 0.14);
      --green: #34d399;
      --green-soft: rgba(52, 211, 153, 0.12);
      --radius: 12px;
    }
    html.light {
      --bg: #f8fafc;
      --surface: #ffffff;
      --surface-hover: #f1f5f9;
      --surface-active: #eff6ff;
      --card-inner: #f8fafc;
      --border: rgba(15, 23, 42, 0.09);
      --border-active: rgba(37, 99, 235, 0.45);
      --text: #0f172a;
      --muted: #64748b;
      --accent: #2563eb;
      --accent-soft: rgba(37, 99, 235, 0.1);
      --green: #059669;
      --green-soft: rgba(5, 150, 105, 0.1);
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.65;
    }
    .wrap {
      max-width: 1140px;
      margin: 0 auto;
      padding: 20px 18px 40px;
    }
    header {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding-bottom: 16px;
      border-bottom: 1px solid var(--border);
      margin-bottom: 16px;
    }
    .brand { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
    .brand h1 { margin: 0; font-size: 20px; font-weight: 700; letter-spacing: -0.01em; }
    .meta { font-size: 12px; color: var(--muted); }
    .tools { display: flex; gap: 8px; flex-wrap: wrap; }
    .btn {
      appearance: none;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      font-size: 12px;
      padding: 6px 11px;
      border-radius: 8px;
      cursor: pointer;
      text-decoration: none;
      transition: background 0.15s, border-color 0.15s;
    }
    .btn:hover { background: var(--surface-hover); border-color: var(--border-active); }
    .tabs {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      margin-bottom: 16px;
    }
    .tab {
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--muted);
      font-size: 13px;
      padding: 6px 13px;
      border-radius: 999px;
      cursor: pointer;
      transition: all 0.15s;
    }
    .tab:hover { color: var(--text); border-color: var(--border-active); }
    .tab.active {
      background: var(--accent-soft);
      color: var(--accent);
      border-color: var(--border-active);
      font-weight: 600;
    }
    .layout {
      display: grid;
      grid-template-columns: minmax(0, 0.95fr) minmax(0, 1.05fr);
      gap: 18px;
      align-items: start;
    }
    .layout.collapsed { grid-template-columns: minmax(0, 1fr); }
    .layout.collapsed .detail-panel { display: none; }
    .list { display: flex; flex-direction: column; gap: 8px; }
    .item {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 12px 14px;
      cursor: pointer;
      transition: background 0.15s, border-color 0.15s;
    }
    .item:hover { background: var(--surface-hover); border-color: var(--border-active); }
    .item.active { background: var(--surface-active); border-color: var(--border-active); }
    .item-top {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      margin-bottom: 4px;
    }
    .badge {
      font-size: 11px;
      padding: 2px 8px;
      border-radius: 999px;
      background: var(--accent-soft);
      color: var(--accent);
      font-weight: 600;
    }
    .idx { font-size: 11px; color: var(--muted); font-variant-numeric: tabular-nums; }
    .item-title {
      font-size: 14.5px;
      font-weight: 600;
      color: var(--text);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }
    .arrow { color: var(--muted); font-size: 13px; flex-shrink: 0; }
    .inline-detail {
      display: none;
      margin-top: 10px;
      padding-top: 10px;
      border-top: 1px dashed var(--border);
      font-size: 13.5px;
    }
    .detail-panel {
      position: sticky;
      top: 18px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 18px 20px;
      min-height: 240px;
    }
    .detail-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      margin-bottom: 10px;
    }
    .detail-title {
      margin: 0 0 14px;
      font-size: 17px;
      line-height: 1.45;
      font-weight: 700;
    }
    .subcard {
      background: var(--card-inner);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 12px 14px;
      margin-bottom: 12px;
    }
    .subcard.analysis {
      border-color: rgba(52, 211, 153, 0.3);
      background: var(--green-soft);
    }
    .subcard-label {
      font-size: 12px;
      font-weight: 700;
      color: var(--accent);
      margin-bottom: 6px;
      letter-spacing: 0.02em;
    }
    .subcard.analysis .subcard-label { color: var(--green); }
    .subcard-body {
      font-size: 14px;
      color: var(--text);
      white-space: pre-wrap;
    }
    .sources-list {
      display: flex;
      flex-direction: column;
      gap: 6px;
      margin-top: 4px;
    }
    .source-link {
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 10px;
      padding: 7px 10px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      text-decoration: none;
      font-size: 13px;
      transition: border-color 0.15s, background 0.15s;
    }
    .source-link:hover { border-color: var(--border-active); background: var(--surface-hover); }
    .source-tag {
      font-size: 11px;
      color: var(--muted);
      flex-shrink: 0;
    }
    .detail-tip {
      margin-top: 12px;
      padding-top: 10px;
      border-top: 1px solid var(--border);
      font-size: 12px;
      color: var(--muted);
    }
    .empty {
      padding: 32px;
      text-align: center;
      color: var(--muted);
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
    }
    @media (max-width: 820px) {
      .layout { grid-template-columns: minmax(0, 1fr); }
      .detail-panel { display: none !important; }
      .item.active .inline-detail { display: block; }
    }
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div class="brand">
        <h1>AI & 财经简报</h1>
        <span class="meta" id="updated"></span>
      </div>
      <div class="tools">
        <button class="btn" id="toggleDrawer">收起右侧解析</button>
        <button class="btn" id="toggleTheme">切换主题</button>
        <a class="btn" href="./original.html">原版报告</a>
        <a class="btn" href="./daozai-plugin.zip">岛仔插件</a>
      </div>
    </header>

    <div class="tabs" id="tabs"></div>

    <div class="layout" id="layout">
      <div class="list" id="list"></div>
      <aside class="detail-panel" id="detailPanel">
        <div class="detail-head">
          <span class="badge" id="detailBadge">原文 + 解读</span>
          <span class="meta" id="detailIndex"></span>
        </div>
        <h2 class="detail-title" id="detailTitle">点击左侧任意一条查看原文与白话解读</h2>
        <div id="detailContent"></div>
        <div class="detail-tip">提示：支持键盘 ↑ / ↓ 快速切换条目</div>
      </aside>
    </div>
  </div>

  <script>
    const DATA = __BRIEFING_JSON__;
    const updatedEl = document.getElementById("updated");
    const tabsEl = document.getElementById("tabs");
    const listEl = document.getElementById("list");
    const layoutEl = document.getElementById("layout");
    const detailBadge = document.getElementById("detailBadge");
    const detailIndex = document.getElementById("detailIndex");
    const detailTitle = document.getElementById("detailTitle");
    const detailContent = document.getElementById("detailContent");
    const toggleDrawerBtn = document.getElementById("toggleDrawer");
    const toggleThemeBtn = document.getElementById("toggleTheme");

    updatedEl.textContent = "更新时间：" + (DATA.updated_at || "-") + " (UTC+8)";

    const allItems = [];
    (DATA.sections || []).forEach((sec) => {
      const items = Array.isArray(sec.items) && sec.items.length
        ? sec.items
        : [{ title: sec.title, fact: sec.content, analysis: "", detail: sec.content, sources: [] }];
      items.forEach((it) => {
        allItems.push({
          key: sec.key,
          section: sec.title,
          title: it.title,
          fact: it.fact || it.detail || "",
          analysis: it.analysis || "",
          sources: Array.isArray(it.sources) ? it.sources : []
        });
      });
    });

    let activeKey = "all";
    let selectedIdx = 0;
    let drawerOpen = true;

    function filteredItems() {
      return activeKey === "all" ? allItems : allItems.filter((x) => x.key === activeKey);
    }

    function buildDetailBlocks(cur) {
      const frag = document.createDocumentFragment();

      const factBox = document.createElement("div");
      factBox.className = "subcard";
      const fl = document.createElement("div");
      fl.className = "subcard-label";
      fl.textContent = "📌 原文事实";
      const fb = document.createElement("div");
      fb.className = "subcard-body";
      fb.textContent = cur.fact || "暂无原文事实";
      factBox.appendChild(fl);
      factBox.appendChild(fb);
      frag.appendChild(factBox);

      if (cur.analysis) {
        const anaBox = document.createElement("div");
        anaBox.className = "subcard analysis";
        const al = document.createElement("div");
        al.className = "subcard-label";
        al.textContent = "💡 白话解读";
        const ab = document.createElement("div");
        ab.className = "subcard-body";
        ab.textContent = cur.analysis;
        anaBox.appendChild(al);
        anaBox.appendChild(ab);
        frag.appendChild(anaBox);
      }

      if (cur.sources && cur.sources.length) {
        const srcBox = document.createElement("div");
        srcBox.className = "subcard";
        const sl = document.createElement("div");
        sl.className = "subcard-label";
        sl.textContent = "🔗 相关原文链接";
        const sList = document.createElement("div");
        sList.className = "sources-list";
        cur.sources.forEach((s) => {
          const a = document.createElement("a");
          a.className = "source-link";
          a.href = s.url;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
          const st = document.createElement("span");
          st.textContent = s.title;
          const sg = document.createElement("span");
          sg.className = "source-tag";
          sg.textContent = s.source + " ↗";
          a.appendChild(st);
          a.appendChild(sg);
          sList.appendChild(a);
        });
        srcBox.appendChild(sl);
        srcBox.appendChild(sList);
        frag.appendChild(srcBox);
      }

      return frag;
    }

    function renderTabs() {
      const defs = [{ key: "all", label: "全部 (" + allItems.length + ")" }];
      (DATA.sections || []).forEach((s) => {
        const cnt = allItems.filter((x) => x.key === s.key).length;
        if (cnt > 0) defs.push({ key: s.key, label: s.title + " (" + cnt + ")" });
      });
      tabsEl.innerHTML = "";
      defs.forEach((d) => {
        const b = document.createElement("button");
        b.className = "tab" + (activeKey === d.key ? " active" : "");
        b.textContent = d.label;
        b.onclick = () => {
          activeKey = d.key;
          selectedIdx = 0;
          renderTabs();
          renderList();
        };
        tabsEl.appendChild(b);
      });
    }

    function renderDetail(items) {
      const cur = items[selectedIdx];
      detailContent.innerHTML = "";
      if (!cur) {
        detailBadge.textContent = "暂无内容";
        detailIndex.textContent = "";
        detailTitle.textContent = "暂无可展示的简报条目";
        return;
      }
      detailBadge.textContent = cur.section;
      detailIndex.textContent = (selectedIdx + 1) + " / " + items.length;
      detailTitle.textContent = cur.title;
      detailContent.appendChild(buildDetailBlocks(cur));
    }

    function renderList() {
      const items = filteredItems();
      listEl.innerHTML = "";
      if (!items.length) {
        listEl.innerHTML = '<div class="empty">暂无内容，请在 GitHub Actions 运行一次抓取。</div>';
        renderDetail(items);
        return;
      }
      if (selectedIdx >= items.length) selectedIdx = 0;
      items.forEach((it, idx) => {
        const card = document.createElement("div");
        card.className = "item" + (idx === selectedIdx ? " active" : "");
        card.innerHTML = `
          <div class="item-top">
            <span class="badge"></span>
            <span class="idx">#${idx + 1}</span>
          </div>
          <div class="item-title">
            <span class="t"></span>
            <span class="arrow">›</span>
          </div>
          <div class="inline-detail"></div>
        `;
        card.querySelector(".badge").textContent = it.section;
        card.querySelector(".t").textContent = it.title;
        card.querySelector(".inline-detail").appendChild(buildDetailBlocks(it));
        card.onclick = (e) => {
          if (e.target.closest("a")) return;
          selectedIdx = idx;
          if (!drawerOpen) {
            drawerOpen = true;
            layoutEl.classList.remove("collapsed");
            toggleDrawerBtn.textContent = "收起右侧解析";
          }
          renderList();
        };
        listEl.appendChild(card);
      });
      renderDetail(items);
    }

    toggleDrawerBtn.onclick = () => {
      drawerOpen = !drawerOpen;
      layoutEl.classList.toggle("collapsed", !drawerOpen);
      toggleDrawerBtn.textContent = drawerOpen ? "收起右侧解析" : "展开右侧解析";
    };

    if (localStorage.getItem("tr_theme") === "light") document.documentElement.classList.add("light");
    toggleThemeBtn.onclick = () => {
      const isLight = document.documentElement.classList.toggle("light");
      localStorage.setItem("tr_theme", isLight ? "light" : "dark");
    };

    document.addEventListener("keydown", (e) => {
      const items = filteredItems();
      if (!items.length) return;
      if (e.key === "ArrowDown") {
        e.preventDefault();
        selectedIdx = (selectedIdx + 1) % items.length;
        renderList();
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        selectedIdx = (selectedIdx - 1 + items.length) % items.length;
        renderList();
      }
    });

    renderTabs();
    renderList();
  </script>
</body>
</html>
"""


def render_web_html(payload: dict) -> str:
    safe_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    return HTML_TEMPLATE.replace("__BRIEFING_JSON__", safe_json)


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: export_daozai_briefing.py <input_index.html> <output_briefing.json> [page_url] [output_web_html] [output_dir]", file=sys.stderr)
        return 1

    input_path = Path(sys.argv[1])
    output_path = Path(sys.argv[2])
    page_url = sys.argv[3] if len(sys.argv) > 3 else "https://kaishawn983.github.io/TrendRadar/"
    web_html_path = Path(sys.argv[4]) if len(sys.argv) > 4 else None
    output_dir = Path(sys.argv[5]) if len(sys.argv) > 5 else Path("output")

    html_text = input_path.read_text(encoding="utf-8")
    payload = extract_briefing(html_text, page_url, output_dir=output_dir)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Exported Daozai briefing JSON: {output_path} ({len(payload['sections'])} sections)")

    if web_html_path is not None:
        web_html_path.parent.mkdir(parents=True, exist_ok=True)
        web_html_path.write_text(render_web_html(payload), encoding="utf-8")
        print(f"Rendered dual-pane web briefing: {web_html_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

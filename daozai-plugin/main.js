// AI 财经简报 · 岛仔插件（api: 1 / runtime: js / owner: status）
// 从 GitHub Pages (kaishawn983.github.io/TrendRadar/briefing.json) 读取最新 DeepSeek 整合简报。
// 每次刷新从头执行，上次成功数据保存在 storage 作为断网缓存。

const W = 387;
const GUTTER = 12;
const ACCENT = "#3B82F6";
const PAGE_URL = "https://kaishawn983.github.io/TrendRadar/";
const SOURCE_HOST = "kaishawn983.github.io";

const TABS = [
  { id: "core", label: "核心态势", keys: ["core", "rss", "standalone"] },
  { id: "search", label: "X 与专题", keys: ["search", "rss", "core"] },
  { id: "strategy", label: "策略与信号", keys: ["strategy", "signals", "sentiment"] }
];

function oneLine(v) {
  return String(v === undefined || v === null ? "" : v)
    .replace(/[\x00-\x1f\x7f-\x9f]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function clip(v, n) {
  const chars = [...oneLine(v)];
  if (chars.length <= n) return chars.join("");
  return chars.slice(0, Math.max(1, n - 1)).join("") + "…";
}

function charWidth(ch) {
  const code = ch.charCodeAt(0);
  if (code <= 0x7f) return 0.56;
  return 1.0;
}

// 按近似中文字符宽度自动换行，确保在 387px 岛仔画布内整齐显示
function wrapLines(rawText, maxUnits, maxLines) {
  const paragraphs = String(rawText || "").split(/\n+/);
  const lines = [];
  for (let p = 0; p < paragraphs.length; p++) {
    const para = oneLine(paragraphs[p]);
    if (!para) continue;
    let cur = "";
    let units = 0;
    const chars = [...para];
    for (let i = 0; i < chars.length; i++) {
      const ch = chars[i];
      const w = charWidth(ch);
      if (units + w > maxUnits && cur.length > 0) {
        lines.push(cur);
        if (lines.length >= maxLines) {
          lines[maxLines - 1] = clip(lines[maxLines - 1], Math.floor(maxUnits));
          return lines;
        }
        cur = ch;
        units = w;
      } else {
        cur += ch;
        units += w;
      }
    }
    if (cur) {
      lines.push(cur);
      if (lines.length >= maxLines) return lines;
    }
  }
  return lines;
}

function textNode(value, x, y, size, opts) {
  return Object.assign({ text: String(value), at: [x, y], size: size }, opts || {});
}

function rectNode(x, y, w, h, r, fill, opts) {
  return Object.assign({ rect: [x, y, w, h], r: r, fill: fill }, opts || {});
}

function lineNode(x1, y1, x2, y2, width, color) {
  return { line: [x1, y1, x2, y2], width: width, stroke: color, fill: color };
}

function readBriefing(src) {
  if (!src || typeof src !== "object") return { data: null, error: "unconfigured" };
  if (src.status === "unconfigured") return { data: null, error: "unconfigured" };
  const body = typeof src.text === "string" ? src.text : "";
  if (src.status === "ready" && body.trim()) {
    try {
      const parsed = JSON.parse(body);
      if (parsed && Array.isArray(parsed.sections)) {
        return { data: parsed, error: "" };
      }
      return { data: null, error: "简报格式异常" };
    } catch (e) {
      return { data: null, error: "简报 JSON 解析失败" };
    }
  }
  return { data: null, error: src.error ? oneLine(src.error) : "暂时无法拉取简报" };
}

function pickSection(sections, tabId) {
  const tab = TABS.find(function (t) { return t.id === tabId; }) || TABS[0];
  for (let i = 0; i < tab.keys.length; i++) {
    const k = tab.keys[i];
    for (let j = 0; j < sections.length; j++) {
      if (sections[j] && sections[j].key === k && oneLine(sections[j].content)) {
        return sections[j];
      }
    }
  }
  return sections[0] || null;
}

function buildCanvas(state) {
  const nodes = [];
  const innerW = W - GUTTER * 2;

  // 顶部 3 个板块切换标签（严格使用岛仔官方令牌：$track / $card / $text / $muted / 数值字重）
  const tabGap = 6;
  const tabW = Math.floor((innerW - tabGap * (TABS.length - 1)) / TABS.length);
  const tabY = 6;
  const tabH = 22;
  for (let i = 0; i < TABS.length; i++) {
    const t = TABS[i];
    const x = GUTTER + i * (tabW + tabGap);
    const active = state.tab === t.id;
    nodes.push(rectNode(
      x, tabY, tabW, tabH, 6,
      active ? ACCENT : "$track",
      {
        hover: { fill: active ? ACCENT : "$card" },
        hit: { action: "tab-" + t.id }
      }
    ));
    nodes.push(textNode(
      t.label,
      x + Math.floor(tabW / 2),
      tabY + 15,
      11,
      {
        fill: active ? "#FFFFFF" : "$muted",
        align: "center",
        weight: active ? 700 : 500
      }
    ));
  }

  nodes.push(lineNode(GUTTER, 34, W - GUTTER, 34, 1, "$track"));

  const bodyTop = 42;
  let cursorY = bodyTop;

  if (!state.data || !state.data.sections || !state.data.sections.length) {
    const msg = state.error === "unconfigured"
      ? "请先在「设置 → 插件 → 已安装 → 授权数据源」中授权 " + SOURCE_HOST
      : (state.error || "暂无简报数据，请先在 GitHub Actions 运行一次抓取");
    const errLines = wrapLines(msg, 27, 4);
    for (let i = 0; i < errLines.length; i++) {
      nodes.push(textNode(errLines[i], GUTTER, cursorY + 16 + i * 20, 12, { fill: "$muted", max_width: innerW }));
    }
    cursorY = bodyTop + 100;
  } else {
    const sec = pickSection(state.data.sections, state.tab);
    const title = sec ? oneLine(sec.title) : "AI 整合简报";
    const content = sec ? sec.content : "";

    nodes.push(textNode(clip(title, 26), GUTTER, cursorY + 14, 12, { fill: ACCENT, weight: 700, max_width: innerW }));
    cursorY += 24;

    const lines = wrapLines(content, 29, 11);
    const lineH = 19;
    for (let i = 0; i < lines.length; i++) {
      nodes.push(textNode(lines[i], GUTTER, cursorY + 14 + i * lineH, 11, { fill: "$text", max_width: innerW }));
    }
    cursorY += Math.max(4, lines.length) * lineH + 10;
  }

  // 底部分割线 + 更新时间 + 一键打开完整网页按钮
  const footY = Math.min(314, Math.max(150, cursorY));
  nodes.push(lineNode(GUTTER, footY, W - GUTTER, footY, 1, "$track"));

  const updatedText = state.data && state.data.updated_at
    ? (state.stale ? "缓存 · " : "更新 · ") + oneLine(state.data.updated_at)
    : "TrendRadar · DeepSeek";
  nodes.push(textNode(clip(updatedText, 24), GUTTER, footY + 21, 10, {
    fill: state.stale ? "#E8A15C" : "$muted",
    max_width: 220
  }));

  const btnW = 92;
  const btnH = 22;
  const btnX = W - GUTTER - btnW;
  const btnY = footY + 7;
  const targetUrl = (state.data && typeof state.data.url === "string" && state.data.url.indexOf("https://" + SOURCE_HOST) === 0)
    ? state.data.url
    : PAGE_URL;

  nodes.push(rectNode(btnX, btnY, btnW, btnH, 6, ACCENT, {
    hover: { opacity: 0.9 },
    hit: { open: targetUrl }
  }));
  nodes.push(textNode("打开完整网页", btnX + Math.floor(btnW / 2), btnY + 15, 10, {
    fill: "#FFFFFF",
    align: "center",
    weight: 600
  }));

  return { height: footY + 34, nodes: nodes };
}

function refresh(input) {
  const settings = input.settings || {};
  const sources = input.sources || {};
  const storage = input.storage || {};
  const actionId = input.action && input.action.id ? String(input.action.id) : "";

  const defaultTab = (settings.default_tab === "search" || settings.default_tab === "strategy")
    ? settings.default_tab
    : "core";
  let tab = defaultTab;
  if (storage.tabSetting === defaultTab && (storage.tab === "core" || storage.tab === "search" || storage.tab === "strategy")) {
    tab = storage.tab;
  }
  if (actionId === "tab-core") tab = "core";
  if (actionId === "tab-search") tab = "search";
  if (actionId === "tab-strategy") tab = "strategy";

  const res = readBriefing(sources.briefing);
  let data = res.data;
  let error = res.error;
  let stale = false;

  if (!data && storage.cache && error !== "unconfigured") {
    data = storage.cache;
    stale = true;
  }

  let stateName = "succeeded";
  if (!data) {
    stateName = error === "unconfigured" ? "idle" : "offline";
  }

  const headline = data && data.headline ? oneLine(data.headline) : (error === "unconfigured" ? "待授权数据源" : "暂无简报");
  const showPin = String(settings.pin_headline === undefined ? "true" : settings.pin_headline) !== "false";

  return {
    status: {
      state: stateName,
      label: "AI 财经简报",
      summary: clip(headline, 60),
      note: error === "unconfigured"
        ? "请在「设置 → 插件 → 已安装 → 授权数据源」授权 " + SOURCE_HOST
        : (stale ? "拉取失败，当前展示上次缓存" : undefined)
    },
    canvas: buildCanvas({
      tab: tab,
      data: data,
      error: error,
      stale: stale
    }),
    pinned: showPin && data ? { text: "AI简报", value: clip(headline, 18) } : null,
    storage: {
      v: 1,
      tab: tab,
      tabSetting: defaultTab,
      cache: data || storage.cache || null
    }
  };
}

function action(input) {
  return refresh(input);
}

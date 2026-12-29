#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
完整解析並結構化匯出「漲婷寶寶每日研究室」全站內容、外部連結與內嵌資料/腳本邏輯。
僅使用 Python 3 標準函式庫，同時讀取：
  - raw_source.html
  - rendered_dom.html
  - site_assets/*.js（前端資料檔與互動腳本）
並輸出 full_archive.json。
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

BASE_URL = "https://zhangting-cyber-research.hopefulcycle17.chatgpt.site/"
ROOT = Path(__file__).resolve().parent
RAW_PATH = ROOT / "raw_source.html"
RENDERED_PATH = ROOT / "rendered_dom.html"
ASSETS_DIR = ROOT / "site_assets"
OUTPUT_PATH = ROOT / "full_archive.json"

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
    # SVG self-contained leaf elements often written without closing tags or empty
    "path", "circle", "rect", "polygon", "polyline", "line", "ellipse", "stop", "use",
}


class Node:
    __slots__ = ("tag", "attrs", "children", "parent", "text")

    def __init__(self, tag: str, attrs: Optional[Dict[str, str]] = None, text: str = ""):
        self.tag = tag
        self.attrs = attrs or {}
        self.children: List["Node"] = []
        self.parent: Optional["Node"] = None
        self.text = text

    def attr(self, name: str, default: str = "") -> str:
        return self.attrs.get(name, default)

    def classes(self) -> List[str]:
        c = self.attrs.get("class", "").strip()
        return c.split() if c else []

    def has_class(self, cls: str) -> bool:
        return cls in self.classes()

    def iter_nodes(self):
        yield self
        for ch in self.children:
            yield from ch.iter_nodes()

    def find_by_id(self, target_id: str) -> Optional["Node"]:
        for n in self.iter_nodes():
            if n.tag != "#text" and n.attrs.get("id") == target_id:
                return n
        return None

    def find_all(self, tag: Optional[str] = None, cls: Optional[str] = None) -> List["Node"]:
        res: List[Node] = []
        for n in self.iter_nodes():
            if n.tag == "#text":
                continue
            if tag and n.tag != tag:
                continue
            if cls and not n.has_class(cls):
                continue
            res.append(n)
        return res

    def find_first(self, tag: Optional[str] = None, cls: Optional[str] = None) -> Optional["Node"]:
        for n in self.iter_nodes():
            if n.tag == "#text":
                continue
            if tag and n.tag != tag:
                continue
            if cls and not n.has_class(cls):
                continue
            return n
        return None

    def get_text(self, sep: str = " ", exclude_tags: Tuple[str, ...] = ("script", "style", "svg")) -> str:
        parts: List[str] = []

        def walk(node: Node):
            if node.tag == "#text":
                t = re.sub(r"\s+", " ", node.text).strip()
                if t:
                    parts.append(t)
                return
            if node.tag in exclude_tags:
                return
            for ch in node.children:
                walk(ch)

        walk(self)
        text = sep.join(parts)
        text = re.sub(r"\s+", " ", text).strip()
        return text

    def get_lines(self, exclude_tags: Tuple[str, ...] = ("script", "style", "svg")) -> List[str]:
        block_tags = {
            "h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "article", "section",
            "div", "summary", "figcaption", "dt", "dd", "tr", "button",
        }
        lines: List[str] = []
        buf: List[str] = []

        def flush():
            if buf:
                s = re.sub(r"\s+", " ", " ".join(buf)).strip()
                if s:
                    lines.append(s)
                buf.clear()

        def walk(node: Node):
            if node.tag == "#text":
                t = re.sub(r"\s+", " ", node.text).strip()
                if t:
                    buf.append(t)
                return
            if node.tag in exclude_tags:
                return
            is_block = node.tag in block_tags
            if is_block:
                flush()
            for ch in node.children:
                walk(ch)
            if is_block:
                flush()

        walk(self)
        flush()
        return lines


class DOMBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#document")
        self.stack: List[Node] = [self.root]
        self._in_raw_tag: Optional[str] = None

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]):
        tag_l = tag.lower()
        attr_dict = {k.lower(): ("" if v is None else v) for k, v in attrs}
        node = Node(tag_l, attr_dict)
        parent = self.stack[-1]
        node.parent = parent
        parent.children.append(node)
        if tag_l not in VOID_TAGS:
            self.stack.append(node)
            if tag_l in ("script", "style"):
                self._in_raw_tag = tag_l

    def handle_startendtag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]):
        tag_l = tag.lower()
        attr_dict = {k.lower(): ("" if v is None else v) for k, v in attrs}
        node = Node(tag_l, attr_dict)
        parent = self.stack[-1]
        node.parent = parent
        parent.children.append(node)

    def handle_endtag(self, tag: str):
        tag_l = tag.lower()
        if tag_l in VOID_TAGS:
            return
        if self._in_raw_tag == tag_l:
            self._in_raw_tag = None
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag_l:
                del self.stack[i:]
                break

    def handle_data(self, data: str):
        if not data:
            return
        parent = self.stack[-1]
        node = Node("#text", text=data)
        node.parent = parent
        parent.children.append(node)


def parse_html(html_text: str) -> Node:
    parser = DOMBuilder()
    parser.feed(html_text)
    parser.close()
    return parser.root


def extract_domain(url: str) -> str:
    try:
        parsed = urlparse(url)
        return parsed.netloc.lower() or ""
    except Exception:
        return ""


def is_external_url(href: str) -> bool:
    return bool(href) and (href.startswith("http://") or href.startswith("https://"))


def load_lab1210() -> Dict[str, Any]:
    js_path = ASSETS_DIR / "market1224.js"
    txt = js_path.read_text(encoding="utf-8")
    m = re.match(r"^\s*window\.lab1210\s*=\s*", txt)
    if not m:
        raise ValueError("Cannot locate window.lab1210 assignment in market1224.js")
    payload = txt[m.end():].strip()
    if payload.endswith(";"):
        payload = payload[:-1]
    return json.loads(payload)


def compute_institutional_rankings(stocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Replicate daily1224.js update() across all 4 investor types x 2 periods."""
    list_types = [
        ("total", "三大法人"),
        ("foreign", "外資"),
        ("trust", "投信"),
        ("dealer", "自營商"),
    ]
    periods = [
        ("Lots", "12/23 單日"),
        ("Five", "近五日（12/17–12/23）"),
    ]
    result: Dict[str, Any] = {}
    for prefix, who_label in list_types:
        result[who_label] = {}
        for suffix, period_label in periods:
            key = prefix + suffix
            valid = [s for s in stocks if isinstance(s.get(key), (int, float))]
            valid.sort(key=lambda s: (-s[key], s["code"]))
            buys = [s for s in valid if s[key] > 0]
            sells = list(reversed([s for s in valid if s[key] < 0]))
            flat = len(valid) - len(buys) - len(sells)
            buy_pct = round(100.0 * len(buys) / len(valid), 1) if valid else 0.0
            buy_but_down = sum(1 for s in buys if isinstance(s.get("changePct"), (int, float)) and s["changePct"] < 0)
            result[who_label][period_label] = {
                "sample_count": len(valid),
                "buy_count": len(buys),
                "sell_count": len(sells),
                "flat_count": flat,
                "buy_ratio_pct": buy_pct,
                "buy_but_closed_down_count": buy_but_down,
                "top5_net_buy": [
                    {"rank": i + 1, "code": s["code"], "name": s["name"], "lots": s[key], "changePct": s.get("changePct")}
                    for i, s in enumerate(buys[:5])
                ],
                "top5_net_sell": [
                    {"rank": i + 1, "code": s["code"], "name": s["name"], "lots": s[key], "changePct": s.get("changePct")}
                    for i, s in enumerate(sells[:5])
                ],
            }
    return result


def compute_us_rankings(groups: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Replicate selector1224.js renderRank() for both regular close and after-hours."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for mode, field in [("regular_close_1223", "quotes"), ("after_hours_1224", "afterQuotes")]:
        rows = []
        for g in groups:
            qs = g.get(field) or []
            if g.get("benchmark"):
                qs = [q for q in qs if q[0] == g["benchmark"]]
            if not qs:
                continue
            pct = sum(q[1] for q in qs) / len(qs)
            total = 1 if g.get("benchmark") else len(g.get("tickers") or [])
            rows.append({
                "id": g["id"],
                "name": g["name"],
                "avg_pct": round(pct, 4),
                "quoted_count": len(qs),
                "tracked_count": total,
                "benchmark": g.get("benchmark"),
                "quotes": qs,
            })
        rows.sort(key=lambda r: -r["avg_pct"])
        for idx, r in enumerate(rows, 1):
            r["rank"] = idx
        out[mode] = rows
    return out


def compute_taiex_thresholds(vals: List[float]) -> Dict[str, Any]:
    """Verify exact integer-cent arithmetic from daily1224.js refreshLine()."""
    def eval_close(v: int) -> Dict[str, Any]:
        avgs = {}
        for n in (5, 10, 20):
            tail_sum = sum(round(x * 100) for x in vals[-(n - 1):])
            avgs[f"ma{n}"] = round((tail_sum + v * 100) / (n * 100), 4)
        mx = max(avgs.values())
        return {"close": v, **avgs, "gap_to_all_three": round(v - mx, 4), "above_all_three": v > mx}

    thresholds = {}
    for n in (5, 10, 20):
        # Strictly above MA_n: v > (tail_sum_cents + v*100) / (n*100) => v*(n-1)*100 > tail_sum_cents
        tail_sum_cents = sum(round(x * 100) for x in vals[-(n - 1):])
        # Exact minimal integer v where v * (n - 1) * 100 > tail_sum_cents
        v_min = tail_sum_cents // ((n - 1) * 100) + 1
        thresholds[f"ma{n}_min_close"] = v_min
    thresholds["all_three_min_close"] = max(thresholds.values())
    return {
        "taiex_20d_closes": vals,
        "dropped_for_next_ma20": vals[0],
        "dropped_for_next_ma10": vals[-10],
        "dropped_for_next_ma5": vals[-5],
        "verified_thresholds": thresholds,
        "preset_evaluations": {str(p): eval_close(p) for p in (37271, 37664, 38000, 38475, 38978)},
    }


def extract_links_from_node(node: Node) -> List[Dict[str, str]]:
    links = []
    for a in node.find_all("a"):
        href = a.attr("href").strip()
        if not href:
            continue
        links.append({
            "label": a.get_text(),
            "href": href,
            "is_external": is_external_url(href),
            "domain": extract_domain(href) if is_external_url(href) else "",
        })
    return links


def extract_catboxes(node: Node) -> List[Dict[str, str]]:
    boxes = []
    for box in node.find_all("div", cls="catbox"):
        sp = box.find_first("span")
        st = box.find_first("strong")
        sm = box.find_first("small")
        cls = [c for c in box.classes() if c != "catbox"]
        boxes.append({
            "label": sp.get_text() if sp else "",
            "value": st.get_text() if st else "",
            "detail": sm.get_text() if sm else "",
            "direction": cls[0] if cls else "neutral",
        })
    return boxes


def extract_articles(node: Node, cls: Optional[str] = None) -> List[Dict[str, Any]]:
    items = []
    for art in node.find_all("article", cls=cls):
        h = art.find_first("h3") or art.find_first("h4")
        cap = art.find_first("div", cls="storycap")
        stamp = art.find_first("b", cls="stamp")
        ps = [p.get_text() for p in art.find_all("p")]
        items.append({
            "id": art.attr("id") or None,
            "data_set": art.attr("data-set") or None,
            "data_sector": art.attr("data-sector") or None,
            "caption": cap.get_text() if cap else "",
            "stamp": stamp.get_text() if stamp else "",
            "title": h.get_text() if h else "",
            "paragraphs": ps,
            "verbatim_text": art.get_text(),
            "links": extract_links_from_node(art),
        })
    return items


def extract_section_structured(sec_id: str, r_node: Optional[Node], lab: Dict[str, Any]) -> Dict[str, Any]:
    """Build rich structured content tailored to each of the 23 TOC modules."""
    if sec_id == "world" and r_node:
        return {
            "indices": extract_catboxes(r_node),
            "extra_oil_and_vix": extract_articles(r_node, cls="story"),
        }
    if sec_id == "market" and r_node:
        chart = r_node.find_first("figure", cls="chartpanel")
        scen = r_node.find_first("div", cls="scenario")
        return {
            "market_cards": extract_catboxes(r_node),
            "chart_caption": chart.find_first("figcaption").get_text() if chart and chart.find_first("figcaption") else "",
            "chart_ma_text": chart.find_first("div", cls="ma").get_text() if chart and chart.find_first("div", cls="ma") else "",
            "chart_axis": chart.find_first("div", cls="axis").get_text() if chart and chart.find_first("div", cls="axis") else "",
            "scenario_observations": [p.get_text() for p in scen.find_all("p")] if scen else [],
        }
    if sec_id == "settlement" and r_node:
        return {"lines": r_node.get_lines()}
    if sec_id == "levels" and r_node:
        presets = [
            {"label": b.get_text(), "level": int(b.attr("data-level"))}
            for b in r_node.find_all("button")
            if b.attr("data-level")
        ]
        sim_resp = r_node.find_by_id("simResponse")
        return {
            "slider_range": {"min": 35000, "max": 41000, "step": 1, "default": 37271},
            "presets": presets,
            "rendered_initial_response": sim_resp.get_text() if sim_resp else "",
            "formula_verification": compute_taiex_thresholds(lab["taiex"]),
        }
    if sec_id == "events" and r_node:
        days = []
        for art in r_node.find_all("article", cls="day24"):
            t = art.find_first("time")
            h4 = art.find_first("h4")
            b = art.find_first("b")
            sm = art.find_first("small")
            p = art.find_first("p")
            days.append({
                "id": art.attr("id"),
                "datetime": t.attr("datetime") if t else "",
                "date_label": t.get_text() if t else "",
                "weekday": sm.get_text() if sm else "",
                "status": b.get_text() if b else "",
                "is_holiday": art.has_class("holiday24"),
                "title": h4.get_text() if h4 else "",
                "description": p.get_text() if p else "",
                "links": extract_links_from_node(art),
            })
        return {"calendar_days": days}
    if sec_id == "companies":
        return {
            "story_count": len(lab["stories"]),
            "stories": lab["stories"],
        }
    if sec_id == "policy" and r_node:
        return {"stories": extract_articles(r_node, cls="story")}
    if sec_id == "ant" and r_node:
        return {"lines": r_node.get_lines()}
    if sec_id == "satellite" and r_node:
        return {"lines": r_node.get_lines()}
    if sec_id == "huang" and r_node:
        rows = []
        for row in r_node.find_all("div", cls="chainRow24"):
            b = row.find_first("b")
            rows.append({
                "category": b.get_text() if b else "",
                "stocks": [{"label": a.get_text(), "href": a.attr("href")} for a in row.find_all("a")],
            })
        nv_stocks = [
            {
                "code": s["code"],
                "name": s["name"],
                "market": s["market"],
                "segment": s.get("segments", {}).get("nvidia"),
                "nvBasis": s.get("nvBasis"),
                "role": s.get("roles", {}).get("nvidia"),
                "roleSource": s.get("roleSources", {}).get("nvidia"),
                "close": s.get("close"),
                "changePct": s.get("changePct"),
                "above": s.get("above"),
            }
            for s in lab["stocks"]
            if "nvidia" in s.get("groups", [])
        ]
        return {
            "supply_chain_rows": rows,
            "nvidia_theme_stock_count": len(nv_stocks),
            "nvidia_theme_stocks": nv_stocks,
        }
    if sec_id == "leo":
        g = next((x for x in lab["groups"] if x["id"] == "leo"), None)
        leo_stocks = [s for s in lab["stocks"] if "leo" in s.get("groups", [])]
        return {
            "theme_definition": g,
            "stock_count": len(leo_stocks),
            "segment_order": ["衛星 PCB", "專用材料", "射頻光學", "地面設備", "機構線束", "半導體", "電源", "通訊服務"],
            "stocks": [
                {
                    "code": s["code"],
                    "name": s["name"],
                    "market": s["market"],
                    "segment": s.get("segments", {}).get("leo"),
                    "role": s.get("roles", {}).get("leo"),
                    "roleSource": s.get("roleSources", {}).get("leo"),
                    "close": s.get("close"),
                    "changePct": s.get("changePct"),
                    "above": s.get("above"),
                    "gapPct": s.get("gapPct"),
                    "eps": s.get("eps"),
                    "revenue": s.get("revenue"),
                    "totalLots": s.get("totalLots"),
                    "totalFive": s.get("totalFive"),
                }
                for s in leo_stocks
            ],
        }
    if sec_id == "chip-law" and r_node:
        return {"lines": r_node.get_lines()}
    if sec_id == "chip-impact":
        cp = lab["chipPolicy"]
        ordered = [{"code": c, **cp["impact"][c]} for c in cp["impactOrder"]]
        return {
            "bill_source_url": cp.get("url"),
            "stock_count": len(ordered),
            "impact_order": cp["impactOrder"],
            "items": ordered,
        }
    if sec_id == "yearend" and r_node:
        calls = []
        for art in r_node.find_all("article", cls="call27"):
            h4 = art.find_first("h4")
            a = art.find_first("a")
            st = art.find_first("strong")
            p = art.find_first("p")
            calls.append({
                "institution": h4.get_text() if h4 else "",
                "date": a.get_text() if a else "",
                "source_url": a.attr("href") if a else "",
                "headline": st.get_text() if st else "",
                "summary": p.get_text() if p else "",
            })
        return {"institution_calls": calls}
    if sec_id == "themes27" and r_node:
        ideas = []
        for det in r_node.find_all("details", cls="ideas27"):
            sm = det.find_first("summary")
            b = sm.find_first("b") if sm else None
            small = sm.find_first("small") if sm else None
            p = det.find_first("p")
            ideas.append({
                "theme": b.get_text() if b else "",
                "analyst_and_date": small.get_text() if small else "",
                "rationale": p.get_text() if p else "",
                "links": extract_links_from_node(det),
            })
        return {"themes_2027": ideas}
    if sec_id == "odds" and r_node:
        bets = []
        bets_box = r_node.find_first("div", cls="bets27")
        if bets_box:
            for art in bets_box.find_all("article"):
                h3 = art.find_first("h3")
                st = art.find_first("strong")
                p = art.find_first("p")
                bets.append({
                    "question": h3.get_text() if h3 else "",
                    "probability": st.get_text() if st else "",
                    "explanation": p.get_text() if p else "",
                    "links": extract_links_from_node(art),
                })
        return {
            "prediction_contracts": bets,
            "macro_extra_cards": extract_catboxes(r_node),
        }
    if sec_id == "flows" and r_node:
        return {
            "market_summary_cards": extract_catboxes(r_node),
            "stock_rankings_all_modes": compute_institutional_rankings(lab["stocks"]),
        }
    if sec_id == "fund" and r_node:
        disposal_stocks = [
            {
                "code": s["code"],
                "name": s["name"],
                "market": s["market"],
                "dispositionStart": s.get("dispositionStart"),
                "dispositionEnd": s.get("dispositionEnd"),
            }
            for s in lab["stocks"]
            if s.get("disposition") is True
        ]
        attention_stocks = [
            {"code": s["code"], "name": s["name"], "market": s["market"]}
            for s in lab["stocks"]
            if s.get("attention") is True
        ]
        return {
            "summary_cards": extract_catboxes(r_node),
            "disposal_stocks": disposal_stocks,
            "attention_stocks": attention_stocks,
        }
    if sec_id == "groups22" and r_node:
        boards = {}
        for bid in ("board-ma", "board-day", "board-five"):
            bnode = r_node.find_by_id(bid)
            if not bnode:
                continue
            entries = []
            for det in bnode.find_all("details", cls="rgroup22"):
                sm = det.find_first("summary")
                op = det.find_first("div", cls="opinion22")
                entries.append({
                    "summary_text": sm.get_text() if sm else "",
                    "detail_paragraphs": [p.get_text() for p in op.find_all("p")] if op else [],
                    "stats_line": op.find_first("b").get_text() if op and op.find_first("b") else "",
                    "links": extract_links_from_node(det),
                })
            boards[bid] = entries
        return {"boards": boards}
    if sec_id == "eight" and r_node:
        tickers = []
        for art in r_node.find_all("article"):
            a_price = art.find_first("a", cls="price24")
            a_theme = art.find_first("a", cls="themeLink24")
            tickers.append({
                "price_text": a_price.get_text() if a_price else "",
                "quote_url": a_price.attr("href") if a_price else "",
                "mapped_theme_label": a_theme.get_text() if a_theme else "",
                "mapped_theme_hash": a_theme.attr("href") if a_theme else "",
            })
        return {"us_close_eight": tickers}
    if sec_id == "ranking":
        return {
            "rankings": compute_us_rankings(lab["groups"]),
        }
    if sec_id == "stocks":
        return {
            "stats": lab["stats"],
            "trade_day": lab["tradeDay"],
            "theme_count_total": len(lab["groups"]) + 1,
            "themes_summary": [
                {
                    "id": g["id"],
                    "name": g["name"],
                    "description": g.get("description"),
                    "us_tickers": g.get("tickers"),
                    "benchmark": g.get("benchmark"),
                    "tw_stock_count": sum(1 for s in lab["stocks"] if g["id"] in s.get("groups", [])),
                }
                for g in lab["groups"]
            ] + [{
                "id": "nvidia",
                "name": "輝達概念股",
                "description": "點下方分工看台股，再點股名看產品、合作依據與行情。",
                "us_tickers": ["NVDA"],
                "benchmark": None,
                "tw_stock_count": sum(1 for s in lab["stocks"] if "nvidia" in s.get("groups", [])),
            }],
            "methodology_paragraphs": lab["method"]["paragraphs"],
        }
    if sec_id == "cybersecurity":
        g = next((x for x in lab["groups"] if x["id"] == "cybersecurity"), None)
        # Replicate selector1224.js mutual exclusion rule (exclude any stock also tagged pqc)
        cyb_stocks = [
            s for s in lab["stocks"]
            if "cybersecurity" in s.get("groups", []) and "pqc" not in s.get("groups", [])
        ]
        return {
            "theme_definition": g,
            "mutual_exclusion_rule": "同時具備 pqc 與 cybersecurity 標籤者，前端會自動從 cybersecurity 剔除，僅歸入量子資安 (pqc)。",
            "stock_count": len(cyb_stocks),
            "segment_order": ["監控應變", "網安設備", "防護軟體", "身分安全"],
            "stocks": [
                {
                    "code": s["code"],
                    "name": s["name"],
                    "market": s["market"],
                    "segment": s.get("segments", {}).get("cybersecurity"),
                    "role": s.get("roles", {}).get("cybersecurity"),
                    "roleSource": s.get("roleSources", {}).get("cybersecurity"),
                    "close": s.get("close"),
                    "changePct": s.get("changePct"),
                    "above": s.get("above"),
                    "gapPct": s.get("gapPct"),
                    "eps": s.get("eps"),
                    "revenue": s.get("revenue"),
                    "totalLots": s.get("totalLots"),
                    "totalFive": s.get("totalFive"),
                }
                for s in cyb_stocks
            ],
        }
    return {}


def find_enclosing_section_id(node: Node, known_ids: set[str]) -> str:
    cur: Optional[Node] = node
    while cur is not None:
        cid = cur.attrs.get("id", "")
        if cid in known_ids:
            return cid
        cur = cur.parent
    return "page_global"


def main():
    raw_html = RAW_PATH.read_text(encoding="utf-8")
    rendered_html = RENDERED_PATH.read_text(encoding="utf-8")
    raw_dom = parse_html(raw_html)
    rendered_dom = parse_html(rendered_html)
    lab = load_lab1210()

    # 1. Extract TOC (23 items from #jump)
    jump_node = rendered_dom.find_by_id("jump")
    toc_items: List[Dict[str, str]] = []
    if jump_node:
        for a in jump_node.find_all("a"):
            href = a.attr("href").strip()
            sec_id = href[1:] if href.startswith("#") else href
            toc_items.append({"id": sec_id, "label": a.get_text(), "href": href})

    toc_label_map = {item["id"]: item["label"] for item in toc_items}
    known_ids = set(toc_label_map.keys()) | {"detail", "detailbody"}

    # 2. Extract Hero & Header Navigation
    hero_node = rendered_dom.find_first("section", cls="hero")
    meta_node = rendered_dom.find_first("div", cls="reportMeta")
    nav_node = rendered_dom.find_by_id("mainNav")
    title_node = rendered_dom.find_first("title")

    # 3. Extract all 23 TOC sections verbatim + structured
    sections_out: List[Dict[str, Any]] = []
    for idx, item in enumerate(toc_items, 1):
        sec_id = item["id"]
        sec_label = item["label"]
        raw_node = raw_dom.find_by_id(sec_id)
        ren_node = rendered_dom.find_by_id(sec_id)

        if ren_node is not None:
            if ren_node.tag == "section":
                sec_type = "dom_section"
            elif ren_node.tag == "details":
                sec_type = "dom_details"
            else:
                sec_type = "dom_subsection"
            eyebrow_el = ren_node.find_first("p", cls="eyebrow")
            h_el = ren_node.find_first("h2") or ren_node.find_first("h3")
            verbatim_lines = ren_node.get_lines()
            verbatim_text = "\n".join(verbatim_lines)
            raw_verbatim_text = "\n".join(raw_node.get_lines()) if raw_node else ""
            sec_links = extract_links_from_node(ren_node)
        else:
            sec_type = "virtual_theme_route"
            eyebrow_el = None
            h_el = None
            g = next((x for x in lab["groups"] if x["id"] == sec_id), {})
            matching = [
                s for s in lab["stocks"]
                if sec_id in s.get("groups", []) and not (sec_id == "cybersecurity" and "pqc" in s.get("groups", []))
            ]
            v_lines = [
                f"{g.get('name', sec_label)}（動態路由 #{sec_id}，共 {len(matching)} 檔台股）",
                g.get("description", ""),
            ]
            for s in matching:
                seg = s.get("segments", {}).get(sec_id, "")
                role = s.get("roles", {}).get(sec_id, "")
                v_lines.append(
                    f"{s['name']} ({s['code']}, {s['market']}) [{seg}] 收盤 {s.get('close')} ({s.get('changePct')}%) | {role}"
                )
            verbatim_text = "\n".join([x for x in v_lines if x])
            raw_verbatim_text = ""
            sec_links = []
            for s in matching:
                rs = s.get("roleSources", {}).get(sec_id)
                if rs:
                    sec_links.append({
                        "label": f"{s['name']}({s['code']}) {sec_label}查核來源",
                        "href": rs,
                        "is_external": is_external_url(rs),
                        "domain": extract_domain(rs),
                    })

        sections_out.append({
            "index": idx,
            "id": sec_id,
            "toc_label": sec_label,
            "section_type": sec_type,
            "dom_present_in_raw": raw_node is not None,
            "dom_present_in_rendered": ren_node is not None,
            "eyebrow": eyebrow_el.get_text() if eyebrow_el else "",
            "heading": h_el.get_text() if h_el else (sec_label if sec_type == "virtual_theme_route" else ""),
            "verbatim_text": verbatim_text,
            "raw_verbatim_text": raw_verbatim_text,
            "rendered_vs_raw_char_diff": len(verbatim_text) - len(raw_verbatim_text),
            "structured_content": extract_section_structured(sec_id, ren_node, lab),
            "links": sec_links,
        })

    # 4. Interactive stock detail dialog captured in rendered_dom.html (#stock-2330)
    detail_node = rendered_dom.find_by_id("detailbody")
    detail_sample = {
        "captured_stock": "2330 台積電",
        "rendered_in_dom": detail_node is not None and bool(detail_node.get_text()),
        "verbatim_lines": detail_node.get_lines() if detail_node else [],
        "links": extract_links_from_node(detail_node) if detail_node else [],
    }

    # 5. Collect ALL external links from raw DOM, rendered DOM, and market1224.js
    occurrences: List[Dict[str, str]] = []
    seen_occ: set[Tuple[str, str, str, str]] = set()

    def add_link(section_id: str, origin: str, label: str, href: str):
        href = (href or "").strip()
        if not is_external_url(href):
            return
        label_clean = re.sub(r"\s+", " ", (label or "")).strip()
        key = (section_id, origin, label_clean, href)
        if key in seen_occ:
            return
        seen_occ.add(key)
        occurrences.append({
            "section_id": section_id,
            "section_name": toc_label_map.get(section_id, section_id),
            "origin": origin,
            "label": label_clean,
            "href": href,
            "domain": extract_domain(href),
        })

    for origin_name, dom in [("raw_dom", raw_dom), ("rendered_dom", rendered_dom)]:
        for a in dom.find_all("a"):
            href = a.attr("href").strip()
            if not is_external_url(href):
                continue
            sec_id = find_enclosing_section_id(a, known_ids)
            add_link(sec_id, origin_name, a.get_text(), href)

    # Links from market1224.js (ensures all 304 stocks & hidden/unopened panels' sources are included!)
    for label, url in lab.get("marketLinks", {}).items():
        add_link("stocks", "js_marketLinks", label, url)
    for st in lab.get("stories", []):
        add_link("companies", "js_stories", st.get("label", st.get("title", "")), st.get("url", ""))
        for ml_label, ml_url in st.get("moreLinks") or []:
            add_link("companies", "js_stories", ml_label, ml_url)
    for topic_key, arts in lab.get("week", {}).items():
        for art in arts:
            add_link(
                topic_key if topic_key in toc_label_map else "stocks",
                "js_week",
                f"{art.get('date', '')} {art.get('media', '')}｜{art.get('title', '')}",
                art.get("url", ""),
            )
    cp = lab.get("chipPolicy", {})
    if cp.get("url"):
        add_link("chip-law", "js_chipPolicy", "路透｜法案進度", cp["url"])
    for code, item in (cp.get("impact") or {}).items():
        src = item.get("source")
        if isinstance(src, list) and len(src) == 2:
            add_link("chip-impact", "js_chipPolicy", f"{item.get('name', code)}｜{src[0]}", src[1])
    for ticker, sess in (lab.get("sessions") or {}).items():
        if sess.get("url"):
            add_link("ranking", "js_sessions", f"{ticker} 歷史報價", sess["url"])
        if sess.get("ahurl"):
            add_link("ranking", "js_sessions", f"{ticker} 盤後報價", sess["ahurl"])
    for ticker, uinfo in (lab.get("usInfo") or {}).items():
        if uinfo.get("source"):
            add_link("ranking", "js_usInfo", f"{ticker} 美股報價", uinfo["source"])
    for s in lab.get("stocks", []):
        prefix = f"{s['name']}({s['code']})"
        for g_id, r_url in (s.get("roleSources") or {}).items():
            sec = g_id if g_id in toc_label_map else "stocks"
            add_link(sec, "js_stock_roleSource", f"{prefix} {g_id} 業務查核來源", r_url)
        for sn_label, sn_url in (s.get("sourceNotes") or []):
            add_link("stocks", "js_stock_sourceNote", f"{prefix} {sn_label}", sn_url)
        if s.get("standalone", {}) and isinstance(s.get("standalone"), dict) and s["standalone"].get("source"):
            add_link("stocks", "js_stock_standalone", f"{prefix} 業務查核來源", s["standalone"]["source"])
        for field_name, lbl in [
            ("revenueSource", "營收來源"),
            ("highSource", "營收創高標記來源"),
            ("epsSource", "EPS 來源"),
            ("flowLink", "法人籌碼來源"),
            ("priceURL", "歷史股價來源"),
            ("pbrURL", "股價淨值比來源"),
        ]:
            if s.get(field_name):
                add_link("stocks", f"js_stock_{field_name}", f"{prefix} {lbl}", s[field_name])

    # Deduplicated domain-grouped master source table
    url_agg: Dict[str, Dict[str, Any]] = {}
    for occ in occurrences:
        u = occ["href"]
        if u not in url_agg:
            url_agg[u] = {
                "href": u,
                "domain": occ["domain"],
                "labels": [],
                "sections": [],
                "origins": [],
            }
        rec = url_agg[u]
        if occ["label"] and occ["label"] not in rec["labels"]:
            rec["labels"].append(occ["label"])
        sec_tag = f"{occ['section_id']} ({occ['section_name']})"
        if sec_tag not in rec["sections"]:
            rec["sections"].append(sec_tag)
        if occ["origin"] not in rec["origins"]:
            rec["origins"].append(occ["origin"])

    by_domain: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for rec in url_agg.values():
        by_domain[rec["domain"]].append(rec)

    sources_by_domain = {}
    for dom_name, items in sorted(by_domain.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        sources_by_domain[dom_name] = {
            "unique_url_count": len(items),
            "urls": sorted(items, key=lambda x: x["href"]),
        }

    # 6. Inline & External Scripts + Extracted Formulas/Logic
    inline_scripts = []
    for i, sc in enumerate(raw_dom.find_all("script"), 1):
        src = sc.attr("src")
        code_txt = sc.get_text(exclude_tags=())
        if not src:
            inline_scripts.append({
                "index": i,
                "char_length": len(code_txt),
                "purpose": "Cloudflare challenge-platform JS beacon (__CF$cv$params)" if "__CF$cv$params" in code_txt else "inline_script",
                "code": code_txt,
            })

    script_roles = {
        "market1224.js": "全站核心資料庫（window.lab1210）：304 檔台股完整基本面/均線/籌碼/20日走勢、26 組美股題材、20 日加權指數、10 則個股新聞、晶片管制 11 檔情境、134 檔美股收盤與盤後快照。",
        "selector1224.js": "個股選股器、美股題材排行、焦點題材/細分環節/AI眼鏡階段/光通訊產品篩選、搜尋別名映射、排序與分頁、個股詳情彈窗（均線走勢 SVG、營收、EPS、PBR、三大法人籌碼）與 Hash 路由控制。",
        "daily1224.js": "個股新聞篩選與渲染、三大法人/外資/投信/自營商（單日/近五日）買賣超排行計算與渲染、大盤三線試算滑桿公式、晶片管制個股情境卡片渲染、收盤八檔點擊跳轉選股連動。",
        "brand.js": "導覽列漢堡選單開合、鍵盤 Esc 關閉、及部分舊版卡片篩選與行事曆圖示增強邏輯。",
        "alerts1217.js": "通用 .lensSwitch 分組篩選器元件控制。",
        "topics1222.js": "台股 51 個集團排行切換（三線達標家數 / 單日漲跌 / 近五日漲跌）。",
    }
    external_scripts = []
    for sc in raw_dom.find_all("script"):
        src = sc.attr("src")
        if not src:
            continue
        clean_name = src.split("?")[0]
        local_file = ASSETS_DIR / clean_name
        external_scripts.append({
            "src": src,
            "full_url": BASE_URL + src,
            "local_backup_path": str(local_file.relative_to(ROOT)).replace("\\", "/"),
            "size_bytes": local_file.stat().st_size if local_file.exists() else 0,
            "role": script_roles.get(clean_name, ""),
        })

    daily_js = (ASSETS_DIR / "daily1224.js").read_text(encoding="utf-8")
    selector_js = (ASSETS_DIR / "selector1224.js").read_text(encoding="utf-8")
    topics_js = (ASSETS_DIR / "topics1222.js").read_text(encoding="utf-8")

    # Extract exact JS snippet for TAIEX 3-MA slider simulator
    sim_match = re.search(r"\(\(\)=>\{\s*const range=choose\('simRange'\);.*?\}\)\(\);", daily_js, re.S)
    sim_js_code = sim_match.group(0) if sim_match else ""

    # Extract exact JS snippet for US theme ranking
    rank_match = re.search(r"function renderRank\(\)\{.*?\n\}", selector_js, re.S)
    rank_js_code = rank_match.group(0) if rank_match else ""

    # Extract exact JS snippet for institutional flow ranking
    flow_match = re.search(r"const listtypes=\['三大法人'.*?update\(\);", daily_js, re.S)
    flow_js_code = flow_match.group(0) if flow_match else ""

    now_tw = datetime.now(timezone(timedelta(hours=8))).isoformat()

    archive = {
        "metadata": {
            "target_url": BASE_URL,
            "archived_at_taipei": now_tw,
            "page_title": title_node.get_text() if title_node else "",
            "report_meta": meta_node.get_text() if meta_node else "",
            "raw_source_file": "raw_source.html",
            "raw_source_bytes": RAW_PATH.stat().st_size,
            "rendered_dom_file": "rendered_dom.html",
            "rendered_dom_bytes": RENDERED_PATH.stat().st_size,
            "toc_section_count": len(sections_out),
            "stock_pool_stats": lab["stats"],
            "trade_day": lab["tradeDay"],
            "raw_vs_rendered_note": (
                "raw_source.html 包含靜態報導內文（美股收盤、台股盤前、政策數據、Anthropic、SpaceX、晶片管制主文、"
                "預測市場、2027 法人展望與題材、台股行事曆、融資/注意處置摘要、51 集團三榜、收盤八檔），"
                "而個股新聞 10 則 (#stocknews)、晶片股情境 11 檔 (#lawCards)、大盤三線試算 (#simResponse)、"
                "法人買賣超排行 (#buyers)、美股題材排行 (#rankRows)、304 檔個股選股器 (#stocklist/#metrics/#methods) "
                "以及點擊股名展開之詳情彈窗 (#detailbody) 皆由前端 defer JS 讀取 market1224.js (window.lab1210) 動態渲染。"
            ),
        },
        "hero_and_navigation": {
            "hero_text": "\n".join(hero_node.get_lines()) if hero_node else "",
            "main_nav_links": extract_links_from_node(nav_node) if nav_node else [],
            "toc_23_items": toc_items,
        },
        "sections": sections_out,
        "interactive_dialog_sample": detail_sample,
        "external_links": {
            "summary": {
                "total_link_occurrences": len(occurrences),
                "raw_dom_external_occurrences": sum(1 for o in occurrences if o["origin"] == "raw_dom"),
                "rendered_dom_external_occurrences": sum(1 for o in occurrences if o["origin"] == "rendered_dom"),
                "js_data_external_occurrences": sum(1 for o in occurrences if o["origin"].startswith("js_")),
                "unique_external_urls": len(url_agg),
                "unique_domains": len(sources_by_domain),
            },
            "all_occurrences": occurrences,
            "sources_by_domain": sources_by_domain,
        },
        "embedded_data_and_scripts": {
            "inline_scripts_in_raw_html": inline_scripts,
            "external_scripts": external_scripts,
            "formulas_and_logic": {
                "taiex_three_ma_simulator": {
                    "source_file": "site_assets/daily1224.js",
                    "formula_description": (
                        "以近 20 日加權指數收盤陣列 lab.taiex（11/26–12/23）為基礎，帶入滑桿假設 12/24 收盤價 v（整數點，範圍 35,000–41,000），"
                        "以分（×100）為單位做整數四捨五入加總避免浮點誤差："
                        "MA_n(v) = (sum_{i=20-(n-1)}^{19} round(taiex[i]*100) + v*100) / (n*100)，n ∈ {5, 10, 20}。"
                        "站上三線判定為嚴格大於：gap = v - max(MA_5(v), MA_10(v), MA_20(v)) > 0。"
                    ),
                    "js_code": sim_js_code,
                    "verification": compute_taiex_thresholds(lab["taiex"]),
                },
                "us_theme_ranking_formula": {
                    "source_file": "site_assets/selector1224.js",
                    "formula_description": (
                        "26 組美股題材中，低軌衛星 (leo) 設定 benchmark='SPCX'，僅取 SpaceX 單檔漲跌幅（無報價則不排名）；"
                        "矽晶圓 (wafer) 因信越/SUMCO/村田 OTC 收盤未核實故 tickers 為空不排名；"
                        "其餘 24 組採有報價成分股之等權平均漲跌幅，依漲跌幅由高到低排序。支援美東 12/23 收盤與台北 12/24 盤後兩種時段切換。"
                    ),
                    "js_code": rank_js_code,
                },
                "institutional_flow_ranking": {
                    "source_file": "site_assets/daily1224.js",
                    "formula_description": (
                        "依法人類別（三大法人/外資/投信/自營商）與區間（12/23 單日 Lots / 近五日 12/17–12/23 Five），"
                        "過濾數值有效之研究名單個股（292 檔），按淨買賣超張數降冪排列（同值按代號升冪），"
                        "計算買超占比、買超卻收跌檔數，並列出買超前五名與賣超前五名。"
                    ),
                    "js_code": flow_js_code,
                },
                "stock_selector_and_filters": {
                    "source_file": "site_assets/selector1224.js",
                    "rules": {
                        "total_stocks": len(lab["stocks"]),
                        "ma_computable_stocks": lab["stats"]["ma"],
                        "pqc_cybersecurity_exclusion": "若個股同時含 pqc 與 cybersecurity 標籤，自動移除 cybersecurity，避免重複計算。",
                        "nvidia_dynamic_group": "前端動態建立第 27 組題材 nvidia（輝達概念股，42 檔），美股對照只擷取 NVDA。",
                        "quick_filter_chips": {
                            "all": "全部",
                            "limit": "收盤漲停 (limitUp === true)",
                            "on": "站上三線 (above === true)",
                            "near5": "即將站上三線 5% 內 (near5 === true)",
                            "near": "即將站上三線 10% 內 (near10 === true)",
                            "off": "尚未站上 (above === false，僅機器人題材顯示)",
                            "notice": "注意股 (attention === true)",
                            "disposition": "處置股 (disposition === true)",
                        },
                        "fundamental_checkboxes": [
                            "EPS 為正 (eps > 0)",
                            "11 月營收創高 (revenueHigh === true)",
                            "法人買超 (totalLots > 0)",
                        ],
                        "sort_modes": [
                            "default（機器人依 robotOrder；有細分題材依 segmentOrder + 代號；其餘依漲停優先 -> 題材順序 -> 代號）",
                            "return（changePct 降冪）",
                            "gap（gapPct 升冪，距三線最近）",
                            "flows（totalLots 降冪，單日法人買超）",
                            "five（totalFive 降冪，五日法人買超）",
                        ],
                        "pagination": "機器人視圖顯示全部機器人股、輝達概念股顯示全部 42 檔，其餘每頁 15 檔。",
                        "individual_ma_gap_definition": (
                            "個股三線採 11/26–12/23 未還原 20 日靜態均線，收盤價嚴格高於 5/10/20 日線為站上三線；"
                            "未站上者以突破三線之最低有效台股升降單位報價 (staticTarget) 計算 gap = staticTarget - close、gapPct = gap / close * 100%。"
                        ),
                    },
                    "full_selector_js": selector_js,
                },
                "taiwan_groups_switcher": {
                    "source_file": "site_assets/topics1222.js",
                    "js_code": topics_js,
                },
            },
            "lab1210_dataset": lab,
        },
    }

    OUTPUT_PATH.write_text(json.dumps(archive, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Successfully wrote {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size:,} bytes)")
    print(f"TOC sections extracted: {len(sections_out)}")
    print(
        f"External links: {archive['external_links']['summary']['total_link_occurrences']} occurrences, "
        f"{archive['external_links']['summary']['unique_external_urls']} unique URLs across "
        f"{archive['external_links']['summary']['unique_domains']} domains"
    )
    print(f"Stocks archived: {len(lab['stocks'])} (MA computable: {lab['stats']['ma']})")


if __name__ == "__main__":
    main()
